"""
tests/test_data_fetch.py
Unit tests for the Data Fetch agent.
"""

import pytest
from unittest.mock import patch, MagicMock
import pandas as pd
import numpy as np


@pytest.fixture
def base_state():
    return {
        "ticker": "AAPL",
        "period": "3mo",
        "anomaly_threshold": 2.5,
        "include_sec": False,
        "include_macro": False,
        "errors": [],
    }


@pytest.mark.asyncio
async def test_fetch_data_returns_price_data(base_state):
    """fetch_data should always return price_data key."""
    from agents.data_fetch import fetch_data

    # Use real yfinance call with a very short period to keep it fast
    result = await fetch_data(base_state)

    assert "price_data" in result
    assert "macro_data" in result


@pytest.mark.asyncio
async def test_fetch_data_ohlcv_shape(base_state):
    """OHLCV arrays should all have the same length."""
    from agents.data_fetch import fetch_data

    result = await fetch_data(base_state)
    ohlcv = result["price_data"].get("ohlcv", {})

    if "dates" in ohlcv and ohlcv["dates"]:
        n = len(ohlcv["dates"])
        assert len(ohlcv["close"]) == n
        assert len(ohlcv["volume"]) == n
        assert len(ohlcv["open"]) == n


@pytest.mark.asyncio
async def test_fetch_data_fundamentals_keys():
    """Fundamentals dict should always contain the required scoring-engine keys."""
    import agents.data_fetch
    from agents.data_fetch import fetch_data
    from unittest.mock import patch
    import pandas as pd
    import numpy as np

    # Synthetic 60-day OHLCV DataFrame — no network call needed
    dates = pd.date_range(end="2025-06-01", periods=60, freq="B", tz="UTC")
    price = 1500.0
    hist = pd.DataFrame({
        "Open":   np.full(len(dates), price),
        "High":   np.full(len(dates), price * 1.01),
        "Low":    np.full(len(dates), price * 0.99),
        "Close":  np.linspace(price, price * 1.05, len(dates)),
        "Volume": np.full(len(dates), 1_000_000),
    }, index=dates)

    mock_info = {
        "longName": "Apple Inc",
        "sector": "Technology",
        "currentPrice": 1500.0,
        "trailingPE": 28.5,
        "trailingEps": 52.6,
        "beta": 1.2,
        "marketCap": 2_500_000_000_000,
        "fiftyTwoWeekHigh": 1800.0,
        "fiftyTwoWeekLow": 1100.0,
        "targetMeanPrice": 1700.0,
        "recommendationKey": "buy",
        "revenueGrowth": 0.08,
        "returnOnEquity": 0.35,
        "debtToEquity": 5.0,
    }

    class _FakeTicker:
        def history(self, **_): return hist
        info = mock_info

    with patch("yfinance.Ticker", return_value=_FakeTicker()):
        result = await fetch_data({"ticker": "AAPL", "period": "3mo", "include_macro": False})

    fund = result["price_data"].get("fundamentals", {})
    expected_keys = ["pe_ratio", "eps", "beta", "market_cap_b", "52w_high", "52w_low"]
    for key in expected_keys:
        assert key in fund, f"Missing fundamental key: {key}"


@pytest.mark.asyncio
async def test_invalid_ticker_returns_error():
    """An invalid ticker should return an error dict, not raise an exception."""
    from agents.data_fetch import fetch_data

    state = {
        "ticker": "XXXXXXXXXINVALID",
        "period": "1mo",
        "include_macro": False,
    }
    result = await fetch_data(state)
    # Should not raise — pipeline continues gracefully
    assert "price_data" in result or "macro_data" in result


def test_to_list_conversion():
    """_to_list should round values to 4 decimal places."""
    from agents.data_fetch import _to_list

    series = pd.Series([1.123456, 2.654321, 3.0])
    result = _to_list(series)

    assert result == [1.1235, 2.6543, 3.0]


def test_safe_helper():
    """_safe should extract dict values and treat NaN as None."""
    from agents.data_fetch import _safe
    import math

    assert _safe({"a": 1}, "a") == 1
    assert _safe({"a": math.nan}, "a") is None
    assert _safe({}, "missing", "default") == "default"
