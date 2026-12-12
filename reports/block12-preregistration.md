# Block 12: declared before measuring

Written before any Block 12 measurement was run. Changing a number here
after seeing results would invalidate the comparison, so these values are
frozen for this block.

## B13 — Circuit breaker thresholds (three levels)

- Level 1 "riduci" (reduce): drawdown from peak >= 5% -> stake halved.
- Level 2 "ferma nuove entrate" (stop entries): drawdown >= 10%, or daily
  loss >= the daily limit (2%) -> no new entry; risk-reducing closes allowed.
- Level 3 "chiudi tutto" (close everything): drawdown >= 15% (the existing
  kill switch) -> system halted until an explicit resume.
- Hysteresis: a level only de-escalates when the drawdown has fallen at
  least 2 percentage points below that level's threshold. The kill switch
  additionally requires a 24h cooldown from the halt before any resume,
  and a manual resume (never an automatic one).

## B9–B12 — Other limits (declared)

- Daily loss limit: 2% of the day-start equity (existing), measured on the
  real paper equity; when it fires the agent stops and writes to the log.
- Concentration: single asset <= 40% of equity, total exposure <= 100% of
  equity, leverage <= 1.0 for the paper agent (existing stake cap 20%).
- Data freshness: candles older than 90 minutes or with a gap over
  90 minutes block decisions (existing); a live feed older than 15 minutes
  blocks new entries.

## C15 — Three profiles (declared before measuring)

Window: out-of-sample = second half of the common window (Block 10 split),
MA200 monthly trend, cost 0.15% per side on every weight change.

- prudente: frozen risk parity (Block 11), cap 40% per asset, leverage 1.0.
- equilibrato: risk parity without the 40% cap, leverage 1.0.
- aggressivo: risk parity, cap 50% before leverage, leverage 1.5
  (gross exposure up to 150%, single asset up to 75% gross). Declared
  leverage ceiling: 1.5. The test in C17 checks no month exceeds it.

Forced pauses per profile: number of distinct episodes where the
month-end drawdown from peak reached >= 10% (level 2) — i.e. how many
times a forced pause would have been needed.

## B14 — Without protections (declared method)

Replay the aggressivo monthly returns with the circuit breaker applied
month by month (level 2: flat the following month; level 3: flat until
the drawdown falls below 13%) and compare return and maximum drawdown
against the unprotected replay. The difference is the measured effect.
