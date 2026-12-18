"""Vektorový backtester.

Konvence (žádný look-ahead):
  * pozice/váha w[t] je spočítaná jen z dat známých při close dne t,
  * engine ji posune o `lag` dní -> drží se na výnosu t -> t+1
    (lag=1 = exekuce na close signálního dne, např. MOC příkaz;
     lag=2 = konzervativní test: o den později),
  * neinvestovaná hotovost vydělává bezrizikovou sazbu (T-bills),
  * náklady = |změna pozice| * cost_bps.
Výnos nad bezrizikovou sazbou: excess = w * (r - rf) - náklady.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def _rf_daily(rf_annual: pd.Series, index: pd.DatetimeIndex, ppy: int) -> pd.Series:
    rf = rf_annual.reindex(rf_annual.index.union(index)).ffill().reindex(index)
    return (rf.fillna(0.0) / ppy)


def run_single(pos: pd.Series, close: pd.Series, rf_annual: pd.Series, cost_bps: float,
               ppy: int = 252, lag: int = 1) -> dict:
    r = close.pct_change().fillna(0.0)
    rf = _rf_daily(rf_annual, close.index, ppy)
    p = pos.reindex(close.index).fillna(0.0).shift(lag).fillna(0.0)
    turnover = p.diff().abs().fillna(p.abs())
    cost = turnover * cost_bps / 1e4
    excess = p * (r - rf) - cost
    total = excess + rf
    return {"total": total, "excess": excess, "pos": p, "turnover": turnover, "rf": rf}


def run_portfolio(W: pd.DataFrame, closes: pd.DataFrame, rf_annual: pd.Series,
                  cost_bps: pd.Series | float, ppy: int = 252, lag: int = 1) -> dict:
    R = closes.pct_change().fillna(0.0)
    rf = _rf_daily(rf_annual, closes.index, ppy)
    P = W.reindex(closes.index).fillna(0.0).shift(lag).fillna(0.0)
    turn = P.diff().abs().fillna(P.abs())
    if isinstance(cost_bps, pd.Series):
        cost = (turn * cost_bps.reindex(P.columns).values / 1e4).sum(axis=1)
    else:
        cost = turn.sum(axis=1) * cost_bps / 1e4
    excess = (P.mul(R.sub(rf, axis=0))).sum(axis=1) - cost
    total = excess + rf
    return {"total": total, "excess": excess, "pos": P, "turnover": turn.sum(axis=1), "rf": rf}


def state_machine(entry: pd.Series, exit_: pd.Series) -> pd.Series:
    """1 od signálu entry až do signálu exit (oba vyhodnocené při close)."""
    e, x = entry.fillna(False).values, exit_.fillna(False).values
    out = np.zeros(len(e))
    on = False
    for i in range(len(e)):
        if on and x[i]:
            on = False
        elif not on and e[i]:
            on = True
        out[i] = 1.0 if on else 0.0
    return pd.Series(out, index=entry.index)


def monthly(W: pd.DataFrame | pd.Series) -> pd.DataFrame | pd.Series:
    """Rebalance jen k poslednímu obchodnímu dni měsíce, mezitím drží váhy."""
    idx = W.index
    month_end = pd.Series(idx.to_period("M"), index=idx)
    is_end = month_end != month_end.shift(-1)
    if W.ndim == 1:
        return W.where(is_end.values).ffill().fillna(0.0)
    return W.where(np.repeat(is_end.values[:, None], W.shape[1], axis=1)).ffill().fillna(0.0)
