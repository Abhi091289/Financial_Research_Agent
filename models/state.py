"""
models/state.py
----------------
WHY THIS FILE EXISTS:
Every agent in this project passes data to the next one through a single
shared dictionary instead of each agent inventing its own return shape.
Without a shared contract, agent 5 would have no way to know what keys
agent 2 actually put in the dict, and typos in key names would fail
silently at runtime instead of being caught by a type checker.

AgentState is that contract. It is a TypedDict (not a real class) because
LangGraph works with plain dicts under the hood — this just tells your
editor and mypy what keys to expect, with zero runtime cost.

If you add a new agent that puts new data into the pipeline, add its
output fields here too, so the next agent (and your editor) knows they
exist.
"""

from __future__ import annotations

from typing import Any, TypedDict


class AnomalyRecord(TypedDict):
    """One row of agents/anomaly_detection.py output — one flagged event."""
    date: str
    type: str      # e.g. "Price Z-score", "Volume spike"
    zscore: float
    value: float


class SentimentRecord(TypedDict):
    """One scored headline from agents/news_sentiment.py."""
    date: str
    headline: str
    label: str     # "positive" | "neutral" | "negative"
    score: float   # FinBERT confidence, 0-1


class AnalystNoteSections(TypedDict):
    """The 4 parsed sections of the LLM-written analyst note."""
    bull: str
    bear: str
    risks: str
    recommendation: str


class AgentState(TypedDict):
    """
    The dict that flows through every LangGraph node. Each block below is
    labelled with the agent that WRITES it — every other agent only reads.
    """

    # Set once at the start of a run, read by every agent downstream.
    ticker: str
    period: str                # yfinance history window: "3mo", "6mo", "1y"
    anomaly_threshold: float   # Z-score cutoff for anomaly_detection.py, default 2.5
    include_sec: bool          # skip the slow Annual Report RAG step if False
    include_macro: bool        # skip the live Nifty/VIX/USD-INR fetch if False

    # Written by agents/data_fetch.py.
    # price_data holds three sub-keys: ohlcv, fundamentals, technicals —
    # see that file's docstring for the exact shape of each.
    price_data: dict[str, Any]
    # Live Indian market context: Nifty 50, Sensex, India VIX, USD/INR, etc.
    macro_data: dict[str, Any]

    # Written by agents/news_sentiment.py.
    sentiment: list[SentimentRecord]
    sentiment_summary: str                        # e.g. "Positive (avg: 0.78)"
    sentiment_weekly: dict[str, dict[str, int]]    # {"W23": {"positive": 4, ...}}

    # Written by agents/sec_filing.py (the RAG step).
    sec_summary: dict[str, str]   # keys: revenue, risks, outlook, management_discussion

    # Written by agents/anomaly_detection.py.
    anomalies: list[AnomalyRecord]

    # Written by agents/investment_summary.py.
    # scorecard is the full 100-point rulebook result as a plain dict
    # (see scoring_engine.ScorecardResult) — the dashboard and PDF report
    # both read straight from this rather than recomputing anything.
    analyst_note: str                             # raw LLM text, kept for the PDF
    analyst_note_sections: AnalystNoteSections     # same text, split into 4 fields
    scorecard: dict[str, Any]

    # Written by agents/report_writer.py — the only field the API needs
    # after the graph finishes, since it's the download link for the user.
    report_path: str

    # Written by any agent that hits a recoverable problem (e.g. a ticker
    # with no news results). The pipeline keeps running — this list is
    # just surfaced to the user so partial results aren't silently wrong.
    errors: list[str]
    generated_at: str   # ISO-8601 timestamp, set once collection finishes
