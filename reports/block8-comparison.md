# Block 8 comparison: every strategy, same procedure, same costs

- generated: 2026-12-12T11:42:57.588225+00:00
- fees per side: 0.0015 (commission + slippage)
- acceptance rule: `reports/acceptance-rule.md` (written before measuring)
- parameters are chosen on training windows only; the out-of-sample period uses the fixed first grid row
- buy & hold: in-sample +5.99%, out-of-sample +11.62%

## In-sample walk-forward (test windows, 4 folds)

| Strategy | Trades | Wins | Net return | Max drawdown | Profit factor | Verdict |
|---|---|---|---|---|---|---|
| TrendH1 | 279 | 77 | -27.57% | +28.48% | 0.74 | laboratorio (campione insufficiente fuori campione) |
| TrendH4 | 67 | 23 | +1.02% | +8.57% | 1.02 | laboratorio (campione insufficiente fuori campione) |
| TrendD1 | 33 | 10 | -4.98% | +11.67% | 0.80 | laboratorio (campione insufficiente fuori campione) |
| MeanRevTime | 81 | 48 | +0.95% | +4.06% | 1.10 | laboratorio (campione insufficiente fuori campione) |
| BreakoutVol | 269 | 81 | -17.44% | +19.07% | 0.77 | laboratorio (non passa la regola di accettazione) |
| RelativeMomentum | 159 | 64 | -14.24% | +17.08% | 0.81 | laboratorio (campione insufficiente fuori campione) |
| TrendContext | 170 | 52 | -8.42% | +17.42% | 0.89 | laboratorio (campione insufficiente fuori campione) |
| VolNormTrend | 67 | 23 | -0.43% | +8.20% | 0.99 | laboratorio (campione insufficiente fuori campione) |
| MeanRevRange | 34 | 15 | -3.28% | +4.22% | 0.51 | laboratorio (campione insufficiente fuori campione) |
| BreakoutVol2 | 163 | 53 | -6.48% | +12.27% | 0.84 | laboratorio (campione insufficiente fuori campione) |
| CashStrong | 25 | 9 | +0.62% | +5.23% | 1.05 | laboratorio (campione insufficiente fuori campione) |
| BuyHoldRef | 8 | 4 | +5.99% | +18.41% | 1.22 | reference row |

## Out-of-sample 2022-01-01 to 2023-03-01 (never used for picking)

| Strategy | Trades | Wins | Net return | Max drawdown | Profit factor | Sample |
|---|---|---|---|---|---|---|
| TrendH1 | 29 | 9 | +7.50% | +4.27% | 1.91 | campione insufficiente |
| TrendH4 | 9 | 5 | +6.68% | +2.74% | 3.22 | campione insufficiente |
| TrendD1 | 0 | 0 | +0.00% | +0.00% | non misurato | campione insufficiente |
| MeanRevTime | 2 | 1 | -0.08% | +0.17% | 0.55 | campione insufficiente |
| BreakoutVol | 32 | 15 | +4.67% | +3.62% | 1.62 | ok |
| RelativeMomentum | 12 | 7 | +5.18% | +2.10% | 2.11 | campione insufficiente |
| TrendContext | 29 | 9 | +7.50% | +4.27% | 1.91 | campione insufficiente |
| VolNormTrend | 9 | 5 | +4.64% | +2.07% | 3.10 | campione insufficiente |
| MeanRevRange | 6 | 4 | -0.21% | +0.52% | 0.59 | campione insufficiente |
| BreakoutVol2 | 19 | 12 | +7.96% | +0.81% | 4.89 | campione insufficiente |
| CashStrong | 0 | 0 | +0.00% | +0.00% | non misurato | campione insufficiente |
| BuyHoldRef | 2 | 2 | +11.62% | +0.00% | non misurato | campione insufficiente |

## Sensitivity: one parameter changed (in-sample)

