"""
agents/scoring_engine.py
-------------------------
WHY THIS FILE EXISTS:
This is the only file in the project that decides BUY / HOLD / SELL. Every
other agent (data_fetch, news_sentiment, sec_filing) exists purely to feed
data INTO this file. Keeping all scoring logic in one place means the
rulebook the user gave us — 12 parameters, 10 veto conditions, entry gates —
has exactly one home, instead of being scattered across the codebase where
it would be easy to apply inconsistently.
 
The design follows the rulebook document section-by-section on purpose:
Section 1 = _score_f1..f5, Section 2 = _score_t1..t4, Section 3 =
_score_s1..s3, Section 5 = _check_veto, Section 6 = _check_entry_eligibility,
Section 13 = format_scorecard. If the rulebook changes, you should be able
to find the matching function by section number alone.
"""
 
from __future__ import annotations
 
import logging
from dataclasses import dataclass, field
from datetime import date
from typing import Any
 
logger = logging.getLogger(__name__)
 
 
# ═════════════════════════════════════════════════════════════════════════════
# DATA CLASSES
# Why dataclasses instead of plain dicts: every downstream consumer of a
# score (the dashboard, the PDF report, the portfolio agent) needs the same
# fields to exist every time. A dict lets you typo a key name and only find
# out at runtime in production; a dataclass fails immediately in your editor.
# ═════════════════════════════════════════════════════════════════════════════
 
@dataclass
class ParameterScore:
    """One row of the 12-parameter breakdown table (e.g. F1, T2, S3)."""
    code: str            # rulebook code, e.g. "F1"
    name: str             # human-readable label shown in the UI/PDF
    value: str            # the actual number found, formatted for display, e.g. "22.4%"
    points: float          # points awarded for this parameter
    max_points: float      # ceiling for this parameter (10, 10, 5, etc. per rulebook)
    note: str = ""         # optional caveat, e.g. "data unavailable" or a penalty explanation
 
 
@dataclass
class VetoResult:
    """Output of the Section 5 hard-veto check — checked before any scoring."""
    triggered: bool
    rule: str = ""    # which of V1-V10 fired, e.g. "V1"
    reason: str = ""  # human-readable explanation, shown to the user
 
 
@dataclass
class ScorecardResult:
    """
    The complete output of score_stock() for one company. This is the
    object the dashboard, the single-stock PDF, and the portfolio agent
    all read from — nothing downstream recomputes any of these numbers.
    """
    ticker: str
    company_name: str
    date: str
 
    fundamental_score: float = 0
    technical_score: float = 0
    sentiment_score: float = 0
    total_score: float = 0
 
    veto: VetoResult = field(default_factory=lambda: VetoResult(False))
    parameters: list[ParameterScore] = field(default_factory=list)
 
    recommendation: str = ""   # STRONG BUY / BUY / HOLD / SELL / STRONG SELL
    entry_price: float = 0.0
    stop_loss: float = 0.0     # -8% from entry, Section 9 hard rule
    target_1: float = 0.0      # +20%, Section 8 (book 30% here)
    target_2: float = 0.0      # +35%, Section 8 (book another 30% here)
 
    entry_eligible: bool = False        # Section 6 — all 7 gates must pass
    entry_blockers: list[str] = field(default_factory=list)
 
    key_risks: list[str] = field(default_factory=list)
    next_review: str = ""
    data_quality_flags: list[str] = field(default_factory=list)
 
 
# ═════════════════════════════════════════════════════════════════════════════
# MASTER ENTRY POINT
# ═════════════════════════════════════════════════════════════════════════════
 
