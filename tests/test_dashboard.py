"""
tests/test_dashboard.py
Tests for the dashboard router and data endpoint.
"""

import pytest
import json
import tempfile
from pathlib import Path
from unittest.mock import patch


@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from api.main import app
    return TestClient(app)


def test_dashboard_page_returns_html(client):
    r = client.get("/dashboard?ticker=NVDA")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]


def test_dashboard_ticker_in_page(client):
    """The requested ticker should appear in the page."""
    r = client.get("/dashboard?ticker=MSFT")
    assert "MSFT" in r.text


def test_dashboard_data_structure(client):
    """Dashboard data JSON must satisfy shape contract."""
    r = client.get("/dashboard/data?ticker=NVDA")
    assert r.status_code == 200
    d = r.json()

    required_keys = [
        "ticker", "price_labels", "prices",
        "sentiment_pos", "sentiment_neu", "sentiment_neg",
        "anomalies", "fundamentals", "analyst_note",
    ]
    for key in required_keys:
        assert key in d, f"Missing key: {key}"


def test_dashboard_reads_cache(tmp_path, client):
    """If a valid cache file exists, it should be returned."""
    from dashboard.router import REPORTS_DIR

    cache_data = {
        "ticker": "CACHED",
        "generated_at": "2025-06-01T00:00:00",
        "price_labels": ["2025-01-01"],
        "prices": [100.0],
        "sentiment_pos": [5],
        "sentiment_neu": [3],
        "sentiment_neg": [1],
        "sentiment_weeks": ["W01"],
        "anomalies": [],
        "fundamentals": {"pe_ratio": 20.0, "eps": 5.0, "beta": 1.0, "div_yield": 0.02},
        "analyst_note": {"bull": "Strong", "bear": "Weak", "risks": "None", "recommendation": "BUY"},
    }

    # Write cache to the reports directory
    cache_path = Path("reports") / "CACHED_latest.json"
    Path("reports").mkdir(exist_ok=True)
    with open(cache_path, "w") as f:
        json.dump(cache_data, f)

    r = client.get("/dashboard/data?ticker=CACHED")
    assert r.status_code == 200
    d = r.json()
    assert d["ticker"] == "CACHED"
    assert d["prices"] == [100.0]

    # Cleanup
    cache_path.unlink(missing_ok=True)


def test_dashboard_default_ticker(client):
    """Dashboard should default to NVDA when no ticker specified."""
    r = client.get("/dashboard")
    assert r.status_code == 200
    assert "NVDA" in r.text
