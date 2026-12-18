"""Hlavní výzkum: spustí všechny backtesty a uloží výsledky do results/."""
from __future__ import annotations

import os
import pickle
import warnings

import numpy as np
import pandas as pd

import strategies as S
from data import COST_BPS, PERIODS_PER_YEAR, UNIVERSE, load, risk_free
from engine import run_portfolio, run_single
from metrics import block_bootstrap_sharpe, deflated_sharpe, perf, trade_stats

warnings.filterwarnings("ignore")
OUT = os.path.join(os.path.dirname(__file__), "..", "results")
SPLIT = pd.Timestamp("2016-01-01")  # in-sample < 2016 <= out-of-sample
pd.set_option("display.width", 220)


def periods(res: dict, ppy: int) -> dict:
    """Metriky za celé období + IS + OOS."""
    tot, exc, pos = res["total"], res["excess"], res["pos"]
    first = pos.ne(0).any(axis=1).idxmax() if pos.ndim == 2 else pos.ne(0).idxmax()
    # metriky počítáme od chvíle, kdy strategie může poprvé obchodovat (warm-up pryč)
    start = max(first, tot.index[0])
    full = perf(tot[start:], exc[start:], pos[start:], ppy)
    is_ = perf(tot[start:SPLIT - pd.Timedelta(days=1)], exc[start:SPLIT - pd.Timedelta(days=1)], None, ppy)
    oos = perf(tot[SPLIT:], exc[SPLIT:], None, ppy)
    full["Sharpe_IS"] = is_.get("Sharpe", np.nan)
    full["Sharpe_OOS"] = oos.get("Sharpe", np.nan)
    full["CAGR_OOS"] = oos.get("CAGR", np.nan)
    full["MaxDD_OOS"] = oos.get("MaxDD", np.nan)
    full["Start"] = start.date()
    return full


def single_asset_study(data, rf):
    rows, curves = [], {}
    for t, df in data.items():
        cls = UNIVERSE[t]
        ppy, cost = PERIODS_PER_YEAR[cls], COST_BPS[cls]
        warm = df.index[min(260, len(df) - 1)]  # společný start pro férové srovnání s B&H
        for name, fn in S.SINGLE.items():
            pos = fn(df, ppy)
            res = run_single(pos, df.Close, rf, cost, ppy)
            res2 = run_single(pos, df.Close, rf, cost, ppy, lag=2)
            tot, exc = res["total"][warm:], res["excess"][warm:]
            m = perf(tot, exc, res["pos"][warm:], ppy)
            if not m:
                continue
            m.update(trade_stats(res["pos"][warm:], tot))
            is_ = perf(tot[:SPLIT - pd.Timedelta(days=1)], exc[:SPLIT - pd.Timedelta(days=1)], None, ppy)
            oos = perf(tot[SPLIT:], exc[SPLIT:], None, ppy)
            m2 = perf(res2["total"][warm:], res2["excess"][warm:], None, ppy)
            m.update({
                "Ticker": t, "Class": cls, "Strategy": name, "Start": warm.date(),
                "Sharpe_IS": is_.get("Sharpe", np.nan), "Sharpe_OOS": oos.get("Sharpe", np.nan),
                "CAGR_OOS": oos.get("CAGR", np.nan), "MaxDD_OOS": oos.get("MaxDD", np.nan),
                "Sharpe_lag2": m2.get("Sharpe", np.nan),
                "TurnoverYr": res["turnover"][warm:].sum() / m["Years"],
            })
            rows.append(m)
            curves[(t, name)] = tot
    return pd.DataFrame(rows), curves


def add_dsr(df: pd.DataFrame) -> pd.DataFrame:
    trials = df.loc[df.Strategy != "Buy&Hold", "_sr_d"].values  # benchmark není "pokus"
    df["DSR"] = [deflated_sharpe(sr, n, sk, ku, trials)
                 for sr, n, sk, ku in zip(df._sr_d, df._n, df.Skew, df.Kurt)]
    df.attrs["n_trials"] = len(trials)
    return df


def build_closes(data, tickers, index):
    return pd.DataFrame({t: data[t].Close for t in tickers}).reindex(index).ffill()


