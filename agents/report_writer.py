"""
agents/report_writer.py  (v2 — Rulebook Edition)
-------------------------------------------------
Agent 7 — Report Writer
Generates PDF report with full 100-point scorecard + dashboard JSON cache.
"""

from __future__ import annotations
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)
REPORTS_DIR   = Path("reports")
TEMPLATES_DIR = Path("templates")


def write_report(state: dict[str, Any]) -> dict[str, Any]:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    ticker  = state["ticker"]
    quarter = _get_quarter_label()

    price_svg     = _build_price_chart(state)
    sentiment_svg = _build_sentiment_chart(state)
    scorecard_svg = _build_score_chart(state)

    html_content = _render_html(state, price_svg, sentiment_svg, scorecard_svg)

    # _html_to_pdf tries WeasyPrint first, but on some machines (missing
    # native GTK/Pango libraries — common on Windows without them
    # installed) it silently falls back to writing an .html file instead
    # of a .pdf. The caller MUST use whatever path _html_to_pdf actually
    # wrote to, not assume .pdf always succeeded — returning a .pdf path
    # to a file that's actually .html on disk causes a 404 on download.
    requested_path = REPORTS_DIR / f"{ticker}_{quarter}.pdf"
    actual_path = _html_to_pdf(html_content, requested_path)
    _write_dashboard_cache(state)

    logger.info("Report written: %s", actual_path)
    return {**state, "report_path": str(actual_path)}


def _build_price_chart(state: dict) -> str:
    try:
        import plotly.graph_objects as go
        ohlcv = state.get("price_data", {}).get("ohlcv", {})
        if not ohlcv or not ohlcv.get("dates"):
            return ""
        fig = go.Figure()
        fig.add_trace(go.Candlestick(
            x=ohlcv["dates"], open=ohlcv.get("open", ohlcv["close"]),
            high=ohlcv.get("high", ohlcv["close"]),
            low=ohlcv.get("low", ohlcv["close"]),
            close=ohlcv["close"], name=state["ticker"],
            increasing_line_color="#0E9F6E", decreasing_line_color="#DC2626",
        ))
        # Add 200 DMA line
        tech = state.get("price_data", {}).get("technicals", {})
        dma200 = tech.get("dma_200")
        if dma200:
            fig.add_hline(y=dma200, line_dash="dash", line_color="#D97706",
                          annotation_text=f"200 DMA: ₹{dma200:.0f}")
        fig.update_layout(
            title=f"{state['ticker']} — Price History with 200 DMA",
            xaxis_title="Date", yaxis_title="Price (₹)",
            width=900, height=350, margin=dict(l=40, r=20, t=50, b=40),
            paper_bgcolor="white", plot_bgcolor="#f8faff",
            xaxis_rangeslider_visible=False,
        )
        return fig.to_image(format="svg").decode("utf-8")
    except Exception as exc:
        logger.warning("Price chart failed: %s", exc)
        return ""


def _build_sentiment_chart(state: dict) -> str:
    try:
        import plotly.graph_objects as go
        weekly = state.get("sentiment_weekly", {})
        if not weekly:
            return ""
        weeks = sorted(weekly.keys())
        fig = go.Figure()
        fig.add_trace(go.Bar(x=weeks, y=[weekly[w].get("positive", 0) for w in weeks], name="Positive", marker_color="#0E9F6E"))
        fig.add_trace(go.Bar(x=weeks, y=[weekly[w].get("neutral", 0)  for w in weeks], name="Neutral",  marker_color="#9CA3AF"))
        fig.add_trace(go.Bar(x=weeks, y=[weekly[w].get("negative", 0) for w in weeks], name="Negative", marker_color="#DC2626"))
        fig.update_layout(title="Weekly News Sentiment (FinBERT)", barmode="stack",
                          width=900, height=280, paper_bgcolor="white", plot_bgcolor="#f8faff",
                          margin=dict(l=40, r=20, t=50, b=40))
        return fig.to_image(format="svg").decode("utf-8")
    except Exception as exc:
        logger.warning("Sentiment chart failed: %s", exc)
        return ""


def _build_score_chart(state: dict) -> str:
    try:
        import plotly.graph_objects as go
        sc = state.get("scorecard", {})
        if not sc:
            return ""
        params = sc.get("parameters", [])
        if not params:
            return ""
        labels = [f"{p['code']}: {p['name'][:18]}" for p in params]
        values = [p["points"] for p in params]
        maxes  = [p["max_points"] for p in params]
        colors = ["#0E9F6E" if v/m >= 0.7 else ("#D97706" if v/m >= 0.4 else "#DC2626")
                  for v, m in zip(values, maxes)]
        fig = go.Figure()
        fig.add_trace(go.Bar(x=labels, y=maxes, name="Max", marker_color="#e5e7eb"))
        fig.add_trace(go.Bar(x=labels, y=values, name="Score", marker_color=colors))
        fig.update_layout(
            title=f"100-Point Scorecard — {sc.get('total_score', 0):.0f}/100 — {sc.get('recommendation', '')}",
            barmode="overlay", width=950, height=320,
            paper_bgcolor="white", plot_bgcolor="#f8faff",
            margin=dict(l=40, r=20, t=55, b=80),
            xaxis_tickangle=-35,
        )
        return fig.to_image(format="svg").decode("utf-8")
    except Exception as exc:
        logger.warning("Score chart failed: %s", exc)
        return ""


