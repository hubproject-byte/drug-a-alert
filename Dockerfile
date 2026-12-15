# API + pipeline image (Python).
#
# One image, two roles (chosen by the command in docker-compose.yml):
#   - pipeline: python -m drug_a_alert.pipeline all   -> cleans data, trains the model
#   - api:      uvicorn drug_a_alert.api.app:app      -> serves predictions
# Using one image guarantees training and serving run the exact same code and
# library versions (no training/serving skew from mismatched environments).

FROM python:3.12-slim AS runtime

# Links the published image to the GitHub repository (required for ghcr.io
# packages pushed by the CI workflow's token to be writable by this repo).
LABEL org.opencontainers.image.source="https://github.com/hubproject-byte/drug-a-alert" \
      org.opencontainers.image.description="Drug A alert: training pipeline and prediction API" \
      org.opencontainers.image.licenses="UNLICENSED"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DRUG_A_ALERT_HOME=/app \
    MPLBACKEND=Agg \
    MPLCONFIGDIR=/tmp/matplotlib

WORKDIR /app

# 1) Dependencies first: this layer is cached until pyproject.toml or the code changes.
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install .

# 2) Configuration and the raw case-study data (the pipeline's input).
COPY params.yaml ./
COPY data/raw ./data/raw

# 3) Run as a non-root user. Folders that become volumes are created here so the
#    volumes inherit the right owner.
RUN useradd --create-home --uid 10001 app \
 && mkdir -p data/interim data/processed data/app models reports deliverables \
 && chown -R app:app /app
USER app

EXPOSE 8000

# Docker restarts/flags the container if /health stops answering.
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/health', timeout=2).status == 200 else 1)"

CMD ["uvicorn", "drug_a_alert.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
