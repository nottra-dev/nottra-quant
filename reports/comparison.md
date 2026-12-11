# Strategy comparison

Same folds, same costs (0.15% per side), same risk rules. Only out-of-sample
test windows count. Paper trading only: these are measurements, not promises.

## Out-of-sample summary

| Strategy | Trades | Return | Profit factor | Sharpe | Max drawdown | Win rate | Expectancy (USDT) |
|---|---|---|---|---|---|---|---|
| Trend following, fixed rules | 156 | -11.15% | 0.81 | -0.76 | 14.86% | 47.4% | -7.15 |
| Mean reversion, fixed rules | 8 | -2.78% | 0.08 | -1.24 | 3.01% | 37.5% | -34.74 |
| Buy & hold baseline | 4 | 10.21% | 2.05 | 0.53 | 8.07% | 75.0% | 255.17 |
| Trend following + regime gate | 157 | -18.33% | 0.67 | -1.54 | 20.16% | 45.9% | -11.67 |
| Trend following + reduced stake in unstable regime | 156 | -12.94% | 0.75 | -1.07 | 15.80% | 47.4% | -8.29 |
| FreqAI model | 387 | -16.85% | 0.71 | -1.56 | 20.10% | 34.6% | -4.35 |

## Regime gate: with and without

TrendVol trades always. TrendRegime stays out, and leaves a position,
when volatility, candle width or trend strength is above the limit.

| Window | TrendVol | TrendRegime |
|---|---|---|
| Fold 1 | -0.98% | -5.99% |
| Fold 2 | -1.79% | -2.84% |
| Fold 3 | -3.34% | -5.02% |
| Fold 4 | -5.49% | -5.86% |

## Regime defense: stay out, half stake, or full stake

TrendVol always uses the full stake. TrendRegimeStake keeps the same
entries but uses half the stake when the regime is unstable.
TrendRegime does not enter at all in an unstable regime.

| Window | TrendVol, full stake | TrendRegimeStake, half stake | TrendRegime, no entry |
|---|---|---|---|
| Fold 1 | -0.98% | -1.28% | -5.99% |
| Fold 2 | -1.79% | -1.97% | -2.84% |
| Fold 3 | -3.34% | -6.40% | -5.02% |
| Fold 4 | -5.49% | -3.88% | -5.86% |

## FreqAI against the fixed rules

| Window | Trend following, fixed rules | Trend following + regime gate | Buy & hold baseline | FreqAI model |
|---|---|---|---|---|
| Fold 1 | -0.98% | -5.99% | 4.73% | -5.36% |
| Fold 2 | -1.79% | -2.84% | 10.14% | -4.77% |
| Fold 3 | -3.34% | -5.02% | 3.93% | 0.92% |
| Fold 4 | -5.49% | -5.86% | -8.07% | -8.59% |

## How to read it

- A negative row means the strategy lost money after costs in this sample.
- The baseline has no stop loss and no take profit on purpose.
- A model that beats the rules on four folds is still a weak claim: the
  folds overlap in market conditions and the sample is small.
