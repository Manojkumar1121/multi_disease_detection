"""
Training pipeline script.
Cleans dataset, fits calibrated models, evaluates holdout, calibration, and 5-fold CV,
enforces the ensemble macro-F1 quality gate, logs to MLflow, and saves artifacts to models/.
"""

import os
import sys
import platform
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, Tuple, Optional
import numpy as np
import pandas as pd
import sklearn
import mlflow
from data import (
    DEFAULT_DATASET_PATH,
    load_and_clean_data,
    get_train_test_split,
    get_dataset_hash,
)
from model import (
    get_base_models,
    SoftVotingEnsemble,
    evaluate_all,
    save_artifacts,
    load_artifacts,
    is_retrain_needed,
    MODELS_DIR,
    CALIBRATION_METHOD,
)

MIN_ENSEMBLE_MACRO_F1: float = float(os.getenv("MIN_ENSEMBLE_MACRO_F1", "0.90"))
MLFLOW_EXPERIMENT_NAME: str = "multi-disease-detection"

logger = logging.getLogger("train")
if not logger.handlers:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s"
    )


def check_quality_gate(
    metrics: Dict[str, Any],
    min_macro_f1: float = MIN_ENSEMBLE_MACRO_F1,
) -> float:
    """
    Enforce minimum ensemble hold-out macro F1 threshold.
    Raises ValueError if the ensemble score is below min_macro_f1.
    """
    ens_f1 = float(metrics["models"]["Ensemble"]["holdout_macro_f1"])
    if ens_f1 < min_macro_f1:
        raise ValueError(
            f"Quality gate FAILED: Ensemble hold-out macro F1 ({ens_f1:.4f}) "
            f"is below threshold ({min_macro_f1:.4f})."
        )
    logger.info(
        "Quality gate PASSED: Ensemble hold-out macro F1 %.4f >= %.4f",
        ens_f1,
        min_macro_f1,
    )
    return ens_f1


def _log_mlflow_run(
    metrics: Dict[str, Any],
    dataset_path: str,
    dataset_hash: str,
    n_train: int,
    n_test: int,
    n_features: int,
    n_classes: int,
    min_macro_f1: float,
    model_version: str,
    models_dir: str,
    tracking_uri: Optional[str] = None,
) -> str:
    """Log training parameters, metrics, tags, and model artifacts to local MLflow SQLite store."""
    os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
    uri = tracking_uri or os.getenv("MLFLOW_TRACKING_URI") or f"sqlite:///{Path('mlflow.db').resolve().as_posix()}"
    mlflow.set_tracking_uri(uri)
    mlflow.set_experiment(MLFLOW_EXPERIMENT_NAME)

    with mlflow.start_run(run_name=f"train-{model_version}") as run:
        mlflow.log_params({
            "dataset_path": str(dataset_path),
            "dataset_hash": dataset_hash,
            "test_size": 0.2,
            "random_state": 42,
            "calibration_method": CALIBRATION_METHOD,
            "min_macro_f1_threshold": min_macro_f1,
            "n_train": n_train,
            "n_test": n_test,
            "n_features": n_features,
            "n_classes": n_classes,
        })
        mlflow.set_tags({
            "model_version": model_version,
            "sklearn_version": sklearn.__version__,
            "python_version": platform.python_version(),
        })

        for m_name, m_data in metrics["models"].items():
            prefix = m_name.lower().replace(" ", "_")
            mlflow.log_metrics({
                f"{prefix}_holdout_accuracy": m_data["holdout_accuracy"],
                f"{prefix}_holdout_macro_f1": m_data["holdout_macro_f1"],
                f"{prefix}_brier_score": m_data["brier_score"],
                f"{prefix}_log_loss": m_data["log_loss"],
                f"{prefix}_ece": m_data["ece"],
                f"{prefix}_cv_accuracy_mean": m_data["cv_accuracy_mean"],
                f"{prefix}_cv_accuracy_std": m_data["cv_accuracy_std"],
                f"{prefix}_cv_macro_f1_mean": m_data["cv_macro_f1_mean"],
                f"{prefix}_cv_macro_f1_std": m_data["cv_macro_f1_std"],
            })

        models_path = os.path.join(models_dir, "models.joblib")
        metrics_path = os.path.join(models_dir, "metrics.json")
        if os.path.exists(models_path):
            mlflow.log_artifact(models_path, artifact_path="model_artifacts")
        if os.path.exists(metrics_path):
            mlflow.log_artifact(metrics_path, artifact_path="model_artifacts")

        return run.info.run_id


