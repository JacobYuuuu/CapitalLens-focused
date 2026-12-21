"""Price-series utilities: split/dividend adjustment, alignment and return calculation.

Conventions
-----------
* Raw (as-traded) prices come from the data provider together with split ratios and cash
  dividends per share (in the as-traded share terms of the ex-date).
* ``split_adjusted``: divide every price before a split's effective date by the split ratio.
* ``total_return_index``: reinvests dividends on the ex-date, i.e. the daily total return is
  (P_t + D_t) / P_{t-1} - 1 computed on split-adjusted prices and split-adjusted dividends.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

TRADING_DAYS = 252


def split_factor_series(index: pd.DatetimeIndex, splits: pd.Series) -> pd.Series:
    """Cumulative factor to convert as-traded values at each date into today's share terms."""
    factor = pd.Series(1.0, index=index)
    for date, ratio in splits.items():
        factor[index < pd.Timestamp(date)] *= float(ratio)
    return factor


def split_adjusted(close: pd.Series, splits: pd.Series) -> pd.Series:
    return close / split_factor_series(close.index, splits)


def total_return_index(close: pd.Series, dividends: pd.Series, splits: pd.Series) -> pd.Series:
    """Split- and dividend-adjusted total-return price index (last value == last close)."""
    sf = split_factor_series(close.index, splits)
    adj = close / sf
    div = pd.Series(0.0, index=close.index)
    for d, amt in dividends.items():
        d = pd.Timestamp(d)
        if d in div.index:
            div[d] += float(amt) / sf[d]
    ret = (adj + div) / adj.shift(1) - 1
    ret.iloc[0] = 0.0
    idx = (1 + ret).cumprod()
    return idx / idx.iloc[-1] * adj.iloc[-1]


def align(series: dict[str, pd.Series], max_ffill: int = 5) -> tuple[pd.DataFrame, dict]:
    """Align price series on the union of trading dates.

    Gaps of up to ``max_ffill`` days (e.g. a missing quote) are forward-filled; dates before a
    security's first observation (e.g. pre-IPO) stay NaN. Returns the frame and a report of
    how many values were filled per series so the UI can disclose it."""
    frame = pd.DataFrame(series).sort_index()
    report = {}
    for col in frame.columns:
        raw = frame[col]
        first = raw.first_valid_index()
        filled = raw.ffill(limit=max_ffill)
        if first is not None:
            filled[frame.index < first] = np.nan
        report[col] = {"forward_filled": int((raw.isna() & filled.notna()).sum()),
                       "first_date": first.date().isoformat() if first is not None else None}
        frame[col] = filled
    return frame, report


def simple_returns(prices: pd.DataFrame | pd.Series) -> pd.DataFrame | pd.Series:
    return prices.pct_change(fill_method=None)


def annualized_return(daily: pd.Series) -> float:
    daily = daily.dropna()
    if daily.empty:
        return float("nan")
    growth = float((1 + daily).prod())
    return growth ** (TRADING_DAYS / len(daily)) - 1


def annualized_volatility(daily: pd.Series) -> float:
    return float(daily.dropna().std(ddof=1) * np.sqrt(TRADING_DAYS))


def max_drawdown(wealth: pd.Series) -> dict:
    """Largest peak-to-trough decline of a wealth/price index."""
    peak = wealth.cummax()
    dd = wealth / peak - 1
    trough = dd.idxmin()
    peak_date = wealth.loc[:trough].idxmax()
    return {"max_drawdown": float(dd.min()), "peak_date": peak_date, "trough_date": trough, "series": dd}
