"""
graph/workflow.py
-------------------
WHY THIS FILE EXISTS:
Every other file in agents/ is just a plain function — something has to
decide the ORDER they run in and hand each one's output to the next.
That's what LangGraph's StateGraph does here, and this file is the only
place that ordering is defined. If you ever need to add a 9th agent to
the single-stock pipeline, this is the only file you touch to wire it in.

The pipeline shape is intentionally two phases, not four sequential
steps:

  collect (parallel)  ->  anomaly  ->  summary  ->  report  ->  END

"collect" is one node but internally fans out three independent, slow
network calls (price data, news sentiment, annual report RAG) via
asyncio.gather — see agents/orchestrator.py. Fanning them out here would
mean 4 separate LangGraph edges all racing each other, which LangGraph
supports but makes error handling and partial-failure logic harder to
follow than just handling it inside one orchestrator function. The three
steps after "collect" run in sequence because each one genuinely depends
on the previous one's output (scoring needs the anomalies list; the PDF
needs the finished score).
"""

from __future__ import annotations

import logging

from langgraph.graph import StateGraph, END

from agents.orchestrator import run_parallel_agents
from agents.anomaly_detection import detect_anomalies
from agents.investment_summary import generate_note
from agents.report_writer import write_report
from models.state import AgentState

logger = logging.getLogger(__name__)


def build_pipeline():
    """
    Compiles the StateGraph once. This is called exactly once at import
    time (see the `pipeline = build_pipeline()` line below) — every
    request reuses the same compiled graph rather than rebuilding it,
    since the graph structure itself never changes between requests.
    """
    graph = StateGraph(AgentState)

    graph.add_node("collect", run_parallel_agents)
    graph.add_node("anomaly", detect_anomalies)
    graph.add_node("summary", generate_note)
    graph.add_node("report", write_report)

    graph.set_entry_point("collect")
    graph.add_edge("collect", "anomaly")
    graph.add_edge("anomaly", "summary")
    graph.add_edge("summary", "report")
    graph.add_edge("report", END)

    logger.info("LangGraph pipeline compiled: collect -> anomaly -> summary -> report")
    return graph.compile()


# Built once at import time — api/main.py imports this same object for
# every /analyze request rather than calling build_pipeline() per request.
pipeline = build_pipeline()


def build_initial_state(
    ticker: str,
    period: str = "3mo",
    anomaly_threshold: float = 2.5,
    include_sec: bool = True,
    include_macro: bool = True,
) -> dict:
    """
    Every field an agent might later read via .get() is pre-populated
    here with an empty-but-correctly-typed value (empty dict, empty list,
    empty string) rather than left missing. That way no agent needs a
    defensive .get("key", {}) fallback just because the pipeline hasn't
    reached the step that fills it in yet — the shape is always complete,
    only the values change as the pipeline progresses.
    """
    return {
        "ticker": ticker.upper().strip(),
        "period": period,
        "anomaly_threshold": anomaly_threshold,
        "include_sec": include_sec,
        "include_macro": include_macro,
        # Filled in by agents/data_fetch.py
        "price_data": {},
        "macro_data": {},
        # Filled in by agents/news_sentiment.py
        "sentiment": [],
        "sentiment_summary": "",
        "sentiment_weekly": {},
        # Filled in by agents/sec_filing.py
        "sec_summary": {},
        # Filled in by agents/anomaly_detection.py
        "anomalies": [],
        # Filled in by agents/investment_summary.py
        "analyst_note": "",
        "analyst_note_sections": {},
        "scorecard": {},
        # Filled in by agents/report_writer.py
        "report_path": "",
        # Filled in by whichever agent hits a recoverable problem
        "errors": [],
        "generated_at": "",
    }
