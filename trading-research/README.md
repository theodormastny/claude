# Výzkum obchodních strategií + signální bot

Backtest 11 rodin strategií, které používají kvantitativní fondy (trend following / CTA,
risk parity, statistická arbitráž, mean reversion, momentum, sezónnost) na 48 tickerech
(ETF, akcie, krypto, 2004–2026). Interaktivní report: `results/report.html`.

## Hlavní zjištění

| | Výsledek |
|---|---|
| Testovaných variant | 480 (+ 48× buy & hold jako benchmark) |
| Vyšší Sharpe než buy & hold stejného tickeru | 23 % variant |
| Prošlo Deflated Sharpe testem (korekce na vícenásobné testování) | 0 |
| Korelace Sharpe in-sample (2004–15) vs out-of-sample (2016–26) | 0,48 |
| Nejlepší desetina IS → OOS | Sharpe 1,05 → 0,46 |
| Nejsilnější jednotlivá strategie | BTC trend + vol target: Sharpe 1,19, propad −20 % (B&H −83 %) |
| Kombinovaný bot (od 9/2015) | 6,3 % p.a., vol 8,3 %, max. propad −19 % (SPY 14,1 % p.a., −34 %) |

* **Trend filtry + volatility targeting** obvykle nezvýší výnos, ale ořežou maximální propad
  o 20–30 procentních bodů. Na kryptu fungují nejlépe.
* **Mean reversion** (RSI(2), IBS) funguje jen na akciových indexech a je citlivá na exekuci
  (IBS při zpoždění o 1 den ztratí téměř celý edge).
* **Pairs trading** (KO/PEP, XOM/CVX, EWA/EWC, GLD/SLV) na denních datech nevydělal.
* **Risk parity** a obyčejné 60/40 mají nejlepší poměr výnos/riziko z portfolií.
* Walk-forward optimalizace parametrů SMA neporazila pevné 50/200 → nepřeoptimalizovávat.

## Metodika (proč se výsledkům dá věřit víc než typickému backtestu)

* Žádný look-ahead: signál z close dne *t* se drží na výnosu *t → t+1*; test se zpožděním o další den (lag 2).
* Náklady 3 bps (ETF), 5 bps (akcie), 20 bps (krypto) na stranu; hotovost vydělává T-bills (^IRX).
* Parametry z literatury, ne optimalizované; IS 2004–2015 / OOS 2016–2026.
* Chybovost: úspěšnost/chybovost obchodů, profit factor, 95% interval Sharpe (Lo 2002),
  PSR, Deflated Sharpe Ratio (Bailey & López de Prado 2014), stationary block bootstrap.
* Mřížky parametrů (robustnost) a walk-forward optimalizace.
* Omezení: survivorship bias u akcií (dnešní velké firmy), krátká historie krypta, bez daní.

## Spuštění

```bash
pip install -r requirements.txt
cd src
python3 run_research.py      # stáhne data (Yahoo Finance), spustí všechny backtesty -> results/*.csv
python3 build_report.py      # vygeneruje results/report.html
python3 bot.py --refresh     # dnešní cílové alokace kombinovaného bota -> results/latest_signals.json
```

`bot.py` nic neobchoduje – vypíše cílové váhy. Doporučený postup: 3–6 měsíců paper tradingu,
porovnat s backtestem, teprve pak napojit brokera (např. Alpaca nebo Interactive Brokers API)
s malým kapitálem.

## Struktura

| Soubor | Obsah |
|---|---|
| `src/data.py` | univerzum tickerů, náklady, stažení a cache dat |
| `src/engine.py` | vektorový backtester (single-asset i portfolio) |
| `src/strategies.py` | všech 11 single-asset + 6 portfoliových strategií s odkazy na literaturu |
| `src/metrics.py` | Sharpe, CI, PSR, DSR, bootstrap, statistiky obchodů |
| `src/run_research.py` | celý výzkum: grid, OOS, robustnost, walk-forward, bot portfolio |
| `src/bot.py` | denní generátor signálů |
| `results/*.csv` | všechny výsledky v tabulkách |

Není to investiční doporučení. Backtest není záruka budoucích výsledků.