def _render_html(state: dict, price_svg: str, sentiment_svg: str, scorecard_svg: str) -> str:
    try:
        from jinja2 import Environment, FileSystemLoader
        env      = Environment(loader=FileSystemLoader(str(TEMPLATES_DIR)))
        template = env.get_template("report.html.j2")
        f   = state.get("price_data", {}).get("fundamentals", {})
        sc  = state.get("scorecard", {})
        return template.render(
            ticker=state["ticker"],
            generated_at=state.get("generated_at", datetime.utcnow().isoformat()),
            fundamentals=f,
            macro=state.get("macro_data", {}),
            sentiment_summary=state.get("sentiment_summary", "N/A"),
            anomalies=state.get("anomalies", []),
            sec_summary=state.get("sec_summary", {}),
            analyst_note=state.get("analyst_note", ""),
            analyst_note_sections=state.get("analyst_note_sections", {}),
            scorecard=sc,
            price_svg=price_svg,
            sentiment_svg=sentiment_svg,
            scorecard_svg=scorecard_svg,
        )
    except Exception as exc:
        logger.exception("Jinja2 render failed: %s", exc)
        return f"<html><body><h1>Report Error</h1><p>{exc}</p></body></html>"


def _html_to_pdf(html_content: str, output_path: Path) -> Path:
    """
    Tries WeasyPrint first; falls back to writing plain HTML if WeasyPrint
    itself isn't installed, or if it's installed but its native library
    dependencies (GTK/Pango/Cairo) aren't available on this machine —
    the latter is common on Windows, where `pip install weasyprint` does
    NOT install those system libraries (see the WeasyPrint installation
    docs for the GTK3 runtime installer).

    Returns the path actually written to disk — callers must use this
    return value instead of assuming the .pdf path they passed in always
    succeeded, since on fallback the real file is .html.
    """
    try:
        from weasyprint import HTML
        HTML(string=html_content).write_pdf(str(output_path))
        logger.info("PDF: %s (%d KB)", output_path, output_path.stat().st_size // 1024)
        return output_path

    except ImportError:
        html_path = output_path.with_suffix(".html")
        html_path.write_text(html_content, encoding="utf-8")
        logger.warning(
            "weasyprint package not installed — wrote HTML fallback instead: %s. "
            "Run: pip install weasyprint", html_path,
        )
        return html_path

    except Exception as exc:
        html_path = output_path.with_suffix(".html")
        html_path.write_text(html_content, encoding="utf-8")
        logger.warning(
            "WeasyPrint failed to render a PDF (likely missing native GTK/Pango "
            "libraries — see https://doc.courtbouillon.org/weasyprint/stable/first_steps.html#installation) "
            "— wrote HTML fallback instead: %s. Original error: %s", html_path, exc,
        )
        return html_path


def _write_dashboard_cache(state: dict) -> None:
    ticker = state["ticker"]
    ohlcv  = state.get("price_data", {}).get("ohlcv", {})
    weekly = state.get("sentiment_weekly", {})
    weeks  = sorted(weekly.keys())
    closes = ohlcv.get("close", [])
    dates  = ohlcv.get("dates", [])
    step   = max(1, len(dates) // 16)

    cache = {
        "ticker":           ticker,
        "generated_at":     state.get("generated_at", datetime.utcnow().isoformat()),
        "price_labels":     dates[::step],
        "prices":           [round(closes[i], 2) for i in range(0, len(closes), step)],
        "sentiment_pos":    [weekly[w].get("positive", 0) for w in weeks],
        "sentiment_neu":    [weekly[w].get("neutral", 0)  for w in weeks],
        "sentiment_neg":    [weekly[w].get("negative", 0) for w in weeks],
        "sentiment_weeks":  weeks,
        "anomalies":        state.get("anomalies", [])[:20],
        "fundamentals":     state.get("price_data", {}).get("fundamentals", {}),
        "technicals":       state.get("price_data", {}).get("technicals", {}),
        "analyst_note":     state.get("analyst_note_sections", {}),
        "sentiment_summary":state.get("sentiment_summary", ""),
        "sec_summary":      state.get("sec_summary", {}),
        "macro":            state.get("macro_data", {}),
        "scorecard":        state.get("scorecard", {}),
    }

    cache_path = REPORTS_DIR / f"{ticker}_latest.json"
    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump(cache, f, indent=2, default=str)
    logger.info("Dashboard cache: %s", cache_path)


def _get_quarter_label() -> str:
    now = datetime.utcnow()
    return f"{now.year}_Q{(now.month - 1) // 3 + 1}"