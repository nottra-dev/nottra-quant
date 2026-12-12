# Block 17 — live proofs on this PC (2026-12-12)

All values below were measured on this machine, with the real Coinbase
websocket feed and the local dashboard on port 8797. No constructed data.

## 1. Live feed green (Salute panel)

- Dashboard started with the live feed; the Salute check read:
  `Feed prezzi | ok | ultimo tick 2026-12-12T17:14:57+00:00 (età 0 s, fonte websocket, tick=619)`.
- Tick source: `wss://ws-feed.exchange.coinbase.com`, pair BTC-USD.
- Real prices seen on the feed: 48074.97 USD (2026-12-12T17:14:11Z local
  receive) and 47537.38 USD (2026-12-12T17:47:52Z). Tick count at the end
  of the run: 40301 received ticks.
- Screenshot: `docs/dashboard-health-live.png` — all 7 Salute rows green,
  `esito: ok`, check time 2026-12-12T17:15:01Z.
- Latency declared honestly: the feed reports
  `latency_ms = local receive − exchange event time`, but the exchange
  timestamps arrive about 5 h 43 m ahead of this PC's clock
  (e.g. exchange 2026-12-12T23:31:31Z vs local receive 17:47:52Z), so the
  computed latency is a large negative number (-20618578.5 ms). That is a
  clock-skew artefact between the exchange timestamps and this PC, not a
  measured network latency. The tick age (0 s) and the websocket source
  are the trustworthy values; a clean latency still needs synced clocks.

## 2. Paper forward for real (30 minutes)

- The dashboard ran with the live feed; the paper dry-run session was
  running (Freqtrade heartbeat RUNNING, dryrun.log) and the agent ran
  6 cycles of `propose()` during the window 17:16–17:47Z
  (`reports/block17-live.json`): all 6 proposals action `none`,
  strategy TrendH4, reason "no entry signal on the last candle", risk
  "within limits". No proposal was approved, so no order was placed.
- Decisions written by the running session in the window
  (SQLite `paper/decisions.sqlite`): 19 enter + 13 exit between
  17:16Z and 17:47Z; 527 decisions total in the log (239 enter, 288 exit).
  Protection events in the log: 698 rows total (historical); the current
  `risk` output reads entries allowed, daily loss 0.00%, drawdown 0.00%,
  all 9 protections on.
- `forward-paper` was executed twice at the end of the run. Both printed
  `forward date: 2026-12-12 gia registrato (nessun duplicato) value: 10000.0`.
  The register was NOT extended: it has exactly 1 line, dated 2026-12-12,
  recorded 2026-12-12T12:47:31Z, equity 10000.0, weights {} (empty),
  cash_weight 1.0. So the anti-duplicate guard works (no second line for
  the same day), but no NEW dated point was created today — the point
  already existed from midday. A new point can only appear on a later
  date (the daily 08:05 task writes one point per day).

## 3. Weekly report re-run

- `weekly --auto` re-run at the end (2026-12-12T17:47Z) rewrote
  `reports/weekly-2026-W49.md` (week 2026-11-30 → 2026-12-06, last full
  ISO week). It declares `nessun punto nel registro per questa settimana`
  because the only forward point is 2026-12-12, which belongs to the
  current week W50, not to W49. It does not invent variation or drawdown.
- Current-week coverage is still 1 day of 7 (only 2026-12-12), so the
  "dati insufficienti: X giorni su 7" guard applies to W50 as soon as the
  Sunday task writes it; the 7-day coverage itself remains future work.
- Profiles in the report (committed Block 12 study): prudente +81.11% /
  Sharpe 0.93 / DD -24.27%; equilibrato +70.16% / 0.90 / -20.79%;
  aggressivo +116.37% / 0.90 / -32.71%.

## 4. Scheduled task proved by hand start

- `Start-ScheduledTask -TaskName NottraQuant-WeeklySunday` was run twice.
  First attempt at 18:17 local returned LastTaskResult 3221225786
  (0xC000013A, interrupted) and did not rewrite the file — the machine
  was under heavy load from the live run at that moment. Second attempt
  at 18:18:08 local: `Get-ScheduledTaskInfo` → LastRunTime 12/12/2026
  18:18:08, LastTaskResult 0, NextRunTime 13/12/2026 20:00:00. The
  report file was rewritten at 18:18:11 (1188 bytes).
- So the Sunday 20:00 task mechanism is proven end to end (start, exit 0,
  file rewritten). The natural Sunday 20:00 firing itself is still in
  the future and is not claimed.

## What this appears to indicate / does not prove

- The live websocket feed really delivers ticks to this PC (40301 ticks,
  age 0 s), the Salute panel turns green on real data, the paper session
  and agent run for real without placing orders, and the weekly task
  runs to exit 0.
- It does not prove a 7-day forward coverage, a new forward point, a
  clean latency number, or any return. The register still holds 1 point.
