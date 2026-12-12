"""Block 8: honest comparison of every strategy against buy & hold.

Same procedure for old and new strategies: walk-forward folds (parameters
chosen on training windows only), then the out-of-sample 2022 period with
fixed first-grid parameters (never chosen on that period), then a
one-parameter-at-a-time sensitivity on the in-sample folds.

Acceptance rule (reports/acceptance-rule.md, written before measuring):
a strategy leaves the laboratory only if it beats buy & hold
out-of-sample with at least 30 trades, parameters hold under small
changes, and the in-sample result is not deeply negative.
Small samples are declared "campione insufficiente".
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .costs import START_BALANCE
from .files import atomic_write_json, atomic_write_text
from .lab_config import lab_costs, lab_entry, lab_grid, lab_names
from .lab_runner import _fd_from_trades, _run_one, _train_score
from .metrics import parse_ts
from .walkforward import make_folds

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
COMPARE_JSON = REPORTS / "block8_comparison.json"
COMPARE_MD = REPORTS / "block8-comparison.md"

INSAMPLE_START = datetime(2023, 6, 1, tzinfo=UTC)
INSAMPLE_END = datetime(2026, 6, 1, tzinfo=UTC)
TRAIN_DAYS = 270
TEST_DAYS = 180
FOLDS = 4
OOS_START = datetime(2022, 1, 1, tzinfo=UTC)
OOS_END = datetime(2023, 3, 1, tzinfo=UTC)
MIN_OOS_TRADES = 30
NON_MISURATO = "non misurato"


def _row(trades: list[dict[str, Any]], start: datetime, end: datetime, balance: float = START_BALANCE) -> dict[str, Any]:
    metrics = _fd_from_trades(trades, balance, start, end)
    data = metrics.as_dict()
    data["wins"] = metrics.wins
    data["losses"] = metrics.losses
    return data


def _choose(name: str, folds: Any, base_fee: float) -> list[dict[str, Any]]:
    chosen: list[dict[str, Any]] = []
    grid = lab_grid(name)
    if name == "BuyHoldRef":
        return [{} for _ in folds]
    for fold in folds:
        train_start, train_end = parse_ts(fold.train_start), parse_ts(fold.train_end)
        candidates = []
        for params in grid:
            _t, metrics = _run_one(name, params, train_start, train_end, START_BALANCE, base_fee, 0, {}, {}, regime_filter=False)
            candidates.append((params, metrics))
        best, _m = max(candidates, key=lambda item: _train_score(item[1]))
        chosen.append(best)
    return chosen


def _run_folds(name: str, chosen: list[dict[str, Any]], folds: Any, base_fee: float,
               overrides: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    trades: list[dict[str, Any]] = []
    balance = START_BALANCE
    for fold, params in zip(folds, chosen, strict=True):
        test_start, test_end = parse_ts(fold.test_start), parse_ts(fold.test_end)
        merged = dict(params)
        if overrides:
            merged.update(overrides)
        fold_trades, fold_metrics = _run_one(
            name, merged, test_start, test_end, balance, base_fee, 0, {}, {}, regime_filter=False
        )
        balance = fold_metrics.final_balance
        trades.extend(fold_trades)
    return trades


# One key parameter per strategy for the sensitivity check (declared here,
# before measuring): nearby value, one at a time.
SENSITIVITY_KEYS: dict[str, tuple[str, Any, Any]] = {
    "TrendH1": ("adx_min", 20.0, 25.0),
    "TrendH4": ("adx_min", 20.0, 25.0),
    "TrendD1": ("adx_min", 20.0, 25.0),
    "MeanRevTime": ("bb_std", 2.0, 2.5),
    "BreakoutVol": ("lookback", 20, 55),
    "TrendContext": ("fear_greed_min", 20, 25),
    "VolNormTrend": ("atr_ref_window", 168, 336),
    "MeanRevRange": ("bb_std", 2.0, 2.5),
    "BreakoutVol2": ("vol_mult", 1.5, 1.8),
    "CashStrong": ("adx_min", 25.0, 30.0),
}


def evaluate() -> dict[str, Any]:
    costs = lab_costs()
    base_fee = costs["commission"] + costs["slippage"]
    folds = make_folds(INSAMPLE_START, INSAMPLE_END, TRAIN_DAYS, TEST_DAYS, FOLDS)
    full_start = parse_ts(folds[0].test_start)
    full_end = parse_ts(folds[-1].test_end)

    names = lab_names()
    results: dict[str, Any] = {}
    for name in names:
        entry = lab_entry(name)
        chosen = _choose(name, folds, base_fee)
        insample_trades = _run_folds(name, chosen, folds, base_fee)
        insample = _row(insample_trades, full_start, full_end)

        fixed = lab_grid(name)[0] if lab_grid(name) else {}
        oos_trades, _ = _run_one(name, fixed, OOS_START, OOS_END, START_BALANCE, base_fee, 0, {}, {}, regime_filter=False)
        oos = _row(oos_trades, OOS_START, OOS_END)

        sens = None
        key = SENSITIVITY_KEYS.get(name)
        if key is not None:
            param, _base, alt = key
            alt_trades = _run_folds(name, chosen, folds, base_fee, overrides={param: alt})
            sens = {"parameter": param, "alt_value": alt, **_row(alt_trades, full_start, full_end)}

        results[name] = {
            "label": entry.get("label") or name,
            "economic_reason": entry.get("economic_reason"),
            "timeframe": str(entry.get("timeframe") or "1h"),
            "chosen_params": chosen,
            "oos_fixed_params": fixed,
            "insample": insample,
            "out_of_sample": oos,
            "sensitivity": sens,
        }

    ref = results.get("BuyHoldRef") or {}
    ref_oos = float((ref.get("out_of_sample") or {}).get("total_return_pct") or 0.0)
    ref_in = float((ref.get("insample") or {}).get("total_return_pct") or 0.0)
    for name, data in results.items():
        if name == "BuyHoldRef":
            data["verdict"] = "reference row"
            data["passes_rule"] = None
            continue
        oos = data["out_of_sample"]
        ins = data["insample"]
        checks = {
            "oos_beats_reference": float(oos["total_return_pct"]) > ref_oos,
            "oos_trades_ge_30": int(oos["trades"]) >= MIN_OOS_TRADES,
            "insample_not_deeply_negative": float(ins["total_return_pct"]) > -5.0,
        }
        sens_ok = True
        if data.get("sensitivity") is not None:
            sens_ok = float(data["sensitivity"]["total_return_pct"]) > 0.0
        checks["sensitivity_holds"] = sens_ok
        data["checks"] = checks
        data["passes_rule"] = bool(all(checks.values()))
        if int(oos["trades"]) < MIN_OOS_TRADES:
            data["verdict"] = "laboratorio (campione insufficiente fuori campione)"
        elif data["passes_rule"]:
            data["verdict"] = "promossa: passa la regola di accettazione"
        else:
            data["verdict"] = "laboratorio (non passa la regola di accettazione)"
        data["oos_reference_return_pct"] = ref_oos
        data["insample_reference_return_pct"] = ref_in

    payload = {
        "generated_at": datetime.now(UTC).isoformat(),
        "rule_file": "reports/acceptance-rule.md",
        "fees_per_side": base_fee,
        "insample_window": {"start": INSAMPLE_START.isoformat(), "end": INSAMPLE_END.isoformat(), "folds": len(folds)},
        "oos_window": {"start": OOS_START.isoformat(), "end": OOS_END.isoformat()},
        "reference": {"insample_return_pct": ref_in, "oos_return_pct": ref_oos},
        "results": results,
    }
    return payload


def _pct(value: Any) -> str:
    if isinstance(value, (int, float)):
        return f"{value:+.2f}%"
    return NON_MISURATO


def _pf(value: Any) -> str:
    if isinstance(value, (int, float)):
        return f"{value:.2f}"
    return NON_MISURATO


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# Block 8 comparison: every strategy, same procedure, same costs",
        "",
        f"- generated: {payload['generated_at']}",
        f"- fees per side: {payload['fees_per_side']} (commission + slippage)",
        "- acceptance rule: `reports/acceptance-rule.md` (written before measuring)",
        "- parameters are chosen on training windows only; the out-of-sample period uses the fixed first grid row",
        f"- buy & hold: in-sample {_pct(payload['reference']['insample_return_pct'])}, "
        f"out-of-sample {_pct(payload['reference']['oos_return_pct'])}",
        "",
        "## In-sample walk-forward (test windows, 4 folds)",
        "",
        "| Strategy | Trades | Wins | Net return | Max drawdown | Profit factor | Verdict |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, data in payload["results"].items():
        m = data["insample"]
        lines.append(
            f"| {name} | {m['trades']} | {m['wins']} | {_pct(m['total_return_pct'])} | "
            f"{_pct(m['max_drawdown_pct'])} | {_pf(m['profit_factor'])} | {data['verdict']} |"
        )
    lines += [
        "",
        "## Out-of-sample 2022-01-01 to 2023-03-01 (never used for picking)",
        "",
        "| Strategy | Trades | Wins | Net return | Max drawdown | Profit factor | Sample |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, data in payload["results"].items():
        m = data["out_of_sample"]
        sample = "ok" if int(m["trades"]) >= MIN_OOS_TRADES else "campione insufficiente"
        lines.append(
            f"| {name} | {m['trades']} | {m['wins']} | {_pct(m['total_return_pct'])} | "
            f"{_pct(m['max_drawdown_pct'])} | {_pf(m['profit_factor'])} | {sample} |"
        )
    lines += [
        "",
        "## Sensitivity: one parameter changed (in-sample)",
        "",
        "| Strategy | Changed parameter | New value | Trades | Net return | Holds (>0) |",
        "|---|---|---|---|---|---|",
    ]
    for name, data in payload["results"].items():
        sens = data.get("sensitivity")
        if sens is None:
            lines.append(f"| {name} | non misurato | non misurato | non misurato | non misurato | non misurato |")
            continue
        lines.append(
            f"| {name} | {sens['parameter']} | {sens['alt_value']} | {sens['trades']} | "
            f"{_pct(sens['total_return_pct'])} | {'yes' if float(sens['total_return_pct']) > 0 else 'no'} |"
        )
    lines += ["", "## Decision per strategy", ""]
    for name, data in payload["results"].items():
        if name == "BuyHoldRef":
            continue
        reason = data.get("economic_reason") or "non dichiarata"
        checks = data.get("checks") or {}
        lines.append(
            f"- {name}: {data['verdict']} (checks: {json.dumps(checks)}); reason: {reason}"
        )
    lines.append("")
    return "\n".join(lines)


def write_comparison() -> dict[str, Any]:
    payload = evaluate()
    REPORTS.mkdir(parents=True, exist_ok=True)
    atomic_write_json(COMPARE_JSON, payload)
    atomic_write_text(COMPARE_MD, render_markdown(payload))
    return payload
