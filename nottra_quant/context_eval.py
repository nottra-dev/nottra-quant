"""Does the context help the decisions, or not? Measured, never guessed.

The question is answered on the walk-forward folds already stored in
``reports/``. For every TrendVol trade we look up the Fear & Greed value of
the entry day and call the trade a "context trade" only when the context
would have let it through. The context-active column then contains exactly
the trades that survive, so the two columns are comparable trade by trade,
fold by fold.

Rule under test (fixed here, before looking at the numbers):

- let the trade through when the daily Fear & Greed value is above 20
  (not extreme fear); block it otherwise.

The answer is written as a Markdown table. If the context column is not
better, the file says so in plain words and the dashboard shows the same line.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .context import fear_greed_history
from .files import atomic_write_text
from .metrics import parse_ts

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
CONTEXT_REPORT = REPORTS / "comparison.md"
RESULT_PATHS = (
    REPORTS / "walkforward.json",
    REPORTS / "walkforward_regime.json",
    REPORTS / "walkforward_stake.json",
    REPORTS / "walkforward_freqai.json",
)
STRATEGY = "TrendVol"
FEAR_GREED_MIN = 20


def context_allows(value: int | None, minimum: int = FEAR_GREED_MIN) -> bool:
    """True when the day's Fear & Greed value lets the trade through."""
    return value is not None and value > minimum


def _folds_by_strategy(paths: list[Path]) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for path in paths:
        if not path.exists():
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        for name, data in (payload.get("strategies") or {}).items():
            found[name] = data
    return found


def _return_pct(trades: list[dict[str, Any]], start_balance: float) -> float:
    total = sum(float(trade.get("profit_abs") or 0.0) for trade in trades)
    return (start_balance + total) / start_balance * 100.0 - 100.0 if start_balance else 0.0


def _day_value(history: list[dict[str, Any]], day: str) -> int | None:
    for row in history:
        if row["date"][:10] == day:
            return row["value"]
    return None


def evaluate(
    paths: list[Path] | None = None,
    history: list[dict[str, Any]] | None = None,
    start_balance: float = 10_000.0,
    minimum: int = FEAR_GREED_MIN,
    strategy: str = STRATEGY,
) -> dict[str, Any]:
    """Compare the strategy with and without the Fear & Greed gate, fold by fold."""
    files = list(paths) if paths is not None else list(RESULT_PATHS)
    strategies = _folds_by_strategy(files)
    if strategy not in strategies:
        raise ValueError(f"no {strategy} results in {[str(p) for p in files]}")
    series = list(history) if history is not None else fear_greed_history()
    rows: list[dict[str, Any]] = []
    total_base = 0.0
    total_ctx = 0.0
    kept = 0
    skipped = 0
    balance_base = start_balance
    balance_ctx = start_balance
    for fold in strategies[strategy].get("folds", []):
        trades = fold.get("test_trades") or []
        kept_trades = []
        for trade in trades:
            stamp = parse_ts(trade["open_date"]).date().isoformat()
            if context_allows(_day_value(series, stamp), minimum):
                kept_trades.append(trade)
        base_ret = _return_pct(trades, balance_base)
        ctx_ret = _return_pct(kept_trades, balance_ctx)
        balance_base = balance_base * (1.0 + base_ret / 100.0)
        balance_ctx = balance_ctx * (1.0 + ctx_ret / 100.0)
        total_base += base_ret
        total_ctx += ctx_ret
        kept += len(kept_trades)
        skipped += len(trades) - len(kept_trades)
        rows.append(
            {
                "fold": fold.get("fold", len(rows) + 1),
                "test_start": str(fold.get("test_start", ""))[:10],
                "test_end": str(fold.get("test_end", ""))[:10],
                "base_trades": len(trades),
                "context_trades": len(kept_trades),
                "base_return_pct": round(base_ret, 4),
                "context_return_pct": round(ctx_ret, 4),
                "delta_pct": round(ctx_ret - base_ret, 4),
            }
        )
    better = total_ctx > total_base
    verdict = (
        "The context gate improved the result on these folds."
        if better
        else "The context gate did not improve the result on these folds: "
        "context stays informative only and does not change any decision."
    )
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "strategy": strategy,
        "rule": f"block the entry when the daily Fear & Greed value is <= {minimum}",
        "source": "Alternative.me daily Fear & Greed history",
        "folds": rows,
        "total_base_pct_sum": round(total_base, 4),
        "total_context_pct_sum": round(total_ctx, 4),
        "compounded_base_pct": round((balance_base / start_balance - 1.0) * 100.0, 4),
        "compounded_context_pct": round((balance_ctx / start_balance - 1.0) * 100.0, 4),
        "kept_trades": kept,
        "skipped_trades": skipped,
        "context_helps": better,
        "verdict": verdict,
    }


def render_markdown(result: dict[str, Any]) -> str:
    lines = [
        "# Does the context help the decisions?",
        "",
        "Measured on the walk-forward folds already stored in `reports/`.",
        f"Strategy: **{result['strategy']}**. Rule under test: {result['rule']}.",
        f"Source: {result['source']} (daily values, UTC days).",
        "The context column contains exactly the trades that survive the rule,",
        "with the same compounding as the walk-forward tables. Nothing is simulated",
        "again: the trades are the stored out-of-sample trades.",
        "",
        "| Fold | Test window | Trades, no context | Return, no context | "
        "Trades, with context | Return, with context | Difference |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in result["folds"]:
        lines.append(
            f"| {row['fold']} | {row['test_start']} to {row['test_end']} | "
            f"{row['base_trades']} | {row['base_return_pct']:.2f}% | "
            f"{row['context_trades']} | {row['context_return_pct']:.2f}% | "
            f"{row['delta_pct']:+.2f}% |"
        )
    lines += [
        "",
        f"- Compounded return without context: **{result['compounded_base_pct']:.2f}%**",
        f"- Compounded return with context: **{result['compounded_context_pct']:.2f}%**",
        f"- Trades kept: {result['kept_trades']}; trades blocked by the rule: "
        f"{result['skipped_trades']}.",
        "",
        f"**Verdict: {result['verdict']}**",
        "",
    ]
    return "\n".join(lines)


def write_comparison(
    out_path: Path | None = None,
    paths: list[Path] | None = None,
    history: list[dict[str, Any]] | None = None,
) -> Path:
    result = evaluate(paths=paths, history=history)
    target = Path(out_path) if out_path is not None else CONTEXT_REPORT
    atomic_write_text(target, render_markdown(result))
    return target
