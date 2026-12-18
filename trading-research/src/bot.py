"""Signální bot: spočítá DNEŠNÍ cílové alokace kombinovaného portfolia.

Nic neobchoduje – vypíše cílové váhy (podíl kapitálu na ticker), které by se
měly nakoupit na close (MOC příkaz) nebo na open dalšího dne.
Spouštět jednou denně po zavření trhu:  python3 bot.py [--refresh] [--capital 10000]
Napojení na brokera (např. Alpaca / Interactive Brokers API) je záměrně mimo –
nejdřív minimálně 3–6 měsíců paper tradingu.
"""
from __future__ import annotations

import argparse
import json
import os

import pandas as pd

import strategies as S
from data import UNIVERSE, load

SLEEVES = {  # stejné váhy jako v backtestu (run_research.bot_portfolio)
    "Multi-asset TSMOM L/S": 0.35,
    "Risk parity 10% vol": 0.35,
    "RSI(2) SPY": 0.075,
    "RSI(2) QQQ": 0.075,
    "BTC trend+volT": 0.10,
}
MULTI = ["SPY", "EFA", "EEM", "IWM", "TLT", "IEF", "GLD", "DBC", "UUP", "FXY", "VNQ", "LQD"]
RP = ["SPY", "TLT", "GLD", "DBC", "IEF"]


def targets(data: dict[str, pd.DataFrame]) -> tuple[dict, dict]:
    idx = data["SPY"].index
    etfs = [t for t, c in UNIVERSE.items() if c != "crypto"]
    C = pd.DataFrame({t: data[t].Close for t in etfs}).reindex(idx).ffill()
    sleeve_w = {
        "Multi-asset TSMOM L/S": S.multi_asset_tsmom(C, MULTI).iloc[-1],
        "Risk parity 10% vol": S.risk_parity(C, RP, target=0.10).iloc[-1],
        "RSI(2) SPY": pd.Series({"SPY": S.rsi2(data["SPY"], 252).iloc[-1]}),
        "RSI(2) QQQ": pd.Series({"QQQ": S.rsi2(data["QQQ"], 252).iloc[-1]}),
        "BTC trend+volT": pd.Series({"BTC-USD": S.trend_vol_target(data["BTC-USD"], 365).iloc[-1]}),
    }
    total: dict[str, float] = {}
    for name, w in sleeve_w.items():
        for t, x in w.items():
            if abs(x) > 1e-6:
                total[t] = total.get(t, 0.0) + SLEEVES[name] * float(x)
    detail = {k: {t: round(float(x), 4) for t, x in v.items() if abs(x) > 1e-6}
              for k, v in sleeve_w.items()}
    return dict(sorted(total.items(), key=lambda kv: -abs(kv[1]))), detail


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="stáhnout čerstvá data")
    ap.add_argument("--capital", type=float, default=10_000)
    a = ap.parse_args()
    data = load(refresh=a.refresh)
    total, detail = targets(data)
    asof = str(data["SPY"].index[-1].date())
    print(f"Cílové alokace k {asof} (kapitál {a.capital:,.0f} USD)\n")
    for t, w in total.items():
        side = "LONG " if w > 0 else "SHORT"
        print(f"  {side} {t:8s} {w:+7.1%}  ~ {w * a.capital:>10,.0f} USD")
    gross = sum(abs(w) for w in total.values())
    print(f"\n  Hrubá expozice {gross:.0%}, hotovost/T-bills {1 - sum(total.values()):.0%}")
    out = os.path.join(os.path.dirname(__file__), "..", "results", "latest_signals.json")
    with open(out, "w") as f:
        json.dump({"asof": asof, "targets": total, "sleeves": detail}, f, indent=2)


if __name__ == "__main__":
    main()
