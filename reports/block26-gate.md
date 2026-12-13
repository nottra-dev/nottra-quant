# Block 26 — admission gate, written BEFORE any result was looked at

Date written: 2026-12-13 (before the first lab run).

A strategy enters the live library only if ALL three hold:

- (a) Out-of-sample Sharpe (2023-05-07 → 2026-12-12, monthly returns,
  costs 0.15% per side) beats the Sharpe of the current frozen risk
  parity (same engine, same window, same costs).
- (b) Still positive net of costs at 0.30% per side (total return > 0).
- (c) Does not collapse in the prior proof period 2019-01-01 → 2023-05-06:
  total return there is not below −30%.

Anyone failing one gate stays in the catalog marked "scartata" with the
reason. The reference risk parity itself is measured like every other
strategy; a tie does not count as beating it.
