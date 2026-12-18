"""Vygeneruje results/report.html z výsledků run_research.py."""
from __future__ import annotations

import json
import os
import pickle

import numpy as np
import pandas as pd

R = os.path.join(os.path.dirname(__file__), "..", "results")


def clean(x):
    if isinstance(x, float) and (np.isnan(x) or np.isinf(x)):
        return None
    if isinstance(x, (np.floating,)):
        return None if not np.isfinite(x) else round(float(x), 4)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, float):
        return round(x, 4)
    return x


def records(df, cols):
    return [{c: clean(v) if not hasattr(v, "isoformat") else str(v) for c, v in zip(cols, row)}
            for row in df[cols].itertuples(index=False)]


def main():
    d = pickle.load(open(os.path.join(R, "_cache.pkl"), "rb"))
    s = d["single"].copy()
    bh = s[s.Strategy == "Buy&Hold"].set_index("Ticker")
    s["dSharpe"] = s.Sharpe - s.Ticker.map(bh.Sharpe)
    s["dMaxDD"] = s.MaxDD - s.Ticker.map(bh.MaxDD)
    trials = s[s.Strategy != "Buy&Hold"].dropna(subset=["Sharpe_IS", "Sharpe_OOS"])

    by = s.groupby("Strategy").agg(
        sharpe=("Sharpe", "median"), oos=("Sharpe_OOS", "median"), lag2=("Sharpe_lag2", "median"),
        beat=("dSharpe", lambda x: (x > 0).mean()), dd=("MaxDD", "median"),
        ddimp=("dMaxDD", "median"), win=("WinRate", "median"), pf=("ProfitFactor", "median"),
        trades=("Trades", "median"), expo=("Exposure", "median")).reset_index()
    by = by.sort_values("sharpe", ascending=False)
    cls = s.groupby(["Class", "Strategy"]).agg(sharpe=("Sharpe", "median"), dd=("MaxDD", "median"),
                                               win=("WinRate", "median")).reset_index()

    eq = pd.DataFrame({"bot": (1 + d["bot_ret"]).cumprod(), "spy": (1 + d["spy"]).cumprod()})
    eq = eq.resample("W-FRI").last().dropna()
    dd = eq / eq.cummax() - 1
    yearly = pd.DataFrame({"bot": d["bot_ret"], "spy": d["spy"]}).resample("YE").apply(
        lambda x: (1 + x).prod() - 1)

    single_cols = ["Ticker", "Class", "Strategy", "CAGR", "Sharpe", "Sharpe_CI_lo", "Sharpe_CI_hi",
                   "Sharpe_IS", "Sharpe_OOS", "Sharpe_lag2", "MaxDD", "WinRate", "ErrorRate",
                   "ProfitFactor", "Trades", "Exposure", "PSR", "DSR", "Years"]
    port_cols = ["Strategy", "CAGR", "Vol", "Sharpe", "Sharpe_CI_lo", "Sharpe_CI_hi", "Sharpe_IS",
                 "Sharpe_OOS", "Sharpe_lag2", "MaxDD", "MonthWin%", "PSR", "TurnoverYr", "Start"]
    bt = d["bot_tbl"].reset_index().rename(columns={"index": "Name"})
    payload = {
        "nTrials": int(s.attrs.get("n_trials", len(trials))),
        "nTickers": int(s.Ticker.nunique()),
        "isOosCorr": round(float(trials.Sharpe_IS.corr(trials.Sharpe_OOS)), 2),
        "topDecile": [round(float(v), 2) for v in
                      trials[trials.Sharpe_IS >= trials.Sharpe_IS.quantile(.9)][["Sharpe_IS", "Sharpe_OOS"]].mean()],
        "beatBH": round(float((trials.Sharpe > trials.Ticker.map(bh.Sharpe)).mean()), 3),
        "dsr95": int((s.DSR > 0.95).sum()), "psr95": int((s[s.Strategy != "Buy&Hold"].PSR > 0.95).sum()),
        "byStrategy": records(by, list(by.columns)),
        "byClass": records(cls, list(cls.columns)),
        "single": records(s, single_cols),
        "scatter": [[clean(a), clean(b), t, st] for a, b, t, st in
                    trials[["Sharpe_IS", "Sharpe_OOS", "Ticker", "Strategy"]].itertuples(index=False)],
        "port": records(d["port"], port_cols),
        "bot": records(bt, ["Name", "CAGR", "Vol", "Sharpe", "Sharpe_CI_lo", "Sharpe_CI_hi", "MaxDD",
                             "MonthWin%", "PSR"] + (["boot_p_le0"] if "boot_p_le0" in bt else [])),
        "weights": {k: float(v) for k, v in d["weights"].items()},
        "corr": {"names": list(d["corr"].columns), "m": np.round(d["corr"].values, 2).tolist()},
        "eq": {"t": [str(x.date()) for x in eq.index], "bot": np.round(eq.bot.values, 4).tolist(),
               "spy": np.round(eq.spy.values, 4).tolist(),
               "ddbot": np.round(dd.bot.values, 4).tolist(), "ddspy": np.round(dd.spy.values, 4).tolist()},
        "yearly": [[int(i.year), round(float(r.bot), 4), round(float(r.spy), 4)] for i, r in yearly.iterrows()],
        "grids": [{"kind": k[0], "ticker": k[1], "rows": [int(x) for x in g.index],
                   "cols": [int(x) for x in g.columns],
                   "v": [[clean(float(x)) for x in row] for row in g.values]} for k, g in d["grids"].items()],
        "wf": records(d["wf"], list(d["wf"].columns)),
    }
    liq_path = os.path.join(R, "crypto_liquidation_grid.csv")
    if os.path.exists(liq_path):
        g = pd.read_csv(liq_path)
        g = g[(g.L == 4) & (g.V == 1.0) & (g.H == 24)]
        payload["liq"] = records(g, ["Z", "n_IS", "net_IS", "win_IS", "n_OOS", "net_OOS", "win_OOS"])
    tpl = open(os.path.join(os.path.dirname(__file__), "report_template.html"), encoding="utf-8").read()
    html = tpl.replace("/*__DATA__*/null", json.dumps(payload, ensure_ascii=False, allow_nan=False)
                       .replace("</", "<\\/"))
    open(os.path.join(R, "report.html"), "w", encoding="utf-8").write(html)
    print("report.html", len(html) // 1024, "KB")


if __name__ == "__main__":
    main()
