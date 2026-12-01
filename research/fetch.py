"""Fetch fundamental, technical and analyst data for one NSE symbol.

Priority: NSE filing first, then yfinance. Every function returns plain dicts so the
result can be saved as JSON or scored without any further processing.
"""
import logging
import math
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import requests

log = logging.getLogger(__name__)

NSE_HOME = "https://www.nseindia.com"
NSE_FILINGS = f"{NSE_HOME}/api/integrated-filing-results"
NSE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json, text/xml, */*",
    "Referer": f"{NSE_HOME}/companies-listing/corporate-integrated-filing",
}
MIN_HISTORY = 260          # trading days needed for a 200 DMA that is also 1 month old


# --------------------------------------------------------------------------- helpers
def first(*values):
    """First value that is not None (0 counts as a value)."""
    return next((v for v in values if v is not None), None)


def div(a, b):
    """a / b, or None when either is missing or the denominator is not positive
    (negative equity would otherwise give a 'negative debt-to-equity' that scores as perfect)."""
    return a / b if a is not None and b is not None and b > 0 else None


def latest(df, *names):
    """Newest quarter of a yfinance statement row (tries each name in order)."""
    for n in names:
        if n in df.index and pd.notna(df.loc[n].iloc[0]):
            return float(df.loc[n].iloc[0])
    return None


def ttm(df, *names):
    """Sum of the last 4 quarters of a statement row."""
    for n in names:
        if n in df.index and df.loc[n].iloc[:4].notna().sum() == 4:
            return float(df.loc[n].iloc[:4].sum())
    return None


def year_ago(df, *names):
    """Same quarter last year (5th column) of a statement row."""
    for n in names:
        if n in df.index and df.shape[1] > 4 and pd.notna(df.loc[n].iloc[4]):
            return float(df.loc[n].iloc[4])
    return None


def r(x):
    return round(float(x), 2)


def return_pct(series, days):
    """% change over the last `days` trading days (None if there is not enough history)."""
    if len(series) <= days:
        return None
    return r((series.iloc[-1] / series.iloc[-1 - days] - 1) * 100)


# --------------------------------------------------------------------------- NSE balance sheet
def nse_balance_sheet(symbol: str) -> dict:
    """Latest consolidated balance-sheet tags from the NSE XBRL filing ({} if NSE fails)."""
    session = requests.Session()
    session.headers.update(NSE_HEADERS)
    try:
        session.get(NSE_HOME, timeout=15)                      # sets the cookies NSE expects
        time.sleep(1)
        resp = session.get(
            NSE_FILINGS,
            params={"index": "equities", "symbol": symbol,
                    "from_date": (date.today() - timedelta(days=550)).strftime("%d-%m-%Y"),
                    "to_date": date.today().strftime("%d-%m-%Y")},
            timeout=20,
        )
        resp.raise_for_status()
        filings = resp.json().get("data", [])
        xbrl_url = next((f["xbrl"] for f in filings
                         if f.get("xbrl") and "consolidated" in str(f.get("consolidated", "")).lower()), None)
        if xbrl_url is None:
            raise ValueError("no consolidated XBRL filing found")
        root = ET.fromstring(session.get(xbrl_url, timeout=30).content)
        return {e.tag.split("}")[-1]: e.text.strip() for e in root.iter()
                if e.attrib.get("contextRef") == "OneI" and e.text}
    except Exception as exc:                                   # NSE blocks bots often - fall back quietly
        log.warning("NSE failed, using yfinance only: %s", exc)
        return {}


NSE_TAGS = {
    "Stockholders Equity": "EquityAttributableToOwnersOfParent",
    "Total Assets": "Assets",
    "Current Liabilities": "CurrentLiabilities",
    "Total Liabilities": "Liabilities",
}


def _tag(bs: dict, key: str):
    try:
        return float(bs[key])
    except (KeyError, ValueError):
        return None


def unit_factor(nse_value, yf_value) -> float:
    """NSE filings can be in rupees, lakhs or crores, yfinance is always in rupees.
    Comparing total assets tells us the scale (a power of 10) to convert NSE numbers to rupees."""
    if not nse_value or not yf_value or nse_value <= 0 or yf_value <= 0:
        return 1
    return 10 ** round(math.log10(yf_value / nse_value))


def balance_sheet(bs: dict, balance: pd.DataFrame, info: dict):
    """One consistent balance sheet in rupees, plus the name of its source.

    The whole block comes from NSE when NSE has equity and assets, otherwise from yfinance.
    (Mixing fields from both sources broke ratios, because ROE / ROCE divide yfinance income
    by these numbers.)"""
    yf = {
        "Total Debt": first(latest(balance, "Total Debt"), info.get("totalDebt")),
        "Stockholders Equity": latest(balance, "Stockholders Equity", "Common Stock Equity"),
        "Total Assets": latest(balance, "Total Assets"),
        "Current Liabilities": latest(balance, "Current Liabilities"),
        "Total Liabilities": latest(balance, "Total Liabilities Net Minority Interest"),
    }
    nse = {name: _tag(bs, tag) for name, tag in NSE_TAGS.items()}

    if nse["Total Assets"] is None or nse["Stockholders Equity"] is None:
        return {**yf, "Total Cash": info.get("totalCash")}, "yfinance"

    factor = unit_factor(nse["Total Assets"], yf["Total Assets"])
    # NSE gives borrowings only (no lease liabilities), so it can be lower than yfinance 'Total Debt'
    borrowings = [_tag(bs, "BorrowingsNoncurrent"), _tag(bs, "BorrowingsCurrent")]
    nse_debt = sum(b or 0 for b in borrowings) * factor if any(b is not None for b in borrowings) else None
    block = {"Total Debt": first(nse_debt, yf["Total Debt"])}
    block.update({k: v * factor if v is not None else None for k, v in nse.items()})
    block["Total Cash"] = info.get("totalCash")
    return block, "NSE XBRL"


# --------------------------------------------------------------------------- FUNDAMENTAL
def _ceo(info: dict):
    for officer in info.get("companyOfficers") or []:
        title = (officer.get("title") or "").lower()
        if "ceo" in title or "chief executive" in title or "managing director" in title:
            return officer.get("name")
    return None


def _quarter_date(info: dict):
    ts = info.get("mostRecentQuarter")
    return datetime.fromtimestamp(ts, timezone.utc).date().isoformat() if ts else None


def fundamental(symbol: str, ticker, info: dict) -> dict:
    income = ticker.quarterly_income_stmt             # yfinance statement tables, newest quarter first
    balance = ticker.quarterly_balance_sheet
    cashflow = ticker.quarterly_cashflow

    about = {
        "long_name": info.get("longName") or info.get("shortName"),
        "longBusinessSummary": info.get("longBusinessSummary"),
        "website": info.get("website"),
        "sector": info.get("sector"),
        "industry": info.get("industry"),
        "city": info.get("city"),
        "country": info.get("country"),
        "ceo": _ceo(info),
        "employees": info.get("fullTimeEmployees"),
        "currentPrice": info.get("currentPrice"),
        "marketCap": info.get("marketCap"),
        "latestQuarter": _quarter_date(info),
    }

    bs_block, bs_source = balance_sheet(nse_balance_sheet(symbol), balance, info)

    income_rows = {                                   # latest quarter unless the name says otherwise
        "Total Revenue": latest(income, "Total Revenue", "Operating Revenue"),
        "Net Income": latest(income, "Net Income", "Net Income Common Stockholders"),
        "Diluted EPS": latest(income, "Diluted EPS", "Basic EPS"),
        "Diluted EPS same quarter last year": year_ago(income, "Diluted EPS", "Basic EPS"),
        "Trailing EPS (TTM)": info.get("trailingEps"),
        "EBITDA": info.get("ebitda"),
        "EBIT / Operating Income": latest(income, "EBIT", "Operating Income"),
        "Interest Expense": latest(income, "Interest Expense", "Interest Expense Non Operating"),
        "Total Unusual Items": latest(income, "Total Unusual Items", "Total Unusual Items Excluding Goodwill"),
        "Revenue Growth (YoY, info)": info.get("revenueGrowth"),
        "Profit Margins": info.get("profitMargins"),
    }

    cash_flows = {                                    # all TTM, so the periods are consistent
        "Operating Cash Flow (TTM)": ttm(cashflow, "Operating Cash Flow", "Cash Flow From Continuing Operating Activities"),
        "Capital Expenditure (TTM)": ttm(cashflow, "Capital Expenditure"),
        "Free Cash Flow (TTM)": first(ttm(cashflow, "Free Cash Flow"), info.get("freeCashflow")),
    }

    valuation = {
        "trailingPE": info.get("trailingPE"),
        "forwardPE": info.get("forwardPE"),
        "priceToSalesTrailing12Months": info.get("priceToSalesTrailing12Months"),
        "PEG ratio": first(info.get("trailingPegRatio"), info.get("pegRatio")),
        "priceToBook": info.get("priceToBook"),
    }

    capital_employed = None
    if bs_block["Total Assets"] is not None and bs_block["Current Liabilities"] is not None:
        capital_employed = bs_block["Total Assets"] - bs_block["Current Liabilities"]

    ratios = {                                        # decimals (0.22 = 22%)
        "Debt to Equity": div(bs_block["Total Debt"], bs_block["Stockholders Equity"]),
        "ROE (TTM)": div(ttm(income, "Net Income", "Net Income Common Stockholders"), bs_block["Stockholders Equity"]),
        "ROCE (TTM)": div(ttm(income, "EBIT", "Operating Income"), capital_employed),
    }

    return {"About": about, "Balance Sheet": bs_block, "Balance Sheet Source": bs_source,
            "Income": income_rows, "Cash Flows": cash_flows, "Valuation": valuation, "Ratios": ratios}


# --------------------------------------------------------------------------- TECHNICAL
def technical(daily: pd.DataFrame, nifty: pd.Series) -> dict:
    if len(daily) < MIN_HISTORY:
        raise ValueError(f"Only {len(daily)} trading days of prices; need at least {MIN_HISTORY}")

    close, volume = daily["Close"], daily["Volume"]
    weekly_close = close.resample("W-FRI").last()

    dma200 = close.rolling(200).mean()
    wma30 = weekly_close.rolling(30).mean()

    change = close.diff()                                            # RSI (14), Wilder smoothing
    gain = change.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    loss = (-change.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    rsi = 100 - 100 / (1 + gain / loss)

    macd = close.ewm(span=12, adjust=False).mean() - close.ewm(span=26, adjust=False).mean()
    signal = macd.ewm(span=9, adjust=False).mean()
    histogram = macd - signal
    crossed_down = ((macd.shift(1) >= signal.shift(1)) & (macd < signal)).iloc[-5:].any()

    prev_close = close.shift(1)                                      # ATR (14)
    true_range = pd.concat([daily["High"] - daily["Low"],
                            (daily["High"] - prev_close).abs(),
                            (daily["Low"] - prev_close).abs()], axis=1).max(axis=1)
    atr = true_range.ewm(alpha=1 / 14, adjust=False).mean()

    avg_volume_20d = volume.iloc[-21:-1].mean()                      # excludes today
    move_20d = return_pct(close, 20) or 0

    return {
        "Close": r(close.iloc[-1]),
        "200 DMA": r(dma200.iloc[-1]),
        "% from 200 DMA": r((close.iloc[-1] / dma200.iloc[-1] - 1) * 100),
        "200 DMA rising": bool(dma200.iloc[-1] > dma200.iloc[-21]),
        "30 week MA": r(wma30.iloc[-1]),
        "% from 30 week MA": r((weekly_close.iloc[-1] / wma30.iloc[-1] - 1) * 100),
        "RSI 14": r(rsi.iloc[-1]),
        "MACD": r(macd.iloc[-1]),
        "MACD signal": r(signal.iloc[-1]),
        "MACD histogram": r(histogram.iloc[-1]),
        "MACD bearish crossover (last 5 days)": bool(crossed_down),
        "Histogram expanding 2+ sessions": bool(abs(histogram.iloc[-1]) > abs(histogram.iloc[-2]) > abs(histogram.iloc[-3])),
        "Latest volume": int(volume.iloc[-1]),
        "Volume vs 20 day avg (%)": r(volume.iloc[-1] / avg_volume_20d * 100),
        "Avg daily turnover (20d)": r((close * volume).iloc[-20:].mean()),
        "3 month run-up (%)": return_pct(close, 63),
        "Price direction (20 days)": "up" if move_20d > 2 else "down" if move_20d < -2 else "flat",
        "ATR 14": r(atr.iloc[-1]),
        "Swing low 20d": r(daily["Low"].iloc[-20:].min()),
        "Swing low 60d": r(daily["Low"].iloc[-60:].min()),
        "52w high": r(daily["High"].iloc[-252:].max()),
        "52w low": r(daily["Low"].iloc[-252:].min()),
        "Stock return 1Y / 3Y / 5Y (%)": [return_pct(close, d) for d in (252, 756, 1260)],
        "Nifty return 1Y / 3Y / 5Y (%)": [return_pct(nifty, d) for d in (252, 756, 1260)],
    }


# --------------------------------------------------------------------------- SENTIMENT (analysts)
def sentiment(info: dict) -> dict:
    """Analyst view from yfinance. (NSE shareholding / pledge data is not added yet.)"""
    return {
        "recommendationKey": info.get("recommendationKey"),
        "recommendationMean": info.get("recommendationMean"),
        "numberOfAnalystOpinions": info.get("numberOfAnalystOpinions"),
        "targetMeanPrice": info.get("targetMeanPrice"),
        "targetLowPrice": info.get("targetLowPrice"),
        "targetHighPrice": info.get("targetHighPrice"),
        "heldPercentInsiders": info.get("heldPercentInsiders"),
        "heldPercentInstitutions": info.get("heldPercentInstitutions"),
    }
