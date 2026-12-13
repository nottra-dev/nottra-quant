# Block 26 — strategy lab (paper trading, no promises)

Generated: 2026-12-13T09:13:41Z. Engine: monthly rebalance, cost 0.15%/side (stress 0.30%/side), same cached closes for every strategy.
Out-of-sample: 2023-05-07 -> 2026-12-12. Prior proof: 2019-01-01 -> 2023-05-06.
All numbers below come from `nottra-quant lab`; nothing is typed by hand.
Strategies tried: 28. Admitted: 9. Discarded: 19.
Reference (risk_parity_ma200) out-of-sample Sharpe: 0.8915.
Gate (reports/block26-gate.md, written before the first run): (a) beats the reference Sharpe out-of-sample, (b) still positive at 0.30%/side, (c) prior window not below -30%.

| # | Strategy | ESITO | Sharpe (OOS) | Rendimento % (OOS) | Max DD % (OOS) | Turnover (OOS) | Rendimento % a 0,30%/lato | Rendimento % (prova) | Sharpe (prova) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | SP500 compra e tieni (`sp500_buy_hold`) | ammessa | 1.2066 | 69.054 | -8.6111 | 1.0 | 69.054 | 54.191 | 0.6361 |
| 2 | Minima varianza (metà più calma) (`min_variance`) | ammessa | 1.1869 | 82.1409 | -21.4022 | 6.6625 | 80.5994 | 105.0786 | 1.1329 |
| 3 | Trend MA50, peso uguale (`trend_ma50_eq`) | ammessa | 1.0633 | 194.8951 | -29.9421 | 43.198 | 176.7589 | 244.0668 | 0.8895 |
| 4 | Breakout 55 giorni (`breakout_55d`) | ammessa | 1.0166 | 203.6949 | -16.7327 | 48.6884 | 182.2154 | 51.4834 | 0.4497 |
| 5 | Volatilità target 15% (`vol_target_15`) | ammessa | 1.0008 | 43.9532 | -11.2765 | 17.7033 | 40.293 | 61.0695 | 1.0133 |
| 6 | Volatilità target 25% (`vol_target_25`) | ammessa | 0.9396 | 68.2639 | -18.2878 | 22.3053 | 62.9448 | 108.5259 | 1.0294 |
| 7 | Volatilità inversa (`inv_vol`) | ammessa | 0.9268 | 106.8297 | -27.7632 | 5.7515 | 105.3603 | 169.9591 | 0.9821 |
| 8 | Risk parity MA200, cap 40% (`risk_parity_cap40`) | ammessa | 0.9176 | 78.7042 | -24.0721 | 20.8511 | 73.4516 | 136.0397 | 0.8675 |
| 9 | Breakout 20 giorni (`breakout_20d`) | ammessa | 0.8917 | 190.0939 | -22.4057 | 56.165 | 166.5573 | 123.6397 | 0.5269 |
| 10 | Risk parity MA200 (current) (`risk_parity_ma200`) | scartata | 0.8915 | 69.9059 | -20.9117 | 20.2481 | 65.0614 | 153.1052 | 1.0278 |
| 11 | Momentum 3 mesi, top 3 (`momentum_3m_top3`) | scartata | 0.8618 | 183.1615 | -38.311 | 38.6552 | 167.5703 | 139.6174 | 0.643 |
| 12 | Peso uguale (buy & hold) (`equal_weight`) | scartata | 0.8204 | 159.3859 | -36.9277 | 5.3509 | 157.6981 | 324.7817 | 1.0328 |
| 13 | Filtro regime SP500 (`regime_sp500`) | scartata | 0.7421 | 57.1279 | -24.2999 | 27.0645 | 51.0851 | 154.379 | 1.0448 |
| 14 | Trend MA200, peso uguale (`trend_ma200_eq`) | scartata | 0.6842 | 84.79 | -32.1594 | 22.9378 | 78.7968 | 230.9743 | 0.9316 |
| 15 | Trend MA100, peso uguale (`trend_ma100_eq`) | scartata | 0.6798 | 95.249 | -39.1865 | 32.0888 | 86.3316 | 196.7994 | 0.8947 |
| 16 | MA50 sopra MA200 (`fast_slow_50_200`) | scartata | 0.6311 | 104.1655 | -46.0161 | 19.3128 | 98.6252 | 258.8473 | 0.9577 |
| 17 | Momentum 12 mesi, top 3 (`momentum_12m_top3`) | scartata | 0.6293 | 94.7246 | -47.5447 | 19.8804 | 89.2772 | 231.7727 | 0.873 |
| 18 | Dual momentum 12 mesi (`dual_momentum`) | scartata | 0.6136 | 89.9508 | -48.8307 | 19.8391 | 84.6485 | 183.7706 | 0.7679 |
| 19 | Stop di portafoglio (`portfolio_stop`) | scartata | 0.593 | 65.7488 | -32.1158 | 26.3343 | 59.5553 | 238.3805 | 0.9649 |
| 20 | Momentum 12 mesi, solo positivi (`momentum_12m_positive`) | scartata | 0.556 | 56.3971 | -37.6314 | 14.3026 | 53.3036 | 91.4 | 0.6199 |
| 21 | BTC compra e tieni (`btc_buy_hold`) | scartata | 0.5439 | 74.9977 | -58.8465 | 1.0 | 74.9977 | 757.3103 | 1.0283 |
| 22 | Trend MA200 + pendenza (`trend_slope`) | scartata | 0.4427 | 38.2685 | -35.4342 | 23.5198 | 33.6666 | 199.2031 | 0.8693 |
| 23 | Momentum 6 mesi, top 3 (`momentum_6m_top3`) | scartata | 0.3162 | 16.02 | -51.8736 | 30.6169 | 10.9677 | 233.2365 | 0.8179 |
| 24 | Crypto contro azioni (6 mesi) (`crypto_vs_equity`) | scartata | 0.2919 | 10.4975 | -64.1192 | 37.1051 | 4.6493 | 368.1853 | 0.7896 |
| 25 | Ritorno alla media RSI (`rsi_oversold`) | scartata | -0.1247 | -24.1646 | -52.1695 | 52.4817 | -29.8233 | 604.3493 | 0.8136 |
| 26 | Ritorno alla media (bande) (`band_meanrev`) | scartata | -0.5713 | -35.0754 | -49.0387 | 35.5 | -38.4568 | -3.6122 | 0.0854 |
| 27 | Rotazione ETF (6 mesi) (`sector_rotation`) | scartata | -2.9386 | -3.3943 | -3.2492 | 24.0 | -6.6795 | -4.8347 | -3.0144 |
| 28 | Solo cassa (`cash`) | scartata | n.d. | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | n.d. |

