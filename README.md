# 📈 Multi-Agent Financial Research & Report Generator
### Indian Equity Markets · 100-Point Rulebook · 8 Specialised AI Agents

> Paste a stock ticker **or upload your broker's holdings CSV** — all agents run automatically and deliver a structured PDF report with a BUY / HOLD / SELL / STRONG SELL decision backed by a fully transparent 100-point score.

---

## What It Does

| Input | Output |
|-------|--------|
| Any NSE/BSE ticker (e.g. `RELIANCE`, `TCS`) | 100-point scored PDF report + live dashboard |
| Zerodha/broker holdings CSV or XLSX | Per-holding scorecard for the entire portfolio + downloadable PDF |

Every analysis runs through the **AI Stock Agent Rulebook v1.0** — 12 parameters, 10 hard-veto conditions, Section 6 entry eligibility gates, and Section 8/9 profit-booking and stop-loss rules — all enforced automatically before any recommendation is issued.

---

## Architecture — 8 Agents

```
USER INPUT (ticker or portfolio CSV)
              │
   ┌──────────▼──────────┐
   │   ORCHESTRATOR       │  LangGraph StateGraph — asyncio.gather fan-out
   └──────────┬──────────┘
              │
   ┌──────────┼──────────────────┐
   ▼          ▼                  ▼
Data Fetch  News Sentiment    SEC/Annual Report RAG
(yfinance   (Google News RSS  (EDGAR/BSE filings
 + Nifty     + FinBERT NLP)    + FAISS + Gemini)
 + FRED)
   │          │                  │
   └──────────┴──────────────────┘
              │  AgentState merge
              ▼
     Anomaly Detection
     (Scipy Z-score + MLflow audit trail)
              │
              ▼
     100-Point Scoring Engine  ◄── Rulebook v1.0: F1–F5, T1–T4, S1–S3
     + Investment Summary           Hard Veto V1–V10, Section 6 entry gates
     (Groq + LLaMA 3.3 70B)
              │
              ▼
      Report Writer
  (WeasyPrint + Jinja2 + Plotly)
        │              │
        ▼              ▼
  PDF Report    Interactive Dashboard
                (Chart.js — 7 panels)
                       │
                       ▼
   ┌──────────────────────────────────┐
   │  Agent 8 — Portfolio Analyzer    │  Upload CSV → score all holdings
   │  (concurrent per-holding scoring) │  at once → portfolio PDF report
   └──────────────────────────────────┘
```

---

## 100-Point Rulebook (Indian Equity)

| Section | Parameters | Max Points |
|---------|-----------|-----------|
| Fundamental | F1 Revenue Growth, F2 EPS Growth, F3 D/E (or CAR for banks), F4 ROE, F5 Valuation vs Peers | 50 |
| Technical | T1 Price vs 200 DMA, T2 RSI (14-day), T3 MACD, T4 Volume Pattern | 30 |
| Sentiment & Macro | S1 FII + MF Activity, S2 Promoter Activity, S3 India Macro | 20 |
| **Total** | **12 parameters** | **100** |

**Decision thresholds:**

| Score | Decision |
|-------|---------|
| 75–100 | **STRONG BUY** — enter full target position |
| 60–74 | **BUY** — enter 60–70% of target position |
| 45–59 | **HOLD** — maintain, re-evaluate next quarter |
| 30–44 | **SELL** — begin reducing over 2 weeks |
| 0–29 | **STRONG SELL** — exit on next trading day open |

**10 Hard Veto Rules** (any one = automatic STRONG SELL, score ignored):
V1 D/E > 3.0 (non-financial) / CAR < 9% (banks/NBFCs) · V2 RSI > 82 · V3 Net loss 3+ consecutive quarters · V4 Promoter pledge > 50% · V5 Auditor resigned · V6 SEBI action · V7 Negative FCF 3+ quarters · V8 Triple bear (below 200DMA + RSI < 30 + MACD bearish) · V9 Promoter sold > 5% stake · V10 Revenue decline 3+ quarters

**Entry gates for 20–30% return target** — all 7 must pass:
Score ≥ 65 · EPS growth ≥ 20% YoY · PEG < 1.5 · Stock ≥ 10% below intrinsic value · Above 200 DMA · RSI < 70 · No sector overconcentration

---

## Tech Stack — 100% Free

