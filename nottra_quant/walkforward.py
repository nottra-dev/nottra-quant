"""Walk-forward validation on top of Freqtrade backtests.

Rules enforced here:
- every fold has a training window and a later, non-overlapping test window;
- parameters are chosen only with the training window;
- only test-window results are reported as out-of-sample;
- the test balance compounds: fold N+1 starts with the balance fold N ended with.

Freqtrade 2026.11 writes each backtest as a zip archive in the directory given
with ``--backtest-directory``. The archive holds a JSON file with the full
per-strategy statistics, including the trade list. We read that file.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import zipfile
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from .costs import ALL_IN_FEE, FEE_RATE, PAIRS, SLIPPAGE_PCT, START_BALANCE, TIMEFRAME
from .data import buy_and_hold_return, load_cached_ohlcv
from .metrics import Metrics, Trade, compute_metrics, parse_ts
from .risk import RiskLimits

ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = ROOT / "user_data" / "backtest_results"
DATA_DIR = ROOT / "user_data" / "data" / "coinbase"

STRATEGIES = ["TrendVol", "MeanRevRegime", "BuyHold"]
# Extra strategies that only run when asked, so the main study stays comparable.
EXTRA_STRATEGIES = ["TrendRegime", "TrendRegimeStake", "TrendFreqAI"]

GRIDS: dict[str, list[dict[str, Any]]] = {
    "TrendVol": [
        {"ema_fast": 20, "ema_slow": 100},
        {"ema_fast": 20, "ema_slow": 200},
        {"ema_fast": 50, "ema_slow": 100},
        {"ema_fast": 50, "ema_slow": 200},
    ],
    "TrendRegime": [
        {"ema_fast": 20, "ema_slow": 100},
        {"ema_fast": 20, "ema_slow": 200},
        {"ema_fast": 50, "ema_slow": 100},
        {"ema_fast": 50, "ema_slow": 200},
    ],
    "TrendRegimeStake": [
        {"ema_fast": 20, "ema_slow": 100},
        {"ema_fast": 20, "ema_slow": 200},
        {"ema_fast": 50, "ema_slow": 100},
        {"ema_fast": 50, "ema_slow": 200},
    ],
    "TrendFreqAI": [{}],
    "MeanRevRegime": [
        {"rsi_buy": 25, "adx_max": 20},
        {"rsi_buy": 25, "adx_max": 25},
        {"rsi_buy": 30, "adx_max": 20},
        {"rsi_buy": 30, "adx_max": 25},
    ],
    "BuyHold": [{}],
}

MIN_TRAIN_TRADES = 5


@dataclass
class Fold:
    index: int
    train_start: str
    train_end: str
    test_start: str
    test_end: str

    @property
    def train_range(self) -> str:
        return f"{self.train_start[:10].replace('-', '')}-{self.train_end[:10].replace('-', '')}"

    @property
    def test_range(self) -> str:
        return f"{self.test_start[:10].replace('-', '')}-{self.test_end[:10].replace('-', '')}"


def make_folds(
    start: datetime, end: datetime, train_days: int, test_days: int, count: int
) -> list[Fold]:
    """Consecutive, non-overlapping test windows with a rolling train window."""
    start = parse_ts(start)
    end = parse_ts(end)
    total = (end - start).days
    needed = train_days + count * test_days
    if total < needed:
        raise ValueError(
            f"not enough history: {total} days available, {needed} days needed "
            f"({train_days} train + {count} x {test_days} test)"
        )
    folds: list[Fold] = []
    cursor = start + timedelta(days=train_days)
    for index in range(count):
        test_start = cursor
        test_end = test_start + timedelta(days=test_days)
        train_start = test_start - timedelta(days=train_days)
        folds.append(
            Fold(
                index=index,
                train_start=train_start.isoformat(),
                train_end=test_start.isoformat(),
                test_start=test_start.isoformat(),
                test_end=test_end.isoformat(),
            )
        )
        cursor = test_end
    return folds


def _read_stats(zip_path: Path) -> dict[str, Any]:
    with zipfile.ZipFile(zip_path) as archive:
        names = [n for n in archive.namelist() if n.endswith(".json")]
        if not names:
            raise RuntimeError(f"no JSON in {zip_path}")
        payload = json.loads(archive.read(names[0]))
    strategies = payload.get("strategy", {})
    if not strategies:
        raise RuntimeError(f"no strategy block in {zip_path}")
    return next(iter(strategies.values()))


def _run_backtest(
    strategy: str,
    params: dict[str, Any],
    timerange: str,
    start_balance: float,
    name: str,
    freqai: bool = False,
) -> dict[str, Any]:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_dir = RESULTS_DIR / name
    out_dir.mkdir(parents=True, exist_ok=True)
    marker = out_dir / "params.json"
    archives = sorted(out_dir.glob("*.zip"))
    signature = {
        "strategy": strategy,
        "params": params,
        "timerange": timerange,
        "start_balance": start_balance,
        "freqai": freqai,
    }
    if (
        os.environ.get("NOTTRA_RESUME") == "1"
        and archives
        and marker.exists()
        and json.loads(marker.read_text(encoding="utf-8")) == signature
    ):
        print(f"reuse {name} ({archives[-1].name})", flush=True)
        return _read_stats(archives[-1])
    for stale in out_dir.glob("*"):
        if stale.is_file():
            stale.unlink()
    marker.write_text(json.dumps(signature), encoding="utf-8")

    runtime = ROOT / "user_data" / "run_config.json"
    runtime.parent.mkdir(parents=True, exist_ok=True)
    runtime.write_text(
        json.dumps({"dry_run_wallet": start_balance, "max_open_trades": 1}), encoding="utf-8"
    )
    env = dict(os.environ)
    env["NOTTRA_PARAMS"] = json.dumps(params)
    # Each fold is an independent study: the capital guard would halt the
    # whole fold on the first bad stretch and hide the strategy result.
    env["NOTTRA_PROTECTION"] = "0"
    command = [
        sys.executable,
        "-m",
        "freqtrade",
        "backtesting",
        "--config",
        str(ROOT / "configs" / "backtest.json"),
        "--config",
        str(runtime),
        "--strategy",
        strategy,
        "--strategy-path",
        str(ROOT / "strategies"),
        "--timerange",
        timerange,
        "--export",
        "trades",
        "--backtest-directory",
        str(out_dir),
        "--enable-protections",
        "--cache",
        "none",
    ]
    if freqai:
        command.extend(
            [
                "--config",
                str(ROOT / "configs" / "freqai.json"),
                "--freqaimodel",
                "NottraGradientModel",
            ]
        )
    completed = subprocess.run(
        command, cwd=ROOT, env=env, capture_output=True, text=True, timeout=900, check=False
    )
    archives = sorted(out_dir.glob("*.zip"))
    if completed.returncode != 0 or not archives:
        tail = (completed.stdout + "\n" + completed.stderr)[-2500:]
        raise RuntimeError(f"backtest failed for {name}:\n{tail}")
    return _read_stats(archives[-1])


def result_summary(stats: dict[str, Any], start_balance: float, start: datetime, end: datetime) -> Metrics:
    trades = [Trade.from_freqtrade(t) for t in stats.get("trades", [])]
    return compute_metrics(trades, start_balance, start, end)


def score(metrics: Metrics) -> float:
    """Training score: expectancy per trade, with a minimum trade count.

    A candidate with too few training trades cannot be selected, because one
    lucky trade would otherwise win the whole search.
    """
    if metrics.trades < MIN_TRAIN_TRADES:
        return float("-inf")
    return metrics.expectancy_abs


def buy_hold_for_fold(fold: Fold) -> float:
    path = DATA_DIR / f"BTC_USDT-{TIMEFRAME}.feather"
    if not path.exists():
        return 0.0
    df = load_cached_ohlcv(path)
    start = parse_ts(fold.test_start)
    end = parse_ts(fold.test_end)
    window = df[(df["date"] >= start) & (df["date"] < end)]
    return buy_and_hold_return(window, FEE_RATE) * 100.0


def run_walkforward(
    start: datetime,
    end: datetime,
    train_days: int = 270,
    test_days: int = 180,
    count: int = 4,
    strategies: list[str] | None = None,
) -> dict[str, Any]:
    folds = make_folds(start, end, train_days, test_days, count)
    strategies = strategies or STRATEGIES
    output: dict[str, Any] = {
        "generated_at": datetime.now(UTC).isoformat(),
        "timeframe": TIMEFRAME,
        "pairs": PAIRS,
        "fee_rate": ALL_IN_FEE,
        "commission_rate": FEE_RATE,
        "slippage_pct": SLIPPAGE_PCT,
        "start_balance": START_BALANCE,
        "risk": RiskLimits().as_dict(),
        "folds": [asdict(f) for f in folds],
        "strategies": {},
    }
    for strategy in strategies:
        balance = START_BALANCE
        all_trades: list[Trade] = []
        fold_records: list[dict[str, Any]] = []
        for fold in folds:
            train_start = parse_ts(fold.train_start)
            train_end = parse_ts(fold.train_end)
            test_start = parse_ts(fold.test_start)
            test_end = parse_ts(fold.test_end)
            candidates = []
            for params in GRIDS[strategy]:
                stats = _run_backtest(
                    strategy,
                    params,
                    fold.train_range,
                    START_BALANCE,
                    f"{strategy}_f{fold.index}_train",
                    freqai=strategy == "TrendFreqAI",
                )
                metrics = result_summary(stats, START_BALANCE, train_start, train_end)
                candidates.append((params, metrics))
            best_params, best_metrics = max(candidates, key=lambda item: score(item[1]))
            test_stats = _run_backtest(
                strategy,
                best_params,
                fold.test_range,
                balance,
                f"{strategy}_f{fold.index}_test",
                freqai=strategy == "TrendFreqAI",
            )
            test_metrics = result_summary(test_stats, balance, test_start, test_end)
            test_trades = [Trade.from_freqtrade(t) for t in test_stats.get("trades", [])]
            all_trades.extend(test_trades)
            fold_records.append(
                {
                    "fold": fold.index,
                    "train_start": fold.train_start,
                    "train_end": fold.train_end,
                    "test_start": fold.test_start,
                    "test_end": fold.test_end,
                    "selected_params": best_params,
                    "train_metrics": best_metrics.as_dict(),
                    "train_candidates": [
                        {"params": p, "expectancy_abs": m.expectancy_abs, "trades": m.trades}
                        for p, m in candidates
                    ],
                    "test_metrics": test_metrics.as_dict(),
                    "test_trades": [
                        t.__dict__ | {"open_date": t.open_date.isoformat(),
                                      "close_date": t.close_date.isoformat()}
                        for t in test_trades
                    ],
                }
            )
            balance = test_metrics.final_balance
        aggregate = compute_metrics(
            all_trades,
            START_BALANCE,
            parse_ts(folds[0].test_start),
            parse_ts(folds[-1].test_end),
            buy_hold_return=None,
        )
        output["strategies"][strategy] = {
            "folds": fold_records,
            "aggregate": aggregate.as_dict(),
            "final_balance": balance,
        }
    output["buy_hold_by_fold"] = [buy_hold_for_fold(f) for f in folds]
    return output


def save_results(results: dict[str, Any], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    return path
