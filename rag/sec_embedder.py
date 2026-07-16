"""
rag/sec_embedder.py
-------------------
Downloads SEC 10-K / 10-Q filings from EDGAR, strips HTML boilerplate,
chunks to 512 tokens with 50-token overlap, and builds FAISS index.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

EDGAR_SEARCH = "https://efts.sec.gov/LATEST/search-index?q={ticker}&dateRange=custom&startdt={start}&forms=10-K,10-Q"
EDGAR_SUBMISSIONS = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
HEADERS = {"User-Agent": "FinancialResearchAgent research@example.com"}


def get_sec_chunks(ticker: str, max_filings: int = 2) -> list[str]:
    """
    Main entry: find filings for ticker, download, clean, and chunk.
    Returns list of text chunks ready for FAISS embedding.
    """
    cik = _resolve_cik(ticker)
    if not cik:
        logger.warning("Could not resolve CIK for %s", ticker)
        return []

    filing_urls = _get_filing_urls(cik, max_filings)
    if not filing_urls:
        logger.warning("No 10-K/10-Q filings found for %s", ticker)
        return []

    all_chunks: list[str] = []
    for url in filing_urls:
        text = _download_and_clean(url)
        if text:
            chunks = _chunk_text(text, chunk_size=512, overlap=50)
            all_chunks.extend(chunks)
            logger.info("Chunked %d segments from %s", len(chunks), url)

    return all_chunks


def _resolve_cik(ticker: str) -> int | None:
    """Look up SEC CIK number for a ticker symbol."""
    try:
        url = "https://www.sec.gov/cgi-bin/browse-edgar?company=&CIK={ticker}&type=10-K&dateb=&owner=include&count=1&search_text=&action=getcompany&output=atom"
        r = requests.get(
            f"https://efts.sec.gov/LATEST/search-index?q=%22{ticker}%22&forms=10-K",
            headers=HEADERS,
            timeout=15,
        )
        data = r.json()
        hits = data.get("hits", {}).get("hits", [])
        if hits:
            cik_str = hits[0].get("_source", {}).get("entity_id", "")
            return int(cik_str) if cik_str.isdigit() else None
    except Exception as exc:
        logger.warning("CIK lookup failed for %s: %s", ticker, exc)

    # Fallback: well-known CIKs
    known = {
        "NVDA": 1045810, "AAPL": 320193, "MSFT": 789019,
        "GOOGL": 1652044, "AMZN": 1018724, "META": 1326801,
        "TSLA": 1318605, "JPM": 19617, "BAC": 70858,
    }
    return known.get(ticker.upper())


def _get_filing_urls(cik: int, max_filings: int) -> list[str]:
    """Retrieve document URLs for the latest 10-K and 10-Q filings."""
    try:
        r = requests.get(
            EDGAR_SUBMISSIONS.format(cik=cik),
            headers=HEADERS,
            timeout=15,
        )
        data = r.json()
        filings = data.get("filings", {}).get("recent", {})
        forms = filings.get("form", [])
        accession = filings.get("accessionNumber", [])
        primary_docs = filings.get("primaryDocument", [])

        urls = []
        for form, acc, doc in zip(forms, accession, primary_docs):
            if form in ("10-K", "10-Q") and len(urls) < max_filings:
                acc_clean = acc.replace("-", "")
                url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc_clean}/{doc}"
                urls.append(url)
        return urls
    except Exception as exc:
        logger.warning("Filing URL lookup failed for CIK %d: %s", cik, exc)
        return []


def _download_and_clean(url: str) -> str:
    """Download filing HTML and strip boilerplate — return plain text."""
    try:
        time.sleep(0.2)  # Be polite to EDGAR
        r = requests.get(url, headers=HEADERS, timeout=30)
        r.raise_for_status()

        soup = BeautifulSoup(r.text, "lxml")

        # Remove noise
        for tag in soup(["script", "style", "img", "table", "footer", "nav"]):
            tag.decompose()

        text = soup.get_text(separator=" ", strip=True)

        # Collapse whitespace
        text = re.sub(r"\s+", " ", text)

        # Trim to 200K chars to stay within context limits
        return text[:200_000]

    except Exception as exc:
        logger.warning("Failed to download %s: %s", url, exc)
        return ""


def _chunk_text(text: str, chunk_size: int = 512, overlap: int = 50) -> list[str]:
    """
    Split text into overlapping word-level chunks.
    512 words ≈ 512 tokens for typical financial text.
    """
    words = text.split()
    chunks = []
    step = chunk_size - overlap

    for i in range(0, len(words), step):
        chunk = " ".join(words[i : i + chunk_size])
        if len(chunk.strip()) > 50:  # Skip tiny trailing chunks
            chunks.append(chunk)

    return chunks
