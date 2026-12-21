"""Earnings center checks with hand-computed examples."""
import datetime as dt

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.data.earnings_data import fiscal_label, fiscal_year_end_month, quarters_from_facts
from app.finance import earnings as er
from app.main import app


def test_fiscal_labels_for_52_53_week_and_offset_years():
    # Apple: fiscal year ends late September
    assert fiscal_label(dt.date(2024, 12, 28), 9) == (2025, 1)
    assert fiscal_label(dt.date(2025, 3, 29), 9) == (2025, 2)
    assert fiscal_label(dt.date(2025, 9, 27), 9) == (2025, 4)
    # J&J: a 52/53-week year that can end on 1 January
    assert fiscal_label(dt.date(2023, 1, 1), 12) == (2022, 4)
    assert fiscal_label(dt.date(2023, 4, 2), 12) == (2023, 1)
    # Microsoft: June year end
    assert fiscal_label(dt.date(2025, 9, 30), 6) == (2026, 1)
    assert [fiscal_year_end_month(x) for x in ("0101", "1231", "0925", "0628", None)] == [12, 12, 9, 6, 12]


def _fact(start, end, val, form, filed, accn="0000000000-25-000001"):
    return {"start": start, "end": end, "val": val, "form": form, "filed": filed, "accn": accn, "fp": "Q1", "fy": 2025}


def test_quarters_from_facts_derives_q4_and_uses_first_filing():
    rev = [
        _fact("2025-01-01", "2025-03-31", 100e6, "10-Q", "2025-05-01"),
        _fact("2025-01-01", "2025-03-31", 999e6, "10-Q", "2026-05-01"),   # later comparative: ignored
        _fact("2025-04-01", "2025-06-30", 110e6, "10-Q", "2025-08-01"),
        _fact("2025-07-01", "2025-09-30", 120e6, "10-Q", "2025-11-01"),
        _fact("2025-01-01", "2025-09-30", 330e6, "10-Q", "2025-11-01"),   # nine months YTD
        _fact("2025-01-01", "2025-12-31", 470e6, "10-K", "2026-02-15"),   # fiscal year
    ]
    eps = [_fact("2025-01-01", "2025-09-30", 3.30, "10-Q", "2025-11-01"), _fact("2025-01-01", "2025-12-31", 4.70, "10-K", "2026-02-15")]
    facts = {"us-gaap": {"Revenues": {"units": {"USD": rev}}, "EarningsPerShareDiluted": {"units": {"USD/shares": eps}}}}
    rows = quarters_from_facts(facts, 12, 1234)
    assert [r["fiscal_quarter"] for r in rows] == [1, 2, 3, 4]
    assert [r["revenue"] for r in rows] == [100, 110, 120, 140]
    q4 = rows[-1]
    assert q4["derived"] == {"revenue": True, "eps_diluted": True}
    assert q4["eps_diluted"] == pytest.approx(1.40)
    assert rows[0]["filed"] == "2025-05-01"
    assert rows[0]["filing_url"].startswith("https://www.sec.gov/Archives/edgar/data/1234/")


def _q(fy, q, **kw):
    return {"fiscal_year": fy, "fiscal_quarter": q, "period_end": f"{fy}-{3 * q:02d}-28", **kw}


def test_yoy_and_seasonal_random_walk_surprise():
    eps = {2021: [1.0, 1.1, 1.2, 1.3], 2022: [1.1, 1.2, 1.4, 1.4], 2023: [1.3, 1.25, 1.5, 1.6]}
    rows = [_q(y, i + 1, eps_diluted=v) for y, vals in eps.items() for i, v in enumerate(vals)]
    g = er.yoy(rows, "eps_diluted")
    assert g[4] == pytest.approx(0.1) and g[0] is None
    s = er.seasonal_surprise(rows, "eps_diluted")
    assert all(x is None for x in s[:8])           # needs four earlier year-over-year changes
    # Q1 2023: prior diffs (2022 vs 2021) = 0.1, 0.1, 0.2, 0.1
    prior = np.array([0.1, 0.1, 0.2, 0.1])
    expected = 1.1 + prior.mean()
    assert s[8]["expected"] == pytest.approx(expected)
    assert s[8]["sue"] == pytest.approx((1.3 - expected) / prior.std(ddof=1))
    assert s[8]["surprise_pct"] == pytest.approx((1.3 - expected) / expected)


def test_release_matching_skips_mid_quarter_updates():
    rows = [_q(2019, 1, period_end="2018-12-29", filed="2019-01-30")]
    releases = [{"date": "2019-01-02", "session": "after_close"}, {"date": "2019-01-29", "session": "after_close"}]
    assert er.match_releases(rows, releases)[0]["date"] == "2019-01-29"


def test_reaction_day_and_returns():
    idx = pd.bdate_range("2025-03-03", periods=6)      # Mon 3 .. Mon 10 March
    tr = pd.Series([100, 102, 101, 110, 108, 109.0], index=idx)
    bench = pd.Series([100, 101, 101, 102, 102, 103.0], index=idx)
    assert er.reaction_day(idx, "2025-03-05", "after_close") == idx[3]
    assert er.reaction_day(idx, "2025-03-05", "before_open") == idx[2]
    assert er.reaction_day(idx, "2025-03-08", "before_open") == idx[5]   # Saturday release -> Monday
    r = er.reaction(tr, bench, "2025-03-05", "after_close")
    assert r["reaction_date"] == "2025-03-06"
    assert r["ret_1d"] == pytest.approx(110 / 101 - 1)
    assert r["excess_1d"] == pytest.approx((110 / 101 - 1) - (102 / 101 - 1))
    assert r["ret_3d"] == pytest.approx(108 / 102 - 1)
    assert r["excess_3d"] == pytest.approx((108 / 102 - 1) - (102 / 101 - 1))


def test_projected_next_release():
    rows = [_q(2025, 1), _q(2025, 2), _q(2025, 3), _q(2025, 4), _q(2026, 1)]
    matched = [{"date": "2025-04-24", "session": "after_close"}, {"date": "2025-07-24"}, {"date": "2025-10-23"},
               {"date": "2026-01-29"}, {"date": "2026-04-23"}]
    n = er.project_next(rows, matched, "2026-05-01")
    assert (n["fiscal_year"], n["fiscal_quarter"], n["date"], n["status"]) == (2026, 2, "2026-07-23", "upcoming")


def test_earnings_endpoint_demo():
    c = TestClient(app)
    d = c.get("/api/earnings/NVTK").json()
    assert d["is_demo"] and len(d["quarters"]) >= 20
    q = d["quarters"]
    by_year = {}
    for r in q:
        by_year.setdefault(r["fiscal_year"], 0.0)
        by_year[r["fiscal_year"]] += r["revenue"]
    from app.data import demo
    fin = demo.financials("NVTK")
    assert by_year[2024] == pytest.approx(fin["income_statement"]["revenue"][fin["fiscal_years"].index(2024)])
    assert all(r["release"] and r["reaction"] for r in q)
    assert d["next"]["date"] > d["as_of"]
    cal = c.get("/api/earnings/calendar").json()
    assert len(cal["rows"]) == 13 and not cal["skipped"]
