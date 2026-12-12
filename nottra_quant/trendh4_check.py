"""Block 7: is TrendH4 + regime filter a real edge, or a lucky sample?

Checks, all net of the lab fees (commission + slippage per side):

1. In-sample walk-forward (same folds as the lab): TrendH4 with the regime
   filter decided at entry inside the simulation (``_run_one`` with
   ``regime_filter=True``), reported per fold — never a post-hoc trade cut.
   Buy-and-hold on the same test windows is the reference.
2. Out-of-sample: the 2022 bear-market period (2022-01-01..2023-02-28),
   which is outside the lab walk-forward windows. One fixed parameter set
   (the first grid row) is used on purpose: picking parameters on the
   out-of-sample period would contaminate it. Three variants on the same
   period and the same costs: TrendH4+regime, TrendH4 plain, buy & hold.
3. Sensitivity: one regime parameter at a time (ATR window, MA fast/slow,
   minimum volume ratio) at three values each, on the in-sample folds.
4. Minimal statistics: trades, wins, average per-trade return, fold count.

Decision rule (declared before the numbers were read): the filter is
enabled for TrendH4 only if it beats buy & hold out-of-sample, beats the
plain variant in-sample, and does not collapse under small parameter
changes. The verdict is written to reports/block7-trendh4.md and, when the
rule passes, the per-strategy switch in configs/strategies.json turns the
filter on for TrendH4 only. Otherwise it stays off.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .costs import START_BALANCE
from .files import atomic_write_json, atomic_write_text
from .lab_config import lab_costs, lab_entry, lab_grid, lab_regimes
from .lab_runner import _fd_from_trades, _run_one, _train_score
from .metrics import parse_ts
from .walkforward import make_folds

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
CHECK_JSON = REPORTS / "block7_trendh4.json"
CHECK_MD = REPORTS / "block7-trendh4.md"

STRATEGY = "TrendH4"
REFERENCE = "BuyHoldRef"
INSAMPLE_START = datetime(2023, 6, 1, tzinfo=UTC)
INSAMPLE_END = datetime(2026, 6, 1, tzinfo=UTC)
TRAIN_DAYS = 270
TEST_DAYS = 180
FOLDS = 4
OOS_START = datetime(2022, 1, 1, tzinfo=UTC)
OOS_END = datetime(2023, 3, 1, tzinfo=UTC)
NON_MISURATO = "non misurato"

SENSITIVITY: dict[str, list[Any]] = {
    "atr_window": [7, 14, 28],
    "ma_fast_ma_slow": [(30, 120), (50, 200), (80, 250)],
    "volume_min_ratio": [0.0, 0.8, 1.2],
}


def _row(label: str, trades: list[dict[str, Any]], start: datetime, end: datetime, balance: float = START_BALANCE) -> dict[str, Any]:
    metrics = _fd_from_trades(trades, balance, start, end)
    data = metrics.as_dict()
    data["label"] = label
    data["wins"] = metrics.wins
    data["losses"] = metrics.losses
    return data


def _choose_params(entry: dict[str, Any], folds: Any, base_fee: float) -> list[dict[str, Any]]:
    """Pick parameters on each training window, exactly as the lab does."""
    chosen: list[dict[str, Any]] = []
    for fold in folds:
        train_start, train_end = parse_ts(fold.train_start), parse_ts(fold.train_end)
        candidates = []
        for params in lab_grid(STRATEGY):
            _trades, metrics = _run_one(
                STRATEGY, params, train_start, train_end, START_BALANCE,
                base_fee, 0, {}, {}, regime_filter=False,
            )
            candidates.append((params, metrics))
        best_params, _best = max(candidates, key=lambda item: _train_score(item[1]))
        chosen.append(best_params)
    return chosen


def evaluate_trendh4() -> dict[str, Any]:
    costs = lab_costs()
    base_fee = costs["commission"] + costs["slippage"]
    entry = lab_entry(STRATEGY)
    folds = make_folds(INSAMPLE_START, INSAMPLE_END, TRAIN_DAYS, TEST_DAYS, FOLDS)

    # --- 1. In-sample, per fold, filter inside the simulation. -------------
    chosen = _choose_params(entry, folds, base_fee)
    fold_rows: list[dict[str, Any]] = []
    plain_trades: list[dict[str, Any]] = []
    filtered_trades: list[dict[str, Any]] = []
    ref_trades: list[dict[str, Any]] = []
    # Each variant carries its balance from fold to fold, like the lab.
    balances = {"plain": START_BALANCE, "filtered": START_BALANCE, "reference": START_BALANCE}
    for fold, params in zip(folds, chosen, strict=True):
        test_start, test_end = parse_ts(fold.test_start), parse_ts(fold.test_end)
        plain, plain_metrics = _run_one(STRATEGY, params, test_start, test_end, balances["plain"], base_fee, 0, {}, {}, regime_filter=False)
        filtered, filtered_metrics = _run_one(STRATEGY, params, test_start, test_end, balances["filtered"], base_fee, 0, {}, {}, regime_filter=True)
        reference, ref_metrics = _run_one(REFERENCE, {}, test_start, test_end, balances["reference"], base_fee, 0, {}, {}, regime_filter=False)
        balances["plain"] = plain_metrics.final_balance
        balances["filtered"] = filtered_metrics.final_balance
        balances["reference"] = ref_metrics.final_balance
        plain_trades.extend(plain)
        filtered_trades.extend(filtered)
        ref_trades.extend(reference)
        fold_rows.append(
            {
                "fold": fold.index,
                "test_start": fold.test_start,
                "test_end": fold.test_end,
                "chosen_params": params,
                "plain": _row("plain", plain, test_start, test_end),
                "filtered": _row("filtered", filtered, test_start, test_end),
                "reference": _row("reference", reference, test_start, test_end),
            }
        )
    full_start = parse_ts(folds[0].test_start)
    full_end = parse_ts(folds[-1].test_end)
    insample = {
        "plain": _row("plain", plain_trades, full_start, full_end),
        "filtered": _row("filtered", filtered_trades, full_start, full_end),
        "reference": _row("reference", ref_trades, full_start, full_end),
        "folds": fold_rows,
        "allowed_regimes": list(lab_regimes(STRATEGY) or ()),
    }

    # --- 2. Out-of-sample, fixed first grid row (no picking on OOS). -------
    fixed_params = lab_grid(STRATEGY)[0]
    oos_plain_trades, _ = _run_one(STRATEGY, fixed_params, OOS_START, OOS_END, START_BALANCE, base_fee, 0, {}, {}, regime_filter=False)
    oos_filtered_trades, _ = _run_one(STRATEGY, fixed_params, OOS_START, OOS_END, START_BALANCE, base_fee, 0, {}, {}, regime_filter=True)
    oos_ref_trades, _ = _run_one(REFERENCE, {}, OOS_START, OOS_END, START_BALANCE, base_fee, 0, {}, {}, regime_filter=False)
    oos = {
        "start": OOS_START.isoformat(),
        "end": OOS_END.isoformat(),
        "fixed_params": fixed_params,
        "plain": _row("plain", oos_plain_trades, OOS_START, OOS_END),
        "filtered": _row("filtered", oos_filtered_trades, OOS_START, OOS_END),
        "reference": _row("reference", oos_ref_trades, OOS_START, OOS_END),
    }

    # --- 3. Sensitivity, one parameter at a time, in-sample full period. ---
    sensitivity: list[dict[str, Any]] = []
    for parameter, values in SENSITIVITY.items():
        for value in values:
            if parameter == "ma_fast_ma_slow":
                fast, slow = value
                limits: dict[str, Any] = {"ma_fast": int(fast), "ma_slow": int(slow)}
                label = f"MA{fast}/{slow}"
            else:
                limits = {parameter: value}
                label = str(value)
            trades: list[dict[str, Any]] = []
            balance = START_BALANCE
            for fold, params in zip(folds, chosen, strict=True):
                test_start, test_end = parse_ts(fold.test_start), parse_ts(fold.test_end)
                fold_trades, fold_metrics = _run_one(
                    STRATEGY, params, test_start, test_end, balance,
                    base_fee, 0, {}, {}, regime_filter=True, regime_limits=limits,
                )
                balance = fold_metrics.final_balance
                trades.extend(fold_trades)
            row = _row(f"{parameter}={label}", trades, full_start, full_end)
            row["parameter"] = parameter
            row["value"] = label
            sensitivity.append(row)

    payload = {
        "generated_at": datetime.now(UTC).isoformat(),
        "strategy": STRATEGY,
        "reference": REFERENCE,
        "fees_per_side": base_fee,
        "insample_window": {"start": INSAMPLE_START.isoformat(), "end": INSAMPLE_END.isoformat(),
                            "train_days": TRAIN_DAYS, "test_days": TEST_DAYS, "folds": len(folds)},
        "insample": insample,
        "out_of_sample": oos,
        "sensitivity": sensitivity,
    }
    payload["decision"] = decide(payload)
    return payload


def _beats(row: dict[str, Any], other: dict[str, Any]) -> bool:
    return float(row["total_return_pct"]) > float(other["total_return_pct"])


def decide(payload: dict[str, Any]) -> dict[str, Any]:
    """Declared rule: enable only if OOS beats buy & hold, in-sample beats
    plain, and sensitivity does not collapse."""
    insample = payload["insample"]
    oos = payload["out_of_sample"]
    plain = insample["plain"]
    filtered = insample["filtered"]
    reference = insample["reference"]
    oos_plain = oos["plain"]
    oos_filtered = oos["filtered"]
    oos_reference = oos["reference"]

    checks = {
        "oos_filtered_beats_reference": _beats(oos_filtered, oos_reference),
        "oos_filtered_beats_plain": _beats(oos_filtered, oos_plain),
        "insample_filtered_beats_plain": _beats(filtered, plain),
        "insample_filtered_beats_reference": _beats(filtered, reference),
    }
    sensitivity_rows = payload.get("sensitivity") or []
    positive = sum(1 for row in sensitivity_rows if float(row["total_return_pct"]) > 0)
    checks["sensitivity_mostly_positive"] = positive >= max(1, len(sensitivity_rows) - 2) if sensitivity_rows else False
    checks["sensitivity_positive_count"] = positive
    checks["sensitivity_count"] = len(sensitivity_rows)
    checks["sensitivity_vs_reference"] = sum(
        1 for row in sensitivity_rows if float(row["total_return_pct"]) > float(reference["total_return_pct"])
    )

    # Small samples cannot carry a default-on decision.
    stats_ok = int(filtered["trades"]) >= 20 and int(oos_filtered["trades"]) >= 10
    checks["sample_large_enough"] = stats_ok
    enabled = bool(
        checks["oos_filtered_beats_reference"]
        and checks["oos_filtered_beats_plain"]
        and checks["insample_filtered_beats_plain"]
        and checks["sensitivity_mostly_positive"]
        and stats_ok
    )
    return {"enable_for_trendh4": enabled, "checks": checks}


def _pct(value: Any) -> str:
    if isinstance(value, (int, float)):
        return f"{value:+.2f}%"
    return NON_MISURATO


def _fmt(value: Any) -> str:
    if isinstance(value, (int, float)):
        return f"{value:g}"
    return NON_MISURATO


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# Block 7: TrendH4 + regime filter, checked properly",
        "",
        f"- generated: {payload['generated_at']}",
        f"- fees per side: {payload['fees_per_side']} (commission + slippage, same as the lab)",
        "- the regime filter decides at entry inside the simulation; no trade is removed after the fact",
        "",
        "## 1. In-sample walk-forward, per fold",
        "",
        "| Fold | Test window | Variant | Trades | Net return | Max drawdown | Wins |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in payload["insample"]["folds"]:
        for variant in ("plain", "filtered", "reference"):
            data = row[variant]
            lines.append(
                f"| {row['fold']} | {str(row['test_start'])[:10]} to {str(row['test_end'])[:10]} | {variant} | "
                f"{data['trades']} | {_pct(data['total_return_pct'])} | {_pct(data['max_drawdown_pct'])} | {data['wins']} |"
            )
    insample = payload["insample"]
    lines += [
        "",
        "### In-sample totals (all test windows)",
        "",
        "| Variant | Trades | Wins | Losses | Avg per trade | Net return | Max drawdown | Profit factor |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for variant in ("plain", "filtered", "reference"):
        data = insample[variant]
        pf = data["profit_factor"]
        pf_text = "non misurato" if pf is None else f"{pf:.2f}"
        lines.append(
            f"| {variant} | {data['trades']} | {data['wins']} | {data['losses']} | "
            f"{_pct(data['expectancy_pct'] * 100 if isinstance(data.get('expectancy_pct'), (int, float)) else NON_MISURATO)} | "
            f"{_pct(data['total_return_pct'])} | {_pct(data['max_drawdown_pct'])} | {pf_text} |"
        )
    lines += [
        "",
        f"Folds measured: {len(insample['folds'])}. Allowed regimes for TrendH4: "
        f"{', '.join(insample['allowed_regimes']) or NON_MISURATO}.",
        "",
        "## 2. Out-of-sample (2022 bear market, never used for picking)",
        "",
        f"- period: {payload['out_of_sample']['start'][:10]} to {payload['out_of_sample']['end'][:10]}",
        f"- fixed parameters (first grid row, not chosen on this period): {payload['out_of_sample']['fixed_params']}",
        "",
        "| Variant | Trades | Wins | Losses | Avg per trade | Net return | Max drawdown |",
        "|---|---|---|---|---|---|---|",
    ]
    for variant in ("plain", "filtered", "reference"):
        data = payload["out_of_sample"][variant]
        lines.append(
            f"| {variant} | {data['trades']} | {data['wins']} | {data['losses']} | "
            f"{_pct(data['expectancy_pct'] * 100 if isinstance(data.get('expectancy_pct'), (int, float)) else NON_MISURATO)} | "
            f"{_pct(data['total_return_pct'])} | {_pct(data['max_drawdown_pct'])} |"
        )
    lines += [
        "",
        "## 3. Sensitivity (one parameter at a time, in-sample)",
        "",
        "| Parameter | Value | Trades | Net return | Max drawdown |",
        "|---|---|---|---|---|",
    ]
    for row in payload["sensitivity"]:
        lines.append(
            f"| {row['parameter']} | {row['value']} | {row['trades']} | "
            f"{_pct(row['total_return_pct'])} | {_pct(row['max_drawdown_pct'])} |"
        )
    decision = payload["decision"]
    lines += [
        "",
        "## 4. Decision",
        "",
        f"- enable the regime filter for TrendH4 by default: **{'yes' if decision['enable_for_trendh4'] else 'no'}**",
        f"- checks: {json.dumps(decision['checks'], default=str)}",
        "",
        "Rule: enable only if the filtered variant beats buy & hold out-of-sample,",
        "beats the plain variant in-sample, and stays positive under small parameter changes.",
        "A small trade count vetoes enabling, and every veto is written above.",
        "",
    ]
    return "\n".join(lines)


def write_check() -> dict[str, Any]:
    payload = evaluate_trendh4()
    REPORTS.mkdir(parents=True, exist_ok=True)
    atomic_write_json(CHECK_JSON, payload)
    atomic_write_text(CHECK_MD, render_markdown(payload))
    return payload