def score_stock(data: dict[str, Any]) -> ScorecardResult:
    """
    Takes the merged AgentState (whatever data_fetch, news_sentiment, etc.
    have collected so far) and returns a fully scored ScorecardResult.
 
    The order of operations below is not arbitrary — it mirrors the
    rulebook's own instruction: "Veto rules are checked FIRST before any
    scoring begins." Everything after the veto check only runs if the
    stock survives it, which is also why the veto branch returns early
    instead of falling through to the rest of the function.
    """
    ticker       = data.get("ticker", "UNKNOWN")
    fund         = data.get("price_data", {}).get("fundamentals", {})
    tech         = data.get("price_data", {}).get("technicals", {})
    sentiment_d  = data.get("sentiment_data", {})
    macro_d      = data.get("macro_data", {})
    ohlcv        = data.get("price_data", {}).get("ohlcv", {})
 
    result = ScorecardResult(
        ticker=ticker,
        company_name=fund.get("company_name", ticker),
        date=date.today().strftime("%Y-%m-%d"),
    )
 
    # Section 5 — a triggered veto overrides everything else. We still set
    # price targets (stop-loss is useful even on a STRONG SELL, so a user
    # holding this stock knows exactly where their exit levels are) but we
    # skip the 12-parameter scoring entirely since the rulebook says the
    # score becomes irrelevant once a veto fires.
    result.veto = _check_veto(fund, tech)
    if result.veto.triggered:
        result.recommendation = "STRONG SELL"
        result.key_risks = [f"VETO {result.veto.rule}: {result.veto.reason}"]
        result.next_review = "Re-evaluate after 2 full quarters once veto condition is resolved"
        _set_price_targets(result, fund, ohlcv)
        return result
 
    # Section 1, 2, 3 — score all 12 parameters. Order within each section
    # doesn't affect the total, but grouping them F/T/S makes the later
    # sum-by-prefix logic below trivial to read.
    params = [
        _score_f1_revenue_growth(fund),
        _score_f2_eps_growth(fund),
        _score_f3_debt_equity(fund, is_financial=fund.get("is_financial_sector", False)),
        _score_f4_roe(fund),
        _score_f5_valuation(fund),
        _score_t1_200dma(tech),
        _score_t2_rsi(tech),
        _score_t3_macd(tech),
        _score_t4_volume(tech),
        _score_s1_institutional(sentiment_d),
        _score_s2_promoter(sentiment_d),
        _score_s3_macro(macro_d),
    ]
 
    # Section 11 — IPO / cyclical / turnaround adjustments modify the
    # points list in place, so this must run before we sum anything.
    params, adjustment_notes = _apply_special_case_rules(params, fund)
    result.data_quality_flags.extend(adjustment_notes)
    result.parameters = params
 
    result.fundamental_score = sum(p.points for p in params if p.code.startswith("F"))
    result.technical_score   = sum(p.points for p in params if p.code.startswith("T"))
    result.sentiment_score   = sum(p.points for p in params if p.code.startswith("S"))
    result.total_score       = result.fundamental_score + result.technical_score + result.sentiment_score
 
    result.recommendation = _map_score_to_decision(result.total_score)
    result.entry_eligible, result.entry_blockers = _check_entry_eligibility(result, fund, tech)
    _set_price_targets(result, fund, ohlcv)
    result.key_risks = _build_key_risks(fund, tech, sentiment_d)
    result.next_review = data.get("next_earnings_date", "Within 6 weeks or next quarterly earnings")
    _check_data_quality(result, fund)
 
    return result
 
 
# ═════════════════════════════════════════════════════════════════════════════
# SECTION 5 — HARD VETO RULES
# Any one of these firing means STRONG SELL regardless of how good the
# other 11 parameters look. This function returns as soon as one matches —
# there's no reason to check V9 if V1 already fired.
# ═════════════════════════════════════════════════════════════════════════════
 
def _check_veto(fund: dict, tech: dict) -> VetoResult:
    rsi          = tech.get("rsi_14")
    below_200dma = tech.get("pct_from_200dma", 0)
    macd_bearish = tech.get("macd_bearish_crossover", False)
 
    # V1 — D/E > 3.0 is a veto for ordinary companies, but banks and NBFCs
    # structurally carry high D/E as part of how lending works (they borrow
    # to lend). Punishing them for that would veto nearly every bank in the
    # index. The rulebook's Section 1 Rule F3 already says financial-sector
    # companies should be judged on Capital Adequacy Ratio instead — we
    # apply that same substitution here so the veto stays consistent with
    # how the parameter itself is scored.
    if fund.get("is_financial_sector", False):
        car = fund.get("capital_adequacy_ratio")
        if car is not None and car < 9.0:
            return VetoResult(True, "V1", f"Capital Adequacy Ratio {car:.1f}% is below the 9% regulatory minimum")
    else:
        de_ratio = fund.get("de_ratio")
        if de_ratio and de_ratio > 3.0:
            return VetoResult(True, "V1", f"D/E ratio {de_ratio:.2f} exceeds 3.0 — dangerous leverage")
 
    if rsi and rsi > 82:
        return VetoResult(True, "V2", f"RSI {rsi:.1f} — severely overbought, extreme reading")
 
    if fund.get("consecutive_loss_quarters", 0) >= 3:
        return VetoResult(True, "V3", f"Net loss reported for {fund['consecutive_loss_quarters']} consecutive quarters")
 
    pledge = fund.get("promoter_pledge_pct", 0) or 0
    if pledge > 50:
        return VetoResult(True, "V4", f"Promoter pledge {pledge:.1f}% exceeds 50%")
 
    if fund.get("auditor_resigned_12m", False):
        return VetoResult(True, "V5", "Statutory auditor resigned in last 12 months")
 
    if fund.get("sebi_enforcement", False):
        return VetoResult(True, "V6", "SEBI enforcement/investigation action active")
 
    if fund.get("negative_fcf_quarters", 0) >= 3:
        return VetoResult(True, "V7", f"Negative free cash flow for {fund['negative_fcf_quarters']} consecutive quarters")
 
    # V8 requires all three bear signals simultaneously — checking them as
    # a single "and" condition (rather than three separate vetoes) matches
    # the rulebook's explicit wording: "all three simultaneously."
    if below_200dma < -5 and rsi and rsi < 30 and macd_bearish:
        return VetoResult(True, "V8", f"Price {below_200dma:.1f}% below 200DMA + RSI {rsi:.1f} + MACD bearish crossover")
 
    sold_pct = fund.get("promoter_sold_pct_last_quarter", 0) or 0
    if sold_pct > 5:
        return VetoResult(True, "V9", f"Promoter sold {sold_pct:.1f}% of stake in a single quarter")
 
    if fund.get("consecutive_revenue_decline_quarters", 0) >= 3:
        return VetoResult(True, "V10", f"Revenue declined for {fund['consecutive_revenue_decline_quarters']} consecutive quarters")
 
    return VetoResult(False)
 
 
