"""Live price refresh: market session, batched intraday quotes, quote overlay, stale fallback.
No network: the provider call (`live._fetch_json`) is replaced in each test."""
import datetime as dt

import pandas as pd
import pytest

from app.config import get_settings
from app.data import live
from app.db import CacheEntry, SessionLocal, cache_put, init_db


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    init_db()
    with SessionLocal() as s:
        s.query(CacheEntry).filter(CacheEntry.key.in_(["iex:batch", "t:key"])).delete()
        s.commit()
    live._tracked.clear()
    s = get_settings()
    monkeypatch.setattr(s, "tiingo_api_key", "test")
    monkeypatch.setattr(s, "live_quote_ttl_seconds", 120)
    monkeypatch.setattr(s, "live_force_market_open", False)
    yield


def _et(y, m, d, h, mi):
    return dt.datetime(y, m, d, h, mi, tzinfo=live.NY)


def test_market_session_hours():
    assert live.market_session(_et(2026, 12, 18, 10, 0))["open"] is True      # Friday 10:00 ET
    assert live.market_session(_et(2026, 12, 18, 9, 29))["open"] is False     # before the open
    assert live.market_session(_et(2026, 12, 18, 16, 0))["open"] is False     # at the close
    assert live.market_session(_et(2026, 12, 19, 12, 0))["open"] is False     # Saturday


def _frame():
    idx = pd.to_datetime(["2026-12-16", "2026-12-17", "2026-12-18"])
    f = pd.DataFrame({"open": [10, 11, 12], "high": [11, 12, 13], "low": [9, 10, 11],
                      "close": [10.5, 11.5, 12.5], "volume": [100, 100, 100]}, index=idx, dtype=float)
    return {"frame": f, "dividends": pd.Series(dtype=float), "splits": pd.Series(dtype=float),
            "source": {"name": "Tiingo end-of-day prices", "kind": "live"}}


def test_overlay_appends_a_new_session_bar():
    q = {"last": 13.0, "open": 12.6, "high": 13.2, "low": 12.4, "volume": 50,
         "timestamp": "2026-12-21T15:30:00+00:00", "fetched_at": "x"}
    out = live.overlay_quote(_frame(), q)
    f = out["frame"]
    assert len(f) == 4 and f.index[-1] == pd.Timestamp("2026-12-21")
    assert f["close"].iloc[-1] == 13.0 and f["high"].iloc[-1] == 13.2 and f["low"].iloc[-1] == 12.4
    assert "IEX" in out["source"]["name"] and out["source"]["quote_time"]


def test_overlay_updates_the_same_session_and_widens_range():
    q = {"last": 14.0, "timestamp": "2026-12-18T20:00:00+00:00"}  # 15:00 ET on the last bar's day
    f = live.overlay_quote(_frame(), q)["frame"]
    assert len(f) == 3 and f["close"].iloc[-1] == 14.0 and f["high"].iloc[-1] == 14.0


def test_overlay_ignores_older_or_missing_quotes():
    p = _frame()
    assert live.overlay_quote(p, None) is p
    assert live.overlay_quote(p, {"last": 1.0, "timestamp": "2026-12-01T15:00:00+00:00"}) is p


def test_quotes_are_batched_and_cached(monkeypatch):
    calls = []

    def fake(url, *, params, **_):
        calls.append(params["tickers"])
        return [{"ticker": t, "tngoLast": 100.0, "prevClose": 99.0, "timestamp": "2026-12-18T15:00:00Z"}
                for t in params["tickers"].split(",")], "now"

    monkeypatch.setattr(live, "_fetch_json", fake)
    live.track(["SPY", "QQQ", "AAPL"])
    q = live.iex_quotes(["SPY"])
    assert q["SPY"]["last"] == 100.0
    assert calls == ["AAPL,QQQ,SPY"]                 # one request for every tracked ticker
    live.iex_quotes(["QQQ"]); live.iex_quotes(["AAPL"])
    assert len(calls) == 1                           # served from cache within the TTL


def test_quotes_refresh_after_ttl_only_while_market_open(monkeypatch):
    calls = []
    monkeypatch.setattr(live, "_fetch_json", lambda url, **k: (calls.append(1) or
                        [{"ticker": "SPY", "tngoLast": 1.0, "timestamp": "2026-12-18T15:00:00Z"}], "now"))
    monkeypatch.setattr(get_settings(), "live_quote_ttl_seconds", 0)
    monkeypatch.setattr(live, "market_session", lambda: {"open": False})
    live.iex_quotes(["SPY"]); live.iex_quotes(["SPY"])
    assert len(calls) == 1                           # closed: the last quote stays valid
    monkeypatch.setattr(live, "market_session", lambda: {"open": True})
    live.iex_quotes(["SPY"])
    assert len(calls) == 2                           # open and expired: refreshed


