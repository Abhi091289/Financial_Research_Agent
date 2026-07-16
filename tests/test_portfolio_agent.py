"""
tests/test_portfolio_agent.py
-------------------------------
Tests for Agent 8 — Portfolio Analyzer.
Covers: file parsing (CSV/XLSX, multiple broker formats), per-holding
scoring with mocked market data, action-derivation logic, and the
financial-sector veto fix (Section 1 Rule F3 / Section 5 V1 interaction).
"""

from __future__ import annotations

import asyncio
import io
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest


SAMPLE_CSV = (
    '"Instrument","Qty.","Avg. cost","LTP","Invested","Cur. val","P&L","Net chg.","Day chg.",""\n'
    '"IRFC",4,134.04,90.55,536.18,362.2,-173.98,-32.45,-0.09,""\n'
    '"ITC",1,441.95,287.5,441.95,287.5,-154.45,-34.95,-1.13,""\n'
    '"NTPC",1,327.7,353,327.7,353,25.3,7.72,-0.87,""\n'
    '"SULA",6,306.9,153.2,1841.4,919.2,-922.2,-50.08,0.03,""\n'
    '"SUZLON",3,56.14,57.49,168.43,172.47,4.04,2.4,0.49,""\n'
    '"TCS",1,2995,2052.5,2995,2052.5,-942.5,-31.47,-2.16,""\n'
)


# ─────────────────────────────────────────────────────────────────────────────
# File parsing
# ─────────────────────────────────────────────────────────────────────────────
def test_parse_real_zerodha_csv():
    """Parses the exact broker export format with all 6 sample holdings."""
    from agents.portfolio_agent import parse_portfolio_file

    holdings = parse_portfolio_file(SAMPLE_CSV.encode("utf-8"), "holdings.csv")

    assert len(holdings) == 6
    tickers = {h.raw_instrument for h in holdings}
    assert tickers == {"IRFC", "ITC", "NTPC", "SULA", "SUZLON", "TCS"}


def test_parse_resolves_ns_suffix():
    """Indian tickers without an exchange suffix should get .NS appended."""
    from agents.portfolio_agent import parse_portfolio_file

    holdings = parse_portfolio_file(SAMPLE_CSV.encode("utf-8"), "holdings.csv")
    tcs = next(h for h in holdings if h.raw_instrument == "TCS")

    assert tcs.ticker == "TCS.NS"


def test_parse_computes_invested_when_missing():
    """If the Invested column is absent, qty * avg_cost should be computed."""
    from agents.portfolio_agent import parse_portfolio_file

    csv_no_invested = (
        '"Instrument","Qty.","Avg. cost"\n'
        '"WIPRO",10,250.00\n'
    )
    holdings = parse_portfolio_file(csv_no_invested.encode("utf-8"), "holdings.csv")

    assert len(holdings) == 1
    assert holdings[0].invested == 2500.0


def test_parse_skips_blank_trailing_rows():
    """Broker exports often have a trailing blank row — must not crash or produce a phantom holding."""
    from agents.portfolio_agent import parse_portfolio_file

    csv_with_blank = SAMPLE_CSV + '"",,,,,,,,,""\n'
    holdings = parse_portfolio_file(csv_with_blank.encode("utf-8"), "holdings.csv")

    assert len(holdings) == 6  # blank row should not appear as a 7th holding


def test_parse_rejects_missing_required_columns():
    """A file missing Instrument/Qty/Avg cost should raise a clear ValueError."""
    from agents.portfolio_agent import parse_portfolio_file

    bad_csv = '"Foo","Bar"\n"x","y"\n'
    with pytest.raises(ValueError, match="required column"):
        parse_portfolio_file(bad_csv.encode("utf-8"), "bad.csv")


def test_parse_rejects_empty_file():
    """A file with headers but no data rows should raise a clear ValueError."""
    from agents.portfolio_agent import parse_portfolio_file

    header_only = '"Instrument","Qty.","Avg. cost"\n'
    with pytest.raises(ValueError, match="No valid holdings"):
        parse_portfolio_file(header_only.encode("utf-8"), "empty.csv")


