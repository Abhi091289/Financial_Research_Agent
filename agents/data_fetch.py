"""
agents/data_fetch.py
---------------------
WHY THIS FILE EXISTS:
This is the only agent that talks to yfinance. Every other agent (the
scoring engine, the portfolio agent, the dashboard) reads the dict this
file returns — none of them call yfinance directly. That means if Yahoo
ever changes their API, or we swap to a different data provider, this is
the only file that needs to change.

It does three jobs:
  1. Turn a bare ticker like "TCS" into something yfinance understands
     for the Indian market ("TCS.NS"), with a BSE fallback.
  2. Compute the technical indicators the scoring engine needs (RSI,
     MACD, 200-day moving average, volume pattern) from raw price history.
  3. Fetch live Indian macro context (Nifty 50, VIX, USD/INR) with no
     API key required — everything here comes from yfinance's index
     and currency tickers, which are free and don't need registration.
"""

from __future__ import annotations

import logging
from typing import Any

import numpy as np
import pandas as pd
import yfinance as yf

logger = logging.getLogger(__name__)

# Suffixes that mean "this ticker is already fully qualified" — don't
# touch it. Anything else gets .NS appended (see _resolve_ticker).
INDIAN_EXCHANGES = {".NS", ".BO"}

# yfinance doesn't give us a peer-average P/E, and Section 1 Rule F5 needs
# one to score valuation. These are rough Indian-market sector averages —
# good enough to flag "expensive vs its own sector" without needing a
# separate paid data source just for this one number.
INDIA_SECTOR_PE = {
    "Technology": 28.0, "Financial Services": 18.0, "Consumer Cyclical": 35.0,
    "Consumer Defensive": 40.0, "Healthcare": 30.0, "Energy": 12.0,
    "Basic Materials": 14.0, "Industrials": 22.0, "Real Estate": 25.0,
    "Utilities": 16.0, "Communication Services": 24.0, "Auto": 20.0,
    "Metals": 10.0, "Pharma": 28.0, "FMCG": 45.0, "IT": 25.0,
    "Banking": 15.0, "NBFC": 20.0,
}

# Banks/NBFCs are scored on Capital Adequacy Ratio instead of D/E — see
# the comment in scoring_engine._check_veto for why. This set is how we
# decide which sector a stock falls into for that purpose.
FINANCIAL_SECTORS = {"Financial Services", "Banking", "NBFC", "Insurance"}


async def fetch_data(state: dict[str, Any]) -> dict[str, Any]:
    """
    LangGraph node entry point. Reads ticker/period/include_macro out of
    AgentState and returns the price_data + macro_data keys that the
    scoring engine, dashboard, and PDF report all depend on.
    """
    ticker = _resolve_ticker(state["ticker"])
    period = state.get("period", "3mo")

    return {
        "price_data": _fetch_all_data(ticker, period),
        "macro_data": _fetch_india_macro() if state.get("include_macro", True) else {},
    }


# ═════════════════════════════════════════════════════════════════════════════
# TICKER RESOLUTION
# ═════════════════════════════════════════════════════════════════════════════

def _resolve_ticker(ticker: str) -> str:
    """
    Users type "TCS", not "TCS.NS" — yfinance needs the exchange suffix
    to know which market to query. We default to NSE (.NS) since it's
    India's primary exchange; _fetch_all_data() falls back to BSE (.BO)
    if NSE has no data for that symbol.
    """
    ticker = ticker.upper().strip()
    if any(ticker.endswith(sfx) for sfx in INDIAN_EXCHANGES):
        return ticker
    if "." not in ticker:
        return ticker + ".NS"
    return ticker


# ═════════════════════════════════════════════════════════════════════════════
# PRICE + FUNDAMENTALS FETCH
# ═════════════════════════════════════════════════════════════════════════════

