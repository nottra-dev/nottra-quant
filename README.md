# Nottra Quant

License: **MIT**, copyright 2026 Nottra (see [LICENSE](LICENSE)). Freqtrade is
GPL-3.0. See [Licenses](#licenses).

Repository: **https://github.com/nottra-dev/nottra-quant**

Crypto strategy research with walk-forward validation and paper trading.
This repository measures strategies. It does not sell a result.

Out-of-sample, 4 folds, 2024-02-26 to 2026-02-15, costs included: the trend
strategy returned **-11.15%** over 156 trades and the mean reversion strategy
returned **-2.78%** over 8 trades. **Both active strategies lost money after
costs.** Buy & hold with the whole balance returned +33.85% in the same period.
This is research, not a system to make money. Past results do not guarantee
future results.

Phase 2 adds a learning loop on paper trading. It did not turn a loss into a
gain: the FreqAI model returned **-16.85%** and the trend strategy with a
regime filter returned **-18.33%**. The plain trend rules (-11.15%) and
buy & hold (+10.21% on the same 20% stake) both did better. The numbers are in
[Phase 2](#phase-2-learning-from-paper-trading).

**Paper trading and backtest only.** There is no live trading code, no exchange
order endpoint, and no API key. The Freqtrade configuration runs in `dry_run`
mode and the exchange credentials are empty strings. The author is 17 years old
and cannot trade with real money, so the system is built to stay simulated.

## What it does

- Downloads public 1h candles from Coinbase Exchange (no key) and caches them locally.
- Checks the cache for gaps, duplicates, wrong order and invalid values.
- Compares three strategies: trend following with a volatility filter, mean
  reversion with a regime filter, and buy & hold as the baseline.
- Runs walk-forward validation: parameters are chosen on a training window and
  scored only on a later, non-overlapping test window.
- Applies 0.1% commission per side and 0.05% slippage per side.
- Produces `report.md`, `report.html`, `trades.csv` and an equity chart from the
  trades that Freqtrade recorded out of sample.
- Runs a Freqtrade dry run with a persistent SQLite state, so a paper cycle can
  be inspected after the process stops.
- Logs every paper decision (enter, exit, hold) to SQLite, with the reason and
  the outcome once the trade closes.
- Calibrates the entry signal on past windows only, then checks it on the next
  window, and reports the gate as bad when the gate is bad.
- Trains a small FreqAI model locally and compares it with the fixed rules and
  with buy & hold on the same folds.
- Writes a weekly review from the stored data.
- Refuses entries when a capital limit is hit (daily loss, drawdown, stale data,
  too many positions), and writes the reason to the log.

## Results

<!-- RESULTS_START -->
Out-of-sample only: 4 folds, test windows from **2024-02-26 to 2026-02-15**,
BTC/USDT and ETH/USDT 1h, 0.15% per side after costs, 10,000 USDT start
balance, stake 20% of equity, one position at a time.

| Strategy | Trades | Return | Profit factor | Sharpe | Sortino | Max drawdown | Win rate | Expectancy (USDT) | Exposure |
|---|---|---|---|---|---|---|---|---|---|
| Trend following + volatility filter | 156 | -11.15% | 0.81 | -0.76 | -1.13 | 14.86% | 47.4% | -7.15 | 45.8% |
| Mean reversion + regime filter | 8 | -2.78% | 0.08 | -1.24 | -1.25 | 3.01% | 37.5% | -34.74 | 0.7% |
| Buy & hold baseline (20% stake) | 4 | +10.21% | 2.05 | 0.53 | 0.95 | 8.07% | 75.0% | +255.17 | 100% |
| Buy & hold, whole balance, net fees | 1 | +33.85% | n/a | n/a | n/a | n/a | n/a | n/a | 100% |

Fold by fold, in percent:

| Strategy | Fold 1 | Fold 2 | Fold 3 | Fold 4 |
|---|---|---|---|---|
| Trend following + volatility filter | -0.98 | -1.79 | -3.34 | -5.49 |
| Mean reversion + regime filter | 0.00 | -3.01 | +0.24 | 0.00 |
| Buy & hold baseline (20% stake) | +4.73 | +10.14 | +3.93 | -8.07 |

**Both active strategies lost money after costs in this sample.** The mean
reversion strategy traded only 8 times in two years, so its number says little.
The numbers are in [reports/report.md](reports/report.md) and
[reports/report.html](reports/report.html), the trades in
[reports/trades.csv](reports/trades.csv), the chart in
[reports/equity.png](reports/equity.png).
<!-- RESULTS_END -->

Out-of-sample means out of the parameter search. It does not mean the result
will repeat. If a strategy lost money after costs, the table says so.

## Phase 2: learning from paper trading

The system now learns from paper trading. It stays dry-run: no exchange key, no
order endpoint. It also stays honest. The learning made the result worse, and
the tables say so.

| Out of sample, 4 folds, 2024-02-26 to 2026-02-15 | Trades | Return | Profit factor | Max drawdown |
|---|---|---|---|---|
| Trend following, fixed rules | 156 | -11.15% | 0.81 | 14.86% |
| Trend following + regime gate | 157 | -18.33% | 0.67 | 20.16% |
| FreqAI model | 387 | -16.85% | 0.71 | 20.10% |
| Buy & hold baseline (20% stake) | 4 | +10.21% | 2.05 | 8.07% |
| Buy & hold, whole balance | 1 | +33.85% | n/a | n/a |

**Every active strategy lost money. Buy & hold won. The regime gate made the
trend strategy worse, and the FreqAI model lost more than the fixed rules.**
The full table is in [reports/comparison.md](reports/comparison.md).

### 1. Decision log

`nottra_quant/decisions.py` writes every decision to SQLite: `enter`, `exit` or
`hold`, with timestamp, pair, price, the indicators used, the reason and, when
the trade closes, the outcome in percent. A unique index on (timestamp, pair)
makes the writer idempotent. The log is off by default; `NOTTRA_LOG_DECISIONS=1`
turns it on and `NOTTRA_DECISIONS_DB` sets the file.

A real dry run on 2026-12-10 wrote this log in `paper/decisions.sqlite`:

```
decisions          {enter: 8, exit: 13}
entries_by_outcome {loss: 5, win: 3}
mean_outcome_pct   -0.0199
first_ts           2026-12-10T20:04:00+00:00
last_ts            2026-12-10T20:24:00+00:00
```

### 2. Honest learning loop

`nottra_quant/learning.py`. For every fold:

1. take the entry rule events in the training window only;
2. simulate each one with the same stop (5%), take profit (10%) and holding
   limit (168 candles) as the engine, and label it win or loss;
3. fit a monotone calibrator (pool adjacent violators, 4 bins of the signal
   score) from score to win probability, on the training window only;
4. apply it to the next test window, which is later in time, and compare the
   Brier score with the plain base rate.

No step reads the future. The test window never touches the fit.

Real result from `reports/learning.json`, 8 pair-fold combinations:

- 8 of 8 windows had test events, 9,649 test entries in total;
- the calibrated score beat the base rate in **4 of 8** windows: a coin flip;
- the probability gate at 0.5 kept 2,426 entries that win **28.11%** of the
  time and skipped 7,223 that win **41.95%** of the time.

So the learned gate selects *worse* entries than the ones it throws away. The
repository does not use it to filter entries, and does not claim that it works.

### 3. FreqAI, local and free

`strategies/TrendFreqAI.py` and `freqai_models/NottraGradientModel.py`, a
scikit-learn `HistGradientBoostingRegressor` wrapped for FreqAI. The model
trains on this machine on the training window and predicts the return of the
next 24 candles. The strategy enters when the prediction is above the round trip
cost (0.30%) and the market is calm. No paid API, no key, no remote service.
LightGBM was the first choice; it fails on this machine with
`OSError: libgomp.so.1`, so the model is gradient boosting from scikit-learn.

`configs/freqai.json` holds the settings: 270 training days, 180 backtest days,
identifier `nottra-quant-v1`. Freqtrade imports `xgboost` even when the model
does not use it, so `xgboost` is in `requirements-dev.txt`.

Result: 387 trades, **-16.85%** over the four test windows, profit factor 0.71,
maximum drawdown 20.10%, win rate 34.6%. Fold by fold: -5.36%, -4.77%, +0.92%,
-8.59%. The model traded more than the rules (387 against 156) and lost more
after costs.

### 4. Regime filter, with and without

`nottra_quant/regime.py` measures volatility, candle width and trend strength.
`TrendRegime` stays out of the market, and leaves an open position, when those
measures pass a limit. Same folds, same costs, same 270/180 day windows:

| Window | TrendVol, no gate | TrendRegime, gate |
|---|---|---|
| Fold 1 | -0.98% | -5.99% |
| Fold 2 | -1.79% | -2.84% |
| Fold 3 | -3.34% | -5.02% |
| Fold 4 | -5.49% | -5.86% |

The gate lost in all four windows. It made 157 trades against 156, so it
blocked almost nothing, and the entries it blocked were better than the ones it
kept. That is a measured negative result, not a feature.

### 5. Weekly report

`python -m nottra_quant.cli weekly` reads the decision log, `learning.json` and
the walk-forward results, then writes `reports/weekly_report.md`: what the
system saw, what it learned, where it was wrong, what it would change. It never
invents a number: a missing file becomes a line that says so. The report from
the dry run says 21 decisions, 8 closed entries, win rate 37.5%, mean -0.02%,
and it recommends dropping the probability gate, because the gate throws away
better entries than it keeps.

`tools/ci_smoke.py` runs `learn`, `weekly` and `compare` in CI on a small
synthetic candle set, so a change that breaks them fails the build. Those
numbers are synthetic: the step proves that the code runs, not that a strategy
works.

## Engine

Engine: **Freqtrade 2026.11**, pinned in `requirements.txt` and in
`pyproject.toml`. Freqtrade runs the backtests, the dry run, the order
simulation and the trade database. This repository adds the data audit, the
strategies, the walk-forward runner, the metrics, the report and the offline
paper broker.

Freqtrade is GPL-3.0. Our code is MIT. See [Licenses](#licenses).

## Install

Freqtrade 2026.11 needs Python 3.12 or newer. The interpreter used for every
result in this repository is **Python 3.14.4 in WSL (Ubuntu 26.04)**. The CI
workflow uses Python 3.13. The Dockerfile uses Python 3.13.

### WSL (tested path)

Windows blocks the unsigned `rapidjson` DLL that Freqtrade imports. The error is
`DLL load failed while importing rapidjson: An application control policy has
blocked this file`. The tested way around it is WSL. Docker is the other option.

```bash
wsl -d Ubuntu
cd /mnt/c/Users/anelk/Desktop/nottra-quant

python3 -m venv .venv-linux
curl -sS https://bootstrap.pypa.io/get-pip.py | .venv-linux/bin/python
.venv-linux/bin/python -m pip install -r requirements-dev.txt
.venv-linux/bin/python -m pytest -q
```

### Windows (native attempt)

```powershell
cd $HOME\Desktop\nottra-quant
uv python install 3.13
uv venv --python 3.13 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest -q
```

On this machine the last command fails at `import freqtrade` because of the
application control policy on `rapidjson.cp313-win_amd64.pyd`. The package
install itself succeeds. Check your own machine before you choose a path.

### Docker

Docker was not installed on the machine that produced these results, so the
image was not built here. The Dockerfile pins Python 3.13 and installs
`requirements-dev.txt`.

```bash
docker build -t nottra-quant .
docker run --rm -it -v "$PWD:/app" nottra-quant
docker run --rm -it -v "$PWD:/app" nottra-quant \
  python -m nottra_quant.cli walkforward --start 2023-06-01 --end 2026-06-01
```

### Data

```bash
.venv-linux/bin/python -m nottra_quant.cli data --start 2022-12-01 --end 2026-06-01
```

This downloads 1h candles for BTC/USDT and ETH/USDT into
`user_data/data/coinbase/`, plus two days of 1m candles for the dry run. The
command then runs the integrity audit. Cached data stays out of git.

Kraken was the first choice, but its public OHLC endpoint returns only the last
720 candles for 1h. Freqtrade refuses the download for that reason. Coinbase
returns pages of 300 candles, so the downloader can cover three years. The
cached files use the Freqtrade columns, so the engine reads them directly.

## Commands

```bash
# 1. Candles + integrity audit
.venv-linux/bin/python -m nottra_quant.cli data

# 2. Walk-forward study (4 folds x 3 strategies, 48 backtests)
.venv-linux/bin/python -m nottra_quant.cli walkforward --start 2023-06-01 --end 2026-06-01

# 3. Report from the stored results
.venv-linux/bin/python -m nottra_quant.cli report

# 4. Paper trading: Freqtrade dry run with a persistent database
mkdir -p paper
.venv-linux/bin/python -m freqtrade trade \
  --config configs/paper.json \
  --strategy PaperSmoke \
  --strategy-path strategies \
  --db-url sqlite:///paper/trades.sqlite
# Ctrl+C stops it. The database and the state stay on disk.

# 5. Inspect the trades recorded by the dry run
.venv-linux/bin/python -m nottra_quant.cli paper-trades --db paper/trades.sqlite

# 6. Offline paper cycle on cached candles (deterministic harness)
.venv-linux/bin/python -m nottra_quant.cli paper-cycle --last 2000

# 7. Learning loop: calibrate on the past, score the next window
.venv-linux/bin/python -m nottra_quant.cli learn

# 8. Read the decision log
.venv-linux/bin/python -m nottra_quant.cli decisions

# 9. Compare the strategies on the same folds
.venv-linux/bin/python -m nottra_quant.cli compare

# 10. Weekly review from the log and the stored results
.venv-linux/bin/python -m nottra_quant.cli weekly

# 11. Regime and FreqAI studies (separate result files)
.venv-linux/bin/python -m nottra_quant.cli walkforward --strategies TrendRegime \
  --out reports/walkforward_regime.json
.venv-linux/bin/python -m nottra_quant.cli walkforward --strategies TrendFreqAI \
  --out reports/walkforward_freqai.json

# 12. Capital protection: limits, state, and the way back after a halt
.venv-linux/bin/python -m nottra_quant.cli risk
.venv-linux/bin/python -m nottra_quant.cli risk-resume --note 'why it is back on'

# 13. Real context: supervisor, equity history, context measurement
.venv-linux/bin/python -m nottra_quant.cli supervisor --status
.venv-linux/bin/python -m nottra_quant.cli equity-history --window 7d
.venv-linux/bin/python -m nottra_quant.cli compare-context
```

The same steps with Windows PowerShell syntax, if your machine can import
Freqtrade natively:

```powershell
.venv\Scripts\python.exe -m nottra_quant.cli data --start 2022-12-01 --end 2026-06-01
.venv\Scripts\python.exe -m nottra_quant.cli walkforward --start 2023-06-01 --end 2026-06-01
.venv\Scripts\python.exe -m nottra_quant.cli report
New-Item -ItemType Directory -Force paper | Out-Null
.venv\Scripts\python.exe -m freqtrade trade --config configs\paper.json `
  --strategy PaperSmoke --strategy-path strategies --db-url sqlite:///paper/trades.sqlite
.venv\Scripts\python.exe -m nottra_quant.cli paper-trades --db paper/trades.sqlite
```

On this machine the PowerShell path stops at `import freqtrade` (see above), so
the measured run is the WSL one.

`configs/paper.json` trades **BTC/USD on Coinbase** with a dry wallet of 1000
USD. BTC/USD is the most liquid pair available to the public endpoint, so the
1 minute candles keep coming. The pair of the research study is BTC/USDT; the
dry run only proves that the engine cycle works, so it uses the liquid pair.
`PaperSmoke` sends market orders, so the simulated fill is immediate.

`PaperSmoke` is a 1 minute strategy used only to see a full engine cycle:
signal, simulated order, fill, position, exit. Its result is not a research
result and is not in the report.

## Structure

```
nottra_quant/
  data.py          public Coinbase reader, cache loader, integrity checks
  signals.py       pure signal logic for the three strategies
  strategy_base.py Freqtrade base: params, slippage, leverage = 1.0
  walkforward.py   fold construction and Freqtrade backtest runner
  metrics.py       expectancy, profit factor, Sharpe, Sortino, drawdown, exposure
  risk.py          fixed sizing, stop/take, daily and weekly loss stops
  paper.py         offline paper broker with persistent JSON state
  report.py        Markdown/HTML report, CSV trades, equity chart
  decisions.py     SQLite log of every enter, exit and hold
  learning.py      honest calibration loop on past windows only
  regime.py        volatility, candle width and trend limits
  protection.py    daily loss, drawdown kill switch, data and stake limits
  dashboard.py     local page on 127.0.0.1: prices, risk, registry, regime, news
  agent.py         paper-only agent: proposals, three filters, memory, report
  lab_config.py    reader for configs/strategies.json (every lab parameter)
  lab_signals.py   pure lab signal logic, trailing candles only
  lab_runner.py    walk-forward lab, stresses, reports/strategy-lab.md
  context.py       free public context sources: Fear & Greed, dominance, derivatives
  trends.py        variations, MA distance, volatility, BTC vs ETH, regime changes
  equity_history.py measured equity points in reports/equity_history.jsonl
  supervisor.py    restarts a dead dry run, with a ceiling and a reasoned log
  tokenstore.py    local dashboard token (0600) and the action audit
  net.py           shared HTTP calls with retry and growing waits
  files.py         atomic writes for every state file
  context_eval.py  measures whether the context gate helps, on the stored folds
  session.py       pause, stop and restart of the paper dry run
  weekly.py        weekly review from the log and the stored results
  compare.py       one table for strategies that ran on the same folds
  cli.py           data, audit, walkforward, report, decisions, learn, weekly, compare,
                   risk, risk-resume, dashboard, pause, stop, restart, supervisor,
                   equity-history, compare-context
strategies/        TrendVol, MeanRevRegime, BuyHold, PaperSmoke, TrendRegime,
                   TrendRegimeStake, TrendFreqAI
freqai_models/     NottraGradientModel, a small scikit-learn model for FreqAI
configs/           backtest.json, paper.json, freqai.json and protection.json
                   (dry_run, no keys)
tools/             ci_smoke.py (learn, weekly and compare in CI) and
                   stake_check.py (the stake comparison on the test windows)
tests/             metrics, data, lookahead, risk, paper, report, config, folds,
                   decisions, learning, regime, weekly, compare, context, trends,
                   supervisor, context_eval, equity_history, dashboard
reports/           walkforward*.json, learning.json, comparison.md, weekly_report.md,
                   risk_state.json, equity_history.jsonl (local only)
.github/workflows/ CI: install, ruff, pytest, report, learning smoke run
```

## Method

### Data

Coinbase Exchange public candles endpoint, 1h candles, BTC/USDT and ETH/USDT.
The audit fails
the command on duplicated timestamps, descending order, gaps larger than one
candle, non-positive prices, high below low, open/close outside high/low, and
negative or missing volume. The audit does not repair data. It reports.

### Strategies

1. **TrendVol**: enter long when EMA(50) > EMA(200), price > EMA(200), ATR is
   between 0.5% and 6% of price, and RSI < 70. Exit when the EMAs cross down or
   RSI > 75. This is trend following with a volatility filter, so the system
   stays out of dead and violent markets.
2. **MeanRevRegime**: enter long when price closes below the lower Bollinger
   band (20, 2), RSI < 30, ADX < 25 and price > EMA(200). Exit at the middle
   band or RSI > 55. The regime filter allows pullbacks in a calm uptrend only.
3. **BuyHold**: buy on the first candle of the test window and hold. Stop loss
   and take profit are disabled on purpose. It is the reference row.

All entries are decided on a closed candle. Freqtrade fills on the next candle
open, plus slippage. The parameters above are defaults; the walk-forward grid
changes only `ema_fast`/`ema_slow` and `rsi_buy`/`adx_max`.

### Walk-forward

- Fold *k*: train on the 270 days before the test, test on the next 180 days.
- Test windows are consecutive and do not overlap. Training ends where the test
  starts, so no test candle enters the parameter choice.
- The command above ends on 2026-06-01, but the fourth test window ends on
  2026-02-15: four windows of 180 days start after the first 270 day training
  window, so the last 3.5 months are not used.
- Grid per strategy: 4 combinations (BuyHold has 1). The score is expectancy per
  trade on the training window, with at least 5 training trades. One lucky trade
  cannot win the search.
- The test balance compounds: fold *k+1* starts with the balance fold *k* ended
  with.
- Only test-window trades enter the report.

### Lookahead test

`tests/test_lookahead.py` cuts the data set at three points and recomputes the
signals. The remaining rows must match the full run exactly. It also multiplies
every future price by 4 and checks that signals before the change do not move.
This catches indicators or conditions that read ahead. The test runs for entry
and exit logic of both active strategies.

### Costs

- 0.1% commission per side and 0.05% slippage per side.
- Freqtrade 2026.11 has no separate slippage field for backtests. The engine
  fills at the next candle open, never at the signal close, and its schema says
  the `fee` setting can simulate slippage. So the engine `fee` is **0.15% per
  side**: 0.1% commission plus 0.05% slippage. Every trade records 0.15% on
  each side and the report states the split.
- Stop loss and take profit fill at their price. A gap can fill worse; this is
  listed as a limit. For the same reason, the slippage model does not change
  with order size or volatility.
- No leverage. The `leverage` callback returns 1.0 and `RiskLimits.validate()`
  raises on anything else.

### Risk

- Stake: 20% of equity, one position at a time.
- Stop loss 5%, take profit 10%, no trailing stop, no position adjustment.
- Daily loss stop 3% and weekly loss stop 7%, enforced as Freqtrade
  `MaxDrawdown` protections over 24 and 168 candles. `risk.py` implements the
  same rule as a tested state machine for the paper broker.
- The loss stop blocks new entries. It does not close an open position.

### Paper trading

Two layers:

1. **Freqtrade dry run** with SQLite state. `paper-trades` prints every trade
   that the engine recorded: pair, entry, exit, stake, result, exit reason.
2. **`paper.py`**: a small deterministic broker used by the tests. It fills
   entries with slippage, charges the fee, holds a position, fills stop loss,
   take profit or signal exit, updates cash and equity, and writes JSON state.
   `tests/test_paper.py` checks one full cycle against hand-computed numbers and
   reloads the state from disk.

## Capital protection

Five limits refuse entries before an order is sent. They never open a trade and
never promise a return: they only reduce the damage. The values live in
`configs/protection.json`, and every key can be overridden with
`NOTTRA_PROT_<KEY>` in upper case, for example
`NOTTRA_PROT_MAX_DAILY_LOSS_PCT=0.01`.

| Limit | Default | Why this value | What happens |
|---|---|---|---|
| `max_daily_loss_pct` | 0.02 | 2% of the equity at the UTC day start: above the noise of one 1h candle, below the 3% engine protection | no new entry for the rest of the UTC day, even if the equity comes back |
| `max_drawdown_pct` | 0.15 | 15% peak to trough: the worst drawdown the trend strategy already reached (14.86%) | kill switch: no entry at all, state on disk, only `risk-resume` clears it |
| `max_data_age_minutes` | 90 | one 1h candle plus 30 minutes of download slack | no decision; the refusal names the age of the last candle |
| `max_gap_minutes` | 90 | a hole wider than 1.5 candles means the feed lost data | no decision; the refusal names the hole |
| `max_open_positions` | 1 | one position at a time is the rule of the whole study | the second entry is refused |
| `max_stake_pct` | 0.20 | 20% of equity per trade, the value used in every backtest | the stake is cut to the cap before the entry |
| `unstable_stake_factor` | 0.5 | half the stake when ATR, candle width or ADX pass the regime limit | a smaller position, not a different entry rule |

Where the limits live:

- `nottra_quant/protection.py`: the limits, their validation, the state file and
  the gate that runs them in order.
- `nottra_quant/strategy_base.py`: `custom_stake_amount` applies the stake cap
  and the regime factor; `confirm_trade_entry` is the last gate before the order.
- `paper/decisions.sqlite`, table `protection_events`: one row per refusal with
  timestamp, pair, limit and reason. `decisions` prints the count by limit.

Two commands:

```bash
.venv-linux/bin/python -m nottra_quant.cli risk          # limits and current state
.venv-linux/bin/python -m nottra_quant.cli risk-resume   # clear the kill switch
```

A real run of the two commands, with a fake equity drop:

```
$ ... risk
  limit max_daily_loss_pct: 0.02
  limit max_drawdown_pct: 0.15
  limit max_open_positions: 1
  peak equity 10000.00, last equity 8400.00, day 2026-12-11
  daily loss 16.00%, drawdown 16.00%
  HALTED by kill_switch: drawdown 16.00% from the peak of 10000.00 >= 15.00%: system halted
  run: nottra-quant risk-resume

$ ... risk-resume --note 'test run'
risk-resume: resumed 2026-12-11T13:36:02+00:00 test run

$ ... risk
  daily loss 0.00%, drawdown 0.00%
  entries allowed
```

The resume sets a new peak at the current equity. Without that rebase the same
loss would trip the switch again on the next candle and the paper run could
never restart.

During a walk-forward the stateful guard is off (`NOTTRA_PROTECTION=0`), because
a kill switch would stop a fold and hide the strategy result. The stake cap and
the regime factor still apply, so the comparison stays fair.

### Regime stake: full, half or nothing

Same entries as TrendVol, same folds, same costs. The only difference is the
stake in an unstable regime:

| Window | TrendVol, full stake | TrendRegimeStake, half stake | TrendRegime, no entry |
|---|---|---|---|
| Fold 1 | -0.98% | -1.28% | -5.99% |
| Fold 2 | -1.79% | -1.97% | -2.84% |
| Fold 3 | -3.34% | -6.40% | -5.02% |
| Fold 4 | -5.49% | -3.88% | -5.86% |

Method: `tools/stake_check.py` runs only the four test windows, with the
parameters the fixed rules selected on each training window, so the stake is
the only difference. It is not a new parameter search.

The answer after costs: the half stake lost **-12.94%** over 156 trades, with a
profit factor of 0.75 and a 15.80% drawdown. That is better than staying out
(-18.33%) and worse than the full stake (-11.15%). Halving the size halves the
wins too, and here the wins were not enough.

A direct check that the smaller stake reaches the engine: a backtest from
2024-01-01 to 2024-03-01 gives 17 trades with stakes of about 1,000 and about
2,000 USDT on a 10,000 wallet.

### Every limit fires in a test

`tests/test_protection.py` makes each limit trip on fake data:

- daily loss: equity 10,000 then 9,750 -> refused; still refused at 9,990 the
  same day, allowed again on the next UTC day;
- drawdown: 16% from the peak -> kill switch, and a guard rebuilt from the same
  state file is still halted;
- stale candle: last candle 240 minutes old -> refused, with the age in the reason;
- gap: a 7 hour hole in the frame -> refused, with the gap size in the reason;
- positions: one open position with `max_open_positions = 1` -> refused;
- stake: 5,000 requested on 10,000 equity -> cut to 2,000;
- regime: factor 0.5 halves the stake, factor 0 stops the entry;
- registry: every refusal lands in `protection_events` with its limit name.

Measured on 2026-12-11: 12 protection tests, all green.

## Dashboard

One local page shows the real state. Every field comes from a file, from the
SQLite logs or from a public price endpoint. Nothing is computed for show.

```bash
.venv-linux/bin/python -m nottra_quant.cli dashboard
```

It prints `nottra dashboard: http://127.0.0.1:8787/` and opens the browser.
Options: `--port`, `--host` (only `127.0.0.1` or `localhost` are accepted),
`--no-open`, `--coinbase-url`.

| Card | Source |
|---|---|
| Price | Coinbase ticker, Kraken as a reserve; the card names the source that answered |
| Risk | `reports/risk_state.json`, `paper/protection_state.json` and `paper/trades.sqlite`: equity, peak, drawdown, daily loss, limits, halted and the reason |
| Market regime | cached 1h candles: ATR, candle width, ADX, the state and the limits |
| Protection refusals | the `protection_events` table, last 8, with the reason |
| Last decisions | the `decisions` table, last 8, with the reason |
| Headlines | CoinDesk and Cointelegraph RSS, with date and link, for context only |
| Buttons | Pausa, Stop, Riavvio, risk-resume. Each runs the real command and prints its output |
| Risk bars | `/api/risk-bars`: daily loss and drawdown against their limits, with the percent used and the state |
| Process health | `/api/health`: is the dry run alive, and how old is the newest decision. When it is stale the page says so instead of showing old data as live |
| Open positions | `/api/positions`: pair, direction, entry price, current price, P&L % and EUR, time held and the entry reason (`enter_tag`); no price means no estimate, never zero |
| Agent proposals | `/api/agent`: the pending proposal with approve/reject buttons (token); executed, rejected and blocked rows stay in the log with their reason |
| Risk limits | `/api/limits`: daily loss, drawdown and stake edited from the page, validated, confirmed twice, written atomically, effective at once |
| Decision register | `/api/decisions-log`: time, pair, strategy, signal, price, risk block, outcome and reason; filter by strategy and by outcome, download as CSV |
| Charts | `/api/charts`: equity history, lab best curve against the reference, exposure over time and the closed-trade results distribution |
| Strategy on/off | `/api/strategies` plus `POST /api/strategy-switch` (token): the lab table with a start/stop button per strategy, stored in `paper/strategy_switches.json` |
| Exports | `/api/export/decisions.csv` and `/api/export/equity.csv`, real rows from the files |

Rules the page follows:

- it binds `127.0.0.1` only; `make_server` raises `ValueError` for any other host;
- commands need the local token (`paper/dashboard_token.txt`, mode 0600);
  reads do not; a wrong token is 401 and lands in `paper/dashboard_audit.jsonl`
  without the token;
- no key, no paid service, no personal data;
- when a value is missing the page prints `non disponibile` with the reason
  and the attempt time, never a guess;
- the banner at the top says in one line: "This system does not predict the
  future. All trading is simulated.";
- the headlines are marked "context only" and no strategy reads them;
- every button runs `python -m nottra_quant.cli <action>` in a subprocess and
  shows stdout, stderr and the exit code.

API on the same port: `/api/price`, `/api/risk`, `/api/risk-bars`, `/api/registry`,
`/api/regime`, `/api/trends`, `/api/context`, `/api/context-note`, `/api/equity-history`,
`/api/supervisor`, `/api/news`, `/api/status`, `/api/positions`, `/api/decisions-log`,
`/api/charts`, `/api/health`, `/api/agent`, `/api/agent-memory`, `/api/limits`,
`/api/export/decisions.csv`, `/api/export/equity.csv`, and `POST /api/action` with
`{"action": "pause", "token": "..."}` (or the `X-Nottra-Token` header).
An unknown action answers 400, a missing or wrong token answers 401, anything
that is not localhost answers 403, and reads need no token.

Measured on 2026-12-11 with the server on port 8907 (block 4, dashboard v2):

```
GET /                    -> 200, warning line + new sections present
GET /api/positions       -> 200, rows from paper/trades.sqlite (count measured)
GET /api/risk-bars       -> 200, daily/dd bars with used %, limit % and state string
GET /api/health          -> 200, running flag, last decision ts + age, stale message
GET /api/decisions-log   -> 200, records with strategy/risk join and filters
GET /api/agent           -> 200, proposals + pending + summary from paper/proposals.sqlite
GET /api/limits          -> 200, current limits from configs/protection.json
GET /api/export/*.csv    -> 200, text/csv with the real header and rows
POST /api/strategy-switch-> 200 with token / 401 without (start/stop one strategy)
POST /api/limits         -> 400 without confirm / 401 without token / 200 confirmed
POST /api/agent-decide   -> approve executes in paper; reject keeps the reason in the log
```

The exact live numbers of the last run are in the block-4 close-out notes in
the commit message. A missing value reads `non disponibile` with the reason,
never a fake zero, and a stale process is declared on the page.

Kraken reserve, with Coinbase made unreachable on purpose
(`--coinbase-url http://127.0.0.1:9/{pair}`):

```
GET /api/price -> 200
{"source": "kraken", "price": 46357.5,
 "errors": {"coinbase": "URLError: ... Connection refused"},
 "note": "Coinbase did not answer, Kraken did"}
```

Buttons, and what they changed on disk:

| Button | Command | Effect |
|---|---|---|
| Pausa | `nottra-quant pause` | `paper/control.json` gets `"paused": true`; the guard then writes a `paused` refusal for each entry |
| Stop | `nottra-quant stop` | stops the dry-run process, removes the pid file, sets the pause |
| Riavvio | `nottra-quant restart` | archives the old `protection_state.json`, clears the pause and starts the dry run again |
| risk-resume | `nottra-quant risk-resume` | clears the kill switch in the protection state |

The session commands work without the page too:

```bash
.venv-linux/bin/python -m nottra_quant.cli pause --reason "checking a signal"
.venv-linux/bin/python -m nottra_quant.cli stop
.venv-linux/bin/python -m nottra_quant.cli restart
```

Tests: `tests/test_dashboard.py` covers the price reserve with both sources
down, the RSS parser, the registry, the risk merge, the pause flag, the
protection state archive, the local-only bind, and the HTTP routes through real
requests to a server on a free port. `tests/test_agent_dashboard.py` covers
block 4: positions from a fake trades file, the risk bars moving with the
limit, the three agent filters, the memory round-trip, both CSV exports,
the token gates on switches, limits and proposal decisions, and the page
sections.

### Real context around the market

The dashboard also shows what happens around the price, from free public
sources, no account and no key. Every source reports its name, the value, the
UTC time of the read, the latency and a status: `ok`, `in ritardo` (slow) or
`caduta` (down). A source that falls stays visible as down, with the reason
and the attempt time. Nothing is estimated.

| Source | What it gives | Reserve |
|---|---|---|
| Alternative.me | Fear & Greed Index, one value per day | none needed: retry with a growing wait |
| CoinGecko `/global` | BTC dominance, total capitalisation | CoinLore global |
| Bybit linear ticker | funding rate, open interest in contracts and in USD | Binance futures premium index + open interest (USD value not exposed there, so it stays `non disponibile`) |
| CoinDesk / Cointelegraph RSS | headlines, date and link | context only, never a decision input |

Trends are computed only from the candles already downloaded, and the page
names the file and the last candle used: variation at 1h / 24h / 7d, distance
from the 20- and 50-candle means, realised volatility over 24h, BTC against
ETH on the same 24h window, and how many times the regime changed in the last
24 hours, with the list of the changes. A hole in the cache makes the affected
variation `non disponibile` instead of a guess.

The equity chart reads `reports/equity_history.jsonl`, one measured point per
risk cycle and per offline paper cycle, with windows 24h / 7d / all. Before
the first point exists the chart is empty and says `nessuno storico`, with the
note that recording starts at the first cycle.

Reliability pieces, all local:

- the supervisor (`nottra-quant supervisor`, also inside the dashboard
  process) restarts the dry run when the process dies, with a ceiling of 5
  restarts per hour; every restart and every refusal carries its reason in
  `paper/supervisor.log.jsonl`, and past the ceiling it stops for good;
- network calls and feeds retry with a growing wait and a cap on attempts;
- every state file (control, protection state, pid file, risk state, offline
  paper state, supervisor state) is written atomically: temporary file,
  flush, rename.

Security: the page still binds `127.0.0.1` only. Reading needs no token.
Commands (pause, stop, restart, risk-resume) need the local token generated at
the first start in `paper/dashboard_token.txt` with mode 0600: never in the
repo, never in a log. A wrong or missing token answers 401, and the attempt is
written to `paper/dashboard_audit.jsonl` without the token. On Windows over
WSL the mode shows as 777 because the filesystem does not carry POSIX modes;
the file itself is created with 0600 and never copied anywhere.

Does the context help? Measured, not guessed:

```bash
.venv-linux/bin/python -m nottra_quant.cli compare-context
```

It applies one fixed rule to the stored out-of-sample TrendVol trades — block
the entry when the daily Fear & Greed value is at most 20 — and writes
`reports/comparison.md` with the same folds, both columns computed from the
same trades. Measured on 2026-12-11 across the four stored folds: 151 trades
kept, 5 blocked; compounded return -11.15% without context, -9.50% with
context. The file states the verdict in plain words, and the dashboard shows
that same line under the context card. No strategy reads the context: it
stays informative until a measurement says otherwise on more data.

Measured on 2026-12-11 with the server on port 8907:

```
GET /api/context        -> 200, three sources, each with name, status, fetch time, latency
GET /api/trends         -> 200, variations 1h/24h/7d, MA20/MA50 distance, volatility 24h,
                           BTC vs ETH spread, regime changes in 24h, with the candle used
GET /api/equity-history -> 200, points from reports/equity_history.jsonl (24h/7d/all)
GET /api/supervisor     -> 200, process, restarts in the last hour, last events
POST /api/action        -> 401 without token, 401 with a wrong token, 200 with the token
```

Supervisor tried for real: the dry-run process (pid 18636) was killed with
SIGKILL; within one 5-second watch step the supervisor started a new one
(pid 18741) and wrote the restart with its reason in
`paper/supervisor.log.jsonl`. While the session is paused the supervisor does
not restart anything, and says so in the log.

## Agent: proposals with a reason, never automatic orders

`nottra_quant/agent.py` reads the price, the indicators, the context
(Fear & Greed, funding), the lab best strategy, the risk state and the
paper positions, then writes one proposal: action (`none`, `open`,
`close`, `reduce`), pair, size, and a reason built from the measured
values. Every proposal passes three filters in order: the risk guard,
the active strategy (a strategy switched off on the dashboard cannot
propose), and a consensus threshold (default 2 of the trend, mean
reversion, context and lab signals must agree). A close or reduce is
never blocked by the daily-loss or drawdown limits, because it reduces
risk; pause, kill switch and stale data still block.

Nothing executes alone. The proposal sits in `paper/proposals.sqlite`
until a human approves it on the dashboard or with `agent-approve`;
rejected proposals stay in the log with the reason, and blocked ones
keep the filter that stopped them. An approved proposal runs in the
agent's own paper state (`paper/agent_state.json`) at the proposal size;
the result is written to the memory (`paper/agent_memory.json`) and the
next proposals quote it when they are built.

```bash
.venv-linux/bin/python -m nottra_quant.cli agent
.venv-linux/bin/python -m nottra_quant.cli agent-approve 1
.venv-linux/bin/python -m nottra_quant.cli agent-reject 1 --reason "price already moved"
.venv-linux/bin/python -m nottra_quant.cli agent-report
```

`agent-report` writes `reports/agent.md` from the log: how many proposals,
approved, rejected, blocked by risk, below consensus, and the measured
paper result of the executed ones. EUR amounts in the dashboard and the
reports are the USD paper amounts: the paper wallet is USD, so the label
says so instead of inventing an exchange rate.

## Strategy lab: does any rule beat buy and hold after costs?

One command redoes the whole comparison from the candles in the cache and
writes `reports/strategy-lab.md` (numbers) and `reports/strategy_lab.json`
(machine readable, with the equity curve of every row):

```bash
.venv-linux/bin/python -m nottra_quant.cli strategies
```

Rules: parameters are chosen on the training window only; results come from
the later test windows only; the balance compounds fold by fold; the costs
are the same everywhere (0.1% commission + 0.05% slippage per side); the stake
is 20% of equity, one position at a time. Every row also gets two stresses
measured on the same folds: commission and slippage doubled, and the entry
delayed by one candle. A row whose return falls by more than 5 points under
doubled costs is marked as collapsed in its verdict line.

The lab table measured on 2026-12-11 (same folds as the main study):

| Strategy | Trades | Total return | Profit factor | Max drawdown | Win rate | Verdict |
|---|---|---|---|---|---|---|
| Trend following, short (1h) | 279 | -27.57% | 0.74 | 28.48% | 27.6% | does not beat buy and hold; collapses with doubled costs (-44.29%) |
| Trend following, medium (4h) | 67 | +1.02% | 1.02 | 8.57% | 34.3% | does not beat buy and hold (+1.02% vs +5.99%); holds up with doubled costs (-3.01%) |
| Trend following, long (1d) | 33 | -4.98% | 0.80 | 11.67% | 30.3% | does not beat buy and hold; holds up with doubled costs (-6.95%) |
| Mean reversion 1h (Bollinger, time stop) | 81 | +0.95% | 1.10 | 4.06% | 59.3% | does not beat buy and hold (+0.95% vs +5.99%); best return per unit of drawdown |
| Volatility breakout 1h | 269 | -17.44% | 0.77 | 19.07% | 30.1% | does not beat buy and hold; collapses with doubled costs (-33.58%) |
| Relative momentum BTC vs ETH | 159 | -14.24% | 0.81 | 17.08% | 40.3% | does not beat buy and hold; collapses with doubled costs (-23.77%) |
| Trend + context veto (Fear & Greed, funding) | 170 | -8.42% | 0.89 | 17.42% | 30.6% | does not beat buy and hold; collapses with doubled costs (-18.62%) |
| Buy and hold (reference) | 8 | +5.99% | 1.22 | 18.41% | 50.0% | reference row: what the market did, fees paid on entry |

**No rule in the lab beats buy and hold after costs on these folds.** The best
total return is the 4h trend (+1.02% over 67 trades) and the best return per
unit of drawdown is mean reversion (+0.95% over 81 trades, 4.06% drawdown);
both still lose to the reference (+5.99% over 8 trades). The context veto row
is the entry veto only: it never creates a signal, and on these folds it did
not turn the trend rule into a winner either. Past results do not guarantee
future results. The dashboard shows this same table and the best row's equity
curve against the reference, read from `reports/strategy_lab.json`.

### Adding a strategy to the lab

1. Write the pure signal logic in `nottra_quant/lab_signals.py`: one entry
   function and one exit function, trailing indicators only, params in,
   boolean series out. No number may be hard-coded.
2. Declare the strategy in `configs/strategies.json`: label, timeframe,
   `defaults`, and a `grid` for the walk-forward search. A parameter that is
   not in the config does not exist.
3. Add a Freqtrade module in `strategies/` that calls the signal functions
   (see `strategies/TrendLab.py` or `strategies/BreakoutVol.py`).
4. Add tests: the expected signal on fake candles, a filter that forbids the
   entry, and the truncated-future lookahead check (see
   `tests/test_lab_signals.py`). For a time stop, see
   `tests/test_lab_runner.py`.
5. Run `.venv-linux/bin/python -m nottra_quant.cli strategies` and read the
   verdict line. If it does not beat buy and hold after costs, the report
   says so.

## Tests and CI

```bash
.venv-linux/bin/ruff check .
.venv-linux/bin/python -m pytest -q
```

Coverage is enforced at 80% by `pyproject.toml`. The suite includes
`tests/test_protection.py`, which makes every limit fire. Measured on 2026-12-11 in WSL
with Python 3.14.4: **215 tests, total coverage 81.44%**, `ruff` clean. Block 4
adds the agent and the dashboard v2 tests; the full run is in the close-out.
CI (`.github/workflows/ci.yml`) installs the pinned requirements, runs `ruff`,
runs `pytest`, regenerates the report from the committed walk-forward results,
runs `learn`, `weekly` and `compare` on a synthetic candle set
(`tools/ci_smoke.py`), and uploads `reports/` and `ci_out/`.

## Limits

- One venue (Coinbase), two pairs, 1h candles, one cost model. Other data can
  give another result.
- Fold boundaries and strategy design are human choices made after looking at
  crypto history. Walk-forward removes parameter leakage, not this bias.
- The fee is 0.1% per side. Coinbase Advanced taker fees are higher at low
  volume, so real costs can be larger than the model.
- Slippage is fixed at 0.05%. Real fills depend on size, spread and volatility.
- A stop loss fills at the stop price here. A gap through the stop fills worse.
- The dry run is simulated. It does not model exchange outages, partial fills or
  latency.
- No result is a forecast. The system measures what happened after costs.

- The learning loop found no usable edge: its gate selects entries that win
  less than the ones it skips. The FreqAI model and the regime gate lost more
  than the plain rules in this sample.
- The decision log records the signal candle at its close, not the fill. The
  outcome comes from the next logged exit of the same pair.
- FreqAI training is local and small: one model per fold, default scikit-learn
  settings, no tuning. A different model can give a different result.

## Licenses

This project is open source under the **MIT** license, copyright 2026 Nottra.
The full text is in `LICENSE`. You can use, change and redistribute the code
with attribution.

The engine, **Freqtrade 2026.11**, is **GPL-3.0**. It is used as an unmodified
dependency. The license text is at
https://github.com/freqtrade/freqtrade/blob/develop/LICENSE. A distribution
that combines this code with Freqtrade must respect GPL-3.0. `CREDITS.md` lists
every library and the data source with its license.

Coinbase candles are not MIT. They belong to Coinbase and follow the Coinbase
API terms. They are downloaded at runtime and are not committed.

## No financial advice

This is a research tool built by a student. It sends no orders. Nothing here is
investment advice.
