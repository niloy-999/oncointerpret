# Build from the REPOSITORY ROOT:  docker build -f apps/api/Dockerfile .
FROM python:3.12-slim-bookworm AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PYTHONPATH=/app:/app/apps/api
RUN apt-get update && apt-get install -y --no-install-recommends bcftools curl && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY apps/api/requirements.txt apps/api/requirements.txt
RUN pip install -r apps/api/requirements.txt
COPY pipeline pipeline
COPY reports reports
COPY datasets datasets
COPY apps/api apps/api
RUN useradd --system --uid 10001 --home /app onco && mkdir -p /app/data /app/apps/api/data/storage && chown -R onco /app/data /app/apps/api/data
USER onco
WORKDIR /app/apps/api
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --retries=5 CMD curl -fsS http://localhost:8000/health || exit 1
CMD ["sh", "-c", "alembic upgrade head && python -m app.seed --demo && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