def _fetch_all_data(ticker: str, period: str) -> dict[str, Any]:
    """
    The three-step fallback here (NSE -> BSE -> no suffix) exists because
    not every Indian company is listed on both exchanges, and some tickers
    the user types might actually be a US stock rather than Indian —
    trying without a suffix last catches that case.
    """
    try:
        t = yf.Ticker(ticker)
        hist: pd.DataFrame = t.history(period=period)

        if hist.empty and ticker.endswith(".NS"):
            bse_ticker = ticker.replace(".NS", ".BO")
            logger.info("No NSE data for %s, trying BSE (%s)", ticker, bse_ticker)
            t = yf.Ticker(bse_ticker)
            hist = t.history(period=period)

        if hist.empty:
            plain = ticker.replace(".NS", "").replace(".BO", "")
            t = yf.Ticker(plain)
            hist = t.history(period=period)

        info = t.info or {}

        ohlcv = {}
        if not hist.empty:
            ohlcv = {
                "dates":  [d.strftime("%Y-%m-%d") for d in hist.index],
                "open":   _to_list(hist["Open"]),
                "high":   _to_list(hist["High"]),
                "low":    _to_list(hist["Low"]),
                "close":  _to_list(hist["Close"]),
                "volume": _to_list(hist["Volume"]),
            }

        return {
            "ticker": ticker,
            "period": period,
            "ohlcv": ohlcv,
            "technicals": _compute_technicals(hist),
            "fundamentals": _extract_fundamentals(info, ticker, hist),
        }

    except Exception as exc:
        # A single bad ticker shouldn't crash the whole pipeline — return
        # an empty-but-well-shaped result so downstream code's .get() calls
        # degrade gracefully instead of raising KeyError.
        logger.exception("Data fetch failed for %s: %s", ticker, exc)
        return {"error": str(exc), "ohlcv": {}, "technicals": {}, "fundamentals": {}}


# ═════════════════════════════════════════════════════════════════════════════
# TECHNICAL INDICATORS
# All four of these feed directly into scoring_engine's T1-T4 parameters —
# the field names here match what that file expects to find.
# ═════════════════════════════════════════════════════════════════════════════

def _compute_technicals(hist: pd.DataFrame) -> dict[str, Any]:
    """RSI needs at least 14 days of history to mean anything; below that we
    skip technicals entirely rather than return a misleading number."""
    if hist.empty or len(hist) < 14:
        return {}

    closes = hist["Close"].astype(float)
    volumes = hist["Volume"].astype(float)
    tech: dict[str, Any] = {"current_price": round(float(closes.iloc[-1]), 2)}

    # 200 DMA: if we don't actually have 200 days of history (a stock that
    # just IPO'd, or a short lookback period was requested), average
    # whatever we do have rather than returning nothing — the score for
    # this parameter is inherently less reliable in that case, but a
    # number is more useful than a hard failure.
    if len(closes) >= 200:
        dma200 = float(closes.rolling(200).mean().iloc[-1])
    else:
        dma200 = float(closes.mean())
    tech["dma_200"] = round(dma200, 2)
    tech["pct_from_200dma"] = round((closes.iloc[-1] - dma200) / dma200 * 100, 2)

    tech["rsi_14"] = round(_calc_rsi(closes), 2)

    macd_line, signal_line, histogram = _calc_macd(closes)
    tech.update(_classify_macd_state(macd_line, signal_line, histogram))

    tech.update(_classify_volume_pattern(closes, volumes))

    return tech


def _calc_rsi(closes: pd.Series, period: int = 14) -> float:
    """Standard Wilder RSI: average gain / average loss over the window,
    converted to the familiar 0-100 scale."""
    delta = closes.diff()
    gain = delta.clip(lower=0).rolling(period).mean()
    loss = (-delta.clip(upper=0)).rolling(period).mean()
    rs = gain / loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    return float(rsi.iloc[-1]) if not rsi.empty and not pd.isna(rsi.iloc[-1]) else 50.0


