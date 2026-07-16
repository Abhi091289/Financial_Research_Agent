"""
agents/orchestrator.py
----------------------
Agent 1 — Orchestrator
Accepts user input, fans out data collection agents in parallel via
asyncio.gather(), merges results, then routes sequentially to analysis agents.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

from agents.data_fetch import fetch_data
from agents.news_sentiment import fetch_sentiment
from agents.sec_filing import fetch_sec_data

logger = logging.getLogger(__name__)


async def run_parallel_agents(state: dict[str, Any]) -> dict[str, Any]:
    """
    LangGraph node — fans out the three data collection agents in parallel.
    Uses asyncio.gather() so all three run concurrently.
    Failed agents return empty dicts — pipeline continues gracefully.
    """
    ticker = state["ticker"]
    logger.info("Starting parallel data collection for %s", ticker)

    results = await asyncio.gather(
        _safe_run(fetch_data, state, "data_fetch"),
        _safe_run(fetch_sentiment, state, "news_sentiment"),
        _safe_run(fetch_sec_data, state, "sec_filing"),
        return_exceptions=False,
    )

    # Merge all partial state dicts back into one
    merged = {**state}
    errors: list[str] = list(state.get("errors", []))

    for result in results:
        if isinstance(result, dict):
            if "error" in result:
                errors.append(result["error"])
            merged.update(result)
        else:
            logger.warning("Unexpected result type from parallel agent: %s", type(result))

    merged["errors"] = errors
    merged["generated_at"] = datetime.now(tz=timezone.utc).isoformat()

    logger.info(
        "Parallel collection complete for %s — %d errors",
        ticker,
        len(errors),
    )
    return merged


async def _safe_run(
    agent_fn, state: dict[str, Any], agent_name: str
) -> dict[str, Any]:
    """
    Wraps an agent call with error handling.
    A failed agent returns an empty dict so the pipeline continues.
    """
    try:
        return await agent_fn(state)
    except Exception as exc:
        logger.exception("Agent %s failed: %s", agent_name, exc)
        return {"error": f"{agent_name}: {exc}"}