def test_quote_failure_keeps_last_copy_and_no_key_means_no_quotes(monkeypatch):
    monkeypatch.setattr(live, "_fetch_json", lambda url, **k: (
        [{"ticker": "SPY", "tngoLast": 5.0, "timestamp": "2026-12-18T15:00:00Z"}], "now"))
    live.iex_quotes(["SPY"])

    def boom(*a, **k):
        raise live.DataUnavailable("rate limited")
    monkeypatch.setattr(live, "_fetch_json", boom)
    monkeypatch.setattr(get_settings(), "live_quote_ttl_seconds", 0)
    monkeypatch.setattr(live, "market_session", lambda: {"open": True})
    assert live.iex_quotes(["SPY"])["SPY"]["last"] == 5.0
    monkeypatch.setattr(get_settings(), "tiingo_api_key", None)
    assert live.iex_quotes(["SPY"]) == {}


def test_http_failure_serves_stale_cache_but_not_for_404(monkeypatch):
    cache_put("t:key", {"v": 1})
    monkeypatch.setattr(live, "cache_get", lambda key, ttl: None if ttl < 3600 else {"data": {"v": 1}, "fetched_at": "old"})

    def outage(*a, **k):
        raise live.DataUnavailable("HTTP 503")
    monkeypatch.setattr(live, "_fetch_json", outage)
    data, fetched = live._http_get_json("u", bucket=live.TIINGO_BUCKET, cache_key="t:key", ttl=60)
    assert data == {"v": 1} and fetched == "old"

    def missing(*a, **k):
        raise live.DataUnavailable("Not found", not_found=True)
    monkeypatch.setattr(live, "_fetch_json", missing)
    with pytest.raises(live.DataUnavailable):
        live._http_get_json("u", bucket=live.TIINGO_BUCKET, cache_key="t:key", ttl=60)


def test_sec_operating_income_rebuilt_when_filer_does_not_tag_it(monkeypatch):
    """J&J-style filer: no OperatingIncomeLoss, so EBIT = pre-tax + interest - other non-operating income."""
    def dur(vals):
        return {"units": {"USD": [{"start": f"{y - 1}-01-01", "end": f"{y - 1}-12-31", "val": v, "form": "10-K",
                                    "fp": "FY", "filed": f"{y}-02-15", "accn": f"a{y}"} for y, v in vals.items()]}}
    years = {2023: 1, 2024: 1, 2025: 1}
    facts = {"facts": {"us-gaap": {
        "Revenues": dur({y: 1000e6 for y in years}),
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest": dur({y: 200e6 for y in years}),
        "InterestExpense": dur({y: 10e6 for y in years}),
        "OtherNonoperatingIncomeExpense": dur({2023: -50e6, 2024: 0, 2025: 30e6}),
        "NetIncomeLoss": dur({y: 150e6 for y in years}),
    }}}
    monkeypatch.setattr(live, "sec_ticker_map", lambda: {"TST": {"cik": 1, "name": "Test Co"}})
    monkeypatch.setattr(live, "_http_get_json", lambda url, **k: (facts if "companyfacts" in url else {}, "now"))
    fin, _ = live.sec_financials("TST")
    assert fin["income_statement"]["operating_income"] == pytest.approx([260.0, 210.0, 180.0])
    assert any("pre-tax income + interest expense" in d for d in fin["source"]["derived"])


def test_fiscal_year_label_for_52_53_week_years():
    assert live._fiscal_year("2023-01-01") == 2022
    assert live._fiscal_year("2023-12-31") == 2023
    assert live._fiscal_year("2025-09-27") == 2025


def test_display_name_title_cases_edgar_capitals():
    assert live.display_name("MICROSOFT CORP") == "Microsoft Corp."
    assert live.display_name("AMAZON COM INC") == "Amazon.com Inc."
    assert live.display_name("AT&T INC.") == "AT&T Inc."
    assert live.display_name("COSTCO WHOLESALE CORP /NEW") == "Costco Wholesale Corp."
    assert live.display_name("Apple Inc.") == "Apple Inc."


def test_live_companies_get_default_peers(monkeypatch):
    from app.data import service
    assert service.default_peers("AAPL") == ["MSFT", "GOOGL", "AMZN", "META"]
    assert "XOM" not in service.default_peers("CVX")          # no usable annual SEC data for XOM's new registrant
    # Not curated, but in the dashboard universe: same-sector universe companies.
    monkeypatch.setattr(service, "LIVE_PEERS", {})
    assert set(service.default_peers("MSFT")) == {"AAPL", "NVDA", "AVGO"}
    assert service.default_peers("ZZZZ") == []                 # unknown company: no guess


def test_comps_skips_unusable_peers(monkeypatch):
    from app import analysis
    from app.data import service
    real_fin = service.financials

    def fin(t):
        if t == "BADX":
            raise live.DataUnavailable("BADX was not found in the SEC EDGAR ticker list.")
        return real_fin(t)
    monkeypatch.setattr(service, "financials", fin)
    real_prof = service.profile
    monkeypatch.setattr(service, "profile", lambda t: {"ticker": t, "name": t, "is_demo": True} if t == "BADX" else real_prof(t))
    out = analysis.comps_for("NVTK", ["HLXS", "BADX"])
    assert [p["ticker"] for p in out["peers"]] == ["HLXS"]
    assert out["skipped"][0]["ticker"] == "BADX"
    with pytest.raises(live.DataUnavailable):
        analysis.comps_for("NVTK", ["BADX"])
