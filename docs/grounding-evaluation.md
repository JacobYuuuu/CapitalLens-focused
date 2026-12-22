# Grounding check evaluation

This measures how well the research assistant's grounding check (`backend/app/ai/grounding.py`) catches
errors, and how often it wrongly flags correct content. The method is in the docstring of
`backend/app/ai/evaluation.py`. In short: take the assistant's genuine responses for 13 demo
companies and all 7 tasks, introduce one controlled error at a time, and count how often each check
raises a new flag. An oracle confirms that every mutation is really wrong before it is counted.

Regenerate with `cd backend && python -m app.ai.evaluation --write ../docs/grounding-evaluation.md`
(seed 7, up to 3 mutations of each kind per response).

## Errors caught (false acceptance)

| Error introduced | Cases | Old check caught | New check caught | New check false acceptance |
|---|---:|---:|---:|---:|
| Wrong number (value changed by 3% to 100%) | 273 | 18.3% | 100.0% | 0.0% |
| Wrong unit (% and x, $B and $M swapped) | 273 | 0.0% | 100.0% | 0.0% |
| Wrong period (fiscal year changed) | 117 | 0.0% | 100.0% | 0.0% |
| Misleading citation (cited source does not hold the number) | 213 | 0.0% | 100.0% | 0.0% |
| Unsupported numeric claim (invented figure with a citation) | 257 | 20.6% | 100.0% | 0.0% |
| Unsupported qualitative claim (no number) | 273 | 0.0% | 67.0% | 33.0% |
| Sign flipped (known limitation) | 273 | 0.0% | 0.0% | 100.0% |

| Correct content | Responses | Numbers checked | Old check flags | New check flags | New check false rejection |
|---|---:|---:|---:|---:|---:|
| Rule-based analyst output (all tasks) | 91 | 3373 | 6 | 0 | 0.0% |
| LLM-style phrasing of the same data | 13 | 429 | 4 | 0 | 0.0% |
| Correct numbers the writer calculated (flagged by design) | 39 | 39 | 3 | 36 | 92.3% |

Examples the new check missed:

- Unsupported qualitative claim (no number): NVTK ratios: Demand from enterprise customers is accelerating [S2].; NVTK ratios: Its new product line is gaining traction with mid-sized businesses.; NVTK trends: Demand from enterprise customers is accelerating [S2].
- Sign flipped (known limitation): NVTK summary: 32.0% -> negative; NVTK summary: 28.0% -> negative; NVTK summary: 31.1% -> negative

## Reading the results

- **Numbers, units, periods and citations** are what the check was built for, and where it improves most on
  the old matcher, which accepted anything within 1.5% of any value in any source at six scalings.
- **Unsupported qualitative claims** are caught only when they contain a trigger phrase (guidance,
  management said, consensus, announced, news and similar). About a third of the test sentences are
  written without one on purpose, to show the blind spot. This is a keyword screen, not language
  understanding, and the UI calls it that.
- **Sign flips** pass by design. Responses legitimately write outflows as positive amounts ("capital
  expenditures of $1.2B" for a -1,200 line), so values are compared on their absolute size. Catching
  sign errors would need the check to know which line items are outflows.
- **Correct numbers the writer calculated** (net debt, a revenue multiple) are flagged because no source
  holds them. The rule-based analyst avoids this by publishing its calculations as a cited source. For the
  LLM, the prompt asks it to show inputs, but the check still flags the result: a reader should confirm
  the arithmetic, and the flag says the number was not found rather than that it is wrong.
- Three of the calculated numbers pass because they happen to equal some other value in a cited source
  within display precision. Coincidental matches like that are the check's residual false acceptance.
- Precision sets the tolerance, so a heavily rounded number ("roughly $15 billion") is accepted across a
  wide band (14.5 to 15.5). That is the right reading of what was written, but it means coarse claims are
  only checked coarsely.

## Caveats

- The genuine responses come from the rule-based analyst, whose phrasing is regular. The LLM-style set
  was written by the same author as the check, so it shows that the check handles those phrasings, not
  that it handles every phrasing a model will produce. The public demo does not call the LLM, so a run
  over real model output (with `ANTHROPIC_API_KEY` set) is the natural next validation.
- The oracle drops any mutation whose new value equals some value in any source. That guarantees every
  counted case is really wrong, but it also removes the hardest case: a wrong number that coincides with a
  different real number. The coincidental matches in the calculated-number row show that case exists.
- Each mutated response contains exactly one error. Responses with several errors are easier to flag,
  not harder, because any one flag marks the response.
