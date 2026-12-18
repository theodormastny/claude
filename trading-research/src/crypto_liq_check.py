"""Hloubková kontrola extrémní varianty (L=4h, z<-4.5, bez filtru objemu)."""
import numpy as np, pandas as pd
from crypto_liquidation import load_symbol, events, summarize, MAJORS, SPLIT, D, OUT
import glob, os
syms = sorted({os.path.basename(f).split("-")[0] for f in glob.glob(os.path.join(D, "*.zip"))})
data = {s: load_symbol(s) for s in syms}
for H in (12, 24):
    evs = []
    for s, df in data.items():
        e = events(df, 4, 4.5, 1.0, H, 0.0); e["sym"] = s; evs.append(e)
    ev = pd.concat(evs).sort_values("time"); ev["day"] = ev.time.dt.floor("D")
    print(f"\n===== H={H}h, n={len(ev)}, dní={ev.day.nunique()}")
    for c in (0.002, 0.005, 0.01, 0.02):
        x = ev.gross - c
        print(f"náklad {c:.1%}: průměr/obchod {x.mean():+.3%}  OOS {x[ev.time>=SPLIT].mean():+.3%}  win {(x>0).mean():.0%}")
    dsum = ev.groupby("day").gross.sum().sort_values()
    print("TOP 10 dní (součet hrubých výnosů):"); print(dsum.tail(10).round(3).to_string())
    print("5 nejhorších dní:"); print(dsum.head(5).round(3).to_string())
    for k in (5, 10, 20):
        keep = ~ev.day.isin(dsum.tail(k).index)
        print(f"bez {k} nejlepších dní: průměr {ev.gross[keep].mean():+.3%} (OOS {ev.gross[keep & (ev.time>=SPLIT)].mean():+.3%})")
    print("medián obchodu:", f"{ev.gross.median():+.3%}")
    ev["grp"] = np.where(ev.sym.isin(MAJORS), "major", "alt")
    print(ev.groupby([ev.time.dt.year, "grp"]).gross.agg(["count", "mean"]).unstack().round(4))
    # simulace portfolia: každý obchod 10 % kapitálu, náklady 0,5 %
    ev["pnl"] = 0.10 * (ev.gross - 0.005)
    m = ev.groupby(ev.time.dt.to_period("M")).pnl.sum()
    eq = (1 + m).cumprod()
    print(f"Portfolio (10 %/obchod, náklad 0,5 %): CAGR {(eq.iloc[-1])**(12/len(m))-1:+.1%}, "
          f"Sharpe(měs) {m.mean()/m.std()*np.sqrt(12):.2f}, maxDD {(eq/eq.cummax()-1).min():.1%}, ziskové měsíce {(m>0).mean():.0%}")
    if H == 24:
        ev.drop(columns=["net"]).to_csv(os.path.join(OUT, "crypto_liquidation_extreme_events.csv"), index=False)

# --- realistická simulace: max 100 % kapitálu v trhu, max 10 % na minci, náklad 0,5 %
print("\n=== Simulace s limitem expozice (28 mincí vč. delistovaných)")
for H in (12, 24):
    evs = []
    for s, df in data.items():
        e = events(df, 4, 4.5, 1.0, H, 0.0); e["sym"] = s; evs.append(e)
    ev = pd.concat(evs).sort_values("time")
    for per in (0.05, 0.10):
        # obchody otevřené ve stejné hodině se dělí o volný kapitál; překryv řešíme na úrovni hodin
        open_until, eqv, pnl_rows = [], 1.0, []
        for t, grp in ev.groupby("time"):
            open_until = [(u, w) for u, w in open_until if u > t]
            free = max(0.0, 1.0 - sum(w for _, w in open_until))
            w = min(per, free / len(grp)) if len(grp) else 0
            for g in grp.gross:
                pnl_rows.append((t, w * (g - 0.005)))
            open_until += [(t + pd.Timedelta(hours=H), w)] * len(grp)
        p = pd.DataFrame(pnl_rows, columns=["t", "pnl"]).set_index("t").pnl
        m = p.groupby(p.index.to_period("M")).sum()
        eq = (1 + m).cumprod()
        oos = m[m.index >= pd.Period("2024-01", "M")]
        print(f"H={H}h, {per:.0%}/mince: CAGR {eq.iloc[-1]**(12/len(m))-1:+.1%}, Sharpe {m.mean()/m.std()*np.sqrt(12):.2f}, "
              f"maxDD {(eq/eq.cummax()-1).min():.1%}, OOS CAGR {(1+oos).prod()**(12/len(oos))-1:+.1%}, ziskové měsíce {(m>0).mean():.0%}")
