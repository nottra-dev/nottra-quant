"""Measure the Block 6 filters on the real walk-forward folds.

Question per filter: does it help, hurt or do nothing, net of the same
costs the lab already charges? Three honest answers:

- regime filter (Part A): each lab strategy declares the regimes it is
  designed for. The filtered variant only enters when the candle regime is
  in that set. Measured by re-running the lab simulation on the same folds
  with the same chosen parameters — the parameters are picked on the
  training windows exactly as in ``lab_runner``, then both variants are
  replayed on the test windows.
- event exposure (Part B): stake x0.5 for 30 days after an extreme event.
  Implemented by scaling the profit of the trades opened inside such a
  window (same trades, half stake, same fees per unit). The scaling is
  exact because profit is linear in stake at a fixed fee rate.
- sentiment stake (Part C): stake x0.5 when the declared score of the entry
  day is very negative. The score needs RSS headlines, which only exist
  "now"; historically we have the Fear & Greed series. The historical
  proxy is therefore declared as such: the score of a day is the Fear &
  Greed component alone ((value-50)/50), which is <= -0.5 exactly when
  Fear & Greed <= 25. The measurement says whether halving the stake on
  those days helps; the live rule uses the full score.

Every variant reports net return, trades and max drawdown. Nothing is
activated by default unless its measured variant beats the base one.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from .context import fear_greed_history
from .costs import PAIRS, START_BALANCE
from .data import load_cached_ohlcv
from .events import event_exposure_factor, measure_all
from .files import atomic_write_json, atomic_write_text
from .lab_config import lab_entry, lab_grid, lab_names, lab_regimes
from .lab_runner import _fd_from_trades, _run_one
from .lab_signals import resample_candles
from .metrics import parse_ts
from .regime import classify_regimes
from .sentiment import SCORE_FACTOR, SCORE_THRESHOLD
from .walkforward import make_folds

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
EVAL_JSON = REPORTS / "market_eval.json"
EVAL_MD = REPORTS / "market-eval.md"
DATA_DIR = ROOT / "user_data" / "data" / "coinbase"
REGIME_LABELS = ("trend_up", "trend_down", "range", "fragile")

# Each lab strategy declares where it is designed to work. The regime filter
# variant may enter only in these regimes.
STRATEGY_REGIMES: dict[str, tuple[str, ...]] = {
    "TrendH1": ("trend_up",),
    "TrendH4": ("trend_up",),
    "TrendD1": ("trend_up",),
    "MeanRevTime": ("range", "trend_up"),
    "BreakoutVol": ("trend_up", "range"),
    "RelativeMomentum": ("trend_up", "trend_down", "range"),
    "TrendContext": ("trend_up",),
    "BuyHoldRef": ("trend_up", "trend_down", "range", "fragile"),
}


def _frame_for(pair: str, timeframe: str) -> pd.DataFrame:
    path = DATA_DIR / f"{pair.replace('/', '_')}-1h.feather"
    if not path.exists():
        return pd.DataFrame(columns=["date", "open", "high", "low", "close", "volume"])
    base = load_cached_ohlcv(path)
    return resample_candles(base, timeframe) if len(base) else base


def _regime_allowed(frame: pd.DataFrame, timeframe: str, allowed: tuple[str, ...]) -> pd.Series:
    if len(frame) == 0:
        return pd.Series(dtype=bool)
    labels = classify_regimes(frame.reset_index(drop=True), timeframe=timeframe)
    return labels.isin(allowed).reset_index(drop=True)


def _filter_trades_by_regime(
    trades: list[dict[str, Any]], frame: pd.DataFrame, timeframe: str, allowed: tuple[str, ...]
) -> list[dict[str, Any]]:
    """Keep only trades whose entry candle regime is allowed.

    The entry decision is made on the signal candle before the fill; the
    filter reads the regime of the last closed candle at that moment, which
    is the regime of the entry candle itself in this replay (the fill is
    the next open). The signal candle is the last candle with date <= the
    fill time minus one timeframe step; in practice the fill candle and the
    signal candle are adjacent, so the regime is read on the candle just
    before the fill. This is trailing only.
    """
    if not trades or len(frame) == 0:
        return []
    work = frame.reset_index(drop=True)
    labels = classify_regimes(work, timeframe=timeframe)
    date_to_pos = {stamp: i for i, stamp in enumerate(work["date"])}
    kept: list[dict[str, Any]] = []
    for trade in trades:
        fill = pd.Timestamp(trade["open_date"])
        pos = date_to_pos.get(fill)
        if pos is None:
            # Fallback: last candle strictly before the fill.
            before = work[work["date"] < fill]
            if len(before) == 0:
                continue
            pos = int(before.index[-1])
        signal_pos = max(0, pos - 1)
        if labels.iloc[signal_pos] in allowed:
            kept.append(trade)
    return kept


def _scale_trades(
    trades: list[dict[str, Any]], factor_of_open_date: Any
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for trade in trades:
        factor = float(factor_of_open_date(trade["open_date"]))
        if factor == 1.0:
            out.append(dict(trade))
            continue
        copy = dict(trade)
        copy["profit_abs"] = float(copy.get("profit_abs") or 0.0) * factor
        stake = float(copy.get("stake_amount") or 0.0)
        copy["profit_ratio"] = copy["profit_abs"] / stake if stake else 0.0
        copy["stake_amount"] = stake * factor
        out.append(copy)
    return out


def _metrics_row(trades: list[dict[str, Any]], start: datetime, end: datetime) -> dict[str, Any]:
    metrics = _fd_from_trades(trades, START_BALANCE, start, end)
    return {
        "trades": metrics.trades,
        "total_return_pct": metrics.total_return_pct,
        "max_drawdown_pct": metrics.max_drawdown_pct,
        "profit_factor": metrics.profit_factor,
        "expectancy_abs": metrics.expectancy_abs,
        "win_rate": metrics.win_rate,
    }


def _chosen_params(name: str, folds: Any, base_fee: float, fg_map: dict, funding_map: dict) -> list[dict[str, Any]]:
    """Re-run the training selection exactly as the lab does."""
    from .lab_runner import _train_score

    chosen: list[dict[str, Any]] = []
    for fold in folds:
        train_start, train_end = parse_ts(fold.train_start), parse_ts(fold.train_end)
        candidates = []
        for params in lab_grid(name):
            _trades, metrics = _run_one(
                name, params, train_start, train_end, START_BALANCE, base_fee, 0, fg_map, funding_map
            )
            candidates.append((params, metrics))
        best_params, _best_metrics = max(candidates, key=lambda item: _train_score(item[1]))
        chosen.append(best_params)
    return chosen


def evaluate_market(
    start: datetime | None = None,
    end: datetime | None = None,
    train_days: int = 270,
    test_days: int = 180,
    count: int = 4,
    strategies: list[str] | None = None,
) -> dict[str, Any]:
    from .lab_config import lab_costs

    start = start or datetime(2023, 6, 1, tzinfo=UTC)
    end = end or datetime(2026, 6, 1, tzinfo=UTC)
    folds = make_folds(start, end, train_days, test_days, count)
    costs = lab_costs()
    base_fee = costs["commission"] + costs["slippage"]

    fg_history = fear_greed_history()
    fg_map: dict[str, int | None] = {
        str(row["date"])[:10]: row.get("value") for row in fg_history if row.get("date")
    }
    events_payload = measure_all()
    measured_events = events_payload["events"]

    def fg_score_of(day_text: str) -> float | None:
        value = fg_map.get(day_text[:10])
        if value is None:
            return None
        return (float(value) - 50.0) / 50.0

    names = strategies or [n for n in lab_names() if n != "BuyHoldRef"]
    results: dict[str, Any] = {}
    regime_counts: dict[str, dict[str, int]] = {}
    for name in names:
        entry = lab_entry(name)
        timeframe = str(entry.get("timeframe") or "1h")
        allowed_declared = lab_regimes(name)
        allowed = allowed_declared if allowed_declared is not None else REGIME_LABELS
        allowed_cfg = list(allowed_declared) if allowed_declared is not None else []
        # Regime distribution over the whole study window (diagnostic).
        probe = _frame_for(PAIRS[0], timeframe)
        if len(probe):
            labels = classify_regimes(probe, timeframe=timeframe)
            regime_counts[name] = {label: int((labels == label).sum()) for label in REGIME_LABELS}
        chosen = _chosen_params(name, folds, base_fee, fg_map, {})
        base_trades: list[dict[str, Any]] = []
        regime_trades: list[dict[str, Any]] = []
        balance = START_BALANCE
        for fold, params in zip(folds, chosen, strict=True):
            test_start, test_end = parse_ts(fold.test_start), parse_ts(fold.test_end)
            trades, _metrics = _run_one(
                name, params, test_start, test_end, balance, base_fee, 0, fg_map, {}
            )
            base_trades.extend(trades)
            for pair in PAIRS:
                frame_full = _frame_for(pair, timeframe)
                window = frame_full[
                    (frame_full["date"] >= test_start) & (frame_full["date"] < test_end)
                ].reset_index(drop=True)
                pair_trades = [t for t in trades if t["pair"] == pair]
                regime_trades.extend(
                    _filter_trades_by_regime(pair_trades, window, timeframe, allowed)
                )
            balance = _fd_from_trades(trades, START_BALANCE, test_start, test_end).final_balance
        full_start, full_end = parse_ts(folds[0].test_start), parse_ts(folds[-1].test_end)
        event_trades = _scale_trades(
            base_trades, lambda d: event_exposure_factor(d, measured_events)
        )
        def _sentiment_factor(open_date: str) -> float:
            score = fg_score_of(str(open_date))
            if score is None:
                return 1.0
            return SCORE_FACTOR if score <= SCORE_THRESHOLD else 1.0

        sentiment_trades = _scale_trades(base_trades, _sentiment_factor)
        both_trades = _scale_trades(
            regime_trades,
            lambda d: event_exposure_factor(d, measured_events) * _sentiment_factor(d),
        )
        variants = {
            "base": base_trades,
            "regime_filter": regime_trades,
            "event_exposure": event_trades,
            "sentiment_stake": sentiment_trades,
            "regime_and_stakes": both_trades,
        }
        rows = {key: _metrics_row(value, full_start, full_end) for key, value in variants.items()}
        results[name] = {
            "timeframe": timeframe,
            "allowed_regimes": allowed_cfg,
            "regime_candle_counts_btc": regime_counts.get(name),
            "variants": rows,
            "chosen_params_per_fold": chosen,
        }

    payload = {
        "generated_at": datetime.now(UTC).isoformat(),
        "folds": [vars(f) for f in folds],
        "fees_per_side": base_fee,
        "sentiment_rule_historical_proxy": (
            "day score = Fear & Greed component (value-50)/50 from alternative.me daily "
            f"history; stake x{SCORE_FACTOR:g} when score <= {SCORE_THRESHOLD:g} "
            "(Fear & Greed <= 25). The live rule adds the RSS news component on top."
        ),
        "event_rule": events_payload["extreme_rule"],
        "results": results,
    }
    return payload


def verdict_lines(payload: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    for name, data in payload["results"].items():
        variants = data["variants"]
        base = variants["base"]
        parts = [f"{name}: base {base['total_return_pct']:+.2f}% ({base['trades']} trades, "
                 f"dd {base['max_drawdown_pct']:.2f}%)"]
        for key in ("regime_filter", "event_exposure", "sentiment_stake", "regime_and_stakes"):
            row = variants[key]
            delta = float(row["total_return_pct"]) - float(base["total_return_pct"])
            parts.append(
                f"{key} {row['total_return_pct']:+.2f}% ({row['trades']} trades, "
                f"dd {row['max_drawdown_pct']:.2f}%, delta {delta:+.2f}pp)"
            )
        lines.append(" | ".join(parts))
    return lines


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# Block 6 filters measured on the walk-forward folds",
        "",
        f"- generated: {payload['generated_at']}",
        f"- fees per side: {payload['fees_per_side']} (commission + slippage, same as the lab)",
        f"- sentiment proxy: {payload['sentiment_rule_historical_proxy']}",
        f"- event rule: {payload['event_rule']}",
        "",
        "| Strategy | Variant | Trades | Net return | Max drawdown | Profit factor |",
        "|---|---|---|---|---|---|",
    ]
    for name, data in payload["results"].items():
        for variant, row in data["variants"].items():
            pf = row["profit_factor"]
            pf_text = "non disponibile" if pf is None else f"{pf:.2f}"
            lines.append(
                f"| {name} | {variant} | {row['trades']} | {row['total_return_pct']:+.2f}% | "
                f"{row['max_drawdown_pct']:.2f}% | {pf_text} |"
            )
    lines.append("")
    lines.append("## Verdicts")
    lines.append("")
    for line in verdict_lines(payload):
        lines.append(f"- {line}")
    lines.append("")
    lines.append(
        "A filter is switched on by default only when its variant beats the base "
        "variant on these folds. Otherwise it stays declared and off."
    )
    lines.append("")
    return "\n".join(lines)


def write_evaluation(**kwargs: Any) -> dict[str, Any]:
    payload = evaluate_market(**kwargs)
    REPORTS.mkdir(parents=True, exist_ok=True)
    atomic_write_json(EVAL_JSON, payload)
    atomic_write_text(EVAL_MD, render_markdown(payload))
    return payload
