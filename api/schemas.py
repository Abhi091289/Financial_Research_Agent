"""
api/schemas.py
--------------
Pydantic v2 request and response models for the FastAPI endpoints.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator


# ── Request ───────────────────────────────────────────────────────────────────
class AnalyzeRequest(BaseModel):
    ticker: str = Field(..., description="Stock ticker symbol e.g. NVDA", min_length=1, max_length=10)
    period: str = Field("3mo", description="History period: 1mo, 3mo, 6mo, 1y, 2y")
    include_sec: bool = Field(True, description="Run SEC filing RAG pipeline")
    include_macro: bool = Field(True, description="Fetch FRED macro data")
    anomaly_threshold: float = Field(2.5, ge=1.0, le=5.0, description="Z-score threshold for anomaly detection")

    @field_validator("ticker")
    @classmethod
    def uppercase_ticker(cls, v: str) -> str:
        return v.upper().strip()

    @field_validator("period")
    @classmethod
    def valid_period(cls, v: str) -> str:
        allowed = {"1mo", "3mo", "6mo", "1y", "2y"}
        if v not in allowed:
            raise ValueError(f"period must be one of: {allowed}")
        return v


# ── Sub-schemas ───────────────────────────────────────────────────────────────
class PriceSummary(BaseModel):
    current_price: Optional[float] = None
    period_change_pct: Optional[float] = None
    high_52w: Optional[float] = None
    low_52w: Optional[float] = None
    pe_ratio: Optional[float] = None
    eps: Optional[float] = None
    market_cap_b: Optional[float] = None
    beta: Optional[float] = None
    analyst_target: Optional[float] = None
    recommendation: Optional[str] = None


class MacroSummary(BaseModel):
    treasury_10y: Optional[float] = None
    treasury_2y: Optional[float] = None
    fed_funds_rate: Optional[float] = None
    cpi_yoy: Optional[float] = None
    unemployment: Optional[float] = None


class AnomalyItem(BaseModel):
    date: str
    type: str
    zscore: float
    value: float


class AnalystNoteSections(BaseModel):
    bull: str = ""
    bear: str = ""
    risks: str = ""
    recommendation: str = ""


# ── Response ──────────────────────────────────────────────────────────────────
class AnalyzeResponse(BaseModel):
    ticker: str
    generated_at: str
    price_summary: PriceSummary
    macro: MacroSummary
    sentiment_summary: str
    anomalies_detected: int
    anomaly_list: list[AnomalyItem]
    sec_risks: str
    sec_outlook: str
    analyst_note: str
    analyst_note_sections: AnalystNoteSections
    report_url: str
    errors: list[str] = []


class HealthResponse(BaseModel):
    status: str
    version: str = "2.0.0"
    timestamp: str


# ── Dashboard ─────────────────────────────────────────────────────────────────
class DashboardData(BaseModel):
    ticker: str
    generated_at: str
    price_labels: list[str]
    prices: list[float]
    sentiment_pos: list[int]
    sentiment_neu: list[int]
    sentiment_neg: list[int]
    sentiment_weeks: list[str]
    anomalies: list[dict[str, Any]]
    fundamentals: dict[str, Any]
    analyst_note: dict[str, str]
    sentiment_summary: str = ""
    sec_summary: dict[str, str] = {}
    macro: dict[str, Any] = {}


# ── Portfolio ─────────────────────────────────────────────────────────────────
class HoldingResultSchema(BaseModel):
    raw_instrument: str
    ticker: str
    company_name: str
    qty: float
    avg_cost: float
    invested: float
    current_price: Optional[float] = None
    current_value: Optional[float] = None
    pnl: Optional[float] = None
    pnl_pct: Optional[float] = None

    recommendation: str
    total_score: float
    fundamental_score: float
    technical_score: float
    sentiment_score: float
    veto_triggered: bool
    veto_reason: str = ""

    stop_loss: Optional[float] = None
    target_1: Optional[float] = None
    target_2: Optional[float] = None

    action: str
    action_reason: str
    key_risks: list[str] = []
    error: Optional[str] = None


class PortfolioAnalyzeResponse(BaseModel):
    generated_at: str
    total_holdings: int
    total_invested: float
    total_current_value: float
    total_pnl: float
    total_pnl_pct: float

    strong_buy_count: int
    buy_count: int
    hold_count: int
    sell_count: int
    strong_sell_count: int
    veto_count: int
    error_count: int

    holdings: list[HoldingResultSchema]
    report_url: str = ""
    parse_warnings: list[str] = []