def portfolio_study(data, rf):
    idx = data["SPY"].index
    etfs = [t for t, c in UNIVERSE.items() if c != "crypto"]
    C = build_closes(data, etfs, idx)
    costs = pd.Series({t: COST_BPS[UNIVERSE[t]] for t in C.columns})
    sectors = ["XLK", "XLF", "XLE", "XLV", "XLY", "XLP", "XLI", "XLU", "XLB"]
    multi = ["SPY", "EFA", "EEM", "IWM", "TLT", "IEF", "GLD", "DBC", "UUP", "FXY", "VNQ", "LQD"]
    rp = ["SPY", "TLT", "GLD", "DBC", "IEF"]
    specs = {
        "Benchmark SPY": pd.DataFrame({"SPY": 1.0}, index=idx).reindex(columns=C.columns, fill_value=0.0),
        "Benchmark 60/40": pd.DataFrame({"SPY": 0.6, "IEF": 0.4}, index=idx).reindex(columns=C.columns, fill_value=0.0),
        "Dual momentum (GEM)": S.dual_momentum(C),
        "Sector rotation top3": S.sector_rotation(C, sectors),
        "Risk parity (inv-vol)": S.risk_parity(C, rp),
        "Risk parity 10% vol": S.risk_parity(C, rp, target=0.10),
        "Multi-asset TSMOM L/S": S.multi_asset_tsmom(C, multi),
        "Multi-asset TSMOM long-only": S.multi_asset_tsmom(C, multi, long_only=True),
        "Pairs KO/PEP": S.pairs(C, "KO", "PEP"),
        "Pairs XOM/CVX": S.pairs(C, "XOM", "CVX"),
        "Pairs EWA/EWC": S.pairs(C, "EWA", "EWC"),
        "Pairs GLD/SLV": S.pairs(C, "GLD", "SLV"),
    }
    rows, curves = [], {}
    for name, W in specs.items():
        res = run_portfolio(W, C, rf, costs)
        res2 = run_portfolio(W, C, rf, costs, lag=2)
        m = periods(res, 252)
        m2 = perf(res2["total"], res2["excess"], None, 252)
        m["Sharpe_lag2"] = m2.get("Sharpe", np.nan)
        m["TurnoverYr"] = res["turnover"].sum() / m["Years"]
        if name.startswith("Pairs"):
            p = res["pos"].iloc[:, list(C.columns).index(name.split()[1].split("/")[0])]
            m.update(trade_stats(p, res["total"]))
        m["Strategy"] = name
        rows.append(m)
        curves[name] = res["total"]
    return pd.DataFrame(rows), curves, C, costs


def robustness_grids(data, rf):
    out = {}
    fasts, slows = [10, 20, 30, 50, 75, 100], [100, 150, 200, 250, 300]
    for t in ["SPY", "QQQ", "GLD", "BTC-USD"]:
        df, cls = data[t], UNIVERSE[t]
        g = pd.DataFrame(index=fasts, columns=slows, dtype=float)
        for f in fasts:
            for s in slows:
                r = run_single(S.sma_cross(df, 0, f, s), df.Close, rf, COST_BPS[cls], PERIODS_PER_YEAR[cls])
                g.loc[f, s] = perf(r["total"][300:], r["excess"][300:], None, PERIODS_PER_YEAR[cls]).get("Sharpe", np.nan)
        out[("SMA cross", t)] = g
    entries, exits = [2, 5, 10, 15, 20, 30], [3, 5, 10, 15, 20]
    for t in ["SPY", "QQQ", "IWM", "EFA"]:
        df = data[t]
        g = pd.DataFrame(index=entries, columns=exits, dtype=float)
        for e in entries:
            for x in exits:
                r = run_single(S.rsi2(df, 252, e, x), df.Close, rf, COST_BPS["etf"])
                g.loc[e, x] = perf(r["total"][300:], r["excess"][300:], None, 252).get("Sharpe", np.nan)
        out[("RSI(2)", t)] = g
    return out


def walk_forward_sma(data, rf, tickers=("SPY", "QQQ", "GLD", "TLT", "BTC-USD"), train_years=5):
    """Každý rok vybere nejlepší (fast, slow) podle Sharpe za předchozích 5 let
    a použije je na další rok. Porovnání s pevným 50/200 = test přeoptimalizace."""
    grid = [(f, s) for f in (10, 20, 50, 100) for s in (100, 150, 200, 300) if f < s]
    rows = []
    for t in tickers:
        df, cls = data[t], UNIVERSE[t]
        ppy, cost = PERIODS_PER_YEAR[cls], COST_BPS[cls]
        rets = {g: run_single(S.sma_cross(df, ppy, *g), df.Close, rf, cost, ppy)["excess"] for g in grid}
        R = pd.DataFrame(rets)
        years = sorted(set(R.index.year))
        wf = []
        for y in years:
            tr = R[(R.index.year >= y - train_years) & (R.index.year < y)]
            if len(tr) < ppy * train_years * 0.9 or tr.index[0] < df.index[0] + pd.Timedelta(days=420):
                continue
            best = (tr.mean() / tr.std()).idxmax()
            wf.append(R.loc[R.index.year == y, best])
        if not wf:
            continue
        wf = pd.concat(wf)
        fixed = R.loc[wf.index, (50, 200)]
        best_hind = (R.loc[wf.index].mean() / R.loc[wf.index].std()).max() * np.sqrt(ppy)
        rows.append({"Ticker": t, "From": wf.index[0].date(),
                     "Sharpe_walkforward": wf.mean() / wf.std() * np.sqrt(ppy),
                     "Sharpe_fixed_50_200": fixed.mean() / fixed.std() * np.sqrt(ppy),
                     "Sharpe_best_in_hindsight": best_hind})
    return pd.DataFrame(rows)


