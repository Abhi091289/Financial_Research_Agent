"""Turn an Analysis into the JSON the React dashboard renders (text is formatted here,
so the frontend stays a plain renderer)."""
import re
from datetime import date, datetime

import pandas as pd

from .pipeline import Analysis
from .util import clean, indian

NA = "N/A"
CHART_DAYS = 756            # ~3 years of trading days


# --------------------------------------------------------------------------- formatters
def _num(v, suffix=""):
    return NA if v is None else f"{v:,.2f}{suffix}"


def _inr(v):
    return NA if v is None else f"₹{indian(v, 2)}"


def _crore(v):
    """Rupees -> '₹1,90,782 Cr'."""
    return NA if v is None else f"₹{indian(v / 1e7)} Cr"


def _pct(v):
    return NA if v is None else f"{v:+.2f}%"


def _row(label, value, highlight=None, source=None):
    row = {"label": label, "value": value}
    if highlight:
        row["highlight"] = highlight
    if source:
        row["source"] = source
    return row


def _tone(v, good=0, bad=None):
    """'positive' when v >= good, 'negative' when v < bad (if given), else no colour."""
    if v is None:
        return None
    if v >= good:
        return "positive"
    return "negative" if bad is not None and v < bad else None


def _versus(stock, nifty):
    """'-15.85% vs +4.87%' coloured by whether the stock beat the Nifty."""
    text = f"{_pct(stock)} vs {_pct(nifty)}"
    if stock is None or nifty is None:
        return text, None
    return text, "positive" if stock >= nifty else "negative"


def _pct_of(block):
    return round(block["earned"] / block["possible"] * 100) if block["possible"] else 0


# --------------------------------------------------------------------------- chart
def chart_points(daily: pd.DataFrame, days: int = CHART_DAYS) -> list[dict]:
    frame = pd.DataFrame({"close": daily["Close"],
                          "dma200": daily["Close"].rolling(200).mean(),
                          "volume": daily["Volume"].fillna(0)}).iloc[-days:]
    return [{"date": d.strftime("%d %b %y"), "close": round(float(c), 2),
             "dma200": None if pd.isna(m) else round(float(m), 2), "volume": int(v)}
            for d, c, m, v in frame.itertuples()]