# ═════════════════════════════════════════════════════════════════════════════
# SECTION 1 — FUNDAMENTAL ANALYSIS (50 points across F1-F5)
# Each function below returns 0 points with "N/A" when the underlying data
# is missing rather than raising an exception — a stock with 8 of 12
# parameters available should still get a partial score, not crash the
# whole pipeline. (Section 12 Rule 3 separately blocks the recommendation
# entirely if 3+ parameters are missing — see _check_data_quality.)
# ═════════════════════════════════════════════════════════════════════════════
 
def _score_f1_revenue_growth(fund: dict) -> ParameterScore:
    growth = fund.get("revenue_growth_yoy")
    if growth is None:
        return ParameterScore("F1", "Revenue Growth (YoY)", "N/A", 0, 10, "Data unavailable")
 
    # yfinance returns growth as a decimal (0.22 = 22%); some manual entry
    # paths may already hand us a percentage. abs(x) <= 2 is a safe
    # heuristic cutoff since no real YoY growth rate is between 100%-200%
    # as a decimal, but plenty of stocks legitimately have 100%+ growth.
    pct = growth * 100 if abs(growth) <= 2 else growth
 
    if pct >= 25:   pts = 10
    elif pct >= 20: pts = 8
    elif pct >= 15: pts = 6
    elif pct >= 10: pts = 4
    elif pct >= 1:  pts = 2
    else:           pts = 0
 
    return ParameterScore("F1", "Revenue Growth (YoY)", f"{pct:.1f}%", pts, 10)
 
 
def _score_f2_eps_growth(fund: dict) -> ParameterScore:
    growth = fund.get("eps_growth_yoy")
    if growth is None:
        return ParameterScore("F2", "EPS Growth (YoY)", "N/A", 0, 10, "Diluted EPS data unavailable")
 
    pct = growth * 100 if abs(growth) <= 2 else growth
 
    if pct >= 25:   pts = 10
    elif pct >= 20: pts = 8
    elif pct >= 15: pts = 6
    elif pct >= 10: pts = 4
    elif pct >= 1:  pts = 2
    else:           pts = 0
 
    # These two flags exist so an upstream data source can tell us it
    # already did the rulebook-mandated cleanup (stripping one-time gains,
    # adjusting for splits) — we just surface that it happened.
    notes = []
    if fund.get("exceptional_items_stripped"):
        notes.append("Exceptional items stripped from EPS")
    if fund.get("stock_split_adjusted"):
        notes.append("Adjusted for stock split/bonus issue")
 
    return ParameterScore("F2", "EPS Growth (YoY)", f"{pct:.1f}%", pts, 10, " | ".join(notes))
 
 
def _score_f3_debt_equity(fund: dict, is_financial: bool) -> ParameterScore:
    """
    Two completely different scoring ladders depending on sector — see the
    comment in _check_veto for why financial companies can't be judged on
    D/E the same way an industrial company can.
    """
    if is_financial:
        car = fund.get("capital_adequacy_ratio")
        if car is None:
            return ParameterScore("F3", "Capital Adequacy Ratio", "N/A", 0, 10, "CAR data unavailable")
        if car > 15:    pts = 10
        elif car >= 13: pts = 7
        elif car >= 11: pts = 4
        else:           pts = 0
        return ParameterScore("F3", "Capital Adequacy Ratio (Financial Sector)", f"{car:.1f}%", pts, 10)
 
    de = fund.get("de_ratio")
    if de is None:
        return ParameterScore("F3", "Debt-to-Equity Ratio", "N/A", 0, 10, "D/E data unavailable")
 
    if de < 0.3:    pts = 10
    elif de < 0.5:  pts = 8
    elif de < 1.0:  pts = 6
    elif de < 1.5:  pts = 3
    elif de < 2.0:  pts = 1
    else:           pts = 0
 
    return ParameterScore("F3", "Debt-to-Equity Ratio", f"{de:.2f}x", pts, 10)
 
 
def _score_f4_roe(fund: dict) -> ParameterScore:
    roe = fund.get("roe_ttm")
    if roe is None:
        return ParameterScore("F4", "Return on Equity (TTM)", "N/A", 0, 10, "ROE data unavailable")
 
    roe_pct = roe * 100 if abs(roe) <= 2 else roe
 
    if roe_pct >= 25:   pts = 10
    elif roe_pct >= 20: pts = 8
    elif roe_pct >= 15: pts = 6
    elif roe_pct >= 10: pts = 4
    elif roe_pct >= 0:  pts = 2
    else:               pts = 0
 
    # A company can post a flattering ROE simply by shrinking its equity
    # base (buybacks) rather than actually earning more. ROCE strips that
    # distortion out, so if ROCE disagrees sharply with ROE, we trust ROCE
    # and cap the score — this directly implements the rulebook's stated
    # cross-check.
    note = ""
    roce = fund.get("roce_ttm")
    if roce is not None:
        roce_pct = roce * 100 if abs(roce) <= 2 else roce
        if roce_pct < 12 and pts > 4:
            pts = 4
            note = f"Capped at 4 pts — ROCE {roce_pct:.1f}% below 12% (possible buyback/low equity distortion)"
 
    return ParameterScore("F4", "Return on Equity (TTM)", f"{roe_pct:.1f}%", pts, 10, note)
 
 