def test_parse_handles_alternate_column_names():
    """Aliased column names from other brokers should still be recognised."""
    from agents.portfolio_agent import parse_portfolio_file

    alt_csv = (
        '"Stock Name","Quantity","Buying Price"\n'
        '"RELIANCE",5,2400.00\n'
    )
    holdings = parse_portfolio_file(alt_csv.encode("utf-8"), "alt.csv")

    assert len(holdings) == 1
    assert holdings[0].raw_instrument == "RELIANCE"
    assert holdings[0].qty == 5
    assert holdings[0].avg_cost == 2400.00


def test_parse_xlsx_format():
    """Same parser should also accept an .xlsx file with identical columns."""
    from agents.portfolio_agent import parse_portfolio_file

    df = pd.DataFrame({
        "Instrument": ["INFY"],
        "Qty.": [2],
        "Avg. cost": [1500.0],
    })
    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    buf.seek(0)

    holdings = parse_portfolio_file(buf.read(), "holdings.xlsx")
    assert len(holdings) == 1
    assert holdings[0].raw_instrument == "INFY"


def test_parse_row_with_bad_quantity_is_skipped_without_crashing():
    """
    A row with a real instrument name but an invalid quantity (e.g. text,
    zero, or negative) should be dropped, and the other valid rows in the
    same file must still parse successfully.
    """
    from agents.portfolio_agent import parse_portfolio_file

    csv = (
        '"Instrument","Qty.","Avg. cost"\n'
        '"GOODSTOCK",5,100.0\n'
        '"BADQTY",0,100.0\n'
    )
    holdings = parse_portfolio_file(csv.encode("utf-8"), "holdings.csv")

    assert len(holdings) == 1
    assert holdings[0].raw_instrument == "GOODSTOCK"


def test_parse_row_with_bad_avg_cost_is_skipped_without_crashing():
    """Same as above but for an invalid Avg. cost value instead of Qty."""
    from agents.portfolio_agent import parse_portfolio_file

    csv = (
        '"Instrument","Qty.","Avg. cost"\n'
        '"GOODSTOCK",5,100.0\n'
        '"BADCOST",3,-50.0\n'
    )
    holdings = parse_portfolio_file(csv.encode("utf-8"), "holdings.csv")

    assert len(holdings) == 1
    assert holdings[0].raw_instrument == "GOODSTOCK"


# ─────────────────────────────────────────────────────────────────────────────
# Scoring + action derivation (mocked market data — no live network calls)
# ─────────────────────────────────────────────────────────────────────────────
def _mock_fundamentals(ticker: str, **overrides) -> dict:
    base = {
        "current_price": 100.0,
        "company_name": ticker,
        "pe_ratio": 20.0,
        "revenue_growth_yoy": 0.15,
        "eps_growth_yoy": 0.15,
        "de_ratio": 0.5,
        "roe_ttm": 0.18,
        "sector": "Industrials",
        "is_financial_sector": False,
        "consecutive_loss_quarters": 0,
    }
    base.update(overrides)
    return base


def _mock_fetch_data_factory(fundamentals_by_ticker: dict[str, dict]):
    async def _fake_fetch_data(state):
        ticker = state["ticker"]
        fund = fundamentals_by_ticker.get(ticker, _mock_fundamentals(ticker))
        price = fund["current_price"]
        return {
            "price_data": {
                "fundamentals": fund,
                "technicals": {
                    "rsi_14": 52.0,
                    "pct_from_200dma": 3.5,
                    "dma_200": price * 0.95,
                    "macd_signal_state": "bullish_flat",
                    "macd_histogram_expanding": False,
                    "volume_vs_20d_avg_pct": 110,
                    "price_direction": "up",
                },
                "ohlcv": {"close": [price] * 5},
            },
            "macro_data": {"india_macro_score": 4, "market_phase": "bull"},
        }
    return _fake_fetch_data


