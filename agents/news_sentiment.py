"""
agents/news_sentiment.py
------------------------
Agent 3 — News Sentiment
Fetches headlines from Google News RSS (no API key) and scores them
with ProsusAI/FinBERT running 100% locally on CPU.

Output: AgentState['sentiment'], ['sentiment_summary'], ['sentiment_weekly']
"""

from __future__ import annotations

import html
import logging
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

import feedparser  # type: ignore
from tenacity import retry, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)

# Lazy-load FinBERT once at startup — avoids re-loading on every request
_nlp_pipeline = None


def _get_pipeline():
    """Lazily initialise HuggingFace FinBERT pipeline."""
    global _nlp_pipeline
    if _nlp_pipeline is None:
        from transformers import pipeline  # type: ignore

        logger.info("Loading ProsusAI/finbert model (first run will download ~500 MB)…")
        _nlp_pipeline = pipeline(
            "text-classification",
            model="ProsusAI/finbert",
            tokenizer="ProsusAI/finbert",
            truncation=True,
            max_length=512,
            device=-1,  # CPU — no GPU required
        )
        logger.info("FinBERT loaded.")
    return _nlp_pipeline


# ──────────────────────────────────────────────────────────────────────────────
# Public entry point
# ──────────────────────────────────────────────────────────────────────────────
async def fetch_sentiment(state: dict[str, Any]) -> dict[str, Any]:
    """
    Async wrapper for LangGraph parallel fan-out.
    Returns partial state dict merged by Orchestrator.
    """
    ticker = state["ticker"]
    days = _period_to_days(state.get("period", "3mo"))

    headlines = _fetch_headlines(ticker, max_items=120)
    cutoff = datetime.now(tz=timezone.utc) - timedelta(days=days)
    headlines = [h for h in headlines if h["published"] >= cutoff]

    if not headlines:
        logger.warning("No headlines found for %s", ticker)
        return {
            "sentiment": [],
            "sentiment_summary": "No data",
            "sentiment_weekly": {},
        }

    scored = _score_headlines(headlines)
    summary = _build_summary(scored)
    weekly = _build_weekly_trend(scored)

    return {
        "sentiment": scored,
        "sentiment_summary": summary,
        "sentiment_weekly": weekly,
    }


# ──────────────────────────────────────────────────────────────────────────────
# Private helpers
# ──────────────────────────────────────────────────────────────────────────────
@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8))
def _fetch_headlines(ticker: str, max_items: int = 120) -> list[dict[str, Any]]:
    """Parse Google News RSS — zero API cost, no rate limits."""
    url = (
        f"https://news.google.com/rss/search?"
        f"q={quote(ticker + ' stock')}&hl=en-US&gl=US&ceid=US:en"
    )
    feed = feedparser.parse(url)

    entries = []
    for entry in feed.entries[:max_items]:
        title = html.unescape(re.sub(r"<[^>]+>", "", entry.get("title", "")))
        pub_struct = entry.get("published_parsed")
        pub_dt = (
            datetime(*pub_struct[:6], tzinfo=timezone.utc) if pub_struct else datetime.now(tz=timezone.utc)
        )
        entries.append({"headline": title, "published": pub_dt})

    return entries


def _score_headlines(headlines: list[dict]) -> list[dict[str, Any]]:
    """Run each headline through FinBERT."""
    nlp = _get_pipeline()
    texts = [h["headline"] for h in headlines]

    # Batch inference — more efficient than one-by-one
    try:
        results = nlp(texts, batch_size=16)
    except Exception as exc:
        logger.exception("FinBERT inference error: %s", exc)
        results = [{"label": "neutral", "score": 0.5}] * len(texts)

    scored = []
    for h, r in zip(headlines, results):
        scored.append(
            {
                "date": h["published"].strftime("%Y-%m-%d"),
                "headline": h["headline"],
                "label": r["label"].lower(),   # positive | neutral | negative
                "score": round(r["score"], 4),
            }
        )
    return scored


def _build_summary(scored: list[dict]) -> str:
    """E.g. 'Positive (avg: 0.78, 65% positive)'"""
    if not scored:
        return "No sentiment data"

    pos_scores = [s["score"] for s in scored if s["label"] == "positive"]
    neg_scores = [s["score"] for s in scored if s["label"] == "negative"]
    total = len(scored)
    pos_pct = round(len(pos_scores) / total * 100)
    neg_pct = round(len(neg_scores) / total * 100)

    if pos_pct >= 50:
        sentiment = "Positive"
        avg = round(sum(pos_scores) / len(pos_scores), 2) if pos_scores else 0.0
    elif neg_pct >= 40:
        sentiment = "Negative"
        avg = round(sum(neg_scores) / len(neg_scores), 2) if neg_scores else 0.0
    else:
        sentiment = "Neutral"
        avg = 0.5

    return f"{sentiment} (avg: {avg}, {pos_pct}% positive, {neg_pct}% negative)"


def _build_weekly_trend(scored: list[dict]) -> dict[str, dict[str, int]]:
    """Bucket sentiment counts by ISO week label (e.g. 'W01')."""
    weekly: dict[str, dict[str, int]] = defaultdict(lambda: {"positive": 0, "neutral": 0, "negative": 0})

    for s in scored:
        try:
            dt = datetime.strptime(s["date"], "%Y-%m-%d")
            week_label = f"W{dt.isocalendar()[1]:02d}"
            weekly[week_label][s["label"]] += 1
        except Exception:
            pass

    return dict(sorted(weekly.items()))


def _period_to_days(period: str) -> int:
    mapping = {"1mo": 30, "3mo": 90, "6mo": 180, "1y": 365, "2y": 730}
    return mapping.get(period, 90)