def _score_f5_valuation(fund: dict) -> ParameterScore:
    """Loss-making companies have no P/E, so we fall back to Price/Sales."""
    pe = fund.get("pe_ratio")
 
    if pe is None:
        ps = fund.get("price_to_sales")
        if ps:
            return ParameterScore("F5", "Valuation (P/S — loss-making)", f"P/S: {ps:.1f}x", 4, 10,
                                  "Loss-making company — manual peer comparison recommended")
        return ParameterScore("F5", "Valuation vs Peers (P/E)", "N/A", 0, 10, "No valuation data available")
 
    peer_pe = fund.get("peer_avg_pe")
    if not peer_pe:
        return ParameterScore("F5", "Valuation vs Peers (P/E)", f"P/E: {pe:.1f}x", 5, 10,
                              "Peer average P/E unavailable — neutral 5 pts assigned")
 
    discount = (peer_pe - pe) / peer_pe * 100  # positive = cheaper than peers
 
    if discount >= 40:    pts = 10
    elif discount >= 20:  pts = 8
    elif discount >= -10: pts = 6
    elif discount >= -20: pts = 4
    elif discount >= -40: pts = 2
    else:                 pts = 0
 
    # A P/E this low is often cheap for a reason (accounting fraud, terminal
    # decline) rather than a genuine bargain — cap the reward until a human
    # looks at it instead of auto-awarding full points.
    note = ""
    if pe < 5:
        note = "Very low P/E (<5x) — investigate value trap risk"
        pts = min(pts, 6)
 
    sign = "+" if discount >= 0 else ""
    return ParameterScore(
        "F5", f"Valuation vs Peers (peer avg {peer_pe:.1f}x)",
        f"P/E: {pe:.1f}x ({sign}{discount:.0f}% vs peers)", pts, 10, note,
    )
 
 
# ═════════════════════════════════════════════════════════════════════════════
# SECTION 2 — TECHNICAL ANALYSIS (30 points across T1-T4)
# ═════════════════════════════════════════════════════════════════════════════
 
def _score_t1_200dma(tech: dict) -> ParameterScore:
    pct = tech.get("pct_from_200dma")
    if pct is None:
        return ParameterScore("T1", "Price vs 200 DMA", "N/A", 0, 10, "200 DMA data unavailable")
 
    if pct > 10:    pts = 10
    elif pct > 5:   pts = 8
    elif pct > 0:   pts = 6
    elif pct > -5:  pts = 3
    else:           pts = 0
 
    note = "BUY not allowed unless F-score >= 45/50 AND RSI < 30 (high-risk entry)" if pct < -5 else ""
 
    value = f"{pct:+.1f}% vs 200DMA"
    dma_200 = tech.get("dma_200")
    if dma_200:
        value += f" (200DMA: Rs.{dma_200:.2f})"
 
    return ParameterScore("T1", "Price vs 200-Day Moving Average", value, pts, 10, note)
 
 
def _score_t2_rsi(tech: dict) -> ParameterScore:
    rsi = tech.get("rsi_14")
    if rsi is None:
        return ParameterScore("T2", "RSI (14-Day)", "N/A", 0, 10, "RSI data unavailable")
 
    # This ladder is not symmetric around 50 on purpose — the rulebook
    # rewards the 45-60 "healthy uptrend" zone most, treats deep oversold
    # (25-35) as a lower-confidence opportunity, and punishes both extremes
    # (< 25 or > 80) with zero points.
    if 45 <= rsi <= 60:   pts = 10
    elif 35 <= rsi < 45:  pts = 8
    elif 60 < rsi <= 65:  pts = 7
    elif 25 <= rsi < 35:  pts = 5
    elif 65 < rsi <= 70:  pts = 4
    elif 70 < rsi <= 80:  pts = 2
    else:                 pts = 0
 
    note = ""
    if rsi < 30:
        note = "Oversold — confirm with fundamental score before entry, not an automatic buy"
    elif rsi > 70:
        note = "Overbought — avoid fresh entry at current levels"
 
    return ParameterScore("T2", "RSI (14-Day)", f"{rsi:.1f}", pts, 10, note)
 
 
