# CapitalLens

**A financial research and portfolio analytics platform: three-statement company research, an interactive DCF with a CAPM-based WACC, comparable-company valuation, portfolio performance and risk attribution, Monte Carlo VaR, a source-grounded AI research assistant, and PDF / Excel report generation.**

Built with Next.js + TypeScript on the front end and Python (FastAPI, NumPy, pandas, SciPy) on the back end. It runs fully offline in **demo mode**, with no paid APIs. Live fundamentals come from **SEC EDGAR**, and live prices from **Tiingo's** free tier.

**Live demo: [capitallens.onrender.com](https://capitallens.onrender.com)**: no sign-up, fictional demo data, and a private sandbox for each visitor. It runs on a free server that sleeps when idle, so the first visit can take a minute or two to wake it. See [the public demo notes](#one-click-public-demo-on-render).

> **Educational project, not investment advice.** Demo-mode companies are fictional, and every screen that shows their data carries a **DEMO DATA** label.

![Dashboard](docs/screenshots/dashboard.jpg)

---

## Contents

1. [What it does](#what-it-does)
2. [Quick start](#quick-start)
3. [A two-minute tour for reviewers](#a-two-minute-tour-for-reviewers)
4. [Architecture](#architecture)
5. [Financial methodology](#financial-methodology)
6. [Data sources and labelling](#data-sources-and-labelling)
7. [AI research assistant: grounding design](#ai-research-assistant-grounding-design)
8. [Saved work, accounts and the public demo](#saved-work-accounts-and-the-public-demo)
9. [Testing](#testing)
10. [Configuration](#configuration)
11. [Deployment](#deployment)
12. [Project structure](#project-structure)
13. [Roadmap](#roadmap)
14. [Limitations](#limitations)

---

## What it does

| Module | Highlights |
|---|---|
| **Market dashboard** | Index cards with 6-month sparklines, an interactive candlestick chart with volume and 50/200-day SMAs (1M to MAX; weekly bars past 300 sessions), sector performance across 1D, 1M, 3M, YTD and 1Y, named watchlists saved on the server, alerts, recent research and a sortable valuation table. *Customize* shows, hides, reorders and resizes the panels, and the layout is remembered. |
| **Stock screener** | 29 metrics across valuation, growth, profitability, returns, balance sheet, risk and momentum for the coverage universe. Value, growth, quality, momentum and dividend presets; sector and threshold filters; saved strategies; choose and sort columns; CSV and Excel export; one click to research or DCF. A company with a missing metric fails that filter and is counted, never treated as zero. |
| **Macro dashboard** | Fed funds (with the FOMC target range), CPI and core CPI inflation, unemployment, 2Y and 10Y Treasury yields, the 10Y–2Y spread and the full yield curve (today, 1 month and 1 year ago), from the Treasury, NY Fed and BLS with no key. A free FRED key adds real GDP growth, consumer sentiment, IG and high-yield credit spreads, WTI and Brent crude, recession dates and release calendars. Every chart has 1Y–Max periods, NBER recession shading, hover values and a link to the source series. |
| **Strategy backtester** | Buy-and-hold, equal weight, market-cap weight, moving-average crossover, 12-1 momentum, value, growth, dividend and custom-screen strategies. Configurable universe, benchmark, dates, capital, rebalancing, transaction costs, position limit, cash holding and cash yield. Outputs an equity curve with drawdown, a monthly-returns heatmap, annual returns, rolling 1-year return/volatility/Sharpe/beta, a transaction log, turnover and costs, plus the full risk set (Sharpe, Sortino, beta, alpha, tracking error, information ratio, max drawdown). Signals use point-in-time 10-K data and trade at the next close. |
| **Company research** | Five years of income statement, balance sheet and cash flow, shown as-reported, common-size or year-over-year. Growth, gross/operating/net margins, ROE, ROA, ROIC, leverage, liquidity, P/E, EV/EBITDA, P/S and P/B, with a competitor table. Every block shows its source, reporting period and as-of date. |
| **DCF valuation** | Five-year unlevered FCF projection with per-year growth, margin, D&A and capex inputs, plus tax and ΔNWC. A CAPM WACC calculator. Perpetuity-growth and exit-multiple terminal values, each cross-checked against the other. A mid-year convention toggle. The full EV → equity → per-share bridge. Two WACC sensitivity grids (vs g and vs exit multiple) and editable bull/base/bear scenarios with probability weights. Everything recalculates as you type, and any line expands to show its arithmetic. |
| **Earnings center** | Up to 12 quarters of reported revenue, EPS and net income from 10-Q/10-K filings as first filed (Q4 derived as the fiscal year less nine months, and marked). Year-over-year growth, a model-based surprise (seasonal random walk, SUE), 1- and 3-day price reactions with excess return vs the benchmark, the results 8-K and filing links per quarter, and a calendar of projected next release dates for the coverage universe. Analyst estimates, guidance and call transcripts are not shown, and the page says why. |
| **Investment thesis builder** | Saved research notes per company: rating, time horizon, nine structured sections, bull/base/bear targets with a probability-weighted target, dated snapshots of your DCF and comps results (including your edits from those pages), a financial summary built from the data, Markdown export and a full revision history with view and restore. |
| **Comparable companies** | Toggle peers to see trading and operating multiples with peer median and mean. Outlier multiples (negative or >100x) are excluded as not meaningful. Implied share price is shown for each multiple, alongside a football-field chart and peer bar charts. |
| **Portfolio analytics** | Saved portfolios (PostgreSQL or SQLite). Time-weighted return including dividends, with split-adjusted share counts and benchmark alignment. Also: annualized return and volatility, Sharpe, Sortino, beta, Jensen's alpha, tracking error, information ratio, max drawdown, correlation matrix, sector allocation, contribution by position, and a data-quality report. |
| **Portfolio optimizer** | Efficient frontier, minimum variance, maximum Sharpe, risk parity, equal weight, target-return and target-volatility portfolios (SciPy SLSQP), shown against your saved portfolio. Historical, CAPM or custom expected returns; covariance shrinkage; long-only or short limits; min/max weights. A risk-return chart with the capital market line, weight and risk-contribution comparisons, a correlation matrix, and a resampling test that shows how unstable maximum-Sharpe weights are. |
| **Factor analysis** | CAPM, Fama-French 3, Carhart 4, FF5 and FF5 + momentum regressions for a company, a basket or a saved portfolio, on daily or monthly returns, using Kenneth French's data library. Coefficients with Newey-West t-stats and p-values, alpha, R², residual volatility, each factor's contribution to return and to variance, model comparison, rolling betas and per-holding exposures. |
| **Options analytics** | Black-Scholes-Merton prices and all five Greeks for 13 strategies (long calls and puts, covered call, protective put, bull/bear call and put spreads, straddle, strangle, collar, iron condor) or custom legs. Payoff at expiry and today, exact break-evens, max profit and loss (with unbounded flagged), risk-neutral probability of profit, time decay, and an implied-volatility solver. Spot, volatility and dividend yield default to the underlying's own data; every price is labelled theoretical. |
| **Monte Carlo risk** | 10,000 correlated paths (multivariate normal, Student-t ν=5, or historical bootstrap) with adjustable horizon, lookback, seed and return/volatility overrides. Shows a fan chart, the terminal distribution, VaR and CVaR at 95% and 99%, a percentile table and the model's limitations. |
| **AI research assistant** | Summaries, ratio explanations, trend analysis, valuation walkthroughs, risk screens, comparisons and full equity-research reports. All of it is built from retrieved data with `[S#]` citations and a grounding check on every number. Runs with Claude when an API key is set, otherwise with a deterministic rule-based analyst. |
| **Three-statement model** | An integrated income statement, balance sheet and cash flow: five years of history from the filings and a five-year forecast driven by growth, margins, working-capital days, a depreciation schedule (percentage of revenue or straight-line by capex vintage), a debt schedule with an automatic revolver, interest on average balances (solved iteratively), dividends and buybacks. The balance sheet and cash reconciliation are checked every year. One click sends the projected cash flows to the DCF page. |
| **LBO model** | Sources and uses, up to four debt tranches with mandatory amortization and a cash sweep, a revolver for shortfalls, sponsor equity, exit equity, IRR and MOIC, a value-creation bridge, entry × exit multiple sensitivity grids for IRR and MOIC, and the maximum entry multiple that still earns the target IRR (the "LBO floor"). Validation checks and warnings for leverage, coverage and revolver use. |
| **M&A model** | Purchase price and premium, cash/stock mix, acquirer cash and new debt, advisory and financing fees, synergies with a phase-in and integration costs, a simplified purchase price allocation (intangibles and goodwill), adjusted and reported pro forma EPS with accretion/dilution and break-even synergies, contribution vs ownership, pro forma leverage, and premium × stock-mix and synergy × premium sensitivities. |
| **FP&A workspace** | Budget vs actual for the month, quarter or year to date with favorable/unfavorable and material flags, an operating profit variance waterfall, department spending and headcount, monthly KPI tracking, rolling forecasts (run-rate, trend, budget × attainment, budget) with an out-of-sample accuracy check, a driver-based plan (customers × revenue per customer, headcount × cost per FTE) with upside/downside scenarios, CSV/Excel uploads with row-level validation, and Excel/PDF monthly management reports. Ships with a fictional demo company. |
| **Company comparison** | Two to five companies side by side: rebased price performance (6M to 5Y, log scale optional) against each one's benchmark, five-year history of any statement line or ratio, and a metrics table with the best value in each row marked and the group median. Links straight to research and DCF. |
| **Saved models and revision history** | DCF, three-statement, LBO and M&A models can be saved by name. Each save is a version with the headline result (value per share, IRR, accretion) and a list of exactly which inputs changed; any version can be opened or restored, which adds a new version rather than rewriting history. |
| **Alerts** | Price above/below, daily move, P/E above/below and DCF upside/downside alerts, the last measured against the default DCF or one of your saved DCF models. Checked on the server with each quote refresh; an alert fires once when its condition becomes true and re-arms only after it clears. Fired alerts appear in the header bell and on the dashboard. |
| **Glossary, shortcuts and onboarding** | 81 terms with the formula exactly as the code computes it, searchable and linkable. Keyboard shortcuts (`⌘K` or `/` to search, `g` then a letter to open a page, `[` to collapse the sidebar, `?` for the list). A seven-step guided tour on first visit, which can be replayed from the sidebar. |
| **Accounts and public demo** | Optional, off by default. With `AUTH_ENABLED` every visitor gets a private workspace and can create an account to keep it; `PUBLIC_DEMO` runs a safe public showcase on demonstration data with per-visitor sandboxes and a reset button. See [Saved work, accounts and the public demo](#saved-work-accounts-and-the-public-demo). |
| **Reports** | A PDF report (ReportLab + matplotlib) and an Excel workbook whose DCF sheet uses **live Excel formulas** (blue inputs, black formulas). A test checks that its result matches the Python engine. |

All screenshots use the built-in demonstration data (fictional companies, prices as of 2026-12-18) at a 1280 × 800 laptop window.

| | |
|---|---|
| **Company research**<br>![Company research](docs/screenshots/research.jpg) | **Dark mode**<br>![Financial statements in dark mode](docs/screenshots/research-dark.jpg) |
| **DCF valuation**<br>![DCF valuation](docs/screenshots/dcf.jpg) | **DCF sensitivity and scenarios**<br>![DCF sensitivity grids and scenarios](docs/screenshots/dcf-sensitivity.jpg) |
| **Comparable companies**<br>![Comparable companies](docs/screenshots/comps.jpg) | **Company comparison**<br>![Company comparison](docs/screenshots/compare.jpg) |
| **Stock screener**<br>![Stock screener](docs/screenshots/screener.jpg) | **Macro dashboard**<br>![Macro dashboard](docs/screenshots/macro.jpg) |
| **Strategy backtester**<br>![Strategy backtester](docs/screenshots/backtest.jpg) | **Portfolio optimizer**<br>![Portfolio optimizer](docs/screenshots/optimizer.jpg) |
| **Portfolio analytics**<br>![Portfolio analytics](docs/screenshots/portfolio.jpg) | **Monte Carlo risk**<br>![Monte Carlo risk](docs/screenshots/monte-carlo.jpg) |
| **Three-statement model**<br>![Three-statement model](docs/screenshots/three-statement.jpg) | **LBO model**<br>![LBO model](docs/screenshots/lbo.jpg) |
| **FP&A workspace**<br>![FP&A workspace](docs/screenshots/fpa.jpg) | **AI research analyst**<br>![AI research analyst](docs/screenshots/assistant.jpg) |

---

## Quick start

### Option A: Docker (one command)

```bash
docker compose up --build
```

Open <http://localhost:3000>. This starts PostgreSQL 17, the FastAPI backend (port 8000, docs at `/docs`) and the Next.js frontend. No keys are needed.

### Option B: run locally

Requirements: Python 3.13+ and Node 22+.

```bash
# Backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000
```

```bash
# Frontend (second terminal)
cd frontend
npm install
npm run dev
```

Open <http://localhost:3000>. The backend uses a local SQLite file unless `DATABASE_URL` points to PostgreSQL.

---

## A two-minute tour for reviewers

Everything below works straight after start-up, using the demo universe as of **2026-12-18**.

1. **Dashboard**: click a watchlist row to chart it. Switch candles and line or change the range.
2. **Company Research → NVTK (Novatek Software)**: flip the income statement to *% of revenue*, then *YoY change*, and scroll to the ratio table.
3. **DCF Valuation**: the default model (every input derived from NVTK's own history, hover a label for the rationale) values NVTK at about **$138.62 vs a $209.53 price**. Raise year-1 growth to 20% and watch every output update. Click *Unlevered free cash flow* to see the formula for each year. Compare the two sensitivity grids: the exit-multiple method implies far more value, and the cross-check panel explains why.
4. **Comparable Companies**: peers imply about **$188.75**. Add MRDV to the peer set and watch the medians move. QNTV's 596x P/E is shown as NM and excluded from the statistics.
5. **Portfolio Analytics**: the *Example Growth & Income* portfolio holds nine positions bought between 2021 and 2023. It includes a **4:1 split** (HLXS, 2024-06-10), an **IPO mid-history** (QNTV, 2022-03-15), several dividend payers, and a stock with **missing price days** (PNHR). The data-quality panel shows how each is handled.
6. **Monte Carlo Risk**: switch Normal → Student-t → Bootstrap and compare VaR. Change the horizon to 5Y.
7. **AI Research Assistant**: run *Equity research report*. Every number links to a source, and the grounding panel reports how many figures were traced.
8. **Report Generator**: download the PDF and the Excel workbook. In Excel, change a blue input on the *DCF* sheet and the valuation recalculates.
9. **Stock Screener**: click *Quality*, then add a *Mom 12-1 ≥ 0%* filter and save it as a strategy. Export the result to Excel. Click *DCF* on any row to value that company.
10. **Macro Dashboard**: switch the main chart to the unemployment rate and choose *Max* to see 2020 shaded as a recession; compare today's yield curve with a year ago.
11. **Backtester**: run *Value (earnings yield)*. The start moves to the first day a 10-K is available, and the method panel lists the survivorship bias. Switch to *Custom screen* and combine P/E with momentum.
12. **Optimizer**: with the example portfolio selected, compare *Maximum Sharpe* with *Your portfolio*, then look at the resampling column to see how unstable the optimal weights are. Switch expected returns to CAPM.
13. **Earnings Center**: look at NVTK's last 12 quarters, the derived Q4s and the price reaction after each release. Open the calendar tab for projected dates.
14. **Factor Analysis**: run the example portfolio through *FF5 + momentum* and compare R² with CAPM in the model table.
15. **Options**: pick *Iron condor* on NVTK, then drag the days-to-expiry slider to watch the curve converge on the payoff at expiry. Type a market price into the implied-volatility solver.
16. **Thesis Builder**: open the NVTK example (a Hold, with a weighted target below the price). Create a thesis for another company, import its DCF and comps, fill the targets from the DCF cases, and save. Each save adds a version to the history.
17. **Three-Statement Model**: check that the balance sheet balances every year, raise year-1 growth, then click *Send cash flows to DCF*: the DCF page opens with the same projections and the same value per share.
18. **LBO Model**: on NVTK, raise the exit multiple and watch IRR and the value-creation bridge move; the grids show IRR and MOIC for every entry and exit multiple, and the notice gives the highest price a sponsor could pay for a 20% IRR.
19. **M&A Model**: NVTK buying ACLD at a 30% premium is heavily dilutive because ACLD's offer P/E (57.5x) is twice NVTK's; switch the target to SLVN and the deal becomes accretive. The formulas panel explains both with the P/E and cost-of-debt rules.
20. **FP&A Workspace**: the fictional Lumen Ridge Software is 529 behind its year-to-date operating profit budget, mostly from hosting costs. Open *Rolling forecast* to compare methods and their past accuracy, try the *Driver plan* scenarios, then download the monthly management report as Excel or PDF.
21. **Saved models**: on the DCF page click *Save*, raise year-1 growth to 25% and save again. *History* lists both versions with the value per share and the input that changed; restore version 1.
22. **Company Comparison**: compare NVTK, HLXS and MRDV over 3Y, then switch the history chart to operating margin.
23. **Alerts**: add *DCF upside at most −20%* on NVTK; it fires straight away (NVTK trades well above its base-case value) and shows in the header bell.
24. **Dashboard → Customize**: hide a panel, move the watchlist up and make the market chart full width. Press `?` to see every keyboard shortcut, or *Tour* in the sidebar to replay the walkthrough.

---

## Architecture

```mermaid
flowchart LR
  subgraph Browser
    UI["Next.js 16 · React 19 · TypeScript<br/>Tailwind v4 · Recharts"]
  end
  subgraph Web["Next.js server"]
    RW["/api/* rewrite (same-origin proxy)"]
  end
  subgraph API["FastAPI (Python)"]
    R["Routes<br/>main.py"]
    A["analysis.py<br/>(orchestration)"]
    F["finance/<br/>ratios · wacc · dcf · comps<br/>timeseries · portfolio · montecarlo"]
    D["data/service.py<br/>demo ⇄ live routing"]
    AI["ai/<br/>context + assistant"]
    REP["reports/<br/>PDF · Excel"]
  end
  subgraph Sources
    DEMO["Demo generator<br/>(seeded, offline)"]
    SEC["SEC EDGAR<br/>companyfacts / submissions"]
    TI["Tiingo EOD prices"]
    LLM["Claude API (optional)"]
  end
  DB[("PostgreSQL / SQLite<br/>users · sessions · saved work · API cache")]

  UI --> RW --> R --> A --> F
  A --> D
  R --> AI --> A
  R --> REP --> A
  D --> DEMO
  D --> SEC
  D --> TI
  D <--> DB
  R <--> DB
  AI --> LLM
```

**Design choices**

- **All financial logic lives in pure Python functions** under `backend/app/finance/`. They take plain numbers or pandas objects and return dictionaries, with no I/O, which is what makes them unit-testable against textbook examples. The API, the AI assistant and both report generators call the *same* functions, so the screen, the PDF and the Excel file can never disagree.
- **The frontend does no finance math.** It holds the assumptions and posts them to `/api/dcf`, `/api/wacc` and `/api/montecarlo`, with a 150–350 ms debounce and stale-response guard. Results render as they arrive; formula strings come back with the numbers.
- **Demo and live data sit behind one interface** (`data/service.py`), and a portfolio or peer set cannot mix them: no fictional company is ever compared with a real one.
- **Same-origin API.** The browser only calls `/api/*`, and Next.js forwards those requests to FastAPI. No CORS is needed in production and the backend URL stays server-side.

```mermaid
sequenceDiagram
  participant U as User edits growth (DCF page)
  participant FE as React (useLivePost)
  participant BE as FastAPI /api/dcf
  participant EN as finance.dcf
  U->>FE: change input
  FE->>FE: debounce 250 ms, drop stale responses
  FE->>BE: POST assumptions + scenario shifts
  BE->>EN: run_dcf · sensitivity (both methods) · scenarios
  EN-->>BE: projections + formula strings
  BE-->>FE: JSON
  FE-->>U: outputs, tables, heatmaps, chart
```

---

## Financial methodology

Every formula below is implemented in `backend/app/finance/` and covered by tests in `backend/tests/`.

### Ratios (`ratios.py`)

| Metric | Definition |
|---|---|
| Gross / operating / net margin | Gross profit, EBIT or net income ÷ revenue |
| ROE | Net income ÷ **average** shareholders' equity |
| ROA | Net income ÷ average total assets |
| ROIC | NOPAT ÷ average invested capital, where NOPAT = EBIT × (1 − effective tax) and invested capital = equity + total debt − cash |
| Debt / equity | (Short-term + long-term debt) ÷ equity |
| Current, quick ratio | Current assets ÷ current liabilities; (current assets − inventory) ÷ current liabilities |
| Interest coverage | EBIT ÷ interest expense |
| P/E, P/S, P/B | Market cap ÷ net income, revenue or book equity (latest fiscal year) |
| EV / EBITDA | (Market cap + debt − cash) ÷ (EBIT + D&A) |
| Growth | Year-over-year and CAGR = (end ÷ start)^(1/years) − 1 |

Ratios with a zero or negative denominator are returned as `null` and shown as "—" or "NM". They are never coerced to zero.

### WACC (`wacc.py`)

- **Cost of equity (CAPM):** `kₑ = r_f + β × ERP (+ optional size premium)`
- **β:** OLS regression of two years of daily returns on the benchmark, then the **Blume adjustment** `β_adj = 0.67 β_raw + 0.33`.
- **Cost of debt:** latest interest expense ÷ average total debt, bounded to [3%, 12%]; after-tax `k_d (1 − t)`.
- **Weights:** equity at market value; debt at book value as a market-value proxy.
- **WACC** `= E/(D+E) · kₑ + D/(D+E) · k_d (1 − t)`. The calculator reproduces textbook examples exactly (see `test_dcf.py`).

### DCF (`dcf.py`)

For each projection year *t*:

```
Revenue_t   = Revenue_{t-1} × (1 + g_t)
EBIT_t      = Revenue_t × margin_t
NOPAT_t     = EBIT_t × (1 − tax)
UFCF_t      = NOPAT_t + D&A_t − CapEx_t − ΔNWC_t        (ΔNWC = nwc% × ΔRevenue)
PV_t        = UFCF_t / (1 + WACC)^(t − 0.5·mid_year)
```

- **Terminal value:** Gordon growth `TV = UFCF_N (1+g) / (WACC − g)` (requires `g < WACC`), or exit multiple `TV = EBITDA_N × multiple`. The implied exit multiple and implied perpetual growth are always shown as a cross-check.
- **Bridge:** `EV = Σ PV(UFCF) + PV(TV)`, then `Equity = EV − net debt`, then `Value per share = Equity / diluted shares`.
- **Default assumptions are derived from the company's statements, not typed in.** Growth starts at the 3-year average and fades linearly toward ≤6%. The margin is the 3-year average, with loss-makers converging toward 10%. D&A and capex use their 3-year average share of revenue. ΔNWC uses the median historical ratio of working-capital investment to revenue change. Tax is the 3-year effective rate, bounded to [10%, 30%]. The exit multiple is the current EV/EBITDA, bounded to [6x, 30x]. The rationale for each appears in the UI.
- **Sensitivity:** 5 × 5 grids of WACC ± 100 bp against terminal growth ± 100 bp, and against exit multiple ± 2 turns.
- **Scenarios:** bear, base and bull apply additive shifts to growth, margin, WACC, g and multiple. The probability-weighted value is `Σ pᵢ × Vᵢ` with Σp = 1 enforced.
- **Validation:** inputs such as g ≥ WACC, negative share counts or mismatched array lengths are rejected with HTTP 422 and a readable message.

### Comparable companies (`comps.py`)

The peer median and mean are computed for each multiple **after excluding negative and >100x values**. Implied prices are:

- `EV-based:   (peer multiple × target metric − net debt) / shares`
- `Equity-based: peer multiple × target metric / shares`

The blended value is the median of the five median-multiple implied prices.

### Portfolio analytics (`timeseries.py`, `portfolio.py`)

- **Splits:** each purchase is entered at the trade-date share count. A cumulative split factor converts it to today's shares; for example, HLXS's 150 shares become 600.
- **Dividends:** cash dividends accumulate as cash (no reinvestment) and are included in total return.
- **Time-weighted return:** daily portfolio returns neutralize purchase cash flows, so adding capital is not counted as performance.
- **Benchmark alignment:** the series are aligned on the union calendar and short gaps (≤5 sessions) are forward-filled. A position's return before its first purchase is excluded. Each gap and adjustment is reported in the data-quality panel.
- **Risk:**
  - Volatility = σ_daily √252.
  - Sharpe = mean excess return ÷ σ × √252.
  - Sortino uses downside deviation.
  - β and Jensen's α come from OLS of portfolio excess returns on benchmark excess returns, with α annualized × 252.
  - Tracking error = σ(r_p − r_b) √252, and information ratio = active return ÷ TE.
  - Max drawdown = min(V/peak − 1).
  - Contribution = position P&L ÷ total cost basis.

### Monte Carlo (`montecarlo.py`)

- **Inputs:** a daily mean vector μ and covariance Σ estimated from the lookback window.
- **Path generation:** paths are drawn by Cholesky factorization (`r = μ + L z`), with *z* drawn from N(0,1), a scaled Student-t with ν=5 (unit variance, fat tails), or whole historical days resampled to preserve cross-asset structure.
- **Simulation:** 10,000 paths with daily rebalancing to constant weights.
- **Risk outputs:** `VaR_α = V₀ − quantile_{1−α}(V_T)` and `CVaR_α = V₀ − E[V_T | V_T ≤ quantile]`, alongside the probability of loss and percentile bands for the fan chart.
- **Limitations** are listed on screen (stationarity, i.i.d. days, constant correlations, no costs).

### Portfolio optimization (`finance/optimize.py`, `optimization.py`)

- **Inputs:** annualized mean (×252) and covariance (×252) of daily total returns over the common window. Alternatives: CAPM returns `rf + β·ERP` (β vs the benchmark), or per-asset custom returns. Shrinkage blends Σ with a constant-correlation target, `(1−δ)S + δF`.
- **Problems** (SLSQP, weights sum to 1 within `[min, max]`; shorting sets the lower bound to −max short): min `w'Σw`; max `(w'μ − rf)/√(w'Σw)` from two starting points; target return (min variance with `w'μ = target`, checked against the feasible range found by linear programming); target volatility (max `w'μ` with `w'Σw ≤ σ*²`); risk parity via the convex log-barrier form `min ½w'Σw − (1/n)Σ ln w`, falling back to least-squares on risk contributions when caps bind.
- **Diagnostics:** risk contributions `w_i(Σw)_i / w'Σw`, effective N = `1/Σw²`, diversification ratio, ±1 standard error of each mean (σ/√years), and a bootstrap that re-estimates μ and Σ on 100 resampled histories and reports the 5th–95th percentile of each maximum-Sharpe weight.
- **Tests** (`tests/test_optimize.py`) check against closed forms: the two-asset minimum-variance weight, the tangency portfolio `Σ⁻¹(μ−rf)/1'Σ⁻¹(μ−rf)` when unconstrained, inverse-volatility risk parity for a diagonal Σ, equal risk contributions with correlation, targets being hit, bounds, frontier monotonicity and tangency dominance, shrinkage preserving variances, and CAPM betas.

### Strategy backtester (`finance/backtest.py`, `backtesting.py`)

- **No look-ahead:** a signal on day *t* sees prices up to *t*'s close and only 10-Ks filed **before** *t*; trades fill at the close of *t+1*. The first signal waits until the strategy's inputs exist (e.g. a year of prices for momentum), and the page says when the start moved.
- **Point-in-time fundamentals:** for each fiscal year the engine keeps the value from the *earliest* 10-K that reported it (later comparative columns can restate it), with that filing's date as the first day it may be used. Per-share data is restated for splits after the filing; market cap = weighted-average diluted shares × as-traded close. Demo statements are treated as filed 75 days after year end.
- **Corporate actions:** positions are held in units of a split- and dividend-adjusted total-return index, so dividends are reinvested on the ex-date.
- **Portfolio rules:** `cost_bps` on every dollar traded (including the first purchase); weights above the position limit are water-filled to the other names, with any remainder in cash; cash earns the chosen yield.
- **Metrics:** daily returns into the same `risk_metrics` used by portfolio analytics. Turnover is one-way (½·Σ|Δw| per rebalance, annualized, initial purchase excluded). The rolling statistics use 252-day windows.
- **Limitations shown with every run:** survivorship bias (today's company list), close-to-close fills with no market impact or taxes, a constant risk-free rate, annual-only fundamentals, and warnings for samples under three years or universes under ten names. Demo runs are labelled synthetic.
- **Tests** (`tests/test_backtest.py`) check a buy-and-hold portfolio and monthly rebalancing against hand calculations, cost charging, cash and position limits, the water-fill, next-day execution, filing-date cutoffs and split restatement.

### Macro data (`data/macro.py`)

- **Sources:** with `FRED_API_KEY` set, every series comes from the FRED API, along with its release name and the last and next scheduled release dates. Without a key, the original publishers' keyless APIs are used: the Treasury daily par yield curve, the NY Fed effective fed funds rate (from March 2016) and BLS API v1 (CPI, core CPI, unemployment). FRED's keyless CSV download refuses automated clients, so it isn't used.
- **FRED-only series** (GDP, sentiment, ICE BofA spreads, crude oil, USREC) are marked unavailable without a key, never estimated. ICE BofA and University of Michigan series carry their copyright notices.
- **Transforms:** inflation is the 12-month % change of the seasonally adjusted CPI index (a month with no value a year earlier is skipped). The keyless 10Y–2Y spread is computed from the same Treasury rows as FRED's T10Y2Y. Daily series keep daily points for two years and the last observation of each week before that.
- **Recession shading** uses FRED USREC when available, otherwise the NBER chronology built into the app (latest trough April 2020).
- **Caching:** 12 hours, or a year for completed Treasury years. If a source is down, the last good copy is served for up to 30 days.

### Stock screener (`finance/screener.py`, `screening.py`)

- **Universe:** the coverage universe only (13 demo companies, or `LIVE_UNIVERSE` in live mode), because each row needs five years of SEC statements and a year of daily prices. The page names the universe and notes that it has survivorship bias.
- **Fundamentals** come from the latest fiscal year: P/E (NM if EPS ≤ 0), EV/EBITDA, P/S, P/B, FCF yield, growth, margins, ROE/ROA/ROIC, debt/equity, current ratio. EPS growth is blank when prior EPS ≤ 0.
- **Market metrics** use split- and dividend-adjusted total returns: volatility = σ(last 252 daily returns)·√252; beta = cov(r, r_bench)/var(r_bench), raw OLS; momentum 12-1 = TR(t−21)/TR(t−252) − 1; dividend yield = trailing-12-month dividends per share, restated for later splits, ÷ price.
- **DCF upside** is the platform's default base-case DCF value ÷ price − 1, a model output rather than a target.
- **Forward P/E** needs analyst estimates, which no free, redistributable source provides, so the column is always blank and says why.
- **Filters** combine with AND. A missing value fails a numeric filter, and the page reports how many companies each filter excluded for missing data.

### Earnings (`data/earnings_data.py`, `finance/earnings.py`, `earnings_center.py`)

- **Quarters:** SEC XBRL facts are grouped by duration (quarters of 80–100 days, nine-month YTD of 260–285 days, fiscal years of 350–380 days), keeping the value from the **earliest** filing so later restatements don't rewrite history. Q4 = fiscal year − nine-month YTD, marked *derived*. Fiscal years are labelled by the month they end (a 1 January year end counts as December).
- **Release dates:** the last Item 2.02 8-K filed between the quarter end and its 10-Q/10-K. EDGAR's acceptance time (UTC) is converted to US Eastern to decide whether the release came before the open, during the session or after the close, and so which day is the reaction day.
- **Reaction:** the close-to-close return over 1 and 3 trading days from the last close before the release, and the excess over the benchmark for the same days.
- **Surprise:** without licensed consensus estimates, surprise is model-based: SUE = (EPS − EPS four quarters earlier − mean seasonal change) ÷ standard deviation of the 4–8 prior seasonal changes.
- **Next dates** are last year's date + 52 weeks, labelled as projected.
- **Tests** (`tests/test_earnings.py`): derived Q4 arithmetic, earliest-filing selection, fiscal-year labelling, release matching, the reaction day across sessions, and SUE against a hand calculation.

### Factor analysis (`data/factor_data.py`, `finance/factors.py`, `factor_analysis.py`)

- **Factors:** daily Fama-French 5 (2×3) and momentum from Kenneth French's data library, cached for a day. In demo mode, the same factors are built from the 13 demo stocks (top-minus-bottom third, equal weight, monthly rebalancing, 75-day filing lag); the page notes that the demo stocks are part of those portfolios, which inflates R².
- **Regression:** OLS of excess return on the factors, `r − rf = α + Σβ_k f_k + ε`, with Newey-West (Bartlett kernel) standard errors, lags = ⌊4(T/100)^(2/9)⌋. Monthly mode compounds daily returns within each month first.
- **Outputs:** α annualized (×252 or ×12), R² and adjusted R², residual volatility, contribution to return β_k·mean(f_k), share of variance β_k·cov(f_k, r)/var(r), cumulative contributions, and rolling betas over 252 days or 36 months.
- **Tests** (`tests/test_factors.py`) reproduce `statsmodels` coefficients, HAC standard errors and R² to machine precision on a simulated series with autocorrelated errors, and check the French CSV parser.

### Options (`finance/options.py`, `options_desk.py`)

- **Pricing:** Black-Scholes-Merton with continuous dividend yield, `C = S e^{−qT} N(d1) − K e^{−rT} N(d2)`, puts by the same formula with signs reversed. Greeks: delta, gamma, theta per calendar day (÷365), vega and rho per 1 percentage point (÷100).
- **Implied volatility:** Brent's method between 0.01% and 500%, after checking that the price lies inside the no-arbitrage bounds.
- **Strategies:** payoffs are exact piecewise-linear functions, so break-evens are solved per segment rather than read off a grid, and the slope beyond the highest strike tells whether profit or loss is unbounded. Probability of profit integrates the risk-neutral lognormal over the profitable ranges.
- **Tests** (`tests/test_options.py`) match Hull's textbook examples (call 4.76, put 0.81; delta 0.522, gamma 0.066, theta −4.31/yr, vega 12.1, rho 8.91), put-call parity, the Greeks against finite differences, the implied-vol round trip, spread, straddle and condor payoffs, and the closed-form probability for a single option.

### Thesis builder (`theses.py`)

- **Storage:** a `theses` row holds the current version; every save that changes something writes a `thesis_revisions` row with the full content, a note and the share price at the time. Saving unchanged content creates no version.
- **Weighted target** = Σ targetᵢ × probabilityᵢ, shown only when every scenario has a target and the probabilities sum to 100%; otherwise the page says which condition fails.
- **Imports** are dated snapshots: the DCF is re-run on the server from the model last shown on the DCF page in this browser session (or the default model), and comps from the peers last selected. Each snapshot records its origin and the price at the time.
- **The data summary** is generated from the statements and ratios, with its source and fiscal years, so the facts in a note are traceable and opinions stay with the user.
- **Tests** (`tests/test_theses.py`): the seeded example matches the DCF engine, versions and no-op saves, the weighted-target rules, export, and imports using an edited model.

---

## Data sources and labelling

| Mode | Fundamentals | Prices | Benchmark | Label in the UI |
|---|---|---|---|---|
| **Demo** (default without keys) | Seeded three-statement generator (`data/demo.py`) | Seeded factor model: market + sector + Student-t idiosyncratic shocks | *Demo Composite 500* | Amber **DEMO DATA** badge with "as of 2026-12-18" |
| **Live** | **SEC EDGAR** XBRL *companyfacts* (10-K, fiscal-year facts, latest filing wins) | **Tiingo** end-of-day history (adjusted for splits, dividends listed), with the latest **Tiingo IEX** intraday quote laid over the last bar | SPY as an S&P 500 proxy, with SPDR sector ETFs | **LIVE** badge, filing accession numbers, XBRL tags used, retrieval timestamp; header shows market open/closed and the time of the last quote refresh |

About the demo universe:

- The 13 demo companies are **fictional**, and their tickers were checked against the SEC ticker list so none collides with a real listed company.
- Their statements balance (assets = liabilities + equity) and the cash-flow statement reconciles to the balance sheet.
- The data is fully deterministic, so screenshots and tests are reproducible.

Live mode only uses **legitimate, documented, free** access:

- **SEC EDGAR** needs a descriptive `User-Agent` and allows 10 requests per second. CapitalLens self-limits to 8 per second with a token bucket.
- **Tiingo**'s free tier allows roughly 50 requests per hour and 1,000 per day. CapitalLens stays inside that:
  - Intraday quotes for every ticker on screen come from **one batched request**, at most every `LIVE_QUOTE_TTL_SECONDS` (default 120 s), and only while the US market is open (09:30 to 16:00 ET, Mon to Fri; exchange holidays are not modelled). Outside those hours the last quote stays on screen and no requests are made.
  - End-of-day history is downloaded at most every `LIVE_HISTORY_TTL_SECONDS` (default 12 hours) per ticker.
- All HTTP responses are cached in the database (`api_cache`) and retried with exponential backoff on 429 and 5xx responses. If a provider is down or rate-limited, the last good copy is served instead of an error.
- In the browser, dashboard, research and chart data refresh themselves on the same interval while the market is open and the tab is visible. The numbers change in place, without loading states.
- **Company logos** for about 60 well-known US issuers are each company's own site icon, loaded by the browser from Google's public favicon service (`frontend/src/components/CompanyLogo.tsx` lists them). Every other ticker, including all demo companies and ETFs, shows a neutral two-letter monogram, so no logo is ever guessed. No user data is sent; the request contains only the company's domain.
- **Earnings** use the same SEC data: XBRL facts for results and the submissions feed for 8-K and 10-Q/10-K links. No consensus estimates, guidance or transcripts are used, because none has a free source that may be redistributed.
- **Factor returns** come from the [Kenneth R. French data library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html), which is free for research and teaching. The files are downloaded once a day and only factor returns are shown.
- **Company names** from EDGAR that are stored in capitals ("MICROSOFT CORP") are shown in title case ("Microsoft Corp."); names that already use mixed case are left as filed.

### Turning live mode on

1. Get a free API key at [tiingo.com](https://www.tiingo.com/) (sign up, then *Account → API → Token*).
2. Copy `backend/.env.example` to `backend/.env` and set:
   ```
   LIVE_DATA_ENABLED=true
   SEC_USER_AGENT=Your Name your@email.com
   TIINGO_API_KEY=<your token>
   ```
   The SEC rejects requests whose `User-Agent` has no contact email.
3. Restart the backend (`docker compose up -d --build backend`, or restart uvicorn).

The dashboard then switches to real companies (`LIVE_UNIVERSE`, default AAPL, MSFT, NVDA, AMZN, GOOGL, META, AVGO, JNJ, CVX, WMT, COST, CAT), index ETFs and sector ETFs. Any US-listed ticker can be searched. The fictional demo companies and example portfolio stay available and keep their demo labels.

To test live mode without keys or network access, `backend/tests/fake_upstream.py` serves the same endpoints with synthetic data (instructions are in the file).
- No scraping, and no bot-check circumvention.

---

## AI research assistant: grounding design

1. **Retrieve.** `ai/context.py` builds a numbered source list for the request: `[S1]` profile, `[S2–S4]` statements, `[S5]` ratios, `[S6]` market data, `[S7]` DCF model output, `[S8]` comps. Each source carries its provider, kind (demo, live or model), reporting period and retrieval time.
2. **Generate.**
   - **With `ANTHROPIC_API_KEY` set:** Claude (`claude-opus-5-5` by default) receives *only* that context. The system prompt requires a citation on every figure, separate *Facts / Analysis / Assumptions* sections, model outputs labelled as estimates, no invented numbers and no recommendations. Refusals are detected, and server-side fallbacks are enabled.
   - **Without a key:** a deterministic rule-based analyst writes the same sections from templates and computed signals, so it cannot invent figures. Its risk screens are explicit thresholds, such as D/E > 1.5x, coverage < 5x, three-year margin compression > 2 pp, or a price more than 20% above the base-case DCF value.
3. **Verify.** Every number in the answer is matched (±1.5%, at ×1, ×100 or ÷1000 scaling) against the retrieved data. Unmatched numbers are listed in the UI as *"may be derived calculations, verify before use."*

### Three-statement model (`finance/three_statement.py`, `statement_model.py`)

- **Mapping:** the last reported year is mapped onto the model's lines; amounts the template does not name go into "other" lines and equity is total assets less total liabilities, so the opening balance sheet balances exactly.
- **Defaults** follow the DCF page's assumptions (growth, the EBIT margin path, D&A, capex, tax), so an untouched model sent to the DCF gives the same value (NVTK $138.73 vs $138.62; the gap is working capital, which the three-statement model schedules by days rather than as a share of revenue growth).
- **Hand-off:** the DCF receives growth, EBIT margin, D&A and capex as % of revenue, the tax rate, ΔNWC as ΣΔNWC ÷ (revenue₅ − revenue₀), net debt and shares.
- **Tests** (`tests/test_three_statement.py`): a one-year model by hand, average-balance interest against its closed form, revolver draws and repayments, depreciation by vintage, 25 random assumption sets that must all balance, an exact DCF hand-off, and every demo company's opening balance sheet.

### LBO (`finance/lbo.py`, `lbo_model.py`)

- **Defaults:** entry at a 25% premium to today's market value, exit at the entry multiple, operations from the DCF defaults (EBITDA margin = EBIT margin + D&A), a term loan of 3.0x EBITDA at the risk-free rate + 3.75% with 1% amortization and a sweep, senior notes of 2.0x at + 5.25%, and a revolver at + 3.25%.
- **IRR** solves NPV = 0 for the sponsor's cash flows by bisection; with one investment and one exit it equals MOIC^(1/N) − 1, which the tests check.
- **Maximum entry multiple:** bisection on the entry multiple for the target IRR, starting above the multiple where the sponsor's equity would be zero.
- **Tests** (`tests/test_lbo.py`): a one-year deal by hand, IRR and average-interest closed forms, revolver behaviour, 20 random deals whose sources, uses and bridge must tie, monotonic sensitivities and the target-IRR search.

### M&A (`finance/merger.py`, `merger_model.py`)

- **Funding:** stock consideration = equity price × % stock ÷ acquirer price in new shares; the cash part plus advisory fees comes first from the acquirer's available cash, then from new debt grossed up for financing fees.
- **Pro forma NI** = acquirer NI + target NI + (synergies − interest on new debt − interest forgone on cash − financing fee amortization − intangible amortization) × (1 − tax). *Adjusted* EPS excludes one-time integration costs; *reported* EPS includes them.
- **Break-even synergies** = (standalone EPS × pro forma shares − acquirer NI − target NI) ÷ (1 − tax) + the pre-tax financing and amortization costs.
- **Defaults:** each company's last fiscal-year net income grown with its DCF revenue growth (constant net margin, labelled as an assumption, not consensus), a 30% premium, half stock, debt at the risk-free rate + 2%, synergies of 2.5% of target revenue, and the acquirer's first default peer as the target.
- **Tests** (`tests/test_merger.py`): a hand-worked deal, the textbook rules (an all-stock deal is accretive exactly when the offer P/E is below the acquirer's P/E; an all-debt deal exactly when the target's earnings yield beats the after-tax cost of debt) on 40 random cases each, break-even synergies giving zero accretion, and the warnings.

### FP&A (`finance/fpa.py`, `fpa_workspace.py`)

- **Data:** one long table (month, scenario, category, department, line item, amount). Uploads accept common column names and category spellings, accounting negatives and Excel dates; rows that cannot be read are listed by row number and nothing is saved.
- **Variance** = actual − budget. Revenue above budget and costs below budget are favorable; each line's profit impact (revenue: variance, costs: −variance) sums exactly from budget to actual operating profit, which is the waterfall. A variance is *material* above 5% of budget and 0.5% of budgeted revenue.
- **Rolling forecast:** run-rate (mean of the last N months), trend (least squares over at least six months), budget × year-to-date attainment, or the budget itself; full-year outlook = YTD actual + forecast for the remaining months. The accuracy table forecasts the last three closed months from the months before them with each method.
- **Driver plan:** customers_t = customers_{t−1} × (1 − churn) + new; recurring revenue = average customers × revenue per customer; headcount_t = headcount_{t−1} × (1 − attrition ÷ 12) + hires; personnel = average headcount × cost per FTE ÷ 12. Defaults come from the last three to six closed months; 12% attrition is an assumption and is labelled as one.
- **Tests** (`tests/test_fpa.py`): variances, favorability and the waterfall by hand; upload parsing and error messages; each forecast method against its closed form; the driver model by hand; the API including CSV and Excel uploads; and the exported workbook's live variance formulas.

---

## Saved work, accounts and the public demo

**What is saved where.** Portfolios, theses, saved models (with every version), alerts, watchlists and FP&A uploads are stored in the database. Purely visual preferences (theme, dashboard layout, sidebar state, the comparison set) stay in the browser's local storage.

**Three ways to run it:**

| Mode | Set | Who sees what |
|---|---|---|
| Single-user (default) | nothing | One shared workspace, no sign-in. Right for a copy running on your own computer. |
| Accounts | `AUTH_ENABLED=true` | Each browser gets a private guest workspace (seeded with the example portfolio and thesis). *Account* in the header lets a guest create an account, which keeps everything made as a guest, and then sign in from any browser, change the password or delete the account with all its data. |
| Public demo | `PUBLIC_DEMO=true` | Guest workspaces only, for a link you can share with recruiters. Demonstration data and the rule-based analyst are forced, so the owner's Tiingo, SEC and Anthropic quotas are never spent; a banner explains this, *Reset workspace* restores the examples, and workspaces unused for `GUEST_TTL_DAYS` are deleted. |

**How it is secured** (`backend/app/auth.py`):

- Passwords are hashed with **scrypt** (random 16-byte salt) and compared in constant time; there is no password reset by email, because the app sends no email.
- A session is a random 32-byte token in an **HttpOnly, SameSite=Lax** cookie (add `SESSION_COOKIE_SECURE=true` behind HTTPS). The database stores only its SHA-256 hash, so a leaked database cannot be used to sign in. The token rotates on sign-in and sign-up, and changing the password signs out every other browser.
- Every saved record carries an `owner_id`. Endpoints look records up by id *and* owner, so another visitor's portfolio, thesis, model, alert, watchlist or upload answers **404**, exactly like one that does not exist. Alerts cannot point at another visitor's saved model.
- Failed sign-ins are limited to 10 per 15 minutes per email and per client, and new guest workspaces to 30 an hour per client.
- The browser never handles the token: when a personal endpoint answers `401 session_required`, the API client asks `/api/session` once (concurrent requests share that one call) and retries.

---

## Testing

```bash
cd backend && pytest          # 277 tests
```

```bash
cd frontend && npm test       # 47 tests (Vitest + Testing Library)
```

```bash
cd frontend && npm run lint && npx tsc --noEmit && npm run build
```

**Backend (pytest):**

- **Formulas against known answers:** CAPM/WACC textbook cases, Gordon growth by hand, mid-year discount factors, CAGR, ROE on average equity, and implied comps prices.
- **Edge cases:** g ≥ WACC is rejected, zero denominators return `null`, split adjustment keeps the price path continuous while share counts scale, dividends are received on the correct share count, purchases before listing are rejected, and only short gaps after listing are forward-filled.
- **Statistics:** regression β recovers a known β; a portfolio identical to its benchmark has β = 1 and α = 0; TWR ignores purchase cash flows; max drawdown on a constructed path; Monte Carlo moments match the analytic normal case; CVaR ≥ VaR and 99% VaR ≥ 95% VaR.
- **Data integrity:** every demo balance sheet balances and the cash flow ties out; demo data is deterministic and flagged as demo; QNTV has no pre-IPO history; SEC fact selection prefers the latest filing and full fiscal years.
- **AI:** each section is cited, and the grounding check flags a planted fabricated number.
- **API:** every endpoint works end to end, including error codes.
- **Excel parity:** the generated workbook is recalculated by a formula engine and must match the Python DCF.
- **Saved work and accounts:** saved-model versions, change lists and restores; comparison rebasing against a hand example; alerts firing once and re-arming; watchlist limits; password hashing, sign-up keeping guest work, sign-in, sign-out, password change signing out other sessions, account deletion removing every owned row, rate limits, guest purging, the public demo refusing live data, and **isolation**: a second visitor gets 404 on every kind of saved item belonging to the first.

**Frontend (Vitest):** formatters (accounting negatives, NM handling, axis ticks); percentage inputs convert correctly and never emit `NaN`; segmented controls and formula disclosures; Markdown rendering that turns `[S#]` into citation buttons and never injects raw HTML; localStorage state syncing across components; live recalculation debounced into one request that carries the latest assumptions; saved-model change labels; dashboard layout normalisation; keyboard shortcut routing; and the session retry (one guest session for concurrent first requests, no retry on other 401s).

---

## Configuration

All configuration comes from environment variables; see [`backend/.env.example`](backend/.env.example). **Keys are never stored in code or sent to the browser.**

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./capitallens.db` | e.g. `postgresql+psycopg://user:pass@host:5432/capitallens` |
| `LIVE_DATA_ENABLED` | `false` | Enable SEC EDGAR and Tiingo |
| `SEC_USER_AGENT` | – | Required by the SEC for live mode: `"Your Name your@email"` |
| `TIINGO_API_KEY` | – | Free key from tiingo.com (live prices) |
| `LIVE_QUOTE_TTL_SECONDS` | `120` | How often intraday quotes refresh while the market is open (keep ≥ 120 on Tiingo's free tier) |
| `LIVE_HISTORY_TTL_SECONDS` | `43200` | How often end-of-day history is re-downloaded |
| `LIVE_UNIVERSE` | 12 large caps | Comma-separated tickers shown on the dashboard in live mode |
| `MACRO_DATA_ENABLED` | `true` | Fetch the public Treasury, NY Fed and BLS series for the macro dashboard |
| `FRED_API_KEY` | – | Free key from fred.stlouisfed.org: adds GDP, sentiment, credit spreads, oil, recessions and release dates |
| `ANTHROPIC_API_KEY` | – | Enables LLM answers in the assistant. Create a key in the Claude Console |
| `LLM_MODEL` / `LLM_EFFORT` | `claude-opus-5-5` / `medium` | Model and effort for the assistant |
| `RISK_FREE_RATE` / `EQUITY_RISK_PREMIUM` | `0.042` / `0.055` | CAPM defaults |
| `CACHE_TTL_SECONDS` | `21600` | API response cache lifetime |
| `CORS_ORIGINS` | `http://localhost:3000` | Only needed if the frontend calls the API cross-origin |
| `AUTH_ENABLED` | `false` | Private workspace per browser, with optional accounts |
| `PUBLIC_DEMO` | `false` | Public showcase: guest workspaces only, demonstration data and rule-based AI forced (overrides `AUTH_ENABLED` and `LIVE_DATA_ENABLED`) |
| `GUEST_TTL_DAYS` / `SESSION_DAYS` | `7` / `30` | Days before an unused guest workspace is deleted / before a session expires |
| `SESSION_COOKIE_SECURE` | `false` | Set `true` when served over HTTPS |

The frontend has one setting, `API_URL` (default `http://localhost:8000`), which is the backend target for the `/api` proxy and is resolved at build time.

---

## Deployment

- **Single host:** `docker compose up -d --build`. Put a TLS-terminating reverse proxy (Caddy, Nginx) in front of port 3000. Set `POSTGRES_PASSWORD` in the environment and secrets in `backend/.env`.
- **Managed platforms:**
  - Deploy `backend/` as a container (Render, Fly.io, Cloud Run, ECS) with a managed PostgreSQL `DATABASE_URL`.
  - Deploy `frontend/` as a container, or to any Node host, with `API_URL` set at build time to the backend's internal URL.
- **Public demo for recruiters:** deploy with `PUBLIC_DEMO=true` and `SESSION_COOKIE_SECURE=true` (and no API keys at all, since they would not be used). Visitors each get a sandbox on the fictional demo universe, so nothing they do affects anyone else or costs anything.

### One-click public demo on Render

[`deploy/Dockerfile`](deploy/Dockerfile) packs the API and the web app into a single container (FastAPI on an internal port, Next.js on the platform's `$PORT`, run by [`deploy/start.sh`](deploy/start.sh)), and [`render.yaml`](render.yaml) describes it as one free Render web service. The image sets `PUBLIC_DEMO=true`, `SESSION_COOKIE_SECURE=true` and `LIVE_DATA_ENABLED=false` and needs no secrets, so it is safe to expose.

1. Sign in at [render.com](https://render.com) with GitHub.
2. **New → Blueprint**, pick this repository, then **Apply**. Render builds the image and gives the service an `https://<name>.onrender.com` address.
3. Every push to `main` redeploys it.

What to expect on the free plan:
- **Sleep:** the service stops after 15 minutes without visitors; the next visit wakes it, which takes a minute or two.
- **Sandboxes are temporary:** the demo uses SQLite on the container's disk, which is wiped when the service sleeps or redeploys. Each visitor simply gets a fresh copy of the example portfolio and thesis.
- **A fraction of one CPU:** most pages respond in about a second, but the heaviest analyses (Monte Carlo, the momentum/value/dividend backtests, the optimizer's resampling test) take 15–50 seconds. The image runs NumPy single-threaded and the `/api` proxy allows two minutes, so they complete rather than time out.
- **Monte Carlo is right-sized:** a run gets at most 10,000 paths × 252 days × 12 holdings of work. A longer horizon runs with fewer paths (5 years with 9 holdings: 2,600), and the page says so, because fewer paths make the tails less precise. Locally the full range is available.
- **Macro data** still comes from the Treasury, NY Fed and BLS with no key, cached for 12 hours. BLS limits keyless requests per IP address, and a shared host's address often exhausts it, so CPI, core CPI and unemployment may show as unavailable (never estimated). Adding a free `FRED_API_KEY` as an environment variable on Render loads them, and the FRED-only series, from FRED instead.

To try the same container locally: `docker build -f deploy/Dockerfile -t capitallens-demo .` then `docker run -p 3000:3000 capitallens-demo`.
- **Images:**
  - **Backend:** Python 3.13-slim, non-root user, health check on `/api/health`, matplotlib font cache warmed at build.
  - **Frontend:** Next.js `standalone` output on node:22-alpine, non-root user.

---

## Project structure

```
capitallens/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI routes, error mapping, seeding
│   │   ├── config.py            # env-based settings
│   │   ├── auth.py              # optional accounts, guest sessions, public demo, rate limits
│   │   ├── db.py                # SQLAlchemy models: users, sessions, portfolios, theses, saved models, alerts, watchlists, FP&A datasets (all with revisions/owners), API cache
│   │   ├── saved_models.py      # versioned DCF/3-statement/LBO/M&A models with change lists
│   │   ├── comparison.py        # side-by-side company comparison
│   │   ├── alerts.py            # alert kinds, evaluation, edge-triggered firing
│   │   ├── watchlists.py        # named server-side watchlists
│   │   ├── analysis.py          # orchestration: research, DCF defaults, comps, portfolio, MC
│   │   ├── screening.py         # screener universe rows and Excel export
│   │   ├── backtesting.py       # backtest loading, disclosures
│   │   ├── optimization.py      # optimizer inputs, model portfolios
│   │   ├── earnings_center.py   # earnings history, reactions, calendar
│   │   ├── factor_analysis.py   # factor regressions for companies and portfolios
│   │   ├── options_desk.py      # option defaults from market data, strategy runs
│   │   ├── theses.py            # thesis storage, revisions, DCF/comps imports, export
│   │   ├── statement_model.py   # three-statement defaults, runs and the DCF hand-off check
│   │   ├── lbo_model.py         # LBO defaults from company data, sensitivities, target IRR
│   │   ├── merger_model.py      # M&A defaults for two companies, sensitivities
│   │   ├── fpa_workspace.py     # FP&A demo company, uploads, driver defaults, management reports
│   │   ├── data/                # demo generator, SEC/Tiingo clients, macro (Treasury/NY Fed/BLS/FRED), earnings, French factors, rate limiter, routing service
│   │   ├── finance/             # ratios, wacc, dcf, comps, timeseries, portfolio, montecarlo, screener, backtest, optimize, earnings, factors, options, three_statement, lbo, merger, fpa
│   │   ├── ai/                  # retrieval context + assistant (LLM and rule-based) + grounding
│   │   └── reports/             # report data builder, PDF, Excel (live formulas)
│   ├── tests/                   # pytest suite
│   └── Dockerfile
├── frontend/
│   ├── src/app/                 # pages: dashboard, screener, macro, research, dcf, comps, compare, earnings, thesis, assistant, backtest, factors, risk, options, model, lbo, merger, fpa, portfolio, optimizer, alerts, reports, glossary, account
│   ├── src/components/          # shell, UI kit, charts (candles, heatmap), markdown, ticker search, saved models, alert bell, tour, shortcuts
│   ├── src/lib/                 # API client, hooks (live recalculation, storage), formatters
│   ├── src/__tests__/           # Vitest suite
│   └── Dockerfile
├── deploy/                      # single-container public demo image + start script
├── docs/screenshots/
├── docker-compose.yml
└── render.yaml                  # Render Blueprint for the public demo
```

---

## Roadmap

**Done** (in the order it was built: engine and MVP first, then advanced features):

1. Demo data generator with balanced statements and corporate actions, plus a demo/live data service.
2. Finance engine (ratios, WACC, DCF, comps) with unit tests.
3. Portfolio time-series engine (splits, dividends, TWR, alignment) and risk metrics.
4. Monte Carlo VaR/CVaR.
5. FastAPI layer, persistence, caching and rate limiting.
6. AI assistant with retrieval, citations and a grounding check.
7. PDF and Excel reports.
8. Next.js UI for all eight modules, in light and dark modes and responsive.
9. Docker, documentation and screenshots.
10. Stock screener, macro dashboard, strategy backtester and portfolio optimizer, with the sidebar grouped into Markets, Equity Research, Quantitative Analytics, Portfolio Management and Reports.
11. Earnings center, investment thesis builder, factor analysis and options analytics.
12. Corporate finance: three-statement model with a DCF hand-off, LBO model, M&A accretion/dilution model and the FP&A workspace.
13. Product: saved models with revision history, a company comparison workspace, price and valuation alerts, a customizable dashboard with server-side watchlists, the glossary, keyboard shortcuts and guided tour, and optional accounts with a public demo mode.

**Other ideas:**

- Quarterly (10-Q) statements and TTM multiples.
- Reverse DCF (the growth implied by the current price).
- GARCH volatility in Monte Carlo.
- Email delivery for alerts and password reset.
- Playwright end-to-end tests in CI.

---

## Limitations

- **Demo data is synthetic.** It exists to demonstrate the methods and must not be read as information about any real company.
- **Live fundamentals depend on XBRL tagging.** Companies tag inconsistently, so some lines may be missing (they show as "—"), and banks and insurers do not fit the industrial three-statement template.
- **Live prices** use Tiingo's free tier: end-of-day history plus the IEX exchange's last sale during market hours, refreshed every 2 minutes. IEX trades are a small share of volume, so the intraday price can differ slightly from the consolidated tape, and the provisional bar is replaced by the official close once Tiingo publishes it. Index levels are proxied by ETFs.
- **DCF:**
  - Book debt approximates market debt.
  - WACC is constant over time.
  - Stock-based compensation is treated as a real cost (not added back).
  - Leases, minorities and pensions are not modelled separately.
- **Portfolio analytics** assumes no taxes, fees or cash interest, and dividends are held as cash rather than reinvested.
- **Earnings** have no analyst estimates, guidance or transcripts (licensed data), so "surprise" is against a statistical model, not consensus. Next release dates are projections.
- **Factor analysis** in demo mode uses factors built from the 13 demo stocks themselves, which overstates how well the models fit. Live mode uses the published French factors, which lag by a month or two.
- **Options** are theoretical European prices with one constant volatility; no option-chain data is used, and early exercise of American options is ignored.
- **Three-statement model** uses a simplified template: no loss carry-forwards, leases, minority interests or pensions, and banks and insurers do not fit it.
- **LBO and M&A** models are illustrative: purchase accounting is simplified (no asset write-ups or deferred taxes), new debt is held at a fixed rate, and the M&A standalone forecasts are model assumptions rather than analyst consensus.
- **FP&A** handles one budget year at a time and a single currency; forecasts beyond the budget year reuse that year's monthly plan, and the demo company is fictional.
- **Monte Carlo** assumes stationary returns and constant correlations. Correlations rise in crises, so tail risk is likely understated.
- **Alerts** are checked when the app refreshes quotes, so they need the app open (or the API being called); nothing is emailed or pushed.
- **Accounts** are deliberately minimal: no email verification or password reset, and rate limits are kept in memory, so they reset on restart and are per process (use one backend process, or a shared store, if you scale out).
- **The AI assistant** is limited to the retrieved data. Its grounding check catches unsupported numbers, not flawed reasoning. Always review its output.
- **Not investment advice.** CapitalLens is a student portfolio project for learning and demonstration.
