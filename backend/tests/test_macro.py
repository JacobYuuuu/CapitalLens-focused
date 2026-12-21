"""Macro data: parsers and transforms against hand-computed values; source selection with the
network mocked (no request leaves the test)."""
import datetime as dt

import pytest

from app.data import macro
from app.data.live import DataUnavailable

TREASURY_CSV = 'Date,"1 Mo","2 Yr","10 Yr","30 Yr"\n12/18/2026,4.31,4.81,4.98,5.37\n12/17/2026,4.30,4.80,N/A,5.38\n'


def test_parse_treasury_csv_sorts_and_skips_blank():
    rows = macro.parse_treasury_csv(TREASURY_CSV)
    assert [r["date"] for r in rows] == ["2026-12-17", "2026-12-18"]
    assert "10 Yr" not in rows[0] and rows[1]["10 Yr"] == 4.98


def test_yoy_hand_computed_and_skips_missing_base():
    obs = [["2025-01-01", 100.0], ["2025-02-01", 101.0], ["2026-01-01", 103.0], ["2026-02-01", 102.01], ["2026-03-01", 104.0]]
    out = dict((d, v) for d, v in macro.yoy(obs))
    assert out["2026-01-01"] == pytest.approx(3.0)
    assert out["2026-02-01"] == pytest.approx(1.0)
    assert "2026-03-01" not in out      # no March 2025 value -> no YoY, not zero


def test_thin_keeps_recent_daily_and_weekly_history():
    start = dt.date(2020, 1, 1)
    obs = [[(start + dt.timedelta(days=i)).isoformat(), float(i)] for i in range(2000)]
    out = macro.thin(obs, daily_days=100)
    recent = [o for o in out if o[0] >= (dt.date.fromisoformat(obs[-1][0]) - dt.timedelta(days=100)).isoformat()]
    assert len(recent) == 101 and out[-1] == obs[-1]
    older = out[: len(out) - len(recent)]
    assert all(dt.date.fromisoformat(d).weekday() == 4 or i == len(older) - 1 for i, (d, _) in enumerate(older))


def test_recession_periods_from_usrec():
    usrec = [["2019-12-01", 0], ["2020-01-01", 0], ["2020-03-01", 1], ["2020-04-01", 1], ["2020-05-01", 0], ["2026-01-01", 1]]
    assert macro.recession_periods(usrec) == [["2020-03-01", "2020-04-30"], ["2026-01-01", "2026-01-31"]]


@pytest.fixture
def fake_sources(monkeypatch):
    calls = []
    monkeypatch.setattr(macro, "treasury_curve", lambda y: (macro.parse_treasury_csv(TREASURY_CSV), "2026-12-19T00:00:00+00:00"))
    monkeypatch.setattr(macro, "nyfed_effr", lambda: ({"obs": [["2026-12-17", 4.14]], "target": [4.0, 4.25]}, "t"))
    def bls(ids, y):
        calls.append(("bls", tuple(ids)))
        idx = [[f"2025-{m:02d}-01", 100.0 + m] for m in range(1, 13)] + [["2026-01-01", 104.0]]
        return {i: (idx if i.startswith("CU") else [["2026-11-01", 4.0]]) for i in ids}, "t"
    monkeypatch.setattr(macro, "bls_series", bls)
    def fred(sid):
        calls.append(("fred", sid))
        if sid == "USREC":
            return [["2020-02-01", 0], ["2020-03-01", 1], ["2020-04-01", 1], ["2020-05-01", 0]], "t"
        return [[f"{2025 + (m > 12):04d}-{(m - 1) % 12 + 1:02d}-01", 100.0 + m] for m in range(1, 15)], "t"
    monkeypatch.setattr(macro, "fred_observations", fred)
    monkeypatch.setattr(macro, "fred_release", lambda sid: {"name": "R", "last_release": "2026-12-01", "next_release": "2027-01-05"})
    return calls


def test_keyless_uses_original_publishers_and_marks_fred_only_series(fake_sources, monkeypatch):
    monkeypatch.setattr(macro, "fred_key", lambda: None)
    d = macro.dashboard()
    s = {x["key"]: x for x in d["series"]}
    assert not any(c[0] == "fred" for c in fake_sources)
    assert s["ust_10y"]["stats"]["last"] == 4.98 and "Treasury" in s["ust_10y"]["source"]["name"]
    assert s["spread_10y_2y"]["stats"]["last"] == pytest.approx(0.17)
    assert s["fed_funds"]["target_range"] == [4.0, 4.25]
    assert s["cpi_yoy"]["stats"]["last"] == pytest.approx((104 / 101 - 1) * 100)
    for k in ("gdp_growth", "sentiment", "ig_spread", "hy_spread", "wti", "brent"):
        assert s[k]["available"] is False and s[k]["obs"] == [] and "FRED" in s[k]["unavailable_reason"]
    assert d["recessions"]["source"] == "NBER" and d["curve"]["snapshots"][0]["yields"]["10Y"] == 4.98


def test_fred_key_uses_fred_for_every_series(fake_sources, monkeypatch):
    monkeypatch.setattr(macro, "fred_key", lambda: "k")
    d = macro.dashboard()
    fred_ids = {c[1] for c in fake_sources if c[0] == "fred"}
    assert {s.fred_id for s in macro.SERIES} | {"USREC"} == fred_ids
    s = {x["key"]: x for x in d["series"]}
    assert all(x["available"] for x in d["series"])
    assert s["wti"]["release"]["next_release"] == "2027-01-05"
    assert s["wti"]["source"]["url"].endswith("DCOILWTICO")
    assert d["recessions"]["periods"] == [["2020-03-01", "2020-04-30"]]


def test_source_failure_is_reported_not_filled(fake_sources, monkeypatch):
    monkeypatch.setattr(macro, "fred_key", lambda: None)
    def down(*a):
        raise DataUnavailable("treasury unavailable: HTTP 503")
    monkeypatch.setattr(macro, "treasury_curve", down)
    d = macro.dashboard()
    s = {x["key"]: x for x in d["series"]}
    assert s["ust_2y"]["available"] is False and s["ust_2y"]["obs"] == []
    assert d["curve"]["available"] is False and any("Yield curve" in e for e in d["errors"])
    assert s["unemployment"]["available"] is True


def test_macro_api(fake_sources, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    monkeypatch.setattr(macro, "fred_key", lambda: None)
    r = TestClient(app).get("/api/macro")
    assert r.status_code == 200 and len(r.json()["series"]) == len(macro.SERIES)
