


# builder ──────────────────────────────────────────────────────────

FROM python:3.12-slim AS builder

WORKDIR /app


RUN apt-get update && apt-get install -y --no-install-recommends \
  build-essential \
  libffi-dev \
  libxml2-dev \
  libxslt1-dev \
  libjpeg-dev \
  libssl-dev \
  && rm -rf /var/lib/apt/lists/*


RUN pip install uv --no-cache-dir


COPY pyproject.toml ./


RUN uv sync --no-dev


# runtime ───────────────────────────────────────────────────────────

FROM python:3.12-slim AS runtime

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
  libcairo2 \
  libpango-1.0-0 \
  libpangocairo-1.0-0 \
  libgdk-pixbuf2.0-0 \
  curl \
  && rm -rf /var/lib/apt/lists/*


COPY --from=builder /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH"


COPY agents/      agents/
COPY graph/       graph/
COPY rag/         rag/
COPY models/      models/
COPY api/         api/
COPY dashboard/   dashboard/
COPY templates/   templates/


RUN mkdir -p reports mlflow_tracking rag


RUN useradd --create-home --shell /bin/bash appuser \
  && chown -R appuser:appuser /app
USER appuser

HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
  CMD curl -f http://localhost:8000/health || exit 1

EXPOSE 8000


CMD ["uvicorn", "api.main:app", \
  "--host", "0.0.0.0", "--port", "8000", \
  "--workers", "1", "--timeout-keep-alive", "60"]