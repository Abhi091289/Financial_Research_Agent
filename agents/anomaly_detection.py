"""
agents/anomaly_detection.py
-----------------------------
WHY THIS FILE EXISTS:
The scoring engine's RSI/MACD parameters tell you about momentum, but they
don't flag "something unusual just happened to this stock." This agent
answers that separately: it looks at the raw price/volume history for
statistical outliers (using a rolling Z-score, not the rulebook) and for
single-day crashes, then logs every run to MLflow so there's a permanent,
queryable record of what was flagged and when — useful for checking
whether the detector itself is behaving sensibly over time.

This agent's output (AgentState['anomalies']) feeds the dashboard's
anomaly table and the PDF report; it does not feed into the 100-point
score itself — anomalies are informational, not part of the rulebook.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

MLFLOW_TRACKING_URI = os.getenv("MLFLOW_TRACKING_URI", "mlflow_tracking")

# A single-day move beyond this is flagged as a "Price drop" event
# regardless of what the rolling Z-score says — a 6% crash is worth
# knowing about even in a generally volatile stock where it wouldn't
# stand out statistically.
PRICE_DROP_THRESHOLD = 0.05


def detect_anomalies(state: dict[str, Any]) -> dict[str, Any]:
    """
    LangGraph node — runs after data collection, before scoring. Reads
    OHLCV out of AgentState and returns the same state with an
    `anomalies` list added.
    """
    ohlcv = state.get("price_data", {}).get("ohlcv", {})
    if not ohlcv or "close" not in ohlcv:
        logger.warning("No OHLCV data available for anomaly detection")
        return {**state, "anomalies": []}

    threshold = state.get("anomaly_threshold", 2.5)
    dates = ohlcv["dates"]
    closes = np.array(ohlcv["close"])
    volumes = np.array(ohlcv["volume"])

    anomalies = [
        *_detect_zscore_anomalies(dates, closes, threshold, label="Price Z-score", two_sided=True),
        *_detect_zscore_anomalies(dates, volumes, threshold, label="Volume spike", two_sided=False),
        *_detect_price_drops(dates, closes),
    ]

    _log_to_mlflow(state["ticker"], anomalies, threshold)
    logger.info("Detected %d anomalies for %s", len(anomalies), state["ticker"])

    return {**state, "anomalies": anomalies}


# ═════════════════════════════════════════════════════════════════════════════
# DETECTION METHODS
# ═════════════════════════════════════════════════════════════════════════════

def _detect_zscore_anomalies(
    dates: list[str],
    values: np.ndarray,
    threshold: float,
    label: str,
    two_sided: bool,
) -> list[dict]:
    """
    Shared by both price and volume detection — the only real difference
    between them is whether a move in EITHER direction counts (price can
    spike up or crash down, both are worth flagging) or only one
    direction does (a volume spike is interesting; unusually LOW volume
    isn't, so that case is one-sided).

    Uses a 20-day rolling window so the "normal" range adapts to each
    stock's own recent volatility instead of using one fixed threshold
    for every stock — a highly volatile stock needs a wider band before
    a move counts as anomalous.
    """
    series = pd.Series(values, index=dates)
    rolling_mean = series.rolling(window=20, min_periods=5).mean()
    rolling_std = series.rolling(window=20, min_periods=5).std()

    anomalies = []
    for date, value, mean, std in zip(dates, values, rolling_mean, rolling_std):
        if not std or std <= 0:
            continue
        z = (value - mean) / std
        triggered = abs(z) > threshold if two_sided else z > threshold
        if triggered:
            anomalies.append({
                "date": date,
                "type": label,
                "zscore": round(float(abs(z)), 3),
                "value": round(float(value), 2),
            })
    return anomalies


def _detect_price_drops(dates: list[str], closes: np.ndarray, drop_pct: float = PRICE_DROP_THRESHOLD) -> list[dict]:
    """
    Catches single-day crashes that a 20-day rolling Z-score might miss —
    if a stock has already been falling for a few weeks, a further 5% drop
    might not look statistically unusual against its own recent (already
    depressed) volatility, even though it's still a meaningful event a
    user should see. drop_pct is a parameter (not just the module
    constant) so tests can exercise other thresholds without needing to
    monkeypatch a global.
    """
    anomalies = []
    for i in range(1, len(closes)):
        daily_return = (closes[i] - closes[i - 1]) / closes[i - 1]
        if daily_return < -drop_pct:
            anomalies.append({
                "date": dates[i],
                "type": f"Price drop ({daily_return * 100:.1f}%)",
                # Not a real Z-score — scaled so the severity column in
                # the dashboard sorts sensibly alongside genuine Z-scores
                # (a 10% drop reads as "2.0", roughly matching how
                # unusual a true 2-sigma move would look).
                "zscore": round(abs(daily_return * 20), 3),
                "value": round(float(closes[i]), 2),
            })
    return anomalies


# ═════════════════════════════════════════════════════════════════════════════
# MLFLOW LOGGING
# ═════════════════════════════════════════════════════════════════════════════

def _log_to_mlflow(ticker: str, anomalies: list[dict], threshold: float) -> None:
    """
    Every anomaly detection run gets its own MLflow run, so you can go
    back later and see exactly what was flagged for any ticker on any
    given day — not required for the app to function, so a failure here
    is logged and swallowed rather than breaking the pipeline.
    """
    try:
        import mlflow

        mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
        mlflow.set_experiment("anomaly_detection")

        with mlflow.start_run(run_name=f"{ticker}_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}"):
            mlflow.log_param("ticker", ticker)
            mlflow.log_param("threshold", threshold)
            mlflow.log_metric("anomaly_count", len(anomalies))
            mlflow.log_metric("price_anomalies", sum(1 for a in anomalies if "Price" in a["type"]))
            mlflow.log_metric("volume_anomalies", sum(1 for a in anomalies if "Volume" in a["type"]))
            for i, anomaly in enumerate(anomalies[:20]):  # cap logged metrics to keep runs lightweight
                mlflow.log_metric(f"anomaly_{i}_zscore", anomaly["zscore"])

    except Exception as exc:
        logger.warning("MLflow logging failed (non-fatal): %s", exc)
