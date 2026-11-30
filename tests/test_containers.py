"""
Container configuration validation tests for Phase 2.
Verifies multi-stage Dockerfile, non-root user, healthcheck, .dockerignore,
docker-compose.yml persistent volume, and .env.example hygiene.
"""

import os
import re


def test_dockerfile_multistage_nonroot_healthcheck():
    with open("Dockerfile", "r", encoding="utf-8") as f:
        content = f.read()

    # Multi-stage slim Python 3.13 build
    assert re.search(r"FROM\s+python:3\.13-slim\s+AS\s+builder", content)
    assert re.search(r"FROM\s+python:3\.13-slim\s+AS\s+runtime", content)
    assert "train.py --force" in content
    assert "COPY --from=builder /opt/venv /opt/venv" in content
    assert "COPY --from=builder /build/models /app/models" in content

    # Non-root user
    assert "useradd" in content
    assert re.search(r"^USER\s+appuser\b", content, flags=re.MULTILINE)

    # Streamlit health check
    assert "HEALTHCHECK" in content
    assert "/_stcore/health" in content


def test_dockerignore_excludes_sensitive_and_generated_files():
    with open(".dockerignore", "r", encoding="utf-8") as f:
        lines = {line.strip() for line in f if line.strip() and not line.strip().startswith("#")}

    for expected in (".git", ".venv", "data", "*.db", "models", "mlruns", "mlartifacts", ".env"):
        assert expected in lines, f"{expected} must be excluded in .dockerignore"
    assert "!.env.example" in lines


def test_docker_compose_persistent_volume_and_healthcheck():
    with open("docker-compose.yml", "r", encoding="utf-8") as f:
        content = f.read()

    assert "app_data:/app/data" in content
    assert re.search(r"^volumes:\s*\n\s+app_data:", content, flags=re.MULTILINE)
    assert "/_stcore/health" in content
    assert "8501" in content


def test_env_example_exists_without_secrets():
    assert os.path.exists(".env.example")
    with open(".env.example", "r", encoding="utf-8") as f:
        content = f.read()

    assert "APP_DB_PATH=/app/data/app.db" in content
    assert "STREAMLIT_SERVER_PORT=8501" in content
    assert "MIN_ENSEMBLE_MACRO_F1=0.90" in content
    # Ensure no placeholder passwords/tokens leaked
    assert "password=" not in content.lower()
    assert "secret=" not in content.lower()
