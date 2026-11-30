# Model Card — Multi-Disease Soft-Voting Ensemble

## Model Details
- **Architecture:** Soft-voting probability ensemble (`SoftVotingEnsemble` in `model.py`) combining:
  1. `LogisticRegression` (`max_iter=200`, `StandardScaler(with_mean=False)`)
  2. `RandomForestClassifier` (`n_estimators=300`)
  3. `SVC` (`kernel="rbf"`, `C=1.0`, `gamma="scale"`, `StandardScaler(with_mean=False)`)
- **Probability Calibration:** Each base estimator is wrapped in `CalibratedClassifierCV(method="sigmoid", cv=5)`.
- **Version Tagging & Quality Gate (`train.py`):** Tagged as `v<timestamp>-<dataset-hash8>`, tracked in MLflow (`sqlite:///mlflow.db`), and gated by `MIN_ENSEMBLE_MACRO_F1 >= 0.90` before saving `models/models.joblib`.
- **Target Classes (10):** Asthma, Dengue, Diabetes, Flu, Heart Attack, Hypertension, Malaria, Migraine, Pneumonia, Tuberculosis.

## Dataset & Preprocessing (`data.py`)
- **Source:** `pro_disease_dataset.csv` (`2,000` raw rows, `24` binary symptom features).
- **Hygiene:** `520` exact duplicate rows removed; `25` conflicting symptom patterns (`51` rows mapped to multiple diseases) removed; `1,429` clean rows retained.
- **Splitting & Leakage Guard:** Stratified 80/20 split (`1,143` train / `286` hold-out test) with an explicit zero feature-overlap assertion between train and test symptom vectors.

## Measured Performance (`models/metrics.json`)
| Model | Hold-out Accuracy | Hold-out Macro F1 | Brier Score | Log Loss | ECE (10-bin) | 5-Fold CV Accuracy |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Logistic Regression | 0.9371 | 0.9382 | 0.1517 | 0.4113 | 0.1474 | 0.9431 ± 0.0091 |
| Random Forest | 0.9615 | 0.9625 | 0.0817 | 0.2637 | 0.0911 | 0.9493 ± 0.0093 |
| SVC | 0.9650 | 0.9660 | 0.1573 | 0.4733 | 0.2231 | 0.9484 ± 0.0075 |
| **Ensemble (Soft-Voting)** | **0.9615** | **0.9627** | **0.1139** | **0.3482** | **0.1657** | **0.9510 ± 0.0063** |

## Clinical Safety Guards & Explainability (`explain.py`, `precautions.py`)
- **Emergency Red-Flag Rules (`check_red_flags`):** 8 deterministic cardiac/respiratory rules (e.g., `chest_pain + shortness_of_breath`, `chest_pain + sweating`) trigger emergency warnings regardless of model score.
- **Weak-Input Guard (`check_weak_input`):** Halts disease diagnosis and returns `"Not enough information"` when `< 2` symptoms are selected or ensemble confidence `< 0.40`.
- **Explainability:** Leave-One-Symptom-Out (`compute_leave_one_out_importance`) measures each symptom's marginal probability drop for the top predicted class.

## Intended Use & Limitations
- Strictly an **educational and clinical decision-support prototype** — **not** an FDA-cleared diagnostic system.
- Trained on a synthetic dataset (`DATASET.md`) with balanced classes; real-world disease prevalence, labs, imaging, and comorbidities are not modeled.
