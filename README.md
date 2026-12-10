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
  cli.py           data, audit, walkforward, report, paper-cycle, paper-trades
strategies/        TrendVol, MeanRevRegime, BuyHold, PaperSmoke
configs/           backtest.json and paper.json (dry_run, no keys)
tests/             metrics, data, lookahead, risk, paper, report, config, folds
reports/           walkforward.json, data_integrity.json, report.md, report.html
.github/workflows/ CI: install, ruff, pytest, report regeneration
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

## Tests and CI

```bash
.venv-linux/bin/ruff check .
.venv-linux/bin/python -m pytest -q
```

Coverage is enforced at 80% by `pyproject.toml`. Measured on 2026-12-10 in WSL
with Python 3.14.4: **56 tests passed, total coverage 88.21%**, `ruff` clean.
CI (`.github/workflows/ci.yml`) installs the pinned requirements, runs `ruff`,
runs `pytest`, regenerates the report from the committed walk-forward results
and uploads `reports/`.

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
