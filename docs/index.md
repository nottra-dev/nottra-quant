# Nottra Quant — honest paper-trading research

Nottra Quant is a local simulator and research lab for crypto strategies.
It downloads public candles, measures strategies with fees and slippage,
runs a dry-run bot that never touches real money, and shows every number
on a local dashboard. An agent proposes trades; a person approves them.

> This project does not promise profits. On the data studied so far, no
> tested strategy beats buy-and-hold after costs. See the numbers below.

## What it does

- Downloads public Coinbase candles (no API key), backtests and
  walk-forwards strategies with fees and slippage.
- Runs a Freqtrade dry-run (paper) bot and a deterministic paper broker.
- Protects paper capital with daily-loss, drawdown, stake and leverage
  limits, a three-level circuit breaker and a kill switch.
- Proposes trades through a 3-filter agent that a human approves; one
  decision score joins regime, news, sentiment and risk parity and
  describes conditions now — it never claims to predict the future.
- Sends phone alerts via public ntfy.sh and keeps a daily forward
  register of the frozen risk-parity configuration.

## What it does not do

- It does not place real orders by itself, hold deposits, or promise
  returns. Paper is the default (`mode: paper`).
- Live mode needs a handwritten confirmation file, API keys only in the
  git-ignored `configs/live.local.json`, and a completed dry-run. Real
  order sending has not been tested — there is no funded account here.
- Protections can only stop or reduce. They never open a position.

## Measured numbers (2026-12-12, costs included)

From the committed reports — no strategy is promoted and none beats
buy-and-hold on raw return:

| Study | Result |
| --- | --- |
| BTC buy & hold, common window (reference) | +471.91%, Sharpe 0.68, max drawdown -73.05% |
| Multi-asset trend MA200 (Block 9) | +395.90%, Sharpe 0.80, max drawdown -32.70% |
| Risk parity, inverse volatility (Block 10) | +267.01%, Sharpe 0.92, max drawdown -28.38% — below the 80% return floor, stays in the laboratory |
| Profiles out of sample, second half (`reports/block12-profiles.md`) | Prudent +81.11% / Sharpe 0.93 / DD -24.27%; Balanced +70.16% / 0.90 / -20.79%; Aggressive +116.37% / 0.90 / -32.71% |
| Aggressive with the circuit breaker | Max loss 19.22% instead of 32.71% over the same worst stretch — measured, not promised |
| Strategy lab walk-forward (`reports/strategy-lab.md`) | Buy & hold +5.99%; every tested strategy trails it after costs |

Test suite and coverage at the last local `ci` run: 770 passed, 3 skipped,
0 failed, coverage 82.07% (gate 80%). GitHub CI runs the same checks; see the
badge in the repository README.

## Block 53: final review

The final review checked the whole project with proof next to every number:
full `ci`, bug hunt across Python modules, CLI, local dashboard (port 8795)
and the 10 public pages, real screenshots at 390/768/1440 px, data and source
on every page and report, then rebuild and republish on Vercel. Fixes:
placeholder `None`/`non misurato%` in reports, hardcoded dates, dashboard
Robustezza API from 32.6 s to 0.011 s (reads `reports/block52.json`), plain
message on full disk during `site-build`, one dashboard port (8795; 8787 on
this PC belongs to another app), mobile overflow on `/risultati` and on the
Robustezza table, larger tap targets on table sort buttons, shared source
and date footer on all pages, and `non misurato` instead of `n/d`. New open
data: `site/scanner51.csv` (29 markets, source and time per row). Details:
[Roadmap](roadmap.md) and `reports/block53.md`. No return is promised.

## Block 54: open data, change log, checks page, English

- **Compact public JSON**: `site/scanner51.json` (29 markets, 16,895 bytes)
  and `site/risultati.json` (17 real fields), with date, source and
  `non misurato` / `not measured` where a value is missing (no `null`).
- **Change vs previous run**: site and dashboard show new markets, exits,
  score and signal changes against `reports/block51_previous.json`, saved
  automatically before each new scan. If no previous scan exists, the page
  says so clearly instead of inventing differences.
- **Checks page** (`/verifiche`): reads `reports/last_ci.json` and
  `reports/site_checks.json` (real HTTP checks, 21/21 pages at 200) and shows
  the real numbers: date, command, tests passed/skipped/failed, coverage.
  Missing file -> `non misurato`.
- **English pages**: 7 main pages under `site/en/` (Scanner, How it works,
  Results, Transparency, Limits, Robustness, Why not 85%) with Italiano /
  English switch and the same numbers as the Italian pages.
- **No forecasts, no promised returns**: roadmap rule added; proposals that
  ask for forecasts or promised returns are discarded and written as such.
