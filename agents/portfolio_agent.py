"""
agents/portfolio_agent.py
---------------------------
WHY THIS FILE EXISTS:
Every other agent in this project answers "how good is this ONE stock?"
This one answers "how good is EVERY stock the user already owns?" — it
takes a broker holdings export (the file you'd download from Zerodha,
Groww, Upstox, etc.), figures out which columns are which, and runs each
holding through the exact same scoring_engine.py used for single-stock
analysis, all concurrently so a 20-stock portfolio doesn't take 20x as
long as a 1-stock lookup.

Expected input columns (case-insensitive; COLUMN_ALIASES below maps
several brokers' naming conventions onto these canonical names):

    Instrument   — stock symbol, e.g. "TCS", "IRFC", "SULA"
    Qty.         — quantity held
    Avg. cost    — average buying price per share
    Invested     — optional; computed as Qty * Avg. cost if the column
                   is missing, since not every broker export includes it

Per the user's explicit choice, each holding is scored independently —
there is no cross-portfolio sizing or rebalancing logic (Section 7/10 of
the rulebook) applied here, only Section 8 (profit booking) and Section 9
(stop loss), since those apply to one position at a time anyway.
"""

from __future__ import annotations

import asyncio
import io
import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)


# Maps each canonical field name to every column header variant we've
# seen across different brokers' exports. _normalise_columns uses this
# to rename whatever the user's file calls a column to the name the rest
# of this file expects.
COLUMN_ALIASES: dict[str, list[str]] = {
    "instrument": ["instrument", "symbol", "stock", "stock name", "scrip", "ticker"],
    "qty": ["qty.", "qty", "quantity", "shares", "units"],
    "avg_cost": ["avg. cost", "avg cost", "average cost", "buying price",
                 "buy price", "avg price", "average price", "cost price"],
    "invested": ["invested", "invested value", "investment", "invested amt"],
}


@dataclass
class PortfolioHolding:
    """One row from the uploaded file, after parsing and validation."""
    raw_instrument: str
    ticker: str            # resolved .NS/.BO ticker used for the live data fetch
    qty: float
    avg_cost: float
    invested: float
    row_index: int
    parse_warnings: list[str] = field(default_factory=list)


@dataclass
class HoldingResult:
    """One scored, priced holding — everything the dashboard table and
    the PDF report need to show a single row."""
    raw_instrument: str
    ticker: str
    company_name: str
    qty: float
    avg_cost: float
    invested: float
    current_price: float | None
    current_value: float | None
    pnl: float | None
    pnl_pct: float | None

    recommendation: str
    total_score: float
    fundamental_score: float
    technical_score: float
    sentiment_score: float
    veto_triggered: bool
    veto_reason: str

    stop_loss: float | None
    target_1: float | None
    target_2: float | None

    action: str             # plain-English action, e.g. "EXIT - STOP LOSS HIT"
    action_reason: str
    key_risks: list[str]
    error: str | None = None


@dataclass
class PortfolioSummary:
    """The roll-up shown at the top of the portfolio results — totals and
    a count of holdings in each recommendation bucket."""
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

    holdings: list[HoldingResult]


# ═════════════════════════════════════════════════════════════════════════════
# STEP 1 — PARSE THE UPLOADED FILE
# ═════════════════════════════════════════════════════════════════════════════

