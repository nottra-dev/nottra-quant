# Block 30 — scanner (paper trading, no promises)

Generated: 2026-12-13T11:31:07.210117+00:00. Assets looked at: 17. Scan time measured: 0.1s.
Facts only: trend vs MA200, strength 1/3/12 months, 20-day volatility, relative volume, distance from 52-week high/low, relative strength vs SP500. No score predicts the future.
Weights (configs/scanner.json): {"trend": 1.0, "mom3": 1.0, "mom12": 0.5, "rs3": 1.0, "near_high": 0.5}.
Filters: removed low volume 0, volume not measured (kept, declared) 17, removed high volatility 0. Stale (>3 sessions behind the newest date, out of score): 0; missing: 0.

| # | asset | price | score | MA200 | days above | mom1 % | mom3 % | mom12 % | vol20 % | rel. vol | vs 52w high % | vs SP500 3m % | data at |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | AAPL | 338.65 | 4.845 | sopra | 1 | -4.8 | 1.7 | 21.5 | 19.3 | non misurato | -5.5 | 8.9 | 2026-12-11 00:00:00+00:00 |
| 2 | TLT | 81.78 | 2.021 | sotto | 0 | 1.1 | 1.1 | -7.4 | 12.0 | non misurato | -9.9 | 8.3 | 2026-12-11 00:00:00+00:00 |
| 3 | EFA | 98.44 | 1.322 | sotto | 0 | -5.9 | -7.0 | 2.1 | 21.2 | non misurato | -9.5 | 0.3 | 2026-12-11 00:00:00+00:00 |
| 4 | SP500 | 7066.17 | 1.304 | sotto | 0 | -7.3 | -7.3 | 2.6 | 27.9 | non misurato | -9.6 | 0.0 | 2026-12-11 00:00:00+00:00 |
| 5 | SPY | 705.29 | 1.299 | sotto | 0 | -7.2 | -7.3 | 2.6 | 27.7 | non misurato | -9.5 | -0.0 | 2026-12-11 00:00:00+00:00 |
| 6 | IWM | 263.25 | 1.149 | sotto | 0 | -7.0 | -8.6 | 3.3 | 24.9 | non misurato | -13.7 | -1.3 | 2026-12-11 00:00:00+00:00 |
| 7 | QQQ | 640.57 | 0.978 | sotto | 0 | -7.2 | -9.7 | 2.1 | 42.0 | non misurato | -15.7 | -2.4 | 2026-12-11 00:00:00+00:00 |
| 8 | MSFT | 439.91 | 0.312 | sotto | 0 | -15.6 | -13.0 | -8.1 | 33.0 | non misurato | -20.9 | -5.7 | 2026-12-11 00:00:00+00:00 |
| 9 | GLD | 340.79 | 0.117 | sotto | 0 | -6.7 | -13.2 | -12.4 | 32.4 | non misurato | -31.3 | -6.0 | 2026-12-11 00:00:00+00:00 |
| 10 | GOLD | 3743.70 | 0.066 | sotto | 0 | -6.4 | -14.0 | -11.4 | 31.8 | non misurato | -29.6 | -6.7 | 2026-12-11 00:00:00+00:00 |

## Reasons (top rows)

- AAPL: sopra la media 200 giorni da 1 giorni; forza 1 mese -4.8%, 3 mesi +1.7%, 12 mesi +21.5%; volatilità nella norma (19.3%)
- TLT: sotto la media 200 giorni (trend debole); forza 1 mese +1.1%, 3 mesi +1.1%, 12 mesi -7.4%; volatilità bassa (12.0%)
- EFA: sotto la media 200 giorni (trend debole); forza 1 mese -5.9%, 3 mesi -7.0%, 12 mesi +2.1%; volatilità nella norma (21.2%)
- SP500: sotto la media 200 giorni (trend debole); forza 1 mese -7.3%, 3 mesi -7.3%, 12 mesi +2.6%; volatilità nella norma (27.9%)
- SPY: sotto la media 200 giorni (trend debole); forza 1 mese -7.2%, 3 mesi -7.3%, 12 mesi +2.6%; volatilità nella norma (27.7%)

Paper trading only. No return is promised. "volume not measured" rows keep their score without the volume filter — declared, not hidden.
