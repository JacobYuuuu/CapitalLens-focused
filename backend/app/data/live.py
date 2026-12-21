"""Live data providers (optional, enabled with LIVE_DATA_ENABLED=true).

* SEC EDGAR XBRL "companyfacts" API -- free, no key; SEC asks for a descriptive User-Agent
  and <= 10 requests/second. https://www.sec.gov/edgar/sec-api-documentation
* Tiingo end-of-day prices -- free tier with an API key (TIINGO_API_KEY). Provides raw OHLCV,
  cash dividends and split factors. https://www.tiingo.com/documentation/end-of-day

All responses go through a persistent cache (database) plus a token-bucket rate limiter and
retry with backoff on HTTP 429/5xx.
"""
from __future__ import annotations

import datetime as dt
import re
import logging
import threading
import time
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pandas as pd

from ..config import get_settings
from ..db import cache_get, cache_put
from .ratelimit import TokenBucket

SEC_BUCKET = TokenBucket(8)        # stay under SEC's 10 req/s guidance
TIINGO_BUCKET = TokenBucket(2)


class DataUnavailable(Exception):
    """Raised when a provider cannot supply the requested data (unknown ticker, no key, ...)."""

    def __init__(self, message: str, *, not_found: bool = False):
        super().__init__(message)
        self.not_found = not_found


log = logging.getLogger("capitallens.live")
STALE_MAX_SECONDS = 30 * 86400  # oldest cached copy served when a provider is unavailable


def _http_get_json(url: str, *, bucket: TokenBucket, headers: dict | None = None, params: dict | None = None,
                   cache_key: str, ttl: int) -> tuple[Any, str]:
    cached = cache_get(cache_key, ttl)
    if cached is not None:
        return cached["data"], cached["fetched_at"]
    try:
        return _fetch_json(url, bucket=bucket, headers=headers, params=params, cache_key=cache_key)
    except DataUnavailable as e:
        # Serve the last good copy rather than fail when a provider is down or rate-limited.
        # A 404 is a real answer, not an outage, so it is not masked.
        stale = None if e.not_found else cache_get(cache_key, STALE_MAX_SECONDS)
        if stale is None:
            raise
        log.warning("Serving stale cache for %s: %s", cache_key, e)
        return stale["data"], stale["fetched_at"]


def _fetch_json(url: str, *, bucket: TokenBucket, headers: dict | None, params: dict | None,
                cache_key: str) -> tuple[Any, str]:
    delay = 1.0
    for attempt in range(4):
        bucket.acquire()
        try:
            r = httpx.get(url, headers=headers, params=params, timeout=20)
        except httpx.HTTPError as e:
            if attempt == 3:
                raise DataUnavailable(f"Network error contacting {url.split('/')[2]}: {e}") from e
            time.sleep(delay); delay *= 2
            continue
        if r.status_code == 404:
            raise DataUnavailable("Not found at the data provider.", not_found=True)
        if r.status_code in (429, 500, 502, 503, 504):
            wait = float(r.headers.get("Retry-After", delay))
            time.sleep(min(wait, 10)); delay *= 2
            continue
        if r.status_code >= 400:
            raise DataUnavailable(f"Provider returned HTTP {r.status_code}.")
        data = r.json()
        return data, cache_put(cache_key, data)
    raise DataUnavailable("Provider rate limit exceeded; try again shortly (responses are cached once fetched).")


# ------------------------------------------------------------------------------ SEC EDGAR
def _sec_headers() -> dict:
    return {"User-Agent": get_settings().sec_user_agent, "Accept-Encoding": "gzip, deflate"}


_KEEP_UPPER = {"AT&T", "IBM", "AMD", "UPS", "CSX", "3M", "PG&E", "HP", "ADR", "LLC", "LP", "PLC", "NV", "SA", "AG", "SE", "II", "III", "US", "USA"}
_SUFFIX = {"CORP": "Corp.", "INC": "Inc.", "CO": "Co.", "LTD": "Ltd.", "COM": ".com"}