- CI: ruff clean, 770 passed, 3 skipped, 0 failed, coverage 82.07%.
  Screenshots: `docs/block54/` (57 PNG). Details: `reports/block54.md`.

## Start in three lines

```bash
git clone https://github.com/nottra-dev/nottra-quant.git && cd nottra-quant
./start.sh
```

Windows (PowerShell):

```powershell
git clone https://github.com/nottra-dev/nottra-quant.git; cd nottra-quant
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

Then open <http://127.0.0.1:8795/>. Docs: [Architecture](architecture.md),
[Decision score](decision-score.md), [Risks](risks.md),
[What is not measured](not-measured.md), [Roadmap](roadmap.md). Code and full history:
<https://github.com/nottra-dev/nottra-quant>.


## Block 18 extended universe

Eight declared ETF/stock instruments (SPY, QQQ, IWM, EFA, TLT, GLD,
AAPL, MSFT) with daily Yahoo closes join the crypto universe in
`configs/extended_universe.json`; the dashboard's "Universo esteso"
section shows price, last-data date and stale flag (daily data, not
intraday: mind US timezone and market close). Out-of-sample comparison
with the same Block 12 window and costs: `reports/block18-extended.md`
— the full universe lowers return but also drawdown versus crypto only,
on all three profiles. No promise of return.


## Block 19 walk-forward (does the agent learn?)

Honest rolling walk-forward (12-month estimation, 3-month test, 3-month
step) on the Block 18 full universe, same costs (0.15%/side). The
candidate grid and the selection rule were declared before measuring
(`reports/block19-preregistration.md`): 12 candidates, Sharpe on
estimation only, test data never used to fit (`tests/test_block19.py`:
corrupting the future cannot change the pick, and fold results are
recomputed by hand). **Measured: walk-forward does not beat the fixed
parameters** (+42.64% / Sharpe 0.75 versus +49.92% / 0.85 for fixed
MA200 cap 40%; 0 of 24 folds won), so it is not activated — the switch
`configs/walkforward_switch.json` is `enabled: false` with the reason.
Per-fold register: `reports/block19-register.md`. Dashboard:
"Apprendimento walk-forward" section, API `/api/block19`, screenshot
`docs/dashboard-apprendimento.png`. No promise of return.


## Block 20 guardians (no silent failure)

`nottra-quant guardians` runs six checks — the two Windows tasks
(`NottraQuant-ForwardDaily` 26 h limit, `NottraQuant-WeeklySunday` 8 days),
the forward register (today's point and holes, with numbers), the live
price (missing or errored source declared, never invented), the daily
cached data (7-day stale threshold) and disk space (fault under 1 GB) —
prints one ok/attenzione/guasto line each plus an overall verdict, and
sends one ntfy phone alert per fault per day (register:
`reports/guardian_alerts.json`). `--json` feeds the dashboard
"Guardiani" section (API `/api/guardians`, screenshot
`docs/dashboard-guardiani.png`). First real run on this PC declared the
daily task never-run fault and sent one alert; the other five checks
were ok. No promise of return.

## Block 21: both guardian faults closed on this PC

Manual run of `NottraQuant-ForwardDaily` on this PC: result 0, real last
run time (2026-12-12 21:01:32 local). The first attempt wrote no new
point — cause in `forward.py`: the point date came from the last cached
close, so later-day runs were rejected as duplicates. Fixed: point date
= run day (UTC), `signal_date` and per-asset `price_as_of` declared,
equity carries forward with the previous weights (0.15%/side turnover
cost), never a silent reset to 10000. Today's point: 2026-12-12, equity
10000.0, weights {} (cash 1.0 — all 9 frozen assets below MA200).
Trigger check: StartBoundary `08:05+01:00` (W. Europe); next run
2026-12-13 08:05 local = 07:05 UTC. No one-hour error.

Three Windows tasks on this PC (check with `Get-ScheduledTaskInfo`):
`NottraQuant-ForwardDaily` (daily 08:05, forward point),
`NottraQuant-WeeklySunday` (Sunday 20:00, weekly report),
`NottraQuant-GuardiansDaily` (daily 08:10 and 20:10, the six checks +
phone alert on fault; `scripts/register_guardians_task.ps1`). First
manual guardians-task run: Ready, result 0, next 2026-12-13 08:10 local.
Afterwards: six ok lines, overall ok, exit 0. Dashboard "Guardiani"
lists the three tasks; `/api/guardians` includes `scheduled_tasks`.


## Block 56: stop/target, signal table, live.json with real Kraken candles, intraday chart

`nottra_quant/signal_stop_target.py` computes per signal the stop (ATR(14) with k=1.5 or structure) and targets TP1=1R and TP2=2R, with `missing_reason` for missing data. `nottra_quant/signal_table.py` renders the signal table with simbolo/stato filters and writes "not misurato" for missing values. `nottra_quant/live_intraday.py` (with `scripts/gen_live_intraday.py`) builds `reports/live_intraday.json` from the public Kraken OHLC API: time frames 1m/5m/15m/1h; BTC, BNB, ETH, GOLD, SOL, XRP have real candles (500 each), SILVER, GLD and stocks are "not reachable". `nottra_quant/intraday_chart.py` (with `scripts/gen_chart_pages.py`) generates `site/grafico_intraday.html` and `site/en/grafico_intraday.html`, a standalone canvas chart with zoom, mirino, stale-file warning and entry/stop/TP1/TP2 lines when a signal is passed. Report: `reports/block56.md`. The chart is not yet wired into the local dashboard (port 8795).


## Block 56: stop/target, signal table, live.json with real Kraken candles, intraday chart

`nottra_quant/signal_stop_target.py` computes per signal the stop (ATR(14) with k=1.5 or structure) and targets TP1=1R and TP2=2R, with `missing_reason` for missing data. `nottra_quant/signal_table.py` renders the signal table with simbolo/stato filters and writes "not misurato" for missing values. `nottra_quant/live_intraday.py` (with `scripts/gen_live_intraday.py`) builds `reports/live_intraday.json` from the public Kraken OHLC API: time frames 1m/5m/15m/1h; BTC, BNB, ETH, GOLD, SOL, XRP have real candles (500 each), SILVER, GLD and stocks are "not reachable". `nottra_quant/intraday_chart.py` (with `scripts/gen_chart_pages.py`) generates `site/grafico_intraday.html` and `site/en/grafico_intraday.html`, a standalone canvas chart with zoom, mirino, stale-file warning and entry/stop/TP1/TP2 lines when a signal is passed. Report: `reports/block56.md`. The chart is not yet wired into the local dashboard (port 8795).
## Block 58: orderflow, footprint e volume profile/TPO con trade veri

`nottra_quant/trades.py` scarica trade reali pubblici da Kraken (Trades, XBTUSD, lato aggressore b/s, nessuna stima): 1005 trade, copertura ~15 minuti. `nottra_quant/footprint.py` calcola il footprint per candela (volume buy/sell per livello, delta, cumulative delta, delta a chiusura, squilibri >=3:1, stacked, assorbimento, divergenza). `nottra_quant/volume_profile.py` calcola volume profile (POC, VAH, VAL, HVN, LVN, value area 70%) e TPO a lettere (30 min, initial balance, estensione, doppia distribuzione), sessioni in Europe/Rome con weekend crypto incluso. Pagine pubbliche IT/EN: `site/footprint.html`, `site/en/footprint.html` (canvas footprint + volume profile + TPO, legenda, pannello "come si legge", auto-refresh 60s, avviso stale) con dati in `site/footprint.json` (schema `footprint/v1`). Test: `tests/test_block58_trades.py`, `tests/test_block58_footprint.py`, `tests/test_block58_volume_profile.py` (22 passed). CI: 834 passed, 2 skipped, 0 failed, coverage 82.52%. Report: `reports/block58.md`.

## Block 57: libreria indicatori (815 indicatori misurabili)

`nottra_quant/indicators.py` (motore a funzioni pure su `Series`, nessuna dipendenza nuova; funzioni del Block 36 ripristinate) e `nottra_quant/indicator_catalog.py` con 818 record: 815 indicatori misurabili (trend 558, momentum 207, volatilita 26, volume 10, statistiche 14) e 3 record orderflow (OrderFlowDelta, NetVolume, VolumeDelta) marcati "non misurato". Test: `tests/test_block57_indicators.py`, 7 passed. Prestazioni misurate su 500 candele BTC 1h: 815 indicatori in 405.759 ms, catalogo intero 410.259 ms, memoria di picco 97072 byte (`reports/block57_perf.json`). Documentazione: `docs/indicatori.md`. Pagine pubbliche IT/EN: `site/indicazioni.html`, `site/en/indicazioni.html` (ricerca, filtri per categoria, grafico canvas); dashboard locale: rotte `/indicazioni` e `/en/indicazioni`. Report: `reports/block57.md`.

## Blocco 60 (2026-12-20)

Fast backtest engine (`nottra_quant/backtest_fast.py`), 125.18 ms per
10.000 candele, 10 test verdi. Public strategy comparison at
`site/confronto.html` fed by `site/backtest_results.json` (9 rows,
BTC 1d). Dashboard strategy lab at `/api/backtest`.

## Blocco 61 (2026-12-20)

Agent score, paper account 100.000$, confronto pubblico, bozze lancio. Solo paper trading.


## Blocco 63 (2026-12-21)

Dashboard semplice e ordinata (`nottra_quant/dashboard_v63.py`): 8 sezioni in ordine fisso, Oggi con 4 riquadri e pulsanti Avvia/Ferma, segnali con filtri, operazioni paper da `/api/paper-ops`, guida in 3 passi, spazio video con poster. `tests/test_block63.py` (8 test) + `tests/test_block28.py` aggiornato. Screenshot 390/768/1440 e zoom 200% in `docs/block63/`. Report: `reports/block63.md`.

## Blocco 62 (2026-12-22)

Animazione 3D della moneta d'oro ₿ per l'intestazione della dashboard. Scena in `scripts/blender/animazione.py` (Blender 5.2.3 LTS): oro PBR con micro graffi, 3 luci, ombre morbide, DOF e motion blur, AgX, loop perfetto (48 frame, 12 fps, 4 s, 12 campioni). Asset in `site/assets/3d/`: `moneta-pc.webm` (990.057 byte), `moneta-pc.mp4` (1.001.816 byte), `moneta-mobile.webm` (674.171 byte), `moneta-mobile.mp4` (655.214 byte), `poster.webp` (52.650 byte). Integrazione in `nottra_quant/dashboard_v63.py` (lazy in requestIdleCallback, sorgente mobile sotto 640 px, pausa fuori vista, `prefers-reduced-motion` solo poster, fallback col poster) e rotta `/assets/` HTTP/1.1 in `nottra_quant/dashboard.py`. Verifica Edge headless 390/768/1440 + zoom 200%: nessun overflow, 0 frame video scartati, FPS rAF 60,11. Guide: `docs/animazione-3d.md`; screenshot in `docs/block62/`; report: `reports/block62.md`.

## Blocco 64 (2026-12-22)

Animazioni leggere allo scroll (solo `opacity` e `transform`, `IntersectionObserver`, nessuna libreria esterna) su 22 pagine del sito IT/EN e sulla dashboard, con `prefers-reduced-motion: reduce` che annulla animazioni e mostra tutto subito. Rifinitura design scuro con accento oro. Un solo blocco condiviso in `nottra_quant/design_css.py` (`BLOCK64_SITE_CSS`, `BLOCK64_DASH_CSS`, `BLOCK64_REVEAL_CSS`, `BLOCK64_REVEAL_JS`, `inject_block64`), usato da `site_generator.py`, `site_en.py`, `dashboard_v63.py` e dalle 22 pagine statiche. Verifiche in `reports/block64.md`: Lighthouse mobile/desktop su 23 pagine, FPS allo scroll 60,0-60,5, 390/768/1440 e zoom 200% senza overflow né testi tagliati, axe 0, `tests/test_block64.py` (6 test). Screenshot in `docs/block64/`.

## Blocco 65 (2026-12-23)

Favicon vera (`favicon.ico`, `favicon.svg`, `apple-touch-icon.png`) su 22 pagine IT/EN e dashboard; meta description IT/EN diversa per ogni pagina e per la dashboard; `robots.txt` della dashboard con `Allow: /`; SEO 90 → 100 e best-practices 96 → 100. Dashboard mobile più leggera: script attivo all'avvio 15.563 byte invece di circa 162 KB, script vecchio (circa 148 KB) e dati Segnali/Operazioni caricati solo all'apertura della sezione; 8 sezioni, video 3D e funzioni invariate. Lighthouse dashboard mobile: performance 64 → 92-96, TBT 1.580 → 60-270 ms, richieste 422 → 11 (API 417 → 5), SEO 82 → 100. Verifiche: 23 pagine a 390/768/1440 e zoom 200% senza overflow né tagli, axe 0, 0 errori console, `tests/test_block65.py` (6 test). Screenshot in `docs/block65/`; report: `reports/block65.md`.

## Installazione e avvio (senza Docker)

Requisiti: Python 3.11+, git. Opzionale: Node per Vercel CLI.

```bash
git clone https://github.com/nottra-dev/nottra-quant.git
cd nottra-quant
python -m venv .venv
# Windows
.venv/Scripts/pip install -r requirements.txt
# Linux/macOS
.venv/bin/pip install -r requirements.txt
```

Avvio dashboard locale:
```bash
PYTHONPATH=. .venv/Scripts/python -m nottra_quant.dashboard
# oppure
.venv/Scripts/python -m nottra_quant.cli dashboard
```
Apri http://127.0.0.1:8000

Test:
```bash
.venv/Scripts/ruff check .
.venv/Scripts/pytest -q
```

Errori comuni:
- "ModuleNotFoundError: nottra_quant": imposta `PYTHONPATH=.` prima del comando.
- Porta 8000 occupata: chiudi il processo precedente o cambia porta con `--port`.
- DB decisioni corrotto: la dashboard mostra "Registro decisioni non disponibile" e il pulsante "Spiega".
- Token GitHub scaduto: il push fallisce con "Invalid username or token"; serve un token nuovo.
