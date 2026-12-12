# Architecture

One local process family, no server, no account. The dashboard binds
`127.0.0.1` only; writes need the local token in `paper/dashboard_token.txt`.

```
                public sources (read-only, no keys)
   Coinbase candles/REST ──┐   Coinbase websocket ──┐   Fear&Greed / funding ──┐
                           │                        │                          │
                           ▼                        ▼                          ▼
   ┌──────────────────────────────────────────────────────────────────────────────┐
   │ CLI nottra-quant (nottra_quant/)                                              │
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
   │  mode.py        Block 14 paper/live gate (confirmation, keys, dry-run)        │
   │  notify.py      Block 13 phone alerts via public ntfy.sh, always logged      │
   │  forward.py     Block 13 daily forward register, one point per day            │
   └──────────────────────────────────────────────────────────────────────────────┘
        │ writes (paper/ — git-ignored)          │ reads
        ▼                                        ▼
   paper broker state, proposals, memory,   dashboard reads measured values;
   risk snapshot, dashboard token           "non disponibile" when missing
```

Freqtrade (`strategies/`) runs the dry-run bot against the same cached
candles; it is used unmodified as a dependency (GPL-3.0 — see `../NOTICE`).

## Data flow

1. `data.py` downloads public Coinbase candles into `user_data/data/coinbase`
   (git-ignored, re-downloadable). Block 9's universe (crypto + gold, silver,
   oil, S&P 500 via Yahoo Finance chart API) lives in `user_data/universe/`
   with `manifest.json` stating source and download date per asset.
2. The strategy lab walks forward on the cached candles: parameters are
   picked on a training window only, then measured on a later test window,
   with fees and slippage on both sides. Outputs land in `reports/*.json`.
3. The paper broker (`paper.py`) executes approved proposals with the same
   costs and stops. The ProtectionGuard (`protection.py`) checks every
   entry against the limits in `configs/protection.json` and can only
   stop or reduce — never open.
4. The dashboard reads measured state; a missing value is shown as
   declared unavailable ("non disponibile"), never invented.

## Modes (Block 14)

One code path, `mode: paper | live`, paper by default (missing field means
paper). Live requires three gates, all re-checked at start and at execution:
the handwritten confirmation file, non-empty keys in the git-ignored
`configs/live.local.json`, and a completed dry-run. The same protections,
limits and decision log apply in both modes. The dashboard banner is green
for PAPER and red for LIVE, and switching to live needs the local token
plus the exact confirmation sentence typed. See `../README.md`.

## Tests and CI

`nottra-quant ci` runs ruff + pytest with the 80% coverage gate — the same
checks as `.github/workflows/ci.yml`. Tests that need the local data cache
get small synthetic data from `tests/conftest.py` when the real cache is
missing, so CI and a fresh clone run the same suite. See
[../CONTRIBUTING.md](../CONTRIBUTING.md).