@pytest.mark.asyncio
async def test_analyze_portfolio_scores_all_holdings():
    """Every parsed holding should come back with a populated score/recommendation."""
    import agents.data_fetch
    from agents.portfolio_agent import parse_portfolio_file, analyze_portfolio

    holdings = parse_portfolio_file(SAMPLE_CSV.encode("utf-8"), "holdings.csv")
    mock_data = {h.ticker: _mock_fundamentals(h.ticker) for h in holdings}

    with patch.object(agents.data_fetch, "fetch_data", side_effect=_mock_fetch_data_factory(mock_data)):
        summary = await analyze_portfolio(holdings, period="6mo", include_macro=True)

    assert summary.total_holdings == 6
    for h in summary.holdings:
        assert h.recommendation in (
            "STRONG BUY", "BUY", "HOLD", "SELL", "STRONG SELL", "INSUFFICIENT DATA", "ERROR"
        )
        assert h.error is None


@pytest.mark.asyncio
async def test_financial_sector_not_falsely_vetoed_on_high_de():
    """
    Regression test for the V1 veto bug: an NBFC/bank with high D/E but
    healthy Capital Adequacy Ratio must NOT be auto-vetoed. Section 1 Rule F3
    explicitly routes financial-sector companies to CAR instead of D/E.
    """
    import agents.data_fetch
    from agents.portfolio_agent import parse_portfolio_file, analyze_portfolio

    csv = '"Instrument","Qty.","Avg. cost"\n"IRFC",4,134.04\n'
    holdings = parse_portfolio_file(csv.encode("utf-8"), "holdings.csv")

    mock_data = {
        "IRFC.NS": _mock_fundamentals(
            "IRFC.NS",
            sector="Financial Services",
            is_financial_sector=True,
            de_ratio=6.8,                 # would trip V1 if sector check were missing
            capital_adequacy_ratio=16.5,  # healthy — should NOT veto
        )
    }

    with patch.object(agents.data_fetch, "fetch_data", side_effect=_mock_fetch_data_factory(mock_data)):
        summary = await analyze_portfolio(holdings, period="6mo", include_macro=True)

    irfc = summary.holdings[0]
    assert irfc.veto_triggered is False, (
        f"IRFC should not be vetoed (CAR=16.5%% is healthy) but got: {irfc.veto_reason}"
    )


@pytest.mark.asyncio
async def test_financial_sector_vetoed_on_weak_car():
    """A financial-sector company with critically low CAR (<9%) should still veto."""
    import agents.data_fetch
    from agents.portfolio_agent import parse_portfolio_file, analyze_portfolio

    csv = '"Instrument","Qty.","Avg. cost"\n"WEAKBANK",1,100.0\n'
    holdings = parse_portfolio_file(csv.encode("utf-8"), "holdings.csv")

    mock_data = {
        "WEAKBANK.NS": _mock_fundamentals(
            "WEAKBANK.NS",
            sector="Financial Services",
            is_financial_sector=True,
            de_ratio=6.8,
            capital_adequacy_ratio=7.5,  # below 9% regulatory minimum
        )
    }

    with patch.object(agents.data_fetch, "fetch_data", side_effect=_mock_fetch_data_factory(mock_data)):
        summary = await analyze_portfolio(holdings, period="6mo", include_macro=True)

    assert summary.holdings[0].veto_triggered is True
    assert "Capital Adequacy" in summary.holdings[0].veto_reason


