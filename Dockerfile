# ==============================================================================
# Stage 1: Builder - install pinned deps and build calibrated model artifacts
# ==============================================================================
FROM python:3.13-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /build

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY app.py auth.py data.py evaluate_external.py explain.py model.py precautions.py report.py theme.py train.py ./
COPY pro_disease_dataset.csv ./

# Train calibrated ensemble and enforce macro-F1 quality gate at build time
RUN python train.py --force

# ==============================================================================
# Stage 2: Runtime - slim image, non-root user, prebuilt models, health check
# ==============================================================================
FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    APP_DB_PATH="/app/data/app.db"

WORKDIR /app

# Install DejaVu Unicode fonts for fpdf2 non-Latin PDF generation
RUN apt-get update && apt-get install -y --no-install-recommends \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

# Create non-root system user and group with explicit numeric UID/GID (for K8s runAsNonRoot)
RUN groupadd --system --gid 1001 appgroup && useradd --system --uid 1001 --gid appgroup --create-home appuser

# Copy virtual environment and pre-trained model artifacts from builder
COPY --from=builder /opt/venv /opt/venv
COPY --from=builder /build/models /app/models

# Copy application runtime files
COPY app.py auth.py data.py evaluate_external.py explain.py model.py precautions.py report.py theme.py train.py ./
COPY pro_disease_dataset.csv ./
COPY .streamlit ./.streamlit
COPY assets ./assets

# Prepare persistent data directory owned by non-root user
RUN mkdir -p /app/data && chown -R appuser:appgroup /app

USER appuser

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health')" || exit 1

CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
