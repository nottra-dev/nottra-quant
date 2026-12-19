# Block 31 — scanner chiuso (paper trading, no promises)

Generated: 2026-12-18T18:00:05.723688+00:00. Assets looked at: 17. Scan time measured: 5.9s (network refresh 5.68s, compute 0.07s, mode network).
Facts only: trend vs MA200, strength 1/3/12 months, 20-day volatility, relative volume, distance from 52-week high/low, relative strength vs SP500. No score predicts the future.
Weights (configs/scanner.json): {"trend": 1.0, "mom3": 1.0, "mom12": 0.5, "rs3": 1.0, "near_high": 0.5}.
Volume measured for 17 assets: AAPL, BNB, BTC, EFA, ETH, GLD, GOLD, IWM, MSFT, OIL, QQQ, SILVER, SOL, SP500, SPY, TLT, XRP. Volume not available for: none.
Filters: removed low volume 6 (AAPL, SP500, GLD, XRP, BTC, SOL), removed high volatility 0, volume not available kept 0. Stale (>3 sessions behind the newest date, out of score): 0; missing: 0.

| # | asset | price | score | MA200 | days above | mom1 % | mom3 % | mom12 % | vol20 % | rel. vol | vs 52w high % | vs SP500 3m % | data at |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | TLT | 80,70 | 1,833 | sotto | 0 | 1,4 | -0,7 | -8,2 | 13,0 | 0,75 | -11,1 | 5,5 | 2026-12-17 00:00:00+00:00 |
| 2 | SPY | 716,84 | 1,507 | sotto | 0 | -2,1 | -5,9 | 5,6 | 30,1 | 0,62 | -8,0 | 0,3 | 2026-12-17 00:00:00+00:00 |
| 3 | IWM | 264,40 | 1,357 | sotto | 0 | -1,7 | -6,9 | 5,8 | 26,4 | 0,57 | -13,3 | -0,7 | 2026-12-17 00:00:00+00:00 |
| 4 | QQQ | 664,36 | 1,301 | sotto | 0 | 1,1 | -7,9 | 8,6 | 44,3 | 0,51 | -12,6 | -1,7 | 2026-12-17 00:00:00+00:00 |
| 5 | EFA | 97,08 | 1,222 | sotto | 0 | -4,2 | -7,5 | 2,3 | 21,9 | 0,55 | -10,8 | -1,3 | 2026-12-17 00:00:00+00:00 |
| 6 | OIL | 80,58 | 0,583 | sotto | 0 | -6,3 | -19,7 | 45,8 | 40,7 | 0,73 | -28,7 | -13,5 | 2026-12-17 00:00:00+00:00 |
| 7 | MSFT | 440,64 | 0,559 | sotto | 0 | -13,0 | -10,8 | -7,5 | 37,8 | 0,50 | -20,7 | -4,6 | 2026-12-17 00:00:00+00:00 |
| 8 | GOLD | 3728,10 | -0,241 | sotto | 0 | -3,5 | -15,8 | -13,9 | 33,1 | 0,52 | -29,9 | -9,6 | 2026-12-17 00:00:00+00:00 |
| 9 | SILVER | 43,73 | -3,038 | sotto | 0 | -7,5 | -34,3 | -30,3 | 62,2 | 11,18 | -62,0 | -28,1 | 2026-12-17 00:00:00+00:00 |
| 10 | BNB | 445,27 | -3,425 | sotto | 0 | -19,5 | -38,9 | -26,1 | 78,1 | 0,79 | -44,3 | -32,7 | 2026-12-17 00:00:00+00:00 |

## Motivi (top 10)

- TLT: sotto la media 200 da 196 giorni · forza 3 mesi -0,7% · volatilità 20 giorni 13,0% (bassa)
- SPY: sotto la media 200 da 10 giorni · forza 3 mesi -5,9% · volatilità 20 giorni 30,1% (normale)
- IWM: sotto la media 200 da 25 giorni · forza 3 mesi -6,9% · volatilità 20 giorni 26,4% (normale)
- QQQ: sotto la media 200 da 24 giorni · forza 3 mesi -7,9% · volatilità 20 giorni 44,3% (alta)
- EFA: sotto la media 200 da 23 giorni · forza 3 mesi -7,5% · volatilità 20 giorni 21,9% (normale)
- OIL: sotto la media 200 da 23 giorni · forza 3 mesi -19,7% · volatilità 20 giorni 40,7% (alta)
- MSFT: sotto la media 200 da 6 giorni · forza 3 mesi -10,8% · volatilità 20 giorni 37,8% (normale)
- GOLD: sotto la media 200 da 73 giorni · forza 3 mesi -15,8% · volatilità 20 giorni 33,1% (normale)
- SILVER: sotto la media 200 da 127 giorni · forza 3 mesi -34,3% · volatilità 20 giorni 62,2% (alta)
- BNB: sotto la media 200 da 36 giorni · forza 3 mesi -38,9% · volatilità 20 giorni 78,1% (alta)

Paper trading only. No return is promised. Assets with no measured volume keep their place and are named above.