def _calc_macd(closes: pd.Series) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Standard MACD(12, 26, 9): fast EMA minus slow EMA, plus its own
    9-day signal line. The histogram (macd - signal) is what
    _classify_macd_state uses to detect a strengthening trend."""
    ema12 = closes.ewm(span=12, adjust=False).mean()
    ema26 = closes.ewm(span=26, adjust=False).mean()
    macd = ema12 - ema26
    signal = macd.ewm(span=9, adjust=False).mean()
    return macd, signal, macd - signal


def _classify_macd_state(macd_line: pd.Series, signal_line: pd.Series, histogram: pd.Series) -> dict[str, Any]:
    """
    Turns the raw MACD numbers into the discrete state the rulebook
    actually scores against ("bullish_confirmed", "neutral", etc.) rather
    than making the scoring engine re-derive it from floats every time.

    A crossover only counts as "confirmed" if the histogram has been
    growing for 3 consecutive days in the right direction — a single-day
    blip crossing the signal line isn't a trend yet.
    """
    if macd_line.empty or signal_line.empty or len(histogram) < 3:
        return {"macd_signal_state": "neutral", "macd_histogram_expanding": False, "macd_bearish_crossover": False}

    ml, sl = float(macd_line.iloc[-1]), float(signal_line.iloc[-1])
    h_now, h_prev, h_prev2 = float(histogram.iloc[-1]), float(histogram.iloc[-2]), float(histogram.iloc[-3])

    expanding_up = h_now > h_prev > h_prev2 and h_now > 0
    expanding_down = h_now < h_prev < h_prev2 and h_now < 0

    if ml > sl and expanding_up:
        state = "bullish_confirmed"
    elif ml > sl:
        state = "bullish_flat"
    elif abs(ml - sl) < 0.001:
        state = "neutral"
    elif not expanding_down:
        state = "bearish"
    else:
        state = "bearish_confirmed"

    return {
        "macd_signal_state": state,
        "macd_histogram_expanding": expanding_up,
        "macd_bearish_crossover": expanding_down,
    }


def _classify_volume_pattern(closes: pd.Series, volumes: pd.Series) -> dict[str, Any]:
    """20-day volume average and 3-day price direction — both needed by
    scoring_engine's T4 (Volume Pattern) parameter."""
    if len(volumes) < 20:
        direction = "up" if closes.iloc[-1] > closes.iloc[0] else "down"
        return {"volume_vs_20d_avg_pct": 100, "price_direction": direction}

    avg_20 = float(volumes.rolling(20).mean().iloc[-1])
    cur_vol = float(volumes.iloc[-1])
    recent = closes.tail(3)

    return {
        "volume_vs_20d_avg_pct": round(cur_vol / avg_20 * 100, 1) if avg_20 > 0 else 100,
        "price_direction": "up" if float(recent.iloc[-1]) > float(recent.iloc[0]) else "down",
    }


# ═════════════════════════════════════════════════════════════════════════════
# FUNDAMENTALS EXTRACTION
# yfinance's `.info` dict has ~150 keys with inconsistent naming; this
# function is the translation layer between that and the specific field
# names scoring_engine.py expects (revenue_growth_yoy, de_ratio, etc.).
# ═════════════════════════════════════════════════════════════════════════════

