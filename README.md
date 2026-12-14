# Nottra Quant

[English](README.md) · [Italiano](README.it.md)

![CI](https://github.com/nottra-dev/nottra-quant/actions/workflows/ci.yml/badge.svg)
![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)
![Python 3.12–3.14](https://img.shields.io/badge/Python-3.12--3.14-blue.svg)

A local, **paper-first** crypto research and trading simulator. It downloads
public candles, studies strategies honestly (walk-forward, fees, slippage),
runs a dry-run bot that never touches real money, and shows everything on a
local dashboard. An agent proposes trades; a person approves them. No keys,
no real orders, nothing leaves your machine except public read-only market
data requests.

> **This project does not promise profits.** On the data studied so far, no
> tested strategy beats buy-and-hold after costs (see "Measured results"
> below). The point is to measure honestly, not to sell a strategy.

## Screenshots (real, from the local dashboard)

![Dashboard overview: state, equity chart, activity log and alerts](docs/dashboard-overview.png)

![Decision and sentiment panels: headlines, Fear & Greed declared unavailable when missing, historical events](docs/dashboard-decision.png)

![Alerts panel: phone alert log with sent/not-sent outcomes](docs/dashboard-block13-avvisi.png)

![System health panel: feed, forward register, protections, scheduled task, CI, disk, version — each with proof](docs/dashboard-health.png)

## System health (Salute) and weekly report (Block 16)

The dashboard "Salute sistema" panel lists seven checks with a status
(green/yellow/red) and the proof behind it: price feed (last tick age and
source), forward register (last point, days late), active protections,
the Windows scheduled task (read with `Get-ScheduledTask`), the last CI
run, free disk space, and version + commit. Every yellow/red line says
what to do in one line. The same checks run from the command line:

```text
$ nottra-quant doctor --json   # same checks as JSON, for automation
$ nottra-quant doctor          # table + Salute text (real output below, 2026-12-12)

Salute sistema — 2026-12-12T17:06:53+00:00 — esito: FAIL
[FAIL] Feed prezzi: nessun tick ricevuto (tick=0, fonte: nessuna fonte)
       -> feed mai partito: avvia la dashboard con il feed live e controlla la rete
[OK  ] Registro forward: ultimo punto 2026-12-12, ritardo 0 giorni (1 punti)
[OK  ] Protezioni: accese: daily_loss, drawdown, data, single_asset, total_exposure, leverage, kill_switch, breaker_reduce, breaker_stop; tutte accese
[OK  ] Task pianificato: task NottraQuant-ForwardDaily esiste, stato Ready, prossima esecuzione domenica 13 dicembre 2026 08:05:00
[OK  ] Ultimo CI: CI success il 2026-12-12T22:42:36Z (https://github.com/nottra-dev/nottra-quant/actions/runs/49035689914)
[OK  ] Spazio disco: 23.1 GB liberi di 235.5 GB
[OK  ] Versione e commit: versione 0.1.0, commit 32ba0fa, Python 3.13.5
6 ok, 0 gialli, 1 rossi, 0 non misurabili
```

The red feed line was true at that moment: `doctor` runs without a
dashboard, so no live tick exists there. Run the dashboard with the live
feed and the same check turns green.

Block 17 live proof (2026-12-12, this PC, real websocket): Salute feed green, 40301 ticks received, tick age 0 s; BTC-USD price 47537.38 USD at 17:47:52Z. Paper session + agent ran 30 min with the live feed (6 cycles, all action none; 19 enter + 13 exit decisions in the window). Forward register still has 1 point (2026-12-12): a same-day re-run is a declared duplicate, no new point today. WeeklySunday task started by hand: LastTaskResult 0, report rewritten. NOT measured: a clean latency (exchange timestamps run ~5 h 43 m ahead of this PC clock), 7-day coverage, the natural Sunday 20:00 firing. Screenshot: [live Salute](docs/dashboard-health-live.png). Detail: .
`nottra-quant weekly --auto` writes `reports/weekly-YYYY-WW.md`: start and
end equity of the week from the forward register, change, the week's max
drawdown, decisions, protections that fired and why, profile state, and
one honest line about what still cannot be said. With fewer than 7 points
in the register the report says "dati insufficienti: X giorni su 7" and
skips the change and drawdown instead of inventing them. On Windows,
`scripts/register_weekly_task.ps1` adds it to the scheduled task
`NottraQuant-WeeklySunday` (Sunday 20:00) and verifies the task exists.

## Extended universe Block 18 (ETF/stocks, daily data)

The readable config `configs/extended_universe.json` declares 8 liquid
instruments next to the crypto assets: SPY, QQQ, IWM, EFA, TLT, GLD (US
ETFs), AAPL and MSFT (US stocks), each with its market and currency (USD).
Free data source, no key: public Yahoo Finance chart API (daily closes);
real history in cache `user_data/universe/<SYMBOL>.csv` with the download
date in `manifest.json`. A failed symbol is declared in the manifest and
on the dashboard; the others continue, prices are never invented. Same
Block 12 protections (40% single-instrument cap, leverage, 2% daily loss,
15% drawdown kill switch, freshness) verified by `tests/test_block18.py`
on the new universe too. **Written limit:** mind the timezone and US
market close; equity data are daily, not intraday (the last datum can be
1 day old; beyond 7 days the dashboard marks it "dato vecchio", stale).

Out-of-sample measure, same Block 12 window (second half of the common
window, 2023-05-07 → 2026-12-12, 0.15%/side costs included). Detail:
`reports/block18-extended.md`. No promise of return: descriptive numbers
about the measured past.

| Profile | Crypto only (9) | Full universe (17) | Difference (pp) |
| --- | --- | --- | --- |
| Prudente: return/DD/worst month/Sharpe | +80.69% / -24.44% / -15.46% / 0.92 | +52.93% / -15.69% / -7.92% / 1.00 | -27.76 / +8.75 / +7.53 / +0.07 |
| Equilibrato | +70.16% / -20.79% / -15.46% / 0.90 | +51.21% / -16.64% / -7.95% / 0.96 | -18.95 / +4.15 / +7.51 / +0.07 |
| Aggressivo | +116.80% / -32.58% / -23.19% / 0.90 | +80.58% / -24.72% / -11.93% / 0.95 | -36.22 / +7.86 / +11.26 / +0.05 |

Dashboard: "Universo esteso (ETF e azioni)" section with last-close price,
last-data date and state (aggiornato/vecchio/non disponibile); API
`/api/extended-universe`. Command: `nottra-quant extended-universe`.

## Learning Block 19 (walk-forward: does the agent learn?)

Honest walk-forward on the Block 18 full universe (17 instruments), same
data, same 0.15%/side costs. Declared before the measure in
`reports/block19-preregistration.md`: 12 candidates (MA 100/150/200/250 x
cap none/40%), 12-month estimation, 3-month test, step 3 months. The
parameter is picked only on the past (highest estimation Sharpe); test
data never enter the fit (verified by `tests/test_block19.py`).
**Result: walk-forward does NOT beat the fixed parameters, so it is not
activated** — the agent keeps MA200 with the 40% cap. The paper switch
`configs/walkforward_switch.json` is `enabled: false` with the reason;
the stability rule (pooled Sharpe above fixed AND a majority of folds
won) was not met: 0 of 24 folds won, pooled Sharpe edge -0.1002.
Detail: `reports/block19-walkforward.md`; per-fold register:
`reports/block19-register.md` (chosen parameters, plain-Italian reason,
test result). Dashboard: "Apprendimento walk-forward" section, API
`/api/block19`, screenshot `docs/dashboard-apprendimento.png`. Command:
`nottra-quant walkforward19`. No promise of return.

| Row | Return | Max DD | Worst month | Sharpe | Operations |
| --- | --- | --- | --- | --- | --- |
| Fixed parameters (MA200, cap 40%) | +49.92% | -20.68% | -7.92% | 0.85 | 766 |
| Walk-forward (recalibrated) | +42.64% | -23.29% | -7.86% | 0.75 | 793 |
| No trading (cash) | 0.00% | 0.00% | 0.00% | not measured | 0 |

## Guardians Block 20 (no silent failure)

`nottra-quant guardians` checks six things and prints one line each
(ok / attenzione / guasto) plus an overall verdict; faults send one
ntfy phone alert per fault per day (dedupe register
`reports/guardian_alerts.json`; the event always stays in
`reports/notifications.jsonl`). `--json` prints the same report for the
dashboard section "Guardiani" (API `/api/guardians`, screenshot
`docs/dashboard-guardiani.png`).

1. Task `NottraQuant-ForwardDaily`: fault if last result != 0, never run,
   or last run more than 26 hours ago.
2. Task `NottraQuant-WeeklySunday`: same, limit 8 days.
3. Forward register `reports/block11_forward.jsonl`: today's point and
   holes since the first point, with numbers.
4. Live price (Coinbase, Kraken reserve): missing or source error is
   declared as "non disponibile", never invented.
5. Daily cached data: missing or older than the declared 7 days.
6. Disk: free percent shown; fault under 1 GB free.

First real run on this PC (2026-12-12): the daily task had never run
(last result 267011, next run 2026-12-13 07:05 UTC) — fault declared and
one phone alert sent; the other five checks were ok. Verified by
`tests/test_block20.py` (expired task, missing forward point, disk under
1 GB, stale data, errored source, alert dedupe). No promise of return.

## Block 21: two guardian faults closed on this PC

The manual run of `NottraQuant-ForwardDaily` (2026-12-12 20:59:47 local,
21:01:32 local after the fix) ended with result 0. The first run wrote no
new point: the cause was in `forward.py` — the point took its date from
the last cached close, so a run on a later day was rejected as a
duplicate. Fixed: the point date is the run day (UTC), the signal date
and `price_as_of` per asset are declared, equity carries forward with
the previous weights (turnover cost 0.15%/side on a change), never a
silent reset to 10000 (`tests/test_block21.py`). Today's point: date
2026-12-12, signal 2026-12-12, equity 10000.0, weights {} (cash 1.0)
— all 9 frozen assets are below MA200, so cash is the honest position.
Timezone check: the trigger StartBoundary is `2026-12-12T08:05:00+01:00`
(W. Europe, UTC+1 in winter); NextRunTime 2026-12-13 08:05 local =
07:05 UTC. No one-hour error, no change needed.

Three scheduled tasks now run on this PC (check with
`Get-ScheduledTaskInfo -TaskName <name>` in PowerShell):

| Task | When (local) | What it does | Create it with |
| --- | --- | --- | --- |
| `NottraQuant-ForwardDaily` | every day 08:05 | `forward-paper`: one point per day in `reports/block11_forward.jsonl` | `scripts/register_forward_task.ps1` |
| `NottraQuant-WeeklySunday` | Sunday 20:00 | `weekly --auto`: `reports/weekly-*.md` | `scripts/register_weekly_task.ps1` |
| `NottraQuant-GuardiansDaily` | every day 08:10 and 20:10 | `guardians`: the six checks; one phone alert per fault per day | `scripts/register_guardians_task.ps1` |

First manual run of `NottraQuant-GuardiansDaily` (2026-12-12 21:01:57
local): state Ready, LastTaskResult 0, next run 2026-12-13 08:10 local.
Afterwards `nottra-quant guardians` printed six ok lines, overall ok,
exit 0. Dashboard: "Guardiani" section lists the three tasks; API
`/api/guardians` includes `scheduled_tasks`.

Block 25: all three tasks now run through `scripts/run_task.ps1`, never a
bare command. The launcher writes `logs/tasks/forward.log`,
`logs/tasks/guardians.log` and `logs/tasks/weekly.log` (start time, end
time, exit code, last output lines), kills the child tree after a
10-minute timeout (logged as `TIMEOUT`), and retries once on failure.
No silent hang is possible: a stuck task leaves `START` with no `END`,
then `TIMEOUT` and a second attempt. The Windows Task Scheduler
Operational event log is disabled on this PC
(`Get-WinEvent -ListLog` shows `IsEnabled=False`), so these files are
the task log. Read a hang: open the task's `.log`, last block wins —
`START` without `END`/`TIMEOUT` = still running or killed; `TIMEOUT`
twice = the command itself hangs; `FAIL ... exit=N` = the command
errored N, see the `OUT` lines above it.

Block 26 strategy lab: `nottra-quant lab` runs a declared catalog of 28
simple strategies through one engine (0.15%/side, monthly), writes
`reports/block26-lab.md` sorted by out-of-sample Sharpe, and applies
a gate written before the run (`reports/block26-gate.md`): beat the
frozen risk parity, stay positive at 0.30%/side, do not collapse in
the 2019-2023 prior window. Paper trading only; no return is promised.

Block 27 data sources: `nottra-quant data-sources` probes every source
with a real request. Preference order: Twelve Data (if a key is set),
Finnhub (if a key is set), Yahoo (no key), CoinGecko for crypto
(no key). Keys live only in `configs/data_keys.local.json`
(git-ignored; never commit it, never paste a key in chat, logs or
screenshots). Free keys, no credit card: Twelve Data Basic free tier
(8 requests/minute, 800/day) at twelvedata.com and Finnhub free tier
(60 calls/minute) at finnhub.io. On free plans the data are for
personal use only. If a source errors, times out or hits its rate
limit (HTTP 429) the next source answers and the log says which one;
if every source is down the system declares "dati non disponibili"
and invents no price.

Block 28 dashboard: the page is now 7 sections in order — Stato adesso,
Fonti dati, Decisioni e posizioni, Laboratorio strategie, Avvisi,
Collegamento exchange, Aiuto — each with a short lead sentence, big
numbers for the key values, tables for detail, and a layout that works
at 320 px, 768 px, desktop and 200% zoom. The exchange wizard (step 1
choose from Binance, Coinbase, Kraken, Bybit, OKX, KuCoin, Bitstamp,
Gate.io, Bitget, MEXC; step 2 paste keys; step 3 "Prova collegamento")
reads only the balance and explains failure in Italian; no order is
ever sent from it. Keys go only to configs/live.local.json
(git-ignored, never in repo, logs or page) and the fields clear after
submit. Paper stays the default; live needs the written confirmation
sentence and shows a clear risk warning. Step-by-step guide with real
screenshots: docs/guida-dashboard.md. No real exchange connection was
made in this block — the probe was tested with declared fake clients
only. No return is promised.

Block 29 portfolio engine: `nottra-quant lab` still writes the Block 26
lab; the new measured combination of the 9 admitted strategies
(inverse-volatility weights, 25% per-strategy cap, monthly, 0.15%/side)
lives in `nottra_quant/portfolio_engine.py` and `reports/block29.md`.
Out-of-sample 2023-05-07 to 2026-12-12 the base combination reaches
Sharpe 1.3323, +104.26%, max drawdown -16.69% — above both the current
risk parity (Sharpe 0.8915, max DD -20.91%) and SP500 buy-and-hold
(Sharpe 1.2066, max DD -8.61%). The regime, volatility-target and
disagreement overlays do NOT improve it (full Sharpe 1.1275,
max DD -14.42%), so only the base variant is adopted, per the rule
declared before measuring. Five safety thresholds are declared and
tested (daily loss 2%, total drawdown kill switch 15%, per-asset cap
40%, stale-data block 90 minutes, exposure/leverage cap). Paper
trading only; no return is promised.

Block 30 scanner: `nottra-quant scan` (options `--top N`,
`--market crypto|azioni|tutti`, `--min-volume`, `--json`,
`--no-refresh`) looks at the 17 markets in the local cache and prints
only backward-looking facts per asset: trend vs the 200-day average,
strength at 1/3/12 months, 20-day realized volatility, relative
volume, distance from the 52-week high/low, and relative strength vs
the S&P 500. The strength score is a declared weighted sum
(`configs/scanner.json`, formula in `docs/scanner.md`) — it orders
facts, it predicts nothing. Assets whose last session is more than
3 sessions behind the newest date are declared "dato non aggiornato"
and excluded from the score. Dashboard section "Scanner" shows the
sortable table with search, market filter and the Italian reason on
row click. First real scan (2026-12-13, 17 assets, 57.1s with cache
refresh, 0.1s from cache): top AAPL score 4.8453, then TLT 2.021,
EFA 1.3219, SP500 1.3035, SPY 1.2989 — all with data at 2026-12-11;
crypto rows carry 2026-12-13. Volume is not measured in the cached
daily closes, so the volume filter declares it instead of applying
it. Paper trading only; no return is promised.

Block 31 closes the scanner: the cache now stores a real `volume`
per bar (Coinbase/Yahoo, chain walks until a source with volume
answers; an asset with no volume anywhere declares it alone). The
volume filter really removes assets and the report names them: the
real 2026-12-13 scan measured volume for 17/17 assets and removed 5
crypto (BNB, ETH, BTC, XRP, SOL); volatility removed 0. Each row
opens with a three-part Italian reason built from the computed
numbers (e.g. "sopra la media 200 da 178 giorni · forza 3 mesi +1,7% ·
volatilità 20 giorni 19,3% (normale)" for AAPL). `--cached` never
touches the network: network refresh 60.1s vs cache compute 0.04s.
Dashboard "Scanner" measured at 320px and 200% zoom: zero horizontal
overflow, 10 rows, 9 columns. Reports: reports/block31.md/.json.

Block 32 honest agent: `agent propose --top 3` reads the scanner top,
collects recent headlines from free RSS (MarketWatch, CNBC,
Cointelegraph; no key, no card), and writes paper proposals with a
three-part Italian explanation (scanner numbers, news with source and
date, proposed action and why). No news means "nessuna notizia
recente" - never invented. Limits are enforced and logged: 3
proposals/day, none on stale data, none on assets removed by the
volume filter, 24h expiry. `agent approve <id>` / `agent reject <id>`
/ `agent list` / `agent log --json` control them; the dashboard
"Agente" section shows numbers and buttons. Real 2026-12-13 run:
proposals #10 AAPL pending, #11 TLT executed in paper after a real
dashboard approval click, #12 EFA rejected after a real dashboard
reject click; the top-3 assets had 0 matching headlines in the free
feeds that day (70 headlines checked). See docs/agent.md and
reports/block32.md.

Block 33 public static page: `nottra-quant site-build` generates
`site/` from a real scan (`reports/block31.json`): the 17 markets
with score, trend, 1/3/12-month strength, volatility, relative
volume and data date/time, clickable Italian reasons, plain
JavaScript search/sort, no framework, no external CDN, no cookies,
no analytics, no e-mail form. If the scan is missing or older than
4 days the page shows "DATO NON AGGIORNATO" with no numbers.
`scripts/rebuild_site.ps1` runs a real scan then rebuilds;
`scripts/register_site_task.ps1` registers the daily task
`NottraQuant-SiteDaily` (19:00, local rebuild only, manual deploy).
Published 2026-12-13 as separate Vercel project `site`
(https://site-jade-eight-50.vercel.app/, 200); `nottra.is-a.dev`
untouched. Page weight 14,051 bytes. See docs/site.md and
reports/block33.md.

Block 34 one design system: `nottra_quant/design_css.py` holds one
shared CSS file for the public site and the local dashboard, so both
look like the same work tool. Tokens, forbidden rules and measured
numbers live in `docs/design-system.md`: dark palette with one accent
`#58a6ff`, five type sizes, tabular numbers right-aligned, spacing
base 4 px, two fonts weights only, no external font, no decorative
gradient, no emoji in the UI, no shadow. Measured in Edge: every
normal text contrast above 4.5:1 (lowest real text 6.09:1), zero
horizontal overflow at 320/768/1440 px and 200% zoom on both pages,
site weight 42,150 bytes total. Real screenshots:
`docs/design-site.png`, `docs/design-dashboard.png`.

## Measured numbers at a glance (2026-12-12, costs included)

| Study | Result |
| --- | --- |
| BTC buy & hold, common window (reference) | +471.91%, Sharpe 0.68, max drawdown -73.05% |
| Multi-asset trend MA200 (Block 9) | +395.90%, Sharpe 0.80, max drawdown -32.70% |
| Risk parity, inverse volatility (Block 10) | +267.01%, Sharpe 0.92, max drawdown -28.38% — below the 80% return floor, stays in the laboratory |
| Profiles out of sample, second half (`reports/block12-profiles.md`) | Prudent +81.11% / Sharpe 0.93 / DD -24.27%; Balanced +70.16% / 0.90 / -20.79%; Aggressive +116.37% / 0.90 / -32.71% |
| Aggressive with the circuit breaker | Max loss 19.22% instead of 32.71% over the same worst stretch — measured, not promised |
| Test suite, last local `ci` run | see Block 19 commit (suite + coverage gate 80%) |

No strategy beats buy-and-hold on raw return after costs. Full tables are
in "Measured results" below.

## Real output example

```text
$ nottra-quant risk
protection config: C:\Users\anelk\Desktop\nottra-quant\configs\protection.json
state file: C:\Users\anelk\Desktop\nottra-quant\paper\protection_state.json
  limit max_daily_loss_pct: 0.02
  limit max_drawdown_pct: 0.15
  limit max_data_age_minutes: 90
  limit max_gap_minutes: 90
  limit max_open_positions: 1
  limit max_stake_pct: 0.2
  limit unstable_stake_factor: 0.5
  limit max_single_asset_pct: 0.4
  limit max_total_exposure_pct: 1.0
  limit max_leverage: 1.0
  limit breaker_reduce_pct: 0.05
  limit breaker_stop_pct: 0.1
  limit breaker_hysteresis_pct: 0.02
  limit kill_switch_cooldown_hours: 24
peak equity 198.66, last equity 198.26, day 2026-12-12
daily loss 0.20%, drawdown 0.20%
entries allowed
```

Latest daily forward register line (`reports/block11_forward.jsonl`):

```json
{"date": "2026-12-12", "recorded_at": "2026-12-12T12:47:31.761098+00:00", "weights": {}, "portfolio_value": 10000.0, "equity": 10000.0, "cash_weight": 1.0, "rebalance": true, "config": {"ma_days": 200, "mode": "risk_parity", "cost_per_side": 0.0015}, "signal_date": "2026-12-12", "asset_prices": {"AAPL": 338.6499939, "BNB": 449.66, "BTC": 47639.77, "EFA": 98.44000244, "ETH": 1463.66, "GLD": 340.79000854, "GOLD": 3743.69995117, "IWM": 263.25, "MSFT": 439.91000366, "OIL": 77.19999695, "QQQ": 640.57000732, "SILVER": 43.29199982, "SOL": 57.93, "SP500": 7066.16992188, "SPY": 705.28997803, "TLT": 81.77999878, "XRP": 0.7825}, "price_as_of": {"AAPL": "2026-12-11", "BNB": "2026-12-12", "BTC": "2026-12-12", "EFA": "2026-12-11", "ETH": "2026-12-12", "GLD": "2026-12-11", "GOLD": "2026-12-11", "IWM": "2026-12-11", "MSFT": "2026-12-11", "OIL": "2026-12-11", "QQQ": "2026-12-11", "SILVER": "2026-12-11", "SOL": "2026-12-12", "SP500": "2026-12-11", "SPY": "2026-12-11", "TLT": "2026-12-11", "XRP": "2026-12-12"}}
```

## What it does / does not do

- **Does:** download public Coinbase candles (no API key), backtest and
  walk-forward strategies with fees and slippage, run a Freqtrade dry-run
  (paper) bot, protect paper capital with daily-loss/drawdown/stake limits,
  propose trades through a 3-filter agent that a human approves, and show
  measured numbers on a dashboard at `127.0.0.1`.
- **Does not:** place real orders by itself, promise returns, or run
  anywhere but your own machine. Block 14 adds one explicit
  `mode: paper | live` switch (paper by default): the same protections,
  limits and log apply in both modes, and live refuses to start without a
  handwritten confirmation, non-empty local keys and a completed dry-run.
  Real order sending has **not** been tested — there is no account here.

## Documentation

- [Architecture](docs/architecture.md) — components, data flow, modes, CI
- [Decision score](docs/decision-score.md) — the four factors, missing values
- [Risks](docs/risks.md) — measured worst cases, protections, live risks
- [What is not measured](docs/not-measured.md) — declared gaps, honestly
- [Presentation page](docs/index.md) — same numbers, for GitHub Pages
- [CONTRIBUTING.md](CONTRIBUTING.md) · [SECURITY.md](SECURITY.md) ·
  [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) · [NOTICE](NOTICE) ·
  [CREDITS.md](CREDITS.md)

## Quick start

Linux / macOS:

```bash
git clone https://github.com/nottra-dev/nottra-quant.git && cd nottra-quant
./start.sh --skip-tests --skip-data --no-open
```

Measured on 2026-12-12 from an empty WSL folder clone (Python 3.14.4,
`./start.sh --skip-tests --skip-data --no-open`):

```text
==> Checking Python
==> Creating the virtual environment (.venv)
==> Installing dependencies (requirements-dev.txt)
==> Checking the environment (doctor)
==> Starting the dashboard at http://127.0.0.1:8787/ (Ctrl+C to stop)
```

Wall-clock: on that network the downloads ran at roughly 0.5–3 MB/s and
a cold install takes several minutes (largest: a 337 MB package pulled
by freqtrade's xgboost chain on Linux). Honest record of the Block 15
attempts (2026-12-12): two runs in the 1.9 GB `/tmp` tmpfs ran out of
disk (`No space left on device`), and later runs failed on DNS
(`Failed to resolve 'files.pythonhosted.org'`) — the same network failure
the Block 11 note below already records. The step lines above are the
script's own output at each stage; a clean single-run HTTP 200 from an
empty folder on a stable network is **not** claimed here. Re-runs reuse
the venv. Full `./start.sh` (with tests and candle download) takes longer.

## Install in three lines

Linux / macOS:

```bash
git clone https://github.com/nottra-dev/nottra-quant.git && cd nottra-quant
./start.sh
```

Windows (PowerShell):

```powershell
git clone https://github.com/nottra-dev/nottra-quant.git; cd nottra-quant
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

`start.sh` / `start.ps1` check Python (3.12–3.14), create `.venv`, install
dependencies, run `doctor`, download candles, run the tests, and open the
dashboard. They are idempotent: re-run them any time. Options:
`--skip-tests`, `--skip-data`, `--port=8900`, `--no-open`
(PowerShell: `-SkipTests -SkipData -Port 8900 -NoOpen`).
On Linux, if `python3-venv` is missing, `start.sh` bootstraps pip into the
new venv with `get-pip.py`; if it cannot, it stops and tells you the exact
`sudo apt install python3-venv` fix. Verified end-to-end from an empty
folder on Linux/WSL (Block 11): venv created via the `get-pip.py` fallback,
99 packages installed, `doctor` 9/9 OK, dashboard answered HTTP 200 —
15:26 minutes of measured wall-clock from first start to the HTTP 200 (two
DNS failures on `files.pythonhosted.org` restarted pip in between; one
earlier attempt in a 1.9 GB tmpfs `/tmp` ran out of disk). First start
proved the script itself; the resumed runs reused that venv, so a cold
single-run time on a fast network is not measured. On Windows only the
in-repo venv path was exercised, not a clean-folder install.

Manual install, if you prefer:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m nottra_quant.cli doctor
.venv/bin/python -m nottra_quant.cli dashboard
```

## First run

1. `./start.sh` (or the manual commands above) — checks, downloads, tests,
   dashboard.
2. Open <http://127.0.0.1:8787/> (or the port you chose).
3. Run the agent once: `nottra-quant agent` — it writes at most one
   proposal; approve or reject it on the dashboard. Nothing trades alone.

Useful commands:

| Command | What it does |
| --- | --- |
| `nottra-quant doctor` | environment table (Python, deps, disk, data folder, port, network) with a fix per red row |
| `nottra-quant ci` | ruff + full test suite with coverage — the same checks as CI, locally |
| `nottra-quant data` | download public Coinbase candles into the local cache |
| `nottra-quant dashboard [--port 8787]` | local dashboard (127.0.0.1 only) |
| `nottra-quant agent` | one agent cycle: propose (never execute alone) |
| `nottra-quant agent-report` | regenerate `reports/agent.md` from the proposal log |
| `nottra-quant walkforward` | the honest walk-forward study |
| `nottra-quant multiasset` | Block 9: multi-asset trend vs BTC buy & hold |
| `nottra-quant multiasset-risk` | Block 10: risk-first variants, walk-forward, bootstrap |
| `nottra-quant forward-paper` | Block 11/13: frozen risk parity in forward paper trading; one daily JSONL line in `reports/block11_forward.jsonl` (date, weights, asset prices, equity), monthly rebalance, anti-duplicate per day |
| `nottra-quant notify-test` | Block 13: send a test phone alert via public ntfy.sh (no account/key), measure POST + arrival time; the event always stays in `reports/notifications.jsonl` |
| `nottra-quant strategies` | the strategy lab behind the dashboard switches |
| `nottra-quant live-feed` | watch the live websocket feed for a few seconds |

## Reading the dashboard

All values are measured or say they are unavailable. The page refreshes
every 5 seconds and shows its last-update time.

- **Price** — BTC/USD. Normally from the public Coinbase websocket
  (`coinbase-ws`); if the feed drops it falls back to REST and *says so* in
  the source line. The **Live feed** card shows the connection state, the
  time of the last tick received, the exchange timestamp of that tick, and
  the latency measured as *local receive time − exchange event time*.
- **Risk** — paper equity, peak, drawdown and daily loss against the limits
  in `configs/protection.json`. Amounts are USD paper ("euro" in the UI is
  the USD paper amount, stated on the page; no exchange rate is invented).
- **Process health** — whether the dry-run process is alive, and whether
  the numbers are stale. A dead process turns the card to "values are old,
  not live" instead of pretending.
- **Open positions / agent proposals** — paper positions and the agent's
  proposals with their filters (risk, strategy, consensus). Approving a
  proposal runs it in the paper broker; rejecting asks for a reason, which
  is kept in the log.
- **Risk limits** — editable with confirmation and the local token
  (`paper/dashboard_token.txt`, never commit it). Every write needs the
  token; reads do not.

## Measured results (no promises)

**Project promise (Block 11).** This project measures strategies honestly
on paper with real costs and states plainly when nothing beats holding BTC.
It has shown: single-asset BTC strategies at 1h/4h/1d lose to buy & hold
after costs (Blocks 6–8); the Block 9 multi-asset trend (+395.90%) does not
beat BTC buy & hold (+471.91%) on raw return, but cuts drawdown from
-73.05% to -32.70% and raises Sharpe from 0.68 to 0.80. Block 10 risk-first
variants still do not pass the pre-declared risk rule in
`reports/acceptance-rule.md`: risk parity is best on Sharpe (0.92) and cuts
drawdown to about two fifths of BTC (-28.38% vs -73.05%), but returns
+267.01%, below the 80% floor. Block 11 froze that risk parity configuration
(no new variants, no threshold moved after seeing results) and stress-tested
it: at costs 0.05%/0.15%/0.30% per side, dropping each asset in turn (9
trials), starts in 2019/2020/2021, a one-month delayed signal, and a 40%
single-asset cap, every trial stays positive with positive Sharpe
(`reports/block11-robustness.md`) — nothing breaks. The same frozen
configuration now runs in forward paper trading: the first real point
(2026-12-12) is 100% cash at 10,000.00 paper USD because all 9 assets trade
below their 200-day average today; the daily register is
`reports/block11_forward.jsonl`. No return is promised. Past paper results
predict nothing. It has **not** shown a reliable way to beat holding BTC on
raw return.

From `reports/strategy_lab.json` (walk-forward, fees and slippage included):

| Strategy | Trades | Total return |
| --- | --- | --- |
| Buy & hold (reference) | 8 | **+5.99%** |
| TrendH4 | 67 | +1.02% |
| MeanRevTime | 81 | +0.95% |
| TrendD1 | 33 | −4.98% |
| TrendContext | 170 | −8.42% |
| RelativeMomentum | 159 | −14.24% |
| BreakoutVol | 269 | −17.44% |
| TrendH1 | 279 | −27.57% |

No strategy beats buy-and-hold after costs on this study.

Block 6 reported TrendH4 + regime filter at +7.49%, but that filter removed
trades after the fact. Block 7 measured it properly, at entry inside the
simulation (`reports/block7-trendh4.md`, same folds, fees included):

| Variant | Trades | Wins | Net return | Max drawdown |
| --- | --- | --- | --- | --- |
| TrendH4 plain | 67 | 23 | +1.02% | 8.57% |
| TrendH4 + regime (at entry) | 51 | 18 | +0.81% | 8.00% |
| Buy & hold | 8 | 4 | +5.99% | 18.41% |
| TrendH4 + regime, out-of-sample 2022 | 9 | 5 | +5.60% | 3.73% |
| Buy & hold, out-of-sample 2022 | 2 | 2 | +11.62% | 0.00% |

The advantage disappeared when measured at entry, out-of-sample TrendH4
with the filter (+5.60%) trails buy & hold (+11.62%), and small changes to
the regime parameters turn the result negative (ATR window 7: −5.18%,
volume ratio 0.8: −6.79%). With only 51 trades in-sample and 9
out-of-sample, the result is also too small to trust. The filter stays off.

This strategy does **not** guarantee future returns, outperformance of
buy-and-hold, or protection against losses; past paper results predict
nothing. This is research tooling, not financial advice.

Block 9 (multi-asset trend: each asset held only above its 200-day average,
equal weights, monthly rebalance, 0.15%/side on every weight change, no
lookahead) on the same window for everyone, 2019-09-30 to 2026-12-12
(`reports/block9-multiasset.md`, data saved in `user_data/universe/` with
source and download date in `manifest.json`; crypto via Coinbase public
candles, gold/silver/oil/S&P 500 via Yahoo Finance chart API free — Stooq
returns 404 from this network, measured and declared):

| Variant | Net return | Max drawdown | Sharpe | Changes |
| --- | --- | --- | --- | --- |
| Multi-asset trend (all 9) | +395.90% | -32.70% | 0.80 | 344 |
| Equal-weight buy & hold (all 9) | +493.71% | -39.86% | 0.83 | 9 |
| Multi-asset trend (crypto only) | +635.62% | -54.13% | 0.70 | 108 |
| BTC buy & hold | +471.91% | -73.05% | 0.68 | 2 |

It loses to BTC buy & hold on the full window and in the first half
(+178.52% vs +241.83%); in the second half it is ahead (+90.37% vs +66.81%)
but the full window still loses, equal-weight buy & hold beats it overall,
and no MA/rebalance/cost robustness row beats BTC buy & hold. Drawdown is
much smaller (-32.70% vs -73.05%) but return is not higher. Verdict: stays
in the laboratory; it does not pass `reports/acceptance-rule.md`.
88 monthly rebalances (about 44 per half) — a moderate sample, declared.

Block 10 (risk first: Sharpe and Calmar after costs, return floor 80% of
BTC, rule written before measurement in `reports/acceptance-rule.md`;
walk-forward 3 years / 1 year stepped yearly; bootstrap 1,000 resamples,
seed 20261212; `reports/block10-risk.md`):

| Variant | Net return | Max drawdown | Sharpe [95% interval] | Calmar | Rebalances |
| --- | --- | --- | --- | --- | --- |
| BTC buy & hold | +471.91% | -73.05% | 0.68 [-0.05, 1.41] | 0.38 | 88 |
| Base MA200 | +394.09% | -32.70% | 0.79 | 0.76 | 88 |
| Volatility control 15% | +95.68% | -13.35% | 0.78 | 0.73 | 88 |
| Volatility control 25% | +191.98% | -21.12% | 0.80 | 0.76 | 88 |
| Risk parity | +267.01% | -28.38% | 0.92 | 0.70 | 88 |
| Absolute momentum | +299.70% | -35.34% | 0.71 | 0.60 | 88 |

Best risk-adjusted result is risk parity on Sharpe (0.92, 95% interval
[0.22, 1.66]; halves 1.00 and 0.90 against BTC 0.81 and 0.54; walk-forward
pooled Sharpe 1.43 against BTC 0.96), but its return (+267.01%) is below
the 80% floor (377.53%), so it does not pass and stays in the laboratory.
Volatility control cuts drawdown most (-13.35% at 15%) but returns least.
No variant beats BTC on raw return.

Block 11 (config frozen before measurement: MA200, risk parity, costs
0.15%/side base; `reports/block11-robustness.md`): all 18 stress trials —
costs 0.05/0.15/0.30% per side, each of the 9 assets dropped in turn,
starts in 2019/2020/2021, signal delayed one month, 40% single-asset cap —
stay positive with positive Sharpe: worst case is dropping GOLD (Sharpe
0.62, -43.85% drawdown, +190.99%) and delaying one month (Sharpe 0.71,
-36.35%, +209.37%); no trial breaks. The 40% cap changes little (Sharpe
0.83, -31.87%, +258.73% vs base 0.92, -28.38%, +267.01%). Forward paper
trading started 2026-12-12 with real data (`nottra-quant forward-paper`):
100% cash, 10,000.00 paper USD, because all 9 assets are below their
200-day average today. It stays in the laboratory and is not promoted.

Block 12 worst cases, plain words (out of sample, second half of the
window, 2023-05-07 to 2026-12-12, costs included;
`reports/block12-profiles.md`): the aggressive profile would have lost
32.71% in 6 months (1.5x leverage, worst single month -23.19%); the
balanced profile would have lost 20.79% in 6 months; the prudent profile
would have lost 24.27% in 7 months. With the three-level circuit breaker
the same aggressive run loses 19.22% maximum instead of 32.71% — measured,
not promised. Dashboard: Stato page with equity, variations, positions
with stop/target distances, real-time price with REST fallback declared,
true Start/Pause/Resume/Emergency-stop controls and one switch per
protection. One decision score joins regime, news, sentiment and risk
parity; it describes conditions now and never claims to predict the future.
No return is promised.

## Cosa fa / cosa non fa / cosa non è ancora misurato (Block 13)

| Cosa fa | Cosa non fa | Cosa non è ancora misurato |
| --- | --- | --- |
| Punteggio di decisione con fattore news RSS vero (fonte CoinDesk/Cointelegraph + ora) e fattore risk parity vero dai dati del paper; fattore mancante dichiarato "non disponibile", mai bloccante | Non fa trading reale, non usa chiavi exchange, non promette rendimenti, non dice di prevedere il futuro; le protezioni possono solo fermare o ridurre, mai aprire | Se il feed RSS o i dati risk parity mancano in un ciclo, il fattore resta dichiarato non disponibile (comportamento voluto, misurato nei test) |
| Avvisi sul telefono via ntfy.sh pubblico (argomento `nottra-quant-ahsen-alerts-9f3k2`, no account/chiave) su aperture/chiusure paper, protezioni scattate e cambi di livello del breaker; ogni evento resta in `reports/notifications.jsonl` con esito inviato/non inviato | Non lascia mai perdere un evento in silenzio: se ntfy non risponde la dashboard scrive "avviso non inviato" | L'arrivo sul telefono dipende dalla rete e dall'app ntfy: `notify-test` misura POST e arrivo via flusso pubblico quando possibile; senza app installata l'arrivo non è misurabile da qui |
| Registro forward giornaliero automatico: `nottra-quant forward-paper` (data, pesi, prezzi asset, patrimonio, anti-duplicato del giorno) + attività pianificata Windows `NottraQuant-ForwardDaily` creata da `scripts/register_forward_task.ps1` (08:05, verifica con `Get-ScheduledTask`) | Non è un servizio cloud: gira solo sul PC locale quando è acceso/in standby con StartWhenAvailable | Su questo PC l'attività è stata creata e verificata con `Get-ScheduledTask`; esecuzioni future non ancora osservate (il primo punto automatico sarà dopo la prossima esecuzione delle 08:05) |
| Dashboard: pannelli **Avvisi** (ultimi avvisi, esito, ora) e **Registro forward** (ultimo punto; avviso se >2 giorni) | La dashboard resta su 127.0.0.1, sola lettura senza token | Screenshot del pannello Avvisi in `docs/dashboard-block13-avvisi.png` (da server reale locale) |

## Paper or live (Block 14) — one version, paper by default

Stay in paper: leave `"mode": "paper"` (or omit the field — missing means
paper) and `"dry_run": true` in `configs/paper.json`, keys empty. Check the
gate any time with `nottra-quant mode`.

Go live (your own account, your own keys, your risk):

1. Copy `configs/config.example.json` to `configs/live.local.json`
   (git-ignored, never commit it) and put **your** exchange key/secret
   there. Empty values here are intentional: no secret in the repo.
2. Complete a dry-run first, then record it: `nottra-quant mode --dryrun-done`.
3. By hand (not from the dashboard), write the exact sentence
   `I understand this uses real money` into `paper/LIVE_CONFIRMATION.txt`
   (also git-ignored).
4. Switch intent from the dashboard (mode banner, PAPER green / LIVE red;
   the switch needs the local token and the same sentence typed) or CLI:
   `nottra-quant mode --switch live --confirm-text "I understand this uses real money"`.
   The switch only records intent: start/execution re-check all gates.
5. Verify with `nottra-quant mode` (`can_go_live: True`, no blockers)
   before any start.

The same ProtectionGuard, limits and decision log run in paper and live;
tests prove a tripped protection or a failed gate blocks the order at
execution time. Protections can only stop or reduce, never open.

**Not measured:** sending real orders was not collauded by us because
there is no funded account here; the paper broker is the execution engine
in this code, and a real Freqtrade live adapter must pass the same gate
(`assert_live_allowed`) before any order path. Freqtrade may change its
API between versions — results and behaviour are version-specific.

## Prima di usare soldi veri

- Parti con poco: una somma la cui perdita totale accetti in anticipo.
- Controlla fee e slippage reali dell'exchange, non quelli del paper.
- Verifica che il simbolo esista sull'exchange e sia quello che credi.
- Tieni il kill switch (Stop di emergenza in dashboard) a portata di mano
  e provalo in paper prima.
- Resta in paper finché non hai completato un dry-run intero.

## Before using real money

- Start small: an amount whose total loss you accept in advance.
- Check the exchange's real fees and slippage, not the paper ones.
- Verify the symbol exists on the exchange and is the one you think it is.
- Keep the kill switch (Emergency stop on the dashboard) within reach and
  rehearse it in paper first.
- Stay in paper until you have completed a full dry-run.

## Architecture

```
                public sources (read-only, no keys)
   Coinbase candles/REST ──┐   Coinbase websocket ──┐   Fear&Greed / funding ──┐
                           │                        │                          │
                           ▼                        ▼                          ▼
   ┌──────────────────────────────────────────────────────────────────────────────┐
   │CLInottra-quant (nottra_quant/)                                                │
   │  data.py        candles download + integrity audit                           │
   │  signals.py     pure entry/exit logic (trend, mean reversion, buy&hold)      │
   │  regime.py      calm/unstable market filter                                  │
   │  context.py     Fear&Greed + funding (public)                                │
   │  lab/strategies walk-forward + strategy lab -> reports/*.json                │
   │  protection.py  daily-loss / drawdown / stake limits, kill switch            │
   │  paper.py       deterministic paper broker (fees, slippage, stops)           │
   │  agent.py       signals -> 3 filters -> proposal -> human approval -> paper  │
   │                 memory of measured results (paper/agent_memory.json)         │
   │  livefeed.py    websocket ticker, reconnect backoff, measured latency,       │
   │                 REST fallback (declared in the decision log)                 │
   │  dashboard.py   127.0.0.1 dashboard: read API + tokened writes               │
   │  doctor.py      environment checks with a fix per red row                    │
   │  decisions.py   SQLite decision + protection log                             │
   │  files.py       atomic JSON/text writes (no half-written state)              │
   └──────────────────────────────────────────────────────────────────────────────┘
        │ writes (paper/ — git-ignored)          │ reads
        ▼                                        ▼
   paper broker state, proposals, memory,   dashboard reads measured values;
   risk snapshot, dashboard token           "non disponibile" when missing
```

Freqtrade (`strategies/`) runs the dry-run bot against the same cached
candles; it is used unmodified as a dependency (GPL-3.0 — see *Licenses*).

## Adding a strategy

1. Put the entry/exit logic in `nottra_quant/signals.py` next to the existing
   ones (pure functions over a dataframe — see `trend_entry`).
2. Add a thin Freqtrade strategy in `strategies/` that calls it.
3. Add the defaults next to `TREND_DEFAULTS` / `MEANREV_DEFAULTS`.
4. Run `nottra-quant strategies` — the lab measures it on the same folds
   (fees and slippage included) and the dashboard switch appears from
   `reports/strategy_lab.json`.
5. Add a test: signals on a truncated frame must not change (no lookahead).

See `examples/` for ready-made configuration profiles, and
`CONTRIBUTING.md` for the local `ci` check before opening a pull request.

## Configuration examples

`examples/` holds three separate profiles:

- `research-only.json` — backtests/walk-forward, no bot, no dashboard.
- `paper-agent.json` — dry-run bot + agent proposals + dashboard.
- `dashboard-only.json` — dashboard without any trading process (read-only
  view of whatever state already exists).

Copy the nearest one to `configs/` and adapt it; `configs/protection.json`
holds the risk limits.

## Declared limits

- Paper by default. Live needs the handwritten confirmation, local
  non-empty keys and a completed dry-run; real order sending is not
  measured (no account here) and Freqtrade may change its API.
- One pair in the live feed (BTC-USD) and one position in the paper broker.
- The agent's entry needs its signals *and* a human approval; a proposal is
  never executed automatically.
- Live latency is the difference between the exchange event time and your
  local receive time (clock skew included) — measured, not estimated, and
  not a network-speed claim.
- Dashboard binds `127.0.0.1` only; writes need the local token.
- The walk-forward study covers the downloaded candles only; results are
  period-specific and version-specific (Freqtrade is pinned).
- No strategy in the lab beats buy-and-hold after costs (table above).

## Licenses

This project's own code is MIT (see `LICENSE`). Freqtrade 2026.11 is used
unmodified as a dependency under GPL-3.0; the combined work including
Freqtrade is distributed under GPL-3.0. See `CREDITS.md` for the full list.
Market data belongs to Coinbase and is used under its API terms; cached
candles are not committed.

See `SECURITY.md` for how to report a problem, and `CONTRIBUTING.md` to
contribute.
