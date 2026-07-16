"""
agents/portfolio_report.py
----------------------------
Renders a PortfolioSummary into a downloadable PDF using the same
Jinja2 + WeasyPrint pattern as the single-stock report_writer.py.
"""

from __future__ import annotations

import logging
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

REPORTS_DIR = Path("reports")
TEMPLATES_DIR = Path("templates")


def write_portfolio_report(summary) -> str:
    """
    Render the portfolio summary to a PDF file under /reports.
    Returns the path actually written to disk — see the docstring on
    _html_to_pdf for why this can't just assume the .pdf path always
    succeeded (WeasyPrint falls back to .html on some machines).
    """
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    html_content = _render_html(summary)
    timestamp = datetime.now(tz=timezone.utc).strftime("%Y%m%d_%H%M%S")
    requested_path = REPORTS_DIR / f"portfolio_{timestamp}.pdf"

    actual_path = _html_to_pdf(html_content, requested_path)
    return str(actual_path)


def _render_html(summary) -> str:
    try:
        from jinja2 import Environment, FileSystemLoader

        env = Environment(loader=FileSystemLoader(str(TEMPLATES_DIR)))
        template = env.get_template("portfolio_report.html.j2")

        data = asdict(summary)
        return template.render(**data)

    except Exception as exc:
        logger.exception("Portfolio report Jinja2 render failed: %s", exc)
        return f"<html><body><h1>Portfolio Report Error</h1><p>{exc}</p></body></html>"


def _html_to_pdf(html_content: str, output_path: Path) -> Path:
    """
    Same WeasyPrint-with-HTML-fallback pattern as agents/report_writer.py —
    returns the path actually written (which may be .html, not .pdf) so
    the caller never advertises a download link to a file that doesn't
    exist on disk.
    """
    try:
        from weasyprint import HTML

        HTML(string=html_content).write_pdf(str(output_path))
        logger.info("Portfolio PDF: %s (%d KB)", output_path, output_path.stat().st_size // 1024)
        return output_path

    except ImportError:
        html_path = output_path.with_suffix(".html")
        html_path.write_text(html_content, encoding="utf-8")
        logger.warning("weasyprint not installed — wrote HTML fallback instead: %s", html_path)
        return html_path

    except Exception as exc:
        html_path = output_path.with_suffix(".html")
        html_path.write_text(html_content, encoding="utf-8")
        logger.warning(
            "WeasyPrint failed to render a PDF (likely missing native GTK/Pango "
            "libraries) — wrote HTML fallback instead: %s. Original error: %s",
            html_path, exc,
        )
        return html_path