"""Run the whole flow for one symbol:  fetch -> news -> score.

    python -m research.pipeline TCS            # prints the report, saves output/TCS_*.json
    python -m research.pipeline TCS --no-news  # skip FinBERT (no torch needed)
"""
import argparse
import logging
import os
from dataclasses import dataclass

import pandas as pd
import yfinance as yf

from . import fetch
from .news import news_sentiment
from .scoring import compute_score, format_report
from .util import normalize_symbol, save_json

log = logging.getLogger(__name__)


class SymbolNotFound(ValueError):
    pass


@dataclass
class Analysis:
    symbol: str
    fundamental: dict
    technical: dict
    sentiment: dict
    news: dict | None            # None when news could not be fetched / scored
    score: dict
    daily: pd.DataFrame          # daily prices, used for the dashboard chart


def analyze(text: str, with_news: bool = True) -> Analysis:
    symbol = normalize_symbol(text)
    ticker = yf.Ticker(f"{symbol}.NS")

    daily = ticker.history(period="6y")
    if daily.empty:
        raise SymbolNotFound(f"No price data found for NSE symbol {symbol}")
    daily = daily.dropna(subset=["Close"])
    nifty = yf.Ticker("^NSEI").history(period="6y")["Close"].dropna()

    info = ticker.info                                   # read once, reuse everywhere
    fundamental = fetch.fundamental(symbol, ticker, info)
    technical = fetch.technical(daily, nifty)
    sentiment = fetch.sentiment(info)

    news = None
    if with_news:
        try:
            news = news_sentiment(fundamental["About"]["long_name"] or symbol, symbol)
        except Exception as exc:                         # news is a bonus, never fail the whole run
            log.warning("News sentiment skipped: %s", exc)

    score = compute_score(fundamental, technical, sentiment, symbol)
    return Analysis(symbol, fundamental, technical, sentiment, news, score, daily)


def save(a: Analysis, folder: str = "output") -> None:
    os.makedirs(folder, exist_ok=True)
    parts = {"fundamental": a.fundamental, "technical": a.technical, "sentiment": a.sentiment,
             "news": a.news, "score": a.score}
    for name, data in parts.items():
        if data is not None:
            save_json(f"{folder}/{a.symbol}_{name}.json", data)


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("symbol", nargs="?", default="TCS")
    parser.add_argument("--no-news", action="store_true", help="skip FinBERT news sentiment")
    args = parser.parse_args()

    a = analyze(args.symbol, with_news=not args.no_news)
    save(a)

    print(f"\n{a.fundamental['About']['long_name']} ({a.symbol}.NS)  -  balance sheet from {a.fundamental['Balance Sheet Source']}")
    if a.news:
        print(f"News: {a.news['overall_sentiment']} (score {a.news['avg_sentiment_score']}) {a.news['counts']}")
        for n, art in enumerate(a.news["articles"], 1):
            print(f"  {n}. [{art['sentiment'].upper()} {art['confidence']}] {art['title']}  ({art['source']})")
    print("\n" + format_report(a.score))
    print(f"\nSaved JSON files to output/{a.symbol}_*.json")


if __name__ == "__main__":
    main()
