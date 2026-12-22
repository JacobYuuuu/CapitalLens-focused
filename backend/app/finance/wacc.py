"""Weighted average cost of capital using CAPM for the cost of equity.

    Cost of equity  k_e = r_f + beta * ERP (+ optional size/company-specific premium)
    After-tax k_d       = pre-tax cost of debt * (1 - tax rate)
    WACC                = E/(D+E) * k_e + D/(D+E) * k_d * (1 - t)

Market values are used for the capital-structure weights (equity at market cap, debt at
book value as a proxy for market value, the standard practitioner simplification)."""
from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd


@dataclass
class WaccInputs:
    risk_free_rate: float
    beta: float
    equity_risk_premium: float
    pre_tax_cost_of_debt: float
    tax_rate: float
    equity_value: float
    debt_value: float
    size_premium: float = 0.0


def cost_of_equity(rf: float, beta: float, erp: float, size_premium: float = 0.0) -> float:
    return rf + beta * erp + size_premium


def validate(x: WaccInputs) -> None:
    if x.equity_value < 0 or x.debt_value < 0:
        raise ValueError("Equity and debt values cannot be negative (use 0 for a company with no debt).")
    if x.equity_value + x.debt_value <= 0:
        raise ValueError("Equity plus debt must be positive to weight the cost of capital.")
    if not 0 <= x.tax_rate < 1:
        raise ValueError("Tax rate must be between 0% and 100%.")
    for name, v in (("Risk-free rate", x.risk_free_rate), ("Equity risk premium", x.equity_risk_premium),
                    ("Pre-tax cost of debt", x.pre_tax_cost_of_debt), ("Size premium", x.size_premium)):
        if not -0.05 <= v <= 0.5:
            raise ValueError(f"{name} of {v:.2%} is outside the plausible range (-5% to 50%); rates are decimals, so 4.2% is 0.042.")


def _warnings(x: WaccInputs, ke: float, kd_after: float, wacc: float) -> list[str]:
    out = []
    if kd_after > ke:
        out.append("After-tax cost of debt is above the cost of equity. Lenders are paid before shareholders, "
                   "so debt should cost less; check beta and the cost of debt.")
    if x.beta <= 0:
        out.append("A beta at or below zero gives a cost of equity at or below the risk-free rate.")
    if wacc < x.risk_free_rate:
        out.append("WACC is below the risk-free rate, which implies the business is safer than government debt.")
    return out


def compute_wacc(x: WaccInputs) -> dict:
    validate(x)
    ke = cost_of_equity(x.risk_free_rate, x.beta, x.equity_risk_premium, x.size_premium)
    kd_after = x.pre_tax_cost_of_debt * (1 - x.tax_rate)
    total = x.equity_value + x.debt_value
    we, wd = x.equity_value / total, x.debt_value / total
    wacc = we * ke + wd * kd_after
    return {
        "warnings": _warnings(x, ke, kd_after, wacc),
        "inputs": asdict(x),
        "cost_of_equity": ke,
        "after_tax_cost_of_debt": kd_after,
        "weight_equity": we,
        "weight_debt": wd,
        "wacc": wacc,
        "formula": {
            "cost_of_equity": f"{x.risk_free_rate:.4f} + {x.beta:.3f} x {x.equity_risk_premium:.4f}"
                              + (f" + {x.size_premium:.4f}" if x.size_premium else "") + f" = {ke:.4f}",
            "after_tax_cost_of_debt": f"{x.pre_tax_cost_of_debt:.4f} x (1 - {x.tax_rate:.4f}) = {kd_after:.4f}",
            "weights": f"E/V = {x.equity_value:,.1f} / {total:,.1f} = {we:.4f};  D/V = {x.debt_value:,.1f} / {total:,.1f} = {wd:.4f}",
            "wacc": f"{we:.4f} x {ke:.4f} + {wd:.4f} x {kd_after:.4f} = {wacc:.4f}",
        },
    }


def regression_beta(asset_returns: pd.Series, market_returns: pd.Series, blume_adjust: bool = True) -> dict:
    """OLS beta of asset vs market daily returns; optionally Blume-adjusted (0.67*raw + 0.33)."""
    df = pd.concat([asset_returns, market_returns], axis=1).dropna()
    if len(df) < 30:
        raise ValueError("Need at least 30 overlapping observations to estimate beta.")
    a, m = df.iloc[:, 0].to_numpy(), df.iloc[:, 1].to_numpy()
    raw = float(np.cov(a, m, ddof=1)[0, 1] / np.var(m, ddof=1))
    corr = float(np.corrcoef(a, m)[0, 1])
    adjusted = 0.67 * raw + 0.33 if blume_adjust else raw
    return {"raw_beta": raw, "adjusted_beta": adjusted, "r_squared": corr ** 2, "observations": len(df)}