## Discarded — reasons

- **Risk parity MA200 (current)** (`risk_parity_ma200`): reference itself: it is the live baseline, not a candidate
- **Momentum 3 mesi, top 3** (`momentum_3m_top3`): Sharpe fuori campione 0.8618 non batte il riferimento 0.8915
- **Peso uguale (buy & hold)** (`equal_weight`): Sharpe fuori campione 0.8204 non batte il riferimento 0.8915
- **Filtro regime SP500** (`regime_sp500`): Sharpe fuori campione 0.7421 non batte il riferimento 0.8915
- **Trend MA200, peso uguale** (`trend_ma200_eq`): Sharpe fuori campione 0.6842 non batte il riferimento 0.8915
- **Trend MA100, peso uguale** (`trend_ma100_eq`): Sharpe fuori campione 0.6798 non batte il riferimento 0.8915
- **MA50 sopra MA200** (`fast_slow_50_200`): Sharpe fuori campione 0.6311 non batte il riferimento 0.8915
- **Momentum 12 mesi, top 3** (`momentum_12m_top3`): Sharpe fuori campione 0.6293 non batte il riferimento 0.8915
- **Dual momentum 12 mesi** (`dual_momentum`): Sharpe fuori campione 0.6136 non batte il riferimento 0.8915
- **Stop di portafoglio** (`portfolio_stop`): Sharpe fuori campione 0.593 non batte il riferimento 0.8915
- **Momentum 12 mesi, solo positivi** (`momentum_12m_positive`): Sharpe fuori campione 0.556 non batte il riferimento 0.8915
- **BTC compra e tieni** (`btc_buy_hold`): Sharpe fuori campione 0.5439 non batte il riferimento 0.8915
- **Trend MA200 + pendenza** (`trend_slope`): Sharpe fuori campione 0.4427 non batte il riferimento 0.8915
- **Momentum 6 mesi, top 3** (`momentum_6m_top3`): Sharpe fuori campione 0.3162 non batte il riferimento 0.8915
- **Crypto contro azioni (6 mesi)** (`crypto_vs_equity`): Sharpe fuori campione 0.2919 non batte il riferimento 0.8915
- **Ritorno alla media RSI** (`rsi_oversold`): Sharpe fuori campione -0.1247 non batte il riferimento 0.8915; a costi 0,30%/lato rende -29.8233% (serve > 0)
- **Ritorno alla media (bande)** (`band_meanrev`): Sharpe fuori campione -0.5713 non batte il riferimento 0.8915; a costi 0,30%/lato rende -38.4568% (serve > 0)
- **Rotazione ETF (6 mesi)** (`sector_rotation`): Sharpe fuori campione -2.9386 non batte il riferimento 0.8915; a costi 0,30%/lato rende -6.6795% (serve > 0)
- **Solo cassa** (`cash`): Sharpe fuori campione None non batte il riferimento 0.8915; a costi 0,30%/lato rende 0.0% (serve > 0)

## Admitted

