# Risks

Plain words first. This is research tooling, not financial advice.

## Market risks (measured on the studied data)

- Even the best risk-adjusted variant studied (risk parity, Block 10)
  drew down -28.38% at its worst. BTC buy & hold drew down -73.05% on the
  same window. Drawdown is normal in this market; smaller is not zero.
- Out of sample (Block 12, second half of the window, costs included):
  the aggressive profile (1.5x leverage) would have lost 32.71% in six
  months, with a worst single month of -23.19%. The balanced profile
  would have lost 20.79% in six months; the prudent profile 24.27% in
  seven months. With the three-level circuit breaker the same aggressive
  run loses 19.22% maximum instead of 32.71% — measured, not promised.
- Every strategy in the lab trails buy-and-hold after costs on the
  walk-forward study. Past paper results predict nothing.

## Protections: what they can and cannot do

Limits in `configs/protection.json`: max daily loss 2%, max drawdown 15%,
max data age/gap 90 minutes, max 1 open position, max stake 20% of equity,
max single asset 40%, max total exposure 100%, max leverage 1.0 in paper,
a three-level breaker (reduce at -5%, stop at -10%, hysteresis 2pp) and a
kill switch with a 24h cooldown.

Protections can only stop or reduce a position. They never open one, and
a protection that is switched off in the dashboard stays off until a
person turns it back on.

## Live-mode risks (Block 14)

Live mode exists behind gates — handwritten confirmation, local-only keys
in `configs/live.local.json` (git-ignored), a completed dry-run — and the
same protections apply. But:

- Real order sending has not been tested. There is no funded account
  here; the paper broker is the execution engine in this code.
- Real fees, slippage and execution gaps will differ from paper. Check
  them on the exchange before trusting any paper number.
- Freqtrade may change its API between versions. Results and behaviour
  are version-specific (Freqtrade is pinned to 2026.11).

## Before using real money

- Start small: an amount whose total loss you accept in advance.
- Check the exchange's real fees and slippage, not the paper ones.
- Verify the symbol exists on the exchange and is the one you think it is.
- Keep the kill switch (Emergency stop on the dashboard) within reach and
  rehearse it in paper first.
- Stay in paper until you have completed a full dry-run.

See also [Security](../SECURITY.md) for the local threat model.
