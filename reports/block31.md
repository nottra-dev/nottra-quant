# Block 31 — scanner chiuso (paper trading, no promises)

Generated: 2026-12-13T11:46:30.026714+00:00. Assets looked at: 17. Scan time measured: 0.1s (network refresh 0.0s, compute 0.04s, mode cached_only).
Facts only: trend vs MA200, strength 1/3/12 months, 20-day volatility, relative volume, distance from 52-week high/low, relative strength vs SP500. No score predicts the future.
Weights (configs/scanner.json): {"trend": 1.0, "mom3": 1.0, "mom12": 0.5, "rs3": 1.0, "near_high": 0.5}.
Volume measured for 17 assets: AAPL, BNB, BTC, EFA, ETH, GLD, GOLD, IWM, MSFT, OIL, QQQ, SILVER, SOL, SP500, SPY, TLT, XRP. Volume not available for: none.
Filters: removed low volume 5 (BNB, ETH, BTC, XRP, SOL), removed high volatility 0, volume not available kept 0. Stale (>3 sessions behind the newest date, out of score): 0; missing: 0.

| # | asset | price | score | MA200 | days above | mom1 % | mom3 % | mom12 % | vol20 % | rel. vol | vs 52w high % | vs SP500 3m % | data at |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | AAPL | 338,65 | 4,840 | sopra | 178 | -4,8 | 1,7 | 21,5 | 19,3 | 0,99 | -5,5 | 8,9 | 2026-12-11 00:00:00+00:00 |
| 2 | TLT | 81,78 | 2,018 | sotto | 0 | 1,1 | 1,1 | -7,4 | 12,0 | 1,09 | -9,9 | 8,3 | 2026-12-11 00:00:00+00:00 |
| 3 | EFA | 98,44 | 1,322 | sotto | 0 | -5,9 | -7,0 | 2,1 | 21,2 | 0,92 | -9,5 | 0,3 | 2026-12-11 00:00:00+00:00 |
| 4 | SP500 | 7066,17 | 1,303 | sotto | 0 | -7,3 | -7,3 | 2,6 | 27,9 | 1,22 | -9,6 | 0,0 | 2026-12-11 00:00:00+00:00 |
| 5 | SPY | 705,29 | 1,299 | sotto | 0 | -7,2 | -7,3 | 2,6 | 27,7 | 1,03 | -9,5 | -0,0 | 2026-12-11 00:00:00+00:00 |
| 6 | IWM | 263,25 | 1,149 | sotto | 0 | -7,0 | -8,6 | 3,3 | 24,9 | 1,13 | -13,7 | -1,3 | 2026-12-11 00:00:00+00:00 |
| 7 | QQQ | 640,57 | 0,979 | sotto | 0 | -7,2 | -9,7 | 2,1 | 42,0 | 1,00 | -15,7 | -2,4 | 2026-12-11 00:00:00+00:00 |
| 8 | MSFT | 439,91 | 0,315 | sotto | 0 | -15,6 | -13,0 | -8,1 | 33,0 | 0,99 | -20,9 | -5,7 | 2026-12-11 00:00:00+00:00 |
| 9 | GLD | 340,79 | 0,120 | sotto | 0 | -6,7 | -13,2 | -12,4 | 32,4 | 0,63 | -31,3 | -6,0 | 2026-12-11 00:00:00+00:00 |
| 10 | GOLD | 3743,70 | 0,069 | sotto | 0 | -6,4 | -14,0 | -11,4 | 31,8 | 0,66 | -29,6 | -6,7 | 2026-12-11 00:00:00+00:00 |

## Motivi (top 10)

- AAPL: sopra la media 200 da 178 giorni · forza 3 mesi +1,7% · volatilità 20 giorni 19,3% (normale)
- TLT: sotto la media 200 da 192 giorni · forza 3 mesi +1,1% · volatilità 20 giorni 12,0% (bassa)
- EFA: sotto la media 200 da 19 giorni · forza 3 mesi -7,0% · volatilità 20 giorni 21,2% (normale)
- SP500: sotto la media 200 da 6 giorni · forza 3 mesi -7,3% · volatilità 20 giorni 27,9% (normale)
- SPY: sotto la media 200 da 6 giorni · forza 3 mesi -7,3% · volatilità 20 giorni 27,7% (normale)
- IWM: sotto la media 200 da 21 giorni · forza 3 mesi -8,6% · volatilità 20 giorni 24,9% (normale)
- QQQ: sotto la media 200 da 20 giorni · forza 3 mesi -9,7% · volatilità 20 giorni 42,0% (alta)
- MSFT: sotto la media 200 da 2 giorni · forza 3 mesi -13,0% · volatilità 20 giorni 33,0% (normale)
- GLD: sotto la media 200 da 74 giorni · forza 3 mesi -13,2% · volatilità 20 giorni 32,4% (normale)
- GOLD: sotto la media 200 da 69 giorni · forza 3 mesi -14,0% · volatilità 20 giorni 31,8% (normale)

Paper trading only. No return is promised. Assets with no measured volume keep their place and are named above.