# --------------------------------------------------------------------------- main
def to_dashboard(a: Analysis) -> dict:
    about, bs = a.fundamental["About"], a.fundamental["Balance Sheet"]
    bs_source = a.fundamental["Balance Sheet Source"]
    income, cash = a.fundamental["Income"], a.fundamental["Cash Flows"]
    ratios, val = a.fundamental["Ratios"], a.fundamental["Valuation"]
    tech, sent, score = a.technical, a.sentiment, a.score

    price = float(a.daily["Close"].iloc[-1])
    previous = float(a.daily["Close"].iloc[-2])
    market_cap = about.get("marketCap")

    roe = ratios["ROE (TTM)"] * 100 if ratios["ROE (TTM)"] is not None else None
    roce = ratios["ROCE (TTM)"] * 100 if ratios["ROCE (TTM)"] is not None else None
    growth = income["Revenue Growth (YoY, info)"]
    growth = growth * 100 if growth is not None else None
    debt_equity = ratios["Debt to Equity"]

    # ---- verdict (our score) + analyst consensus
    mean, key = sent.get("recommendationMean"), sent.get("recommendationKey")
    target, low, high = sent.get("targetMeanPrice"), sent.get("targetLowPrice"), sent.get("targetHighPrice")
    verdict = {
        "signal": score["decision"],
        "score": score["total"],
        "consensus": f"{mean:.1f} - {key.replace('_', ' ').title()}" if mean and key else NA,
        "analysts": sent.get("numberOfAnalystOpinions") or 0,
        "targetMean": target,
        "targetRange": f"₹{indian(low)} – ₹{indian(high)}" if low and high else NA,
        "impliedPct": round((target / price - 1) * 100, 2) if target else None,
    }

    # ---- fundamental card
    fund_score = _pct_of(score["blocks"]["Fundamental"])
    grade = ("Insufficient data" if not score["blocks"]["Fundamental"]["possible"]
             else "Strong Quality" if fund_score >= 75 else "Moderate Quality" if fund_score >= 50 else "Weak Quality")
    fundamental_score = {
        "score": fund_score, "grade": grade,
        "roe": _num(roe, "%"), "roce": _num(roce, "%"), "pe": _num(val.get("trailingPE"), "x"),
        "debtToEquity": _num(debt_equity, "x") if about.get("sector") != "Financial Services" else "N/A (Bank)",
    }

    # ---- technical card
    gap = tech["MACD"] - tech["MACD signal"]
    expanding = tech["Histogram expanding 2+ sessions"]
    macd_text = (("Bullish Expansion" if expanding else "Bullish Momentum") if gap > 0
                 else ("Bearish Expansion" if expanding else "Mild Bearish Drift"))
    if tech["MACD bearish crossover (last 5 days)"]:
        macd_text = "Bearish Crossover"
    tech_pct = _pct_of(score["blocks"]["Technical"])
    dist = tech["% from 200 DMA"]
    technical_summary = {
        "stance": "Bullish" if tech_pct >= 70 else "Neutral" if tech_pct >= 40 else "Bearish",
        "rsi14": tech["RSI 14"],
        "dma200Status": f"{'Above' if dist >= 0 else 'Below'} ({_pct(dist)})",
        "dma200Trend": "Rising" if tech["200 DMA rising"] else "Falling",
        "macdSignal": macd_text,
    }

    # ---- table rows
    fundamentals = [
        _row("Trailing P/E", _num(val.get("trailingPE"), "x")),
        _row("Forward P/E", _num(val.get("forwardPE"), "x")),
        _row("Price-to-Book (P/B)", _num(val.get("priceToBook"), "x")),
        _row("Price-to-Sales (P/S)", _num(val.get("priceToSalesTrailing12Months"), "x")),
        _row("PEG Ratio", _num(val.get("PEG ratio"))),
        _row("ROE (TTM)", _num(roe, "%"), _tone(roe, 15)),
        _row("ROCE (TTM)", _num(roce, "%"), _tone(roce, 15)),
        _row("Revenue Growth (YoY)", _pct(growth), _tone(growth, 0, 0)),
        _row("EPS (TTM)", _inr(income.get("Trailing EPS (TTM)"))),
        _row("Operating Cash Flow (TTM)", _crore(cash["Operating Cash Flow (TTM)"])),
        _row("Free Cash Flow (TTM)", _crore(cash["Free Cash Flow (TTM)"]), _tone(cash["Free Cash Flow (TTM)"], 0, 0)),
    ]

    balance_sheet = [_row(label, _crore(bs[key]), source=bs_source if key != "Total Cash" else "yfinance")
                     for label, key in (("Total Assets", "Total Assets"), ("Stockholders' Equity", "Stockholders Equity"),
                                        ("Total Debt", "Total Debt"), ("Current Liabilities", "Current Liabilities"),
                                        ("Total Liabilities", "Total Liabilities"), ("Total Cash", "Total Cash"))]

    ret = {y: _versus(s, n) for y, s, n in zip(("1Y", "3Y", "5Y"), tech["Stock return 1Y / 3Y / 5Y (%)"],
                                               tech["Nifty return 1Y / 3Y / 5Y (%)"])}
    technicals = [
        _row("200DMA & % Distance", f"{_inr(tech['200 DMA'])} ({_pct(dist)})", _tone(dist, 0, 0)),
        _row("30WMA & % Distance", f"{_inr(tech['30 week MA'])} ({_pct(tech['% from 30 week MA'])})", _tone(tech["% from 30 week MA"], 0, 0)),
        _row("RSI (14) Daily", f"{tech['RSI 14']:.2f}"),
        _row("MACD / Signal / Hist", f"{tech['MACD']:.2f} / {tech['MACD signal']:.2f} / {tech['MACD histogram']:+.2f}",
             _tone(tech["MACD histogram"], 0, 0)),
        _row("ATR (14)", _inr(tech["ATR 14"])),
        _row("20D / 60D Swing Lows", f"{_inr(tech['Swing low 20d'])} / {_inr(tech['Swing low 60d'])}"),
        _row("52-Week High / Low", f"{_inr(tech['52w high'])} / {_inr(tech['52w low'])}"),
        *[_row(f"{y} Return vs Nifty 50", text, tone) for y, (text, tone) in ret.items()],
    ]

    # ---- news
    news = a.news
    news_sentiment = ({"overall": news["overall_sentiment"], "avgScore": news["avg_sentiment_score"], "counts": news["counts"]}
                      if news else {"overall": "Unavailable", "avgScore": 0, "counts": {"positive": 0, "neutral": 0, "negative": 0}})
    articles = [{
        "title": n["title"], "source": n["source"], "link": n["link"],
        "date": datetime.fromisoformat(n["published"]).strftime("%d %b %Y") if n["published"] else "",
        "sentiment": n["sentiment"].upper(), "confidence": round(n["confidence"] * 100),
    } for n in (news["articles"] if news else [])]

    latest_quarter = about.get("latestQuarter")
    return clean({
        "ticker": f"{a.symbol}.NS", "nseSymbol": a.symbol,
        "name": about.get("long_name") or a.symbol,
        "sector": about.get("sector") or NA, "industry": about.get("industry") or NA,
        "currentPrice": round(price, 2), "dayChange": round(price - previous, 2),
        "dayChangePct": round((price / previous - 1) * 100, 2),
        "marketCapLakhCr": f"₹{market_cap / 1e12:.2f} Lakh Cr" if market_cap else NA,
        "headquarters": ", ".join(p for p in (about.get("city"), about.get("country")) if p) or NA,
        "ceo": about.get("ceo") or NA,
        "employees": indian(about["employees"]) if about.get("employees") else NA,
        "website": re.sub(r"^https?://(www\.)?|/$", "", about["website"]) if about.get("website") else NA,
        "latestFinancialDate": date.fromisoformat(latest_quarter).strftime("%d %b %Y") if latest_quarter else NA,
        "summary": about.get("longBusinessSummary") or "No business summary available.",
        "verdict": verdict, "fundamentalScore": fundamental_score, "technicalSummary": technical_summary,
        "fundamentals": fundamentals, "balanceSheet": balance_sheet, "balanceSheetSource": bs_source,
        "technicals": technicals, "newsSentiment": news_sentiment, "news": articles,
        "priceHistory": chart_points(a.daily),
    })
