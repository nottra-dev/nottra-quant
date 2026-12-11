# Weekly paper review

Window: 2026-12-04 to 2026-12-11 (last 7 days).
Paper trading only. No live order, no exchange key, no promise of return.

## What the system saw

- Decisions: 21 (8 enter, 13 exit, 0 hold).
- Closed entries: 8, win rate 37.5%, mean -0.02%.

Last entries:
- 2026-12-10T20:06:00 BTC/USD at 47593.33: close above EMA3 on a 1m candle
- 2026-12-10T20:05:00 BTC/USD at 47557.93: close above EMA3 on a 1m candle
- 2026-12-10T20:04:00 BTC/USD at 47517.89: close above EMA3 on a 1m candle

## What it learned

- Calibration windows: 8 of 8 had test events.
- Brier score better than the base rate in 4 of 8.
- Kept entries win 28.1%; skipped entries win 42.0% (7223 skipped).
- Method: Entry rule events on the training window, outcome simulated with the same stop, take profit and holding limit as the engine, monotone calibrator fit on train only, Brier score and gate measured on the later test window.

## Where it was wrong

- 2026-12-10T20:07:00 BTC/USD: -0.11% (signal reason: close above EMA3 on a 1m candle)
- 2026-12-10T20:09:00 BTC/USD: -0.09% (signal reason: close above EMA3 on a 1m candle)
- 2026-12-10T20:06:00 BTC/USD: -0.05% (signal reason: close above EMA3 on a 1m candle)
- The probability gate skipped entries with a 42.0% win rate.

## What it would change

- Paper entries win 37.5% of the time: the entry filter is too loose. Demand a higher signal score.
- Mean result per closed entry is -0.02%. Costs are eating the edge: trade less, not more.
- The calibrator beat the base rate in 4 of 8 test windows. Use it as a weak filter only.
- The gate removes entries that win 42.0% of the time, more than the entries it keeps. Raise the gate probability or drop the gate.
- Out of sample, these strategies lose after costs: TrendVol, MeanRevRegime.

## Out-of-sample reference

| Strategy | Trades | Return | Max drawdown |
|---|---|---|---|
| TrendVol | 156 | -11.15% | 14.86% |
| MeanRevRegime | 8 | -2.78% | 3.01% |
| BuyHold | 4 | 10.21% | 8.07% |

---

This report measures. It does not forecast. Past results do not guarantee future results.