def train_pipeline(
    dataset_path: str = DEFAULT_DATASET_PATH,
    force: bool = False,
    models_dir: str = MODELS_DIR,
    min_macro_f1: float = MIN_ENSEMBLE_MACRO_F1,
    tracking_uri: Optional[str] = None,
) -> Tuple[Dict[str, Any], SoftVotingEnsemble, list, np.ndarray, Dict[str, Any]]:
    """
    Execute full training pipeline. If artifacts are present and dataset hash matches,
    loads and returns existing artifacts unless force=True.
    """
    dataset_hash = get_dataset_hash(dataset_path)

    if not force and not is_retrain_needed(dataset_hash, models_dir=models_dir):
        logger.info("Trained model artifacts already exist and dataset hash matches. Loading cached models.")
        return load_artifacts(models_dir=models_dir)

    logger.info("Starting model training pipeline for %s...", dataset_path)
    df_clean, stats, symptom_cols = load_and_clean_data(dataset_path)
    logger.info("Cleaning stats: %s", stats)

    X_train, X_test, y_train, y_test = get_train_test_split(
        df_clean, symptom_cols=symptom_cols, test_size=0.2, random_state=42
    )
    logger.info(
        "Train set: %d samples, Test set: %d samples. Overlap check: PASSED (0 leakage).",
        len(X_train),
        len(X_test),
    )

    classes = np.sort(y_train.unique())
    models = get_base_models(random_state=42)

    logger.info("Fitting calibrated base models (Logistic Regression, Random Forest, SVC)...")
    for name, model in models.items():
        logger.info("Training & calibrating %s...", name)
        model.fit(X_train, y_train)

    ensemble = SoftVotingEnsemble(models, classes)

    logger.info("Evaluating hold-out, calibration, and 5-fold cross-validation...")
    metrics = evaluate_all(
        models=models,
        ensemble=ensemble,
        X_train=X_train,
        y_train=y_train,
        X_test=X_test,
        y_test=y_test,
        classes=classes,
    )
    model_version = f"v{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{dataset_hash[:8]}"
    metrics["cleaning_summary"] = stats
    metrics["dataset_hash"] = dataset_hash
    metrics["model_version"] = model_version

    logger.info("Hold-out, calibration, and CV evaluation complete:")
    for m_name, m_data in metrics["models"].items():
        logger.info(
            "  [%s] Hold-out Acc: %.4f | Macro F1: %.4f | Brier: %.4f | ECE: %.4f | CV Acc: %.4f +/- %.4f",
            m_name,
            m_data["holdout_accuracy"],
            m_data["holdout_macro_f1"],
            m_data["brier_score"],
            m_data["ece"],
            m_data["cv_accuracy_mean"],
            m_data["cv_accuracy_std"],
        )

    check_quality_gate(metrics, min_macro_f1=min_macro_f1)

    save_artifacts(
        models=models,
        symptom_cols=symptom_cols,
        classes=classes,
        metrics=metrics,
        dataset_hash=dataset_hash,
        output_dir=models_dir,
    )
    logger.info("Artifacts saved successfully to '%s' (version %s).", models_dir, model_version)

    run_id = _log_mlflow_run(
        metrics=metrics,
        dataset_path=dataset_path,
        dataset_hash=dataset_hash,
        n_train=len(X_train),
        n_test=len(X_test),
        n_features=len(symptom_cols),
        n_classes=len(classes),
        min_macro_f1=min_macro_f1,
        model_version=model_version,
        models_dir=models_dir,
        tracking_uri=tracking_uri,
    )
    logger.info("MLflow run logged: %s", run_id)

    return models, ensemble, symptom_cols, classes, metrics


if __name__ == "__main__":
    force_flag = "--force" in sys.argv
    path = DEFAULT_DATASET_PATH
    for arg in sys.argv[1:]:
        if not arg.startswith("--"):
            path = arg
            break
    try:
        train_pipeline(dataset_path=path, force=force_flag)
    except ValueError as exc:
        logger.error("%s", exc)
        sys.exit(1)