@pytest.mark.asyncio
async def test_stop_loss_action_when_down_more_than_8_pct():
    """A position down >8% from buy price should be flagged EXIT regardless of score."""
    import agents.data_fetch
    from agents.portfolio_agent import parse_portfolio_file, analyze_portfolio

    csv = '"Instrument","Qty.","Avg. cost"\n"SULA",6,306.90\n'
    holdings = parse_portfolio_file(csv.encode("utf-8"), "holdings.csv")

    # Current price way below avg cost -> deep loss
    mock_data = {"SULA.NS": _mock_fundamentals("SULA.NS", current_price=140.80)}

    with patch.object(agents.data_fetch, "fetch_data", side_effect=_mock_fetch_data_factory(mock_data)):
        summary = await analyze_portfolio(holdings, period="6mo", include_macro=True)

    sula = summary.holdings[0]
    assert sula.pnl_pct is not None and sula.pnl_pct < -8
    assert "STOP LOSS" in sula.action.upper() or "EXIT" in sula.action.upper()


@pytest.mark.asyncio
async def test_handles_per_holding_fetch_failure_gracefully():
    """If one ticker's data fetch throws, that holding should report an error, not crash the batch."""
    import agents.data_fetch
    from agents.portfolio_agent import parse_portfolio_file, analyze_portfolio

    csv = '"Instrument","Qty.","Avg. cost"\n"BADTICKER",1,100.0\n'
    holdings = parse_portfolio_file(csv.encode("utf-8"), "holdings.csv")

    async def _failing_fetch(state):
        raise RuntimeError("simulated network failure")

    with patch.object(agents.data_fetch, "fetch_data", side_effect=_failing_fetch):
        summary = await analyze_portfolio(holdings, period="6mo", include_macro=True)

    assert summary.holdings[0].error is not None
    assert summary.holdings[0].recommendation == "ERROR"
    assert summary.error_count == 1


@pytest.mark.asyncio
async def test_portfolio_summary_totals_correct():
    """Total invested/current/P&L roll-up math should be correct across holdings."""
    import agents.data_fetch
    from agents.portfolio_agent import parse_portfolio_file, analyze_portfolio

    csv = (
        '"Instrument","Qty.","Avg. cost"\n'
        '"A",10,100.0\n'
        '"B",5,200.0\n'
    )
    holdings = parse_portfolio_file(csv.encode("utf-8"), "holdings.csv")

    mock_data = {
        "A.NS": _mock_fundamentals("A.NS", current_price=110.0),   # +100 pnl
        "B.NS": _mock_fundamentals("B.NS", current_price=180.0),   # -100 pnl
    }

    with patch.object(agents.data_fetch, "fetch_data", side_effect=_mock_fetch_data_factory(mock_data)):
        summary = await analyze_portfolio(holdings, period="6mo", include_macro=True)

    assert summary.total_invested == 2000.0   # 10*100 + 5*200
    assert summary.total_current_value == 2000.0  # 10*110 + 5*180
    assert summary.total_pnl == 0.0


# ─────────────────────────────────────────────────────────────────────────────
# PDF report generation
# ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_portfolio_report_generates_file(tmp_path, monkeypatch):
    """write_portfolio_report should produce a non-empty file (PDF or HTML fallback)."""
    import agents.data_fetch
    from agents.portfolio_agent import parse_portfolio_file, analyze_portfolio
    from agents.portfolio_report import write_portfolio_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "templates").mkdir()
    # Copy the real template so the test doesn't depend on cwd tricks alone
    import shutil
    src_template = Path(__file__).parent.parent / "templates" / "portfolio_report.html.j2"
    shutil.copy(src_template, tmp_path / "templates" / "portfolio_report.html.j2")

    csv = '"Instrument","Qty.","Avg. cost"\n"TCS",1,2995.0\n'
    holdings = parse_portfolio_file(csv.encode("utf-8"), "holdings.csv")
    mock_data = {"TCS.NS": _mock_fundamentals("TCS.NS", current_price=3450.0)}

    with patch.object(agents.data_fetch, "fetch_data", side_effect=_mock_fetch_data_factory(mock_data)):
        summary = await analyze_portfolio(holdings, period="6mo", include_macro=True)

    report_path = write_portfolio_report(summary)
    assert Path(report_path).exists()
    assert Path(report_path).stat().st_size > 500