def display_name(name: str) -> str:
    """EDGAR stores many registrant names in capitals ("MICROSOFT CORP"); show them in title case
    ("Microsoft Corp.") without touching names that already have mixed case or known acronyms."""
    if not name or not name.isupper():
        return name
    name = re.sub(r"\s*/[A-Z]{2,4}/?\s*$", "", name)  # EDGAR state/"new" qualifiers, e.g. "/NEW", "/DE/"
    words = []
    for w in name.replace("/", " ").split():
        core = w.rstrip(".,")
        if core in _KEEP_UPPER or (len(core) <= 3 and not any(ch in "AEIOU" for ch in core)):
            words.append(core)
        elif core in _SUFFIX:
            words.append(_SUFFIX[core])
        else:
            words.append("-".join(p[:1] + p[1:].lower() for p in core.split("-")))
    return " ".join(words).replace(" .com", ".com")


def sec_ticker_map() -> dict[str, dict]:
    data, _ = _http_get_json(f"{get_settings().sec_www_url}/files/company_tickers.json", bucket=SEC_BUCKET,
                             headers=_sec_headers(), cache_key="sec:tickers", ttl=86400)
    return {v["ticker"].upper(): {"cik": int(v["cik_str"]), "name": display_name(v["title"])} for v in data.values()}


def sec_search(query: str, limit: int = 10) -> list[dict]:
    q = query.upper().strip()
    if not q:
        return []
    out = []
    for t, v in sec_ticker_map().items():
        if t.startswith(q) or q in v["name"].upper():
            out.append({"ticker": t, "name": v["name"], "is_demo": False})
        if len(out) >= limit:
            break
    out.sort(key=lambda x: (x["ticker"] != q, not x["ticker"].startswith(q), len(x["ticker"])))
    return out


