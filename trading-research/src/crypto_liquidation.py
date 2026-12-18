"""Test hypotézy 'nucené protistrany' na kryptu:
po kaskádovém výprodeji (prudký pád + výbuch objemu = likvidace pákových pozic)
se cena během několika hodin částečně vrací.

Data: Binance USDT-M perpetual futures, hodinové svíčky (data.binance.vision), 2020–2026.
Žádný look-ahead: signál z uzavřené hodinové svíčky t, vstup na jejím close, výstup po H hodinách.
Náklady: taker 0,04 % + skluz 0,06 % na stranu = 0,20 % round-trip (alty +0,10 %).
"""
from __future__ import annotations

import glob
import io
import itertools
import os
import zipfile

import numpy as np
import pandas as pd

D = os.path.join(os.path.dirname(__file__), "..", "data", "binance")
OUT = os.path.join(os.path.dirname(__file__), "..", "results")
MAJORS = {"BTCUSDT", "ETHUSDT", "BNBUSDT", "XRPUSDT", "SOLUSDT"}
SPLIT = pd.Timestamp("2024-01-01")


def load_symbol(sym: str) -> pd.DataFrame:
    frames = []
    for f in sorted(glob.glob(os.path.join(D, f"{sym}-1h-*.zip"))):
        with zipfile.ZipFile(f) as z:
            raw = z.read(z.namelist()[0]).decode()
        df = pd.read_csv(io.StringIO(raw), header=None)
        if not str(df.iloc[0, 0]).isdigit():  # novější soubory mají hlavičku
            df = df.iloc[1:]
        frames.append(df.iloc[:, [0, 4, 5]].astype(float))
    df = pd.concat(frames)
    df.columns = ["t", "close", "vol"]
    unit = "us" if df.t.max() > 1e14 else "ms"  # Binance od 2025 v mikrosekundách
    df.index = pd.to_datetime(df.t, unit=unit) if unit == "ms" else pd.to_datetime(df.t.astype("int64"), unit="us")
    return df[~df.index.duplicated()].sort_index()[["close", "vol"]]


def events(df: pd.DataFrame, L: int, Z: float, V: float, H: int, cost: float) -> pd.DataFrame:
    lr = np.log(df.close).diff()
    sig = lr.rolling(720, min_periods=500).std().shift(L)          # volatilita PŘED pohybem
    z = lr.rolling(L).sum() / (sig * np.sqrt(L))
    vmed = df.vol.rolling(720, min_periods=500).median().shift(L)
    vratio = df.vol.rolling(L).sum() / (vmed * L)
    # log výnos t -> t+H; při delistingu (konec dat) výstup na poslední dostupné ceně,
    # jinak by se ztráty zkrachovalých mincí (LUNA, FTT) tiše vynechaly
    lc = np.log(df.close).values
    j = np.minimum(np.arange(len(lc)) + H, len(lc) - 1)
    fwd = pd.Series(lc[j] - lc, index=df.index)
    fwd.iloc[-1] = np.nan
    sig_ok = ((z < -Z) & (vratio > V)).values
    fv = fwd.values
    rows, i, n = [], 0, len(df)
    while i < n:                                                    # nepřekrývající se obchody
        if sig_ok[i] and not np.isnan(fv[i]):
            g = np.expm1(fv[i])
            rows.append((df.index[i], g, g - cost))
            i += H
        else:
            i += 1
    return pd.DataFrame(rows, columns=["time", "gross", "net"])


def daily_t(ev: pd.DataFrame, col: str) -> float:
    """t-stat na denních průměrech (události ve stejný den = jeden pozorovaný bod,
    protože krach často zasáhne všechny mince naráz)."""
    d = ev.groupby(ev.time.dt.floor("D"))[col].mean()
    return d.mean() / d.std() * np.sqrt(len(d)) if len(d) > 2 and d.std() > 0 else np.nan


def summarize(ev: pd.DataFrame) -> dict:
    if len(ev) < 5:
        return {"n": len(ev)}
    return {"n": len(ev), "days": ev.time.dt.floor("D").nunique(),
            "gross": ev.gross.mean(), "net": ev.net.mean(), "win": (ev.net > 0).mean(),
            "t_daily": daily_t(ev, "net")}


def main():
    syms = sorted({os.path.basename(f).split("-")[0] for f in glob.glob(os.path.join(D, "*.zip"))})
    data = {s: load_symbol(s) for s in syms}
    print("mince:", len(data), {s: str(d.index[0].date()) for s, d in data.items()})

    grid = list(itertools.product([1, 4], [2.5, 3.5, 4.5], [1.0, 3.0], [4, 12, 24, 48]))
    rows, store = [], {}
    for L, Z, V, H in grid:
        evs = []
        for s, df in data.items():
            cost = 0.002 if s in MAJORS else 0.003
            e = events(df, L, Z, V, H, cost)
            e["sym"] = s
            evs.append(e)
        ev = pd.concat(evs)
        store[(L, Z, V, H)] = ev
        r = {"L": L, "Z": Z, "V": V, "H": H}
        for tag, part in [("IS", ev[ev.time < SPLIT]), ("OOS", ev[ev.time >= SPLIT])]:
            r.update({f"{k}_{tag}": v for k, v in summarize(part).items()})
        rows.append(r)
    res = pd.DataFrame(rows)

    # bezpodmínečný základ: náhodný vstup kdykoliv, stejné H (drift trhu)
    base = {}
    for H in [4, 12, 24, 48]:
        x = []
        for s, df in data.items():
            lr = np.log(df.close).diff()
            x.append(np.expm1(lr[::-1].rolling(H).sum()[::-1].shift(-1)).dropna())
        base[H] = pd.concat(x).mean()
    res["base_drift"] = res.H.map(base)

    res.to_csv(os.path.join(OUT, "crypto_liquidation_grid.csv"), index=False)
    pd.set_option("display.width", 250)
    pd.set_option("display.max_rows", 100)
    show = res[["L", "Z", "V", "H", "n_IS", "gross_IS", "net_IS", "win_IS", "t_daily_IS",
                "n_OOS", "gross_OOS", "net_OOS", "win_OOS", "t_daily_OOS", "base_drift"]]
    print(show.round(4).to_string())

    best = res.sort_values("t_daily_IS", ascending=False).iloc[0]
    key = (int(best.L), best.Z, best.V, int(best.H))
    print("\nNejlepší podle IS:", key)
    ev = store[key]
    ev["major"] = ev.sym.isin(MAJORS)
    ev["period"] = np.where(ev.time < SPLIT, "IS", "OOS")
    print(ev.groupby(["period", "major"]).apply(lambda g: pd.Series(summarize(g))).round(4))
    print(ev.groupby(ev.time.dt.year).apply(lambda g: pd.Series(summarize(g))).round(4))
    ev.to_csv(os.path.join(OUT, "crypto_liquidation_best_events.csv"), index=False)
    print("korelace IS vs OOS net přes grid:", res.net_IS.corr(res.net_OOS).round(2),
          "| podíl konfigurací s net>0 OOS:", (res.net_OOS > 0).mean().round(2))


if __name__ == "__main__":
    main()
