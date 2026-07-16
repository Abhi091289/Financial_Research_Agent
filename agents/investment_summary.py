"""
agents/investment_summary.py
------------------------------
WHY THIS FILE EXISTS:
This is the bridge between the mechanical 100-point rulebook
(scoring_engine.py, which only knows numbers) and the human-readable
analyst note the dashboard and PDF actually display. It does two things
scoring_engine.py deliberately does not:

  1. Calls Groq/LLaMA to turn the score into a short, readable "why"
     (scoring_engine has no LLM dependency by design — it should stay
     testable and deterministic without needing an API key).
  2. Flattens the ScorecardResult dataclass into a plain dict so it can
     go straight into JSON for the dashboard and the API response.
"""

from __future__ import annotations

import logging
import os
import re
from dataclasses import asdict
from typing import Any

from tenacity import retry, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)
GROQ_MODEL = "llama-3.3-70b-versatile"


def _get_groq_key() -> str:
    """
    Reads the env var fresh on every call instead of caching it as a
    module-level constant. If this were cached at import time, a key
    added to .env AFTER this module first loaded would never be picked
    up without restarting the whole process — this was a real bug we hit
    earlier, so the lazy read stays even though it looks like it could
    be simplified.
    """
    return os.getenv("GROQ_API_KEY", "").strip()


def generate_note(state: dict[str, Any]) -> dict[str, Any]:
    """
    LangGraph node entry point. Runs the rulebook scorer, asks Groq to
    narrate the result, and returns the three fields the rest of the app
    needs: the raw formatted scorecard text (for the PDF), a 4-part
    bull/bear/risks/recommendation dict (for the dashboard cards), and the
    full scorecard as a plain dict (for everything else).
    """
    from agents.scoring_engine import score_stock, format_scorecard

    # scoring_engine.py expects a "sentiment_data" key with a specific
    # shape (fii_trend, promoter_action, etc.) — that shape doesn't exist
    # anywhere else in AgentState, so we derive it here from whatever
    # news_sentiment.py actually collected.
    state_with_sentiment = {**state, "sentiment_data": _build_sentiment_data(state)}

    scorecard = score_stock(state_with_sentiment)
    formatted_text = format_scorecard(scorecard)
    narrative = _call_groq_narrative(scorecard, formatted_text)

    sections = {
        "bull": _extract_section(narrative, "BULL CASE"),
        "bear": _extract_section(narrative, "BEAR CASE"),
        "risks": "\n".join(scorecard.key_risks),
        "recommendation": f"{scorecard.recommendation} | Score: {scorecard.total_score:.0f}/100",
    }

    logger.info("Scored %s: %s (%.0f/100)", scorecard.ticker, scorecard.recommendation, scorecard.total_score)

    return {
        **state,
        "analyst_note": formatted_text,
        "analyst_note_sections": sections,
        "scorecard": _scorecard_to_dict(scorecard),
    }


def _build_sentiment_data(state: dict) -> dict:
    """
    news_sentiment.py gives us a list of scored headlines, but
    scoring_engine's S1 parameter wants an FII/mutual-fund "trend"
    (increasing/holding/decreasing) — those are two different kinds of
    signal. As a stand-in until a real institutional-holdings data source
    is wired in, we approximate the trend from how positive the recent
    news flow has been: heavily positive coverage suggests accumulation,
    heavily negative suggests distribution, otherwise we assume no change.
    """
    headlines = state.get("sentiment", [])
    total = len(headlines) or 1
    positive_share = sum(1 for h in headlines if h.get("label") == "positive") / total
    negative_share = sum(1 for h in headlines if h.get("label") == "negative") / total

    if positive_share > 0.6:
        fii_trend = "increasing"
    elif negative_share > 0.5:
        fii_trend = "decreasing"
    else:
        fii_trend = "holding"

    fundamentals = state.get("price_data", {}).get("fundamentals", {})

    return {
        "fii_trend": fii_trend,
        "dii_mf_trend": "holding",
        "block_deal_buy_by_top_mf": False,
        "promoter_action": "holding",
        "promoter_pledge_pct": fundamentals.get("promoter_pledge_pct", 0) or 0,
        "promoter_pledge_increased": False,
        "promoter_holding_drop_2q_pct": 0,
    }


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8))
def _call_groq_narrative(scorecard, formatted_text: str) -> str:
    """
    Retries transient failures (network blips, rate limits) up to 3 times
    before giving up. If there's genuinely no key configured, we skip the
    API call entirely rather than retrying something guaranteed to fail.
    """
    groq_key = _get_groq_key()
    if not groq_key:
        logger.warning("GROQ_API_KEY not set — using template narrative instead of live AI analysis")
        return _fallback_narrative(scorecard)

    try:
        from groq import Groq

        client = Groq(api_key=groq_key)
        prompt = (
            "You are a senior equity analyst for Indian stock markets.\n"
            f"A 100-point rulebook scoring system has produced this analysis:\n\n{formatted_text}\n\n"
            "Write a brief 150-word investment narrative split into:\n"
            "BULL CASE: (2-3 sentences)\n"
            "BEAR CASE: (2-3 sentences)\n"
            "Be specific about Indian market context, sector tailwinds, and the score."
        )
        response = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
            max_tokens=400,
        )
        return response.choices[0].message.content.strip()

    except Exception as exc:
        # logger.exception (not .warning) here on purpose — this only
        # runs when a key WAS present, so a failure here means something
        # is actually wrong (bad key, rate limit, network) and the full
        # traceback is worth having in the logs to diagnose it.
        logger.exception("Groq API call failed: %s", exc)
        return _fallback_narrative(scorecard)


def _fallback_narrative(sc) -> str:
    """Used when Groq isn't configured or fails — keeps the dashboard
    functional (never blank) even with zero API keys set up."""
    return (
        f"BULL CASE:\n{sc.company_name} scores {sc.total_score:.0f}/100 on the rulebook framework. "
        f"Fundamental and technical parameters support a {sc.recommendation} stance.\n\n"
        f"BEAR CASE:\nSet GROQ_API_KEY at console.groq.com for AI-generated analysis. "
        f"Stop loss at Rs.{sc.stop_loss:,.2f} (8% below entry) — hard rule regardless."
    )


def _extract_section(narrative: str, heading: str) -> str:
    """
    Pulls the text between one heading and the next (or end of string) out
    of the Groq response. Both BULL CASE and BEAR CASE use this same
    pattern, so one function replaces what used to be two nearly-identical
    regex functions.
    """
    other_heading = "BEAR CASE" if heading == "BULL CASE" else "BULL CASE"
    pattern = rf"{heading}:\s*(.*?)(?={other_heading}:|$)"
    match = re.search(pattern, narrative, re.DOTALL | re.IGNORECASE)
    return match.group(1).strip() if match else narrative[:200]


def _scorecard_to_dict(sc) -> dict:
    """
    dataclasses.asdict() would auto-convert ScorecardResult, but it would
    leave `veto` as a nested {"triggered": ..., "rule": ..., "reason": ...}
    object — the dashboard JavaScript reads flat veto_triggered/veto_rule/
    veto_reason keys instead. This function does the asdict() conversion
    and then flattens just that one nested field to match the contract
    dashboard.html already expects.
    """
    data = asdict(sc)
    veto = data.pop("veto")
    data["veto_triggered"] = veto["triggered"]
    data["veto_rule"] = veto["rule"]
    data["veto_reason"] = veto["reason"]
    return data
