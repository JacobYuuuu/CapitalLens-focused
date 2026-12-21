"""CapitalLens API (FastAPI)."""
from __future__ import annotations

import datetime as dt
import logging
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from . import analysis
from . import auth
from .auth import current_owner
from .ai import assistant
from .config import get_settings
from .data import demo, service
from .data.live import DataUnavailable
from .data.live import market_session as live_market_session
from .data.service import clean
from .db import PortfolioRecord, get_session, init_db, list_portfolios
from .finance import dcf
from .finance.wacc import WaccInputs, compute_wacc

log = logging.getLogger("capitallens")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    from .db import SessionLocal
    with SessionLocal() as s:
        if auth.sessions_enabled():
            auth.purge_guests(s)   # each guest gets its own examples when its workspace is created
        else:
            auth.seed_owner(s, None)
    yield


app = FastAPI(title="CapitalLens API", version="1.0.0", lifespan=lifespan,
              description="Financial analytics: research, DCF, comps, portfolio risk, Monte Carlo, AI research, reports.")
app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origins.split(","), allow_methods=["*"], allow_headers=["*"],
                   allow_credentials=True)
app.middleware("http")(auth.session_middleware)
app.include_router(auth.router)


@app.exception_handler(DataUnavailable)
async def _data_unavailable(_: Request, exc: DataUnavailable):
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(ValueError)
async def _value_error(_: Request, exc: ValueError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


# ------------------------------------------------------------------------- meta
@app.get("/api/health")
def health():
    return {"status": "ok", "time": dt.datetime.now(dt.UTC).isoformat()}


@app.get("/api/meta")
def meta():
    s = get_settings()
    return {
        "demo_as_of": demo.DEMO_AS_OF.date().isoformat(),
        "live_data_enabled": service.live_enabled(),
        "live_prices_available": service.live_prices(),
        "sec_user_agent_set": "@" in s.sec_user_agent,
        "quote_refresh_seconds": s.live_quote_ttl_seconds,
        "market": live_market_session(),
        "example_live_ticker": service.live_universe_tickers()[0] if service.live_prices() else None,
        "llm_configured": bool(s.anthropic_api_key and not s.public_demo),
        "llm_model": s.llm_model if s.anthropic_api_key and not s.public_demo else None,
        "risk_free_rate": s.risk_free_rate, "equity_risk_premium": s.equity_risk_premium,
        "universe": service.universe(), "example_ticker": "NVTK",
        "sessions_enabled": auth.sessions_enabled(), "accounts_enabled": auth.accounts_enabled(),
        "public_demo": bool(s.public_demo),
    }


# ------------------------------------------------------------------------- market
@app.get("/api/market/indices")
def indices():
    return clean(service.indices())


@app.get("/api/market/sectors")
def sectors():
    return clean(service.sector_performance())


@app.get("/api/market/overview")
def overview(tickers: str | None = None):
    items = [service.snapshot(t) for t in tickers.split(",")] if tickers else service.market_overview()
    return clean(items)


@app.get("/api/search")
def search(q: str = ""):
    return service.search(q)


@app.get("/api/quote/{ticker}")
def quote(ticker: str):
    return clean(service.quote(ticker))


@app.get("/api/prices/{ticker}")
def prices(ticker: str, start: str | None = None):
    return clean(service.ohlcv(ticker, start))


# ------------------------------------------------------------------------- research
@app.get("/api/company/{ticker}")
def company(ticker: str):
    r = analysis.research(ticker)
    return clean(r)


@app.get("/api/compare")
def compare_companies(tickers: str, period: str = "1Y"):
    from . import comparison
    try:
        return clean(comparison.compare(tickers.split(","), period))
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.get("/api/company/{ticker}/peers")
def peers(ticker: str, peers: str | None = None):
    lst = [p for p in peers.split(",") if p] if peers is not None else None
    return clean(analysis.comps_for(ticker, lst))


# ------------------------------------------------------------------------- valuation
class WaccBody(BaseModel):
    risk_free_rate: float = Field(ge=-0.01, le=0.2)
    beta: float = Field(ge=-1, le=5)
    equity_risk_premium: float = Field(ge=0, le=0.2)
    pre_tax_cost_of_debt: float = Field(ge=0, le=0.3)
    tax_rate: float = Field(ge=0, lt=1)
    equity_value: float = Field(ge=0)
    debt_value: float = Field(ge=0)
    size_premium: float = Field(default=0, ge=-0.05, le=0.1)


class ScenarioBody(BaseModel):
    name: str
    growth_shift: float = 0
    margin_shift: float = 0
    wacc_shift: float = 0
    terminal_growth_shift: float = 0
    exit_multiple_shift: float = 0
    probability: float = Field(default=0, ge=0, le=1)


class DCFBody(BaseModel):
    base_revenue: float
    revenue_growth: list[float]
    ebit_margin: list[float]
    tax_rate: float
    da_pct: list[float]
    capex_pct: list[float]
    nwc_pct: float
    wacc: float
    terminal_growth: float
    exit_multiple: float
    net_debt: float
    shares_outstanding: float
    current_price: float | None = None
    terminal_method: Literal["perpetuity", "exit_multiple"] = "perpetuity"
    mid_year: bool = False
    base_year: int = 2025
    scenarios: list[ScenarioBody] | None = None


@app.get("/api/dcf/{ticker}/defaults")
def dcf_defaults(ticker: str):
    return clean(analysis.dcf_defaults(ticker))


@app.post("/api/wacc")
def wacc(body: WaccBody):
    return clean(compute_wacc(WaccInputs(**body.model_dump())))


@app.post("/api/dcf")
def run_dcf(body: DCFBody):
    data = body.model_dump()
    raw = data.pop("scenarios", None)
    shifts = [dcf.ScenarioShift(**s) for s in raw] if raw else None
    return clean(analysis.full_dcf(dcf.DCFAssumptions(**data), shifts))


# ------------------------------------------------------------------------- portfolio
class HoldingBody(BaseModel):
    ticker: str = Field(min_length=1, max_length=10)
    shares: float = Field(gt=0)
    purchase_price: float = Field(gt=0)
    purchase_date: dt.date


class PortfolioBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    holdings: list[HoldingBody] = Field(min_length=1, max_length=50)


def _holdings(body: list[HoldingBody]) -> list[dict]:
    return [{**h.model_dump(), "ticker": h.ticker.upper(), "purchase_date": h.purchase_date.isoformat()} for h in body]


def _record_out(r: PortfolioRecord) -> dict:
    return {"id": r.id, "name": r.name, "benchmark": r.benchmark, "holdings": r.holdings,
            "updated_at": r.updated_at.isoformat() if r.updated_at else None}


@app.get("/api/portfolios")
def portfolios(s: Session = Depends(get_session), owner=Depends(current_owner)):
    return [_record_out(r) for r in list_portfolios(s, owner)]


def _portfolio(s: Session, pid: int, owner: int | None) -> PortfolioRecord:
    r = s.get(PortfolioRecord, pid)
    if r is None or r.owner_id != owner:
        raise HTTPException(404, "Portfolio not found")
    return r


@app.post("/api/portfolios", status_code=201)
def create_portfolio(body: PortfolioBody, s: Session = Depends(get_session), owner=Depends(current_owner)):
    hs = _holdings(body.holdings)
    analysis.analyze_portfolio(hs)  # validate before saving
    r = PortfolioRecord(owner_id=owner, name=body.name, benchmark=service.benchmark_for([h["ticker"] for h in hs]), holdings=hs)
    s.add(r); s.commit()
    return _record_out(r)


@app.put("/api/portfolios/{pid}")
def update_portfolio(pid: int, body: PortfolioBody, s: Session = Depends(get_session), owner=Depends(current_owner)):
    r = _portfolio(s, pid, owner)
    hs = _holdings(body.holdings)
    analysis.analyze_portfolio(hs)
    r.name, r.holdings = body.name, hs
    r.benchmark = service.benchmark_for([h["ticker"] for h in hs])
    r.updated_at = dt.datetime.now(dt.UTC)
    s.commit()
    return _record_out(r)


@app.delete("/api/portfolios/{pid}", status_code=204)
def delete_portfolio(pid: int, s: Session = Depends(get_session), owner=Depends(current_owner)):
    r = _portfolio(s, pid, owner)
    s.delete(r); s.commit()
    return Response(status_code=204)


@app.post("/api/portfolio/analyze")
def analyze(body: PortfolioBody):
    res, _ = analysis.analyze_portfolio(_holdings(body.holdings))
    return clean(res)


class MonteCarloBody(BaseModel):
    holdings: list[HoldingBody] = Field(min_length=1, max_length=50)
    horizon_days: int = Field(default=252, ge=1, le=2520)
    n_sims: int = Field(default=10_000, ge=100, le=50_000)
    method: Literal["normal", "student_t", "bootstrap"] = "normal"
    lookback_years: float = Field(default=3, gt=0.25, le=10)
    annual_return_override: float | None = Field(default=None, ge=-0.5, le=1)
    annual_vol_override: float | None = Field(default=None, gt=0, le=2)
    initial_value: float | None = Field(default=None, gt=0)
    seed: int | None = 42


# A public demo runs on a small shared server (a fraction of one CPU), so one visitor's 50,000-path,
# 10-year run must not stall everyone else. There the path count is reduced to fit a work budget
# (paths x days x holdings) and the response says so; locally the full range stays available.
PUBLIC_DEMO_MC_BUDGET = 10_000 * 252 * 12   # a full 10,000-path, 1-year run for up to 12 holdings
PUBLIC_DEMO_MC_MIN_PATHS = 1_000


def _public_demo_paths(n_sims: int, horizon_days: int, n_assets: int) -> int:
    fit = PUBLIC_DEMO_MC_BUDGET // (horizon_days * max(n_assets, 1))
    if fit < PUBLIC_DEMO_MC_MIN_PATHS:
        raise HTTPException(422, f"The public demo cannot simulate {n_assets} holdings over {horizon_days} trading days "
                                 "on its shared server. Choose a shorter horizon, or run CapitalLens locally.")
    return min(n_sims, int(fit // 100 * 100))


@app.post("/api/montecarlo")
def montecarlo(body: MonteCarloBody):
    n_sims, notice = body.n_sims, None
    if get_settings().public_demo:
        n_assets = len({h.ticker.upper() for h in body.holdings})
        n_sims = _public_demo_paths(body.n_sims, body.horizon_days, n_assets)
        if n_sims < body.n_sims:
            notice = (f"Public demo: {n_sims:,} paths instead of the {body.n_sims:,} requested, so this run fits the shared "
                      "server. Fewer paths make the tails (VaR, CVaR, 5th/95th percentiles) less precise; run CapitalLens "
                      "locally for the full count.")
    out = analysis.monte_carlo(_holdings(body.holdings), body.horizon_days, n_sims, body.method,
                               body.lookback_years, body.annual_return_override, body.annual_vol_override,
                               body.seed, body.initial_value)
    out["notice"] = notice
    return clean(out)


# ------------------------------------------------------------------------- AI
class AssistantBody(BaseModel):
    task: Literal["summary", "ratios", "trends", "valuation", "risks", "compare", "report", "question"]
    tickers: list[str] = Field(min_length=1, max_length=4)
    question: str | None = Field(default=None, max_length=2000)
    use_llm: bool | None = None


@app.post("/api/assistant")
def ask(body: AssistantBody):
    return assistant.run(body.task, [t.upper() for t in body.tickers], body.question, body.use_llm)


# ------------------------------------------------------------------------- reports
class ReportBody(BaseModel):
    ticker: str
    peers: list[str] | None = None
    dcf: DCFBody | None = None
    portfolio_id: int | None = None
    format: Literal["pdf", "xlsx"] = "pdf"


@app.post("/api/reports")
def report(body: ReportBody, s: Session = Depends(get_session), owner=Depends(current_owner)):
    from .reports.builder import build_report_data
    from .reports.excel import render_excel
    from .reports.pdf import render_pdf
    holdings = None
    if body.portfolio_id is not None:
        holdings = _portfolio(s, body.portfolio_id, owner).holdings
    a = None
    if body.dcf:
        d = body.dcf.model_dump(); d.pop("scenarios", None)
        a = dcf.DCFAssumptions(**d)
    data = build_report_data(body.ticker.upper(), body.peers, a, holdings)
    stamp = dt.date.today().isoformat()
    if body.format == "pdf":
        return Response(render_pdf(data), media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="CapitalLens_{body.ticker.upper()}_{stamp}.pdf"'})
    return Response(render_excel(data), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="CapitalLens_{body.ticker.upper()}_{stamp}.xlsx"'})




# ------------------------------------------------------------------------- screener
@app.get("/api/screener")
def screener_universe():
    from . import screening
    return clean(screening.universe_rows())


class ScreenExportColumn(BaseModel):
    key: str
    label: str
    fmt: str | None = None


class ScreenExportBody(BaseModel):
    columns: list[ScreenExportColumn] = Field(min_length=1, max_length=60)
    rows: list[dict] = Field(max_length=2000)
    title: str = Field(default="CapitalLens stock screen", max_length=200)
    note: str = Field(default="", max_length=1000)


@app.post("/api/screener/export")
def screener_export(body: ScreenExportBody):
    from . import screening
    keys = {c.key for c in body.columns}
    rows = [{k: v for k, v in r.items() if k in keys and (v is None or isinstance(v, (int, float, str)))} for r in body.rows]
    data = screening.export_xlsx([c.model_dump() for c in body.columns], rows, body.title, body.note)
    stamp = dt.date.today().isoformat()
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="CapitalLens_screen_{stamp}.xlsx"'})


# ---------------------------------------------------------------------------- macro
@app.get("/api/macro")
def macro_dashboard():
    from .data import macro
    try:
        return clean(macro.dashboard())
    except DataUnavailable as e:
        raise HTTPException(503, str(e)) from e


# ---------------------------------------------------------------------------- backtester
class BacktestBody(BaseModel):
    strategy: Literal["buy_hold", "equal_weight", "market_cap", "ma_crossover", "momentum", "value", "growth", "dividend", "screen"]
    tickers: list[str] | None = Field(default=None, max_length=30)
    benchmark: str | None = Field(default=None, max_length=12)
    start: str | None = None
    end: str | None = None
    initial_capital: float = Field(default=100_000, gt=0, le=1e12)
    rebalance: Literal["daily", "weekly", "monthly", "quarterly", "annual"] = "monthly"
    cost_bps: float = Field(default=10, ge=0, le=500)
    max_weight: float = Field(default=1.0, gt=0, le=1)
    cash_weight: float = Field(default=0.0, ge=0, lt=1)
    cash_rate: float = Field(default=0.0, ge=0, le=0.2)
    top_n: int = Field(default=5, ge=1, le=30)
    fast: int = Field(default=50, ge=2, le=400)
    slow: int = Field(default=200, ge=3, le=500)
    filters: list[dict] = Field(default_factory=list, max_length=20)


@app.get("/api/backtest/defaults")
def backtest_defaults():
    from . import backtesting
    return clean(backtesting.defaults())


@app.post("/api/backtest")
def backtest_run(body: BacktestBody):
    from . import backtesting
    try:
        return clean(backtesting.run(body.model_dump()))
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except DataUnavailable as e:
        raise HTTPException(503, str(e)) from e


# ---------------------------------------------------------------------------- optimizer
class HoldingIn(BaseModel):
    ticker: str = Field(max_length=12)
    shares: float = Field(gt=0)
    purchase_price: float = Field(default=0, ge=0)
    purchase_date: str


class OptimizeBody(BaseModel):
    tickers: list[str] = Field(default_factory=list, max_length=25)
    holdings: list[HoldingIn] = Field(default_factory=list, max_length=50)
    benchmark: str | None = Field(default=None, max_length=12)
    lookback_years: float = Field(default=3, ge=1, le=10)
    return_model: Literal["historical", "capm", "custom"] = "historical"
    expected_returns: dict[str, float] = Field(default_factory=dict)
    shrinkage: float = Field(default=0.0, ge=0, le=1)
    risk_free_rate: float | None = Field(default=None, ge=0, le=0.2)
    min_weight: float = Field(default=0.0, ge=0, le=1)
    max_weight: float = Field(default=1.0, gt=0, le=1)
    allow_short: bool = False
    max_short: float = Field(default=0.0, ge=0, le=1)
    target_return: float | None = Field(default=None, ge=-1, le=2)
    target_volatility: float | None = Field(default=None, gt=0, le=2)
    bootstrap: int = Field(default=100, ge=0, le=300)


@app.post("/api/optimize")
def optimize_portfolio(body: OptimizeBody):
    from . import optimization
    d = body.model_dump()
    if d["risk_free_rate"] is None:
        d.pop("risk_free_rate")
    try:
        return clean(optimization.run(d))
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except DataUnavailable as e:
        raise HTTPException(503, str(e)) from e


# ---------------------------------------------------------------------------- options
class OptionLegIn(BaseModel):
    kind: Literal["call", "put", "stock"]
    qty: int = Field(ge=-10_000, le=10_000)
    strike: float | None = Field(default=None, gt=0, le=1e6)
    premium: float | None = Field(default=None, ge=0, le=1e6)


class OptionsBody(BaseModel):
    spot: float = Field(gt=0, le=1e6)
    days: int = Field(ge=0, le=1095)
    vol: float = Field(gt=0, le=5)
    rate: float = Field(ge=-0.05, le=0.3)
    div_yield: float = Field(default=0.0, ge=0, le=0.3)
    legs: list[OptionLegIn] = Field(min_length=1, max_length=8)


class ImpliedVolBody(BaseModel):
    kind: Literal["call", "put"]
    price: float = Field(gt=0)
    spot: float = Field(gt=0)
    strike: float = Field(gt=0)
    days: int = Field(ge=1, le=1095)
    rate: float = Field(ge=-0.05, le=0.3)
    div_yield: float = Field(default=0.0, ge=0, le=0.3)


@app.get("/api/options/defaults")
def options_defaults(ticker: str | None = None):
    from . import options_desk
    return clean(options_desk.defaults(ticker))


@app.get("/api/options/template")
def options_template(name: str, spot: float):
    from . import options_desk
    try:
        return options_desk.templates(name, spot)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.post("/api/options/analyze")
def options_analyze(body: OptionsBody):
    from . import options_desk
    try:
        return clean(options_desk.run(body))
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.post("/api/options/implied-vol")
def options_implied_vol(body: ImpliedVolBody):
    from . import options_desk
    try:
        return clean(options_desk.implied(body))
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


# ---------------------------------------------------------------------------- factor analysis
class FactorBody(BaseModel):
    tickers: list[str] = Field(default_factory=list, max_length=25)
    holdings: list[HoldingIn] = Field(default_factory=list, max_length=50)
    label: str | None = Field(default=None, max_length=120)
    model: Literal["capm", "ff3", "carhart", "ff5", "ff6"] = "ff5"
    frequency: Literal["daily", "monthly"] = "daily"
    lookback_years: float = Field(default=3, ge=1, le=10)
    rolling_window: int | None = Field(default=None, ge=12, le=756)


@app.post("/api/factors")
def factor_exposures(body: FactorBody):
    from . import factor_analysis
    try:
        return clean(factor_analysis.run(body.model_dump()))
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


# ---------------------------------------------------------------------------- earnings
@app.get("/api/earnings/calendar")
def earnings_calendar():
    from . import earnings_center
    return clean(earnings_center.calendar())


@app.get("/api/earnings/{ticker}")
def earnings(ticker: str):
    from . import earnings_center
    return clean(earnings_center.analyze(ticker))


# ---------------------------------------------------------------------------- investment theses
class ThesisCreate(BaseModel):
    ticker: str = Field(min_length=1, max_length=12)
    title: str = Field(default="", max_length=200)
    content: dict | None = None


class ThesisSave(BaseModel):
    title: str = Field(default="", max_length=200)
    content: dict
    note: str = Field(default="", max_length=300)


class ThesisImport(BaseModel):
    ticker: str = Field(min_length=1, max_length=12)
    kind: Literal["dcf", "comps"]
    model: DCFBody | None = None
    peers: list[str] | None = Field(default=None, max_length=12)


def _thesis(s: Session, tid: int, owner: int | None):
    from .db import ThesisRecord
    rec = s.get(ThesisRecord, tid)
    if rec is None or rec.owner_id != owner:
        raise HTTPException(404, "Thesis not found")
    return rec


@app.get("/api/theses")
def list_theses(ticker: str | None = None, s: Session = Depends(get_session), owner=Depends(current_owner)):
    from . import theses
    return theses.list_all(s, ticker, owner)


@app.post("/api/theses", status_code=201)
def create_thesis(body: ThesisCreate, s: Session = Depends(get_session), owner=Depends(current_owner)):
    from . import theses
    try:
        rec = theses.create(s, body.ticker, body.title, body.content, owner=owner)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return clean(theses.detail(s, rec))


@app.get("/api/theses/{tid}")
def get_thesis(tid: int, s: Session = Depends(get_session), owner=Depends(current_owner)):
    from . import theses
    return clean(theses.detail(s, _thesis(s, tid, owner)))


@app.put("/api/theses/{tid}")
def save_thesis(tid: int, body: ThesisSave, s: Session = Depends(get_session), owner=Depends(current_owner)):
    from . import theses
    try:
        rec, changed = theses.save(s, _thesis(s, tid, owner), body.title, body.content, body.note)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return clean({**theses.detail(s, rec), "changed": changed})


@app.delete("/api/theses/{tid}", status_code=204)
def delete_thesis(tid: int, s: Session = Depends(get_session), owner=Depends(current_owner)):
    from . import theses
    theses.delete(s, _thesis(s, tid, owner))
    return Response(status_code=204)


@app.get("/api/theses/{tid}/revisions/{version}")
def thesis_revision(tid: int, version: int, s: Session = Depends(get_session), owner=Depends(current_owner)):
    from . import theses
    _thesis(s, tid, owner)
    r = theses.revision(s, tid, version)
    if r is None:
        raise HTTPException(404, "Revision not found")
    return clean({"version": r.version, "note": r.note, "created_at": r.created_at.isoformat(),
                  "price_at_save": r.price_at_save, "content": r.content, "weighted": theses.weighted_target(r.content["scenarios"])})


@app.get("/api/theses/{tid}/export.md")
def export_thesis(tid: int, s: Session = Depends(get_session), owner=Depends(current_owner)):
    from . import theses
    rec = _thesis(s, tid, owner)
    md = theses.to_markdown(theses.detail(s, rec))
    name = f"{rec.ticker}-thesis-v{rec.version}.md"
    return Response(md, media_type="text/markdown; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.post("/api/thesis-tools/import")
def thesis_import(body: ThesisImport):
    from . import theses
    try:
        if body.kind == "dcf":
            return clean(theses.import_dcf(body.ticker, body.model.model_dump() if body.model else None))
        return clean(theses.import_comps(body.ticker, body.peers))
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.get("/api/thesis-tools/summary/{ticker}")
def thesis_financial_summary(ticker: str):
    from . import theses
    return theses.financial_summary(ticker)


# ------------------------------------------------------------------ three-statement model
class StatementModelBody(BaseModel):
    ticker: str
    assumptions: dict
    wacc: float | None = None


@app.get("/api/model3/{ticker}/defaults")
def statement_model_defaults(ticker: str):
    from . import statement_model
    return clean(statement_model.defaults(ticker))


@app.post("/api/model3")
def statement_model_run(body: StatementModelBody):
    from . import statement_model
    try:
        return clean(statement_model.run(body.ticker, body.assumptions, body.wacc))
    except (ValueError, TypeError) as e:
        raise HTTPException(422, str(e)) from e


# ------------------------------------------------------------------ LBO
class LBOBody(BaseModel):
    ticker: str | None = None
    assumptions: dict
    target_irr: float = 0.20


@app.get("/api/lbo/{ticker}/defaults")
def lbo_defaults(ticker: str):
    from . import lbo_model
    return clean(lbo_model.defaults(ticker))


@app.post("/api/lbo")
def lbo_run(body: LBOBody):
    from . import lbo_model
    try:
        return clean(lbo_model.run(body.ticker, body.assumptions, body.target_irr))
    except (ValueError, TypeError) as e:
        raise HTTPException(422, str(e)) from e


# ------------------------------------------------------------------ M&A
class MergerBody(BaseModel):
    assumptions: dict


@app.get("/api/merger/defaults")
def merger_defaults(acquirer: str, target: str | None = None):
    from . import merger_model
    return clean(merger_model.defaults(acquirer, target))


@app.post("/api/merger")
def merger_run(body: MergerBody):
    from . import merger_model
    try:
        return clean(merger_model.run(body.assumptions))
    except (ValueError, TypeError) as e:
        raise HTTPException(422, str(e)) from e


# ------------------------------------------------------------------ FP&A workspace
class FpaUpload(BaseModel):
    name: str = ""
    units: str = "$"
    filename: str
    content_b64: str


class FpaForecastBody(BaseModel):
    method: Literal["run_rate", "trend", "attainment", "budget"] = "run_rate"
    horizon: int = Field(12, ge=1, le=24)
    lookback: int = Field(3, ge=1, le=24)


class FpaDriversBody(BaseModel):
    assumptions: dict
    scenarios: dict | None = None


def _fpa_book(s: Session, ds: str, owner: int | None):
    from . import fpa_workspace
    try:
        return fpa_workspace.load(s, ds, owner)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e


@app.get("/api/fpa/datasets")
def fpa_datasets(s: Session = Depends(get_session), owner=Depends(current_owner)):
    from . import fpa_workspace
    return fpa_workspace.list_datasets(s, owner)


@app.post("/api/fpa/datasets", status_code=201)
def fpa_upload(body: FpaUpload, s: Session = Depends(get_session), owner=Depends(current_owner)):
    import base64
    import binascii

    from . import fpa_workspace
    try:
        content = base64.b64decode(body.content_b64, validate=True)
    except (binascii.Error, ValueError) as e:
        raise HTTPException(422, "The file could not be decoded.") from e
    try:
        return clean(fpa_workspace.create(s, body.name, body.units, body.filename, content, owner))
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.delete("/api/fpa/datasets/{ds}", status_code=204)
def fpa_delete(ds: str, s: Session = Depends(get_session), owner=Depends(current_owner)):
    from . import fpa_workspace
    try:
        fpa_workspace.delete(s, ds, owner)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return Response(status_code=204)


@app.get("/api/fpa/template.csv")
def fpa_template():
    from . import fpa_workspace
    return Response(fpa_workspace.template_csv(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="capitallens-fpa-template.csv"'})


@app.get("/api/fpa/{ds}/overview")
def fpa_overview(ds: str, month: str | None = None, period: Literal["month", "quarter", "ytd"] = "month", s: Session = Depends(get_session), owner=Depends(current_owner)):
    from . import fpa_workspace
    b, meta = _fpa_book(s, ds, owner)
    try:
        return clean(fpa_workspace.overview(b, meta, month, period))
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.post("/api/fpa/{ds}/forecast")
def fpa_forecast(ds: str, body: FpaForecastBody, s: Session = Depends(get_session), owner=Depends(current_owner)):
    from .finance import fpa
    b, _ = _fpa_book(s, ds, owner)
    try:
        return clean(fpa.rolling_forecast(b, body.method, body.horizon, body.lookback))
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.get("/api/fpa/{ds}/drivers")
def fpa_driver_defaults(ds: str, s: Session = Depends(get_session), owner=Depends(current_owner)):
    from . import fpa_workspace
    b, meta = _fpa_book(s, ds, owner)
    return clean(fpa_workspace.driver_defaults(b, meta))


@app.post("/api/fpa/drivers")
def fpa_drivers(body: FpaDriversBody):
    from .finance import fpa
    try:
        a = fpa.DriverAssumptions(**body.assumptions)
        return clean({"plan": fpa.driver_model(a), "scenarios": fpa.scenario_analysis(a, body.scenarios)})
    except (ValueError, TypeError) as e:
        raise HTTPException(422, str(e)) from e


@app.get("/api/fpa/{ds}/report.{fmt}")
def fpa_report(ds: str, fmt: Literal["xlsx", "pdf"], month: str | None = None, s: Session = Depends(get_session), owner=Depends(current_owner)):
    from . import fpa_workspace
    b, meta = _fpa_book(s, ds, owner)
    m = month or b.last_actual
    try:
        if fmt == "xlsx":
            data, mt = fpa_workspace.report_xlsx(b, meta, m), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        else:
            data, mt = fpa_workspace.report_pdf(b, meta, m), "application/pdf"
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    slug = "".join(ch if ch.isalnum() else "-" for ch in meta["name"].lower()).strip("-")
    return Response(data, media_type=mt, headers={"Content-Disposition": f'attachment; filename="capitallens-{slug}-{m}.{fmt}"'})


# ------------------------------------------------------------------ saved models
class SavedModelCreate(BaseModel):
    kind: Literal["dcf", "model3", "lbo", "merger"]
    ticker: str
    name: str
    content: dict
    note: str = ""


class SavedModelSave(BaseModel):
    content: dict
    note: str = ""
    name: str | None = None


def _saved(s: Session, owner, mid: int):
    from . import saved_models
    try:
        return saved_models.get(s, owner, mid)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e


@app.get("/api/models")
def list_saved_models(kind: str | None = None, ticker: str | None = None, s: Session = Depends(get_session), owner=Depends(current_owner)):
    from . import saved_models
    return clean(saved_models.list_models(s, owner, kind, ticker))


@app.post("/api/models", status_code=201)
def create_saved_model(body: SavedModelCreate, s: Session = Depends(get_session), owner=Depends(current_owner)):
    from . import saved_models
    try:
        return clean(saved_models.create(s, owner, body.kind, body.ticker, body.name, body.content, body.note))
    except (ValueError, TypeError, KeyError) as e:
        raise HTTPException(422, f"Not a valid model: {e}") from e


@app.get("/api/models/{mid}")
def get_saved_model(mid: int, s: Session = Depends(get_session), owner=Depends(current_owner)):
    from . import saved_models
    return clean(saved_models.detail(s, _saved(s, owner, mid)))


@app.put("/api/models/{mid}")
def save_saved_model(mid: int, body: SavedModelSave, s: Session = Depends(get_session), owner=Depends(current_owner)):
    from . import saved_models
    try:
        return clean(saved_models.save(s, _saved(s, owner, mid), body.content, body.note, body.name))
    except (ValueError, TypeError, KeyError) as e:
        raise HTTPException(422, f"Not a valid model: {e}") from e


@app.get("/api/models/{mid}/versions/{version}")
def get_saved_model_version(mid: int, version: int, s: Session = Depends(get_session), owner=Depends(current_owner)):
    from . import saved_models
    try:
        return clean(saved_models.revision(s, _saved(s, owner, mid), version))
    except LookupError as e:
        raise HTTPException(404, str(e)) from e


@app.post("/api/models/{mid}/restore/{version}")
def restore_saved_model(mid: int, version: int, s: Session = Depends(get_session), owner=Depends(current_owner)):
    from . import saved_models
    try:
        return clean(saved_models.restore(s, _saved(s, owner, mid), version))
    except LookupError as e:
        raise HTTPException(404, str(e)) from e


@app.delete("/api/models/{mid}", status_code=204)
def delete_saved_model(mid: int, s: Session = Depends(get_session), owner=Depends(current_owner)):
    from . import saved_models
    saved_models.delete(s, _saved(s, owner, mid))
    return Response(status_code=204)


# ------------------------------------------------------------------------- alerts
class AlertCreate(BaseModel):
    ticker: str
    kind: str
    threshold: float
    model_id: int | None = None
    note: str = ""


class AlertPatch(BaseModel):
    threshold: float | None = None
    active: bool | None = None
    note: str | None = None


@app.get("/api/alerts")
def check_alerts(s: Session = Depends(get_session), owner=Depends(current_owner)):
    """Evaluates every alert against the latest data, records new events, and returns alerts plus recent events."""
    from . import alerts
    return clean(alerts.check(s, owner))


@app.post("/api/alerts", status_code=201)
def create_alert(body: AlertCreate, s: Session = Depends(get_session), owner=Depends(current_owner)):
    from . import alerts
    try:
        a = alerts.create(s, owner, body.ticker, body.kind, body.threshold, body.model_id, body.note)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return {"id": a.id}


@app.patch("/api/alerts/{aid}")
def patch_alert(aid: int, body: AlertPatch, s: Session = Depends(get_session), owner=Depends(current_owner)):
    from . import alerts
    try:
        a = alerts.update(s, owner, aid, **body.model_dump())
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return {"id": a.id, "active": a.active, "threshold": a.threshold}


@app.delete("/api/alerts/{aid}", status_code=204)
def delete_alert(aid: int, s: Session = Depends(get_session), owner=Depends(current_owner)):
    from . import alerts
    try:
        alerts.delete(s, owner, aid)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    return Response(status_code=204)


# ------------------------------------------------------------------------- watchlists
class WatchlistBody(BaseModel):
    name: str | None = None
    tickers: list[str] | None = None


@app.get("/api/watchlists")
def get_watchlists(seed: str | None = None, s: Session = Depends(get_session), owner=Depends(current_owner)):
    """All watchlists. ``seed`` (comma-separated) creates the first list when there are none yet."""
    from . import watchlists
    try:
        return watchlists.list_all(s, owner, [t for t in seed.split(",") if t] if seed is not None else None)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.post("/api/watchlists", status_code=201)
def create_watchlist(body: WatchlistBody, s: Session = Depends(get_session), owner=Depends(current_owner)):
    from . import watchlists
    try:
        return watchlists.create(s, owner, body.name or "", body.tickers or [])
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.put("/api/watchlists/{wid}")
def update_watchlist(wid: int, body: WatchlistBody, s: Session = Depends(get_session), owner=Depends(current_owner)):
    from . import watchlists
    try:
        return watchlists.update(s, owner, wid, body.name, body.tickers)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.delete("/api/watchlists/{wid}", status_code=204)
def delete_watchlist(wid: int, s: Session = Depends(get_session), owner=Depends(current_owner)):
    from . import watchlists
    try:
        watchlists.delete(s, owner, wid)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return Response(status_code=204)
