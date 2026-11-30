# Rubric Mapping & Verification Gaps

> [!NOTE]
> The prompt's `<paste rubric here>` slot was left empty, so this table maps every concrete deliverable across Phases 1–5 and Final Deliverables to its implementing files, test proofs, and verified vs. unverified status.

| Requirement | Implementing File(s) | Proof / Test | Status |
| :--- | :--- | :--- | :--- |
| **Phase 1: Inference-only app (no CSV overwrite)** | `app.py` | `tests/test_evaluation.py::test_app_is_inference_only_and_preserves_models` | Verified |
| **Phase 1: HTML escaping & dead link removal** | `theme.py`, `app.py` | `tests/test_security.py` | Verified |
| **Phase 1: PDF filename sanitization & non-Latin fonts** | `report.py` | `tests/test_precautions.py::test_sanitize_filename`, `test_pdf_report_non_latin_patient_names` | Verified |
| **Phase 1: Login rate limiting (5 tries / 300s lockout)** | `auth.py`, `app.py` | `tests/test_auth.py::test_login_rate_limiting_and_lockout` | Verified |
| **Phase 1: Real probability calibration + metrics** | `model.py`, `README.md` | `tests/test_evaluation.py::test_calibrated_models_wrapped` | Verified |
| **Phase 1: Pinned Python 3.13 & split dev deps** | `.python-version`, `requirements.txt`, `requirements-dev.txt` | `pip-audit -r requirements.txt` (0 vulns) | Verified |
| **Phase 1: MLflow tracking, versioning & F1 quality gate** | `train.py` | `tests/test_evaluation.py::test_quality_gate_passes_and_fails`, `test_train_pipeline_mlflow_isolated` | Verified |
| **Phase 1: Exclude model binaries; build on fresh clone** | `.gitignore`, `tests/conftest.py` | `ensure_model_artifacts` fixture + `.gitignore` | Verified |
| **Phase 2: Multi-stage slim Dockerfile, non-root, healthcheck** | `Dockerfile`, `.dockerignore` | `tests/test_containers.py` | Verified statically |
| **Phase 2: Docker Compose + volume + `.env.example`** | `docker-compose.yml`, `.env.example` | `tests/test_containers.py` | Verified statically |
| **Phase 3: CI (ruff, pytest >=80%, pip-audit, bandit, gitleaks, Trivy, GHCR SHA deploy)** | `.github/workflows/ci.yml`, `pyproject.toml` | Local `ruff`, `bandit`, `pip-audit`, `pytest --cov` | Verified locally (CI runners execute Trivy/gitleaks/GHCR on GitHub) |
| **Phase 3: Dependabot & pre-commit config** | `.github/dependabot.yml`, `.pre-commit-config.yaml` | `pre-commit validate-config` | Verified |
| **Phase 4: FastAPI `/predict`, `/health`, `/ready`, `/metrics` + Bearer auth** | `api.py` | `tests/test_api.py` | Verified |
| **Phase 4: Prometheus, Grafana dashboard, 4 alert rules, zero-PII JSON logs** | `docker-compose.yml`, `Dockerfile.api`, `monitoring/**`, `api.py` | `tests/test_api.py`, YAML/JSON parse validation | Verified via `TestClient` & config checks |
| **Phase 5: PostgreSQL backend + SQLite test fallback** | `auth.py`, `docker-compose.yml` | `tests/test_auth.py` (SQLite + mocked `psycopg` Postgres tests) | Unit-tested |
| **Phase 5: K8s Deployment, Service, sticky Ingress, ConfigMap, Secret template, probes, limits, HPA** | `k8s/*.yaml` | `tests/test_k8s_and_iac.py`, YAML validation | Verified statically; live `kind` job added in CI |
| **Phase 5: `kind` cluster CI test & low-cost Terraform (not applied)** | `.github/workflows/ci.yml`, `terraform/*.tf` | `tests/test_k8s_and_iac.py`, CI `k8s-kind-and-terraform` job | Defined; not executed locally |
| **Deliverables: README (diagram, setup, badges, screenshot spots) & `docs/`** | `README.md`, `docs/*.md` | `tests/test_k8s_and_iac.py` | Verified |

## Honest Gaps & What Was Not Verified Locally
1. **Docker & Compose runtime:** Docker Desktop / Compose plugin was inactive on this Windows host, so `docker compose up --build`, container health probes, live Prometheus scraping, and live Grafana UI rendering were not run locally (verified statically and wired into CI).
2. **Kubernetes `kind` cluster & Trivy/Gitleaks/GHCR push:** Configured in `.github/workflows/ci.yml`, not executed locally because `kind`, `kubectl`, and Docker daemon are unavailable on this host.
3. **Terraform execution:** Written for AWS Lightsail (`terraform/`), never `terraform apply`-ed (to avoid creating paid AWS resources without approval); `terraform` CLI binary is not installed locally, so `terraform fmt`/`validate` runs in CI.
4. **Live PostgreSQL server:** `auth.py` PostgreSQL path is verified in unit tests with a mocked `psycopg` connection; live PostgreSQL container integration runs via `docker-compose.yml` / CI `kind`.
5. **Real UI Screenshots:** Marked with explicit placeholders in `README.md` because no headless browser / live Docker UI screenshots were captured; no fabricated screenshots are included.
6. **Streamlit UI tests:** Exercised via `_FakeStreamlit` harness (`tests/test_app_and_cli.py`) rather than live Selenium/Playwright because Streamlit's `AppTest` hung in the Windows environment.
