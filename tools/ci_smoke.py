"""Build small synthetic inputs and run learn, weekly and compare in CI.

CI has no exchange data and must not download anything. This script writes a
deterministic random-walk candle set, runs the learning loop on it, writes a
small decision log, then builds the weekly report and the comparison table from
the committed results.

The numbers are synthetic. This proves the three commands run end to end. It
does not say that any strategy works.
"""

from __future__ import annotations

import argparse
import json
import math
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd

from nottra_quant.compare import build_comparison
from nottra_quant.costs import PAIRS, TIMEFRAME
from nottra_quant.decisions import DecisionLog
from nottra_quant.learning import run_learning
from nottra_quant.weekly import build_weekly

RESULTS = ["reports/walkforward.json", "reports/walkforward_regime.json", "reports/walkforward_freqai.json"]


def make_candles(start: datetime, end: datetime, seed: int) -> pd.DataFrame:
    hours = int((end - start).total_seconds() // 3600)
    rng = random.Random(seed)
    price = 30000.0
    rows = []
    for index in range(hours):
        drift = math.sin(index / 240.0) * 0.0006
        price = max(1.0, price * (1.0 + drift + rng.gauss(0.0, 0.004)))
        open_ = price / (1.0 + rng.gauss(0.0, 0.001))
        rows.append(
            (
                start + timedelta(hours=index),
                open_,
                max(open_, price) * (1.0 + abs(rng.gauss(0.0, 0.0008))),
                min(open_, price) * (1.0 - abs(rng.gauss(0.0, 0.0008))),
                price,
                rng.uniform(10.0, 100.0),
            )
        )
    frame = pd.DataFrame(rows, columns=["date", "open", "high", "low", "close", "volume"])
    frame["date"] = pd.to_datetime(frame["date"], utc=True)
    return frame


def main() -> None:
    parser = argparse.ArgumentParser(description="CI smoke run for the learning loop")
    parser.add_argument("--out", default="ci_out")
    parser.add_argument("--start", default="2023-06-01")
    parser.add_argument("--end", default="2025-03-01")
    parser.add_argument("--folds", type=int, default=2)
    args = parser.parse_args()

    out = Path(args.out)
    data = out / "data"
    data.mkdir(parents=True, exist_ok=True)
    start = datetime.fromisoformat(args.start).replace(tzinfo=UTC)
    end = datetime.fromisoformat(args.end).replace(tzinfo=UTC)

    for index, pair in enumerate(PAIRS):
        frame = make_candles(start, end, seed=index + 7)
        frame.to_feather(data / f"{pair.replace('/', '_')}-{TIMEFRAME}.feather")
        print(f"{pair}: {len(frame)} synthetic candles")

    learning = run_learning(start, end, count=args.folds, data_dir=data)
    (out / "learning.json").write_text(json.dumps(learning, indent=2), encoding="utf-8")
    print(f"learn: {learning['summary']}")

    log = DecisionLog(out / "decisions.sqlite")
    now = datetime.now(UTC).replace(microsecond=0)
    try:
        for step in range(3):
            entry = now - timedelta(days=6 - 2 * step)
            log.record(entry, "BTC/USDT", "enter", 100.0 + step, {"rsi": 55.0}, "synthetic entry for CI")
            log.record(entry + timedelta(hours=6), "BTC/USDT", "exit", 101.0 + step, {}, "synthetic exit for CI")
    finally:
        log.close()

    weekly = build_weekly(
        db_path=out / "decisions.sqlite",
        learning_path=out / "learning.json",
        walkforward_path=Path("reports/walkforward.json"),
        out_path=out / "weekly_report.md",
    )
    print(f"weekly: {weekly}")

    comparison = build_comparison([Path(name) for name in RESULTS if Path(name).exists()], out / "comparison.md")
    print(f"compare: {comparison}")


if __name__ == "__main__":
    main()
