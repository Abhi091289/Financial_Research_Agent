"""Live market snapshot for the dashboard sidebar (yfinance)."""
import logging

import yfinance as yf

log = logging.getLogger(__name__)

# label, yfinance symbol, caption, value format, colour the change green/red?
INDICATORS = [
    ("NIFTY 50", "^NSEI", "NSE Benchmark", "{:,.2f}", True),
    ("BSE SENSEX", "^BSESN", "30-Stock Index", "{:,.2f}", True),
    ("USD / INR", "INR=X", "Spot", "₹{:,.2f}", False),     # a weaker rupee is not simply 'bad'
    ("INDIA VIX", "^INDIAVIX", "Volatility Index", "{:,.2f}", False),
]


def macro_indicators() -> list[dict]:
    out = []
    for label, symbol, caption, template, coloured in INDICATORS:
        try:
            close = yf.Ticker(symbol).history(period="5d")["Close"].dropna()
            last, previous = float(close.iloc[-1]), float(close.iloc[-2])
        except Exception as exc:                                # skip a failing symbol, keep the others
            log.warning("Macro %s skipped: %s", symbol, exc)
            continue
        change = (last / previous - 1) * 100
        status = ("positive" if change >= 0 else "negative") if coloured else "neutral"
        out.append({"label": label, "value": template.format(last), "change": f"{change:+.2f}%",
                    "status": status, "sub": caption})
    return out
