# Block 11: robustness of frozen risk parity

- generated: 2026-12-12T12:47:01.844140+00:00
- window: 2019-09-30 to 2026-12-12
- frozen configuration: MA200, risk parity, no parameter chosen after seeing results.

| Trial | Sharpe | Max drawdown | Net return | Positive |
|---|---|---|---|---|
| cost_0.05pct | 0.95 | -27.72% | +282.16% | True |
| cost_0.15pct | 0.92 | -28.38% | +267.01% | True |
| cost_0.30pct | 0.88 | -29.43% | +245.39% | True |
| drop_BTC | 0.90 | -26.38% | +223.08% | True |
| drop_ETH | 0.94 | -26.39% | +230.98% | True |
| drop_SOL | 0.87 | -28.38% | +225.28% | True |
| drop_BNB | 0.93 | -28.38% | +270.13% | True |
| drop_XRP | 1.00 | -28.38% | +264.62% | True |
| drop_GOLD | 0.62 | -43.85% | +190.99% | True |
| drop_SILVER | 0.85 | -32.12% | +239.12% | True |
| drop_OIL | 0.97 | -24.94% | +307.99% | True |
| drop_SP500 | 0.89 | -38.56% | +433.33% | True |
| base_cost_0.15pct | 0.92 | -28.38% | +267.01% | True |
| start_2019 | 0.95 | -28.38% | +320.38% | True |
| start_2020 | 0.92 | -28.38% | +251.85% | True |
| start_2021 | 0.67 | -28.38% | +85.46% | True |
| delay_1month | 0.71 | -36.35% | +209.37% | True |
| cap_40pct | 0.83 | -31.87% | +258.73% | True |

- BTC same window: Sharpe 0.68, DD -73.05%, return +471.91%.
- Breaks (non-positive trials): none.
- All trials positive: True; all Sharpe positive: True.
- Cap 40% change vs base: Sharpe -0.09, DD -3.50pp, return -8.28pp.
- Declaration: a trial counts as a break only if its net return is not positive.
