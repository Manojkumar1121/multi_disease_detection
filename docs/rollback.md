# Rollback Procedures

## 1. Container Deployment Rollback (Immutable GHCR Commit SHA)
Because `.github/workflows/ci.yml` tags every `main` build with `ghcr.io/<owner>/<repo>:<commit-sha>`, rollbacks never rely on mutable `:latest` tags:

1. Identify the last known-good commit SHA from GitHub Actions or GHCR package history.
2. Pull and start that exact SHA image (PostgreSQL / `app_data` volume persists independently):
```bash
export IMAGE="ghcr.io/<owner>/<repo>:<last-good-sha>"
docker pull "$IMAGE"
docker stop disease-app && docker rm disease-app
docker run -d --name disease-app -p 8501:8501 -v app_data:/app/data "$IMAGE"
curl -fsS http://127.0.0.1:8501/_stcore/health
```

## 2. Kubernetes Rollback (`k8s/`)
- **Undo the latest Deployment rollout immediately:**
  ```bash
  kubectl -n multi-disease rollout undo deployment/disease-ui
  kubectl -n multi-disease rollout undo deployment/disease-api
  kubectl -n multi-disease rollout status deployment/disease-ui
  kubectl -n multi-disease rollout status deployment/disease-api
  ```
- **Pin to a specific historical revision or SHA image:**
  ```bash
  kubectl -n multi-disease rollout history deployment/disease-api
  kubectl -n multi-disease rollout undo deployment/disease-api --to-revision=1
  # Or pin an immutable SHA:
  kubectl -n multi-disease set image deployment/disease-api \
    disease-api=ghcr.io/<owner>/<repo>-api:<last-good-sha>
  ```

## 3. Model Artifact Rollback (`train.py` & MLflow)
- Model binaries are excluded from git and built during CI/Docker image creation (`train.py --force`), guarded by `check_quality_gate()` (`MIN_ENSEMBLE_MACRO_F1 >= 0.90`).
- Every training run logs `model_version` (`v<utc-timestamp>-<dataset-hash8>`), calibration metrics, and `models.joblib` to MLflow (`sqlite:///mlflow.db`).
- Because each container image bundles its own verified `/app/models`, rolling back the container SHA automatically rolls back both code and model weights atomically without touching live user data in PostgreSQL.
