# Block 7: TrendH4 + regime filter, checked properly

- generated: 2026-12-12T11:34:15.581557+00:00
- fees per side: 0.0015 (commission + slippage, same as the lab)
- the regime filter decides at entry inside the simulation; no trade is removed after the fact

## 1. In-sample walk-forward, per fold

| Fold | Test window | Variant | Trades | Net return | Max drawdown | Wins |
|---|---|---|---|---|---|---|
| 0 | 2024-02-26 to 2024-08-24 | plain | 8 | -7.71% | +7.71% | 0 |
| 0 | 2024-02-26 to 2024-08-24 | filtered | 6 | -5.59% | +5.59% | 0 |
| 0 | 2024-02-26 to 2024-08-24 | reference | 2 | +2.37% | +2.21% | 1 |
| 1 | 2024-08-24 to 2025-02-20 | plain | 27 | +8.42% | +3.77% | 12 |
| 1 | 2024-08-24 to 2025-02-20 | filtered | 19 | +4.80% | +2.94% | 8 |
| 1 | 2024-08-24 to 2025-02-20 | reference | 2 | +9.93% | +0.37% | 1 |
| 2 | 2025-02-20 to 2025-08-19 | plain | 27 | +5.30% | +8.05% | 11 |
| 2 | 2025-02-20 to 2025-08-19 | filtered | 20 | +7.95% | +5.61% | 10 |
| 2 | 2025-02-20 to 2025-08-19 | reference | 2 | +17.60% | +0.00% | 2 |
| 3 | 2025-08-19 to 2026-02-15 | plain | 5 | -4.99% | +4.99% | 0 |
| 3 | 2025-08-19 to 2026-02-15 | filtered | 6 | -6.35% | +6.35% | 0 |
| 3 | 2025-08-19 to 2026-02-15 | reference | 2 | -23.91% | +23.91% | 0 |

### In-sample totals (all test windows)

| Variant | Trades | Wins | Losses | Avg per trade | Net return | Max drawdown | Profit factor |
|---|---|---|---|---|---|---|---|
| plain | 67 | 23 | 44 | +0.08% | +1.02% | +8.57% | 1.02 |
| filtered | 51 | 18 | 33 | +0.08% | +0.81% | +8.00% | 1.03 |
| reference | 8 | 4 | 4 | +5.83% | +5.99% | +18.41% | 1.22 |

Folds measured: 4. Allowed regimes for TrendH4: trend_up.

## 2. Out-of-sample (2022 bear market, never used for picking)

- period: 2022-01-01 to 2023-03-01
- fixed parameters (first grid row, not chosen on this period): {'ema_fast': 20, 'ema_slow': 100, 'adx_min': 20.0, 'rsi_max': 70.0, 'atr_min_pct': 0.3, 'atr_max_pct': 6.0}

| Variant | Trades | Wins | Losses | Avg per trade | Net return | Max drawdown |
|---|---|---|---|---|---|---|
| plain | 9 | 5 | 4 | +3.71% | +6.68% | +2.74% |
| filtered | 9 | 5 | 4 | +3.11% | +5.60% | +3.73% |
| reference | 2 | 2 | 0 | +29.06% | +11.62% | +0.00% |

## 3. Sensitivity (one parameter at a time, in-sample)

| Parameter | Value | Trades | Net return | Max drawdown |
|---|---|---|---|---|
| atr_window | 7 | 51 | -5.18% | +9.13% |
| atr_window | 14 | 51 | +0.81% | +8.00% |
| atr_window | 28 | 51 | +0.81% | +8.00% |
| ma_fast_ma_slow | MA30/120 | 53 | +0.85% | +6.83% |
| ma_fast_ma_slow | MA50/200 | 51 | +0.81% | +8.00% |
| ma_fast_ma_slow | MA80/250 | 48 | -1.68% | +10.77% |
| volume_min_ratio | 0.0 | 51 | +0.81% | +8.00% |
| volume_min_ratio | 0.8 | 49 | -6.79% | +9.17% |
| volume_min_ratio | 1.2 | 43 | -6.93% | +9.46% |

## 4. Decision

- enable the regime filter for TrendH4 by default: **no**
- checks: {"oos_filtered_beats_reference": false, "oos_filtered_beats_plain": false, "insample_filtered_beats_plain": false, "insample_filtered_beats_reference": false, "sensitivity_mostly_positive": false, "sensitivity_positive_count": 5, "sensitivity_count": 9, "sensitivity_vs_reference": 0, "sample_large_enough": false}

Rule: enable only if the filtered variant beats buy & hold out-of-sample,
beats the plain variant in-sample, and stays positive under small parameter changes.
A small trade count vetoes enabling, and every veto is written above.
