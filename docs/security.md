# Security Architecture & Threat Controls

## 1. Application & Inference Hardening
- **Inference-Only Runtime (`app.py`, `api.py`):** Removed CSV upload/retraining from the UI so untrusted user files cannot overwrite `models/models.joblib` or poison predictions.
- **XSS / HTML Injection Mitigation (`theme.py`):** All dynamic text (`username`, header titles, hero banners, auth card titles) passes through `html.escape()` before rendering HTML.
- **PDF Path Traversal & Unicode Safety (`report.py`):** `sanitize_filename()` strips path separators and unsafe characters before generating `Clinical_Report_<name>.pdf` and CSV exports; `safe_text()` + bundled Unicode font discovery avoids FPDF crashes on non-Latin characters.

## 2. Authentication, Rate Limiting & API Access Control
- **Password Storage (`auth.py`):** Salted `bcrypt` hashing (`bcrypt.gensalt()`) with `MIN_PASSWORD_LENGTH = 8` and normalized lowercase usernames.
- **Brute-Force Lockout (`auth.py`):** Database-backed `login_attempts` tracking enforces `MAX_LOGIN_ATTEMPTS = 5` and `LOCKOUT_SECONDS = 300` across both SQLite and PostgreSQL backends.
- **SQL Injection Defense (`auth.py`):** All database reads/writes (`users`, `assessments`, `login_attempts`) use parameterized queries (`?` on SQLite, `%s` on PostgreSQL).
- **API Endpoint Authentication (`api.py`):** `POST /predict` requires an HTTP `Authorization: Bearer <token>` header validated against `API_KEY` using constant-time `secrets.compare_digest()`. Missing/invalid tokens return `401`; unconfigured `API_KEY` fails closed with `503`.

## 3. Privacy & Zero-PII Observability (`api.py`)
- `PredictRequest` accepts symptom identifiers (and optional ignored `age` for schema compatibility) with **no patient name or username**.
- Structured JSON logs record only `ts`, `level`, `logger`, `msg`, `request_id` (UUID4), `latency_ms`, `status`, and `endpoint`.
- Prometheus metrics (`predict_requests_total`, `predict_latency_seconds`, `predict_confidence`, `predict_disease_total`, `predict_low_confidence_total`, `feature_drift_score`) never include patient names, ages, usernames, or raw symptom combinations in labels.
- Tested automatically in `tests/test_api.py::TestPredictValid::test_predict_structured_json_logs_contain_no_pii`.

## 4. Container, Kubernetes & Supply-Chain Security
- **Non-Root Containers (`Dockerfile`, `Dockerfile.api`):** Both runtime images run as non-root `appuser` (UID `1001`, GID `1001`) on slim `python:3.13-slim` bases.
- **Kubernetes Pod Hardening (`k8s/app-deployment.yaml`, `k8s/api-deployment.yaml`):** `runAsNonRoot: true`, `runAsUser: 1001`, `allowPrivilegeEscalation: false`, `capabilities.drop: ["ALL"]`, `seccompProfile: RuntimeDefault`, CPU/memory limits, and explicit `Secret` template (`k8s/secret.example.yaml`, excluded from Kustomize apply).
- **Automated Scanners (`.github/workflows/ci.yml`, `.pre-commit-config.yaml`):**
  - `ruff` (linting)
  - `bandit` (Python SAST, 0 issues)
  - `pip-audit` (CVE scan on pinned `requirements.txt`, 0 known vulnerabilities)
  - `gitleaks` (secret detection on git history)
  - `Trivy` (`CRITICAL,HIGH` CVE gate on both UI and API images)
  - `Dependabot` (`.github/dependabot.yml` weekly pip/docker/actions updates)
