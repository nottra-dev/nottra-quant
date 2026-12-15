"""Equity history: one row per cycle, in ``reports/equity_history.jsonl``.

The dashboard writes a row every time it builds the risk state. Each row has
the UTC time, the equity, the peak and the drawdown, so the chart is drawn
from measured values only. When the file does not exist yet, the chart is
empty and says from when it will start recording. Corrupt lines, missing
fields and non-finite numbers are skipped and declared, never drawn.
"""

from __future__ import annotations

import json
import math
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
WINDOW_LABELS = {"24h": "24 ore", "7d": "7 giorni", "all": "tutto"}
STARTS_FROM = (
    "dal primo ciclo che registra un punto; i punti sono scritti dallo stato "
    "di rischio della dashboard e dal ciclo paper"
)


def history_path() -> Path:
    return HISTORY_PATH


def _finite(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _read_rows(path: Path) -> list[dict[str, Any]]:
    """Valid rows only: bad JSON, missing fields, bad dates and NaN/Inf go."""
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        if not isinstance(row.get("ts"), str):
            continue
        if not _finite(row.get("equity")) or not _finite(row.get("drawdown_pct")):
            continue
        try:
            parse_ts(row["ts"])
        except (TypeError, ValueError):
            continue
        clean = {
            "ts": row["ts"],
            "equity": float(row["equity"]),
            "drawdown_pct": float(row["drawdown_pct"]),
        }
        if _finite(row.get("peak_equity")):
            clean["peak_equity"] = float(row["peak_equity"])
        rows.append(clean)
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
    value = float(equity)
    if not math.isfinite(value):
        raise ValueError("equity must be a finite number")
    with LOCK:
        rows = _read_rows(target)
        if rows and min_interval_seconds > 0:
            try:
                last = parse_ts(rows[-1]["ts"])
                if (stamp - last).total_seconds() < min_interval_seconds:
                    return None
            except (KeyError, TypeError, ValueError):
                pass
        peak = float(peak_equity) if peak_equity else value
        if not math.isfinite(peak) or peak <= 0:
            peak = value
        if drawdown_pct is None:
            drawdown_pct = max(0.0, (1.0 - value / peak) * 100.0) if peak > 0 else 0.0
        dd = float(drawdown_pct)
        if not math.isfinite(dd):
            dd = 0.0
        row = {
            "ts": stamp.isoformat(),
            "equity": round(value, 4),
            "peak_equity": round(peak, 4),
            "drawdown_pct": round(dd, 4),
        }
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row) + "\n")
            handle.flush()
        return row


def _empty(window: str, target: Path, reason: str) -> dict[str, Any]:
    return {
        "available": False,
        "reason": reason,
        "starts_from": STARTS_FROM,
        "window": window,
        "window_label": WINDOW_LABELS[window],
        "points": 0,
        "series": [],
        "path": str(target),
    }


def load_history(window: str = "all", path: Path | None = None) -> dict[str, Any]:
    target = Path(path) if path is not None else HISTORY_PATH
    if window not in WINDOWS:
        raise ValueError(f"unknown window: {window}")
    rows = _read_rows(target)
    if not rows:
        return _empty(window, target, "nessuno storico")
    span = WINDOWS[window]
    if span is not None:
        now = parse_ts(rows[-1]["ts"])
        cutoff = now - span
        rows = [row for row in rows if parse_ts(row["ts"]) >= cutoff]
    if not rows:
        return _empty(window, target, "nessuno storico in questa finestra")
    return {
        "available": True,
        "reason": None,
        "window": window,
        "window_label": WINDOW_LABELS[window],
        "points": len(rows),
        "first_ts": rows[0]["ts"],
        "last_ts": rows[-1]["ts"],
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
