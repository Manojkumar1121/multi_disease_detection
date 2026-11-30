# Multi-Disease Detection & Decision Support System

[![CI/CD & Security](https://github.com/Manojkumar1121/multi_disease_detection/actions/workflows/ci.yml/badge.svg)](https://github.com/Manojkumar1121/multi_disease_detection/actions/workflows/ci.yml)
![Python 3.13](https://img.shields.io/badge/python-3.13-blue.svg)
![scikit-learn 1.9.1](https://img.shields.io/badge/scikit--learn-1.9.1-orange.svg)
![Coverage >=80%](https://img.shields.io/badge/coverage-91%25-brightgreen.svg)
![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)

An intelligent, production-hardened multi-disease risk assessment platform combining a **Streamlit UI**, an authenticated **FastAPI inference API**, **PostgreSQL** (with SQLite local test fallback), **MLflow** experiment tracking, **Prometheus + Grafana** observability, **Kubernetes** manifests, and **Terraform** IaC. It evaluates 24 binary symptom indicators across 10 disease categories using a calibrated soft-voting ensemble with clinical safety guards and red-flag rules.

---

## 🌟 Key Features

- **Tri-Model Calibrated Soft-Voting Ensemble (`model.py`):** Combines Logistic Regression, Random Forest, and SVC wrapped in 5-fold Platt (`sigmoid`) calibration (`CalibratedClassifierCV`), evaluated with multiclass Brier Score, Log Loss, and 10-bin ECE.
- **Clinical Safety Guards (`explain.py`, `precautions.py`):**
  - **Weak-Input Guard:** Returns `"Not enough information"` if fewer than 2 symptoms are selected or ensemble confidence falls below `40%`.
  - **Emergency Red-Flag Rules:** 8 deterministic cardiac/respiratory rules surface emergency warnings regardless of model confidence.
  - **LOSO Explainability & Precautions:** Leave-One-Symptom-Out attribution plus standardized safety guidance and downloadable sanitized PDF reports (`report.py`).
- **Dual-Backend Auth & Rate Limiting (`auth.py`):**
  - Parameterized **PostgreSQL** (`DATABASE_URL`) for multi-replica Kubernetes/Compose deployments, with automatic **SQLite** (`data/app.db`) fallback for isolated local tests.
  - Salted `bcrypt` password hashing (>= 8 characters) and DB-backed login lockout (`5` failed tries -> `300s` cooldown).
- **Authenticated REST API & Observability (`api.py`, `monitoring/`):**
  - FastAPI endpoints: `GET /health`, `GET /ready`, `GET /metrics`, and Bearer-authenticated `POST /predict` sharing the exact same inference, red-flag, weak-input, and precautions logic as the UI.
  - Structured zero-PII JSON logs and Prometheus metrics (`predict_requests_total`, `predict_latency_seconds`, `predict_confidence`, `predict_disease_total`, `predict_low_confidence_total`, `feature_drift_score`) wired to an auto-provisioned Grafana dashboard and 4 alert rules.
- **Cloud-Native Deployment & Security (`k8s/`, `terraform/`, `.github/workflows/ci.yml`):**
  - Multi-stage non-root (`UID 1001`) slim containers for both UI (`Dockerfile`) and API (`Dockerfile.api`).
  - Kubernetes manifests (`Deployment`, `Service`, sticky-session `Ingress`, `ConfigMap`, `Secret` template, readiness/liveness probes, resource limits, `HorizontalPodAutoscaler`) validated in a `kind` cluster in CI.
  - Low-cost AWS Lightsail Terraform configuration (`terraform/`, never auto-applied).

---

## 🏛️ System Architecture

```mermaid
flowchart LR
    User["User / API Client"] -->|HTTPS / Sticky Cookie| Ingress["NGINX Ingress (k8s/ingress.yaml)"]
    Ingress -->|"/"| UI["Streamlit UI x2..6 (app.py)"]
    Ingress -->|"/api/*"| API["FastAPI Service x2..6 (api.py)"]

    subgraph SharedCore ["Shared Inference & Safety Core"]
        UI & API --> Guards["Red-Flag & Weak-Input Guards (explain.py)"]
        UI & API --> Ensemble["Calibrated LR + RF + SVC (model.py)"]
        UI & API --> Precautions["Care Guidance (precautions.py)"]
    end

    UI & API -->|"DATABASE_URL (Parameterized SQL)"| DB[("PostgreSQL 16 (or SQLite local)")]
    API -->|"/metrics (Zero PII)"| Prom["Prometheus"]
    Prom --> Graf["Grafana Dashboard & 4 Alerts"]
    Train["train.py (CI / Docker Build)"] -->|"Macro F1 >= 0.90 Gate"| Models["models/models.joblib"]
    Train --> MLflow[("MLflow Registry (mlflow.db)")]
```

---

## ⚡ One-Command Setup

### Option 1: Full Docker Compose Stack (UI + API + PostgreSQL + Prometheus + Grafana)
```bash
cp .env.example .env && docker compose up --build
```
- **Streamlit UI:** `http://localhost:8501` (`/_stcore/health`)
- **FastAPI Service:** `http://localhost:8000` (`GET /health`, `GET /ready`, `GET /metrics`, `POST /predict`)
- **Prometheus:** `http://localhost:9090`
- **Grafana:** `http://localhost:3000` (auto-provisioned dashboard `Multi-Disease Detection API` & alerts)

### Option 2: Kubernetes Deployment (`k8s/`)
```bash
kubectl apply -f k8s/namespace.yaml && kubectl -n multi-disease create secret generic app-secrets --from-literal=POSTGRES_USER=appuser --from-literal=POSTGRES_PASSWORD='<strong-password>' --from-literal=DATABASE_URL='postgresql://appuser:<strong-password>@postgres:5432/multi_disease' --from-literal=API_KEY='<strong-api-key>' && kubectl apply -k k8s/
```

### Option 3: Local Python Development (Python 3.13, SQLite)
```bash
pip install -r requirements-dev.txt && python train.py --force && streamlit run app.py
```
Run the API alongside the UI:
```bash
export API_KEY="your-secret-token"
uvicorn api:app --host 0.0.0.0 --port 8000
```

---

## 📊 Measured Model Performance

Real measured numbers from `models/metrics.json` on the cleaned dataset (`N=1,429`; `1,143` train / `286` hold-out test; `CalibratedClassifierCV(method="sigmoid", cv=5)`):

| Model | Hold-out Accuracy | Hold-out Macro F1 | Brier Score | Log Loss | ECE | 5-Fold CV Accuracy (Mean ± Std) | 5-Fold CV Macro F1 (Mean ± Std) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Logistic Regression** | 0.9371 (93.7%) | 0.9382 | 0.1517 | 0.4113 | 0.1474 | 0.9431 ± 0.0091 | 0.9431 ± 0.0088 |
| **Random Forest** | 0.9615 (96.2%) | 0.9625 | 0.0817 | 0.2637 | 0.0911 | 0.9493 ± 0.0093 | 0.9491 ± 0.0092 |
| **SVC** | 0.9650 (96.5%) | 0.9660 | 0.1573 | 0.4733 | 0.2231 | 0.9484 ± 0.0075 | 0.9484 ± 0.0073 |
| **Ensemble (Soft-Voting)** | **0.9615 (96.2%)** | **0.9627** | **0.1139** | **0.3482** | **0.1657** | **0.9510 ± 0.0063** | **0.9511 ± 0.0061** |

*Dataset details: [`DATASET.md`](DATASET.md).*

---

## 📚 Operations, Security & Viva Documentation (`docs/`)

| Document | Contents |
| :--- | :--- |
| [`docs/runbook.md`](docs/runbook.md) | Startup, health/readiness verification, zero-PII log inspection, alert triage, PostgreSQL backup/restore |
| [`docs/rollback.md`](docs/rollback.md) | Immutable GHCR SHA rollback, `kubectl rollout undo`, and atomic MLflow model rollback |
| [`docs/security.md`](docs/security.md) | Threat controls: XSS escaping, PDF sanitization, bcrypt + rate limit, Bearer auth, non-root K8s, CI scanners |
| [`docs/model_card.md`](docs/model_card.md) | Intended use, dataset hygiene, calibration metrics, quality gate, safety guards, limitations |
| [`docs/demo_script.md`](docs/demo_script.md) | Timed 5-minute live presentation script covering UI, API, Grafana, CI/CD, and Kubernetes |
| [`docs/viva_qa.md`](docs/viva_qa.md) | Likely DevOps/MLOps viva questions with codebase-grounded answers |
| [`docs/rubric_mapping.md`](docs/rubric_mapping.md) | Full requirement-to-file mapping table and explicit list of unverified local items |
| [`terraform/README.md`](terraform/README.md) | Low-cost AWS Lightsail IaC validation instructions (kept unapplied pending approval) |

---

## 📸 Screenshots (Capture Spots for Submission)

> [!NOTE]
> Replace each placeholder below with a real screenshot captured from your running Docker Compose / browser session before final submission (never invent metrics or screenshots).

1. **Streamlit Login & Assessment Dashboard (`http://localhost:8501`):**
   `<!-- SCREENSHOT PLACEHOLDER: docs/screenshots/01_streamlit_dashboard.png -->`
2. **Emergency Red-Flag Alert & LOSO Attribution Chart:**
   `<!-- SCREENSHOT PLACEHOLDER: docs/screenshots/02_red_flag_and_loso.png -->`
3. **FastAPI Swagger UI / Authenticated `/predict` Response (`http://localhost:8000/docs`):**
   `<!-- SCREENSHOT PLACEHOLDER: docs/screenshots/03_fastapi_predict.png -->`
4. **Grafana `Multi-Disease Detection API` Dashboard & Alerts (`http://localhost:3000`):**
   `<!-- SCREENSHOT PLACEHOLDER: docs/screenshots/04_grafana_dashboard.png -->`
5. **GitHub Actions Green Pipeline (Lint, Security Scans, Trivy, `kind` Integration):**
   `<!-- SCREENSHOT PLACEHOLDER: docs/screenshots/05_github_actions_ci.png -->`

---

## 🛠️ Verification Commands

```bash
ruff check .
bandit -c pyproject.toml -r .
pip-audit -r requirements.txt
pytest -v --cov=. --cov-report=term-missing --cov-fail-under=80
```

---

## ⚖️ Limitations & Medical Ethics

> [!WARNING]
> **Clinical Decision Support Only — Not a Medical Diagnosis**
>
> 1. **Educational & Prototype Use:** Strictly an engineering prototype, **not** an FDA-cleared diagnostic device.
> 2. **Synthetic Data Context:** Trained on synthetic symptom-disease profiles (`DATASET.md`); real-world prevalence, comorbidities, imaging, and lab results are not modeled.
> 3. **Emergency Care:** Always seek immediate clinical care for chest pain, severe shortness of breath, or collapse.

---

## 📄 License

This project is licensed under the MIT License — see [LICENSE](LICENSE).