- **SP500 compra e tieni** (`sp500_buy_hold`): 100% SP500 always. The slow reference.
- **Minima varianza (metà più calma)** (`min_variance`): Hold the calmer half of the universe, inverse-volatility weights.
- **Trend MA50, peso uguale** (`trend_ma50_eq`): Same trend rule with a fast 50-day average.
- **Breakout 55 giorni** (`breakout_55d`): Hold only assets at a new 55-day high, equal weight.
- **Volatilità target 15%** (`vol_target_15`): Risk parity MA200 scaled down toward 15% annual volatility (never leveraged).
- **Volatilità target 25%** (`vol_target_25`): Risk parity MA200 scaled down toward 25% annual volatility (never leveraged).
- **Volatilità inversa** (`inv_vol`): No trend filter: weight inverse to recent volatility on all assets.
- **Risk parity MA200, cap 40%** (`risk_parity_cap40`): Risk parity MA200 with each asset capped at 40% of the portfolio.
- **Breakout 20 giorni** (`breakout_20d`): Hold only assets at a new 20-day high, equal weight.

## Catalog (plain words)

- `sp500_buy_hold` — SP500 compra e tieni: 100% SP500 always. The slow reference. Params: none.
- `min_variance` — Minima varianza (metà più calma): Hold the calmer half of the universe, inverse-volatility weights. Params: none.
- `trend_ma50_eq` — Trend MA50, peso uguale: Same trend rule with a fast 50-day average. Params: {'ma_days': 50}.
- `breakout_55d` — Breakout 55 giorni: Hold only assets at a new 55-day high, equal weight. Params: {'days': 55}.
- `vol_target_15` — Volatilità target 15%: Risk parity MA200 scaled down toward 15% annual volatility (never leveraged). Params: {'vol_target': 0.15}.
- `vol_target_25` — Volatilità target 25%: Risk parity MA200 scaled down toward 25% annual volatility (never leveraged). Params: {'vol_target': 0.25}.
- `inv_vol` — Volatilità inversa: No trend filter: weight inverse to recent volatility on all assets. Params: none.
- `risk_parity_cap40` — Risk parity MA200, cap 40%: Risk parity MA200 with each asset capped at 40% of the portfolio. Params: {'cap': 0.4}.
- `breakout_20d` — Breakout 20 giorni: Hold only assets at a new 20-day high, equal weight. Params: {'days': 20}.
- `risk_parity_ma200` — Risk parity MA200 (current): Trend MA200 filter, weight inverse to each asset volatility. The live reference the gate uses. Params: {'ma_days': 200}.
- `momentum_3m_top3` — Momentum 3 mesi, top 3: Top 3 assets by 3-month return, equal weight. Params: {'months': 3, 'topn': 3}.
- `equal_weight` — Peso uguale (buy & hold): Equal weight on every asset with at least a year of history, no filter. Params: none.
- `regime_sp500` — Filtro regime SP500: Risk parity capped only while SP500 is above its 200-day average, else cash. Params: {'ma_days': 200}.
- `trend_ma200_eq` — Trend MA200, peso uguale: Hold only assets above their 200-day average, equal weight, else cash. Params: {'ma_days': 200}.
- `trend_ma100_eq` — Trend MA100, peso uguale: Same trend rule with a faster 100-day average. Params: {'ma_days': 100}.
- `fast_slow_50_200` — MA50 sopra MA200: Hold only when the 50-day average is above the 200-day average, equal weight. Params: {'fast': 50, 'slow': 200}.
- `momentum_12m_top3` — Momentum 12 mesi, top 3: Top 3 assets by 12-month return, equal weight. Params: {'months': 12, 'topn': 3}.
- `dual_momentum` — Dual momentum 12 mesi: Top 3 by 12-month relative momentum, kept only if that return is positive. Params: {'months': 12, 'topn': 3}.
- `portfolio_stop` — Stop di portafoglio: Trend MA200 equal weight, halved when BTC is over 20% below its 60-day high. Params: {'stop_dd': -0.2}.
- `momentum_12m_positive` — Momentum 12 mesi, solo positivi: All assets with positive 12-month return, equal weight, else cash. Params: {'months': 12}.
- `btc_buy_hold` — BTC compra e tieni: 100% BTC always. The concentrated reference. Params: none.
- `trend_slope` — Trend MA200 + pendenza: Hold only above MA200 AND the average is rising vs 21 days ago. Params: {'ma_days': 200}.
- `momentum_6m_top3` — Momentum 6 mesi, top 3: Top 3 assets by 6-month return, equal weight. Params: {'months': 6, 'topn': 3}.
- `crypto_vs_equity` — Crypto contro azioni (6 mesi): Whole sleeve (crypto or equities) with the stronger 6-month momentum, trend-filtered. Params: {'months': 6}.
- `rsi_oversold` — Ritorno alla media RSI: Hold only oversold assets (RSI14 below 35): buy the dip. Params: {'period': 14, 'threshold': 35}.
- `band_meanrev` — Ritorno alla media (bande): Hold only assets more than 2 standard deviations below their 20-day mean. Params: {'window': 20, 'sd': 2.0}.
- `sector_rotation` — Rotazione ETF (6 mesi): Top 2 of QQQ/SPY/IWM/GLD/TLT/EFA by 6-month return, positive only. Params: {'months': 6, 'topn': 2}.
- `cash` — Solo cassa: 100% cash, zero posizioni. The do-nothing reference: return 0, drawdown 0. Params: none.

Paper trading only. Past measured windows are not a promise of future returns.
