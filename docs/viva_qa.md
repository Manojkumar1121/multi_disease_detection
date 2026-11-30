# Viva Questions & Answers

1. **Why did you remove CSV upload/retraining from the Streamlit UI?**
   Uploading arbitrary CSVs in-app overwrote the shared `models/models.joblib`, creating model poisoning, schema crash, and multi-user race risks. Making `app.py` and `api.py` inference-only decouples training (`train.py`) from serving, so all models pass leakage checks and the `>= 0.90` macro-F1 quality gate before reaching production.

2. **How did you verify probability calibration instead of only claiming "calibrated"?**
   `model.py` wraps all 3 base estimators in `CalibratedClassifierCV(method="sigmoid", cv=5)` and measures multiclass Brier Score (`0.1139`), Log Loss (`0.3482`), and 10-bin ECE (`0.1657`) on the held-out test set (`models/metrics.json`).

3. **How do `app.py` and `api.py` stay consistent on safety rules?**
   Both import and call the exact same functions from `explain.py` (`check_red_flags`, `check_weak_input`, `compute_leave_one_out_importance`), `model.py` (`load_artifacts`), and `precautions.py` (`get_precautions_for_disease`), returning `"Not enough information"` whenever `< 2` symptoms or `< 0.40` confidence occurs.

4. **Why are model binaries excluded from git and rebuilt in CI and Docker?**
   97 MB `joblib` pickle files bloat git history and tie binaries to one library version. Rebuilding via `python train.py --force` inside the multi-stage Docker builder and CI guarantees reproducibility under pinned `scikit-learn==1.9.1` and enforces the macro-F1 gate at build time.

5. **Why did you move from SQLite to PostgreSQL before scaling Kubernetes replicas?**
   SQLite locks a local file inside one container's filesystem; multiple pods with `replicas: 2` or HPA scaling would each have separate isolated databases and hit write-lock errors. Supporting `DATABASE_URL` with PostgreSQL in `auth.py` gives shared ACID state across pods while keeping SQLite for isolated `pytest` runs.

6. **Why does the UI Ingress use sticky cookie sessions (`STREAMLIT_STICKY`), and why does `Dockerfile.api` use a single Uvicorn worker?**
   Streamlit keeps UI widget state and WebSocket connections in pod memory, so NGINX sticky cookie affinity keeps a user pinned to the same pod. `Dockerfile.api` runs a single Uvicorn process because `prometheus_client` tracks counters in-process; multiple workers without multiprocess aggregation would return inconsistent `/metrics` scrapes.

7. **How do you guarantee zero PII leaks in logs and metrics?**
   `api.py` never logs request payloads (`symptoms`, `age`) or patient names; `_JSONFormatter` only emits `ts`, `level`, `logger`, `msg`, `request_id`, `latency_ms`, `status`, and `endpoint`. Prometheus labels only use bounded outcome statuses and disease class names — verified by `test_predict_structured_json_logs_contain_no_pii`.

8. **How do you roll back a bad release safely?**
   GHCR images are tagged with immutable Git commit SHAs (`ghcr.io/<owner>/<repo>:<sha>`). We redeploy the previous SHA image (or run `kubectl -n multi-disease rollout undo deployment/disease-api`), which atomically reverts code and bundled model weights without losing PostgreSQL data.
