# Block 41: one portfolio, five symbols (paper)

Rules declared before the run in reports/block41_declaration.json: risk 1.0% per trade, max 1 open per symbol, max 3 open in total, correlated symbols (>= 0.6) count as one position, no new entry while drawdown >= 10.0%.

## Portfolio walk-forward

- candidates before rules: 484
- accepted trades: 225 (wins 138, losses 87)
- win rate: 61.33% su 225
- expectancy: 0.1283% of equity per trade (risk units)
- total return: 31.56%
- max drawdown: 11.46%
- rejected by rule: {'correlated_open': 31, 'max_open_total': 13, 'drawdown_stop': 215}
- accepted by symbol: {'BTC/USD': 85, 'XAU/USD': 40, 'EUR/USD': 30, 'GLD': 15, 'QQQ': 55}

## True correlations (full period, daily returns, descriptive)

| | BTC/USD | XAU/USD | QQQ | EUR/USD | GLD |
|---|---|---|---|---|---|
| BTC/USD | 1.0 | 0.0978 | 0.2542 | 0.0272 | 0.1148 |
| XAU/USD | 0.0978 | 1.0 | 0.0808 | 0.2113 | 0.9007 |
| QQQ | 0.2542 | 0.0808 | 1.0 | 0.0243 | 0.1044 |
| EUR/USD | 0.0272 | 0.2113 | 0.0243 | 1.0 | 0.1998 |
| GLD | 0.1148 | 0.9007 | 0.1044 | 0.1998 | 1.0 |
Grouped pairs (>= 0.6): [['XAU/USD', 'GLD']]

## 50/50 SPY+TLT benchmark (same verification window, monthly rebalance)

- period: 2016-12-28 .. 2026-12-14 (2504 common days)
- 100 euro -> 156.48 euro (return 56.48%)
- max drawdown: 29.78%

## Euro table (portfolio, 100 euro, 100 trades, 1% risk)

- left after 100 trades: 118.61 euro (sequence repeated; measured trades 225)
- se va male (worst measured drawdown 11.46%): 88.54 euro

Paper study on real candles. Portfolio trades are the Block 40 walk-forward verification trades, filtered by the rules declared before this run. Every percentage carries its trade count.