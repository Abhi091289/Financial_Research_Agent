"""
dashboard/router.py
-------------------
FastAPI router for the Top-5 Insights Dashboard.

GET /dashboard          — HTML page (Jinja2 template)
GET /dashboard/data     — JSON data for Chart.js
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/dashboard", tags=["dashboard"])
templates = Jinja2Templates(directory="dashboard/templates")
REPORTS_DIR = Path("reports")


@router.get("", response_class=HTMLResponse, summary="Top-5 Insights Dashboard")
async def dashboard_page(request: Request, ticker: str = "NVDA"):
    """Serve the interactive dashboard HTML page."""
    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={"ticker": ticker.upper()},
    )


@router.get("/data", summary="Dashboard JSON data endpoint")
async def dashboard_data(ticker: str = "NVDA"):
    """
    Return JSON data for Chart.js charts.
    Reads latest cached analysis from /reports/{ticker}_latest.json.
    Falls back to demo data if cache not found — dashboard always renders.
    """
    ticker = ticker.upper()
    cache_path = REPORTS_DIR / f"{ticker}_latest.json"

    if cache_path.exists():
        try:
            with open(cache_path, encoding="utf-8") as f:
                data = json.load(f)
            logger.info("Dashboard data served from cache: %s", cache_path)
            return data
        except Exception as exc:
            logger.warning("Failed to read cache %s: %s", cache_path, exc)

    logger.info("No cache for %s — returning demo data", ticker)
    return _mock_data(ticker)


def _mock_data(ticker: str) -> dict:
    """
    Demo data — renders all panels immediately.
    Replaced by real data after the first POST /analyze call.
    """
    base_prices = [2800, 2850, 2900, 2870, 2950, 3000, 3050, 2980, 3100, 3150, 3080, 3120]
    weeks = [f"W{i:02d}" for i in range(1, 13)]

    return {
        "ticker": ticker,
        "generated_at": "Demo data — run analysis above for live results",
        "price_labels": [f"2025-{3 + i // 4:02d}-{1 + (i % 4) * 7:02d}" for i in range(12)],
        "prices": base_prices,
        "sentiment_pos":  [8, 7, 9, 6, 8, 9, 10, 8, 9, 11, 8, 9],
        "sentiment_neu":  [3, 4, 2, 5, 3, 3,  2, 4, 3,  2, 4, 3],
        "sentiment_neg":  [1, 1, 1, 2, 1, 0,  1, 1, 1,  0, 1, 1],
        "sentiment_weeks": weeks,
        "anomalies": [
            {"date": "2025-05-14", "type": "Volume spike",       "zscore": 3.21, "value": 8_450_000},
            {"date": "2025-06-03", "type": "Price drop (-5.2%)", "zscore": 2.89, "value": 2950.50},
        ],
        "fundamentals": {
            "current_price":  3120.45,
            "pe_ratio":       28.4,
            "eps":            109.8,
            "beta":           1.12,
            "div_yield":      0.014,
            "market_cap_b":   None,
            "market_cap_cr":  210000,   # ₹2,10,000 Cr
            "52w_high":       3489.90,
            "52w_low":        2055.00,
            "analyst_target": 3680.00,
            "recommendation": "buy",
        },
        "analyst_note": {
            "bull": f"{ticker}: Strong domestic consumption tailwinds with consistent revenue growth above 15% YoY. "
                    "Healthy balance sheet and ROE above 20% justify premium valuation.",
            "bear": "Elevated P/E versus sector peers leaves limited margin of safety. "
                    "Global commodity price volatility and INR depreciation risk.",
            "risks": "Regulatory risk, sector concentration, FII outflow pressure during global risk-off episodes.",
            "recommendation": "BUY — Score: 68/100 | Set GROQ_API_KEY for live AI analysis.",
        },
        "sentiment_summary": "Positive (avg: 0.74, 62% positive, 20% negative) [Demo]",
        "sec_summary": {
            "revenue": "Demo: Enable SEC/Annual Report toggle and re-run for live RAG analysis.",
            "risks":   "Demo: Enable SEC/Annual Report toggle and re-run for live RAG analysis.",
            "outlook": "Demo: Enable SEC/Annual Report toggle and re-run for live RAG analysis.",
        },
        "macro": {
            # Indian market indicators
            "nifty50":              24850.0,
            "nifty50_1y_chg_pct":   12.4,
            "nifty50_from_peak_pct": -3.2,
            "banknifty":            52340.0,
            "sensex":               81200.0,
            "india_vix":            13.8,
            "usd_inr":              83.52,
            "gold_inr":             72400,
            "rbi_repo_rate":        6.5,
            "india_gdp_growth":     6.8,
            "india_cpi_inflation":  4.2,
            "rbi_stance":           "neutral",
            "market_phase":         "bull",
            "india_macro_score":    4,
        },
        "scorecard": {},   # Empty until real analysis runs
    }