TAGS: dict[str, dict[str, list[str]]] = {
    "income_statement": {
        "revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
                    "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet"],
        "cost_of_revenue": ["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold"],
        "gross_profit": ["GrossProfit"],
        "research_development": ["ResearchAndDevelopmentExpense"],
        "selling_general_admin": ["SellingGeneralAndAdministrativeExpense"],
        "operating_income": ["OperatingIncomeLoss"],
        "interest_expense": ["InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt"],
        "pretax_income": ["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
                          "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"],
        "income_tax": ["IncomeTaxExpenseBenefit"],
        "net_income": ["NetIncomeLoss", "ProfitLoss"],
        "eps_diluted": ["EarningsPerShareDiluted"],
        "shares_diluted": ["WeightedAverageNumberOfDilutedSharesOutstanding"],
    },
    "balance_sheet": {
        "cash_and_equivalents": ["CashAndCashEquivalentsAtCarryingValue",
                                 "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
        "receivables": ["AccountsReceivableNetCurrent"],
        "inventory": ["InventoryNet"],
        "total_current_assets": ["AssetsCurrent"],
        "ppe_net": ["PropertyPlantAndEquipmentNet"],
        "goodwill_intangibles": ["Goodwill"],
        "total_assets": ["Assets"],
        "accounts_payable": ["AccountsPayableCurrent"],
        "total_current_liabilities": ["LiabilitiesCurrent"],
        "short_term_debt": ["LongTermDebtCurrent", "DebtCurrent", "CommercialPaper"],
        "long_term_debt": ["LongTermDebtNoncurrent", "LongTermDebt"],
        "total_liabilities": ["Liabilities"],
        "total_equity": ["StockholdersEquity",
                         "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    },
    "cash_flow": {
        "operating_cash_flow": ["NetCashProvidedByUsedInOperatingActivities"],
        "depreciation_amortization": ["DepreciationDepletionAndAmortization", "DepreciationAndAmortization",
                                      "DepreciationAmortizationAndAccretionNet"],
        "stock_based_compensation": ["ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"],
        "capital_expenditures": ["PaymentsToAcquirePropertyPlantAndEquipment",
                                 "PaymentsToAcquireProductiveAssets"],
        "dividends_paid": ["PaymentsOfDividends", "PaymentsOfDividendsCommonStock"],
        "share_repurchases": ["PaymentsForRepurchaseOfCommonStock"],
    },
}
NEGATE = {"capital_expenditures", "dividends_paid", "share_repurchases"}
PER_SHARE = {"eps_diluted"}
SHARE_COUNTS = {"shares_diluted"}


def _annual_facts(facts: dict, tag: str, instant: bool) -> dict[str, dict]:
    """Return {period_end: fact} for annual (10-K, FY) values, latest filing wins."""
    node = facts.get("us-gaap", {}).get(tag)
    if not node:
        return {}
    unit_vals = next(iter(node["units"].values()))
    out: dict[str, dict] = {}
    for f in unit_vals:
        if f.get("form") not in ("10-K", "10-K/A", "20-F", "40-F") or f.get("fp") != "FY":
            continue
        if not instant:
            if "start" not in f:
                continue
            days = (dt.date.fromisoformat(f["end"]) - dt.date.fromisoformat(f["start"])).days
            if not 350 <= days <= 380:
                continue
        prev = out.get(f["end"])
        if prev is None or f["filed"] > prev["filed"]:
            out[f["end"]] = f
    return out


def _fiscal_year(period_end: str) -> int:
    """52/53-week filers sometimes end a year in the first days of January (J&J: 2023-01-01 closes FY2022)."""
    d = dt.date.fromisoformat(period_end)
    return d.year - 1 if d.month == 1 and d.day <= 7 else d.year


def sec_financials(ticker: str, years: int = 5) -> tuple[dict, dict]:
    t = ticker.upper()
    m = sec_ticker_map().get(t)
    if not m:
        raise DataUnavailable(f"{t} was not found in the SEC EDGAR ticker list.")
    cik = f"{m['cik']:010d}"
    facts, fetched = _http_get_json(f"{get_settings().sec_base_url}/api/xbrl/companyfacts/CIK{cik}.json",
                                    bucket=SEC_BUCKET, headers=_sec_headers(), cache_key=f"sec:facts:{cik}",
                                    ttl=get_settings().cache_ttl_seconds)
    subs, _ = _http_get_json(f"{get_settings().sec_base_url}/submissions/CIK{cik}.json", bucket=SEC_BUCKET,
                             headers=_sec_headers(), cache_key=f"sec:subs:{cik}", ttl=86400)
    f = facts.get("facts", {})

    rev_ends: set[str] = set()
    for tag in TAGS["income_statement"]["revenue"]:
        rev_ends |= set(_annual_facts(f, tag, False))
    ends = sorted(rev_ends)[-years:]
    if len(ends) < 2:
        raise DataUnavailable(f"SEC XBRL data for {t} has fewer than two annual periods with revenue.")

    statements: dict[str, dict[str, list]] = {}
    tags_used: dict[str, str] = {}
    filings: dict[str, dict] = {}
    derived: list[str] = []
    for stmt, lines in TAGS.items():
        statements[stmt] = {}
        for line, tags in lines.items():
            values: list[float | None] = [None] * len(ends)
            for tag in tags:
                facts_by_end = _annual_facts(f, tag, stmt == "balance_sheet")
                hit = False
                for i, e in enumerate(ends):
                    if values[i] is None and e in facts_by_end:
                        fact = facts_by_end[e]
                        v = float(fact["val"])
                        if line not in PER_SHARE:
                            v = v / 1e6
                        values[i] = -v if line in NEGATE else v
                        filings[fact["accn"]] = {"accession": fact["accn"], "form": fact["form"], "filed": fact["filed"],
                                                 "url": f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type=10-K"}
                        hit = True
                if hit:
                    tags_used.setdefault(line, tag)
                if all(v is not None for v in values):
                    break
            statements[stmt][line] = values

    inc, bal, cf = statements["income_statement"], statements["balance_sheet"], statements["cash_flow"]
    n = len(ends)
    def fill(target: list, fn, name: str):
        for i in range(n):
            if target[i] is None:
                try:
                    target[i] = fn(i)
                    if name not in derived:
                        derived.append(name)
                except TypeError:
                    pass
    fill(inc["gross_profit"], lambda i: inc["revenue"][i] - inc["cost_of_revenue"][i], "gross_profit = revenue - cost_of_revenue")
    fill(bal["total_liabilities"], lambda i: bal["total_assets"][i] - bal["total_equity"][i], "total_liabilities = total_assets - total_equity")
    for k in ("short_term_debt", "long_term_debt", "inventory", "dividends_paid", "share_repurchases"):
        tgt = bal.get(k) if k in bal else cf.get(k)
        for i in range(n):
            if tgt[i] is None:
                tgt[i] = 0.0
    fill(inc["eps_diluted"], lambda i: inc["net_income"][i] / inc["shares_diluted"][i], "eps_diluted = net_income / diluted shares")
    inc["depreciation_amortization"] = list(cf["depreciation_amortization"])
    inc["ebitda"] = [None if inc["operating_income"][i] is None else inc["operating_income"][i] + (cf["depreciation_amortization"][i] or 0) for i in range(n)]
    cf["net_income"] = list(inc["net_income"])
    cf["free_cash_flow"] = [None if cf["operating_cash_flow"][i] is None else cf["operating_cash_flow"][i] + (cf["capital_expenditures"][i] or 0) for i in range(n)]
    cf["change_in_working_capital"] = [
        None if cf["operating_cash_flow"][i] is None or inc["net_income"][i] is None else
        cf["operating_cash_flow"][i] - inc["net_income"][i] - (cf["depreciation_amortization"][i] or 0) - (cf["stock_based_compensation"][i] or 0)
        for i in range(n)]
    derived.append("change_in_working_capital = OCF - net income - D&A - SBC (approximation incl. other non-cash items)")
    # Some filers (e.g. J&J since 2015) stop tagging an operating-income subtotal. Rebuild EBIT from what they
    # do report: pre-tax income + interest expense - other non-operating income. Labelled as derived.
    other_nonop = _annual_facts(f, "OtherNonoperatingIncomeExpense", False)
    def _ebit(i: int) -> float:
        if inc["pretax_income"][i] is None or inc["interest_expense"][i] is None:
            raise TypeError
        other = other_nonop.get(ends[i])
        return inc["pretax_income"][i] + inc["interest_expense"][i] - (float(other["val"]) / 1e6 if other else 0.0)
    if any(v is None for v in inc["operating_income"]):
        fill(inc["operating_income"], _ebit,
             "operating_income = pre-tax income + interest expense - other non-operating income (filer does not tag OperatingIncomeLoss)")
        inc["ebitda"] = [None if inc["operating_income"][i] is None else inc["operating_income"][i] + (cf["depreciation_amortization"][i] or 0) for i in range(n)]
    if inc["operating_income"][-1] is None:
        raise DataUnavailable(f"{t} does not tag operating income in its SEC XBRL data and it could not be rebuilt "
                              "from pre-tax income and interest (common for banks and insurers); "
                              "the valuation tools require operating income.")

    shares_out = None
    dei = facts.get("facts", {}).get("dei", {}).get("EntityCommonStockSharesOutstanding")
    if dei:
        latest = max(next(iter(dei["units"].values())), key=lambda x: x["end"])
        shares_out = float(latest["val"]) / 1e6
    if not shares_out:
        shares_out = inc["shares_diluted"][-1]

    fin = {
        "ticker": t, "currency": "USD", "units": "USD millions (per-share in USD)",
        "fiscal_years": [_fiscal_year(e) for e in ends], "period_ends": ends,
        "income_statement": inc, "balance_sheet": bal, "cash_flow": cf,
        "shares_outstanding": shares_out,
        "source": {"name": "SEC EDGAR XBRL companyfacts", "kind": "live",
                   "url": f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json",
                   "retrieved_at": fetched, "filings": sorted(filings.values(), key=lambda x: x["filed"])[-6:],
                   "tags_used": tags_used, "derived": derived,
                   "note": "As-reported annual 10-K values; fiscal year labelled by period-end year."},
        "is_demo": False,
    }
    prof = {
        "ticker": t, "name": display_name(subs.get("name") or m["name"]), "sector": subs.get("sicDescription") or "Unknown",
        "industry": subs.get("sicDescription") or "Unknown", "description": f"SIC {subs.get('sic', '')}: {subs.get('sicDescription', '')}",
        "exchange": ", ".join(subs.get("exchanges", []) or []), "currency": "USD", "shares_outstanding": shares_out,
        "default_peers": [], "is_demo": False, "cik": cik,
        "source": {"name": "SEC EDGAR submissions API", "kind": "live"},
    }
    return fin, prof


PIT_LINES = {"revenue": ("income_statement", False), "net_income": ("income_statement", False),
             "eps_diluted": ("income_statement", False), "shares_diluted": ("income_statement", False),
             "operating_income": ("income_statement", False), "total_equity": ("balance_sheet", True),
             "long_term_debt": ("balance_sheet", True), "short_term_debt": ("balance_sheet", True),
             "operating_cash_flow": ("cash_flow", False), "capital_expenditures": ("cash_flow", False)}


def _original_annual_facts(facts: dict, tag: str, instant: bool) -> dict[str, dict]:
    """{period_end: fact} keeping the EARLIEST annual filing of each period - the value as first
    reported, before any restatement in a later 10-K's comparative columns."""
    node = facts.get("us-gaap", {}).get(tag)
    if not node:
        return {}
    out: dict[str, dict] = {}
    for f in next(iter(node["units"].values())):
        if f.get("form") not in ("10-K", "10-K/A", "20-F", "40-F") or f.get("fp") != "FY":
            continue
        if not instant:
            if "start" not in f:
                continue
            if not 350 <= (dt.date.fromisoformat(f["end"]) - dt.date.fromisoformat(f["start"])).days <= 380:
                continue
        prev = out.get(f["end"])
        if prev is None or f["filed"] < prev["filed"]:
            out[f["end"]] = f
    return out


def sec_pit_fundamentals(ticker: str) -> list[dict]:
    """Point-in-time annual fundamentals: one record per fiscal year with the values as originally
    filed and ``available`` = the filing date of the first 10-K that reported revenue for that year.
    A backtest may use a record only on or after that date."""
    t = ticker.upper()
    m = sec_ticker_map().get(t)
    if not m:
        raise DataUnavailable(f"{t} was not found in the SEC EDGAR ticker list.")
    cik = f"{m['cik']:010d}"
    facts, _ = _http_get_json(f"{get_settings().sec_base_url}/api/xbrl/companyfacts/CIK{cik}.json",
                              bucket=SEC_BUCKET, headers=_sec_headers(), cache_key=f"sec:facts:{cik}",
                              ttl=get_settings().cache_ttl_seconds)
    f = facts.get("facts", {})
    by_line: dict[str, dict[str, dict]] = {}
    for line, (stmt, instant) in PIT_LINES.items():
        merged: dict[str, dict] = {}
        for tag in TAGS[stmt][line]:
            for end, fact in _original_annual_facts(f, tag, instant).items():
                merged.setdefault(end, fact)          # first tag in priority order wins
        by_line[line] = merged
    records = []
    for end, rev in sorted(by_line["revenue"].items()):
        rec: dict[str, Any] = {"period_end": end, "fiscal_year": _fiscal_year(end), "available": rev["filed"], "accession": rev["accn"]}
        for line in PIT_LINES:
            fact = by_line[line].get(end)
            if fact is None:
                rec[line] = None
                continue
            v = float(fact["val"])
            if line not in PER_SHARE:
                v /= 1e6
            rec[line] = -abs(v) if line in NEGATE else v
        records.append(rec)
    return records


# ------------------------------------------------------------------------------ Tiingo
def tiingo_prices(ticker: str, start: str = "2019-01-01") -> dict:
    key = get_settings().tiingo_api_key
    if not key:
        raise DataUnavailable("Live prices need a free Tiingo API key (set TIINGO_API_KEY).")
    t = ticker.upper()
    rows, fetched = _http_get_json(f"{get_settings().tiingo_base_url}/tiingo/daily/{t.lower()}/prices",
                                   bucket=TIINGO_BUCKET, headers={"Authorization": f"Token {key}"},
                                   params={"startDate": start}, cache_key=f"tiingo:{t}:{start}",
                                   ttl=get_settings().live_history_ttl_seconds)
    return parse_tiingo(rows, fetched)


def parse_tiingo(rows: list[dict], fetched: str) -> dict:
    if not rows:
        raise DataUnavailable("No price history returned.")
    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["date"]).dt.tz_localize(None).dt.normalize()
    df = df.set_index("date").sort_index()
    frame = df[["open", "high", "low", "close", "volume"]].astype(float)
    dividends = df.loc[df.get("divCash", 0) > 0, "divCash"].astype(float) if "divCash" in df else pd.Series(dtype=float)
    splits = df.loc[df.get("splitFactor", 1) != 1, "splitFactor"].astype(float) if "splitFactor" in df else pd.Series(dtype=float)
    return {"frame": frame, "dividends": dividends, "splits": splits,
            "source": {"name": "Tiingo end-of-day prices", "kind": "live", "retrieved_at": fetched,
                       "url": "https://www.tiingo.com/"}}


# ------------------------------------------------------------------------------ intraday quotes
NY = ZoneInfo("America/New_York")
_tracked: set[str] = set()
_quote_lock = threading.Lock()


def market_session(now: dt.datetime | None = None) -> dict:
    """US equity regular session (9:30-16:00 ET, Mon-Fri). Exchange holidays are not modelled:
    on a holiday the app simply finds no newer quote and keeps showing the last close."""
    now = (now or dt.datetime.now(dt.UTC)).astimezone(NY)
    open_t, close_t = now.replace(hour=9, minute=30, second=0, microsecond=0), now.replace(hour=16, minute=0, second=0, microsecond=0)
    is_open = (now.weekday() < 5 and open_t <= now < close_t) or get_settings().live_force_market_open
    return {"open": is_open, "now_et": now.isoformat(timespec="seconds"), "timezone": "America/New_York",
            "session": "Regular session 09:30-16:00 ET, Mon-Fri (holidays not modelled)"}


def track(tickers: list[str]) -> None:
    """Add tickers to the set refreshed together in one batched quote request."""
    _tracked.update(t.upper() for t in tickers)


def iex_quotes(tickers: list[str]) -> dict[str, dict]:
    """Latest intraday quote per ticker from Tiingo IEX (free tier: IEX-exchange last sale).

    Every tracked ticker is refreshed in a single request at most once per
    ``live_quote_ttl_seconds``, so the request count does not grow with the number of tickers.
    Returns {} when there is no key, outside market hours, or when the endpoint fails; callers then
    fall back to end-of-day prices."""
    s = get_settings()
    if not s.tiingo_api_key or not tickers:
        return {}
    track(tickers)
    want = [t.upper() for t in tickers]
    with _quote_lock:
        entry = cache_get("iex:batch", STALE_MAX_SECONDS)
        quotes = entry["data"]["quotes"] if entry else {}
        asked = set(entry["data"].get("asked", [])) if entry else set()
        age_ok = cache_get("iex:batch", s.live_quote_ttl_seconds) is not None
        missing = any(t not in asked for t in want)  # never requested (absent from IEX is fine)
        # Refresh when a ticker was never fetched, or when the copy is older than the TTL while the
        # market is open. Outside market hours the last quote stays valid, which saves requests.
        if missing or (not age_ok and market_session()["open"]):
            try:
                rows, _ = _fetch_json(f"{s.tiingo_base_url}/iex/", bucket=TIINGO_BUCKET,
                                      headers={"Authorization": f"Token {s.tiingo_api_key}"},
                                      params={"tickers": ",".join(sorted(_tracked))}, cache_key="iex:raw")
                quotes = {q["ticker"].upper(): _parse_iex(q) for q in rows if q.get("ticker")}
                payload = {"quotes": quotes, "asked": sorted(_tracked)}
                entry = {"data": payload, "fetched_at": cache_put("iex:batch", payload)}
            except DataUnavailable as e:
                log.warning("Intraday quotes unavailable, using last copy: %s", e)
    fetched = entry["fetched_at"] if entry else None
    return {t: {**quotes[t], "fetched_at": fetched} for t in want if t in quotes}


def _parse_iex(q: dict) -> dict:
    last = q.get("tngoLast") or q.get("last") or q.get("lastSalePrice")
    return {"last": None if last is None else float(last),
            "prev_close": None if q.get("prevClose") is None else float(q["prevClose"]),
            "open": q.get("open"), "high": q.get("high"), "low": q.get("low"),
            "volume": q.get("volume"), "timestamp": q.get("timestamp")}


def overlay_quote(p: dict, q: dict | None) -> dict:
    """Lay an intraday quote over end-of-day history: update today's bar, or append a provisional
    one when the history ends on an earlier session. The history itself is never altered."""
    if not q or q.get("last") is None or not q.get("timestamp"):
        return p
    ts = pd.Timestamp(q["timestamp"])
    day = (ts.tz_convert(NY) if ts.tzinfo else ts).tz_localize(None).normalize()
    f = p["frame"].copy()
    last_day = f.index[-1]
    if day < last_day:
        return p
    last = float(q["last"])
    if day == last_day:
        f.loc[day, "close"] = last
        f.loc[day, "high"] = max(float(f.loc[day, "high"]), last)
        f.loc[day, "low"] = min(float(f.loc[day, "low"]), last)
    else:
        o = float(q["open"]) if q.get("open") else last
        f.loc[day] = [o, max(float(q.get("high") or last), last, o), min(float(q.get("low") or last), last, o),
                      last, float(q.get("volume") or 0)]
    src = {**p["source"], "name": f"{p['source']['name']} + Tiingo IEX intraday",
           "quote_time": ts.isoformat(), "retrieved_at": q.get("fetched_at") or p["source"].get("retrieved_at"),
           "note": "Latest bar uses the IEX last sale (intraday, may differ from the consolidated close)."}
    return {**p, "frame": f.sort_index(), "source": src}
