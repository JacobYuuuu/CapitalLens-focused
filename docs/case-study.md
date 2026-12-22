# Case study: Novatek Software (NVTK)

> **Fictional company.** Novatek Software and every number below are synthetic demo data (as of 2026-12-18). This is a worked example of the method, not investment advice.

**The question:** NVTK trades at **$209.53**. What is the business worth, what does the price assume, and how would you put that in front of a portfolio manager?

The study follows the order an analyst would work in, and each step names the page in CapitalLens that produces it. Every figure can be reproduced by running the app locally. A [summary](#summary) sits at the end.

---

## 1. Company research

*Pages: Company Research → NVTK, then the AI Analyst.*

Novatek sells enterprise workflow and IT service-management software on multi-year subscriptions. Its peers in the demo universe are ACLD, QNTV and HLXS.

**Five years of reported results** (USD millions, fiscal years ending December):

| | FY2021 | FY2022 | FY2023 | FY2024 | FY2025 |
|---|---:|---:|---:|---:|---:|
| Revenue | 9,348 | 10,844 | 12,145 | 13,724 | 15,233 |
| Revenue growth | | 16% | 12% | 13% | 11% |
| Gross margin | 78.0% | 78.4% | 78.8% | 79.2% | 79.6% |
| Operating margin | 28% | 29% | 30% | 31% | 32% |
| Net income | 1,971 | 2,422 | 2,854 | 3,382 | 3,923 |
| Diluted EPS | $3.25 | $4.04 | $4.81 | $5.80 | $6.80 |
| Operating cash flow | 2,775 | 3,332 | 3,916 | 4,569 | 5,269 |
| Capital expenditures | 327 | 380 | 425 | 480 | 533 |
| Share repurchases | 985 | 1,211 | 1,427 | 1,691 | 1,962 |

**What the history says:**

- **Growth is solid but slowing.** Revenue grew at a 13.0% compound rate over four years, but the annual rate has drifted from 16% to 11%.
- **Margins are expanding steadily**, by about a point a year on operating margin, which is typical of software at scale: gross margin is near 80% and operating costs grow more slowly than revenue.
- **Cash generation is strong and capital-light.** Free cash flow was $4.7B in FY2025 (31% of revenue), and capex is only 3.5% of revenue.
- **The balance sheet is cash-rich.** NVTK holds $13.2B of cash against $6.0B of debt, so it has $7.2B of net cash. Debt-to-equity fell from 1.88x to 0.48x and interest coverage is 20x.
- **Returns need care.** ROE fell from 62% to 35%, but not because the business got worse: equity grew as cash piled up. ROIC, which strips cash out of invested capital, rose to 74%.
- **Capital returns** are entirely buybacks ($2.0B in FY2025, no dividend).

On the market side, NVTK trades at 30.8x earnings, 20.6x EV/EBITDA and 7.4x EV/revenue, with a 3.9% free cash flow yield.

---

## 2. Valuation

*Pages: DCF Valuation, then Comparables.*

### Cost of capital

| Component | Value |
|---|---|
| Cost of equity | 4.20% + 1.042 beta x 5.50% ERP = 9.93% |
| After-tax cost of debt | 4.00% x (1 - 19%) = 3.24% |
| Weights (market equity, book debt) | 95.2% / 4.8% |
| **WACC** | **9.61%** |

The beta comes from two years of daily returns (raw 1.063, R² 0.26), Blume-adjusted to 1.042.

### Base-case DCF

Every default is derived from NVTK's statements: growth starts at its 3-year average of 12% and fades to 6%, the operating margin is held at its 3-year average of 31%, D&A is 4.0% and capex 3.5% of revenue, working capital absorbs 11.5% of each new dollar of revenue (its average share of revenue on the balance sheet), and tax is the 19% effective rate. The year-by-year build is in the [walkthrough](walkthrough.md#the-free-cash-flow-build-financedcfpy).

| Step | USD millions |
|---|---:|
| Sum of PV of free cash flow, FY2026-FY2030 | 18,981 |
| PV of terminal value (2.5% perpetual growth) | 53,234 |
| Enterprise value | 72,215 |
| + Net cash | 7,224 |
| Equity value | 79,439 |
| ÷ 572.72 m diluted shares | **$138.71 per share** |
| vs price $209.53 | **-33.8%** |

Terminal value is 73.7% of enterprise value, which is normal for a company still growing near 10%.

### Testing the base case

| Check | Result | What it means |
|---|---|---|
| Mid-year convention | $144.63 | Cash arrives through the year; worth about 4% more, still far below the price |
| Exit-multiple method at today's 20.6x | $232.06 | Close to the price, but the cross-check says 20.6x implies 5.9% growth forever |
| Perpetuity method's implied exit multiple | 10.3x | What the base case would sell for at the end of FY2030 |
| Sensitivity: WACC 8.6% to 10.6%, g 1.5% to 3.5% | $113 to $183 | Not one of the 25 cells reaches the price |
| Bear / base / bull | $94.85 / $138.71 / $185.15 | Even the bull case (growth +3 pp, margin +2 pp, WACC -0.5 pp) is 12% below the price |
| Probability-weighted (25/50/25) | $139.35 | |

The two terminal methods disagree by almost $100 a share, and that gap is the most useful finding so far. Valuing NVTK at today's multiple in five years means assuming the market will still pay 20.6x EBITDA once growth has slowed to 6%. The perpetuity method says a business growing 2.5% forever at a 9.6% cost of capital is worth about 10x EBITDA.

### Reverse DCF: what the price assumes

Instead of asking what NVTK is worth, ask what the $209.53 price requires. With margins, reinvestment rates, WACC and terminal assumptions held at the base case:

- **Implied growth: 21.9% a year for five years**, against 9.0% compounded in the base case.
- FY2030 revenue would need to be **$41.0B instead of $23.4B**.
- For context, NVTK has not grown faster than 16% in any of the last four years, and the trend is down.

So the price is not consistent with the company's own history unless something else changes: much higher margins, a lower cost of capital, or a re-acceleration that the reported numbers do not yet show.

### Comparable companies

| Multiple | Peer median | NVTK | Implied price | Note |
|---|---:|---:|---:|---|
| P/E | 38.8x | 30.8x | $266.09 | QNTV excluded (596x P/E is not meaningful) |
| EV/EBITDA | 21.2x | 20.6x | $215.14 | QNTV excluded |
| EV/Revenue | 6.5x | 7.4x | $184.84 | |
| P/S | 7.0x | 7.9x | $185.69 | |
| P/B | 8.6x | 9.5x | $188.75 | |
| **Blended (median of the five)** | | | **$188.75** | **-9.9% vs price** |

The EV/EBITDA arithmetic, as the page shows it: (21.15x x 5,484.0 + 7,224.2 net cash) / 572.72 shares = $215.14.

**Reading the two methods together:** on multiples, NVTK is priced roughly in line with its peers (cheaper on earnings, slightly more expensive on revenue and book value). The DCF says the whole peer group is priced for growth well above what NVTK has been delivering. Comps tell you whether a stock is cheap *relative to its peers*. A DCF tells you whether the peers themselves are priced sensibly. Here the two answer different questions and do not contradict each other.

---

## 3. Financial forecasting

*Page: Three-Statement Model → NVTK.*

The DCF projects free cash flow directly. The three-statement model builds the full income statement, balance sheet and cash flow statement from the same operating assumptions, so you can check that the forecast is internally consistent and see what it does to cash, share count and EPS.

| | FY2026 | FY2027 | FY2028 | FY2029 | FY2030 |
|---|---:|---:|---:|---:|---:|
| Revenue | 17,061 | 18,853 | 20,550 | 22,091 | 23,416 |
| Net income | 4,301 | 4,797 | 5,274 | 5,718 | 6,112 |
| Diluted EPS | $7.58 | $8.62 | $9.68 | $10.76 | $11.81 |
| Cash (year end) | 16,279 | 19,697 | 23,476 | 27,594 | 32,020 |

**What it shows:**

- **It balances.** Assets equal liabilities plus equity in every year (largest error 0.00000000001), and the cash flow statement reconciles to the change in cash. Interest is charged on average balances, so interest and cash depend on each other; the model solves this by iteration and converges in 7 passes each year. No revolver draw is needed.
- **Buybacks shrink the share count** from 572.7 m to 510.2 m, which is why EPS grows faster (12% a year) than net income (9% a year).
- **Cash keeps piling up** to $32B by FY2030, because free cash flow exceeds the buybacks. That supports the earlier point about ROE: returns on equity will keep falling mechanically unless the cash is returned or invested.
- **It agrees with the DCF.** Sending the model's cash flows to the DCF page gives **$138.73**, against $138.71 from the DCF's own defaults. The $0.02 difference comes from working capital: the three-statement model schedules it in days of receivables and payables, while the DCF applies one average percentage to incremental revenue. Both are measured from the balance sheet, so the year-by-year free cash flows differ by at most 0.03%.

---

## 4. AI research report

*Page: AI Analyst → Equity research report.*

The assistant writes a full research report from the retrieved data alone. The public demo uses the rule-based analyst, so no API key is needed. The report opens:

> Novatek Software is an application software company in the Information Technology sector [S1]. The base-case DCF implies $138.71 per share (-33.8% vs the current price) [S8], and peer multiples imply $188.75 [S9].

Every figure carries a citation, and the grounding check reports **118 of 118 numbers matched their cited source**. Under *Show where each number was found*, each number is listed with the exact field it matched: $138.71 is `S8 · value_per_share`, $15.2B is `S2 · revenue[2025]`, 79.6% is `S5 · gross_margin[2025]`, and so on.

**What the check would catch.** These are real examples from the [evaluation](grounding-evaluation.md):

- Change "revenue of $15.2B in FY2025" to $15.9B → *Not in source*.
- Write "32.0x" where the source has a 32.0% margin → *Not in source*, with a hint that the same digits appear as a percentage.
- Change "FY2025" to "FY2024" next to $15.2B → *Wrong year*.
- Cite the balance sheet [S3] for a revenue figure → *Wrong source*.
- Add "management expects growth to accelerate" → flagged as an unsupported claim, because no retrieved source can contain management commentary.

What it would *not* catch: "-32.0%" in place of "32.0%" (signs are not compared), and a qualitative claim without a trigger word. Both limits are documented.

---

## 5. Report generation

*Page: Reports → NVTK → PDF and Excel.*

**The PDF** (6 pages) is what you would hand to a portfolio manager:

1. Executive summary: price, market value, key multiples and returns, and the demo-data notice.
2. Financial statements and ratios, FY2021-FY2025.
3. The DCF: projection, bridge to value per share, and the sensitivity grid.
4. Bull, base and bear scenarios.
5. Comparable companies with implied prices and a football-field chart, then the key risks from the screens.
6. Every DCF and WACC assumption with its rationale, and the numbered sources with their periods and retrieval times.

A test reads the value per share out of the generated PDF and checks it against the engine.

**The Excel workbook** has nine sheets (Summary, Income Statement, Balance Sheet, Cash Flow, Ratios, DCF, Sensitivity, Comps, Sources). The DCF sheet is built from live formulas, with inputs in blue and formulas in black. For example:

```
Terminal value - perpetuity growth  =G32*(1+$B$10)/($B$9-$B$10)
PV of terminal value                =B42/(1+$B$9)^(5-IF(AND($B$16=1,$B$15="perpetuity"),0.5,0))
Intrinsic value per share           =B46/$B$13
```

Change WACC in cell B9 and the whole valuation recalculates in Excel. A test recalculates the workbook with a formula engine and checks that it reproduces the Python result, including with the mid-year convention on.

---

## Summary

| Lens | Value per share | vs $209.53 |
|---|---:|---:|
| DCF, base case | $138.71 | -33.8% |
| DCF, probability-weighted scenarios | $139.35 | -33.5% |
| DCF, exit multiple at today's 20.6x | $232.06 | +10.8% |
| Comparables, blended | $188.75 | -9.9% |
| **Reverse DCF** | **21.9% growth required** | vs 9.0% in the base case and 11% last year |

**The one-paragraph pitch:** NVTK is a high-quality, cash-rich software business with expanding margins and slowing growth. At $209.53, the market is pricing it in line with peers, but in absolute terms the price needs roughly 22% annual revenue growth for five years, twice the base case and above anything NVTK has reported recently. The exit-multiple method only supports the price by assuming today's multiple survives into a slower-growth future. The key question for the bull case is what would make growth re-accelerate, and the reported data does not answer it. That is where primary research would start.

**Internal planning:** the other half of a finance role, budgeting and variance analysis, needs internal monthly data that a listed company does not publish. The FP&A workspace demonstrates it on a separate fictional company, Lumen Ridge Software; the [walkthrough](walkthrough.md#fpa-variance-and-forecasting) works through its numbers.
