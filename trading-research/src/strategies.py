"""Strategie inspirované tím, co reálně dělají fondy (CTA, risk parity, stat-arb...).

Single-asset strategie: f(df OHLCV, ppy) -> pozice (Series, 1 = 100 % long, -1 = short).
Portfoliové strategie: f(closes DataFrame) -> váhy (DataFrame).
Všechny signály používají jen data do close dne t.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from engine import monthly, state_machine


def rsi(close: pd.Series, n: int) -> pd.Series:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def realized_vol(close: pd.Series, n: int, ppy: int) -> pd.Series:
    return close.pct_change().rolling(n).std() * np.sqrt(ppy)


# ---------------------------------------------------------------- single-asset

def buy_hold(df, ppy):
    return pd.Series(1.0, index=df.index)


def sma_filter(df, ppy, n=200):
    """Trend filtr (Faber 2007): long nad 200denním průměrem, jinak hotovost."""
    c = df.Close
    return (c > c.rolling(n).mean()).astype(float).where(c.rolling(n).mean().notna(), 0)


def sma_cross(df, ppy, fast=50, slow=200):
    c = df.Close
    f, s = c.rolling(fast).mean(), c.rolling(slow).mean()
    return (f > s).astype(float).where(s.notna(), 0)


def tsmom_lf(df, ppy, lookback=252, skip=21):
    """Time-series momentum (Moskowitz, Ooi, Pedersen 2012), long/flat."""
    c = df.Close
    m = c.shift(skip) / c.shift(lookback) - 1
    return (m > 0).astype(float).where(m.notna(), 0)


def tsmom_ls_vt(df, ppy, lookback=252, skip=21, target=0.15, cap=2.0):
    """TSMOM long/short se škálováním na cílovou volatilitu – jádro CTA fondů."""
    c = df.Close
    m = c.shift(skip) / c.shift(lookback) - 1
    vol = realized_vol(c, 63, ppy)
    return (np.sign(m) * (target / vol).clip(upper=cap)).fillna(0)


def donchian(df, ppy, entry=55, exit_=20):
    """Breakout (styl 'Turtles'): long na 55denním maximu, ven na 20denním minimu."""
    hi = df.High.rolling(entry).max().shift(1)
    lo = df.Low.rolling(exit_).min().shift(1)
    return state_machine(df.Close > hi, df.Close < lo)


def trend_vol_target(df, ppy, n=200, target=0.15, cap=1.5):
    """SMA200 trend filtr + volatility targeting (méně páky v turbulencích)."""
    c = df.Close
    vol = realized_vol(c, 21, ppy)
    return (sma_filter(df, ppy, n) * (target / vol).clip(upper=cap)).fillna(0)


def rsi2(df, ppy, entry=10, exit_n=5, trend=200):
    """Connors RSI(2): nákup krátkodobého výprodeje v rostoucím trendu."""
    c = df.Close
    r = rsi(c, 2)
    up = c > c.rolling(trend).mean()
    return state_machine((r < entry) & up, c > c.rolling(exit_n).mean())


def bollinger_mr(df, ppy, n=20, k=2.0):
    c = df.Close
    ma, sd = c.rolling(n).mean(), c.rolling(n).std()
    return state_machine(c < ma - k * sd, c > ma)


def ibs(df, ppy, thr=0.2):
    """Internal Bar Strength: close blízko denního minima -> krátkodobý odraz."""
    rng = (df.High - df.Low).replace(0, np.nan)
    v = (df.Close - df.Low) / rng
    return (v < thr).astype(float)


def turn_of_month(df, ppy, days_after=3):
    """Sezónnost přelomu měsíce (Lakonishok & Smidt 1988, Ariel 1987).
    Drží poslední obchodní den měsíce + první 3 dny dalšího (kalendář je předem známý)."""
    idx = df.index
    per = pd.Series(idx.to_period("M"), index=idx)
    last = per != per.shift(-1)
    rank = per.groupby(per).cumcount() + 1
    hold = last | (rank <= days_after)
    return hold.astype(float).shift(-1).fillna(0)


SINGLE = {
    "Buy&Hold": buy_hold,
    "SMA200 filter": sma_filter,
    "SMA 50/200 cross": sma_cross,
    "TSMOM 12-1 L/F": tsmom_lf,
    "TSMOM 12-1 L/S volT": tsmom_ls_vt,
    "Donchian 55/20": donchian,
    "Trend + vol target": trend_vol_target,
    "RSI(2) MR": rsi2,
    "Bollinger MR": bollinger_mr,
    "IBS MR": ibs,
    "Turn of month": turn_of_month,
}


# ------------------------------------------------------------------ portfolio

def _mom(closes, lb=252, skip=21):
    return closes.shift(skip) / closes.shift(lb) - 1


def dual_momentum(closes, risky=("SPY", "EFA"), safe="AGG", cash="SHY"):
    """Global Equity Momentum (Antonacci 2014)."""
    m = closes[list(risky) + [cash]].pct_change(252)
    W = pd.DataFrame(0.0, index=closes.index, columns=closes.columns)
    best = m[list(risky)].fillna(-np.inf).idxmax(axis=1)
    ok = m[list(risky)].max(axis=1) > m[cash]
    valid = m.notna().all(axis=1)
    for a in risky:
        W.loc[valid & ok & (best == a), a] = 1.0
    W.loc[valid & ~ok, safe] = 1.0
    return monthly(W)


def sector_rotation(closes, sectors, top=3, lb=126):
    """Cross-sectional momentum (Jegadeesh & Titman 1993) na sektorech."""
    m = closes[sectors].pct_change(lb)
    rank = m.rank(axis=1, ascending=False)
    W = (rank <= top).astype(float) / top
    W = W.where(m.notna().all(axis=1), 0.0)
    return monthly(W.reindex(columns=closes.columns, fill_value=0.0))


def risk_parity(closes, assets, target=None, ppy=252, cap=2.0):
    """Inverse-volatility (naivní risk parity, princip Bridgewater All Weather).
    S target != None se celé portfolio páká na cílovou volatilitu."""
    R = closes[assets].pct_change()
    vol = R.rolling(63).std() * np.sqrt(ppy)
    inv = 1 / vol
    W = inv.div(inv.sum(axis=1), axis=0)
    if target:
        pv = (W.shift(1) * R).sum(axis=1).rolling(63).std() * np.sqrt(ppy)
        W = W.mul((target / pv).clip(upper=cap), axis=0)
    W = W.where(vol.notna().all(axis=1), 0.0).fillna(0.0)
    return monthly(W.reindex(columns=closes.columns, fill_value=0.0))


def multi_asset_tsmom(closes, assets, long_only=False, target_asset=0.10, ppy=252, cap=3.0):
    """Diverzifikovaný trend following napříč třídami aktiv (jako CTA / managed futures)."""
    C = closes[assets]
    m = _mom(C)
    vol = C.pct_change().rolling(63).std() * np.sqrt(ppy)
    sig = np.sign(m)
    if long_only:
        sig = sig.clip(lower=0)
    W = sig * (target_asset / vol) / np.sqrt(len(assets))
    gross = W.abs().sum(axis=1)
    W = W.div((gross / cap).clip(lower=1), axis=0).fillna(0.0)
    return monthly(W.reindex(columns=closes.columns, fill_value=0.0))


def pairs(closes, a, b, window=120, entry=2.0, exit_=0.5, stop=4.0):
    """Statistická arbitráž párů (Gatev, Goetzmann, Rouwenhorst 2006).
    Hedge ratio z klouzavé regrese log-cen, obchod na z-score spreadu."""
    la, lb = np.log(closes[a]), np.log(closes[b])
    cov = la.rolling(window).cov(lb)
    beta = cov / lb.rolling(window).var()
    spread = la - beta * lb
    z = (spread - spread.rolling(window).mean()) / spread.rolling(window).std()
    zv = z.values
    pos = np.zeros(len(z))
    cur = 0
    for i in range(len(zv)):
        if np.isnan(zv[i]):
            cur = 0
        elif cur == 0:
            if zv[i] > entry and zv[i] < stop:
                cur = -1
            elif zv[i] < -entry and zv[i] > -stop:
                cur = 1
        elif abs(zv[i]) < exit_ or abs(zv[i]) > stop:
            cur = 0
        pos[i] = cur
    pos = pd.Series(pos, index=closes.index)
    bnorm = beta.abs().fillna(1)
    wa = pos / (1 + bnorm)
    wb = -pos * beta.fillna(0) / (1 + bnorm)
    W = pd.DataFrame(0.0, index=closes.index, columns=closes.columns)
    W[a], W[b] = wa, wb
    return W
