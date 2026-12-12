# Nottra Quant

A local, **paper-only** crypto research and trading simulator. It downloads
public candles, studies strategies honestly (walk-forward, fees, slippage),
runs a dry-run bot that never touches real money, and shows everything on a
local dashboard. An agent proposes trades; a person approves them. No keys,
no real orders, nothing leaves your machine except public read-only market
data requests.

> **This project does not promise profits.** On the data studied so far, no
> tested strategy beats buy-and-hold after costs (see "Measured results"
> below). The point is to measure honestly, not to sell a strategy.

## What it does / does not do

- **Does:** download public Coinbase candles (no API key), backtest and
  walk-forward strategies with fees and slippage, run a Freqtrade dry-run
  (paper) bot, protect paper capital with daily-loss/drawdown/stake limits,
  propose trades through a 3-filter agent that a human approves, and show
  measured numbers on a dashboard at `127.0.0.1`.
- **Does not:** place real orders, hold keys or deposits, promise returns,
  or run anywhere but your own machine. There is no live-trading code path.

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

**Project promise (Block 10).** This project measures strategies honestly
on paper with real costs and states plainly when nothing beats holding BTC.
It has shown: single-asset BTC strategies at 1h/4h/1d lose to buy & hold
after costs (Blocks 6–8); the Block 9 multi-asset trend (+395.90%) does not
beat BTC buy & hold (+471.91%) on raw return, but cuts drawdown from
-73.05% to -32.70% and raises Sharpe from 0.68 to 0.80. It has **not** shown
any reliable way to beat holding BTC on raw return, and Block 10 risk-first
variants (volatility control, risk parity, absolute momentum) still do not
pass the pre-declared risk rule in `reports/acceptance-rule.md` (risk parity
is best on Sharpe at 0.92 but returns +267.01%, below the 80% floor). No
return is promised. Past paper results predict nothing.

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

- Paper only. There is no order path to any exchange.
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
