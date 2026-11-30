# Multi-Disease Detection & Decision Support System

An intelligent, clinically-informed multi-disease risk assessment application built with Streamlit and scikit-learn. The system evaluates 24 binary symptom indicators to provide calibrated soft-voting ensemble predictions across 10 disease categories, complete with explainability attributions, safety guards, emergency red-flag triggers, and downloadable clinical PDF reports.

---

## 🌟 Key Features

- **Tri-Model Calibrated Soft Voting Ensemble:** Combines Logistic Regression, Random Forest, and Support Vector Classifier (SVC) wrapped in 5-fold Platt (`sigmoid`) probability calibration (`CalibratedClassifierCV`) with soft-voting probability averaging.
- **Explainable Predictions:**
  - **Leave-One-Symptom-Out (LOSO) Attribution:** Dynamically identifies and ranks which specific symptoms drove the top prediction based on marginal probability drops.
  - **Differential Candidate Visualizations:** Real-time horizontal bar charts (Altair) displaying the top 3 disease candidates with confidence levels.
- **Clinical Safety Guards:**
  - **Weak-Input Guard:** Halts predictions and displays a safe guidance message ("Not enough information") if fewer than 2 symptoms are reported or ensemble confidence falls below 40%.
  - **Emergency Red-Flag Rules:** Hardcoded critical symptom rules (e.g., chest pain with shortness of breath or diaphoresis) trigger prominent emergency medical alerts regardless of model confidence.
- **Robust Authentication & Storage:**
  - Parameterized SQLite backend (`data/app.db`) isolating assessments per authenticated user.
  - Salted `bcrypt` password hashing with minimum length enforcement (>= 8 characters) and SQLite-backed login rate limiting (5 failed attempts -> 300s lockout).
  - Secure CSV export via direct browser download with sanitized filenames and no server-side file pollution.
- **MLOps Tracking & Quality Gate:**
  - Inference-only Streamlit app loading pre-built model artifacts from `models/`.
  - Local MLflow experiment tracking (`sqlite:///mlflow.db`) logging parameters, calibration metrics, version tags, and model artifacts.
  - Automated quality gate failing the training pipeline if ensemble hold-out macro F1 drops below `0.90`.
- **Actionable Precautions & PDF Export:**
  - Standardized general safety guidance and "When to Seek Care" triggers for all 10 diseases.
  - Downloadable comprehensive clinical PDF summary report (`fpdf2`).
- **Interactive History Analytics:**
  - In-app longitudinal analytics illustrating most frequent predictions and reported symptoms.

---

## 🏛️ System Architecture

```mermaid
flowchart TD
    User["User / Clinician"] --> Auth["Authentication (auth.py / bcrypt)"]
    Auth --> App["Streamlit UI (app.py)"]
    
    subgraph Pipeline ["Inference & Safety Pipeline"]
        App --> Guard["Safety Guards (explain.py)"]
        Guard -->|"Check Red Flags"| RedFlag["Emergency Alerts"]
        Guard -->|"Weak Input Check"| WeakGuard["Not Enough Information"]
        
        App --> Ensemble["Soft-Voting Ensemble (model.py)"]
        Ensemble --> LR["Logistic Regression"]
        Ensemble --> RF["Random Forest"]
        Ensemble --> SVC["Support Vector Classifier"]
        
        Ensemble --> LOSO["LOSO Symptom Attribution (explain.py)"]
        Ensemble --> Precautions["Precautions & Guidance (precautions.py)"]
    end
    
    Pipeline --> PDF["PDF Report Generator (report.py)"]
    Pipeline --> DB[("SQLite Database (data/app.db)")]
    DB --> Analytics["History Analytics (Altair)"]
```

---

## 🔬 Dataset Hygiene & Rigorous Evaluation

