"""
agents/sec_filing.py
--------------------
Agent 4 — SEC Filing (RAG)
Downloads 10-K/10-Q from SEC EDGAR, builds/loads FAISS index,
retrieves relevant chunks, and synthesises with Gemini 1.5 Flash.

Output: AgentState['sec_summary']
"""

from __future__ import annotations

import logging
import os
from typing import Any

from tenacity import retry, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)

RAG_QUERIES = {
    "revenue": "What is the revenue trend and year-over-year growth?",
    "risks": "What are the primary risk factors disclosed by management?",
    "outlook": "What is management's guidance and business outlook for the next year?",
    "management_discussion": "Summarise the Management Discussion and Analysis section.",
}


def _get_gemini_key() -> str:
    """Read fresh from environment every call — never cache at import time."""
    return os.getenv("GEMINI_API_KEY", "").strip()


# ──────────────────────────────────────────────────────────────────────────────
# Public entry point
# ──────────────────────────────────────────────────────────────────────────────
async def fetch_sec_data(state: dict[str, Any]) -> dict[str, Any]:
    """
    Async wrapper for LangGraph parallel fan-out.
    Returns partial state merged by Orchestrator.
    """
    if not state.get("include_sec", True):
        return {"sec_summary": {}}

    ticker = state["ticker"]

    # Step 1: Get or build FAISS index
    sec_summary = _run_rag_pipeline(ticker)

    return {"sec_summary": sec_summary}


# ──────────────────────────────────────────────────────────────────────────────
# Private helpers
# ──────────────────────────────────────────────────────────────────────────────
def _run_rag_pipeline(ticker: str) -> dict[str, str]:
    """Full RAG pipeline: download → embed → retrieve → synthesise."""
    from rag.faiss_store import build_or_load_index, query_index
    from rag.sec_embedder import get_sec_chunks

    summary: dict[str, str] = {}

    try:
        # 1. Build or load FAISS index
        chunks = get_sec_chunks(ticker)
        if not chunks:
            return {"error": "No SEC filings found", "note": "Check CIK mapping in sec_embedder.py"}

        build_or_load_index(ticker, chunks)

        # 2. Run RAG queries for each section
        for section, question in RAG_QUERIES.items():
            context_chunks = query_index(ticker, question, k=5)
            if not context_chunks:
                summary[section] = "No relevant data found in filings."
                continue

            context = "\n\n".join(context_chunks)
            answer = _synthesise_with_gemini(question, context, ticker)
            summary[section] = answer

    except Exception as exc:
        logger.exception("SEC RAG pipeline error for %s: %s", ticker, exc)
        summary["error"] = str(exc)

    return summary


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=10))
def _synthesise_with_gemini(question: str, context: str, ticker: str) -> str:
    """
    Send retrieved context to Gemini 1.5 Flash for synthesis.
    Falls back to extractive summary if API key is not set.
    """
    gemini_key = _get_gemini_key()

    if not gemini_key:
        logger.warning(
            "GEMINI_API_KEY is empty — falling back to truncated context. "
            "Check that .env exists in project root and contains a real key."
        )
        return context[:500] + "…  [Set GEMINI_API_KEY for AI synthesis]"

    try:
        import google.generativeai as genai  # type: ignore

        genai.configure(api_key=gemini_key)
        model = genai.GenerativeModel("gemini-1.5-flash")

        prompt = (
            f"You are a financial analyst reviewing SEC filings for {ticker}.\n\n"
            f"Context from SEC filing:\n{context}\n\n"
            f"Question: {question}\n\n"
            f"Provide a concise, factual answer in 2-3 sentences. "
            f"Cite specific numbers where present. Do not speculate."
        )

        response = model.generate_content(prompt)
        return response.text.strip()

    except Exception as exc:
        logger.exception("Gemini API call failed (key was present) — full traceback above. Error: %s", exc)
        # Return truncated raw context as fallback
        return context[:600] + "…"
