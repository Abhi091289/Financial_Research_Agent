# Finance Research — Indian Equity Terminal

Type an NSE ticker (e.g. `TCS`) and get a research page: company profile, fundamentals, technical
indicators, analyst view, FinBERT-scored news and a single **0–100 score with a BUY / HOLD / SELL signal**.

- **Data:** NSE integrated-filing XBRL (balance sheet) first, **yfinance** for everything else, **Google News** headlines
- **NLP:** [ProsusAI/finbert](https://huggingface.co/ProsusAI/finbert) scores each headline
- **Backend:** Python + FastAPI · **Frontend:** React + TypeScript + Tailwind + Recharts (Vite)

> Educational project. Not investment advice.

---

## How it works

```
Browser (React)                       FastAPI  research/api.py
  search "TCS"  ── /api/analyze/TCS.NS ──►  analyze()   research/pipeline.py
                                             │
          ┌──────────────────────────────────┼───────────────────────────────┐
          │ fetch.py                         │ news.py                       │ scoring.py
          │  fundamental()  NSE → yfinance   │  Google News RSS → FinBERT    │  compute_score()
          │  technical()    yfinance prices  │  (optional, skipped on error) │  F50 + T30 + S15
          │  sentiment()    analyst data     │                               │  → scaled to 100
          └──────────────────────────────────┴───────────────────────────────┘
                                             │
                          dashboard.py  formats everything for the UI  ──►  JSON  ──►  React
```

Every step returns plain dicts, so each one can be run, saved, tested and re-scored on its own.

## Quick start

Requirements: **Python 3.10+**, **Node 18+** (any current LTS).

```bash
python -m venv .venv      
.venv\Scripts\activate
pip install -r requirements.txt
python run.py
```

`run.py` starts the backend (port 8000) and the frontend (port 5173), waits until both are up, opens
**http://127.0.0.1:5173** in your browser, and stops both when you press `Ctrl+C`.
On the first run it also does `npm install` for you. Use `python run.py --no-browser` to skip opening a tab.

<details>
<summary>Run the two parts manually instead</summary>

```bash
uvicorn research.api:app --host 127.0.0.1 --port 8000      # terminal 1
cd frontend && npm install && npm run dev                  # terminal 2 -> http://127.0.0.1:5173
```
</details>

The Vite dev server forwards `/api/*` to port 8000, so there is nothing to configure.
The **first** search can take a minute: FinBERT (~440 MB) is downloaded and loaded once, later searches use a 5-minute cache.

**Smaller / no FinBERT.** For a CPU-only torch install run
`pip install torch --index-url https://download.pytorch.org/whl/cpu` before `pip install -r requirements.txt`.
If you remove `transformers` and `torch` entirely, everything still works; the news panel just says it is unavailable.

### Command line (no UI)

```bash
python -m research.pipeline TCS             # fetch + news + score, prints a report, saves output/TCS_*.json
python -m research.pipeline TCS --no-news   # skip FinBERT
python -m research.scoring TCS              # re-score the saved JSON (handy while tuning thresholds)
```

## Troubleshooting

| Symptom | Fix |
|---|---|
| `Cannot find native binding` / `Cannot find module @rolldown/...` or `@esbuild/...` when the frontend starts | npm skipped a platform-specific package. Run `python run.py --reinstall` (deletes `frontend/node_modules` and `package-lock.json`, installs again). |
| `Port 8000 / 5173 is already in use` | Close the other program (often an earlier run that was not stopped). |
| Page says *Cannot reach the backend* | Start with `python run.py`; the frontend alone cannot serve data. |
| First search is very slow | FinBERT is downloading (~440 MB) and loading once. Later searches are cached. |

## Score

| Block | Points | Parameters |
|---|---|---|
| Fundamental | 50 | Revenue growth, EPS growth, Debt/Equity, ROE (capped to 4 pts if ROCE < 12%), P/E — 10 each |
| Technical | 30 | Price vs 200 DMA (10), RSI-14 (10), MACD vs signal (5), volume vs 20-day average (5) |
| Sentiment | 15 | Analyst rating (10), upside to analyst target (5) — ignored if fewer than 5 analysts |

A parameter without data is **skipped** and the total is rescaled to 100 using only the points that could be scored.
Three or more skipped parameters → `INSUFFICIENT DATA`. Banks/NBFCs skip Debt/Equity.

| Total | Signal |
|---|---|
| ≥ 75 | STRONG BUY |
| ≥ 60 | BUY |
| ≥ 45 | HOLD |
| ≥ 30 | SELL |
| < 30 | STRONG SELL |

News sentiment is shown on the page but is **not** part of the score. The signal comes from this score;
the analyst consensus is displayed next to it separately, so the two can disagree.
All ladders live in `research/scoring.py`.

## API

| Endpoint | Description |
|---|---|
| `GET /api/analyze/{ticker}` | Full dashboard payload. `TCS`, `tcs` and `TCS.NS` are equivalent. `?news=false` skips FinBERT. |
| `GET /api/macro` | Live Nifty 50, Sensex, USD/INR, India VIX |
| `GET /api/health` | `{"status": "ok"}` |

Errors: `400` invalid symbol / too little price history, `404` unknown symbol, `502` upstream (Yahoo/NSE) failure.
Interactive docs at <http://127.0.0.1:8000/docs>.

## Project layout

```
run.py            starts backend + frontend and opens the browser
research/
  fetch.py        NSE + yfinance → fundamental / technical / sentiment dicts
  news.py         Google News headlines + FinBERT
  scoring.py      scoring ladders, decision, text report
  pipeline.py     analyze(): runs the flow · CLI entry point
  dashboard.py    formats an analysis into the JSON the UI renders
  macro.py        live market snapshot for the sidebar
  api.py          FastAPI app (5-minute cache)
  util.py         symbol validation, JSON cleaning, Indian number format
frontend/src/
  App.tsx         header, search, macro sidebar, data loading
  Dashboard.tsx   about, verdict cards, price chart, market data & news
  Widgets.tsx     score ring, chart tooltip, badge colours
  api.ts · types.ts · format.ts
tests/            pytest (offline, uses a fake yfinance)
```

## Tests

```bash
pip install -r requirements-dev.txt && pytest          # backend: data, scoring, pipeline, API
cd frontend && npm test                                # frontend: renders the real backend payload
```

All tests run offline. A fixture-shape test fails if `frontend/src/test/stock.json` drifts from what the backend returns.

## What was changed from the original scripts

Logic and scoring thresholds are unchanged. Fixes found while reviewing the data flow:

| Problem | Fix |
|---|---|
| **Balance sheet mixed NSE and yfinance fields.** ROE/ROCE divide yfinance income (₹) by these values; NSE filings may be in lakhs/crores, which would make the ratios wrong by 10⁵–10⁷. | One source per balance sheet (NSE if it has equity + assets, else yfinance); NSE values are converted to rupees by comparing total assets with yfinance. The source is shown in the UI. |
| Negative equity gave a *negative* Debt/Equity, which scored the maximum 10/10. | `div()` returns `None` unless the denominator is positive. |
| `NaN` values were written into JSON (invalid JSON, breaks the browser). | All output is cleaned: NaN/inf → `null`. |
| Cash flow mixed one quarter with a TTM fallback. | All cash-flow rows are TTM. |
| `return_pct` was one day short of its window. | Exact window. |
| The symbol went unchecked into NSE URLs and file names. | Validated against `[A-Z0-9&-]{1,20}`. |
| News: model reloaded each run, duplicates, "- Publisher" suffix in headlines, headlines not sorted by date. | Model cached, de-duplicated, cleaned, newest first. |
| Dashboard showed hardcoded mock data (including a score of 86 that did not come from `scoring.py`). | Now rendered from the live API. |
| `STRONG BUY` would have shown as a red badge (only exact `BUY` was green). | Badge colour from the signal text. |
| Mock-only fields the pipeline cannot supply (weekly RSI, current ratio, listing date, NPA, capital adequacy) and a fixed macro table (repo rate, CPI, FPI flows). | Removed rather than invented. The sidebar shows live Nifty/Sensex/USD-INR/VIX; add policy rates in `research/macro.py` if you want them. |

## Known limitations

- **Live data was not exercised in development.** The build sandbox could not reach Yahoo, NSE, Google News or Hugging Face, so those calls were tested with synthetic data only. Run the CLI once on a real ticker to confirm your network and the NSE tags.
- The NSE endpoint is unofficial and often blocks scripts; the code then falls back to yfinance automatically. The first consolidated filing returned by NSE is assumed to be the newest.
- yfinance exposes only ~5 quarters, so TTM figures need 4 clean quarters, and its fields can change without notice.
- Scoring uses absolute ladders with no peer comparison: the P/E ladder penalises high-growth stocks, and a stock far above its 200 DMA gets full trend marks.
- Newly listed stocks (< 260 trading days) return `400`; there is not enough history for the indicators.
