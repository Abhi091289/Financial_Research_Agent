"""
tests/test_api.py
Integration tests for FastAPI endpoints.
Uses TestClient — no running server needed.
"""

import pytest
from unittest.mock import AsyncMock, patch, MagicMock


@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from api.main import app
    return TestClient(app)


def test_health_endpoint(client):
    """GET /health should return 200 with status ok."""
    r = client.get("/health")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "ok"
    assert "timestamp" in data
    assert data["version"] == "2.0.0"


def test_root_endpoint(client):
    """GET / should return service info."""
    r = client.get("/")
    assert r.status_code == 200
    data = r.json()
    assert data["service"] == "Financial Research Agent"
    assert "/docs" in data["docs"]


def test_dashboard_page_loads(client):
    """GET /dashboard should return HTML with required elements."""
    r = client.get("/dashboard?ticker=NVDA")
    assert r.status_code == 200
    assert "NVDA" in r.text
    assert "priceChart" in r.text
    assert "sentChart" in r.text
    assert "anomalyTable" in r.text
    assert "analystNote" in r.text


def test_dashboard_data_demo(client):
    """GET /dashboard/data should return valid JSON with all 5 panel keys."""
    r = client.get("/dashboard/data?ticker=TESTXXX")
    assert r.status_code == 200
    data = r.json()

    # All 5 panels must have data
    assert "prices" in data and len(data["prices"]) > 0
    assert "sentiment_pos" in data and len(data["sentiment_pos"]) > 0
    assert "anomalies" in data
    assert "fundamentals" in data
    assert "analyst_note" in data
    assert "pe_ratio" in data["fundamentals"]
    assert "bull" in data["analyst_note"]


def test_dashboard_data_has_all_sections(client):
    """Dashboard analyst_note must have all 4 section keys."""
    r = client.get("/dashboard/data?ticker=AAPL")
    data = r.json()
    note = data["analyst_note"]
    assert "bull" in note
    assert "bear" in note
    assert "risks" in note
    assert "recommendation" in note


def test_report_not_found(client):
    """GET /reports/nonexistent.pdf should return 404."""
    r = client.get("/reports/this_does_not_exist_12345.pdf")
    assert r.status_code == 404


def test_report_path_traversal_blocked(client):
    """Path traversal attempts should be blocked with 400."""
    r = client.get("/reports/../../etc/passwd")
    assert r.status_code in (400, 404, 422)


def test_analyze_request_validation(client):
    """POST /analyze with invalid ticker length should return 422."""
    r = client.post("/analyze", json={"ticker": ""})
    assert r.status_code == 422


def test_analyze_invalid_period(client):
    """POST /analyze with invalid period should return 422."""
    r = client.post("/analyze", json={"ticker": "NVDA", "period": "99y"})
    assert r.status_code == 422


def test_analyze_threshold_bounds(client):
    """POST /analyze with out-of-range threshold should return 422."""
    r = client.post("/analyze", json={"ticker": "NVDA", "anomaly_threshold": 0.1})
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_analyze_full_pipeline_mocked():
    """POST /analyze should return valid AnalyzeResponse shape when pipeline succeeds."""
    from fastapi.testclient import TestClient
    from api.main import app

    mock_result = {
        "ticker": "NVDA",
        "generated_at": "2025-06-22T10:00:00+00:00",
        "price_data": {
            "ohlcv": {"close": [100.0, 102.0, 105.0], "dates": ["2025-01-01", "2025-01-02", "2025-01-03"],
                      "open": [100]*3, "high": [106]*3, "low": [99]*3, "volume": [1_000_000]*3},
            "fundamentals": {
                "current_price": 105.0, "pe_ratio": 30.0, "eps": 3.5,
                "market_cap_b": 2500, "beta": 1.5, "52w_high": 200.0,
                "52w_low": 90.0, "analyst_target": 220.0, "recommendation": "buy",
                "sector": "Technology", "company_name": "NVIDIA Corporation",
            }
        },
        "macro_data": {"treasury_10y": 4.32, "fed_funds_rate": 5.25, "cpi_yoy": 3.1, "unemployment": 3.9},
        "sentiment": [],
        "sentiment_summary": "Positive (avg: 0.78)",
        "sentiment_weekly": {},
        "sec_summary": {"risks": "Export controls", "outlook": "Strong demand"},
        "anomalies": [],
        "analyst_note": "BULL CASE:\nStrong.\nBEAR CASE:\nRisky.\nKEY RISKS:\nNone.\nRECOMMENDATION:\nBUY",
        "analyst_note_sections": {
            "bull": "Strong AI demand.", "bear": "Export risk.",
            "risks": "Geopolitical.", "recommendation": "BUY — $220"
        },
        "report_path": "reports/NVDA_2025_Q2.pdf",
        "errors": [],
    }

    with patch("api.main.get_pipeline") as mock_get_pipeline:
        mock_pipeline = AsyncMock()
        mock_pipeline.ainvoke = AsyncMock(return_value=mock_result)
        mock_get_pipeline.return_value = mock_pipeline

        with TestClient(app) as client:
            r = client.post("/analyze", json={
                "ticker": "NVDA",
                "period": "3mo",
                "include_sec": False,
                "include_macro": False,
            })

    assert r.status_code == 200
    data = r.json()
    assert data["ticker"] == "NVDA"
    assert "price_summary" in data
    assert "analyst_note_sections" in data
    assert data["analyst_note_sections"]["bull"] == "Strong AI demand."