def _score_t3_macd(tech: dict) -> ParameterScore:
    state = tech.get("macd_signal_state")
    if state is None:
        return ParameterScore("T3", "MACD Signal", "N/A", 0, 5, "MACD data unavailable")
 
    state_map = {
        "bullish_confirmed": (5, "Bullish crossover confirmed + histogram expanding"),
        "bullish_flat":      (3, "MACD above signal but momentum flattening"),
        "neutral":           (2, "MACD and signal sideways — neutral momentum"),
        "bearish":           (1, "MACD below signal line"),
        "bearish_confirmed": (0, "Bearish crossover confirmed + histogram expanding downward"),
    }
    pts, desc = state_map.get(state, (0, "Unknown MACD state"))
 
    # "bullish_confirmed" from data_fetch.py already means the crossover
    # happened, but the rulebook additionally requires the histogram to be
    # growing for 2+ sessions before it counts as fully confirmed — this
    # downgrades the score if that second condition wasn't met upstream.
    if state == "bullish_confirmed" and not tech.get("macd_histogram_expanding", False):
        pts, desc = 3, "Crossover detected but histogram not expanding for 2+ sessions"
 
    return ParameterScore("T3", "MACD Signal", desc, pts, 5)
 
 
def _score_t4_volume(tech: dict) -> ParameterScore:
    vol_pct = tech.get("volume_vs_20d_avg_pct")
    direction = tech.get("price_direction")
    if vol_pct is None or direction is None:
        return ParameterScore("T4", "Volume Pattern", "N/A", 0, 5, "Volume data unavailable")
 
    significant = vol_pct >= 150   # rulebook's exact threshold for "significantly above average"
    above_avg   = vol_pct >= 100
 
    if direction == "up" and significant:
        pts, desc = 5, f"Price rising + volume {vol_pct:.0f}% of 20d avg — strong buy pressure"
    elif direction == "up" and above_avg:
        pts, desc = 3, f"Price rising + volume {vol_pct:.0f}% of 20d avg — normal accumulation"
    elif direction == "up":
        pts, desc = 2, f"Price rising + volume {vol_pct:.0f}% of 20d avg — weak, possibly false breakout"
    elif not above_avg:  # falling, low volume
        pts, desc = 1, f"Price falling + volume {vol_pct:.0f}% of 20d avg — minor selling"
    else:                # falling, high volume — the worst combination
        pts, desc = 0, f"Price falling + volume {vol_pct:.0f}% of 20d avg — heavy distribution"
 
    return ParameterScore("T4", "Volume Pattern", desc, pts, 5)
 
 
# ═════════════════════════════════════════════════════════════════════════════
# SECTION 3 — SENTIMENT & MACRO (20 points across S1-S3)
# ═════════════════════════════════════════════════════════════════════════════
 
def _score_s1_institutional(sentiment_d: dict) -> ParameterScore:
    fii = sentiment_d.get("fii_trend")
    mf  = sentiment_d.get("dii_mf_trend")
    if fii is None or mf is None:
        return ParameterScore("S1", "Institutional Activity (FII + MF)", "N/A", 5, 10,
                              "Shareholding data unavailable — neutral 5 pts assigned")
 
    if fii == "increasing" and mf == "increasing":
        pts, desc = 10, "Both FII and domestic MFs increasing stake"
    elif "increasing" in (fii, mf) and "holding" in (fii, mf):
        pts, desc = 7, "One increasing, other holding steady"
    elif fii == "holding" and mf == "holding":
        pts, desc = 5, "Both holding steady — no significant change"
    elif "decreasing" in (fii, mf) and "holding" in (fii, mf):
        pts, desc = 3, "One reducing stake, other neutral"
    else:
        pts, desc = 0, "Both FII and MFs reducing stake"
 
    # A single large purchase by a top-tier fund is a stronger signal than
    # the aggregate trend, so it can upgrade (never downgrade) the score.
    if sentiment_d.get("block_deal_buy_by_top_mf") and pts < 7:
        pts = 7
        desc += " (upgraded — top-tier MF block deal buy detected)"
 
    return ParameterScore("S1", "Institutional Activity (FII + MF)", desc, pts, 10)
 
 
def _score_s2_promoter(sentiment_d: dict) -> ParameterScore:
    action = sentiment_d.get("promoter_action")
    pledge = sentiment_d.get("promoter_pledge_pct", 0) or 0
    holding_drop = sentiment_d.get("promoter_holding_drop_2q_pct", 0) or 0
 
    # A holding drop this large overrides everything else in this
    # parameter — it's a stronger red flag than the pledge percentage.
    if holding_drop > 3:
        return ParameterScore("S2", "Promoter Activity",
                              f"Holding dropped {holding_drop:.1f}% over 2 quarters", 0, 5,
                              "Auto 0 pts — holding drop exceeds 3% threshold")
 
    if action == "buying":
        pts, desc = 5, "Promoter buying in open market — highest conviction signal"
    elif action == "holding" and pledge < 10:
        pts, desc = 3, f"Holding steady, pledge {pledge:.1f}% (below 10%)"
    elif action == "holding" and pledge <= 30:
        pts, desc = 2, f"Holding steady but pledge {pledge:.1f}% (10-30% range)"
    elif action == "holding":
        pts, desc = 1, f"Pledge {pledge:.1f}% above 30% — concerning"
    else:
        pts, desc = 0, f"Promoter selling or pledge {pledge:.1f}% above 50%"
 
    note = ""
    if sentiment_d.get("promoter_pledge_increased"):
        note = "Pledge % increased — negative even if absolute level is still low"
        pts = max(0, pts - 1)
 
    return ParameterScore("S2", "Promoter Activity", desc, pts, 5, note)
 
 
