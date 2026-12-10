# Nottra Quant: out-of-sample report

Generated 2026-12-10T18:53:01.228584+00:00. Every number below comes from trades Freqtrade closed
inside a test window. Parameters were selected on the training window only.

## Setup

- Engine: Freqtrade pinned in requirements.txt
- Timeframe: 1h. Pairs: BTC/USDT, ETH/USDT.
- Fee: 0.10% per side. Slippage: 0.05% per side. The engine charges the sum, 0.15% per side.
- Start balance: 10000 USDT. Stake: 20% of equity, one position at a time.
- Stop loss 5% and take profit 10%. No leverage.
- Daily loss stop 3%, weekly loss stop 7%.

## Out-of-sample results

| Strategy | Trades | Return | Profit factor | Sharpe | Sortino | Max drawdown | Win rate | Expectancy | Exposure |
|---|---|---|---|---|---|---|---|---|---|
| Trend following + volatility filter | 156 | -11.15% | 0.81 | -0.76 | -1.13 | 14.86% | 47.4% | -7.15 | 45.8% |
| Mean reversion + regime filter | 8 | -2.78% | 0.08 | -1.24 | -1.25 | 3.01% | 37.5% | -34.74 | 0.7% |
| Buy & hold (baseline) | 4 | 10.21% | 2.05 | 0.53 | 0.95 | 8.07% | 75.0% | 255.17 | 100.0% |
| Buy & hold (BTC/USDT, net fees) | 1 | 33.85% | n/a | n/a | n/a | n/a | n/a | n/a | 100% |

Buy & hold over the same stitched test period, net of fees: **33.85%**.
The strategy return is the stitched out-of-sample result, not an annualised
number and not a promise. A negative row means the strategy lost money after
costs in this sample.

![Equity and drawdown](equity.png)

## Folds

| Strategy | Fold | Test window | Selected on train | Trades | Return | Profit factor | Max drawdown |
|---|---|---|---|---|---|---|---|
| Trend following + volatility filter | fold 1 | 2024-02-26 to 2024-08-24 | ema_fast=50, ema_slow=100 | 40 | -0.98% | 0.94 | 5.79% |
| Trend following + volatility filter | fold 2 | 2024-08-24 to 2025-02-20 | ema_fast=50, ema_slow=100 | 39 | -1.79% | 0.89 | 6.08% |
| Trend following + volatility filter | fold 3 | 2025-02-20 to 2025-08-19 | ema_fast=20, ema_slow=200 | 47 | -3.34% | 0.81 | 8.75% |
| Trend following + volatility filter | fold 4 | 2025-08-19 to 2026-02-15 | ema_fast=50, ema_slow=100 | 30 | -5.49% | 0.54 | 6.52% |
| Mean reversion + regime filter | fold 1 | 2024-02-26 to 2024-08-24 | rsi_buy=25, adx_max=20 | 0 | 0.00% | n/a | 0.00% |
| Mean reversion + regime filter | fold 2 | 2024-08-24 to 2025-02-20 | rsi_buy=30, adx_max=25 | 6 | -3.01% | 0.00 | 3.01% |
| Mean reversion + regime filter | fold 3 | 2025-02-20 to 2025-08-19 | rsi_buy=30, adx_max=25 | 2 | 0.24% | n/a | 0.00% |
| Mean reversion + regime filter | fold 4 | 2025-08-19 to 2026-02-15 | rsi_buy=25, adx_max=20 | 0 | 0.00% | n/a | 0.00% |
| Buy & hold (baseline) | fold 1 | 2024-02-26 to 2024-08-24 | none | 1 | 4.73% | n/a | 0.00% |
| Buy & hold (baseline) | fold 2 | 2024-08-24 to 2025-02-20 | none | 1 | 10.14% | n/a | 0.00% |
| Buy & hold (baseline) | fold 3 | 2025-02-20 to 2025-08-19 | none | 1 | 3.93% | n/a | 0.00% |
| Buy & hold (baseline) | fold 4 | 2025-08-19 to 2026-02-15 | none | 1 | -8.07% | 0.00 | 8.07% |

Buy & hold by fold: 23.51%, 50.57%, 20.05%, -40.05%.

## Trades

Full list: `trades.csv`. Each row has entry, exit, exit reason and result.
The HTML version shows the same table on the page.

## Data integrity

Audited 3 cache files. All checks passed: yes. Details: data_integrity.json.

## Limits

- Out-of-sample means out of the parameter search. The fold boundaries were
  chosen by us, and the three strategies were written after looking at crypto
  markets. Both are sources of bias that no test can remove.
- Coinbase public candles are used for one venue. Another venue, pair or period
  can give a different result.
- The fee is 0.1% per side. Coinbase Advanced taker fees are higher at low
  volume, so real costs can be larger than the model.
- Slippage is a fixed 0.05%. Real slippage moves with size and volatility.
- Stop loss fills are modelled at the stop price. A gap can fill worse.
- Paper trading uses the same engine and costs, but it is not a live order and
  it does not model exchange outages or partial fills.
- No result here is investment advice. The system measures; it does not predict.
