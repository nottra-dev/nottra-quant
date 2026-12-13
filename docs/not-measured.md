# What is not measured

A number that was not measured is declared, not filled in. This page lists
what this project has deliberately not verified.

## Real order sending

Sending real orders was not collauded by us because there is no funded
account here. Block 14 adds the paper/live gate (confirmation file, local
keys, completed dry-run) and proves by test that protections block orders
in live — but the broker in this code is the paper broker. A real
Freqtrade live adapter must pass the same gate (`assert_live_allowed`)
before any order path.

## Exchange behaviour

- Real fees, slippage and partial fills on a live exchange are not
  measured; paper uses stated assumptions (0.15% per side in the studies).
- Freqtrade may change its API between versions; results are
  version-specific (Freqtrade pinned to 2026.11).

## Prediction

The decision score describes conditions now. It does not predict the
future, and the studies show no tested strategy beats buy-and-hold after
costs on the downloaded data. Walk-forward covers the downloaded candles
only; the common multi-asset window is 2019-09-30 to 2026-12-12.

## Phone alert arrival

`notify-test` measures the ntfy.sh POST and, when possible, arrival via
the public stream. Arrival on a phone depends on the network and the
ntfy app; without the app installed it is not measurable from here. Every
event stays in `reports/notifications.jsonl` with its outcome, sent or not.

## Forward register in the future

The daily forward task (`NottraQuant-ForwardDaily`, Windows, 08:05) was
created and verified with `Get-ScheduledTask`. Future scheduled runs
themselves are observed only as their daily lines appear in
`reports/block11_forward.jsonl`.

Block 17 (2026-12-12) measured on this PC: the live websocket feed turned
the Salute feed row green with real ticks (40301 ticks, age 0 s, source
websocket; screenshot ); the paper
session and agent ran 30 minutes with the live feed (6 proposal cycles,
all action none; 19 enter + 13 exit decisions in the window); and
 was started by hand to LastTaskResult 0 with
the report file rewritten. Still not measured: a clean latency number
(the exchange timestamps run ~5 h 43 m ahead of this PC clock, so the
computed latency is negative), a NEW forward point (the register still
has 1 point, 2026-12-12; a second run the same day is a declared
duplicate), and 7-day coverage / the natural Sunday 20:00 firing.
Detail: .


## Fresh-machine timing

A cold, single-run install time on a fast network is not measured — the
recorded clean-folder runs reused a venv after network failures and say
so in the README quick-start section.


## Extended-universe (ETF/stock) limits

Block 18 (2026-12-12) downloaded real daily closes for all 8 declared
instruments from the free Yahoo Finance chart API (no key); a failed
symbol would be declared in the manifest and on the dashboard, never
invented (`tests/test_block18.py`). Not measured: intraday behaviour
(equity data are daily closes, market hours and US timezone apply — the
last datum can be one trading day old; beyond 7 days it is flagged stale),
and the exact close-time alignment across markets (the CSV dates are
normalized to UTC midnight for alignment, as with the Block 9 universe).
The cap-0.40 `forward_weights` series is unchanged: the extended view is
a declared extra factor at weight 0.0 in `decision_score`, used by the
dashboard and by the Block 18 measure, never a silent switch.

## Walk-forward learning (Block 19)

Block 19 (2026-12-12) measured rolling walk-forward (12-month estimation,
3-month test) on the Block 18 full universe with the pre-declared grid
(MA 100/150/200/250 x cap none/40%) and costs 0.15%/side. Result: it does
not beat the fixed parameters (0 of 24 folds won on per-fold Sharpe;
pooled Sharpe 0.75 versus 0.85 fixed), so it is not activated in paper
(`enabled: false` in `configs/walkforward_switch.json`, reason inside).
This measurement says nothing about the future: a different universe, a
different grid or a future period can give a different answer, and the
declared tie-breaking and stability rule are part of the method, not a
proof of optimality. Not measured: whether recalibration with live paper
decisions (rather than this offline replay) would behave the same.

## Guardians (Blocks 20-21)

Block 20 (2026-12-12) added `nottra-quant guardians`: six checks (two
Windows tasks, forward register, live price, daily cached data, disk)
with one ntfy alert per fault per day. First real run on this PC:
`NottraQuant-ForwardDaily` had never run (last result 267011) — fault
declared, one alert sent and deduped the same day; the other five checks
were ok. Not measured: phone arrival without the ntfy app installed
(POST result is in `reports/notifications.jsonl`), a real task failure
injected on this machine (fault paths are simulated in
`tests/test_block20.py`).

Block 21 (2026-12-12, this PC, real runs): `NottraQuant-ForwardDaily`
launched by hand, result 0, real last-run time; the first attempt wrote
no new point (cause: the point date came from the last cached close —
fixed in `forward.py`, points are now dated by run day with declared
`signal_date`/`price_as_of`). The new task `NottraQuant-GuardiansDaily`
(08:10 and 20:10 local) was created, launched by hand once (Ready,
result 0), and a rerun of the guardians printed six ok lines.
Trigger timezone read from the system: no one-hour error (08:05 local =
07:05 UTC in winter). Still not measured: the natural firing of the
three tasks at their scheduled times on later days, phone arrival
without the ntfy app, and a guardian task fault injected for real
(the fault paths stay simulated in `tests/test_block20.py`).

## Exchange link wizard (Block 28)

Block 28 (2026-12-13) adds the guided exchange link in the dashboard
(Binance, Coinbase, Kraken, Bybit, OKX, KuCoin, Bitstamp, Gate.io,
Bitget, MEXC) and rewrote the dashboard into 7 sections. No real
exchange connection was made in this block — declared, not measured:
the probe was tested only with fake clients (`real_connection: false`
in every answer). A real balance read, real fees, slippage and order
behaviour on a live exchange remain not measured. Paper stays the
default; live still needs the handwritten confirmation sentence, keys
only in `configs/live.local.json`, and a completed dry-run.