def _score_s3_macro(macro_d: dict) -> ParameterScore:
    """
    Prefers a pre-computed score (data_fetch.py derives one from live
    Nifty 50 drawdown) but can also build one from raw components if only
    those are available — keeps this function usable in tests without
    needing the live-market code path.
    """
    score = macro_d.get("india_macro_score")
 
    if score is None:
        stance = macro_d.get("rbi_stance")
        gdp    = macro_d.get("gdp_growth_pct")
        phase  = macro_d.get("market_phase")
 
        if stance == "cutting" and gdp and gdp > 6 and phase == "bull":
            score = 5
        elif stance == "stable" and gdp and gdp > 5 and phase in ("bull", "neutral"):
            score = 3
        elif stance in ("cutting", "stable") and phase == "neutral":
            score = 2
        elif stance == "hiking" or phase == "correction":
            score = 1
        elif phase == "crash":
            score = 0
        else:
            score = 2  # no strong signal either way
 
    descriptions = {
        5: "RBI cutting + positive GDP + broad market bull phase",
        4: "Mostly positive macro environment",
        3: "Stable rates + moderate GDP + neutral market",
        2: "Mixed macro signals",
        1: "Rate hikes / slowing GDP / market correction",
        0: "Active crisis / recession / market crash (>20% from peak)",
    }
    desc = descriptions.get(int(score), f"Macro score: {score}/5")
    return ParameterScore("S3", "Macro Environment (India)", desc, float(score), 5)
 
 
# ═════════════════════════════════════════════════════════════════════════════
# SECTION 11 — SPECIAL CASE ADJUSTMENTS
# These run AFTER the 12 base parameters are scored and adjust points in
# place for situations the base rulebook doesn't handle: brand-new listings,
# stocks in a cyclical industry, and companies just turning profitable.
# ═════════════════════════════════════════════════════════════════════════════
 
def _apply_special_case_rules(
    params: list[ParameterScore], fund: dict
) -> tuple[list[ParameterScore], list[str]]:
    notes: list[str] = []
 
    def _adjust(code: str, delta: float, note_suffix: str) -> None:
        """Find a parameter by code and nudge its points, logging why."""
        for p in params:
            if p.code == code:
                p.points = max(0, p.points - delta) if delta > 0 else p.points
                if note_suffix:
                    p.note = f"{p.note} | {note_suffix}".strip(" |")
 
    if fund.get("is_ipo_stock", False):
        _adjust("S1", 3, "IPO risk penalty (-3 pts)")
        _adjust("S2", 2, "IPO risk penalty (-2 pts)")
        notes.append("IPO penalty applied — stock listed less than 1 year")
 
        if fund.get("drhp_miss_20pct"):
            _adjust("F1", 3, "DRHP miss penalty (-3 pts)")
            _adjust("F2", 2, "DRHP miss penalty (-2 pts)")
            notes.append("DRHP miss penalty — company missed its own IPO prospectus projections by >20%")
 
        if fund.get("lockin_expiry_90d"):
            _adjust("S1", 3, "Lock-in expiry within 90 days penalty")
            notes.append("Lock-in expiry penalty — large PE/VC lock-in expiring within 90 days")
 
        if fund.get("ofs_heavy_ipo"):
            for p in params:
                if p.code == "S2":
                    p.points = min(p.points, 5)
                    p.note = f"{p.note} | OFS-heavy IPO: capped at 5 pts".strip(" |")
            notes.append("OFS-heavy IPO — management quality dimension capped at 5 pts")
 
    # Cyclical sector position (metals, auto, real estate, cement). Late
    # cycle gets penalised because these sectors round-trip hard; mid cycle
    # gets a small bonus because that's historically the best entry window.
    cycle = fund.get("cycle_position")
    if cycle == "late":
        _adjust("F1", 3, "")
        _adjust("F2", 2, "")
        notes.append("Cyclical late-cycle penalty applied (-5 pts)")
    elif cycle == "mid":
        for p in params:
            if p.code == "F1":
                p.points = min(p.max_points, p.points + 3)
        notes.append("Cyclical mid-cycle bonus applied (+3 pts on Revenue Growth)")
 
    # Turnaround stocks (loss-making company just turning profitable) need
    # at least 2 clean quarters before we trust the numbers at all, and
    # even then the rulebook caps total conviction at 70/100 — a turnaround
    # is inherently less certain than an established compounder.
    if fund.get("is_turnaround", False):
        profitable_quarters = fund.get("consecutive_profitable_quarters", 0)
        if profitable_quarters < 2:
            for p in params:
                p.points = 0
            notes.append("BLOCKED: turnaround stock needs 2+ consecutive profitable quarters before scoring")
        else:
            total = sum(p.points for p in params)
            if total > 70:
                scale = 70 / total
                for p in params:
                    p.points = round(p.points * scale, 1)
                notes.append("Turnaround cap applied — total score capped at 70/100")
 
    return params, notes
 
 
