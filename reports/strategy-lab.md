# Strategy lab: every rule against buy and hold, after costs

No return promise. Every number below comes from the test windows only; parameters were chosen on the earlier training windows.

- generated: 2026-12-11T18:33:31.402912+00:00
- costs per side: commission 0.001 + slippage 0.0005 = 0.0015 charged by the engine
- stake: 20% of equity, one position at a time
- start balance: 10000.0

| Strategy | Trades | Total return | Avg per trade (USDT) | Profit factor | Max drawdown | Win rate | Avg time in position (h) | Exposure | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| Trend following, short (1h, EMA 20/100) | 279 | -27.57% | -9.88 | 0.74 | +28.48% | 27.6% | 52.1 | 51.1% | does not beat buy and hold after costs (-27.57% vs +5.99%); max drawdown 28.48%; collapses with doubled costs (-44.29%) |
| Trend following, medium (4h, EMA 20/100) | 67 | +1.02% | 1.52 | 1.02 | +8.57% | 34.3% | 158.9 | 40.9% | does not beat buy and hold after costs (+1.02% vs +5.99%); max drawdown 8.57%; holds up with doubled costs (-3.01%) |
| Trend following, long (1d, EMA 20/100) | 33 | -4.98% | -15.08 | 0.80 | +11.67% | 30.3% | 92.4 | 13.5% | does not beat buy and hold after costs (-4.98% vs +5.99%); max drawdown 11.67%; holds up with doubled costs (-6.95%) |
| Mean reversion 1h (Bollinger bands, max time in position) | 81 | +0.95% | 1.17 | 1.10 | +4.06% | 59.3% | 14.4 | 5.8% | does not beat buy and hold after costs (+0.95% vs +5.99%); max drawdown 4.06%; holds up with doubled costs (-3.92%) |
| Volatility breakout 1h (highest high of the last N candles) | 269 | -17.44% | -6.48 | 0.77 | +19.07% | 30.1% | 31.6 | 35.2% | does not beat buy and hold after costs (-17.44% vs +5.99%); max drawdown 19.07%; collapses with doubled costs (-33.58%) |
| Relative momentum BTC vs ETH (hold the stronger, switch only past the gap) | 159 | -14.24% | -8.96 | 0.81 | +17.08% | 40.3% | 68.9 | 63.4% | does not beat buy and hold after costs (-14.24% vs +5.99%); max drawdown 17.08%; collapses with doubled costs (-23.77%) |
| Best trend rule + context veto (Fear & Greed and funding, entry veto only) | 170 | -8.42% | -4.95 | 0.89 | +17.42% | 30.6% | 88.3 | 51.4% | does not beat buy and hold after costs (-8.42% vs +5.99%); max drawdown 17.42%; collapses with doubled costs (-18.62%) |
| Buy and hold (reference, 20% stake like every row) | 8 | +5.99% | 74.85 | 1.22 | +18.41% | 50.0% | 4319.0 | 100.0% | reference row: here is what the market did, fees paid on entry |

**Best total return (sample shown): Trend following, medium (4h, EMA 20/100) — 67 trades, +1.02% after costs.**
**Best return per unit of drawdown (sample shown): Mean reversion 1h (Bollinger bands, max time in position) — 81 trades, +0.95% with max drawdown +4.06%.**

## Robustness: what happens when the costs double or the entry slips

| Strategy | Base return | Fee + slippage doubled | Entry one candle later |
|---|---|---|---|
| Trend following, short (1h, EMA 20/100) | -27.57% | -44.29% | -25.46% |
| Trend following, medium (4h, EMA 20/100) | +1.02% | -3.01% | -1.98% |
| Trend following, long (1d, EMA 20/100) | -4.98% | -6.95% | -13.92% |
| Mean reversion 1h (Bollinger bands, max time in position) | +0.95% | -3.92% | +1.11% |
| Volatility breakout 1h (highest high of the last N candles) | -17.44% | -33.58% | -15.85% |
| Relative momentum BTC vs ETH (hold the stronger, switch only past the gap) | -14.24% | -23.77% | -7.98% |
| Best trend rule + context veto (Fear & Greed and funding, entry veto only) | -8.42% | -18.62% | -8.26% |
| Buy and hold (reference, 20% stake like every row) | +5.99% | +5.44% | +0.00% |

## Per fold (test windows only)

### Trend following, short (1h, EMA 20/100)

