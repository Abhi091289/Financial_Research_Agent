# One image for the whole project: React frontend + FastAPI backend + FinBERT (CPU).
#   docker build -t finance-research .
#   docker run -p 8000:8000 finance-research        ->  open http://localhost:8000

# ---- Stage 1: build the React app
FROM node:20-slim AS frontend
WORKDIR /app
# (no lockfile is copied - see .dockerignore - so npm picks the right native packages for Linux)
COPY frontend/package.json ./
RUN npm install --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- Stage 2: Python backend that also serves the built frontend
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HOME=/home/app \
    HF_HOME=/home/app/.cache/huggingface \
    STATIC_DIR=/app/static

# Non-root user (yfinance and Hugging Face both write cache files to $HOME)
RUN useradd --create-home --home-dir /home/app app
WORKDIR /app

# CPU-only PyTorch first (~10x smaller than the default CUDA build), then the rest.
# requirements.txt asks for torch>=2.2, which the CPU build already satisfies.
COPY requirements.txt .
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu \
 && pip install -r requirements.txt

# Download FinBERT at build time, so containers start without fetching ~440 MB.
RUN python -c "from transformers import pipeline; pipeline('sentiment-analysis', model='ProsusAI/finbert')" \
 && chown -R app:app /home/app

COPY research ./research
COPY --from=frontend /app/dist ./static
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/api/health', timeout=4)"

# Hosts such as Render / Railway / Cloud Run set $PORT; default to 8000 locally.
CMD ["sh", "-c", "uvicorn research.api:app --host 0.0.0.0 --port ${PORT:-8000}"]