def _extract_fundamentals(info: dict, ticker: str, hist: pd.DataFrame) -> dict[str, Any]:
    sector = _safe(info, "sector", "Unknown")
    is_financial = sector in FINANCIAL_SECTORS or "Bank" in str(info.get("longName", ""))

    # yfinance has no direct "EPS growth" field, so we approximate it as
    # the analyst consensus forward EPS vs trailing EPS. It's a proxy, not
    # a true YoY figure, but it's the best signal available without a
    # paid fundamentals API.
    trailing_eps = _safe(info, "trailingEps")
    forward_eps = _safe(info, "forwardEps")
    eps_growth = None
    if trailing_eps and forward_eps and trailing_eps != 0:
        eps_growth = (forward_eps - trailing_eps) / abs(trailing_eps)

    de_ratio = _compute_de_ratio(info)
    market_cap = _safe(info, "marketCap", 0)
    current_price = _safe(info, "currentPrice") or _safe(info, "regularMarketPrice")
    if not current_price and not hist.empty:
        current_price = float(hist["Close"].iloc[-1])

    return {
        "company_name": _safe(info, "longName", ticker),
        "sector": sector,
        "is_financial_sector": is_financial,
        "current_price": current_price,
        "market_cap": market_cap,
        "market_cap_cr": round(market_cap / 1e7, 0) if market_cap else None,  # 1 Cr = 10 million INR
        "market_cap_b": round(market_cap / 1e9, 2) if market_cap else None,

        # Fields consumed directly by scoring_engine.py's F1-F5:
        "revenue_growth_yoy": _safe(info, "revenueGrowth"),
        "eps_growth_yoy": eps_growth,
        "de_ratio": round(de_ratio, 3) if de_ratio else None,
        "roe_ttm": _safe(info, "returnOnEquity"),
        "roce_ttm": _safe(info, "returnOnAssets"),  # closest proxy yfinance offers for ROCE
        "pe_ratio": _safe(info, "trailingPE") or _safe(info, "forwardPE"),
        "peer_avg_pe": INDIA_SECTOR_PE.get(sector),
        "peg_ratio": _safe(info, "pegRatio"),
        "price_to_sales": _safe(info, "priceToSalesTrailingTwelveMonths"),

        # Display-only fields — not read by the scoring engine, but shown
        # on the dashboard and in the PDF report.
        "52w_high": _safe(info, "fiftyTwoWeekHigh"),
        "52w_low": _safe(info, "fiftyTwoWeekLow"),
        "beta": _safe(info, "beta"),
        "div_yield": _safe(info, "dividendYield") or 0.0,
        "analyst_target": _safe(info, "targetMeanPrice"),
        "recommendation": _safe(info, "recommendationKey", "n/a"),
        "eps": _safe(info, "trailingEps"),
        "price_runup_3m_pct": _compute_runup(hist),

        # Governance/quality fields the rulebook's veto rules need (V3-V7,
        # V9-V10) that yfinance simply doesn't expose. They default to
        # "everything is fine" rather than triggering false vetoes — if a
        # future upgrade adds a real SEBI/NSE filings parser, it should
        # overwrite these with real values before scoring runs.
        "promoter_pledge_pct": None,
        "promoter_action": "holding",
        "consecutive_loss_quarters": 0,
        "negative_fcf_quarters": 0,
        "consecutive_revenue_decline_quarters": 0,
        "auditor_resigned_12m": False,
        "sebi_enforcement": False,
        "is_ipo_stock": False,
        "is_turnaround": False,
        "data_age_days": 0,
    }


def _compute_de_ratio(info: dict) -> float | None:
    """
    Prefers computing D/E from raw balance-sheet numbers (debt / total
    equity) since that's the most accurate. Falls back to yfinance's own
    debtToEquity field — which arrives as a percentage (e.g. 45.0 meaning
    0.45x), hence the /100 — if the raw figures aren't available.
    """
    total_debt = _safe(info, "totalDebt", 0)
    book_value_per_share = _safe(info, "bookValue")
    shares_out = _safe(info, "sharesOutstanding")

    if total_debt and book_value_per_share and shares_out:
        total_equity = book_value_per_share * shares_out
        if total_equity > 0:
            return total_debt / total_equity

    fallback = _safe(info, "debtToEquity")
    return fallback / 100 if fallback else None


def _compute_runup(hist: pd.DataFrame) -> float | None:
    """3-month price run-up, used by Section 6's entry-eligibility check
    (a stock that's already up 30%+ needs a fundamental re-rating to
    justify a fresh entry). ~60 trading days approximates 3 months."""
    if hist.empty or len(hist) < 60:
        return None
    now = float(hist["Close"].iloc[-1])
    then = float(hist["Close"].iloc[-60])
    return round((now - then) / then * 100, 1)


# ═════════════════════════════════════════════════════════════════════════════
# INDIAN MACRO CONTEXT
# Everything here is a free yfinance index/currency ticker — no API key,
# no rate limit, no registration. This is what feeds scoring_engine's S3
# (Macro Environment) parameter.
# ═════════════════════════════════════════════════════════════════════════════

# (index/currency ticker, output dict key) pairs — fetched with the same
# "get last close price, ignore failures" logic, so one helper handles
# all of them instead of five near-identical try/except blocks.
_MACRO_TICKERS = [
    ("^NSEBANK", "banknifty"),
    ("^BSESN", "sensex"),
    ("^INDIAVIX", "india_vix"),
    ("USDINR=X", "usd_inr"),
]


