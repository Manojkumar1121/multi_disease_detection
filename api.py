"""
FastAPI REST API for the Multi-Disease Detection System.

Shares the same inference, safety-guard, and precautions logic as the
Streamlit UI.  No patient names, ages, raw symptom lists, or usernames
are ever written to logs or Prometheus metric labels.

Endpoints
---------
GET  /health   — liveness probe (no auth)
GET  /ready    — readiness probe: 200 when models are loaded, 503 otherwise
GET  /metrics  — Prometheus text exposition (no auth, Prometheus scrapes this)
POST /predict  — requires HTTP Bearer token (env var API_KEY)
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any

import numpy as np
import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.responses import PlainTextResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from pydantic import BaseModel, Field

from explain import (
    check_red_flags,
    check_weak_input,
    compute_leave_one_out_importance,
)
from model import SoftVotingEnsemble, load_artifacts
from precautions import get_precautions_for_disease

# ---------------------------------------------------------------------------
# Structured JSON logger (no PII)
# ---------------------------------------------------------------------------


class _JSONFormatter(logging.Formatter):
    """Emit log records as single-line JSON objects."""

    def format(self, record: logging.LogRecord) -> str:  # noqa: A003
        payload: dict[str, Any] = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        # Carry extra fields added by callers (request_id, latency_ms, status)
        for key in ("request_id", "latency_ms", "status", "endpoint"):
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload)


def _setup_logging() -> logging.Logger:
    logger = logging.getLogger("disease_api")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(_JSONFormatter())
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    return logger


log = _setup_logging()

# ---------------------------------------------------------------------------
# Prometheus metrics
# ---------------------------------------------------------------------------

predict_requests_total = Counter(
    "predict_requests_total",
    "Total prediction requests by outcome status",
    ["status"],  # success | error | weak_input | red_flag
)
predict_latency_seconds = Histogram(
    "predict_latency_seconds",
    "End-to-end prediction latency in seconds",
    ["status"],
    buckets=[0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0],
)
predict_confidence = Histogram(
    "predict_confidence",
    "Ensemble prediction confidence scores",
    buckets=[0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0],
)
predict_disease_total = Counter(
    "predict_disease_total",
    "Prediction distribution by top-predicted disease",
    ["disease"],
)
predict_low_confidence_total = Counter(
    "predict_low_confidence_total",
    "Number of predictions where ensemble confidence fell below the threshold",
)
feature_drift_score = Gauge(
    "feature_drift_score",
    "Ratio of active symptoms in the latest request vs the baseline mean symptom count"
    " (proxy for input distribution drift)",
)

# Pre-initialize label series so Prometheus rate() queries never miss zero-count series
for _status in ("success", "weak_input", "red_flag", "error"):
    predict_requests_total.labels(status=_status)

# Baseline mean symptom count across the cleaned dataset (pro_disease_dataset.csv, N=1429).
# Used only as an aggregate drift proxy; never logged with any per-request PII.
_BASELINE_MEAN_SYMPTOM_COUNT: float = 6.0952
LOW_CONFIDENCE_THRESHOLD: float = 0.70

# ---------------------------------------------------------------------------
# App state (populated at startup via lifespan)
# ---------------------------------------------------------------------------

_ensemble: SoftVotingEnsemble | None = None
_symptom_cols: list[str] = []
_classes: np.ndarray | None = None
_metrics: dict[str, Any] = {}
_models_loaded: bool = False

# ---------------------------------------------------------------------------
# Lifespan — load model artifacts once at startup
# ---------------------------------------------------------------------------


@asynccontextmanager
async def lifespan(app: FastAPI):  # noqa: ANN001
    global _ensemble, _symptom_cols, _classes, _metrics, _models_loaded
    try:
        _models, _ensemble, _symptom_cols, _classes, _metrics = load_artifacts()
        _models_loaded = True
        log.info("Model artifacts loaded successfully at startup.")
    except FileNotFoundError as exc:
        log.warning("Model artifacts not found at startup — /ready will return 503. %s", exc)
        _models_loaded = False
    yield
    # Cleanup (nothing to tear down for in-process model)


# ---------------------------------------------------------------------------
# FastAPI application
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Multi-Disease Detection API",
    version="1.0.0",
    description=(
        "Inference-only REST API for the Multi-Disease Detection System. "
        "Shares safety guards, red-flag rules, and precautions logic with the Streamlit UI."
    ),
    lifespan=lifespan,
)

# ---------------------------------------------------------------------------
# Auth — Bearer token check on /predict
# ---------------------------------------------------------------------------

_bearer_scheme = HTTPBearer(auto_error=False)


def _require_api_key(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> None:
    """Validate the Bearer token against the API_KEY env var."""
    api_key = os.environ.get("API_KEY", "")
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="API_KEY is not configured on this server.",
        )
    if credentials is None or not secrets.compare_digest(credentials.credentials, api_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )


# ---------------------------------------------------------------------------
# Request / Response schemas
# ---------------------------------------------------------------------------


class PredictRequest(BaseModel):
    """Prediction request payload.

    Accepts symptom column identifiers (and optional age for client schema
    compatibility, which is never logged or emitted to Prometheus metrics).
    """

    symptoms: list[str] = Field(
        ...,
        min_length=0,
        description="List of active symptom column names (e.g. ['fever', 'cough']).",
    )
    age: int | None = Field(
        default=None,
        ge=0,
        le=120,
        description="Optional patient age (never stored, logged, or emitted in metrics).",
    )


class SymptomImportance(BaseModel):
    symptom: str
    drop: float
    prob_without: float
    impact_pct: float


class Top3Disease(BaseModel):
    disease: str
    probability: float


class PredictResponse(BaseModel):
    request_id: str
    prediction: str
    confidence: float
    top3: list[Top3Disease]
    weak_input: bool
    weak_input_message: str
    red_flag: bool
    red_flag_triggers: list[str]
    importance: list[SymptomImportance]
    precautions: list[str]
    when_to_seek_care: str
    disclaimer: str


DISCLAIMER = (
    "⚠ This is an AI-assisted screening tool for educational purposes only. "
    "It does NOT constitute a medical diagnosis. Always consult a qualified "
    "healthcare professional for any health concern."
)

# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@app.get("/health", summary="Liveness probe")
def health() -> dict[str, str]:
    """Always returns 200 OK — used by Docker / load-balancer liveness checks."""
    return {"status": "ok"}


@app.get("/ready", summary="Readiness probe")
def ready() -> dict[str, Any]:
    """Returns 200 when model artifacts are loaded; 503 otherwise."""
    if not _models_loaded or _ensemble is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Model artifacts not yet loaded.",
        )
    return {
        "status": "ready",
        "model_version": _metrics.get("model_version", "unknown"),
        "macro_f1": _metrics.get("ensemble_macro_f1", None),
    }


@app.get("/metrics", summary="Prometheus metrics", response_class=PlainTextResponse)
def metrics() -> Response:
    """Expose Prometheus text metrics — no auth required."""
    data = generate_latest()
    return Response(content=data, media_type=CONTENT_TYPE_LATEST)


@app.post(
    "/predict",
    response_model=PredictResponse,
    summary="Predict disease from symptoms",
    dependencies=[Depends(_require_api_key)],
)
def predict(payload: PredictRequest, request: Request) -> PredictResponse:
    """
    Run the ensemble inference pipeline on the supplied symptom list.

    - Checks emergency red-flag rules.
    - Checks weak-input safety guard.
    - Runs calibrated soft-voting ensemble.
    - Computes LOSO symptom attribution.
    - Returns precautions and care advice.

    No patient name, age, raw symptom list, or username is recorded in
    logs or Prometheus labels.
    """
    request_id = str(uuid.uuid4())
    t0 = time.monotonic()

    if not _models_loaded or _ensemble is None or not _symptom_cols:
        log.error("Prediction attempted before model artifacts were loaded.",
                  extra={"request_id": request_id, "endpoint": "/predict"})
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Model artifacts are not loaded. Try again shortly.",
        )

    selected = [s for s in payload.symptoms if s in _symptom_cols]

    # --- Red-flag check ---------------------------------------------------
    has_red_flags, red_flag_triggers = check_red_flags(selected)

    # --- Build feature vector ---------------------------------------------
    row = [1 if col in selected else 0 for col in _symptom_cols]
    x_sample = pd.DataFrame([row], columns=_symptom_cols)

    # --- Ensemble inference -----------------------------------------------
    try:
        result = _ensemble.predict_sample(x_sample)
    except Exception as exc:
        elapsed_ms = (time.monotonic() - t0) * 1000
        log.error("Inference error",
                  extra={"request_id": request_id, "latency_ms": round(elapsed_ms, 1),
                         "status": "error", "endpoint": "/predict"})
        predict_requests_total.labels(status="error").inc()
        predict_latency_seconds.labels(status="error").observe(time.monotonic() - t0)
        raise HTTPException(status_code=500, detail="Inference failed.") from exc

    final_pred: str = result["final_prediction"]
    confidence: float = result["confidence"]
    top3: list[dict] = result["top3"]

    # --- Weak-input guard (matches Streamlit UI behavior) -----------------
    is_weak, weak_msg = check_weak_input(selected, confidence)
    reported_prediction = "Not enough information" if is_weak else final_pred

    # --- LOSO attribution (skipped for weak input to save time) -----------
    importance_data: list[dict] = []
    if not is_weak and selected:
        importance_data = compute_leave_one_out_importance(
            ensemble=_ensemble,
            selected_symptoms=selected,
            symptom_cols=_symptom_cols,
            top_class=final_pred,
            baseline_confidence=confidence,
        )

    # --- Precautions ------------------------------------------------------
    prec_info = get_precautions_for_disease(reported_prediction)

    # --- Prometheus metrics (no PII in labels) ----------------------------
    outcome_status = "red_flag" if has_red_flags else ("weak_input" if is_weak else "success")
    elapsed = time.monotonic() - t0
    elapsed_ms = elapsed * 1000

    predict_requests_total.labels(status=outcome_status).inc()
    predict_latency_seconds.labels(status=outcome_status).observe(elapsed)
    predict_confidence.observe(confidence)
    predict_disease_total.labels(disease=reported_prediction).inc()

    if confidence < LOW_CONFIDENCE_THRESHOLD:
        predict_low_confidence_total.inc()

    # Drift proxy: ratio of active symptoms count vs baseline
    drift = len(selected) / _BASELINE_MEAN_SYMPTOM_COUNT if _BASELINE_MEAN_SYMPTOM_COUNT else 1.0
    feature_drift_score.set(drift)

    # --- Structured log (no PII) ------------------------------------------
    log.info(
        "Prediction complete",
        extra={
            "request_id": request_id,
            "latency_ms": round(elapsed_ms, 1),
            "status": outcome_status,
            "endpoint": "/predict",
        },
    )

    return PredictResponse(
        request_id=request_id,
        prediction=reported_prediction,
        confidence=round(confidence, 4),
        top3=[Top3Disease(**d) for d in top3],
        weak_input=is_weak,
        weak_input_message=weak_msg,
        red_flag=has_red_flags,
        red_flag_triggers=red_flag_triggers,
        importance=[SymptomImportance(**d) for d in importance_data],
        precautions=prec_info.get("precautions", []),
        when_to_seek_care=prec_info.get("when_to_seek_care", ""),
        disclaimer=DISCLAIMER,
    )