| Fold | Test window | Trades | Return | Drawdown |
|---|---|---|---|---|
| 0 | 2024-02-26 to 2024-08-24 | 41 | -13.06% | +13.67% |
| 1 | 2024-08-24 to 2025-02-20 | 64 | +1.49% | +12.89% |
| 2 | 2025-02-20 to 2025-08-19 | 90 | +1.87% | +10.67% |
| 3 | 2025-08-19 to 2026-02-15 | 84 | -19.42% | +19.42% |

### Trend following, medium (4h, EMA 20/100)

| Fold | Test window | Trades | Return | Drawdown |
|---|---|---|---|---|
| 0 | 2024-02-26 to 2024-08-24 | 8 | -7.71% | +7.71% |
| 1 | 2024-08-24 to 2025-02-20 | 27 | +9.12% | +4.05% |
| 2 | 2025-02-20 to 2025-08-19 | 27 | +5.27% | +7.99% |
| 3 | 2025-08-19 to 2026-02-15 | 5 | -4.71% | +4.71% |

### Trend following, long (1d, EMA 20/100)

| Fold | Test window | Trades | Return | Drawdown |
|---|---|---|---|---|
| 0 | 2024-02-26 to 2024-08-24 | 6 | -6.35% | +6.35% |
| 1 | 2024-08-24 to 2025-02-20 | 16 | -5.29% | +7.03% |
| 2 | 2025-02-20 to 2025-08-19 | 11 | +7.14% | +2.53% |
| 3 | 2025-08-19 to 2026-02-15 | 0 | +0.00% | +0.00% |

### Mean reversion 1h (Bollinger bands, max time in position)

| Fold | Test window | Trades | Return | Drawdown |
|---|---|---|---|---|
| 0 | 2024-02-26 to 2024-08-24 | 17 | +2.96% | +0.40% |
| 1 | 2024-08-24 to 2025-02-20 | 25 | -2.13% | +3.67% |
| 2 | 2025-02-20 to 2025-08-19 | 24 | +0.87% | +0.64% |
| 3 | 2025-08-19 to 2026-02-15 | 15 | -0.68% | +0.99% |

### Volatility breakout 1h (highest high of the last N candles)

| Fold | Test window | Trades | Return | Drawdown |
|---|---|---|---|---|
| 0 | 2024-02-26 to 2024-08-24 | 52 | -7.71% | +7.71% |
| 1 | 2024-08-24 to 2025-02-20 | 56 | +0.29% | +8.09% |
| 2 | 2025-02-20 to 2025-08-19 | 95 | +3.19% | +7.12% |
| 3 | 2025-08-19 to 2026-02-15 | 66 | -13.56% | +14.71% |

### Relative momentum BTC vs ETH (hold the stronger, switch only past the gap)

| Fold | Test window | Trades | Return | Drawdown |
|---|---|---|---|---|
| 0 | 2024-02-26 to 2024-08-24 | 18 | -9.50% | +9.50% |
| 1 | 2024-08-24 to 2025-02-20 | 64 | -4.63% | +12.36% |
| 2 | 2025-02-20 to 2025-08-19 | 47 | +10.60% | +6.91% |
| 3 | 2025-08-19 to 2026-02-15 | 30 | -10.16% | +10.16% |

### Best trend rule + context veto (Fear & Greed and funding, entry veto only)

| Fold | Test window | Trades | Return | Drawdown |
|---|---|---|---|---|
| 0 | 2024-02-26 to 2024-08-24 | 41 | -13.06% | +13.67% |
| 1 | 2024-08-24 to 2025-02-20 | 64 | +1.49% | +12.89% |
| 2 | 2025-02-20 to 2025-08-19 | 34 | +11.34% | +5.56% |
| 3 | 2025-08-19 to 2026-02-15 | 31 | -6.77% | +10.39% |

### Buy and hold (reference, 20% stake like every row)

| Fold | Test window | Trades | Return | Drawdown |
|---|---|---|---|---|
| 0 | 2024-02-26 to 2024-08-24 | 2 | +2.37% | +2.21% |
| 1 | 2024-08-24 to 2025-02-20 | 2 | +9.70% | +0.36% |
| 2 | 2025-02-20 to 2025-08-19 | 2 | +15.67% | +0.00% |
| 3 | 2025-08-19 to 2026-02-15 | 2 | -18.41% | +18.41% |

Stress verdict: a strategy whose doubled-cost return falls by more than 5 points is marked as collapsed in its verdict line above. The entry-delay column shifts every fill by one candle; a rule that lives on the exact candle shows it here.