The bundled dataset (`pro_disease_dataset.csv`) underwent rigorous cleaning to eliminate synthetic data artifacts:
- **Exact Duplicates Removed:** 520 rows (26.0%) dropped.
- **Conflicting Patterns Removed:** 25 symptom patterns mapped to multiple distinct diseases (51 rows) detected and removed.
- **Data Leakage Prevention:** Asserted 0% feature overlap between training (80%) and hold-out test (20%) partitions.

For complete details on the synthetic data characteristics and external validation scripts, refer to [`DATASET.md`](DATASET.md).

---

## 📊 Measured Model Performance

Real measured numbers extracted from `models/metrics.json` on the cleaned dataset (N=1,429; calibrated with `CalibratedClassifierCV(method="sigmoid", cv=5)`):

| Model | Hold-out Accuracy | Hold-out Macro F1 | Brier Score | Log Loss | ECE | 5-Fold CV Accuracy (Mean ± Std) | 5-Fold CV Macro F1 (Mean ± Std) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Logistic Regression** | 0.9371 (93.7%) | 0.9382 | 0.1517 | 0.4113 | 0.1474 | 0.9431 ± 0.0091 | 0.9431 ± 0.0088 |
| **Random Forest** | 0.9615 (96.2%) | 0.9625 | 0.0817 | 0.2637 | 0.0911 | 0.9493 ± 0.0093 | 0.9491 ± 0.0092 |
| **SVC** | 0.9650 (96.5%) | 0.9660 | 0.1573 | 0.4733 | 0.2231 | 0.9484 ± 0.0075 | 0.9484 ± 0.0073 |
| **Ensemble (Soft-Voting)** | **0.9615 (96.2%)** | **0.9627** | **0.1139** | **0.3482** | **0.1657** | **0.9510 ± 0.0063** | **0.9511 ± 0.0061** |

*Evaluation methodology: 5-Fold Stratified Cross-Validation on training split (`N=1,143`), evaluated on an independent 20% stratified hold-out test set (`N=286`) with zero feature leakage. Multiclass Brier Score, Log Loss, and 10-bin Expected Calibration Error (ECE) measure probability calibration (lower is better).*

---

## 🚀 Setup & Installation

### 1. Clone the Repository
```bash
git clone https://github.com/Manojkumar1121/multi_disease_detection.git
cd multi_disease_detection
```

### 2. Install Dependencies (Python 3.13)
```bash
pip install -r requirements.txt
# For running tests / development:
pip install -r requirements-dev.txt
```

### 3. Build Models & Run Application
Model binaries are not committed to git; build them locally first (also enforced in CI and Docker):
```bash
python train.py --force
streamlit run app.py
```

### 4. Docker & Docker Compose (Recommended)
Run the full stack (Streamlit UI, FastAPI inference API, Prometheus, and Grafana) from a fresh clone using multi-stage non-root containers:
```bash
# Customize environment variables (set API_KEY and GRAFANA_ADMIN_PASSWORD)
cp .env.example .env

docker compose up --build
```
Services exposed:
- **Streamlit UI:** `http://localhost:8501` (`/_stcore/health`)
- **FastAPI Service:** `http://localhost:8000` (`GET /health`, `GET /ready`, `GET /metrics`, authenticated `POST /predict`)
- **Prometheus:** `http://localhost:9090` (scrapes `/metrics` every 15s)
- **Grafana:** `http://localhost:3000` (auto-provisioned Prometheus datasource, dashboard `Multi-Disease Detection API`, and 4 alert rules for high error rate, P95 latency > 2s, low-confidence spike, and input drift)

### 5. REST API & Observability (`api.py`)
Run the FastAPI service standalone with:
```bash
export API_KEY="your-secret-token"
uvicorn api:app --host 0.0.0.0 --port 8000
```
Call `/predict` with a Bearer token (shares `explain.py`, `model.py`, and `precautions.py` with the UI; logs structured JSON with zero PII or raw symptoms):
```bash
curl -X POST http://localhost:8000/predict \
  -H "Authorization: Bearer $API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"symptoms": ["fever", "cough", "fatigue"]}'
```

---

