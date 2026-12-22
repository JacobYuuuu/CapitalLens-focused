# CapitalLens

[![CI](https://github.com/JacobYuuuu/capitallens-focused/actions/workflows/ci.yml/badge.svg)](https://github.com/JacobYuuuu/capitallens-focused/actions/workflows/ci.yml)

A financial research and modeling platform: company research from three-statement data, a DCF with a CAPM-based WACC and a reverse DCF, an FP&A budget-vs-actual workspace, and an AI research assistant whose every number is checked against the source it cites.

Next.js and TypeScript on the front end, Python (FastAPI, NumPy, pandas) on the back end. It runs fully offline on fictional demo data with no paid APIs; live mode uses SEC EDGAR fundamentals and Alpaca or Tiingo prices.

![30-second demo: changing terminal growth revalues NVTK in the DCF, the reverse DCF shows the 21.9% growth the price implies, and the AI analyst's research report traces all 118 numbers to their cited sources](docs/screenshots/demo.gif)

**Live demo:** [capitallens-focused.onrender.com](https://capitallens-focused.onrender.com) (free hosting: if it has been idle, the first load takes a minute or two while the server wakes).

> **Educational project, not investment advice.** The demo companies are fictional and every screen that shows their data is labelled **DEMO DATA**.

**Read next:** [interview walkthrough](docs/walkthrough.md) (formulas, architecture, decisions, limitations) · [case study](docs/case-study.md) (one fictional company from research to report) · [grounding evaluation](docs/grounding-evaluation.md)

---

## The three flagship features

### 1. DCF valuation with WACC and a reverse DCF

![DCF valuation](docs/screenshots/dcf.jpg)

Every default is derived from the company's own filings and comes with its rationale, and every output line expands into the arithmetic that produced it. Perpetuity-growth and exit-multiple terminal values are always computed side by side so each cross-checks the other. The mid-year convention discounts the perpetuity value at N - 0.5 and the exit-multiple value at N, a timing choice explained in the [walkthrough](docs/walkthrough.md#mid-year-convention). The reverse DCF solves for the constant revenue growth the current price implies (21.9% a year for the demo company NVTK, against 9.0% in the base case) by bisection, holding every other input fixed.

![Reverse DCF](docs/screenshots/dcf-reverse.jpg)

Code: [`finance/dcf.py`](backend/app/finance/dcf.py), [`finance/wacc.py`](backend/app/finance/wacc.py), [`tests/test_dcf.py`](backend/tests/test_dcf.py). An Excel export rebuilds the same DCF from live formulas, and a test recalculates it and compares it with the Python engine.

### 2. AI research assistant with a grounding check

![Grounding check](docs/screenshots/assistant-grounding.jpg)

The assistant follows a retrieve, generate, verify loop. It answers only from numbered sources built for the request, and every number in the answer must match the source cited in the same sentence, bullet or table. The match is checked in the unit as written (%, pp, bps, x, $M, $B), to the precision shown, and for the fiscal year stated. On a mutation test over 91 genuine responses, it caught 100% of wrong numbers, units, periods and citations, and flagged 0 of 3,373 correct numbers. The earlier matcher caught 18% of wrong numbers and 0% of the rest. Sign flips and qualitative claims without trigger words still get through; [the evaluation](docs/grounding-evaluation.md) reports both error rates and these blind spots.

Code: [`ai/grounding.py`](backend/app/ai/grounding.py), [`ai/evaluation.py`](backend/app/ai/evaluation.py), [`ai/assistant.py`](backend/app/ai/assistant.py). It runs on Claude when `ANTHROPIC_API_KEY` is set, and otherwise on a deterministic rule-based analyst (the public demo uses the rule-based analyst).

### 3. FP&A workspace: variance, volume/rate split and forecasting

![FP&A volume and rate](docs/screenshots/fpa-volume-rate.jpg)

Budget vs actual for the month, quarter or year to date, with favorable/unfavorable signs set by line type. Lines are flagged as material at 5% of budget and 0.5% of budgeted revenue, and the waterfall ties exactly from budget to actual operating profit. Subscription revenue variance splits into customer volume and ARPU rate, and personnel cost into FTE volume and cost-per-FTE rate, with the department mix effect shown separately so the pieces always sum to the variance. Rolling forecasts (run-rate, trend, budget × attainment, budget) are scored by back-testing on the last three closed months, and a driver-based plan models customers, churn, hiring and attrition under scenarios.

Code: [`finance/fpa.py`](backend/app/finance/fpa.py), [`fpa_workspace.py`](backend/app/fpa_workspace.py), [`tests/test_fpa.py`](backend/tests/test_fpa.py).

---

## A five-minute tour

Open the [live demo](https://capitallens-focused.onrender.com) or run it locally (below). The demo data is dated **2026-12-18**. The first visit shows a three-step tour, which you can skip.

1. **DCF Valuation** (NVTK): the defaults value NVTK at **$138.71 against a $209.53 price**. Click *Unlevered free cash flow* to see each year's formula. Raise *Terminal growth* and watch the value, the sensitivity grids and the reverse DCF update. The reverse DCF card shows the market is pricing in 21.9% annual growth.
2. **AI Analyst**: run *Equity research report*. The chip at the top reports how many numbers matched their cited source. *Show where each number was found* lists the source and field behind each one.
3. **FP&A Workspace** (fictional Lumen Ridge Software): year to date, operating profit is **529 ($000) behind budget**, and the waterfall shows hosting costs are the main cause. Click any variance row for its arithmetic. The *Volume and rate* card shows subscription revenue beat budget with fewer customer-months than planned, because ARPU was higher.
4. **Reports**: download the NVTK PDF and Excel workbook. On the Excel *DCF* sheet, change a blue input and the valuation recalculates.

---

## Quick start

**Docker:**

```bash
docker compose up --build
```

Then open <http://localhost:3000>. This starts PostgreSQL, the API (port 8000, OpenAPI docs at `/docs`) and the web app. No keys are needed.

**Without Docker** (Python 3.13+ and Node 22+):

```bash
cd backend && python -m venv .venv && source .venv/bin/activate && pip install -r requirements-dev.txt && uvicorn app.main:app --port 8000
```

```bash
cd frontend && npm install && npm run dev
```

The backend uses a local SQLite file unless `DATABASE_URL` points to PostgreSQL.

---

## Everything else in the app

| Area | Module | What it covers |
|---|---|---|
| Markets | Dashboard | Index cards, candlestick chart with volume and moving averages, sector performance, watchlists, alerts, a customizable layout |
| | Stock screener | 29 metrics, presets, saved strategies, CSV and Excel export. A missing metric fails the filter, never counts as zero |
| | Macro dashboard | Fed funds, CPI, unemployment and the yield curve from Treasury, NY Fed and BLS (no key); FRED adds more with a free key |
| Equity research | Company research | Five years of statements as reported, common-size or YoY; margins, returns, leverage and multiples, each with its source and period |
| | Comparables | Peer multiples with median and mean (negative and >100x excluded as NM), implied prices and a football field |
| | Company comparison | Two to five companies side by side: rebased performance, statement history, best-in-row metrics |
| | Earnings center | 12 quarters from 10-Q/10-K filings as first filed, derived Q4, price reaction around each release, model-based surprise |
| | Thesis builder | Versioned research notes with bull/base/bear targets and dated DCF and comps snapshots |
| Corporate finance | Three-statement model | Integrated forecast with a revolver and interest on average balances; balances every year and hands cash flows to the DCF |
| | LBO model | Debt tranches, cash sweep, IRR and MOIC, value-creation bridge, maximum entry multiple for a target IRR |
| | M&A model | Accretion/dilution, funding mix, synergies, simplified purchase price allocation, break-even synergies |
| Portfolio | Portfolio analytics | Time-weighted return with splits and dividends; volatility, Sharpe, Sortino, beta, alpha, tracking error, drawdown, attribution |
| Reports | PDF and Excel | PDF research report; Excel workbook whose DCF sheet uses live formulas checked against the Python engine |
| Platform | Saved work | Versioned saved models with change lists, alerts, watchlists, optional accounts, a public demo mode with per-visitor sandboxes |

| | |
|---|---|
| ![Company research](docs/screenshots/research.jpg) | ![DCF sensitivity and scenarios](docs/screenshots/dcf-sensitivity.jpg) |
| ![Comparable companies](docs/screenshots/comps.jpg) | ![Portfolio analytics](docs/screenshots/portfolio.jpg) |
| ![Three-statement model](docs/screenshots/three-statement.jpg) | ![Financial statements in dark mode](docs/screenshots/research-dark.jpg) |

All screenshots use the demo data at a 1280 × 800 window and are regenerated by `SCREENSHOTS=1 npx playwright test screenshots` in `frontend/`. The demo GIF at the top is recorded by `DEMO_GIF=1 npx playwright test demo-gif` (see [`e2e/demo-gif.spec.ts`](frontend/e2e/demo-gif.spec.ts)).

---

## Architecture

```mermaid
flowchart LR
  UI["Next.js 16 · React 19 · TypeScript"] -->|"/api/* same-origin proxy"| R["FastAPI routes"]
  R --> A["analysis.py (orchestration)"]
  A --> F["finance/ (pure functions)<br/>dcf · wacc · fpa · comps · ratios<br/>portfolio · three_statement · lbo · merger"]
  A --> D["data/service.py"]
  D --> DEMO["Seeded demo generator"]
  D --> LIVE["SEC EDGAR · Alpaca or Tiingo"]
  R --> AI["ai/ retrieve → generate → verify"]
  AI --> A
  AI -.optional.-> LLM["Claude API"]
  R --> REP["reports/ PDF · Excel"]
  REP --> A
  R <--> DB[("PostgreSQL / SQLite")]
```

- **All financial logic is pure Python** in `backend/app/finance/`: plain inputs, dictionaries out, no I/O. The API, the assistant and both report generators call the same functions, so the screen, the PDF and the Excel file cannot disagree.
- **The frontend does no finance math.** It sends assumptions to the API with a short debounce, drops stale responses, and renders the numbers and formula strings that come back.
- **Demo and live data sit behind one interface**, and a peer set or portfolio cannot mix fictional and real companies.

More detail, including the tradeoffs behind each choice, is in the [walkthrough](docs/walkthrough.md#architecture).

---

## Conventions that differ between analysts

These are choices, not errors. Each is stated in the UI and tested.

| Topic | CapitalLens default | Common alternative |
|---|---|---|
| Mid-year convention, exit-multiple TV | Discounted at N (a sale at year end) | Discounted at N - 0.5 to match the cash flows |
| Mid-year convention, perpetuity TV | Discounted at N - 0.5 | Discounted at N |
| Tax rate | 3-year effective rate, bounded to [10%, 30%] | Statutory marginal rate (about 21% federal plus state) |
| Debt weight in WACC | Book value as a market proxy | Market value of traded debt |
| Beta | 2-year daily OLS, Blume-adjusted | Raw beta, weekly or monthly returns, industry beta |
| Stock-based compensation | A real cost (not added back) | Added back to FCF, with dilution counted in shares |
| Default exit multiple | Current EV / latest reported EBITDA, bounded to [6x, 30x] | Peer median or a long-run sector multiple |
| Scenario margin shifts | Bear -3 / bull +2 points, scaled by margin / 15% below a 15% margin | The same fixed points for every company |
| Default working capital | Operating NWC / revenue (3-year average) applied to new revenue; floored at 0% | Each item in days, or the negative ratio kept |
| Volume/rate joint term | Inside the rate effect | Shown separately or inside volume |
| ARPU | Revenue per customer-month, customers averaged over each month | Revenue per period-end customer |
| Materiality | 5% of budget and 0.5% of budgeted revenue | A single percentage or absolute threshold |

---

## Testing and CI

| Suite | Count | Covers |
|---|---:|---|
| Backend `pytest` | 414 | Formulas against hand calculations and textbook cases, edge cases, every API route, Excel and PDF parity with the engine, account isolation, the grounding check and its evaluation |
| Frontend `vitest` | 52 | Formatters, inputs, live recalculation, request sharing, citations rendering, glossary, shortcuts |
| Playwright smoke test | 1 | Loads the dashboard, opens the DCF, changes an input, checks that the value updates, and fails on any server error |

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs on every push: pyflakes and pytest; then type generation, `tsc`, ESLint, Vitest, a production build, and the Playwright test against the built app and a real API.

```bash
cd backend && pytest
```

```bash
cd frontend && npm run typecheck && npm run lint && npm test && npm run build && npm run e2e
```

`npm run build` bakes the API address into the build, so for the e2e test build with `API_URL=http://127.0.0.1:8021` (the port the Playwright config starts the API on), as CI does.

---

## Data sources

| Mode | Fundamentals | Prices | Label |
|---|---|---|---|
| Demo (default) | Seeded generator: statements balance and cash flows reconcile | Seeded factor model | Amber **DEMO DATA**, as of 2026-12-18 |
| Live | SEC EDGAR XBRL companyfacts | Alpaca or Tiingo daily bars plus IEX last sale | **LIVE**, with filing accession numbers and retrieval time |

The 13 demo tickers were checked against the SEC ticker list so none matches a real company. Live mode uses only documented free access, stays under each provider's rate limits, caches every response in the database, and serves the last good copy if a provider fails. To enable it, set `LIVE_DATA_ENABLED=true`, `SEC_USER_AGENT` (your name and email, as the SEC requires) and one free price key in `backend/.env` (see [`backend/.env.example`](backend/.env.example)):

- **Alpaca** (`ALPACA_API_KEY_ID` and `ALPACA_API_SECRET_KEY`, preferred when set): 200 requests a minute, so a cold dashboard loads in seconds. Daily bars come from the consolidated feed; intraday quotes from IEX.
- **Tiingo** (`TIINGO_API_KEY`): about 50 requests an hour, enough for a few companies at a time.

Both are free for personal use only, which is one reason the public demo stays on fictional data.

---

## Configuration

All settings are environment variables, listed in [`backend/.env.example`](backend/.env.example). Keys never reach the browser. The ones that matter most:

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./capitallens.db` | PostgreSQL in production |
| `LIVE_DATA_ENABLED` | `false` | SEC EDGAR and live prices instead of demo data |
| `PRICE_PROVIDER` | `auto` | `alpaca` or `tiingo`; `auto` uses Alpaca when its keys are set |
| `ANTHROPIC_API_KEY` | none | LLM answers in the assistant (otherwise rule-based) |
| `RISK_FREE_RATE` / `EQUITY_RISK_PREMIUM` | `0.042` / `0.055` | CAPM defaults |
| `AUTH_ENABLED` | `false` | A private workspace per browser, with optional accounts |
| `PUBLIC_DEMO` | `false` | Guest sandboxes, demo data and the rule-based analyst forced |
| `SESSION_COOKIE_SECURE` | `false` | Set `true` behind HTTPS |

The frontend's one setting, `API_URL` (default `http://localhost:8000`), is where the `/api` proxy sends requests. It is fixed at build time.

---

## Deployment

**Public demo on Render (free),** live at [capitallens-focused.onrender.com](https://capitallens-focused.onrender.com): [`deploy/Dockerfile`](deploy/Dockerfile) packs the API and the web app into one container, and [`render.yaml`](render.yaml) describes it as one free web service named `capitallens-focused`. It sets `PUBLIC_DEMO=true`, `SESSION_COOKIE_SECURE=true` and `LIVE_DATA_ENABLED=false`, and needs no secrets.

1. In Render, choose **New → Blueprint**, pick this repository, and click **Apply**.
2. Pushes to `main` redeploy it.

On the free plan the service sleeps after 15 idle minutes, and the next visit takes a minute or two to wake it (the app says so if the API is unreachable). Visitor sandboxes live in SQLite on the container disk and reset on each sleep or deploy.

To run the same container locally:

```bash
docker build -f deploy/Dockerfile -t capitallens-demo . && docker run -p 3000:3000 capitallens-demo
```

**Your own server:** `docker compose up -d --build` behind a TLS reverse proxy, with `POSTGRES_PASSWORD` set and secrets in `backend/.env`.

---

## Limitations

- **Demo data is synthetic** and says nothing about any real company.
- **Live fundamentals depend on XBRL tagging**, which is inconsistent. Missing lines are shown as blank, and banks and insurers do not fit the industrial template.
- **DCF:** constant WACC; book debt as a proxy for market debt; leases, minority interests and pensions are not modelled separately; the reverse DCF solves for one variable (constant growth) and holds the rest fixed.
- **Grounding check:** it verifies numbers, units, periods and citations, not reasoning. It ignores signs, catches qualitative claims only by keyword, and was evaluated on rule-based output plus hand-written LLM-style text, not on a large sample of real model answers.
- **FP&A:** one budget year and one currency at a time. The volume/rate split covers subscription revenue and personnel cost, the lines with clear drivers.
- **Portfolio analytics** ignores taxes, fees and cash interest, and holds dividends as cash.
- **Earnings** have no consensus estimates (licensed data), so surprise is measured against a statistical model.
- **Accounts** are minimal: no email verification or password reset, and rate limits are kept in memory.

---

## Project structure

```
backend/app/
  finance/        pure financial functions: dcf, wacc, fpa, comps, ratios, portfolio, three_statement, lbo, merger, ...
  ai/             context (retrieval), assistant (generation), grounding (verification), evaluation
  data/           demo generator, SEC, Alpaca and Tiingo clients, macro sources, routing service
  reports/        PDF and Excel builders
  main.py         FastAPI routes
backend/tests/    pytest suite
frontend/src/app/ one folder per page
frontend/e2e/     Playwright smoke test and screenshot generator
docs/             walkthrough, case study, grounding evaluation, screenshots
deploy/           single-container image for the public demo
```
