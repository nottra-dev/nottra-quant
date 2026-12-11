"""Weekly paper-trading review, written from stored data only.

The report answers three questions in plain words:

- what the system saw and decided during the week,
- what it learned when predictions were compared with outcomes,
- where it was wrong, and what it would change next week.

It reads the decision log (SQLite), the calibration results and the
walk-forward results. It writes Markdown. It never invents a number: when a
file is missing, the section says so.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from .decisions import DecisionLog

DEFAULT_DB = Path("paper/decisions.sqlite")


def load_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _window(now: datetime, days: int) -> tuple[str, str]:
    end = now
    start = now - timedelta(days=days)
    return start.isoformat(), end.isoformat()


def _pct(value: float | None, digits: int = 2) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}%"


def decision_section(log: DecisionLog, start: str, end: str) -> dict[str, Any]:
    rows = log.rows(limit=100_000)
    in_window = [row for row in rows if start <= row.ts <= end]
    entries = [row for row in in_window if row.signal == "enter"]
    exits = [row for row in in_window if row.signal == "exit"]
    holds = [row for row in in_window if row.signal == "hold"]
    closed = [row for row in entries if row.outcome_pct is not None]
    wins = [row for row in closed if row.outcome == "win"]
    return {
        "rows": len(in_window),
        "entries": len(entries),
        "exits": len(exits),
        "holds": len(holds),
        "closed": closed,
        "wins": wins,
        "win_rate_pct": None if not closed else 100.0 * len(wins) / len(closed),
        "mean_pct": None if not closed else sum(r.outcome_pct for r in closed) / len(closed),
        "worst": sorted(closed, key=lambda r: r.outcome_pct)[:3],
        "best": sorted(closed, key=lambda r: r.outcome_pct, reverse=True)[:3],
        "examples": entries[-3:],
    }


def learning_section(learning: dict[str, Any] | None) -> dict[str, Any]:
    if not learning:
        return {"available": False}
    summary = learning.get("summary", {})
    improved = summary.get("brier_improved", 0)
    tested = summary.get("with_test_events", 0)
    return {
        "available": True,
        "combinations": summary.get("fold_pair_combinations", 0),
        "tested": tested,
        "improved": improved,
        "test_events": summary.get("test_events", 0),
        "kept_win_rate_pct": summary.get("kept_win_rate_pct"),
        "skipped_win_rate_pct": summary.get("skipped_win_rate_pct"),
        "skipped_events": summary.get("skipped_events", 0),
        "method": learning.get("method", ""),
    }


def walkforward_section(results: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not results:
        return []
    rows = []
    for strategy, data in results.get("strategies", {}).items():
        metrics = data.get("aggregate", {})
        rows.append(
            {
                "strategy": strategy,
                "trades": metrics.get("trades", 0),
                "return_pct": metrics.get("total_return_pct"),
                "max_drawdown_pct": metrics.get("max_drawdown_pct"),
            }
        )
    return rows


def advice(decisions: dict[str, Any], learning: dict[str, Any], walk: list[dict[str, Any]]) -> list[str]:
    """Rules that turn the stored evidence into next-week actions."""
    notes: list[str] = []
    if decisions["closed"]:
        if decisions["win_rate_pct"] is not None and decisions["win_rate_pct"] < 40:
            notes.append(
                f"Paper entries win {_pct(decisions['win_rate_pct'], 1)} of the time: "
                "the entry filter is too loose. Demand a higher signal score."
            )
        elif decisions["win_rate_pct"] is not None and decisions["win_rate_pct"] > 60:
            notes.append(
                f"Paper entries win {_pct(decisions['win_rate_pct'], 1)} of the time. "
                "Keep the entry rule; check that the sample is not too small."
            )
        if decisions["mean_pct"] is not None and decisions["mean_pct"] < 0:
            notes.append(
                f"Mean result per closed entry is {_pct(decisions['mean_pct'])}. "
                "Costs are eating the edge: trade less, not more."
            )
    else:
        notes.append("No closed paper entry in this window: nothing to judge yet.")
    if not learning["available"]:
        notes.append("No calibration file: run `python -m nottra_quant.cli learn` first.")
    elif learning["tested"] and learning["improved"] == 0:
        notes.append(
            "The calibrator did not beat the base rate on any test window. "
            "Turn the probability gate off: it is not adding information."
        )
    elif learning["improved"] < learning["tested"]:
        notes.append(
            f"The calibrator beat the base rate in {learning['improved']} of "
            f"{learning['tested']} test windows. Use it as a weak filter only."
        )
    else:
        notes.append("The calibrator beat the base rate in every test window. Keep it, on small size.")
    skipped = learning.get("skipped_win_rate_pct")
    if (
        learning["available"]
        and skipped is not None
        and learning["skipped_events"] >= 10
        and skipped > (learning.get("kept_win_rate_pct") or 0)
    ):
        notes.append(
            f"The gate removes entries that win {_pct(skipped, 1)} of the time, more than "
            "the entries it keeps. Raise the gate probability or drop the gate."
        )
    losing = [row for row in walk if (row["return_pct"] or 0) < 0]
    if losing:
        names = ", ".join(row["strategy"] for row in losing)
        notes.append(f"Out of sample, these strategies lose after costs: {names}.")
    if not notes:
        notes.append("Nothing to change from the stored evidence.")
    return notes


def build_weekly(
    db_path: Path = DEFAULT_DB,
    learning_path: Path = Path("reports/learning.json"),
    walkforward_path: Path = Path("reports/walkforward.json"),
    out_path: Path = Path("reports/weekly_report.md"),
    now: datetime | None = None,
    days: int = 7,
) -> Path:
    now = now or datetime.now(UTC)
    start, end = _window(now, days)
    log = DecisionLog(db_path)
    try:
        log.attach_outcomes()
        decisions = decision_section(log, start, end)
    finally:
        log.close()
    learning = learning_section(load_json(learning_path))
    walk = walkforward_section(load_json(walkforward_path))
    notes = advice(decisions, learning, walk)

    lines = [
        "# Weekly paper review",
        "",
        f"Window: {start[:10]} to {end[:10]} (last {days} days).",
        "Paper trading only. No live order, no exchange key, no promise of return.",
        "",
        "## What the system saw",
        "",
        f"- Decisions: {decisions['rows']} ({decisions['entries']} enter, "
        f"{decisions['exits']} exit, {decisions['holds']} hold).",
        f"- Closed entries: {len(decisions['closed'])}, "
        f"win rate {_pct(decisions['win_rate_pct'], 1)}, "
        f"mean {_pct(decisions['mean_pct'])}.",
    ]
    if decisions["examples"]:
        lines.append("")
        lines.append("Last entries:")
        for row in decisions["examples"]:
            lines.append(
                f"- {row.ts[:19]} {row.pair} at {row.price}: {row.reason or 'no reason stored'}"
            )
        if decisions["entries"] == 0:
            lines.append("No entry in this window.")

    lines += ["", "## What it learned", ""]
    if learning["available"]:
        lines += [
            f"- Calibration windows: {learning['tested']} of {learning['combinations']} had test events.",
            f"- Brier score better than the base rate in {learning['improved']} of {learning['tested']}.",
            f"- Kept entries win {_pct(learning['kept_win_rate_pct'], 1)}; "
            f"skipped entries win {_pct(learning['skipped_win_rate_pct'], 1)} "
            f"({learning['skipped_events']} skipped).",
            f"- Method: {learning['method']}",
        ]
    else:
        lines.append("- No calibration file found.")

    lines += ["", "## Where it was wrong", ""]
    if decisions["worst"]:
        for row in decisions["worst"]:
            lines.append(
                f"- {row.ts[:19]} {row.pair}: {_pct(row.outcome_pct)} "
                f"(signal reason: {row.reason or 'n/a'})"
            )
    else:
        lines.append("- No closed entry to judge.")
    if learning["available"] and learning.get("skipped_win_rate_pct") is not None:
        lines.append(
            f"- The probability gate skipped entries with a "
            f"{_pct(learning['skipped_win_rate_pct'], 1)} win rate."
        )

    lines += ["", "## What it would change", ""]
    lines += [f"- {note}" for note in notes]

    lines += ["", "## Out-of-sample reference", ""]
    if walk:
        lines.append("| Strategy | Trades | Return | Max drawdown |")
        lines.append("|---|---|---|---|")
        for row in walk:
            lines.append(
                f"| {row['strategy']} | {row['trades']} | {_pct(row['return_pct'])} | "
                f"{_pct(row['max_drawdown_pct'])} |"
            )
    else:
        lines.append("- No walk-forward results found.")

    lines += [
        "",
        "---",
        "",
        "This report measures. It does not forecast. Past results do not guarantee future results.",
        "",
    ]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path
