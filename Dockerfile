# ─────────────────────────────────────────────────────────────────────────────
# Financial Research Agent — Dockerfile
# Python 3.12 slim (Python 3.14 not yet in official Docker images;
# use 3.12 for Docker builds — 3.14 runs natively on Windows 11 via uv)
# ─────────────────────────────────────────────────────────────────────────────
FROM python:3.12-slim

WORKDIR /app

# System deps for WeasyPrint + lxml + faiss
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libcairo2 \
    libpango-1.0-0 \
    libpangocairo-1.0-0 \
    libgdk-pixbuf2.0-0 \
    libffi-dev \
    libxml2-dev \
    libxslt1-dev \
    libjpeg-dev \
    libssl-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install uv (fast package manager)
RUN pip install uv --no-cache-dir

# Copy dependency manifest first (Docker cache layer)
COPY pyproject.toml ./

# Install all dependencies
RUN uv sync --no-dev

# Copy source
COPY agents/      agents/
COPY graph/       graph/
COPY rag/         rag/
COPY models/      models/
COPY api/         api/
COPY dashboard/   dashboard/
COPY templates/   templates/

# Runtime directories
RUN mkdir -p reports mlflow_tracking rag

# Healthcheck
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
  CMD curl -f http://localhost:8000/health || exit 1

EXPOSE 8000

CMD ["uv", "run", "uvicorn", "api.main:app", \
     "--host", "0.0.0.0", "--port", "8000", \
     "--workers", "1", "--timeout-keep-alive", "60"]
