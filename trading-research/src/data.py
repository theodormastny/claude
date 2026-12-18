"""Stažení a cache denních dat (Yahoo Finance, ceny upravené o dividendy a splity)."""
from __future__ import annotations

import os
import time

import pandas as pd
import yfinance as yf

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")
START = "2004-01-01"

# ticker -> třída aktiva (určuje náklady a anualizaci)
UNIVERSE: dict[str, str] = {
    # akciové indexy
    "SPY": "etf", "QQQ": "etf", "IWM": "etf", "DIA": "etf", "EFA": "etf", "EEM": "etf",
    # sektory S&P 500
    "XLK": "etf", "XLF": "etf", "XLE": "etf", "XLV": "etf", "XLY": "etf",
    "XLP": "etf", "XLI": "etf", "XLU": "etf", "XLB": "etf",
    # dluhopisy
    "TLT": "etf", "IEF": "etf", "SHY": "etf", "LQD": "etf", "HYG": "etf", "AGG": "etf",
    # komodity, nemovitosti, měny
    "GLD": "etf", "SLV": "etf", "USO": "etf", "DBC": "etf", "VNQ": "etf",
    "UUP": "etf", "FXE": "etf", "FXY": "etf",
    # země (pro pairs trading)
    "EWA": "etf", "EWC": "etf",
    # jednotlivé akcie
    "AAPL": "stock", "MSFT": "stock", "NVDA": "stock", "AMZN": "stock", "GOOGL": "stock",
    "META": "stock", "TSLA": "stock", "JPM": "stock", "XOM": "stock", "CVX": "stock",
    "JNJ": "stock", "KO": "stock", "PEP": "stock", "WMT": "stock",
    # krypto
    "BTC-USD": "crypto", "ETH-USD": "crypto", "SOL-USD": "crypto",
}

# Náklady na jednu stranu obchodu (spread + slippage + poplatek) v bazických bodech.
COST_BPS = {"etf": 3.0, "stock": 5.0, "crypto": 20.0}
PERIODS_PER_YEAR = {"etf": 252, "stock": 252, "crypto": 365}


def _path(t: str) -> str:
    return os.path.join(DATA_DIR, f"{t.replace('^', '_')}.csv")


def _download(tickers: list[str]) -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    for attempt in range(4):
        try:
            raw = yf.download(tickers, start=START, auto_adjust=True, progress=False,
                              group_by="ticker", threads=True)
            break
        except Exception:  # noqa: BLE001 - síťové chyby, zkusíme znovu
            time.sleep(2 ** attempt)
    else:
        raise RuntimeError("download failed")
    for t in tickers:
        df = raw[t] if isinstance(raw.columns, pd.MultiIndex) else raw
        df = df.dropna(subset=["Close"])
        if len(df):
            df.to_csv(_path(t))


def load(tickers: list[str] | None = None, refresh: bool = False) -> dict[str, pd.DataFrame]:
    tickers = tickers or list(UNIVERSE)
    missing = [t for t in tickers if refresh or not os.path.exists(_path(t))]
    if missing:
        _download(missing)
    out = {}
    for t in tickers:
        if os.path.exists(_path(t)):
            df = pd.read_csv(_path(t), index_col=0, parse_dates=True)
            out[t] = df[["Open", "High", "Low", "Close", "Volume"]].astype(float)
    return out


def risk_free(refresh: bool = False) -> pd.Series:
    """Roční výnos 13týdenních T-bills (^IRX) jako desetinné číslo."""
    p = _path("^IRX")
    if refresh or not os.path.exists(p):
        _download(["^IRX"])
    s = pd.read_csv(p, index_col=0, parse_dates=True)["Close"] / 100.0
    return s.clip(lower=0)