| Layer | Tool | Cost |
|-------|------|------|
| Orchestration | LangGraph + LangChain | Free / Open source |
| LLM (analyst note) | Groq + LLaMA 3.3 70B (~720ms) | Free tier |
| LLM (RAG synthesis) | Gemini 1.5 Flash | Free tier |
| Market data | yfinance (NSE/BSE + global) | Free |
| News sentiment | Google News RSS + FinBERT | Free / Local |
| Vector DB | FAISS + sentence-transformers | Free / Local |
| Macro indicators | Nifty 50, VIX, USD/INR via yfinance | Free |
| Anomaly tracking | Scipy Z-score + MLflow | Free |
| Reports | WeasyPrint + Jinja2 + Plotly | Free |
| API | FastAPI + Uvicorn | Free |
| Package manager | uv | Free |
| CI/CD | GitHub Actions | Free |
| Deploy | Docker + Render | Free tier |

---

## Quick Start — Windows 11

### 1. Prerequisites

```powershell
# Python 3.14
winget install Python.Python.3.14

# uv (fast package manager — replaces pip + venv)
powershell -c "irm https://astral.sh/uv/install.ps1 | iex"

# Git
winget install Git.Git
```

### 2. Setup

```powershell
git clone https://github.com/Abhi091289/financial-research-agent.git
cd financial-research-agent

# Copy env file and fill in your 3 free API keys (see below)
copy .env.example .env
notepad .env

# Install all dependencies (first run downloads ML models ~500MB)
uv sync
```

### 3. Start

```powershell
uv run uvicorn api.main:app --reload --port 8000
```

On startup you will see:
```
INFO | ✅ GROQ_API_KEY loaded (gsk_xx…xxxx)
INFO | ✅ GEMINI_API_KEY loaded (AIza…xxxx)
```
If you see `⚠️ NOT set` the key isn't in `.env` — check the file is in the project root.

### 4. Open the dashboard

```
http://localhost:8000/dashboard
```

Type any NSE ticker (e.g. `RELIANCE`, `TCS`, `HDFCBANK`) and click **▶ Run Analysis**.

---

## API Keys (All Free)

| Key | Get it at | Used for |
|-----|-----------|---------|
| `GROQ_API_KEY` | https://console.groq.com | LLaMA 3.3 70B analyst note (~720ms) |
| `GEMINI_API_KEY` | https://aistudio.google.com | SEC/Annual report RAG synthesis |
| `FRED_API_KEY` | https://fred.stlouisfed.org/docs/api | Optional US macro data |

> yfinance, Google News RSS, Nifty/VIX/USD-INR, and SEC EDGAR all work with **no API key**.

---

## Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/analyze` | Run full 8-agent pipeline for a single ticker |
| `POST` | `/portfolio/analyze` | Upload holdings CSV/XLSX → score entire portfolio |
| `GET`  | `/dashboard` | Interactive 7-panel Chart.js dashboard |
| `GET`  | `/dashboard/data?ticker=X` | Raw JSON for dashboard charts |
| `GET`  | `/reports/{filename}` | Download generated PDF |
| `GET`  | `/health` | Service health check |
| `GET`  | `/mlflow` | Redirect to MLflow UI |
| `GET`  | `/docs` | Swagger UI (try all endpoints) |

---

## Single Stock Analysis

**Via dashboard** — go to `http://localhost:8000/dashboard`, type ticker, click Run.

**Via PowerShell:**
```powershell
Invoke-RestMethod `
  -Uri "http://localhost:8000/analyze" `
  -Method POST `
  -ContentType "application/json" `
  -Body '{"ticker":"TCS","period":"3mo","include_sec":false}'
```

**Via curl:**
```powershell
curl -X POST http://localhost:8000/analyze `
  -H "Content-Type: application/json" `
  -d "{\"ticker\":\"RELIANCE\",\"period\":\"6mo\",\"include_sec\":false}"
```

Set `"include_sec": false` on the first run — it's much faster (~15s vs ~60s). Enable it once you've confirmed the pipeline is working.

---

## Portfolio Analysis (Agent 8)

Upload a **Zerodha-style** holdings export (CSV or XLSX). The agent auto-detects column names so other broker formats also work.

