"""Options workspace: market inputs for an underlying, strategy analysis and implied volatility.

No option-chain data is used. The free data sources in this project (SEC EDGAR, Tiingo's
free tier) do not include option quotes, so every option price here is a Black-Scholes-Merton
theoretical value from the inputs shown, and the volatility default is historical
(realized), not implied.
"""
from __future__ import annotations

from .config import get_settings
from .data import service
from .finance import options as opt
from .finance import screener
from .finance.timeseries import total_return_index

ASSUMPTIONS = [
    "Prices are Black-Scholes-Merton theoretical values for European options, not market quotes. "
    "No option-chain data is used.",
    "US single-stock options are American. Early exercise can add value to puts and to calls before a "
    "dividend, so European values understate those slightly.",
    "Volatility, the risk-free rate and the dividend yield are constant to expiry. Real markets show a "
    "volatility smile and term structure, so one volatility cannot price every strike.",
    "The default volatility is the underlying's 1-year historical (realized) volatility, not implied "
    "volatility. Replace it with an implied volatility if you have one.",
    "The probability of profit is risk-neutral: it uses the risk-free rate as the drift. It is a model "
    "output, not a forecast of the real-world chance of making money.",
    "Commissions, bid-ask spreads, margin requirements, assignment risk and taxes are not modelled.",
]


def defaults(ticker: str | None) -> dict:
    s = get_settings()
    out = {"risk_free_rate": s.risk_free_rate, "templates": {k: {"name": v["name"], "view": v["view"]}
                                                             for k, v in opt.TEMPLATES.items()},
           "multiplier": opt.MULTIPLIER, "assumptions": ASSUMPTIONS, "underlying": None}
    if not ticker:
        return out
    p = service.prices(ticker)
    close = p["frame"]["close"]
    spot = float(close.iloc[-1])
    tr = total_return_index(close, p["dividends"], p["splits"])
    vol = screener.price_metrics(tr, None)["volatility"]
    dy = screener.ttm_dividend_yield(p["dividends"], p["splits"], spot, close.index[-1])
    out["underlying"] = {
        "ticker": ticker.upper(), "spot": spot, "as_of": str(close.index[-1].date()),
        "hist_vol": vol, "dividend_yield": dy, "is_demo": service.is_demo(ticker), "source": p["source"],
        "strike_step": opt.strike_step(spot),
    }
    return out


def run(body) -> dict:
    T = body.days / opt.DAYS_PER_YEAR
    legs = [opt.Leg(kind=l.kind, qty=l.qty, strike=l.strike, premium=l.premium) for l in body.legs]
    for leg in legs:
        if leg.kind != "stock" and (leg.strike is None or leg.strike <= 0):
            raise ValueError("Every option leg needs a positive strike.")
        if leg.qty == 0:
            raise ValueError("A leg with zero quantity has no effect; remove it or set a quantity.")
    res = opt.analyze(legs, body.spot, T, body.rate, body.vol, body.div_yield)
    res["inputs"] = {"spot": body.spot, "days": body.days, "years": T, "vol": body.vol, "rate": body.rate,
                     "div_yield": body.div_yield}
    res["assumptions"] = ASSUMPTIONS
    return res


def implied(body) -> dict:
    T = body.days / opt.DAYS_PER_YEAR
    iv = opt.implied_vol(body.kind, body.price, body.spot, body.strike, T, body.rate, body.div_yield)
    return {"implied_vol": iv, "check_price": opt.price(body.kind, body.spot, body.strike, T, body.rate, iv, body.div_yield),
            "greeks": opt.greeks(body.kind, body.spot, body.strike, T, body.rate, iv, body.div_yield)}


def templates(name: str, spot: float) -> list[dict]:
    if name not in opt.TEMPLATES:
        raise ValueError(f"Unknown strategy template: {name}")
    return opt.template_legs(name, spot)
