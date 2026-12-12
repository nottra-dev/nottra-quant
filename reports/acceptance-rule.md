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
