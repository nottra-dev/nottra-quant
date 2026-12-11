"""An honest learning loop: calibrate the entry signal on the past, check on the future.

The loop does four things:

1. On the **training window only**, find every candle where the entry rule
   fires.
2. Simulate each of those entries with the same stop, take profit and holding
   limit used by the engine, and record win or loss.
3. Fit a small monotone calibrator that maps the signal score to a win
   probability. It is fit on the training window only.
4. Apply the calibrator to the **test window**, which comes later in time, and
   measure the Brier score against the simple base rate. Then check what
   happens if low-probability entries are skipped.

No step looks forward: the score uses closed candles, the label is computed on
the training window, and the test window is never used to fit anything. The
result is honest even when it is bad, and sometimes it is bad.
"""

from __future__ import annotations

import bisect
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from .costs import FEE_RATE, PAIRS, TIMEFRAME
from .data import load_cached_ohlcv
from .metrics import parse_ts
from .signals import TREND_DEFAULTS, trend_entry, trend_indicators
from .walkforward import DATA_DIR, make_folds

STOP = 0.05
TAKE = 0.10
MAX_HOLD = 168  # one week of 1h candles
PROB_GATE = 0.5


@dataclass(frozen=True)
class Event:
    ts: str
    score: float
    won: bool


def signal_score(
    dataframe: pd.DataFrame,
    index: int,
    params: dict[str, Any],
    precomputed: pd.DataFrame | None = None,
) -> float:
    """Distance above the slow EMA in ATR units: how stretched the trend is.

    Uses only the row at ``index`` and earlier rows, because the EMAs and the
    ATR are trailing indicators.
    """
    df = precomputed if precomputed is not None else trend_indicators(dataframe, params)
    row = df.iloc[index]
    atr = float(row["atr"]) if pd.notna(row["atr"]) and float(row["atr"]) > 0 else 0.0
    if atr == 0.0:
        return 0.0
    distance = (float(row["close"]) - float(row["ema_slow"])) / atr
    momentum = (float(row["rsi"]) - 50.0) / 20.0 if pd.notna(row["rsi"]) else 0.0
    return round(distance + momentum, 6)


def simulate(dataframe: pd.DataFrame, index: int) -> bool:
    """True when the trade closes in profit. Stop loss is checked first."""
    entry = float(dataframe["close"].iloc[index]) * (1.0 + FEE_RATE)
    stop = entry * (1.0 - STOP)
    take = entry * (1.0 + TAKE)
    last = min(index + MAX_HOLD, len(dataframe) - 1)
    for j in range(index + 1, last + 1):
        low = float(dataframe["low"].iloc[j])
        high = float(dataframe["high"].iloc[j])
        if low <= stop:
            return False
        if high >= take:
            return True
    close = float(dataframe["close"].iloc[last])
    return close > entry


def collect_events(
    dataframe: pd.DataFrame, params: dict[str, Any] | None = None
) -> list[Event]:
    params = dict(params or TREND_DEFAULTS)
    mask = trend_entry(dataframe, params)
    # Compute the indicators once: calling them again for every event made a
    # full-year window take minutes instead of seconds.
    prepared = trend_indicators(dataframe, params)
    events: list[Event] = []
    for index in range(len(dataframe)):
        if not bool(mask.iloc[index]):
            continue
        if index + 2 >= len(dataframe):
            break
        events.append(
            Event(
                ts=pd.Timestamp(dataframe["date"].iloc[index]).isoformat(),
                score=signal_score(dataframe, index, params, prepared),
                won=simulate(dataframe, index),
            )
        )
    return events


def _pava(probabilities: list[float], counts: list[int]) -> list[float]:
    """Pool adjacent violators so the calibrated curve never goes down."""
    blocks = [[p, c] for p, c in zip(probabilities, counts, strict=True)]
    index = 0
    while index < len(blocks) - 1:
        if blocks[index][0] <= blocks[index + 1][0]:
            index += 1
            continue
        left, right = blocks[index], blocks[index + 1]
        total = left[1] + right[1]
        merged = [(left[0] * left[1] + right[0] * right[1]) / total, total]
        blocks[index : index + 2] = [merged]
        index = max(index - 1, 0)
    return [value for value, _count in blocks]


@dataclass
class Calibrator:
    """Piecewise-constant, monotone map from score to win probability."""

    edges: list[float]
    probabilities: list[float]
    base_rate: float

    def predict(self, score: float) -> float:
        position = bisect.bisect_right(self.edges, score)
        position = min(position, len(self.probabilities) - 1)
        return self.probabilities[position]

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def fit_calibrator(events: list[Event], bins: int = 4) -> Calibrator:
    if not events:
        raise ValueError("no training events: cannot calibrate")
    ordered = sorted(events, key=lambda e: e.score)
    count = max(1, min(bins, len(ordered)))
    size = len(ordered) / count
    groups: list[list[Event]] = []
    for index in range(count):
        start = int(round(index * size))
        end = int(round((index + 1) * size)) if index < count - 1 else len(ordered)
        group = ordered[start:end]
        if group:
            groups.append(group)
    probabilities = [sum(e.won for e in group) / len(group) for group in groups]
    counts = [len(group) for group in groups]
    smoothed = _pava(probabilities, counts)
    edges = [max(group[-1].score for group in groups[:-1])] if len(groups) > 1 else []
    base_rate = sum(e.won for e in events) / len(events)
    return Calibrator(edges=edges, probabilities=smoothed, base_rate=base_rate)


