# Block 6 filters measured on the walk-forward folds

- generated: 2026-12-12T11:18:15.241861+00:00
- fees per side: 0.0015 (commission + slippage, same as the lab)
- sentiment proxy: day score = Fear & Greed component (value-50)/50 from alternative.me daily history; stake x0.5 when score <= -0.5 (Fear & Greed <= 25). The live rule adds the RSS news component on top.
- event rule: max drawdown <= -30.0% or 30d-after volatility >= 4.0%/day; exposure x0.5 for 30 days after an extreme event

| Strategy | Variant | Trades | Net return | Max drawdown | Profit factor |
|---|---|---|---|---|---|
| TrendH1 | base | 279 | -27.57% | 28.48% | 0.74 |
| TrendH1 | regime_filter | 88 | -5.52% | 7.28% | 0.83 |
| TrendH1 | event_exposure | 279 | -27.57% | 28.48% | 0.74 |
| TrendH1 | sentiment_stake | 279 | -24.19% | 24.72% | 0.75 |
| TrendH1 | regime_and_stakes | 88 | -6.22% | 6.57% | 0.80 |
| TrendH4 | base | 67 | +1.02% | 8.57% | 1.02 |
| TrendH4 | regime_filter | 33 | +7.49% | 3.97% | 1.42 |
| TrendH4 | event_exposure | 67 | +1.02% | 8.57% | 1.02 |
| TrendH4 | sentiment_stake | 67 | +1.02% | 8.57% | 1.02 |
| TrendH4 | regime_and_stakes | 33 | +7.49% | 3.97% | 1.42 |
| TrendD1 | base | 33 | -4.98% | 11.67% | 0.80 |
| TrendD1 | regime_filter | 0 | +0.00% | 0.00% | non disponibile |
| TrendD1 | event_exposure | 33 | -4.98% | 11.67% | 0.80 |
| TrendD1 | sentiment_stake | 33 | -4.98% | 11.67% | 0.80 |
| TrendD1 | regime_and_stakes | 0 | +0.00% | 0.00% | non disponibile |
| MeanRevTime | base | 81 | +0.95% | 4.06% | 1.10 |
| MeanRevTime | regime_filter | 49 | -1.13% | 2.72% | 0.81 |
| MeanRevTime | event_exposure | 81 | +0.95% | 4.06% | 1.10 |
| MeanRevTime | sentiment_stake | 81 | +0.95% | 4.06% | 1.10 |
| MeanRevTime | regime_and_stakes | 49 | -1.13% | 2.72% | 0.81 |
| BreakoutVol | base | 269 | -17.44% | 19.07% | 0.77 |
| BreakoutVol | regime_filter | 134 | -5.54% | 7.72% | 0.83 |
| BreakoutVol | event_exposure | 269 | -17.44% | 19.07% | 0.77 |
| BreakoutVol | sentiment_stake | 269 | -15.24% | 16.29% | 0.79 |
| BreakoutVol | regime_and_stakes | 134 | -3.87% | 7.96% | 0.87 |
| RelativeMomentum | base | 159 | -14.24% | 17.08% | 0.81 |
| RelativeMomentum | regime_filter | 101 | -5.79% | 13.02% | 0.87 |
| RelativeMomentum | event_exposure | 159 | -14.24% | 17.08% | 0.81 |
| RelativeMomentum | sentiment_stake | 159 | -12.89% | 16.28% | 0.82 |
| RelativeMomentum | regime_and_stakes | 101 | -5.97% | 13.02% | 0.86 |
| TrendContext | base | 170 | -8.42% | 17.42% | 0.89 |
| TrendContext | regime_filter | 67 | +1.61% | 8.04% | 1.05 |
| TrendContext | event_exposure | 170 | -8.42% | 17.42% | 0.89 |
| TrendContext | sentiment_stake | 170 | -7.43% | 17.38% | 0.90 |
| TrendContext | regime_and_stakes | 67 | +2.45% | 6.57% | 1.09 |

## Verdicts

- TrendH1: base -27.57% (279 trades, dd 28.48%) | regime_filter -5.52% (88 trades, dd 7.28%, delta +22.05pp) | event_exposure -27.57% (279 trades, dd 28.48%, delta +0.00pp) | sentiment_stake -24.19% (279 trades, dd 24.72%, delta +3.37pp) | regime_and_stakes -6.22% (88 trades, dd 6.57%, delta +21.35pp)
- TrendH4: base +1.02% (67 trades, dd 8.57%) | regime_filter +7.49% (33 trades, dd 3.97%, delta +6.48pp) | event_exposure +1.02% (67 trades, dd 8.57%, delta +0.00pp) | sentiment_stake +1.02% (67 trades, dd 8.57%, delta +0.00pp) | regime_and_stakes +7.49% (33 trades, dd 3.97%, delta +6.48pp)
- TrendD1: base -4.98% (33 trades, dd 11.67%) | regime_filter +0.00% (0 trades, dd 0.00%, delta +4.98pp) | event_exposure -4.98% (33 trades, dd 11.67%, delta +0.00pp) | sentiment_stake -4.98% (33 trades, dd 11.67%, delta +0.00pp) | regime_and_stakes +0.00% (0 trades, dd 0.00%, delta +4.98pp)
- MeanRevTime: base +0.95% (81 trades, dd 4.06%) | regime_filter -1.13% (49 trades, dd 2.72%, delta -2.07pp) | event_exposure +0.95% (81 trades, dd 4.06%, delta +0.00pp) | sentiment_stake +0.95% (81 trades, dd 4.06%, delta +0.00pp) | regime_and_stakes -1.13% (49 trades, dd 2.72%, delta -2.07pp)
- BreakoutVol: base -17.44% (269 trades, dd 19.07%) | regime_filter -5.54% (134 trades, dd 7.72%, delta +11.90pp) | event_exposure -17.44% (269 trades, dd 19.07%, delta +0.00pp) | sentiment_stake -15.24% (269 trades, dd 16.29%, delta +2.20pp) | regime_and_stakes -3.87% (134 trades, dd 7.96%, delta +13.58pp)
- RelativeMomentum: base -14.24% (159 trades, dd 17.08%) | regime_filter -5.79% (101 trades, dd 13.02%, delta +8.45pp) | event_exposure -14.24% (159 trades, dd 17.08%, delta +0.00pp) | sentiment_stake -12.89% (159 trades, dd 16.28%, delta +1.35pp) | regime_and_stakes -5.97% (101 trades, dd 13.02%, delta +8.27pp)
- TrendContext: base -8.42% (170 trades, dd 17.42%) | regime_filter +1.61% (67 trades, dd 8.04%, delta +10.03pp) | event_exposure -8.42% (170 trades, dd 17.42%, delta +0.00pp) | sentiment_stake -7.43% (170 trades, dd 17.38%, delta +0.98pp) | regime_and_stakes +2.45% (67 trades, dd 6.57%, delta +10.87pp)

A filter is switched on by default only when its variant beats the base variant on these folds. Otherwise it stays declared and off.
