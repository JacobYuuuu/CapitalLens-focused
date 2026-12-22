"""Alpaca price provider: provider choice, bar and corporate-action parsing, pagination, the free-plan
feed fallback, the history end date, and IEX snapshots. No network: ``live._fetch_json`` is replaced."""
import datetime as dt

import pandas as pd
import pytest

from app.config import get_settings
from app.data import live
from app.db import CacheEntry, SessionLocal, init_db
from app.finance.timeseries import split_adjusted, total_return_index


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    init_db()
    with SessionLocal() as s:
        s.query(CacheEntry).filter(CacheEntry.key.like("alpaca:%")).delete(synchronize_session=False)
        s.commit()
    live._tracked.clear()
    st = get_settings()
    monkeypatch.setattr(st, "price_provider", "auto")
    monkeypatch.setattr(st, "alpaca_api_key_id", "id")
    monkeypatch.setattr(st, "alpaca_api_secret_key", "secret")
    monkeypatch.setattr(st, "alpaca_history_feed", "sip")
    monkeypatch.setattr(st, "tiingo_api_key", None)
    yield


def _bar(day: str, c: float, v: float = 1000) -> dict:
    return {"t": f"{day}T05:00:00Z", "o": c, "h": c + 1, "l": c - 1, "c": c, "v": v, "n": 10, "vw": c}


# ------------------------------------------------------------------ provider choice
def test_auto_prefers_alpaca_then_tiingo(monkeypatch):
    st = get_settings()
    monkeypatch.setattr(st, "tiingo_api_key", "t")
    assert live.price_provider() == "alpaca" and live.provider_name() == "Alpaca"
    monkeypatch.setattr(st, "alpaca_api_secret_key", None)       # half an Alpaca key pair is not enough
    assert live.price_provider() == "tiingo"
    monkeypatch.setattr(st, "tiingo_api_key", None)
    assert live.price_provider() is None
    with pytest.raises(live.DataUnavailable, match="ALPACA_API_KEY_ID"):
        live.daily_prices("AAPL")


def test_explicit_choice_is_respected(monkeypatch):
    st = get_settings()
    monkeypatch.setattr(st, "tiingo_api_key", "t")
    monkeypatch.setattr(st, "price_provider", "tiingo")
    assert live.price_provider() == "tiingo"
    monkeypatch.setattr(st, "price_provider", "alpaca")
    monkeypatch.setattr(st, "alpaca_api_key_id", None)
    assert live.price_provider() is None                        # chosen provider has no key: no fallback


# ------------------------------------------------------------------ parsing
def test_parse_alpaca_bars_dividends_and_splits():
    bars = [_bar("2024-06-06", 1200), _bar("2024-06-07", 1210), _bar("2024-06-10", 121), _bar("2024-06-11", 122)]
    actions = {
        "forward_splits": [{"symbol": "NVDA", "new_rate": 10, "old_rate": 1, "ex_date": "2024-06-10"}],
        "reverse_splits": [],
        "cash_dividends": [{"symbol": "NVDA", "rate": 0.10, "ex_date": "2024-06-07"},
                           {"symbol": "NVDA", "rate": 0.05, "ex_date": "2024-06-07"},   # special, same day
                           {"symbol": "NVDA", "rate": 0.01, "ex_date": "2024-06-11"}],
    }
    p = live.parse_alpaca(bars, actions, "now", feed="sip", ticker="NVDA")
    f = p["frame"]
    # Bars stamped 05:00 UTC (midnight New York) keep their trading date.
    assert list(f.index.strftime("%Y-%m-%d")) == ["2024-06-06", "2024-06-07", "2024-06-10", "2024-06-11"]
    assert list(f.columns) == ["open", "high", "low", "close", "volume"]
    assert p["splits"].to_dict() == {pd.Timestamp("2024-06-10"): 10.0}       # same convention as Tiingo
    assert p["dividends"][pd.Timestamp("2024-06-07")] == pytest.approx(0.15)
    # The finance helpers then turn the raw closes into continuous series.
    adj = split_adjusted(f["close"], p["splits"])
    assert adj.iloc[0] == pytest.approx(120.0) and adj.iloc[-1] == pytest.approx(122.0)
    tr = total_return_index(f["close"], p["dividends"], p["splits"])
    # 2024-06-07 return includes the $0.15 dividend (as traded): (1210 + 0.15) / 1200 - 1.
    assert tr.iloc[1] / tr.iloc[0] - 1 == pytest.approx((1210 + 0.15) / 1200 - 1)
    assert "SIP" in p["source"]["note"]


