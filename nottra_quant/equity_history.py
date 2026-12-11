"""Equity history: one row per cycle, in ``reports/equity_history.jsonl``.

The dashboard writes a row every time it builds the risk state. Each row has
the UTC time, the equity, the peak and the drawdown, so the chart is drawn
from measured values only. When the file does not exist yet, the chart is
empty and says from when it will start recording.
"""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from .metrics import parse_ts

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
HISTORY_PATH = REPORTS / "equity_history.jsonl"
LOCK = threading.Lock()
WINDOWS = {"24h": timedelta(hours=24), "7d": timedelta(days=7), "all": None}


def history_path() -> Path:
    return HISTORY_PATH


def _read_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows


def record_point(
    equity: float,
    peak_equity: float | None = None,
    drawdown_pct: float | None = None,
    path: Path | None = None,
    when: str | datetime | None = None,
    min_interval_seconds: float = 30.0,
) -> dict[str, Any] | None:
    """Append one measured point. Returns None when the last point is too recent."""
    target = Path(path) if path is not None else HISTORY_PATH
    stamp = parse_ts(when) if when is not None else datetime.now(UTC)
    with LOCK:
        rows = _read_rows(target)
        if rows and min_interval_seconds > 0:
            try:
                last = parse_ts(rows[-1]["ts"])
                if (stamp - last).total_seconds() < min_interval_seconds:
                    return None
            except (KeyError, TypeError, ValueError):
                pass
        peak = float(peak_equity) if peak_equity else float(equity)
        if drawdown_pct is None:
            drawdown_pct = max(0.0, (1.0 - float(equity) / peak) * 100.0) if peak > 0 else 0.0
        row = {
            "ts": stamp.isoformat(),
            "equity": round(float(equity), 4),
            "peak_equity": round(peak, 4),
            "drawdown_pct": round(float(drawdown_pct), 4),
        }
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row) + "\n")
            handle.flush()
        return row


def load_history(window: str = "all", path: Path | None = None) -> dict[str, Any]:
    target = Path(path) if path is not None else HISTORY_PATH
    if window not in WINDOWS:
        raise ValueError(f"unknown window: {window}")
    rows = _read_rows(target)
    if not rows:
        return {
            "available": False,
            "reason": "nessuno storico",
            "starts_from": "the first cycle that records a point; "
            "points are written by the dashboard risk state and by the paper cycle",
            "window": window,
            "points": 0,
            "series": [],
            "path": str(target),
        }
    span = WINDOWS[window]
    if span is not None:
        now = parse_ts(rows[-1]["ts"])
        cutoff = now - span
        rows = [row for row in rows if parse_ts(row["ts"]) >= cutoff]
    return {
        "available": bool(rows),
        "reason": None if rows else "nessuno storico in this window",
        "window": window,
        "points": len(rows),
        "first_ts": rows[0]["ts"] if rows else None,
        "last_ts": rows[-1]["ts"] if rows else None,
        "path": str(target),
        "series": [
            {
                "ts": row["ts"],
                "equity": row["equity"],
                "drawdown_pct": row["drawdown_pct"],
            }
            for row in rows
        ],
    }