# ═════════════════════════════════════════════════════════════════════════════
# SECTION 4 — SCORE TO DECISION
# ═════════════════════════════════════════════════════════════════════════════
 
def _map_score_to_decision(score: float) -> str:
    if score >= 75:   return "STRONG BUY"
    if score >= 60:   return "BUY"
    if score >= 45:   return "HOLD"
    if score >= 30:   return "SELL"
    return "STRONG SELL"
 
 
# ═════════════════════════════════════════════════════════════════════════════
# SECTION 6 — ENTRY ELIGIBILITY
# Getting a BUY score is not the same as being allowed to buy for the
# 20-30% return target — the rulebook adds 7 stricter gates on top. This
# function checks all 7 and reports every failing one (not just the
# first) so the user can see the full picture at once.
# ═════════════════════════════════════════════════════════════════════════════
 
def _check_entry_eligibility(
    result: ScorecardResult, fund: dict, tech: dict
) -> tuple[bool, list[str]]:
    blockers = []
 
    if result.total_score < 65:
        blockers.append(f"Total score {result.total_score:.0f}/100 below the 65 minimum for this target")
 
    eps_growth = fund.get("eps_growth_yoy", 0) or 0
    eps_pct = eps_growth * 100 if abs(eps_growth) <= 2 else eps_growth
    if eps_pct < 20:
        blockers.append(f"EPS growth {eps_pct:.1f}% below 20% YoY (mandatory, no exceptions)")
 
    peg = fund.get("peg_ratio")
    if peg is not None and peg >= 1.5:
        blockers.append(f"PEG ratio {peg:.2f} at or above 1.5")
 
    intrinsic_discount = fund.get("pct_below_intrinsic_value")
    if intrinsic_discount is not None and intrinsic_discount < 10:
        blockers.append(f"Only {intrinsic_discount:.1f}% below intrinsic value (need at least 10%)")
 
    pct_from_200dma = tech.get("pct_from_200dma", 0)
    if pct_from_200dma < 0:
        blockers.append(f"{abs(pct_from_200dma):.1f}% below 200 DMA — must be trading above it")
 
    rsi = tech.get("rsi_14", 0) or 0
    if rsi >= 70:
        blockers.append(f"RSI {rsi:.1f} at or above 70 — overbought for a fresh entry")
 
    run_up = fund.get("price_runup_3m_pct", 0) or 0
    if run_up > 30:
        blockers.append(f"Ran up {run_up:.0f}% in the last 3 months without a fundamental re-rating")
 
    return len(blockers) == 0, blockers
 
 
# ═════════════════════════════════════════════════════════════════════════════
# SECTIONS 8 & 9 — PRICE TARGETS
# One fixed formula applied to every stock: -8% stop loss (Section 9's
# "hard, non-negotiable" rule), +20%/+35% profit-booking targets (Section 8).
# These are set even for a vetoed STRONG SELL so an existing holder still
# sees where their exit levels are.
# ═════════════════════════════════════════════════════════════════════════════
 
def _set_price_targets(result: ScorecardResult, fund: dict, ohlcv: dict) -> None:
    price = fund.get("current_price")
    if not price and ohlcv.get("close"):
        price = ohlcv["close"][-1]
    if not price:
        return
 
    result.entry_price = round(price, 2)
    result.stop_loss    = round(price * 0.92, 2)
    result.target_1     = round(price * 1.20, 2)
    result.target_2     = round(price * 1.35, 2)
 
 
# ═════════════════════════════════════════════════════════════════════════════
# KEY RISKS
# Not part of the numeric rulebook — this is a short, readable summary
# built from whichever parameters look weak, so a user doesn't have to
# read all 12 rows to understand what could go wrong.
# ═════════════════════════════════════════════════════════════════════════════
 
def _build_key_risks(fund: dict, tech: dict, sentiment_d: dict) -> list[str]:
    risks = []
 
    rsi = tech.get("rsi_14", 0) or 0
    if rsi > 65:
        risks.append(f"Technical: RSI at {rsi:.0f} — momentum may be stretched")
 
    de = fund.get("de_ratio", 0) or 0
    if de > 1.0:
        risks.append(f"Balance sheet: Elevated D/E of {de:.2f}x — interest rate sensitivity")
 
    pledge = sentiment_d.get("promoter_pledge_pct", 0) or 0
    if pledge > 10:
        risks.append(f"Governance: Promoter pledge at {pledge:.1f}% — margin call risk")
 
    pe = fund.get("pe_ratio", 0) or 0
    if pe > 40:
        risks.append(f"Valuation: Premium P/E of {pe:.1f}x — de-rating risk if growth misses")
 
    if not risks:
        risks.append("No major red flags identified — standard market and sector risks apply")
 
    # Every stock carries these regardless of its own numbers.
    risks.append("Regulatory/policy changes impacting the sector")
    risks.append("Global macro headwinds — USD strength, FII outflows, crude oil price spike")
 
    return risks[:5]
 
 
# ═════════════════════════════════════════════════════════════════════════════
# SECTION 12 — DATA QUALITY
# If too much of the underlying data is missing, the rulebook says to
# withhold the recommendation entirely rather than present a score built
# mostly on defaults as if it were reliable.
# ═════════════════════════════════════════════════════════════════════════════
 