**Expected columns** (flexible aliasing applied — exact names don't need to match):

| Column | Aliases also accepted |
|--------|-----------------------|
| `Instrument` | Symbol, Stock, Scrip, Ticker |
| `Qty.` | Quantity, Shares, Units |
| `Avg. cost` | Average Cost, Buying Price, Buy Price, Cost Price |
| `LTP` | Last Price, Current Price, CMP (optional) |
| `Invested` | Investment, Invested Value (computed if absent) |

**Via Swagger UI** — go to `http://localhost:8000/docs` → `POST /portfolio/analyze` → Try it out → upload file.

**Via PowerShell:**
```powershell
$response = Invoke-RestMethod `
  -Uri "http://localhost:8000/portfolio/analyze" `
  -Method POST `
  -Form @{
    file   = Get-Item ".\holdings.csv"
    period = "6mo"
    include_macro = "true"
  }

# Print summary table
$response.holdings | Format-Table `
  raw_instrument, total_score, recommendation, action, pnl_pct -AutoSize
```

**What comes back for each holding:**

- 100-point score (F + T + S breakdown)
- Recommendation (STRONG BUY / BUY / HOLD / SELL / STRONG SELL)
- Plain-English action tied to your actual P&L:
  - `EXIT — STOP LOSS HIT` if position is down > 8% (Section 9 hard rule)
  - `BOOK PARTIAL PROFIT` if up > 20% (Section 8 rule)
  - `HOLD / ADD`, `REDUCE`, `EXIT IMMEDIATELY` (veto triggered), etc.
- Veto check result with exact rule cited if triggered
- Stop loss (−8% from current price), Target 1 (+20%), Target 2 (+35%)
- Key risks (top 3)
- Downloadable PDF summary for the entire portfolio

---

## Dashboard — 7 Panels

After running an analysis, the dashboard at `http://localhost:8000/dashboard` shows:

| Panel | Content |
|-------|---------|
| 1 | Price trend (line chart with 200 DMA reference line) |
| 2 | Weekly news sentiment — FinBERT stacked bar (Positive / Neutral / Negative) |
| 3 | Anomaly detection table (Scipy Z-score, colour-coded by severity) |
| 4 | Fundamental scorecard (P/E, EPS, Beta, Div Yield horizontal bar) |
| 5 | LLM analyst note — Bull Case / Bear Case / Risks / Recommendation cards |
| 6 | Indian market macro (Nifty 50, Sensex, Bank Nifty, VIX, USD/INR, Gold, RBI Rate) + Annual Report RAG summary |
| 7 | 100-point rulebook scorecard — score bars, price targets, entry eligibility, full 12-parameter breakdown table |

---

## MLflow — Experiment Tracking

Every anomaly detection run is logged automatically. Start the MLflow UI:

```powershell
# In a separate terminal
uv run mlflow ui --port 5000 --backend-store-uri mlflow_tracking

# Open
start http://localhost:5000
```

Each run logs: ticker, threshold, anomaly count by type, and Z-scores for each detected event.

---

## Running Tests

```powershell
# All 50 tests
uv run pytest tests/ -v

# With coverage
uv run pytest tests/ --cov=agents --cov=api --cov-report=term-missing

# Specific modules
uv run pytest tests/test_portfolio_agent.py -v
uv run pytest tests/test_anomaly.py -v

# Lint
uv run ruff check .
```

---

## Docker

```powershell
# Build
docker build -t financial-research-agent .

# Run
docker run -p 8000:8000 `
  -e GROQ_API_KEY=gsk_... `
  -e GEMINI_API_KEY=AIza... `
  -v ${PWD}/reports:/app/reports `
  financial-research-agent

# Or with docker-compose (includes MLflow sidecar)
docker-compose up
```

---

## Project Structure

```
financial-research-agent/
│
├── agents/
│   ├── orchestrator.py          # LangGraph async parallel fan-out
│   ├── data_fetch.py            # yfinance NSE/BSE + Nifty/VIX/USD-INR macro
│   ├── news_sentiment.py        # Google News RSS + FinBERT (local)
│   ├── sec_filing.py            # EDGAR/BSE filings + FAISS RAG + Gemini
│   ├── anomaly_detection.py     # Scipy Z-score + MLflow logging
│   ├── scoring_engine.py        # 100-point rulebook (Sections 1–13)
│   ├── investment_summary.py    # Groq + LLaMA 3.3 70B analyst note
│   ├── report_writer.py         # WeasyPrint + Jinja2 + Plotly PDF
│   ├── portfolio_agent.py       # Agent 8 — CSV/XLSX portfolio analyzer
│   └── portfolio_report.py      # Portfolio PDF generator
│
├── graph/
│   └── workflow.py              # LangGraph StateGraph — 4 nodes
│
├── rag/
│   ├── faiss_store.py           # FAISS index build/load/query
│   └── sec_embedder.py          # EDGAR download + chunking + embedding
│
├── models/
│   └── state.py                 # AgentState TypedDict
│
├── api/
│   ├── main.py                  # FastAPI app — all endpoints
│   └── schemas.py               # Pydantic v2 request/response models
│
├── dashboard/
│   ├── router.py                # /dashboard and /dashboard/data endpoints
│   ├── static/styles.css        # Dashboard CSS
│   └── templates/dashboard.html # Jinja2 + Chart.js — 7 panels
│
├── templates/
│   ├── report.html.j2           # Single-stock PDF template
│   └── portfolio_report.html.j2 # Portfolio PDF template
│
├── tests/                       # 50 tests — all pass
│   ├── test_portfolio_agent.py  # 15 tests for Agent 8
│   ├── test_api.py
│   ├── test_anomaly.py
│   ├── test_data_fetch.py
│   ├── test_sentiment.py
│   └── test_dashboard.py
│
├── reports/                     # Generated PDFs (git-ignored)
├── mlflow_tracking/             # MLflow experiment data (git-ignored)
├── rag/faiss_*/                 # FAISS indexes (git-ignored, auto-rebuilt)
│
├── Dockerfile
├── docker-compose.yml
├── pyproject.toml               # Python 3.14, uv, all dependencies
├── .env.example                 # Copy to .env and fill in keys
├── .gitignore
└── .github/workflows/ci.yml    # Lint → pytest → Docker build → Render deploy
```

---

## Recruiter Notes

| Topic | What to say |
|-------|-------------|
| Architecture | "8-agent LangGraph pipeline — concurrent data collection via asyncio.gather, sequential analysis, all state passed through a typed AgentState TypedDict" |
| Rulebook | "Implemented the full 100-point Indian equity rulebook — 12 parameters, 10 hard-veto conditions, Section 6 entry gates, Sections 8/9 profit-booking and stop-loss logic" |
| Portfolio agent | "Agent 8 scores an entire broker holdings export concurrently — upload a CSV and get a BUY/SELL action for every stock in seconds, not hours" |
| RAG | "Local FAISS + HuggingFace all-MiniLM-L6-v2 embeddings on real SEC/EDGAR filings, persisted between runs so no re-embedding cost" |
| MLOps | "MLflow logs every anomaly detection run with parameters and metrics — fully reproducible audit trail" |
| LLM speed | "Groq gives LLaMA 3.3 70B inference in ~720ms — production-grade latency, not a Jupyter notebook demo" |
| Indian market | "Full NSE/BSE support — auto .NS suffix resolution, Nifty 50/VIX/USD-INR live from yfinance, NBFC/bank sector handled separately with CAR instead of D/E per the rulebook" |
| Testing | "50 tests — portfolio parser covers 8 edge cases including blank rows, alternate column names, XLSX format, and the financial-sector veto regression" |
| Free stack | "Zero ongoing cost — yfinance, Google News, EDGAR, FinBERT, FAISS all free or local; only Groq and Gemini need API keys and both have generous free tiers" |

---

## Changelog

| Version | What changed |
|---------|-------------|
| v2.0 | Complete rewrite — LangGraph orchestration, FastAPI, Chart.js dashboard |
| v2.1 | Indian market support — NSE/BSE auto-resolution, Nifty/VIX/USD-INR macro |
| v2.2 | 100-point rulebook scoring engine (Sections 1–13), Panel 7 scorecard dashboard |
| v2.3 | Fixed `load_dotenv()` missing bug — API keys now correctly loaded from `.env` |
| v2.4 | Agent 8 — Portfolio Analyzer (CSV/XLSX upload, concurrent scoring, portfolio PDF) |
| v2.4.1 | Fixed V1 veto false-positive for NBFCs/banks — now uses CAR per Section 1 Rule F3 |

---

*Python 3.14 · LangGraph · Groq LLaMA 3.3 70B · Gemini 1.5 Flash · FinBERT · FAISS · FastAPI · WeasyPrint*
*All tools are free-tier or fully open-source · Indian Equity Market · AI Stock Agent Rulebook v1.0*
