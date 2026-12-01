"""News sentiment: Google News headlines scored with FinBERT."""
import urllib.parse
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from functools import lru_cache

import requests

MAX_ARTICLES = 10


@lru_cache(maxsize=1)
def _finbert():
    """Load the model once (~440 MB download on first run). Imported lazily so the rest
    of the project works without torch / transformers installed."""
    from transformers import pipeline
    return pipeline("sentiment-analysis", model="ProsusAI/finbert", truncation=True)


def fetch_headlines(company: str, limit: int = MAX_ARTICLES) -> list[dict]:
    """Latest unique headlines about the company, newest first."""
    query = urllib.parse.quote(f"{company} stock OR share India")   # full name gives better results
    url = f"https://news.google.com/rss/search?q={query}&hl=en-IN&gl=IN&ceid=IN:en"
    response = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
    response.raise_for_status()

    articles, seen = [], set()
    for item in ET.fromstring(response.content).findall(".//item"):
        title = item.findtext("title", "").strip()
        source = item.findtext("source", "").strip()
        if source and title.endswith(f" - {source}"):               # Google appends " - Publisher"
            title = title[: -len(source) - 3]
        if not title or title in seen:
            continue
        seen.add(title)
        try:
            published = parsedate_to_datetime(item.findtext("pubDate", "")).isoformat()
        except (TypeError, ValueError):
            published = None
        articles.append({"title": title, "source": source, "published": published,
                         "link": item.findtext("link", "").strip()})

    articles.sort(key=lambda a: a["published"] or "", reverse=True)
    if not articles:
        raise ValueError(f"No news articles found for {company}")
    return articles[:limit]


def score_headlines(articles: list[dict]) -> dict:
    """Score every headline. The average goes from -1 (all very negative) to +1 (all very positive):
    positive adds its confidence, negative subtracts it, neutral adds 0."""
    results = _finbert()([a["title"] for a in articles])

    counts = {"positive": 0, "negative": 0, "neutral": 0}
    total = 0.0
    for article, result in zip(articles, results):
        label = result["label"].lower()
        confidence = round(float(result["score"]), 4)
        article["sentiment"], article["confidence"] = label, confidence
        counts[label] += 1
        total += confidence if label == "positive" else -confidence if label == "negative" else 0

    average = round(total / len(articles), 4)
    overall = "Bullish" if average > 0.15 else "Bearish" if average < -0.15 else "Neutral"
    return {"overall_sentiment": overall, "avg_sentiment_score": average,
            "counts": counts, "articles": articles}


def news_sentiment(company: str, symbol: str, limit: int = MAX_ARTICLES) -> dict:
    result = score_headlines(fetch_headlines(company, limit))
    return {"company": company, "ticker": f"{symbol}.NS", **result}