def _check_data_quality(result: ScorecardResult, fund: dict) -> None:
    missing = sum(1 for p in result.parameters if p.value == "N/A")
    if missing >= 3:
        result.recommendation = "INSUFFICIENT DATA"
        result.data_quality_flags.append(
            f"{missing} of 12 parameters unavailable — recommendation withheld (Section 12 Rule 3)"
        )
 
    data_age = fund.get("data_age_days", 0)
    if data_age > 120:
        result.data_quality_flags.append(f"Financial data is {data_age} days old (>120 days) — confidence reduced")
 
 
# ═════════════════════════════════════════════════════════════════════════════
# SECTION 13 — OUTPUT FORMAT
# Turns a ScorecardResult into the exact plain-text report layout the
# rulebook specifies. This string is what gets embedded in the PDF and
# used as the raw analyst note — the dashboard reads the structured
# ScorecardResult fields directly instead of re-parsing this text.
# ═════════════════════════════════════════════════════════════════════════════
 
def format_scorecard(sc: ScorecardResult) -> str:
    lines = [
        f"STOCK: {sc.company_name} | {sc.ticker}",
        f"DATE: {sc.date}",
        f"RECOMMENDATION: {sc.recommendation}",
        "",
        "SCORE BREAKDOWN:",
        f"  Fundamental:  {sc.fundamental_score:.0f}/50",
        f"  Technical:    {sc.technical_score:.0f}/30",
        f"  Sentiment:    {sc.sentiment_score:.0f}/20",
        f"  TOTAL:        {sc.total_score:.0f}/100",
        "",
        f"VETO CHECK: {'FAIL — ' + sc.veto.rule + ': ' + sc.veto.reason if sc.veto.triggered else 'PASS'}",
        "",
        "PARAMETER DETAILS:",
    ]
 
    for p in sc.parameters:
        line = f"  {p.code} {p.name}: {p.value} -> {p.points:.0f}/{p.max_points:.0f} pts"
        if p.note:
            line += f"  [{p.note}]"
        lines.append(line)
    lines.append("")
 
    if sc.entry_price:
        # These four numbers (current price, -8%, +20%, +35%) are always
        # computed the same way regardless of recommendation — but
        # labelling them "ENTRY PRICE" and "book 30% of position" only
        # makes sense on a BUY/STRONG BUY. Showing that exact language
        # next to a SELL recommendation reads as contradictory advice
        # (buy in, then immediately plan to take profit on a stock the
        # rulebook just said to sell), so the framing below branches on
        # the recommendation instead of always using buy-side wording.
        if sc.recommendation in ("STRONG BUY", "BUY"):
            lines += [
                f"ENTRY PRICE:  Rs.{sc.entry_price:,.2f}",
                f"STOP LOSS:    Rs.{sc.stop_loss:,.2f}  (8% below entry — hard rule)",
                f"TARGET 1:     Rs.{sc.target_1:,.2f}  (+20% — book 30% of position)",
                f"TARGET 2:     Rs.{sc.target_2:,.2f}  (+35% — book another 30%)",
                "TARGET 3:     Trailing 10% stop on remaining 40%",
                "",
            ]
        elif sc.recommendation in ("SELL", "STRONG SELL"):
            lines += [
                f"CURRENT PRICE: Rs.{sc.entry_price:,.2f}",
                f"PROTECTIVE STOP (if already holding): Rs.{sc.stop_loss:,.2f}  (8% below current price)",
                "NOTE: Score does not support a fresh entry — profit targets are not shown "
                "because this is a SELL/REDUCE call, not a buy setup.",
                "",
            ]
        else:  # HOLD or INSUFFICIENT DATA
            lines += [
                f"CURRENT PRICE: Rs.{sc.entry_price:,.2f}",
                f"PROTECTIVE STOP (if already holding): Rs.{sc.stop_loss:,.2f}  (8% below current price)",
                f"IF ALREADY HOLDING — TARGET 1: Rs.{sc.target_1:,.2f}  (+20% — book 30% of position)",
                f"IF ALREADY HOLDING — TARGET 2: Rs.{sc.target_2:,.2f}  (+35% — book another 30%)",
                "",
            ]
 
    if sc.entry_eligible:
        lines.append("ENTRY ELIGIBILITY (20-30% Return Target): ALL CONDITIONS MET")
    else:
        lines.append("ENTRY ELIGIBILITY (20-30% Return Target): BLOCKED")
        lines += [f"  - {b}" for b in sc.entry_blockers]
    lines.append("")
 
    lines.append("KEY RISKS:")
    lines += [f"  {i}. {r}" for i, r in enumerate(sc.key_risks, 1)]
    lines.append("")
    lines.append(f"NEXT REVIEW DATE: {sc.next_review}")
 
    if sc.data_quality_flags:
        lines.append("")
        lines.append("DATA QUALITY FLAGS:")
        lines += [f"  {f}" for f in sc.data_quality_flags]
 
    return "\n".join(lines)
 