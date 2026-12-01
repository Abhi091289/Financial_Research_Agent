"""FastAPI backend for the dashboard.

    uvicorn research.api:app --reload --port 8000
"""
import logging
import threading
import time
from collections import defaultdict

from fastapi import FastAPI, HTTPException

from .dashboard import to_dashboard
from .macro import macro_indicators
from .pipeline import SymbolNotFound, analyze
from .util import normalize_symbol

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

app = FastAPI(title="Finance Research API")

CACHE_SECONDS = 300                       # yfinance + FinBERT are slow; reuse results for 5 minutes
_cache: dict[str, tuple[float, object]] = {}


_locks: defaultdict[str, threading.Lock] = defaultdict(threading.Lock)


def cached(key: str, produce):
    """Return a fresh cached value, else compute it. The per-key lock makes simultaneous
    identical requests wait for one computation instead of each starting their own."""
    with _locks[key]:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < CACHE_SECONDS:
            return hit[1]
        value = produce()
        _cache[key] = (time.time(), value)
        return value


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/analyze/{ticker}")
def analyze_ticker(ticker: str, news: bool = True):
    """Full dashboard payload for one NSE ticker, e.g. /api/analyze/TCS.NS  (add ?news=false to skip FinBERT)."""
    try:
        symbol = normalize_symbol(ticker)
        return cached(f"{symbol}:{news}", lambda: to_dashboard(analyze(symbol, with_news=news)))
    except SymbolNotFound as exc:
        raise HTTPException(404, str(exc))
    except ValueError as exc:             # invalid symbol, or not enough price history
        raise HTTPException(400, str(exc))
    except Exception as exc:              # network / upstream failure
        logging.getLogger(__name__).exception("analysis failed for %s", ticker)
        raise HTTPException(502, f"Could not analyse {ticker}: {exc}")


@app.get("/api/macro")
def macro():
    return cached("macro", macro_indicators)