def bot_portfolio(single_curves, port_curves, idx):
    """Kombinované portfolio – váhy stanovené PŘEDEM z ekonomické logiky,
    ne podle nejlepších výsledků (jinak by šlo o selection bias)."""
    def on_cal(s):  # převod na kalendář akciového trhu (krypto víkendy se složí do pondělí)
        eq = (1 + s).cumprod().reindex(s.index.union(idx)).ffill().reindex(idx)
        return eq.pct_change().fillna(0)

    sleeves = {
        "Multi-asset TSMOM L/S": (port_curves["Multi-asset TSMOM L/S"], 0.35),
        "Risk parity 10% vol": (port_curves["Risk parity 10% vol"], 0.35),
        "RSI(2) SPY": (on_cal(single_curves[("SPY", "RSI(2) MR")]), 0.075),
        "RSI(2) QQQ": (on_cal(single_curves[("QQQ", "RSI(2) MR")]), 0.075),
        "BTC trend+volT": (on_cal(single_curves[("BTC-USD", "Trend + vol target")]), 0.10),
    }
    R = pd.DataFrame({k: v[0] for k, v in sleeves.items()}).reindex(idx).fillna(0)
    w = pd.Series({k: v[1] for k, v in sleeves.items()})
    start = max(port_curves["Risk parity 10% vol"].ne(0).idxmax(),
                port_curves["Multi-asset TSMOM L/S"].ne(0).idxmax(),
                pd.Timestamp("2015-09-01"))  # BTC data od 2014-09 + warm-up
    R = R[start:]
    return (R * w).sum(axis=1), R, w


def main():
    os.makedirs(OUT, exist_ok=True)
    data, rf = load(), risk_free()
    print(f"Načteno {len(data)} tickerů")

    single, s_curves = single_asset_study(data, rf)
    single = add_dsr(single)
    single.drop(columns=["_sr_d", "_n"]).to_csv(os.path.join(OUT, "single_asset_results.csv"), index=False)

    port, p_curves, C, costs = portfolio_study(data, rf)
    port.drop(columns=["_sr_d", "_n"]).to_csv(os.path.join(OUT, "portfolio_results.csv"), index=False)

    grids = robustness_grids(data, rf)
    wf = walk_forward_sma(data, rf)
    wf.to_csv(os.path.join(OUT, "walk_forward_sma.csv"), index=False)

    idx = data["SPY"].index
    bot_ret, sleeves_ret, w = bot_portfolio(s_curves, p_curves, idx)
    rf_d = rf.reindex(rf.index.union(idx)).ffill().reindex(bot_ret.index).fillna(0) / 252
    bot_exc = bot_ret - rf_d
    bot = perf(bot_ret, bot_exc, None, 252)
    bot.update(block_bootstrap_sharpe(bot_exc, 252, reps=1000))
    spy = p_curves["Benchmark SPY"][bot_ret.index[0]:]
    spy_m = perf(spy, spy - rf_d, None, 252)
    bot_tbl = pd.DataFrame({"Bot (kombinace)": bot, "SPY buy&hold": spy_m}).T
    sl = {k: perf(sleeves_ret[k], sleeves_ret[k] - rf_d, None, 252) for k in sleeves_ret}
    bot_tbl = pd.concat([bot_tbl, pd.DataFrame(sl).T])
    bot_tbl.drop(columns=["_sr_d", "_n"]).to_csv(os.path.join(OUT, "bot_portfolio.csv"))
    corr = sleeves_ret.corr()
    corr.to_csv(os.path.join(OUT, "bot_sleeve_correlation.csv"))

    with open(os.path.join(OUT, "_cache.pkl"), "wb") as f:
        pickle.dump({"single": single, "port": port, "grids": grids, "wf": wf,
                     "bot_ret": bot_ret, "spy": spy, "sleeves": sleeves_ret, "weights": w,
                     "p_curves": p_curves, "s_curves": s_curves, "bot_tbl": bot_tbl,
                     "corr": corr}, f)
    print("hotovo")


if __name__ == "__main__":
    main()