def test_reverse_split_ratio_and_empty_history():
    p = live.parse_alpaca([_bar("2024-01-02", 5)], {"reverse_splits": [
        {"symbol": "X", "new_rate": 1, "old_rate": 10, "ex_date": "2024-01-02"}]}, "now", feed="iex")
    assert p["splits"].iloc[0] == pytest.approx(0.1) and p["dividends"].empty
    assert "IEX" in p["source"]["note"]
    with pytest.raises(live.DataUnavailable, match="No price history"):
        live.parse_alpaca([], {}, "now", ticker="ZZZZ")


# ------------------------------------------------------------------ fetching
def test_history_end_stops_at_yesterday_until_the_session_is_complete():
    ny = live.NY
    assert live.alpaca_history_end(dt.datetime(2026, 12, 18, 15, 0, tzinfo=ny)) == "2026-12-17"
    assert live.alpaca_history_end(dt.datetime(2026, 12, 18, 17, 59, tzinfo=ny)) == "2026-12-17"
    # From 18:00 ET: a timestamp 16 minutes back (18:00 EST = 23:00 UTC), never a bare date for today,
    # which the free plan rejects as "recent SIP data" (seen against the real API).
    assert live.alpaca_history_end(dt.datetime(2026, 12, 18, 18, 0, tzinfo=ny)) == "2026-12-18T22:44:00Z"


def test_alpaca_prices_follows_pages_and_caches(monkeypatch):
    calls = []

    def fake(url, *, params, headers, **_):
        calls.append((url.split("/v")[-1], dict(params)))
        assert headers == {"APCA-API-KEY-ID": "id", "APCA-API-SECRET-KEY": "secret"}
        if "bars" in url:
            if params.get("page_token") is None:
                return {"bars": {"AAPL": [_bar("2024-01-02", 100)]}, "next_page_token": "p2"}, "now"
            return {"bars": {"AAPL": [_bar("2024-01-03", 101)]}, "next_page_token": None}, "now"
        return {"corporate_actions": {"cash_dividends": [{"rate": 0.24, "ex_date": "2024-01-03"}]},
                "next_page_token": None}, "now"

    monkeypatch.setattr(live, "_fetch_json", fake)
    p = live.alpaca_prices("aapl")
    assert list(p["frame"]["close"]) == [100.0, 101.0] and p["dividends"].iloc[0] == 0.24
    bar_calls = [c for c in calls if "bars" in c[0]]
    assert len(bar_calls) == 2 and bar_calls[1][1]["page_token"] == "p2"
    first = bar_calls[0][1]
    assert first["timeframe"] == "1Day" and first["adjustment"] == "raw" and first["feed"] == "sip"
    assert first["symbols"] == "AAPL" and first["end"] == live.alpaca_history_end()
    n = len(calls)
    live.alpaca_prices("AAPL")
    assert len(calls) == n                                       # second call served from the cache


def test_falls_back_to_iex_when_the_plan_cannot_use_sip(monkeypatch):
    feeds = []

    def fake(url, *, params, **_):
        if "bars" in url:
            feeds.append(params["feed"])
            if params["feed"] == "sip":
                raise live.DataUnavailable("Provider returned HTTP 403.", status=403)
            return {"bars": {"MSFT": [_bar("2024-01-02", 370)]}}, "now"
        return {"corporate_actions": {}}, "now"

    monkeypatch.setattr(live, "_fetch_json", fake)
    p = live.alpaca_prices("MSFT")
    assert feeds == ["sip", "iex"] and "IEX" in p["source"]["note"]


def test_other_errors_are_not_masked_by_the_fallback(monkeypatch):
    def fake(url, *, params, **_):
        raise live.DataUnavailable("Provider returned HTTP 401.", status=401)
    monkeypatch.setattr(live, "_fetch_json", fake)
    with pytest.raises(live.DataUnavailable, match="401"):
        live.alpaca_prices("MSFT")


