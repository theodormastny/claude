"""Výkonnostní a statistické metriky."""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

EULER_GAMMA = 0.5772156649


def perf(total: pd.Series, excess: pd.Series, pos: pd.Series | None, ppy: int) -> dict:
    total, excess = total.dropna(), excess.dropna()
    n = len(total)
    if n < 60 or excess.std() == 0:
        return {}
    eq = (1 + total).cumprod()
    years = n / ppy
    cagr = eq.iloc[-1] ** (1 / years) - 1
    vol = total.std() * np.sqrt(ppy)
    sr_d = excess.mean() / excess.std()  # denní Sharpe
    sharpe = sr_d * np.sqrt(ppy)
    downside = excess[excess < 0].std() * np.sqrt(ppy)
    sortino = excess.mean() * ppy / downside if downside > 0 else np.nan
    dd = eq / eq.cummax() - 1
    maxdd = dd.min()
    skew, kurt = stats.skew(excess), stats.kurtosis(excess, fisher=False)
    # Lo (2002) / Mertens: směrodatná chyba Sharpe při nenormálních výnosech
    se_d = np.sqrt((1 - skew * sr_d + (kurt - 1) / 4 * sr_d ** 2) / (n - 1))
    psr = stats.norm.cdf(sr_d / se_d)  # pravděpodobnost, že skutečný Sharpe > 0
    monthly = (1 + total).resample("ME").prod() - 1
    out = {
        "CAGR": cagr, "Vol": vol, "Sharpe": sharpe,
        "Sharpe_CI_lo": (sr_d - 1.96 * se_d) * np.sqrt(ppy),
        "Sharpe_CI_hi": (sr_d + 1.96 * se_d) * np.sqrt(ppy),
        "t_stat": sr_d / se_d, "PSR": psr, "Sortino": sortino, "MaxDD": maxdd,
        "Calmar": cagr / abs(maxdd) if maxdd < 0 else np.nan,
        "Skew": skew, "Kurt": kurt, "Years": years,
        "MonthWin%": (monthly > 0).mean(),
        "_sr_d": sr_d, "_n": n,
    }
    if pos is not None:
        p = pos if pos.ndim == 1 else pos.abs().sum(axis=1)
        out["Exposure"] = (p.abs() > 1e-9).mean()
    return out


def trade_stats(pos: pd.Series, total: pd.Series) -> dict:
    """Obchod = souvislý úsek nenulové pozice se stejným znaménkem."""
    sign = np.sign(pos.round(12))
    seg = (sign != sign.shift()).cumsum()
    trades = []
    for _, grp in total[sign != 0].groupby(seg[sign != 0]):
        trades.append((1 + grp).prod() - 1)
    trades = np.array(trades)
    if len(trades) == 0:
        return {"Trades": 0}
    wins, losses = trades[trades > 0], trades[trades <= 0]
    pf = wins.sum() / abs(losses.sum()) if len(losses) and losses.sum() != 0 else np.nan
    return {
        "Trades": len(trades), "WinRate": len(wins) / len(trades),
        "ErrorRate": len(losses) / len(trades),
        "AvgWin": wins.mean() if len(wins) else np.nan,
        "AvgLoss": losses.mean() if len(losses) else np.nan,
        "ProfitFactor": pf, "AvgTrade": trades.mean(),
    }


def deflated_sharpe(sr_d: float, n: int, skew: float, kurt: float,
                    trial_srs_d: np.ndarray) -> float:
    """Deflated Sharpe Ratio (Bailey & López de Prado, 2014).

    Pravděpodobnost, že Sharpe je skutečný i po zohlednění, že jsme testovali
    N variant (z nich ta nejlepší by vypadala dobře i čistě náhodou).
    """
    N = len(trial_srs_d)
    var = np.var(trial_srs_d, ddof=1)
    sr0 = np.sqrt(var) * ((1 - EULER_GAMMA) * stats.norm.ppf(1 - 1 / N)
                          + EULER_GAMMA * stats.norm.ppf(1 - 1 / (N * np.e)))
    denom = np.sqrt(1 - skew * sr_d + (kurt - 1) / 4 * sr_d ** 2)
    return float(stats.norm.cdf((sr_d - sr0) * np.sqrt(n - 1) / denom))


def block_bootstrap_sharpe(excess: pd.Series, ppy: int, reps: int = 2000,
                           block: int = 20, seed: int = 0) -> dict:
    """Stationary block bootstrap (Politis & Romano) – zachovává autokorelaci."""
    x = excess.dropna().values
    n = len(x)
    rng = np.random.default_rng(seed)
    srs = np.empty(reps)
    p = 1.0 / block
    for k in range(reps):
        idx = np.empty(n, dtype=int)
        i = rng.integers(n)
        for j in range(n):
            if j == 0 or rng.random() < p:
                i = rng.integers(n)
            else:
                i = (i + 1) % n
            idx[j] = i
        s = x[idx]
        srs[k] = s.mean() / s.std() * np.sqrt(ppy)
    return {"boot_lo": np.percentile(srs, 2.5), "boot_hi": np.percentile(srs, 97.5),
            "boot_p_le0": (srs <= 0).mean()}


def drawdown(total: pd.Series) -> pd.Series:
    eq = (1 + total).cumprod()
    return eq / eq.cummax() - 1
