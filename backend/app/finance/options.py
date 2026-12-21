"""Black-Scholes-Merton option pricing, Greeks, implied volatility and multi-leg strategy analysis.

Model: European options on a stock paying a continuous dividend yield q, with constant
volatility sigma and a constant continuously compounded risk-free rate r (Merton 1973).

    d1 = [ln(S/K) + (r - q + sigma^2/2) T] / (sigma sqrt T),   d2 = d1 - sigma sqrt T
    call = S e^{-qT} N(d1) - K e^{-rT} N(d2)
    put  = K e^{-rT} N(-d2) - S e^{-qT} N(-d1)

Greeks are analytic. Units follow trading-desk convention:
    delta  per $1 move in the underlying
    gamma  change in delta per $1 move
    theta  per calendar day (the annual figure / 365)
    vega   per 1 volatility point (the annual figure / 100)
    rho    per 1 percentage point of the risk-free rate (the annual figure / 100)

US single-stock options are American. Early exercise is worth something only for puts and
for calls ahead of a dividend, so European prices here are a lower bound for those; the
page states this. Nothing here uses live option quotes: prices are theoretical.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

import numpy as np
from scipy.optimize import brentq
from scipy.stats import norm

Kind = Literal["call", "put", "stock"]
MULTIPLIER = 100          # shares per US equity option contract
DAYS_PER_YEAR = 365.0


# ---------------------------------------------------------------------------- single option
def _d1_d2(S: float, K: float, T: float, r: float, sigma: float, q: float) -> tuple[float, float]:
    v = sigma * math.sqrt(T)
    d1 = (math.log(S / K) + (r - q + 0.5 * sigma * sigma) * T) / v
    return d1, d1 - v


def price(kind: Kind, S: float, K: float, T: float, r: float, sigma: float, q: float = 0.0) -> float:
    """Theoretical value per share. At or after expiry (T <= 0) it is the intrinsic value."""
    if kind == "stock":
        return S
    if T <= 0 or sigma <= 0:
        # Zero time or zero vol: discounted forward intrinsic value (T=0 -> plain intrinsic).
        T = max(T, 0.0)
        fwd = S * math.exp(-q * T) - K * math.exp(-r * T)
        return max(fwd, 0.0) if kind == "call" else max(-fwd, 0.0)
    d1, d2 = _d1_d2(S, K, T, r, sigma, q)
    if kind == "call":
        return S * math.exp(-q * T) * norm.cdf(d1) - K * math.exp(-r * T) * norm.cdf(d2)
    return K * math.exp(-r * T) * norm.cdf(-d2) - S * math.exp(-q * T) * norm.cdf(-d1)


def greeks(kind: Kind, S: float, K: float, T: float, r: float, sigma: float, q: float = 0.0) -> dict[str, float]:
    """Analytic Greeks per share, in the desk units listed in the module docstring."""
    if kind == "stock":
        return {"delta": 1.0, "gamma": 0.0, "theta": 0.0, "vega": 0.0, "rho": 0.0}
    if T <= 0 or sigma <= 0:
        itm = (S > K) if kind == "call" else (S < K)
        d = (1.0 if itm else 0.0) * (1 if kind == "call" else -1)
        return {"delta": d, "gamma": 0.0, "theta": 0.0, "vega": 0.0, "rho": 0.0}
    d1, d2 = _d1_d2(S, K, T, r, sigma, q)
    sq = math.sqrt(T)
    dq, dr = math.exp(-q * T), math.exp(-r * T)
    pdf = norm.pdf(d1)
    gamma = dq * pdf / (S * sigma * sq)
    vega = S * dq * pdf * sq
    if kind == "call":
        delta = dq * norm.cdf(d1)
        theta = -S * dq * pdf * sigma / (2 * sq) - r * K * dr * norm.cdf(d2) + q * S * dq * norm.cdf(d1)
        rho = K * T * dr * norm.cdf(d2)
    else:
        delta = -dq * norm.cdf(-d1)
        theta = -S * dq * pdf * sigma / (2 * sq) + r * K * dr * norm.cdf(-d2) - q * S * dq * norm.cdf(-d1)
        rho = -K * T * dr * norm.cdf(-d2)
    return {"delta": delta, "gamma": gamma, "theta": theta / DAYS_PER_YEAR, "vega": vega / 100, "rho": rho / 100}


class IVError(ValueError):
    pass


def implied_vol(kind: Literal["call", "put"], market_price: float, S: float, K: float, T: float, r: float,
                q: float = 0.0) -> float:
    """Volatility that makes the model price equal market_price, solved with Brent's method.

    Raises IVError when the price is outside the no-arbitrage bounds, where no volatility fits.
    """
    if T <= 0:
        raise IVError("Implied volatility needs time to expiry.")
    lower = price(kind, S, K, T, r, 0.0, q)          # zero-vol value = discounted intrinsic
    upper = S * math.exp(-q * T) if kind == "call" else K * math.exp(-r * T)
    if market_price <= lower + 1e-10:
        raise IVError(f"Price ${market_price:.2f} is at or below the no-arbitrage minimum ${lower:.2f}.")
    if market_price >= upper:
        raise IVError(f"Price ${market_price:.2f} is at or above the no-arbitrage maximum ${upper:.2f}.")
    f = lambda s: price(kind, S, K, T, r, s, q) - market_price  # noqa: E731
    hi = 5.0
    while f(hi) < 0 and hi < 50:
        hi *= 2
    return brentq(f, 1e-6, hi, xtol=1e-10, maxiter=200)


# ---------------------------------------------------------------------------- strategies
@dataclass
class Leg:
    kind: Kind
    qty: int                    # contracts (options) or shares (stock); negative = short
    strike: float | None = None
    premium: float | None = None  # per share; None = use the model price

    @property
    def units(self) -> float:
        """Shares controlled: contracts x 100 for options, shares for stock."""
        return self.qty * (MULTIPLIER if self.kind != "stock" else 1)


def leg_value(leg: Leg, S: float | np.ndarray, T: float, r: float, sigma: float, q: float):
    if leg.kind == "stock":
        return S
    if np.isscalar(S):
        return price(leg.kind, float(S), leg.strike, T, r, sigma, q)
    return np.array([price(leg.kind, float(s), leg.strike, T, r, sigma, q) for s in S])


def expiry_payoff(legs: list[Leg], S: np.ndarray) -> np.ndarray:
    """Position value at expiry (intrinsic values), before subtracting what was paid."""
    v = np.zeros_like(S, dtype=float)
    for leg in legs:
        if leg.kind == "stock":
            v += leg.units * S
        elif leg.kind == "call":
            v += leg.units * np.maximum(S - leg.strike, 0.0)
        else:
            v += leg.units * np.maximum(leg.strike - S, 0.0)
    return v


def entry_cost(legs: list[Leg], prices: list[float]) -> float:
    """Net cash paid to open (positive = debit, negative = credit)."""
    return float(sum(leg.units * p for leg, p in zip(legs, prices)))


def _expiry_pnl(legs: list[Leg], cost: float, S: np.ndarray) -> np.ndarray:
    return expiry_payoff(legs, S) - cost


def breakevens(legs: list[Leg], cost: float, S_max: float) -> list[float]:
    """Exact break-evens of the piecewise-linear expiry P&L.

    Between consecutive strikes the payoff is linear, so a sign change inside a segment
    has a closed-form root. The last segment is extended to S_max.
    """
    knots = sorted({0.0, *[leg.strike for leg in legs if leg.strike is not None], S_max})
    pts = np.array(knots)
    vals = _expiry_pnl(legs, cost, pts)
    out: list[float] = []
    for a, b, va, vb in zip(pts[:-1], pts[1:], vals[:-1], vals[1:]):
        if abs(va) < 1e-9 and a > 0:
            out.append(float(a))
        elif va * vb < 0:
            out.append(float(a - va * (b - a) / (vb - va)))
    if abs(vals[-1]) < 1e-9:
        out.append(float(pts[-1]))
    return sorted({round(x, 4) for x in out})


def extremes(legs: list[Leg], cost: float) -> dict:
    """Max profit and max loss at expiry over S in [0, inf).

    The payoff is piecewise linear, so the extremes are at S=0, at a strike, or at infinity.
    The slope above the highest strike decides whether either is unbounded.
    """
    strikes = [leg.strike for leg in legs if leg.strike is not None]
    pts = np.array(sorted({0.0, *strikes})) if strikes else np.array([0.0])
    vals = _expiry_pnl(legs, cost, pts)
    slope = sum(leg.units for leg in legs if leg.kind in ("call", "stock"))  # dP&L/dS for S > max strike
    top = float(max(strikes) if strikes else 0.0)
    v_top = float(_expiry_pnl(legs, cost, np.array([top]))[0])
    max_profit = None if slope > 1e-12 else float(max(vals.max(), v_top))
    max_loss = None if slope < -1e-12 else float(min(vals.min(), v_top))
    return {"max_profit": max_profit, "max_loss": max_loss,
            "profit_unbounded": slope > 1e-12, "loss_unbounded": slope < -1e-12}


def prob_profit(legs: list[Leg], cost: float, S: float, T: float, r: float, sigma: float, q: float,
                n: int = 4001) -> float | None:
    """Risk-neutral probability that the expiry P&L is positive (lognormal terminal price).

    This is a model probability under the pricing measure, not a forecast.
    """
    if T <= 0 or sigma <= 0:
        return None
    mu = math.log(S) + (r - q - 0.5 * sigma ** 2) * T
    sd = sigma * math.sqrt(T)
    z = np.linspace(-8, 8, n)
    ST = np.exp(mu + sd * z)
    w = norm.pdf(z)
    w /= w.sum()
    return float(w[_expiry_pnl(legs, cost, ST) > 0].sum())


def position_greeks(legs: list[Leg], S: float, T: float, r: float, sigma: float, q: float) -> dict[str, float]:
    tot = {"delta": 0.0, "gamma": 0.0, "theta": 0.0, "vega": 0.0, "rho": 0.0}
    for leg in legs:
        g = greeks(leg.kind, S, leg.strike or S, T, r, sigma, q)
        for k in tot:
            tot[k] += g[k] * leg.units
    return tot


# Templates: strikes as multiples of spot, rounded to a strike grid by the caller.
TEMPLATES: dict[str, dict] = {
    "long_call": {"name": "Long call", "legs": [("call", 1, 1.00)],
                  "view": "Bullish. Pays the premium for upside above the strike; loss limited to the premium."},
    "long_put": {"name": "Long put", "legs": [("put", 1, 1.00)],
                 "view": "Bearish. Gains below the strike less the premium; loss limited to the premium."},
    "covered_call": {"name": "Covered call", "legs": [("stock", 100, None), ("call", -1, 1.05)],
                     "view": "Own 100 shares and sell a call: income in exchange for capping the upside."},
    "protective_put": {"name": "Protective put", "legs": [("stock", 100, None), ("put", 1, 0.95)],
                       "view": "Own 100 shares and buy a put: insurance that floors the loss."},
    "bull_call_spread": {"name": "Bull call spread", "legs": [("call", 1, 1.00), ("call", -1, 1.10)],
                         "view": "Moderately bullish debit spread. Both profit and loss are capped."},
    "bear_put_spread": {"name": "Bear put spread", "legs": [("put", 1, 1.00), ("put", -1, 0.90)],
                        "view": "Moderately bearish debit spread. Both profit and loss are capped."},
    "bull_put_spread": {"name": "Bull put spread", "legs": [("put", -1, 1.00), ("put", 1, 0.90)],
                        "view": "Bullish credit spread: collect premium, risk the strike width less the credit."},
    "bear_call_spread": {"name": "Bear call spread", "legs": [("call", -1, 1.00), ("call", 1, 1.10)],
                         "view": "Bearish credit spread: collect premium, risk the strike width less the credit."},
    "long_straddle": {"name": "Long straddle", "legs": [("call", 1, 1.00), ("put", 1, 1.00)],
                      "view": "Bets on a large move either way. Loses both premiums if the price stays at the strike."},
    "long_strangle": {"name": "Long strangle", "legs": [("call", 1, 1.05), ("put", 1, 0.95)],
                      "view": "A cheaper straddle with out-of-the-money options; needs a bigger move."},
    "short_straddle": {"name": "Short straddle", "legs": [("call", -1, 1.00), ("put", -1, 1.00)],
                       "view": "Bets on a quiet market. Keeps the premiums if the price stays near the strike; loss is unbounded."},
    "collar": {"name": "Collar", "legs": [("stock", 100, None), ("put", 1, 0.95), ("call", -1, 1.05)],
               "view": "Own the shares, buy a put and sell a call: a floor paid for by giving up upside."},
    "iron_condor": {"name": "Iron condor", "legs": [("put", 1, 0.85), ("put", -1, 0.92), ("call", -1, 1.08), ("call", 1, 1.15)],
                    "view": "Range-bound credit strategy: profits if the price stays between the short strikes."},
}


def strike_step(S: float) -> float:
    """Typical listed strike spacing for a stock at price S."""
    if S < 25:
        return 0.5
    if S < 100:
        return 1.0
    if S < 250:
        return 2.5
    if S < 1000:
        return 5.0
    return 10.0


def template_legs(name: str, S: float) -> list[dict]:
    t = TEMPLATES[name]
    step = strike_step(S)
    out = []
    for kind, qty, m in t["legs"]:
        strike = None if m is None else round(round(S * m / step) * step, 2)
        out.append({"kind": kind, "qty": qty, "strike": strike, "premium": None})
    return out


def analyze(legs: list[Leg], S: float, T: float, r: float, sigma: float, q: float,
            points: int = 161) -> dict:
    """Full analysis of a multi-leg position at spot S with T years to expiry."""
    model_prices = [leg_value(leg, S, T, r, sigma, q) for leg in legs]
    used = [leg.premium if (leg.premium is not None and leg.kind != "stock") else mp
            for leg, mp in zip(legs, model_prices)]
    cost = entry_cost(legs, used)

    strikes = [leg.strike for leg in legs if leg.strike is not None]
    span = max(3 * sigma * math.sqrt(max(T, 1 / 365)), 0.25)
    lo = max(0.0, min([S * (1 - span), *[k * 0.85 for k in strikes]]))
    hi = max([S * (1 + span), *[k * 1.15 for k in strikes]])
    grid = np.unique(np.concatenate([np.linspace(lo, hi, points), np.array(strikes + [S])]))

    def value_at(Tleft: float) -> np.ndarray:
        return sum(leg.units * np.asarray(leg_value(leg, grid, Tleft, r, sigma, q), dtype=float) for leg in legs) - cost

    curves = {"expiry": _expiry_pnl(legs, cost, grid)}
    if T > 0:
        curves["today"] = value_at(T)
        if T * DAYS_PER_YEAR >= 2:
            curves["half"] = value_at(T / 2)

    days = int(round(T * DAYS_PER_YEAR))
    decay = []
    for d in sorted({days, *np.linspace(days, 0, min(days, 60) + 1).round().astype(int).tolist()}, reverse=True):
        Tl = d / DAYS_PER_YEAR
        v = sum(leg.units * leg_value(leg, S, Tl, r, sigma, q) for leg in legs) - cost
        decay.append({"days": int(d), "pnl": float(v),
                      "theta": position_greeks(legs, S, Tl, r, sigma, q)["theta"] if d > 0 else 0.0})

    leg_rows = []
    for leg, mp, up in zip(legs, model_prices, used):
        g = greeks(leg.kind, S, leg.strike or S, T, r, sigma, q)
        leg_rows.append({"kind": leg.kind, "qty": leg.qty, "strike": leg.strike, "units": leg.units,
                         "model_price": float(mp), "price_used": float(up),
                         "premium_overridden": leg.premium is not None and leg.kind != "stock",
                         "cash_flow": float(-leg.units * up), "greeks": g,
                         "position_greeks": {k: v * leg.units for k, v in g.items()},
                         "moneyness": None if leg.kind == "stock" else float(S / leg.strike)})

    ext = extremes(legs, cost)
    return {
        "net_cost": cost,
        "is_debit": cost > 0,
        "legs": leg_rows,
        "greeks": position_greeks(legs, S, T, r, sigma, q),
        "breakevens": breakevens(legs, cost, hi * 4),
        **ext,
        "prob_profit": prob_profit(legs, cost, S, T, r, sigma, q),
        "payoff": [{"price": float(p), **{k: float(v[i]) for k, v in curves.items()}} for i, p in enumerate(grid)],
        "decay": decay,
        "range": [float(lo), float(hi)],
    }