# ------------------------------------------------------------------ intraday snapshots
def _snap(trade_t: str, price: float = 101.0, day_t: str = "2026-12-18T05:00:00Z") -> dict:
    return {"latestTrade": {"t": trade_t, "p": price, "s": 100},
            "dailyBar": {"t": day_t, "o": 99.0, "h": 102.0, "l": 98.5, "c": 100.5, "v": 5000},
            "prevDailyBar": {"t": "2026-12-17T05:00:00Z", "c": 98.0}}


def test_snapshot_uses_regular_session_trades():
    q = live.parse_alpaca_snapshot(_snap("2026-12-18T15:30:00.123456789Z"))   # 10:30 ET
    assert q["last"] == 101.0 and q["prev_close"] == 98.0 and q["high"] == 102.0
    assert q["timestamp"].startswith("2026-12-18T10:30:00.123456")


def test_snapshot_after_hours_uses_the_session_close_and_ignores_premarket():
    q = live.parse_alpaca_snapshot(_snap("2026-12-18T23:00:00Z", price=130.0))  # 18:00 ET print
    assert q["last"] == 100.5 and q["timestamp"].startswith("2026-12-18T16:00:00")
    q = live.parse_alpaca_snapshot(_snap("2026-12-18T13:00:00Z", price=130.0))  # 08:00 ET print
    assert q["last"] is None
    assert live.parse_alpaca_snapshot({})["last"] is None


def test_alpaca_quotes_are_batched_in_one_snapshot_request(monkeypatch):
    calls = []

    def fake(url, *, params, **_):
        calls.append((url, dict(params)))
        return {t: _snap("2026-12-18T15:30:00Z") for t in params["symbols"].split(",")}, "now"

    monkeypatch.setattr(live, "_fetch_json", fake)
    live.track(["SPY", "QQQ", "AAPL"])
    q = live.iex_quotes(["SPY"])
    assert q["SPY"]["last"] == 101.0
    assert len(calls) == 1 and calls[0][0].endswith("/v2/stocks/snapshots")
    assert calls[0][1] == {"symbols": "AAPL,QQQ,SPY", "feed": "iex"}
    live.iex_quotes(["QQQ"])
    assert len(calls) == 1                                       # cached within the TTL


def test_overlay_labels_the_alpaca_quote():
    idx = pd.to_datetime(["2026-12-17"])
    p = {"frame": pd.DataFrame({"open": [1.0], "high": [1.0], "low": [1.0], "close": [1.0], "volume": [1.0]}, index=idx),
         "dividends": pd.Series(dtype=float), "splits": pd.Series(dtype=float),
         "source": {"name": "Alpaca daily bars", "kind": "live"}}
    out = live.overlay_quote(p, live.parse_alpaca_snapshot(_snap("2026-12-18T15:30:00Z")))
    assert out["source"]["name"] == "Alpaca daily bars + Alpaca IEX intraday"
    assert out["frame"]["close"].iloc[-1] == 101.0


def test_dividends_that_are_ex_but_not_yet_paid_are_kept(monkeypatch):
    """Alpaca filters by process (payment) date: NVDA's 2026-12-02 dividend paid on 12-23 was missing
    when the window ended today. The window now runs ahead and only not-yet-ex rows are dropped."""
    seen = {}
    today = dt.datetime.now(live.NY).date()
    future_ex = (today + dt.timedelta(days=10)).isoformat()

    def fake(url, *, params, **_):
        if "bars" in url:
            return {"bars": {"NVDA": [_bar("2024-01-02", 100)]}}, "now"
        seen.update(params)
        return {"corporate_actions": {"cash_dividends": [
            {"rate": 0.25, "ex_date": today.isoformat(), "process_date": (today + dt.timedelta(days=21)).isoformat()},
            {"rate": 0.25, "ex_date": future_ex, "process_date": future_ex}]}}, "now"

    monkeypatch.setattr(live, "_fetch_json", fake)
    p = live.alpaca_prices("NVDA")
    assert seen["end"] > today.isoformat()
    assert list(p["dividends"].index.strftime("%Y-%m-%d")) == [today.isoformat()]