def parse_portfolio_file(file_bytes: bytes, filename: str) -> list[PortfolioHolding]:
    """
    Entry point called by the API layer immediately after a file upload.
    Raises ValueError (not a generic exception) on anything the user can
    fix themselves — missing columns, an empty file — so the API can turn
    it into a clear 422 response instead of a confusing 500.

    Rows with a real instrument name but unusable numbers (qty <= 0,
    missing avg_cost) are skipped rather than aborting the whole upload,
    but the reason is attached to the row that follows so api/main.py can
    surface it to the user as a warning instead of a silent data loss.
    """
    df = _normalise_columns(_read_tabular(file_bytes, filename))

    required = {"instrument", "qty", "avg_cost"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(
            f"Could not find required column(s): {', '.join(sorted(missing))}. "
            f"Found columns: {', '.join(df.columns)}. "
            "Expected at least: Instrument, Qty., Avg. cost"
        )

    holdings: list[PortfolioHolding] = []
    for idx, row in df.iterrows():
        holding, warning = _parse_row(row, idx)
        if holding is not None:
            if warning:
                holding.parse_warnings.append(warning)
            holdings.append(holding)
        elif warning:
            # A row with real data that couldn't be used (e.g. a stray
            # summary/total row broker exports sometimes add) — worth
            # telling the user about even though nothing was added.
            logger.warning("Skipped row %d: %s", idx, warning)

    if not holdings:
        raise ValueError(
            "No valid holdings found in the uploaded file. "
            "Check that it has Instrument, Qty., and Avg. cost columns with data rows."
        )

    logger.info("Parsed %d holdings from %s", len(holdings), filename)
    return holdings


def _parse_row(row: pd.Series, idx: int) -> tuple[PortfolioHolding | None, str | None]:
    """
    Returns (holding, warning). A completely blank row (the trailing
    empty row most broker exports end with) returns (None, None) — that's
    expected and not worth warning about. A row with an instrument name
    but bad numbers returns (None, "why") so the caller can tell the user
    what was skipped and why.
    """
    instrument = str(row.get("instrument", "")).strip()
    if not instrument or instrument.lower() in ("nan", "none", ""):
        return None, None

    qty = _safe_float(row.get("qty"))
    avg_cost = _safe_float(row.get("avg_cost"))
    if qty is None or qty <= 0:
        return None, f"Invalid or missing quantity for {instrument} — skipped"
    if avg_cost is None or avg_cost <= 0:
        return None, f"Invalid or missing average cost for {instrument} — skipped"

    invested = _safe_float(row.get("invested"))
    if invested is None:
        invested = round(qty * avg_cost, 2)

    return PortfolioHolding(
        raw_instrument=instrument,
        ticker=_resolve_indian_ticker(instrument),
        qty=qty,
        avg_cost=avg_cost,
        invested=invested,
        row_index=int(idx),
    ), None


def _read_tabular(file_bytes: bytes, filename: str) -> pd.DataFrame:
    """CSV and Excel need different pandas readers — this picks the right
    one from the file extension, with CSV-then-Excel as a last resort for
    files with an unrecognised or missing extension."""
    lower = filename.lower()
    try:
        if lower.endswith(".csv"):
            return pd.read_csv(io.BytesIO(file_bytes))
        if lower.endswith((".xlsx", ".xls")):
            return pd.read_excel(io.BytesIO(file_bytes))
        try:
            return pd.read_csv(io.BytesIO(file_bytes))
        except Exception:
            return pd.read_excel(io.BytesIO(file_bytes))
    except Exception as exc:
        raise ValueError(f"Could not read file '{filename}': {exc}") from exc


def _normalise_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Renames whatever headers the broker used to our canonical names,
    and drops the empty trailing "Unnamed: N" columns pandas invents for
    stray commas at the end of a CSV row — both are needed before the
    required-columns check in parse_portfolio_file can work reliably."""
    lower_cols = {col: str(col).strip().lower() for col in df.columns}
    rename_map = {
        col: canonical
        for canonical, aliases in COLUMN_ALIASES.items()
        for col, low in lower_cols.items()
        if low in aliases
    }
    df = df.rename(columns=rename_map)
    return df.loc[:, ~df.columns.astype(str).str.match(r"^Unnamed")]


def _safe_float(val: Any) -> float | None:
    """float(val) but treats NaN, None, and unparseable strings the same
    way: as missing data, not a crash."""
    if val is None:
        return None
    try:
        parsed = float(val)
        return parsed if parsed == parsed else None  # NaN check: NaN != NaN
    except (TypeError, ValueError):
        return None


def _resolve_indian_ticker(instrument: str) -> str:
    """
    Broker exports sometimes append a series marker like "TCS-EQ" to the
    trading symbol — that suffix means nothing to yfinance and needs to
    be stripped before adding the .NS exchange suffix it does understand.
    """
    instrument = instrument.upper().strip()
    for suffix in ("-EQ", " EQ", "-BE", " BE"):
        if instrument.endswith(suffix):
            instrument = instrument[: -len(suffix)].strip()

    if instrument.endswith((".NS", ".BO")):
        return instrument
    return instrument + ".NS"


# ═════════════════════════════════════════════════════════════════════════════
# STEP 2 — SCORE EVERY HOLDING CONCURRENTLY
# ═════════════════════════════════════════════════════════════════════════════

async def analyze_portfolio(
    holdings: list[PortfolioHolding],
    period: str = "6mo",
    include_macro: bool = True,
) -> PortfolioSummary:
    """
    asyncio.gather runs every holding's data-fetch-and-score at the same
    time rather than one after another — for a 10-stock portfolio this is
    the difference between roughly 3 seconds and roughly 30.

    This deliberately skips the Annual Report RAG step and the Groq
    narrative generation that the single-stock /analyze endpoint does —
    both are slow LLM calls, and running 20 of them per portfolio upload
    would make this feature unusably slow. The rulebook score alone is
    enough to answer "should I hold, sell, or add to this position?" —
    the narrative is a nice-to-have you can still get by analyzing any
    one stock individually from the main dashboard.
    """
    results = await asyncio.gather(*[_score_one_holding(h, period, include_macro) for h in holdings])
    return _build_summary(results)


async def _score_one_holding(holding: PortfolioHolding, period: str, include_macro: bool) -> HoldingResult:
    """
    Fetches live data for one ticker and scores it. Every field that
    doesn't depend on whether the fetch succeeded (raw_instrument, ticker,
    qty, avg_cost, invested) is set once via _base_result() so the success
    and failure paths below don't have to repeat the same five lines.
    """
    from agents.data_fetch import fetch_data
    from agents.scoring_engine import score_stock

    base = _base_result(holding)

    try:
        state = {"ticker": holding.ticker, "period": period, "include_macro": include_macro}
        fetched = await fetch_data(state)
        scorecard = score_stock({**state, **fetched, "sentiment_data": {}})

        fundamentals = fetched.get("price_data", {}).get("fundamentals", {})
        current_price = fundamentals.get("current_price")
        current_value = round(current_price * holding.qty, 2) if current_price else None
        pnl = round(current_value - holding.invested, 2) if current_value is not None else None
        pnl_pct = round(pnl / holding.invested * 100, 2) if pnl is not None and holding.invested else None

        action, action_reason = _derive_action(scorecard, pnl_pct)

        return HoldingResult(
            **base,
            company_name=fundamentals.get("company_name", holding.raw_instrument),
            current_price=current_price,
            current_value=current_value,
            pnl=pnl,
            pnl_pct=pnl_pct,
            recommendation=scorecard.recommendation,
            total_score=scorecard.total_score,
            fundamental_score=scorecard.fundamental_score,
            technical_score=scorecard.technical_score,
            sentiment_score=scorecard.sentiment_score,
            veto_triggered=scorecard.veto.triggered,
            veto_reason=f"{scorecard.veto.rule}: {scorecard.veto.reason}" if scorecard.veto.triggered else "",
            stop_loss=scorecard.stop_loss or None,
            target_1=scorecard.target_1 or None,
            target_2=scorecard.target_2 or None,
            action=action,
            action_reason=action_reason,
            key_risks=scorecard.key_risks[:3],
        )

    except Exception as exc:
        # One bad ticker (delisted, typo'd symbol, network hiccup) must
        # not take down the whole portfolio scan — report it as an error
        # row instead of letting the exception propagate and lose every
        # other holding's results too.
        logger.exception("Portfolio scoring failed for %s: %s", holding.raw_instrument, exc)
        return HoldingResult(
            **base,
            company_name=holding.raw_instrument,
            current_price=None, current_value=None, pnl=None, pnl_pct=None,
            recommendation="ERROR", total_score=0, fundamental_score=0,
            technical_score=0, sentiment_score=0, veto_triggered=False, veto_reason="",
            stop_loss=None, target_1=None, target_2=None,
            action="Unable to analyze", action_reason=f"Data fetch failed: {exc}",
            key_risks=[], error=str(exc),
        )


def _base_result(holding: PortfolioHolding) -> dict:
    """The 5 HoldingResult fields that come straight from the parsed file
    and never change based on whether the live data fetch succeeds."""
    return {
        "raw_instrument": holding.raw_instrument,
        "ticker": holding.ticker,
        "qty": holding.qty,
        "avg_cost": holding.avg_cost,
        "invested": holding.invested,
    }


def _derive_action(scorecard, pnl_pct: float | None) -> tuple[str, str]:
    """
    A rulebook score alone answers "is this a good company" — it doesn't
    know what price the user actually paid. This function is what makes
    the portfolio agent different from just running /analyze N times: it
    combines the score with the user's actual P&L to apply Section 9's
    stop-loss rule and Section 8's profit-booking rule per position.

    Checked in priority order: a veto or a breached stop-loss overrides
    the raw score entirely, since those are the rulebook's hard rules.
    """
    if scorecard.veto.triggered:
        return "EXIT IMMEDIATELY", f"Hard veto triggered: {scorecard.veto.rule} - {scorecard.veto.reason}"

    if pnl_pct is not None and pnl_pct <= -8:
        return "EXIT - STOP LOSS HIT", f"Position down {pnl_pct:.1f}%, breaches the -8% hard stop-loss rule (Section 9)"

    rec = scorecard.recommendation

    if rec == "STRONG SELL":
        return "SELL", "Rulebook score in STRONG SELL range (0-29) - exit on next trading day open"
    if rec == "SELL":
        return "REDUCE", "Rulebook score in SELL range (30-44) - begin reducing position over 2 weeks"
    if rec == "HOLD":
        return "HOLD", "Score in HOLD range (45-59) - maintain position, re-evaluate next quarter"

    # BUY and STRONG BUY share the same profit-booking check (Section 8:
    # book 30% at +20%, another 30% at +35%) — only the score-range text
    # in the fallback message differs between them.
    if rec in ("BUY", "STRONG BUY"):
        if pnl_pct is not None and pnl_pct >= 35:
            return "BOOK PARTIAL PROFIT", f"Up {pnl_pct:.1f}% - Section 8 rule: book another 30% at +35% gain"
        if pnl_pct is not None and pnl_pct >= 20:
            return "BOOK PARTIAL PROFIT", f"Up {pnl_pct:.1f}% - Section 8 rule: book 30% of position at +20% gain"
        range_label = "BUY range (60-74)" if rec == "BUY" else "STRONG BUY range (75-100)"
        return "HOLD / ADD", f"Score in {range_label} - existing position can be held or added to"

    return "REVIEW", "Insufficient data to determine a clear action"


# ═════════════════════════════════════════════════════════════════════════════
# STEP 3 — PORTFOLIO-LEVEL ROLL-UP
# ═════════════════════════════════════════════════════════════════════════════

def _build_summary(results: list[HoldingResult]) -> PortfolioSummary:
    """Totals invested/current value/P&L across every holding and counts
    how many fall into each recommendation bucket — this is what renders
    as the badge row and hero stats above the per-holding table."""
    total_invested = sum(r.invested for r in results)
    total_current = sum(r.current_value for r in results if r.current_value is not None)
    total_pnl = total_current - total_invested if total_current else 0.0

    def count(recommendation: str) -> int:
        return sum(1 for r in results if r.recommendation == recommendation)

    return PortfolioSummary(
        generated_at=datetime.now(tz=timezone.utc).isoformat(),
        total_holdings=len(results),
        total_invested=round(total_invested, 2),
        total_current_value=round(total_current, 2),
        total_pnl=round(total_pnl, 2),
        total_pnl_pct=round(total_pnl / total_invested * 100, 2) if total_invested else 0.0,
        strong_buy_count=count("STRONG BUY"),
        buy_count=count("BUY"),
        hold_count=count("HOLD"),
        sell_count=count("SELL"),
        strong_sell_count=count("STRONG SELL"),
        veto_count=sum(1 for r in results if r.veto_triggered),
        error_count=sum(1 for r in results if r.error),
        holdings=results,
    )


def portfolio_summary_to_dict(summary: PortfolioSummary) -> dict:
    """Every field on PortfolioSummary/HoldingResult is already
    JSON-friendly (no nested custom objects, unlike ScorecardResult's
    VetoResult), so a plain asdict() is enough — no manual flattening
    needed here."""
    return asdict(summary)
