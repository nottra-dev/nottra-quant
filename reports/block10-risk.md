# Block 10: risk first, return per unit of risk

- generated: 2026-12-12T15:49:37.169061+00:00
- window: 2019-09-30 to 2026-12-12 (monthly points)
- base: MA200, monthly, cost 0.15% per side on every weight change, no lookahead
- bootstrap: 1000 resamples of monthly returns, seed 20261212, 95% interval
- Calmar = annualised return / |maximum drawdown|. Sharpe uses monthly returns, sqrt(12).
- Volatility control scale uses the weighted realised volatility of held assets at each rebalance day and is capped at 1.0: exposure is only reduced.
- Risk criterion written before measurement: `reports/acceptance-rule.md` (Block 10 addendum).

## One table: full window, same window and costs for everyone

| Variant | Net return | Max drawdown | Sharpe | Sharpe 95% interval | Calmar | Rebalances |
|---|---|---|---|---|---|---|
| BTC buy & hold | +471.91% | -73.05% | 0.68 | [-0.05, 1.41] | 0.38 | 88 |
| Base MA200 (Block 9) | +394.09% | -32.70% | 0.79 | [0.09, 1.49] | 0.76 | 88 |
| Volatility control 15% (reduction only) | +95.68% | -13.35% | 0.78 | [0.08, 1.50] | 0.73 | 88 |
| Volatility control 25% (reduction only) | +191.98% | -21.12% | 0.80 | [0.10, 1.50] | 0.76 | 88 |
| Risk parity (inverse volatility) | +267.01% | -28.38% | 0.92 | [0.22, 1.66] | 0.70 | 88 |
| Absolute momentum filter (price above rising average) | +299.70% | -35.34% | 0.71 | [0.00, 1.39] | 0.60 | 88 |

## Economic reasons

- **Base MA200 (Block 9)**: Block 9 base: equal capital per held asset above its 200-day average.
- **Volatility control 15% (reduction only)**: Cut total exposure when held assets are volatile, keep cash. Scale never above 1.0, so leverage is zero: reduction only.
- **Volatility control 25% (reduction only)**: Same exposure cut with a higher annual volatility target (25%). Reduction only, never above 1.0.
- **Risk parity (inverse volatility)**: Equal risk per asset, not equal capital: weight inversely to each asset's own recent volatility. Calm assets carry more, wild assets less.
- **Absolute momentum filter (price above rising average)**: Hold only when price is above its average AND the average is rising. Adds a demand for an improving trend, else cash.

## Two halves separately

- first half: 2019-09-30 to 2023-05-07
- second half: 2023-05-07 to 2026-12-12

| Variant | First half Sharpe | Second half Sharpe | First half return | Second half return |
|---|---|---|---|---|
| BTC buy & hold | 0.81 | 0.54 | +241.83% | +66.81% |
| Base MA200 (Block 9) | 0.92 | 0.69 | +177.50% | +85.07% |
| Volatility control 15% (reduction only) | 0.91 | 0.68 | +50.96% | +31.55% |
| Volatility control 25% (reduction only) | 0.90 | 0.73 | +89.92% | +57.43% |
| Risk parity (inverse volatility) | 1.00 | 0.90 | +121.64% | +70.16% |
| Absolute momentum filter (price above rising average) | 0.96 | 0.44 | +197.19% | +38.48% |

## Walk-forward: 3 years to form signals, 1 year test, stepped 1 year

- pooled BTC test Sharpe: 0.96 on 48 pooled months

| Variant | Pooled test Sharpe | Windows beat BTC | Windows total |
|---|---|---|---|
| Base MA200 (Block 9) | 1.02 | 2 | 4 |
| Volatility control 15% (reduction only) | 1.09 | 1 | 4 |
| Volatility control 25% (reduction only) | 1.14 | 1 | 4 |
| Risk parity (inverse volatility) | 1.43 | 3 | 4 |
| Absolute momentum filter (price above rising average) | 0.86 | 1 | 4 |

## Decision against the Block 10 risk rule

- BTC buy & hold full window: return +471.91%, Sharpe 0.68, Calmar 0.38.
- Return floor (80% of BTC): +377.53%.
- **Base MA200 (Block 9)**: does not pass, stays in the laboratory (failed: wf_majority).
- **Volatility control 15% (reduction only)**: does not pass, stays in the laboratory (failed: return_floor, wf_majority).
- **Volatility control 25% (reduction only)**: does not pass, stays in the laboratory (failed: return_floor, wf_majority).
- **Risk parity (inverse volatility)**: does not pass, stays in the laboratory (failed: return_floor).
- **Absolute momentum filter (price above rising average)**: does not pass, stays in the laboratory (failed: return_floor, sharpe_above_btc_h2, wf_pooled_above_btc, wf_majority).

- Any passing variant is a risk advantage only. It is not a promise of higher return.