def brier(events: list[Event], predict) -> float:
    if not events:
        return float("nan")
    return sum((predict(event.score) - (1.0 if event.won else 0.0)) ** 2 for event in events) / len(
        events
    )


def evaluate(calibrator: Calibrator, events: list[Event]) -> dict[str, Any]:
    base = brier(events, lambda _score: calibrator.base_rate)
    calibrated = brier(events, calibrator.predict)
    kept = [e for e in events if calibrator.predict(e.score) >= PROB_GATE]
    skipped = [e for e in events if calibrator.predict(e.score) < PROB_GATE]
    return {
        "test_events": len(events),
        "test_wins": sum(e.won for e in events),
        "brier_base_rate": None if not events else round(base, 6),
        "brier_calibrated": None if not events else round(calibrated, 6),
        "improved": bool(events) and calibrated < base,
        "gate": PROB_GATE,
        "kept_events": len(kept),
        "kept_wins": sum(e.won for e in kept),
        "skipped_events": len(skipped),
        "skipped_wins": sum(e.won for e in skipped),
        "skipped_wins_pct": None
        if not skipped
        else round(100.0 * sum(e.won for e in skipped) / len(skipped), 2),
        "kept_win_rate_pct": None
        if not kept
        else round(100.0 * sum(e.won for e in kept) / len(kept), 2),
    }


def calibrate_fold(
    train: pd.DataFrame,
    test: pd.DataFrame,
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    train_events = collect_events(train, params)
    test_events = collect_events(test, params)
    calibrator = fit_calibrator(train_events)
    result = {
        "params": dict(params or TREND_DEFAULTS),
        "train_events": len(train_events),
        "train_win_rate_pct": round(100.0 * calibrator.base_rate, 2),
        "calibrator": calibrator.as_dict(),
        "train_evaluation": evaluate(calibrator, train_events),
        "test": evaluate(calibrator, test_events),
    }
    return result


def load_pair(pair: str, data_dir: Path | None = None) -> pd.DataFrame | None:
    base = Path(data_dir) if data_dir is not None else DATA_DIR
    path = base / f"{pair.replace('/', '_')}-{TIMEFRAME}.feather"
    if not path.exists():
        return None
    return load_cached_ohlcv(path)


def run_learning(
    start: datetime,
    end: datetime,
    train_days: int = 270,
    test_days: int = 180,
    count: int = 4,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """Calibrate on each training window and score the next test window.

    ``data_dir`` overrides the candle cache, so CI can run the same code on a
    small synthetic set without downloading market data.
    """
    folds = make_folds(start, end, train_days, test_days, count)
    output: dict[str, Any] = {
        "method": (
            "Entry rule events on the training window, outcome simulated with the same "
            "stop, take profit and holding limit as the engine, monotone calibrator fit on "
            "train only, Brier score and gate measured on the later test window."
        ),
        "stop": STOP,
        "take": TAKE,
        "max_hold_candles": MAX_HOLD,
        "pairs": PAIRS,
        "folds": [],
    }
    for pair in PAIRS:
        frame = load_pair(pair, data_dir)
        if frame is None:
            continue
        for fold in folds:
            train = frame[
                (frame["date"] >= parse_ts(fold.train_start))
                & (frame["date"] < parse_ts(fold.train_end))
            ]
            test = frame[
                (frame["date"] >= parse_ts(fold.test_start))
                & (frame["date"] < parse_ts(fold.test_end))
            ]
            record = calibrate_fold(train, test)
            record["pair"] = pair
            record["fold"] = fold.index
            record["train_start"] = fold.train_start
            record["test_start"] = fold.test_start
            record["test_end"] = fold.test_end
            output["folds"].append(record)
    output["summary"] = summarize(output["folds"])
    return output


def summarize(folds: list[dict[str, Any]]) -> dict[str, Any]:
    tested = [f for f in folds if f["test"]["test_events"] > 0]
    improved = [f for f in tested if f["test"]["improved"]]
    kept = [f["test"]["kept_events"] for f in tested]
    skipped = [f["test"]["skipped_events"] for f in tested]
    return {
        "fold_pair_combinations": len(folds),
        "with_test_events": len(tested),
        "brier_improved": len(improved),
        "test_events": sum(f["test"]["test_events"] for f in tested),
        "test_wins": sum(f["test"]["test_wins"] for f in tested),
        "kept_events": sum(kept),
        "skipped_events": sum(skipped),
        "kept_win_rate_pct": _rate(
            sum(f["test"]["kept_wins"] for f in tested), sum(kept)
        ),
        "skipped_win_rate_pct": _rate(
            sum(f["test"]["skipped_wins"] for f in tested), sum(skipped)
        ),
    }


def _rate(numerator: int, denominator: int) -> float | None:
    if denominator == 0:
        return None
    return round(100.0 * numerator / denominator, 2)


def save_learning(result: dict[str, Any], path: Path) -> Path:
    import json

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return path
