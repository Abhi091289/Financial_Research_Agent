"""
tests/test_sentiment.py
Unit tests for the News Sentiment agent.
"""

import pytest
from datetime import datetime, timezone


def test_build_summary_positive():
    """Majority positive headlines → Positive summary."""
    from agents.news_sentiment import _build_summary

    scored = [
        {"label": "positive", "score": 0.85},
        {"label": "positive", "score": 0.90},
        {"label": "neutral",  "score": 0.60},
        {"label": "negative", "score": 0.70},
    ]
    result = _build_summary(scored)
    assert "Positive" in result
    assert "%" in result


def test_build_summary_negative():
    """Majority negative → Negative label."""
    from agents.news_sentiment import _build_summary

    scored = [{"label": "negative", "score": 0.9} for _ in range(5)]
    scored += [{"label": "positive", "score": 0.6}]
    result = _build_summary(scored)
    assert "Negative" in result


def test_build_summary_empty():
    """Empty list returns fallback string."""
    from agents.news_sentiment import _build_summary

    result = _build_summary([])
    assert result == "No sentiment data"


def test_build_weekly_trend():
    """Weekly trend groups by ISO week and counts by label."""
    from agents.news_sentiment import _build_weekly_trend

    scored = [
        {"date": "2025-01-06", "label": "positive", "score": 0.8},  # W02
        {"date": "2025-01-07", "label": "neutral",  "score": 0.6},  # W02
        {"date": "2025-01-13", "label": "negative", "score": 0.7},  # W03
    ]
    result = _build_weekly_trend(scored)
    assert isinstance(result, dict)
    # At least one week should be present
    assert len(result) >= 1
    for week, counts in result.items():
        assert "positive" in counts
        assert "neutral" in counts
        assert "negative" in counts


def test_period_to_days():
    """Period string should map to correct day count."""
    from agents.news_sentiment import _period_to_days

    assert _period_to_days("1mo") == 30
    assert _period_to_days("3mo") == 90
    assert _period_to_days("1y") == 365
    assert _period_to_days("invalid") == 90  # Default


def test_build_weekly_trend_ignores_bad_dates():
    """Malformed dates should be skipped gracefully."""
    from agents.news_sentiment import _build_weekly_trend

    scored = [
        {"date": "not-a-date", "label": "positive", "score": 0.8},
        {"date": "2025-06-01", "label": "positive", "score": 0.9},
    ]
    # Should not raise
    result = _build_weekly_trend(scored)
    assert isinstance(result, dict)
