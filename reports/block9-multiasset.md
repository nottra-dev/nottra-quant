# Block 9: multi-asset trend following, same window, honest costs

- generated: 2026-12-12T12:24:36.370675+00:00
- window: 2019-09-30 to 2026-12-12 (monthly rebalance points)
- base: MA200, monthly, cost 0.15% per side on every weight change
- signal at each rebalance day uses only data up to that day (no lookahead)
- volatility and Sharpe are per rebalance period, annualised with sqrt(12) monthly / sqrt(4) quarterly

## Assets (downloaded locally, source declared)

| Asset | Rows | First | Last | Source |
|---|---|---|---|---|
| BTC | 3268 | 2018-01-01 | 2026-12-12 | Coinbase Exchange candles API (public, no key) |
| ETH | 3268 | 2018-01-01 | 2026-12-12 | Coinbase Exchange candles API (public, no key) |
| SOL | 2005 | 2021-06-17 | 2026-12-12 | Coinbase Exchange candles API (public, no key) |
| BNB | 417 | 2025-10-22 | 2026-12-12 | Coinbase Exchange candles API (public, no key) |
| XRP | 2847 | 2019-02-26 | 2026-12-12 | Coinbase Exchange candles API (public, no key) |
| GOLD | 2752 | 2016-01-04 | 2026-12-11 | Yahoo Finance chart API (free, no key) |
| SILVER | 2751 | 2016-01-04 | 2026-12-11 | Yahoo Finance chart API (free, no key) |
| OIL | 2752 | 2016-01-04 | 2026-12-11 | Yahoo Finance chart API (free, no key) |
| SP500 | 2752 | 2016-01-04 | 2026-12-11 | Yahoo Finance chart API (free, no key) |

## Full window, same window and costs for everyone

| Variant | Net return | Max drawdown | Volatility | Sharpe | Position changes | Rebalances |
|---|---|---|---|---|---|---|
| Multi-asset trend (all 9) | +395.90% | -32.70% | +35.14% | 0.80 | 344 | 88 |
| Equal-weight buy & hold (all 9) | +493.71% | -39.86% | +38.21% | 0.83 | 9 | 88 |
| Multi-asset trend (crypto only) | +635.62% | -54.13% | +67.10% | 0.70 | 108 | 88 |
| BTC buy & hold | +471.91% | -73.05% | +63.33% | 0.68 | 2 | 88 |

## Two halves separately (not only the total)

- first half: 2019-09-30 to 2023-05-07
- second half: 2023-05-07 to 2026-12-12

| Variant | First half | Second half |
|---|---|---|
| Multi-asset trend (all 9) | +178.52% | +90.37% |
| Equal-weight buy & hold (all 9) | +182.45% | +115.80% |
| Multi-asset trend (crypto only) | +450.16% | +52.85% |
| BTC buy & hold | +241.83% | +66.81% |

## Robustness: MA, rebalance, cost (one change at a time from base)

| MA days | Rebalance | Cost/side | Net return | Max drawdown | Sharpe | Changes |
|---|---|---|---|---|---|---|
| 100 | monthly | 0.05% | +305.50% | -38.72% | 0.71 | 412 |
| 100 | monthly | 0.15% | +281.31% | -39.09% | 0.69 | 412 |
| 100 | monthly | 0.30% | +247.67% | -39.65% | 0.65 | 412 |
| 100 | quarterly | 0.05% | +133.84% | -49.60% | 0.81 | 167 |
| 100 | quarterly | 0.15% | +127.05% | -49.90% | 0.79 | 167 |
| 100 | quarterly | 0.30% | +117.21% | -50.36% | 0.77 | 167 |
| 200 | monthly | 0.05% | +417.99% | -32.15% | 0.81 | 344 |
| 200 | monthly | 0.15% | +395.90% | -32.70% | 0.80 | 344 |
| 200 | monthly | 0.30% | +364.50% | -33.53% | 0.77 | 344 |
| 200 | quarterly | 0.05% | +343.69% | -51.94% | 1.04 | 148 |
| 200 | quarterly | 0.15% | +332.45% | -52.24% | 1.03 | 148 |
| 200 | quarterly | 0.30% | +316.10% | -52.68% | 1.01 | 148 |
| 250 | monthly | 0.05% | +452.71% | -35.62% | 0.84 | 295 |
| 250 | monthly | 0.15% | +430.82% | -36.07% | 0.82 | 295 |
| 250 | monthly | 0.30% | +399.57% | -36.75% | 0.80 | 295 |
| 250 | quarterly | 0.05% | +458.48% | -46.32% | 1.16 | 149 |
| 250 | quarterly | 0.15% | +446.26% | -46.61% | 1.15 | 149 |
| 250 | quarterly | 0.30% | +428.40% | -47.04% | 1.14 | 149 |

## Decision

- BTC buy & hold full-window return: +471.91%
- acceptance rule: `reports/acceptance-rule.md`.
- The multi-asset trend does NOT pass: on the full window it returns less
  than BTC buy & hold, and it loses to BTC buy & hold in both halves
  (first half and second half tables above). Robustness does not save it:
  no MA/rebalance/cost row beats BTC buy & hold on the full window.
- It also does not beat equal-weight buy & hold of all assets.
- Verdict: stays in the laboratory (`configs/strategies.json` multiasset
  status=laboratory, passes_acceptance_rule=false). Not a default.
- Sample: 88 monthly rebalances over the full window, about 44 per half.
  That is a moderate sample for a monthly strategy, declared here.
