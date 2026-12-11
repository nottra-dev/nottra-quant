# Does the context help the decisions?

Measured on the walk-forward folds already stored in `reports/`.
Strategy: **TrendVol**. Rule under test: block the entry when the daily Fear & Greed value is <= 20.
Source: Alternative.me daily Fear & Greed history (daily values, UTC days).
The context column contains exactly the trades that survive the rule,
with the same compounding as the walk-forward tables. Nothing is simulated
again: the trades are the stored out-of-sample trades.

| Fold | Test window | Trades, no context | Return, no context | Trades, with context | Return, with context | Difference |
|---|---|---|---|---|---|---|
| 0 | 2024-02-26 to 2024-08-24 | 40 | -0.98% | 40 | -0.98% | +0.00% |
| 1 | 2024-08-24 to 2025-02-20 | 39 | -1.79% | 39 | -1.79% | +0.00% |
| 2 | 2025-02-20 to 2025-08-19 | 47 | -3.34% | 46 | -2.31% | +1.03% |
| 3 | 2025-08-19 to 2026-02-15 | 30 | -5.49% | 26 | -4.75% | +0.73% |

- Compounded return without context: **-11.15%**
- Compounded return with context: **-9.50%**
- Trades kept: 151; trades blocked by the rule: 5.

**Verdict: The context gate improved the result on these folds.**
