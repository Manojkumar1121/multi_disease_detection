# 5-Minute Live Demo Script

## 0:00 – 1:00 | Architecture & MLOps Pipeline
- Show `README.md` architecture diagram and explain the flow: `data.py` (cleans 2,000 -> 1,429 rows, asserts 0% train/test overlap) -> `model.py` (5-fold Platt-calibrated LR + RF + SVC soft-voting ensemble) -> `train.py` (MLflow tracking + macro-F1 >= 0.90 quality gate).
- Run: `python train.py --force` (or show `models/metrics.json`: macro F1 `0.9627`, Brier `0.1139`).

## 1:00 – 2:15 | Streamlit UI, Auth & Clinical Safety Guards
- Start stack (`docker compose up --build` or `streamlit run app.py`).
- Demo registration + bcrypt password validation + login rate limiting (`5` wrong tries -> `300s` lockout).
- Test **Weak-Input Guard**: select `1` symptom -> UI warns `"Not enough information"`.
- Test **Red-Flag Rule**: select `chest_pain` + `sweating` + `shortness_of_breath` -> red emergency banner fires immediately.
- Test **Normal Case**: select `fever`, `cough`, `fatigue`, `headache` -> show Top-3 Altair chart, LOSO symptom attribution, precautions, and download the sanitized PDF report (also works with non-Latin patient names).

## 2:15 – 3:15 | FastAPI Inference Service (`api.py`)
- Show unauthenticated probe endpoints: `curl http://localhost:8000/health` and `curl http://localhost:8000/ready`.
- Show auth enforcement: `POST /predict` without token -> `401 Unauthorized`.
- Call authenticated `POST /predict` with `Authorization: Bearer <API_KEY>` -> show identical red-flag, weak-input, LOSO, and precautions output, plus structured JSON logs with `request_id` and zero PII.

## 3:15 – 4:15 | Prometheus & Grafana Observability
- Open `http://localhost:8000/metrics` and `http://localhost:9090/targets`.
- Open Grafana (`http://localhost:3000`) -> `Multi-Disease Detection API` dashboard: highlight request rate, P50/P95/P99 latency, disease distribution, low-confidence rate (`< 0.70`), input drift (`feature_drift_score`), and the 4 provisioned alert rules.

## 4:15 – 5:00 | CI/CD, Security, Kubernetes & IaC
- Walk through `.github/workflows/ci.yml`: `ruff`, `pytest --cov` (`91.11%` >= 80%), `pip-audit`, `bandit`, `gitleaks`, `Trivy`, GHCR immutable SHA push, `kind` integration cluster test, and `terraform validate` (`terraform/` kept unapplied to avoid paid cloud charges).
