"""
api/main.py
-----------
FastAPI application.

Endpoints:
  POST /analyze              — Run full pipeline, return JSON + generate PDF
  POST /portfolio/analyze    — Upload holdings CSV/XLSX, score every stock
  GET  /reports/{file}       — Stream generated PDF
  GET  /dashboard            — Interactive Chart.js dashboard HTML
  GET  /dashboard/data       — JSON data for dashboard charts
  GET  /health               — Service health check
  GET  /mlflow                — Redirect to MLflow UI

Run locally (Windows 11):
  uvicorn api.main:app --reload --port 8000
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from pathlib import Path

# ── Load .env BEFORE anything else reads os.getenv() ────────────────────────
from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI, HTTPException, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from api.schemas import AnalyzeRequest, AnalyzeResponse, HealthResponse
from api.schemas import PriceSummary, MacroSummary, AnomalyItem, AnalystNoteSections
from api.schemas import PortfolioAnalyzeResponse, HoldingResultSchema
from dashboard.router import router as dashboard_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)

# ── Startup diagnostic: confirm which API keys loaded ────────────────────────
def _check_env_keys() -> None:
    keys = {
        "GROQ_API_KEY":   os.getenv("GROQ_API_KEY", ""),
        "GEMINI_API_KEY": os.getenv("GEMINI_API_KEY", ""),
        "FRED_API_KEY":   os.getenv("FRED_API_KEY", ""),
    }
    for name, value in keys.items():
        if value and value.strip() and not value.startswith("your_"):
            masked = value[:6] + "…" + value[-4:] if len(value) > 12 else "***"
            logger.info("✅ %s loaded (%s)", name, masked)
        else:
            logger.warning("⚠️  %s NOT set — related features will use fallback/demo data", name)

_check_env_keys()

# ── App setup ─────────────────────────────────────────────────────────────────
app = FastAPI(
    title="Financial Research Agent",
    description="Multi-Agent Financial Research & Report Generator — Python 3.14 / LangGraph",
    version="2.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static files for dashboard CSS + JS
static_dir = Path("dashboard/static")
static_dir.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

# Dashboard router
app.include_router(dashboard_router)

# Ensure reports directory exists
Path("reports").mkdir(exist_ok=True)


# ── Lazy-load pipeline (heavy imports deferred until first request) ────────────
_pipeline = None

def get_pipeline():
    global _pipeline
    if _pipeline is None:
        from graph.workflow import pipeline
        _pipeline = pipeline
    return _pipeline


# ── Endpoints ─────────────────────────────────────────────────────────────────
@app.post("/analyze", response_model=AnalyzeResponse, summary="Run full research pipeline")
async def analyze(request: AnalyzeRequest) -> AnalyzeResponse:
    """
    Trigger the full 7-agent pipeline for a given ticker.
    Returns structured JSON and generates a PDF report.
    """
    from graph.workflow import build_initial_state

    logger.info("Pipeline requested: ticker=%s period=%s", request.ticker, request.period)

    initial_state = build_initial_state(
        ticker=request.ticker,
        period=request.period,
        anomaly_threshold=request.anomaly_threshold,
        include_sec=request.include_sec,
        include_macro=request.include_macro,
    )

    try:
        pipeline = get_pipeline()
        result = await pipeline.ainvoke(initial_state)
    except Exception as exc:
        logger.exception("Pipeline failed for %s: %s", request.ticker, exc)
        raise HTTPException(status_code=500, detail=f"Pipeline error: {exc}")

    # ── Build response ─────────────────────────────────────────────────────────
    f = result.get("price_data", {}).get("fundamentals", {})
    ohlcv = result.get("price_data", {}).get("ohlcv", {})
    closes = ohlcv.get("close", [])

    period_change = None
    if len(closes) >= 2:
        period_change = round((closes[-1] - closes[0]) / closes[0] * 100, 2)

    price_summary = PriceSummary(
        current_price=f.get("current_price"),
        period_change_pct=period_change,
        high_52w=f.get("52w_high"),
        low_52w=f.get("52w_low"),
        pe_ratio=f.get("pe_ratio"),
        eps=f.get("eps"),
        market_cap_b=f.get("market_cap_b"),
        beta=f.get("beta"),
        analyst_target=f.get("analyst_target"),
        recommendation=f.get("recommendation"),
    )

    macro_data = result.get("macro_data", {})
    macro = MacroSummary(
        treasury_10y=macro_data.get("treasury_10y"),
        treasury_2y=macro_data.get("treasury_2y"),
        fed_funds_rate=macro_data.get("fed_funds_rate"),
        cpi_yoy=macro_data.get("cpi_yoy"),
        unemployment=macro_data.get("unemployment"),
    )

    anomalies = [
        AnomalyItem(**a) for a in result.get("anomalies", [])
        if all(k in a for k in ("date", "type", "zscore", "value"))
    ]

    note_sections_raw = result.get("analyst_note_sections", {})
    note_sections = AnalystNoteSections(
        bull=note_sections_raw.get("bull", ""),
        bear=note_sections_raw.get("bear", ""),
        risks=note_sections_raw.get("risks", ""),
        recommendation=note_sections_raw.get("recommendation", ""),
    )

    sec = result.get("sec_summary", {})
    report_filename = Path(result.get("report_path", "")).name
    report_url = f"/reports/{report_filename}" if report_filename else ""

    return AnalyzeResponse(
        ticker=result["ticker"],
        generated_at=result.get("generated_at", datetime.now(tz=timezone.utc).isoformat()),
        price_summary=price_summary,
        macro=macro,
        sentiment_summary=result.get("sentiment_summary", ""),
        anomalies_detected=len(anomalies),
        anomaly_list=anomalies,
        sec_risks=sec.get("risks", ""),
        sec_outlook=sec.get("outlook", ""),
        analyst_note=result.get("analyst_note", ""),
        analyst_note_sections=note_sections,
        report_url=report_url,
        errors=result.get("errors", []),
    )


@app.post(
    "/portfolio/analyze",
    response_model=PortfolioAnalyzeResponse,
    summary="Upload a portfolio holdings file and score every stock",
)
async def analyze_portfolio_endpoint(
    file: UploadFile = File(..., description="Holdings export — CSV or XLSX (Zerodha-style: Instrument, Qty., Avg. cost, ...)"),
    period: str = Form("6mo", description="History period for technical indicators: 1mo, 3mo, 6mo, 1y, 2y"),
    include_macro: bool = Form(True, description="Fetch live Indian macro indicators (Nifty, VIX, etc.)"),
):
    """
    Agent 8 — Portfolio Analyzer.

    Upload a broker holdings export (CSV or Excel). Every holding is scored
    independently through the full 100-point rulebook (fundamentals,
    technicals, sentiment/macro, hard veto checks) and a plain-English
    action (HOLD / SELL / BOOK PARTIAL PROFIT / EXIT — STOP LOSS HIT / etc.)
    is derived from the score combined with the position's current P&L.

    This is a lighter, faster path than POST /analyze — it skips the
    Annual Report RAG step and the Groq narrative generation for each
    holding, since scoring an entire portfolio needs to stay fast.
    """
    from agents.portfolio_agent import parse_portfolio_file, analyze_portfolio
    from agents.portfolio_report import write_portfolio_report

    if not file.filename or not file.filename.lower().endswith((".csv", ".xlsx", ".xls")):
        raise HTTPException(
            status_code=400,
            detail="Unsupported file type. Please upload a .csv, .xlsx, or .xls holdings export.",
        )

    file_bytes = await file.read()
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    logger.info("Portfolio analysis requested: file=%s period=%s", file.filename, period)

    try:
        holdings = parse_portfolio_file(file_bytes, file.filename)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    parse_warnings: list[str] = []
    for h in holdings:
        parse_warnings.extend(h.parse_warnings)

    try:
        summary = await analyze_portfolio(holdings, period=period, include_macro=include_macro)
    except Exception as exc:
        logger.exception("Portfolio analysis failed: %s", exc)
        raise HTTPException(status_code=500, detail=f"Portfolio analysis error: {exc}")

    # Generate downloadable PDF report
    report_url = ""
    try:
        report_path = write_portfolio_report(summary)
        report_url = f"/reports/{Path(report_path).name}"
    except Exception as exc:
        logger.exception("Portfolio PDF generation failed (non-fatal): %s", exc)

    holdings_schema = [HoldingResultSchema(**asdict_holding(h)) for h in summary.holdings]

    return PortfolioAnalyzeResponse(
        generated_at=summary.generated_at,
        total_holdings=summary.total_holdings,
        total_invested=summary.total_invested,
        total_current_value=summary.total_current_value,
        total_pnl=summary.total_pnl,
        total_pnl_pct=summary.total_pnl_pct,
        strong_buy_count=summary.strong_buy_count,
        buy_count=summary.buy_count,
        hold_count=summary.hold_count,
        sell_count=summary.sell_count,
        strong_sell_count=summary.strong_sell_count,
        veto_count=summary.veto_count,
        error_count=summary.error_count,
        holdings=holdings_schema,
        report_url=report_url,
        parse_warnings=parse_warnings,
    )


def asdict_holding(h) -> dict:
    """Convert a HoldingResult dataclass to a plain dict for the response schema."""
    from dataclasses import asdict
    return asdict(h)


@app.get("/reports/{filename}", summary="Download generated PDF report")
async def get_report(filename: str):
    """Stream the generated PDF report for a given filename."""
    # Sanitise filename — prevent path traversal
    if ".." in filename or "/" in filename or "\\" in filename:
        raise HTTPException(status_code=400, detail="Invalid filename")

    report_path = Path("reports") / filename
    if not report_path.exists():
        raise HTTPException(status_code=404, detail=f"Report not found: {filename}")

    media_type = "application/pdf" if filename.endswith(".pdf") else "application/octet-stream"
    return FileResponse(str(report_path), media_type=media_type, filename=filename)


@app.get("/health", response_model=HealthResponse, summary="Service health check")
async def health():
    return HealthResponse(
        status="ok",
        timestamp=datetime.now(tz=timezone.utc).isoformat(),
    )


@app.get("/mlflow", summary="Redirect to MLflow UI")
async def mlflow_redirect():
    """Redirect to the local MLflow dashboard (run: mlflow ui --port 5000)."""
    return RedirectResponse(url="http://localhost:5000")


@app.get("/", summary="API root")
async def root():
    return {
        "service": "Financial Research Agent",
        "version": "2.0.0",
        "docs": "/docs",
        "dashboard": "/dashboard",
        "health": "/health",
    }
