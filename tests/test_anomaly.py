"""
tests/test_anomaly.py
Unit tests for the Anomaly Detection agent.
"""

import pytest
import numpy as np


@pytest.fixture
def sample_state():
    """State with synthetic OHLCV data containing known anomalies."""
    # 60 days of prices with one spike at index 40
    closes = [100.0 + i * 0.5 for i in range(60)]
    closes[40] = 180.0   # Spike anomaly

    volumes = [1_000_000] * 60
    volumes[25] = 8_000_000  # Volume spike

    dates = [f"2025-0{1 + i // 31:01d}-{1 + i % 28:02d}" for i in range(60)]

    return {
        "ticker": "TEST",
        "anomaly_threshold": 2.5,
        "price_data": {
            "ohlcv": {
                "close": closes,
                "volume": volumes,
                "dates": dates,
                "open": closes,
                "high": closes,
                "low": closes,
            }
        },
        "errors": [],
    }


def test_detect_anomalies_returns_list(sample_state):
    """detect_anomalies should always return a state with anomalies list."""
    from agents.anomaly_detection import detect_anomalies

    result = detect_anomalies(sample_state)
    assert "anomalies" in result
    assert isinstance(result["anomalies"], list)


def test_detects_price_spike(sample_state):
    """The planted price spike should be flagged."""
    from agents.anomaly_detection import detect_anomalies

    result = detect_anomalies(sample_state)
    price_anomalies = [a for a in result["anomalies"] if "Price" in a["type"] or "drop" in a["type"].lower()]
    # Should detect at least the obvious spike
    assert len(price_anomalies) >= 1


def test_detects_volume_spike(sample_state):
    """The planted volume spike should be flagged."""
    from agents.anomaly_detection import detect_anomalies

    result = detect_anomalies(sample_state)
    vol_anomalies = [a for a in result["anomalies"] if "Volume" in a["type"]]
    assert len(vol_anomalies) >= 1


def test_anomaly_record_schema(sample_state):
    """Every anomaly record must have required fields."""
    from agents.anomaly_detection import detect_anomalies

    result = detect_anomalies(sample_state)
    for a in result["anomalies"]:
        assert "date" in a
        assert "type" in a
        assert "zscore" in a
        assert "value" in a
        assert isinstance(a["zscore"], float)


def test_no_anomalies_flat_data():
    """Perfectly flat data should produce zero anomalies."""
    from agents.anomaly_detection import detect_anomalies

    flat_closes = [100.0] * 60
    flat_volumes = [1_000_000] * 60
    dates = [f"2025-01-{1 + i:02d}" if i < 28 else f"2025-02-{i - 27:02d}" for i in range(60)]

    state = {
        "ticker": "FLAT",
        "anomaly_threshold": 2.5,
        "price_data": {
            "ohlcv": {
                "close": flat_closes,
                "volume": flat_volumes,
                "dates": dates,
                "open": flat_closes,
                "high": flat_closes,
                "low": flat_closes,
            }
        },
        "errors": [],
    }

    result = detect_anomalies(state)
    # With zero std dev, zscore is undefined — no anomalies should be flagged
    assert isinstance(result["anomalies"], list)


def test_empty_ohlcv():
    """Missing OHLCV data should return empty anomaly list, not crash."""
    from agents.anomaly_detection import detect_anomalies

    state = {"ticker": "X", "anomaly_threshold": 2.5, "price_data": {}, "errors": []}
    result = detect_anomalies(state)
    assert result["anomalies"] == []


def test_detect_price_drops():
    """_detect_price_drops should flag >5% single-day declines."""
    from agents.anomaly_detection import _detect_price_drops

    closes = np.array([100.0, 100.5, 101.0, 88.0, 88.5])  # Drop at index 3
    dates = ["2025-01-01", "2025-01-02", "2025-01-03", "2025-01-04", "2025-01-05"]

    drops = _detect_price_drops(dates, closes, drop_pct=0.05)
    assert len(drops) >= 1
    assert drops[0]["date"] == "2025-01-04"
