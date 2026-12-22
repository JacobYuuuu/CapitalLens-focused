# CapitalLens interview walkthrough

This explains how the three flagship pieces work, why they are built the way they are, and where they fall short. It is written to be studied and then explained out loud. Every number comes from the demo data (as of 2026-12-18), and you can reproduce each one in the app.

Contents:

1. [Architecture](#architecture)
2. [DCF and WACC](#dcf-and-wacc)
3. [The AI assistant's grounding check](#the-ai-assistants-grounding-check)
4. [FP&A variance and forecasting](#fpa-variance-and-forecasting)
5. [Conventions that differ between analysts](#conventions-that-differ-between-analysts)
6. [Calculation errors found and fixed](#calculation-errors-found-and-fixed)
7. [Limitations](#limitations)
8. [Questions to practise](#questions-to-practise)

---

## Architecture

**One sentence:** a Next.js front end that does no financial math, a FastAPI back end whose financial logic is pure Python functions, and one data interface that serves either seeded demo data or live SEC data with Alpaca or Tiingo prices.

```
Browser (Next.js, React, TypeScript)
   | /api/* on the same origin
Next.js server  -- rewrite -->  FastAPI routes (main.py)
                                   |
                         analysis.py (fetch data, call the engine)
                          /                 \
          finance/ (pure functions)     data/service.py
          dcf, wacc, fpa, comps, ...     demo generator | SEC EDGAR + Alpaca/Tiingo
                          \
          ai/ (retrieve -> generate -> verify)    reports/ (PDF, Excel)
```

### Why it is built this way

- **Financial logic is pure functions.** `finance/dcf.py` takes a dataclass of numbers and returns a dictionary, with no database, HTTP or file access. That makes it easy to test against hand calculations (the DCF tests feed in numbers and compare outputs), and it means the screen, the PDF, the Excel file and the AI assistant all call the same code, so they cannot disagree. A test reads the value per share out of the generated PDF and checks it against the engine. Another recalculates the Excel workbook's formulas and compares the result with Python.
- **The browser does no financial math.** When you change an input on the DCF page, the page waits 250 ms after your last keystroke and posts all the assumptions to `/api/dcf`. Each request gets a sequence number, and a response is shown only if it is the latest, so a slow early answer cannot overwrite a newer one. *Tradeoff:* every edit is a network round trip (tens of milliseconds locally, more on a sleeping free server). In return there is exactly one implementation of every formula.
- **Formulas travel with the numbers.** The engine returns strings such as `0.0420 + 1.042 x 0.0550 = 0.0993` next to each result, and the UI shows them when you click a line. That is the "show the arithmetic" behavior, and it lives in the engine, so it cannot drift from the calculation.
- **Same-origin API.** The browser only ever calls `/api/...`, and the Next.js server forwards it to FastAPI. No CORS is needed in production and API keys never reach the browser. *Tradeoff:* the forwarding address (`API_URL`) is fixed when the front end is built.
- **Demo and live data behind one interface.** `data/service.py` decides where data comes from. A peer set or portfolio cannot mix fictional and real companies. The demo generator is seeded, so every number in this document is reproducible and the tests are deterministic.
- **Price providers are interchangeable.** Live prices come from Alpaca or Tiingo, and both are parsed into the same thing: raw as-traded daily bars, plus cash dividends and split ratios on their ex-dates. The finance code does its own split and dividend adjustment, so a 10-for-1 split or a special dividend is handled identically whichever provider supplied it. Alpaca is preferred because its free plan allows 200 requests a minute against Tiingo's 50 an hour, which decides whether a cold dashboard loads in seconds or stalls. *Tradeoff:* Alpaca's free live quote comes from the IEX exchange only, so a mid-day price can differ by a few cents from the full market; daily history uses the consolidated feed, and an after-hours print is never treated as a close.
- **First-load requests are shared.** Several components on one page ask for the same data (the company profile, for example). `sharedGet` lets them share one request in flight and for two seconds after; any write clears it.
- **Deployment is one container.** `deploy/Dockerfile` runs FastAPI on an internal port and Next.js on the public one. In public demo mode every visitor gets a private sandbox, the rule-based analyst is used, and no API keys are needed.

### How it is tested

| Layer | Tool | Example |
|---|---|---|
| Formulas | pytest | The DCF against a hand-built example; a WACC textbook case; volume + rate = variance |
| Properties | pytest | 25 random three-statement models must all balance; the reverse DCF reproduces the input price |
| API | pytest + TestClient | Every route, including the 422 errors for invalid input |
| Parity | pytest | Excel formulas recalculated and compared with Python; the PDF's value per share compared with the engine |
| AI | pytest | Zero grounding issues on every genuine response; minimum catch rates on the mutation test |
| UI units | Vitest | Formatters, percentage inputs, debounce and stale-response logic |
| End to end | Playwright | Load the dashboard, open the DCF, change terminal growth, confirm the value rises |

All of it runs in GitHub Actions on every push.

---

## DCF and WACC

**One sentence:** project five years of unlevered free cash flow from revenue drivers, discount it at a CAPM-based WACC, add a terminal value, then bridge from enterprise value to a value per share.

### WACC (`finance/wacc.py`)

```
Cost of equity   k_e = r_f + beta x ERP (+ optional size premium)
After-tax k_d        = pre-tax k_d x (1 - t)
WACC                 = E/(D+E) x k_e + D/(D+E) x k_d x (1 - t)
```

NVTK, the main demo company:

| Input | Value | Where it comes from |
|---|---|---|
| Risk-free rate | 4.20% | Configurable; a 10-year Treasury proxy |
| Beta | 1.042 | OLS of 522 daily returns against the demo benchmark gives 1.063; the Blume adjustment (0.67 x raw + 0.33) gives 1.042 |
| Equity risk premium | 5.50% | Configurable; the long-run US range is roughly 4% to 6% |
| Cost of equity | 4.20% + 1.042 x 5.50% = **9.93%** | |
| Pre-tax cost of debt | 4.00% | Interest expense / average debt, bounded to [3%, 12%] |
| Tax rate | 19.0% | 3-year effective rate |
| After-tax cost of debt | 4.00% x (1 - 0.19) = **3.24%** | |
| Weights | E 120,000 / D 6,000 → 95.2% / 4.8% | Equity at market value (price x shares), debt at book value |
| **WACC** | 0.952 x 9.93% + 0.048 x 3.24% = **9.61%** | |

**Why the Blume adjustment?** Betas estimated from history tend to move toward 1 over time. Blume's adjustment shrinks the raw estimate two thirds of the way toward its old value and one third toward 1, which is what Bloomberg's "adjusted beta" does.

**Why book debt?** Most companies' debt does not trade, and when rates have not moved much since issuance, book value is close to market value. This is a standard simplification, and it is listed as a convention.

**Validation:** rates must be decimals within -5% to 50% (so typing 4.2 instead of 0.042 is caught), weights cannot be negative, and the page warns if after-tax debt costs more than equity or WACC is below the risk-free rate.

### The free cash flow build (`finance/dcf.py`)

For each projection year t:

```
Revenue_t = Revenue_{t-1} x (1 + g_t)
EBIT_t    = Revenue_t x EBIT margin_t
NOPAT_t   = EBIT_t x (1 - tax)
UFCF_t    = NOPAT_t + D&A_t - CapEx_t - dNWC_t
dNWC_t    = (Revenue_t - Revenue_{t-1}) x NWC % of incremental revenue
PV_t      = UFCF_t / (1 + WACC)^t
```

NVTK by hand (USD millions; base revenue 15,233.4, margin 31%, tax 19%, D&A 4.0%, CapEx 3.5%, NWC 11.5% of incremental revenue, WACC 9.61%):

| Year | Growth | Revenue | EBIT | NOPAT | + D&A | - CapEx | - dNWC | UFCF | Discount factor | PV |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| FY2026 | 12.0% | 17,061.4 | 5,289.0 | 4,284.1 | 682.5 | 597.1 | 209.6 | 4,159.8 | 0.9123 | 3,795.0 |
| FY2027 | 10.5% | 18,852.8 | 5,844.4 | 4,733.9 | 754.1 | 659.8 | 205.5 | 4,622.8 | 0.8323 | 3,847.5 |
| FY2028 | 9.0% | 20,549.6 | 6,370.4 | 5,160.0 | 822.0 | 719.2 | 194.6 | 5,068.2 | 0.7593 | 3,848.3 |
| FY2029 | 7.5% | 22,090.8 | 6,848.1 | 5,547.0 | 883.6 | 773.2 | 176.8 | 5,480.7 | 0.6927 | 3,796.6 |
| FY2030 | 6.0% | 23,416.3 | 7,259.0 | 5,879.8 | 936.7 | 819.6 | 152.0 | 5,844.9 | 0.6320 | 3,693.9 |
| | | | | | | | | | **Sum of PVs** | **18,981.3** |

I recomputed this table in plain Python, separately from the engine, and it matches to the cent.

**Why unlevered?** Unlevered free cash flow is the cash available to all capital providers before any financing. It pairs with WACC (the blended cost of all capital) and gives enterprise value. Levered FCF pairs with the cost of equity and gives equity value directly. Mixing the two is a classic error.

**Why is working capital tied to incremental revenue?** A growing company ties up more cash in receivables and inventory as sales grow. Modelling dNWC as a share of the *change* in revenue means a company that stops growing stops investing in working capital, which is the right long-run behavior. The default percentage itself is measured as working capital over the revenue *level* (below): if that ratio holds, each new dollar of revenue needs that many cents.

### Terminal value: two methods, always both

```
Perpetuity growth:  TV = UFCF_N x (1 + g) / (WACC - g)        requires g < WACC
Exit multiple:      TV = EBITDA_N x EV/EBITDA multiple
```

For NVTK (g = 2.5%, exit multiple 20.6x):

| | Perpetuity growth | Exit multiple |
|---|---:|---:|
| Terminal value | 5,844.9 x 1.025 / (0.0961 - 0.025) = 84,234 | 8,195.7 x 20.6 = 168,831 |
| PV of TV (/ 1.0961^5) | 53,234 | 106,698 |
| Enterprise value | 18,981 + 53,234 = 72,215 | 125,679 |
| + net cash 7,224 → equity | 79,439 | 132,903 |
| ÷ 572.72 m shares → **value per share** | **$138.71** | **$232.06** |
| Cross-check | implies a 10.3x exit multiple | implies 5.9% perpetual growth |

**Why show both?** Each one checks the other. Here the perpetuity method at 2.5% growth implies selling the company at 10.3x EBITDA, while today's 20.6x multiple implies the company grows 5.9% a year forever, faster than the economy. The gap shows the market multiple is pricing in much more growth than the base case. That is the same message the reverse DCF gives, from a different direction.

**Why is terminal value 73.7% of EV?** That share is normal for a growing company. The page warns above 85%, because the result is then mostly a bet on WACC and g, and points to the sensitivity grids.

**Why must g be below WACC?** The Gordon formula is the sum of a growing geometric series, which converges only when growth is below the discount rate. At g ≥ WACC the value is infinite or negative, so the engine refuses it with a clear 422 error instead of returning nonsense. It also warns above 4% (long-run nominal GDP growth), because no company can outgrow the economy forever.

### Mid-year convention

Cash arrives through the year, not all on 31 December. The mid-year convention discounts year t's cash flow at t - 0.5 instead of t, which raises the value slightly.

The subtle part is the terminal value:

- **Perpetuity TV is discounted at N - 0.5.** The Gordon formula values a stream of cash flows that keep arriving mid-year (N + 0.5, N + 1.5, ...). Applied to that stream, the formula gives a value as of N - 0.5, one period before the first terminal cash flow.
- **Exit-multiple TV is discounted at N.** A multiple prices the business at a point in time, a sale at the end of year N, so it is discounted the full N years.

This is how Wall Street Prep, Breaking Into Wall Street and FE Training teach it. A minority of models discount the exit value at N - 0.5 too, so it is listed as a convention.

**This was a bug I found and fixed.** The engine used to discount the perpetuity TV at N even with the mid-year convention on. That understated NVTK by 3.1%: **$140.26 before, $144.63 after** (with today's defaults). Two tests prove it: `test_mid_year_perpetuity_value_is_discounted_from_n_minus_half` checks a hand-calculated example, and `test_terminal_methods_agree_when_the_multiple_is_the_implied_one` shows that with the exit multiple set to the one the perpetuity value implies, both methods give the same answer with or without the mid-year convention. That only holds if each terminal value is discounted from the right date.

### Default assumptions: derived, not typed in

Every default comes from the company's own statements, and its rationale is shown when you hover over the label:

| Input | Rule | NVTK |
|---|---|---|
| Revenue growth | 3-year average growth, clipped to [-5%, 35%], fading linearly to max(2 x g, min(start, 6%)) | 12.0% fading to 6.0% |
| EBIT margin | 3-year average; a loss-maker converges linearly to 10% | 31.0% |
| D&A, CapEx | 3-year average share of revenue | 4.0%, 3.5% |
| dNWC | Operating NWC (receivables + inventory - payables - accrued) / revenue, 3-year average, floored at 0% | 11.5% |
| Tax | 3-year effective rate, bounded to [10%, 30%] | 19.0% |
| Exit multiple | Current EV / latest reported EBITDA, bounded to [6x, 30x] | 112,776 / 5,484 = 20.6x |
| Terminal growth | 2.5%, a long-run nominal GDP-like rate | 2.5% |

**Why fade growth?** Competition and size pull high growth rates down over time. A linear fade toward a mature rate is simple, transparent and easy to override.

**Why measure working capital from the balance sheet?** I changed this default after testing live mode on real companies. The old rule took the median of the cash-flow statement's working-capital change over the change in revenue. In live mode that line is a residual (operating cash flow - net income - D&A - stock comp), so it also carries deferred taxes and one-off payments, and Apple came out at 22.8% although its payables exceed its receivables and inventory. Damodaran's advice is to model non-cash working capital as a percent of revenue rather than extrapolate volatile yearly changes, so the default now averages operating working capital over revenue for three years. Cash and debt stay out because they are valued through net debt.

**Why floor it at zero?** Negative working capital (Apple's is about -6% of revenue) means customers pay before suppliers are paid, so growth releases cash. Projecting that forever adds value that depends on the arrangement lasting, so the default follows Damodaran and uses 0%; the rationale says so, and an analyst who believes it will last can enter the negative number. On the demo data the change moves NVTK from $138.62 to $138.71 and brings the DCF within $0.02 of the three-statement model, which schedules working capital from the balance sheet too.

### Reverse DCF

**The question:** instead of "what is it worth?", ask "what does the current price assume?" For NVTK, the $209.53 price requires **21.9% constant annual revenue growth** for five years. The base case assumes a 9.0% compound rate (12% fading to 6%). Revenue would have to reach $41.0B in FY2030 instead of $23.4B, with margins, reinvestment rates, WACC and terminal assumptions held as entered.

**How it is solved:** value per share V(g) has no closed-form inverse, so the engine searches numerically:

1. Scan 91 evenly spaced growth rates from -30% to 60% and find the first pair where V(g) - price changes sign.
2. Bisect inside that bracket until the interval is narrower than 0.00001%. Bisection always converges once a sign change is bracketed.
3. Report the solution, the value at that growth rate (which must reproduce the price), and a flag if there was more than one sign change.

**Why not Newton's method?** Newton is faster but needs a derivative and can jump outside the valid region (g ≥ WACC breaks the terminal value). **Why scan first?** V(g) does not always rise with growth. When each extra dollar of revenue needs more CapEx and working capital than it earns, faster growth destroys value, and the curve can turn over. Scanning finds a genuine bracket, and the flag warns when there are several answers.

**When there is no answer**, the card says why: for example, "the model value runs from $X to $Y, always below the price", which means no growth rate in the range justifies the price with these margins.

**Tests:** `test_reverse_dcf_recovers_the_growth_behind_a_price` sets growth to a known constant, takes the resulting value as the "price", and checks that the solver recovers the original growth rate. Others cover a hand solution, a price no growth rate can reach, and a case where growth destroys value (the solver must return the lower root).

### Validation and warnings

The engine separates errors (refused with a 422 and a readable message) from warnings (valid arithmetic that deserves a second look):

- **Errors:** g ≥ WACC under the perpetuity method, non-positive shares or base revenue, mismatched year counts, tax outside [0%, 100%), margins outside (-100%, 100%), negative D&A or CapEx, a non-positive exit multiple.
- **Warnings:** a non-positive final-year FCF (the perpetuity TV would be negative), non-positive EBITDA under an exit multiple, TV above 85% of EV, g above 4%, an exit multiple implying more than 4% perpetual growth, and negative equity value ("a negative value per share is not a price target").

When an input is invalid, the page dims the last good result and says above it that "the outputs below are from the last valid inputs", so you never mistake an old number for the current one.

### Sensitivity and scenarios

- Two 5 x 5 grids: WACC ± 1 percentage point against terminal growth ± 1 pp, and against the exit multiple ± 2 turns.
- Bear/base/bull scenarios shift growth, margin, WACC, g and the multiple. NVTK gives $94.85 / $138.71 / $185.15, and the probability-weighted value is 0.25 x 94.85 + 0.5 x 138.71 + 0.25 x 185.15 = $139.35.
- **The bear margin cut scales with the margin.** The default shifts are -4 / +3 points of growth, -3 / +2 points of margin, +1 / -0.5 points of WACC, -0.5 / +0.5 points of g and -3 / +2 turns of multiple. Below a 15% operating margin the margin shifts shrink in proportion (x margin / 15%), so the bear case is always a 20% cut. I changed this after running Costco in live mode: a fixed -3 points took its 3.8% margin to 0.8%, six times its whole five-year range (3.3% to 3.9%), and valued the shares at -$35. Scaled, the bear margin is 3.0%, just below its five-year low, and the value is $175. On other real companies the bear margin lands near or a little below each one's five-year low: Walmart 3.4% (low 3.3%), Apple 29.2% (low 29.8%), J&J 23.4% (low 24.9%). Shifts you type are used as entered, and the card says when the defaults were scaled.

---

## The AI assistant's grounding check

**One sentence:** the assistant answers only from numbered sources built for the request, and a verifier then checks every number against the source cited next to it, in the right unit, at the precision shown, and for the right fiscal year.

### The problem

Language models produce fluent, confident numbers that may be wrong. In a research report, one invented margin is worse than no report. Prompting a model to "be accurate" does not solve that, but checking its output can.

### Retrieve, generate, verify

1. **Retrieve** (`ai/context.py`, `assistant.retrieve`): build a numbered list of sources for the request. For NVTK these are the profile [S1], income statement [S2], balance sheet [S3], cash flow [S4], ratios [S5], market data [S6], analyst calculations and screening rules [S7], the DCF output [S8] and comps [S9]. Each source carries its provider, kind (demo, live or model output), period and retrieval time.
2. **Generate** (`ai/assistant.py`):
   - **With an Anthropic API key:** Claude receives only those sources. The system prompt requires a citation in the same sentence as every number, explicit units (% for ratios, pp for changes in a percentage, x for multiples, $M or $B for amounts), separate Facts / Analysis / Assumptions sections, model outputs labelled as estimates, and no recommendations.
   - **Without a key:** a deterministic rule-based analyst writes the same structure from templates. The public demo uses this.
3. **Verify** (`ai/grounding.py`): check every number, then show the result at the top of the answer ("118 of 118 numbers matched their cited source") with a list of where each number was found.

### How the check works

1. **Split the answer into claims:** sentences, bullets and table rows. A table row also counts the citations in the table's caption and its other rows, because tables are usually cited once.
2. **Parse each number with its unit:** `%`, `pp`, `bps`, `x`, `$B`/`bn`/`billion`, `$M`/`million`, `$` alone, or none. Dates are masked first, so "2026-12-18" is not read as three numbers. Unitless years and small counts ("5 years", "1.") are skipped, and so are registry codes such as "SIC 3571".
3. **Convert to the sources' units.** Sources store ratios as decimals and amounts in USD millions, so "12.3%" becomes 0.123 and "$1.2B" becomes 1,200.
4. **Set the tolerance from the precision written:** half a unit of the last digit. "12.3%" accepts 12.25% to 12.35%; "$15.2B" accepts 15,150 to 15,250. That is exactly the range of true values that round to what was written.
5. **Match only within the cited sources.** If the number is found only in a different source, the status is *Wrong source*. If the claim cites nothing, it is *No citation*. If it is found nowhere, it is *Not in source*. When the same digits appear in the cited source with a different unit, the message says so ("check the unit").
6. **Check the period.** When a number is tied to a fiscal year ("$9.3B in FY2021"), the matching value must belong to that year, or the status is *Wrong year*.
7. **Screen qualitative claims.** Sentences about guidance, management commentary, consensus, news or deals are flagged, because the retrieved data cannot contain them. Negated sentences ("guidance is not available") are not flagged.

### Design decisions and tradeoffs

- **Precision as the tolerance.** The old check accepted any value within ±1.5% of any number in any source, at six different scalings. With hundreds of numbers in the sources, almost any invented number matched something. A fixed percentage tolerance is also wrong at both ends: too loose for "79.6%" and too tight for "roughly $15 billion". *Tradeoff:* a heavily rounded claim is only checked coarsely, which is the honest reading of what was written.
- **Citation scoping.** Matching against the cited source, not every source, is what catches misleading citations. It is also stricter on the writer, so the prompt and the rule-based analyst had to put citations in the same sentence as their numbers. The first run of the new check flagged about 500 numbers in genuine analyst output. Some were gaps in the parser (dates read as numbers), which I fixed in the check; the rest were real citation and unit errors in the analyst, which I fixed in the analyst. One example: a 3-year margin change was printed as "-2.0%" when it was a change of 2.0 percentage points, so it now prints "pp".
- **The writer's own arithmetic is a source.** The rule-based analyst calculates things (free cash flow margin, a premium to peers) that no data source holds. Rather than loosen the check, those calculations and the screening thresholds are published as their own cited source. The thresholds are judgment calls, so a reader can see and dispute them.
- **Signs are compared as absolute values.** Responses legitimately write outflows as positive amounts ("capital expenditures of $533M" for a -533 cash-flow line). *Tradeoff:* a sign flip is not caught. This is a known limitation, and the evaluation measures it.
- **The qualitative screen is a keyword list,** not language understanding, and the UI says so. It catches the common hallucination types (guidance, management said, consensus, announced) cheaply and predictably.
- **Provenance display.** When a number matches several values, the UI shows the most plausible one: the stated year first, then the field whose name fits the words just before the number, then the latest year. This only affects what is displayed, never whether a number passes.

### How I evaluated it

A check that is never tested against wrong answers proves nothing, so I used mutation testing (`ai/evaluation.py`, results in `docs/grounding-evaluation.md`):

1. Take the genuine responses: 13 demo companies x 7 tasks = 91 responses.
2. Introduce one controlled error at a time: change a number, swap a unit, change a fiscal year, point a citation at the wrong source, insert an invented number, insert an unsupported qualitative sentence, or flip a sign.
3. An oracle confirms each mutation really is wrong (for example, that the new number is not coincidentally present somewhere), so false positives cannot inflate the score.
4. Count how often the old and new checks raise a flag (catch rate, and false acceptance = 1 - catch rate), and how often they flag correct content (false rejection).

| Error introduced | Cases | Old check | New check |
|---|---:|---:|---:|
| Wrong number | 273 | 18.3% | 100% |
| Wrong unit | 273 | 0% | 100% |
| Wrong period | 117 | 0% | 100% |
| Misleading citation | 213 | 0% | 100% |
| Invented number with a citation | 257 | 20.6% | 100% |
| Unsupported qualitative claim | 273 | 0% | 67% |
| Sign flipped | 273 | 0% | 0% (known limitation) |

False rejection: 0 of 3,373 correct numbers in the rule-based output, and 0 of 429 in LLM-style rewrites of the same content. Correct numbers that the writer calculated without publishing the calculation are flagged 92% of the time by design, because no source holds them.

**Caveats I would raise myself:**
- The genuine responses come from the rule-based analyst, whose phrasing is regular. I wrote the LLM-style set myself, so it shows the check handles those phrasings, not every phrasing a model will produce. Running it over real model output is the next validation.
- The oracle drops a mutation that happens to equal another real value, so the hardest case (a wrong number that coincides with a different true number) is under-represented. Three of the calculated numbers pass for exactly that reason.
- The 67% on qualitative claims is deliberate: a third of the test sentences have no trigger word, to show the blind spot.

---

## FP&A variance and forecasting

**One sentence:** compare actual results with the budget line by line, explain the gap in terms of operating profit, split the biggest drivers into volume and rate, and forecast the rest of the year with methods that are scored on how well they would have predicted the recent past.

The demo company is Lumen Ridge Software, a fictional B2B software company (amounts in $000, actuals through November 2026).

### Variance and sign

```
Variance      = actual - budget
Profit impact = variance (revenue lines)   or   -variance (cost lines)
Favorable     = profit impact > 0
```

Revenue above budget is good; cost above budget is bad. Using "profit impact" puts every line on one scale: how much it moved operating profit. Year to date, Lumen Ridge's operating profit is **2,086 against a budget of 2,615**, an unfavorable variance of 529. Revenue was only 24 below budget, so the miss is mostly on costs.

### Materiality: a two-part test

A variance is *material* when it is **at least 5% of the line's budget and at least 0.5% of budgeted revenue** for the period (year to date: 0.5% x 43,724 = 219).

**Why two parts?** A percentage alone flags tiny lines (a 50% overrun on a 2-dollar line). An absolute threshold alone ignores small but badly missed lines. Requiring both keeps the flags to what a CFO would ask about. Year to date, hosting (+687, +12.2%) and professional services revenue (-227, -6.3%) are flagged. Subscription revenue (+203, +0.5%) is not.

### The waterfall ties

Budget operating profit plus every line's profit impact equals actual operating profit, exactly: 2,615 - 227 + 203 - 687 + 123 - 128 - 94 - 109 + 417 - 26 = 2,086 (rounded). The engine checks this every time (`ties: true`), so the chart can never show a bridge that doesn't add up. Hosting & infrastructure (-687) is the largest single driver; R&D spending below budget (+417) offsets part of it.

### Volume and rate

A variance in a line that is quantity x price can be split into how much came from the quantity (volume) and how much from the price (rate):

```
Volume effect = (actual quantity - budget quantity) x budget rate
Rate effect   = (actual rate - budget rate) x actual quantity
Volume + rate = actual - budget                       (exactly)
```

**Subscription revenue** = customer-months x revenue per customer-month (ARPU):

| | Actual | Budget |
|---|---:|---:|
| Customer-months (Jan-Nov) | 14,569 | 14,850.5 |
| ARPU ($000 per customer-month) | 2.7693 | 2.7032 |
| Subscription revenue | 40,346 | 40,143 |

- Volume: (14,569 - 14,850.5) x 2.7032 = **-761**: fewer customers than planned.
- Rate: (2.7693 - 2.7032) x 14,569 = **+964**: each customer paid more.
- Total: -761 + 964 = **+203**, the variance.

The headline "+203, on budget" hides two large offsetting stories: customer acquisition is behind plan, and pricing or expansion is making up for it. That is the point of the split.

**Personnel cost** = FTE-months x cost per FTE-month, per department. Year to date, 1,795 FTE-months against 1,842 budgeted:

- Volume: **-753** (fewer people than planned, which is favorable for a cost)
- Rate: **+597** (each person cost more than planned, which is unfavorable)
- Total: **-156**, the variance

**Design decisions:**

- **Where the joint term goes.** (Change in quantity) x (change in rate) belongs to neither effect. Some analysts show it as a third line; here it sits inside the rate effect, because the rate is applied to the actual quantity. For subscription revenue the joint term is -281.5 x 0.0662 = -18.6, so a three-way split would show volume -761, rate +983, joint -19. The convention is stated on the card.
- **Average customers, not month-end customers.** A customer who joins on the 30th did not pay for the whole month. ARPU uses (opening + closing customers) / 2 each month, which matches how recurring revenue is actually earned.
- **Personnel by department, then summed.** If you split the blended company total instead, moving a head from a cheap team (Customer Success, about $10k per month) to an expensive one (R&D, about $16k per month) looks like a rate increase even if no one got a raise. Computing each department separately and adding them avoids that. The card shows the difference as the **mix effect**: department volume (-753) minus blended volume (-647) = **-106**. In other words, the heads that were not hired were disproportionately expensive R&D roles. Both views reconcile to the same total.
- **Only where the drivers exist.** The split runs for subscription revenue (needs a Customers KPI) and personnel cost (needs headcount). Other lines have no meaningful quantity, so they are not forced into the format.

### Rolling forecast and back-testing

Four methods forecast each line for the remaining months:

| Method | Rule |
|---|---|
| Run-rate | Average of the last N closed months, held flat |
| Trend | Least-squares line through the last N months (at least 6), extended and floored at zero |
| Budget x attainment | Each remaining month's budget x the line's year-to-date actual / budget ratio |
| Budget | The remaining budget unchanged |

Full-year outlook = year-to-date actual + forecast for the remaining months.

**How do you choose?** The accuracy table re-runs every method as if it were three months ago, forecasts September to November, and compares with what actually happened:

| Method | Revenue MAPE | Operating profit error, % of revenue | Full-year operating profit outlook |
|---|---:|---:|---:|
| Run-rate | 8.0% | 3.6% | 2,373 |
| Trend | 3.3% | 2.5% | 2,472 |
| Budget x attainment | 1.6% | 1.7% | 2,479 |
| Budget | 1.2% | 1.6% | 2,533 |

The full-year budget is 3,061. Run-rate does worst because the business is growing: averaging the last three months lags a rising line. Budget-based methods win here because this budget was built with a realistic monthly shape. On a company with a poor budget, the ranking would differ, which is why the app measures it rather than assuming it.

**Edge case:** MAPE divides by actual revenue. If any test month has zero revenue, MAPE is undefined, so the engine returns no value (shown as blank) instead of infinity or a crash. This was one of the bugs I fixed.

### Driver-based plan

The plan for the next 12 months is built from operating drivers instead of last year's numbers:

```
Customers_t = Customers_{t-1} x (1 - churn) + new customers
Recurring revenue_t = average customers x ARPU_t,   ARPU_t = ARPU x (1 + annual ARPU growth)^(t/12)
Headcount_t = Headcount_{t-1} x (1 - annual attrition / 12) + hires
Personnel cost_t = average headcount x annual cost per FTE / 12
```

The defaults come from recent closed months (1,467 customers, 48 new a month, 1.5% monthly churn). The 12% attrition is an assumption and is labelled as one. Base, upside and downside scenarios scale new customers, churn, ARPU growth and hiring:

| | Downside | Base | Upside |
|---|---:|---:|---:|
| Revenue | 56,501 | 61,756 | 66,184 |
| Operating profit | 4,133 | 7,264 | 10,260 |
| Exit ARR | 53,645 | 62,819 | 70,709 |

---

## Conventions that differ between analysts

None of these are errors. An interviewer may prefer the other choice, so know both and why this app picked one.

| Topic | CapitalLens | Alternative | Why this choice |
|---|---|---|---|
| Mid-year, perpetuity TV | Discounted at N - 0.5 | At N | Matches the timing of the cash-flow stream the formula values |
| Mid-year, exit TV | Discounted at N | At N - 0.5 | A sale happens at a point in time, the end of year N |
| Scenario margin shifts | -3 / +2 points, scaled by margin / 15% below a 15% margin | Fixed points for every company, or relative (%) shifts | A fixed cut means very different things at 3% and 30% margins |
| Working-capital default | Operating NWC / revenue (3-year average), floored at 0% | Each item in days; keep a negative ratio | Stable, observable, and does not bank cash from negative working capital forever |
| Tax rate | 3-year effective, bounded to [10%, 30%] | Statutory marginal (about 21% federal plus state) | Reflects what the company actually pays; the WACC note shows the alternative |
| Debt in WACC | Book value | Market value | Most debt does not trade; close to market when rates are stable |
| Beta | 2-year daily OLS, Blume-adjusted | Raw, weekly or monthly, or an industry (bottom-up) beta | Standard, reproducible from the price data |
| Stock-based compensation | A real cost, left in EBIT | Added back, with dilution in the share count | SBC is a cost to shareholders; adding it back without dilution overstates value |
| Exit multiple default | Current EV / latest EBITDA | Peer median, or a long-run sector multiple | Uses observable data only; the cross-check shows what it implies |
| Net debt | Total debt - cash | Also subtract investments; add leases, minorities, pensions | The template does not model leases, minorities or pensions |
| Volume/rate joint term | Inside rate | Separate, or inside volume | Two lines that sum exactly are easier to read; the card states the convention |
| ARPU | Per customer-month, average customers | Per period-end customer | Matches how recurring revenue is earned |
| Personnel split | By department, then summed, with mix shown | Blended company total | Avoids reporting a team-mix shift as a pay change |
| Materiality | 5% of budget and 0.5% of revenue | A single % or absolute threshold | Avoids flagging tiny lines or ignoring badly missed small ones |

---

## Calculation errors found and fixed

Each fix has a regression test that fails on the old code.

| Area | Error | Effect | Fix |
|---|---|---|---|
| DCF | With the mid-year convention, the perpetuity TV was discounted N years, not N - 0.5 | NVTK understated by 3.1% ($140.26 vs $144.63 with today's defaults) | Discount at N - 0.5 for the perpetuity method only; the Excel export follows |
| DCF | The default exit multiple was labelled "current trading EV/EBITDA" but divided by last year's revenue x the projected final-year margin | For a loss-maker, a 10% margin it has never earned; the label did not match the number | Operating income + D&A from the latest filing |
| DCF | The working-capital default came from the cash-flow statement's working-capital line, which in live mode is a residual carrying deferred taxes and one-off items | Apple's default was 22.8% of new revenue although its working capital is negative | Operating NWC / revenue from the balance sheet, 3-year average, floored at 0% (AAPL 0%, NVTK 11.7% → 11.5%) |
| DCF scenarios | The default bear case cut every company's margin by 3 points | A thin-margin company's bear case went below zero (Costco: 3.8% to 0.8%, -$35 a share) | Margin shifts scale with the margin below 15%; Costco's bear case is now $175 |
| AI grounding | On live data, the industry code in "SIC 3571: Electronic Computers" was checked as a figure | A false "Not in source" on every real company's report | SIC, NAICS and CIK codes are masked like dates |
| DCF | Working-capital default for filers with fewer than three years of history | A negative index wrapped around and compared the last year with the first; a missing revenue year crashed | Starts at the second year and skips missing values |
| AI analyst | A 3-year operating-margin change was printed in % | A 2.0 pp change read as a 2.0% change | Printed in pp |
| AI grounding | The check accepted about 80% of invented numbers | False reassurance in the UI | Rebuilt as described above |
| FP&A | MAPE divided by zero when a test month had zero revenue | Infinite or crashing accuracy table | Returns n/a |
| Portfolio | A purchase made on a dividend's ex-date received the dividend | Overstated income | A buyer on the ex-date does not receive it |
| M&A | Intangible amortization and financing fees assumed whole-year lives | Wrong EPS for fractional lives | Straight-line over a fractional life |
| Comps | A negative implied equity value, or zero shares, produced a price | A meaningless negative price | Returns NM |
| Alerts | The distance to a percentage alert was undefined whenever the metric was exactly 0% | An upside alert on a stock at 0.0% DCF upside showed no distance | Percentage metrics use an absolute gap, so zero is valid |

---

## Limitations

- **DCF:** a constant WACC across the projection; book debt; no separate leases, minority interests or pensions; five years by default (up to ten); the reverse DCF solves for one variable and holds everything else fixed.
- **Grounding:** it checks numbers, units, periods and citations, not reasoning. A correctly cited number used in a wrong argument passes. Sign errors pass. Qualitative claims are caught only by keyword. It was evaluated on rule-based output and hand-written LLM-style text, not on a large sample of real model answers.
- **FP&A:** one budget year and one currency; forecasts beyond the budget year repeat that year's monthly plan; volume/rate covers only subscription revenue and personnel cost.
- **Data:** the demo companies are synthetic. Live fundamentals depend on inconsistent XBRL tagging, and banks and insurers do not fit the industrial template.
- **Deployment:** the free Render plan sleeps after 15 idle minutes, and the first visit after that takes a minute or two.

---

## Questions to practise

Answer each out loud in under a minute.

1. Walk me through a DCF. *(Revenue drivers → EBIT → NOPAT → UFCF → discount at WACC → TV → EV → equity → per share.)*
2. Why unlevered free cash flow with WACC, and not levered with WACC?
3. Where does beta come from, and what does the Blume adjustment do?
4. Why does the mid-year convention treat the two terminal values differently?
5. Your terminal value is 74% of EV. Is that a problem?
6. The perpetuity method gives $139 and the exit multiple gives $232. Which do you trust, and what does the gap tell you?
7. What is a reverse DCF, and why bisection instead of Newton's method?
8. Can faster growth ever lower the value? *(Yes, when incremental reinvestment exceeds incremental NOPAT.)*
9. How do you stop an LLM from inventing numbers? Why is prompting not enough?
10. Why set the tolerance from the displayed precision instead of using a fixed percentage?
11. How did you measure the grounding check, and what are its blind spots?
12. Subscription revenue is $203k over budget. Is that good news? *(Volume -761, rate +964: acquisition is behind plan.)*
13. Where does the joint volume x rate term go, and does it matter?
14. What is the mix effect in personnel cost?
15. How do you choose a forecasting method? Why did run-rate do worst here?
16. Tell me about a bug you found in your own financial code. *(The mid-year terminal value: what it was, how you proved it, the 3.1% impact.)*
17. Why did the working-capital default change after you tried real data, and why floor it at zero?
18. Your bear case cuts margin by 3 points. What does that mean for a retailer at 4%, and how did you fix it?