def _fetch_india_macro() -> dict[str, Any]:
    """
    Nifty 50 gets special treatment (its own block below) because its
    1-year trend is what derives market_phase and india_macro_score —
    the single number scoring_engine's S3 actually scores against.
    Everything else here is contextual data shown on the dashboard but
    not read by the scoring engine itself.
    """
    macro: dict[str, Any] = {
        "nifty50": None, "nifty50_1y_chg_pct": None, "nifty50_from_peak_pct": None,
        "banknifty": None, "sensex": None, "india_vix": None,
        "usd_inr": None, "gold_inr": None,
        # Manually-updated figures — RBI doesn't have a clean free API,
        # and these change slowly enough that quarterly manual updates
        # are an acceptable tradeoff versus adding a paid data source.
        "rbi_repo_rate": 6.5,
        "india_gdp_growth": 6.5,
        "india_cpi_inflation": 4.2,
        "market_phase": "bull",
        "india_macro_score": 3,
    }

    try:
        nifty_hist = yf.Ticker("^NSEI").history(period="1y")
        if not nifty_hist.empty:
            curr = float(nifty_hist["Close"].iloc[-1])
            start = float(nifty_hist["Close"].iloc[0])
            peak = float(nifty_hist["Close"].max())
            drawdown = round((curr - peak) / peak * 100, 2)

            macro["nifty50"] = round(curr, 2)
            macro["nifty50_1y_chg_pct"] = round((curr - start) / start * 100, 2)
            macro["nifty50_from_peak_pct"] = drawdown

            # Drawdown-from-peak is a simple, defensible proxy for "is the
            # market in a bull run or a correction" without needing a
            # subjective macro call every time this function runs.
            if drawdown < -20:
                macro["market_phase"], macro["india_macro_score"] = "crash", 0
            elif drawdown < -10:
                macro["market_phase"], macro["india_macro_score"] = "correction", 1
            elif drawdown < -5:
                macro["market_phase"], macro["india_macro_score"] = "neutral", 2
            else:
                macro["market_phase"], macro["india_macro_score"] = "bull", 4
    except Exception as exc:
        logger.warning("Nifty 50 fetch failed: %s", exc)

    for symbol, key in _MACRO_TICKERS:
        macro[key] = _fetch_last_close(symbol)

    macro["gold_inr"] = _fetch_gold_price_inr(macro.get("usd_inr"))

    return macro


def _fetch_last_close(symbol: str) -> float | None:
    """Shared by every macro indicator above — fetch 5 days of history and
    return the most recent close, or None if the ticker has no data."""
    try:
        hist = yf.Ticker(symbol).history(period="5d")
        return round(float(hist["Close"].iloc[-1]), 2) if not hist.empty else None
    except Exception:
        return None


def _fetch_gold_price_inr(usd_inr: float | None) -> float | None:
    """Gold futures (GC=F) are quoted in USD per troy ounce; converts to
    the Indian retail convention of INR per 10 grams."""
    try:
        hist = yf.Ticker("GC=F").history(period="5d")
        if hist.empty:
            return None
        gold_usd_per_oz = float(hist["Close"].iloc[-1])
        rate = usd_inr or 83.5  # fallback if USD/INR itself failed to fetch
        return round(gold_usd_per_oz * rate / 31.1035 * 10, 0)
    except Exception:
        return None


# ═════════════════════════════════════════════════════════════════════════════
# SHARED HELPERS
# ═════════════════════════════════════════════════════════════════════════════

def _safe(d: dict, key: str, default: Any = None) -> Any:
    """yfinance's `.info` dict sometimes returns NaN instead of omitting a
    missing key — treat NaN the same as "key not present" everywhere."""
    val = d.get(key, default)
    if isinstance(val, float) and val != val:  # NaN != NaN is the standard float NaN check
        return None
    return val


def _to_list(series: pd.Series) -> list[float]:
    """Converts a pandas Series to a plain list of rounded floats — needed
    because AgentState must stay JSON-serialisable for the API layer."""
    return [round(float(v), 4) for v in series]
