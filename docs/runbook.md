# Operational Runbook

## 1. Local & Container Stack Startup
- **Local Python (SQLite):**
  ```bash
  python train.py --force
  streamlit run app.py
  # In a second terminal:
  export API_KEY="your-local-token"
  uvicorn api:app --host 0.0.0.0 --port 8000
  ```
- **Docker Compose (UI + API + PostgreSQL + Prometheus + Grafana):**
  ```bash
  cp .env.example .env
  # Edit .env to set API_KEY and GRAFANA_ADMIN_PASSWORD if exposing beyond localhost
  docker compose up --build -d
  ```
- **Kubernetes (`k8s/`):**
  ```bash
  kubectl apply -f k8s/namespace.yaml
  kubectl -n multi-disease create secret generic app-secrets \
    --from-literal=POSTGRES_USER=appuser \
    --from-literal=POSTGRES_PASSWORD='<strong-password>' \
    --from-literal=DATABASE_URL='postgresql://appuser:<strong-password>@postgres:5432/multi_disease' \
    --from-literal=API_KEY='<strong-api-key>'
  kubectl apply -k k8s/
  ```

## 2. Health & Readiness Verification
| Target | Endpoint / Command | Expected Output |
| :--- | :--- | :--- |
| Streamlit UI | `curl -fsS http://127.0.0.1:8501/_stcore/health` | `ok` (HTTP 200) |
| FastAPI Liveness | `curl -fsS http://127.0.0.1:8000/health` | `{"status":"ok"}` (HTTP 200) |
| FastAPI Readiness | `curl -fsS http://127.0.0.1:8000/ready` | `{"status":"ready", ...}` (HTTP 200, or 503 if `models/` missing) |
| Prometheus Target | `http://localhost:9090/targets` | `disease-api` state `UP` |
| Grafana UI | `http://localhost:3000` | Dashboard `Multi-Disease Detection API` populated |
| K8s Pods | `kubectl -n multi-disease get pods,hpa,ingress` | All pods `Running` & `READY` |

## 3. Inspecting Logs (Zero-PII JSON Format)
`api.py` emits single-line JSON logs without patient names, ages, usernames, or symptom lists:
```bash
# Docker Compose
docker compose logs -f api app postgres
# Kubernetes
kubectl -n multi-disease logs -l app=disease-api --tail=100
```
Expected log fields: `ts`, `level`, `logger`, `msg`, `request_id`, `latency_ms`, `status`, `endpoint`.

## 4. Alert Triage (`monitoring/grafana/provisioning/alerting/rules.yml`)
1. **High Error Rate (`> 5%` over 5m):** Inspect `api` JSON logs filtered by `"status": "error"` or HTTP 5xx; check `/ready` and model artifact presence in `/app/models`.
2. **High P95 Latency (`> 2s` over 5m):** Check pod CPU throttling (`kubectl top pods -n multi-disease`) and HPA scaling (`kubectl get hpa -n multi-disease`). Note: LOSO attribution runs `N` model passes where `N = len(selected)`.
3. **Low-Confidence Rate Spike (`> 20%` below `0.70`):** Inspect input quality (`weak_input` rate) and `feature_drift_score`; confirm no schema mismatch on client symptom names.
4. **Input Drift High (`feature_drift_score > 2.0`):** Indicates incoming requests report > 2× the `6.0952` baseline symptom count. Validate upstream client payloads and schedule offline retraining check.

## 5. PostgreSQL Backup & Restore
- **Backup (Docker Compose):**
  ```bash
  docker compose exec postgres pg_dump -U appuser multi_disease > backup_$(date +%F).sql
  ```
- **Restore (Docker Compose):**
  ```bash
  cat backup_YYYY-MM-DD.sql | docker compose exec -T postgres psql -U appuser -d multi_disease
  ```