## 🔐 CI/CD, Security Scanning & Rollback

### Automated Pipeline (`.github/workflows/ci.yml`)
1. **Lint, Quality Gate & Tests (`lint-and-test`):** Runs `ruff check .`, builds models via `python train.py --force` (enforcing `MIN_ENSEMBLE_MACRO_F1 >= 0.90`), and runs `pytest --cov=. --cov-fail-under=80`.
2. **Security & Secret Scans (`security-scans`):** Runs `pip-audit -r requirements.txt`, `bandit -c pyproject.toml -r .`, and `gitleaks`.
3. **Container Build, Trivy & Smoke Test (`build-and-scan`):** Builds the multi-stage Docker image, scans it with Trivy (`CRITICAL,HIGH`), and verifies `http://127.0.0.1:8501/_stcore/health`.
4. **Publish & Deploy (`publish-and-deploy` on `main`):** Pushes `ghcr.io/<owner>/<repo>:<git-sha>` and `:latest` to GitHub Container Registry only after all checks pass, then pulls and smoke-tests the published SHA image.

### Local Pre-Commit Hooks & Dependabot
- `.pre-commit-config.yaml` runs `ruff`, `bandit`, `gitleaks`, and YAML/large-file/private-key checks before commits (`pre-commit install`).
- `.github/dependabot.yml` checks `pip`, `docker`, and `github-actions` weekly for updates.

### Rollback Procedure
Because every release to `main` is immutably tagged in GHCR with its full commit SHA (`ghcr.io/<owner>/<repo>:<commit-sha>`), rolling back never relies on mutable `:latest` tags:
1. Identify the last known-good commit SHA from GitHub Actions / GHCR package history.
2. Pull and deploy that exact SHA image on the target host:
```bash
export IMAGE="ghcr.io/<owner>/<repo>:<last-good-sha>"
docker pull "$IMAGE"
docker stop disease-app && docker rm disease-app
docker run -d --name disease-app -p 8501:8501 -v app_data:/app/data "$IMAGE"
curl -fsS http://127.0.0.1:8501/_stcore/health
```
*(Persistent SQLite user/history data remains intact in the `app_data` volume.)*

---

## 🛠️ Model Training & Testing

### Train Models
To retrain models from scratch and regenerate `models/metrics.json`:
```bash
python train.py --force
```

### Run Automated PyTest Suite
Run the full automated test suite verifying data cleaning, leakage prevention, soft-voting probabilities, safety guards, auth round-trips, and precautions:
```bash
pytest
```

### Evaluate On External Dataset
Evaluate an external CSV dataset:
```bash
python evaluate_external.py path/to/dataset.csv
```

---

## 📸 Screenshots

*(Placeholder section for application interface and decision-support views)*

- **Dashboard & Differential View:** `[Add screenshot of prediction dashboard and Altair top 3 candidates]`
- **LOSO Feature Attribution:** `[Add screenshot of leave-one-symptom-out impact bar chart]`
- **Emergency Red-Flag Alert:** `[Add screenshot of critical cardiac alert]`
- **History & Analytics:** `[Add screenshot of assessment history and trends]`

---

## ⚖️ Limitations & Medical Ethics

> [!WARNING]
> **Clinical Decision Support Only — Not a Medical Diagnosis**
>
> 1. **Educational & Prototype Use:** This tool is designed strictly as an engineering research demonstrator and educational decision-support prototype. It is **not** an FDA-cleared diagnostic device.
> 2. **Synthetic Data Context:** As documented in `DATASET.md`, the dataset exhibits synthetic characteristics with near-uniform disease distributions. Real-world epidemiology exhibits disparate prevalence rates and comorbidities.
> 3. **Clinician In The Loop:** Automated statistical models cannot replace certified clinicians, physical exams, imaging, or laboratory diagnostic bloodwork.
> 4. **Emergency Care:** If experiencing severe symptoms (acute chest pain, respiratory arrest, loss of consciousness), seek immediate emergency medical care.

---

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