| Strategy | Changed parameter | New value | Trades | Net return | Holds (>0) |
|---|---|---|---|---|---|
| TrendH1 | adx_min | 25.0 | 223 | -21.22% | no |
| TrendH4 | adx_min | 25.0 | 54 | -2.03% | no |
| TrendD1 | adx_min | 25.0 | 23 | -0.38% | no |
| MeanRevTime | bb_std | 2.5 | 57 | +0.74% | yes |
| BreakoutVol | lookback | 55 | 228 | -12.12% | no |
| RelativeMomentum | non misurato | non misurato | non misurato | non misurato | non misurato |
| TrendContext | fear_greed_min | 25 | 170 | -8.42% | no |
| VolNormTrend | atr_ref_window | 336 | 66 | -2.88% | no |
| MeanRevRange | bb_std | 2.5 | 30 | -2.28% | no |
| BreakoutVol2 | vol_mult | 1.8 | 147 | -4.13% | no |
| CashStrong | adx_min | 30.0 | 7 | -2.21% | no |
| BuyHoldRef | non misurato | non misurato | non misurato | non misurato | non misurato |

## Decision per strategy

- TrendH1: laboratorio (campione insufficiente fuori campione) (checks: {"oos_beats_reference": false, "oos_trades_ge_30": false, "insample_not_deeply_negative": false, "sensitivity_holds": false}); reason: non dichiarata
- TrendH4: laboratorio (campione insufficiente fuori campione) (checks: {"oos_beats_reference": false, "oos_trades_ge_30": false, "insample_not_deeply_negative": true, "sensitivity_holds": false}); reason: non dichiarata
- TrendD1: laboratorio (campione insufficiente fuori campione) (checks: {"oos_beats_reference": false, "oos_trades_ge_30": false, "insample_not_deeply_negative": true, "sensitivity_holds": false}); reason: non dichiarata
- MeanRevTime: laboratorio (campione insufficiente fuori campione) (checks: {"oos_beats_reference": false, "oos_trades_ge_30": false, "insample_not_deeply_negative": true, "sensitivity_holds": true}); reason: non dichiarata
- BreakoutVol: laboratorio (non passa la regola di accettazione) (checks: {"oos_beats_reference": false, "oos_trades_ge_30": true, "insample_not_deeply_negative": false, "sensitivity_holds": false}); reason: non dichiarata
- RelativeMomentum: laboratorio (campione insufficiente fuori campione) (checks: {"oos_beats_reference": false, "oos_trades_ge_30": false, "insample_not_deeply_negative": false, "sensitivity_holds": true}); reason: non dichiarata
- TrendContext: laboratorio (campione insufficiente fuori campione) (checks: {"oos_beats_reference": false, "oos_trades_ge_30": false, "insample_not_deeply_negative": false, "sensitivity_holds": false}); reason: non dichiarata
- VolNormTrend: laboratorio (campione insufficiente fuori campione) (checks: {"oos_beats_reference": false, "oos_trades_ge_30": false, "insample_not_deeply_negative": true, "sensitivity_holds": false}); reason: Same risk per trade: a smaller stake in high volatility keeps the loss per trade near constant.
- MeanRevRange: laboratorio (campione insufficiente fuori campione) (checks: {"oos_beats_reference": false, "oos_trades_ge_30": false, "insample_not_deeply_negative": true, "sensitivity_holds": false}); reason: In a flat market price tends to come back to its average; a tight stop and short hold limit the damage when a trend starts.
- BreakoutVol2: laboratorio (campione insufficiente fuori campione) (checks: {"oos_beats_reference": false, "oos_trades_ge_30": false, "insample_not_deeply_negative": false, "sensitivity_holds": false}); reason: A breakout backed by volume on two candles is less likely to be a one-candle spike.
- CashStrong: laboratorio (campione insufficiente fuori campione) (checks: {"oos_beats_reference": false, "oos_trades_ge_30": false, "insample_not_deeply_negative": true, "sensitivity_holds": false}); reason: Stay in cash unless trend, breakout, strength and volume all agree: fewer, higher-quality entries.
