# Acceptance rule (written before the Block 8 measurement)

This rule was written before any Block 8 number was measured. A strategy
moves from the laboratory to a default only if **all** conditions hold:

1. **Out-of-sample win.** On the out-of-sample period (2022-01-01 to
   2023-03-01, never used to choose parameters in the lab folds), the
   strategy's net return beats buy & hold on the same period, with the
   same costs (0.15% per side: 0.10% commission + 0.05% slippage).
2. **Enough trades.** At least 30 trades in the out-of-sample period.
   Fewer trades means "campione insufficiente" (sample too small):
   the result is declared unreliable and cannot pass.
3. **Parameters hold.** Changing one parameter at a time to a nearby
   value (the sensitivity grid in `reports/block8-comparison.md`) does
   not turn the out-of-sample or in-sample result negative in most cases,
   and does not collapse it below buy & hold in the base case by a wide
   margin. A result that exists only for one exact parameter set is
   fragile and does not pass.
4. **In-sample coherence.** In the walk-forward test windows the strategy
   is not deeply negative (a strategy that loses money in-sample and
   "wins" once out-of-sample on a small sample does not pass).

If any condition fails, the strategy stays in the laboratory. The
comparison table says so in plain words next to its name. No number is
changed after measurement to make a strategy pass. If a number cannot be
measured, the table says "non misurato".

Paper trading only. No keys. No promises.

## Block 10 addendum: risk criterion (written before Block 10 measurement)

This addendum was written on 2026-12-12, before any Block 10 variant was
measured. The goal now is return per unit of risk, not raw return.
Definitions, fixed here:

- **Sharpe (after costs).** Mean of monthly returns divided by their
  standard deviation, times sqrt(12). Cash earns 0%. Costs are 0.15% per
  side on every weight change.
- **Calmar.** Annualised return divided by the absolute value of the
  maximum drawdown. Annualised return is the compound annual growth rate
  over the measured window. Maximum drawdown is the largest peak-to-trough
  fall of the monthly equity curve.
- **Return floor.** The variant's total net return must not be below 80%
  of the BTC buy & hold total net return on the same window.

A Block 10 variant moves from the laboratory only if **all** hold:

1. **Full window.** Return floor holds, Sharpe is above BTC buy & hold
   Sharpe, and Calmar is above BTC buy & hold Calmar, all on the full
   common window (2019-09-30 to 2026-12-12) with the same costs.
2. **Both halves.** In the first half and in the second half separately,
   the variant's Sharpe is above BTC buy & hold Sharpe on that half.
3. **Walk-forward.** Rolling windows: 3 years of history used to form
   signals, then 1 year of test, stepped forward 1 year at a time. The
   pooled test months number at least 30, the pooled test Sharpe is above
   BTC buy & hold pooled test Sharpe, and the variant Sharpe beats BTC in
   more than half of the test windows.
4. **Bootstrap.** With 1,000 resamples of the monthly returns (fixed seed,
   stated in the report), the lower bound of the 95% interval for Sharpe
   is above 0. Intervals are reported, not only averages.

If any condition fails, the variant stays in the laboratory and the report
says so next to its name. The advantage claimed for a passing variant is
on risk only, never on raw return, unless the measured full-window return
also beats BTC. No number is changed after measurement to make a variant
pass. If a number cannot be measured, the table says "non misurato".
