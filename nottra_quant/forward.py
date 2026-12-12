"""Block 11 forward paper: frozen risk parity, monthly rebalance.

Daily JSONL register: date, weights, portfolio value, equity.
Start equity 10000 paper USD. No invented values: value carries forward
from state; weights come only from real downloaded closes.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .files import atomic_write_json
from .multiasset import load_prices
from .multiasset_risk import FROZEN, forward_weights

ROOT = Path(__file__).resolve().parents[1]
LOG = ROOT / "reports" / "block11_forward.jsonl"
STATE = ROOT / "paper" / "forward_state.json"
START_EQUITY = 10000.0


def _last_weights(path: Path) -> dict[str, float]:
    if not path.exists():
        return {}
    last: dict[str, float] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            last = json.loads(line).get("weights") or {}
    return last


def _existing_dates(path: Path) -> set[str]:
    if not path.exists():
        return set()
    out: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                out.add(str(json.loads(line).get("date")))
            except ValueError:
                continue
    return out


def forward_status(log_path: Path = LOG) -> dict[str, Any]:
    """Last forward point + staleness warning (>2 days), for the dashboard."""
    dates = sorted(_existing_dates(Path(log_path)))
    if not dates:
        return {"available": False, "last_date": None, "points": 0,
                "stale": True, "warning": "nessun punto forward registrato"}
    last = dates[-1]
    try:
        age = (datetime.now(UTC).date() - datetime.fromisoformat(last).date()).days
    except ValueError:
        age = None
    stale = age is None or age > 2
    return {"available": True, "last_date": last, "points": len(dates),
            "age_days": age, "stale": stale,
            "warning": (f"ultimo punto forward del {last}: sono passati {age} giorni (>2)" if stale else "")}


def record_once(log_path: Path = LOG, state_path: Path = STATE) -> dict[str, Any]:
    prices = load_prices()
    day = prices.index.max()
    date_str = str(day.date())
    # Block 13 C8: anti-duplicate for the same day.
    if date_str in _existing_dates(Path(log_path)):
        rows = [json.loads(line) for line in Path(log_path).read_text(encoding="utf-8").splitlines()
                if line.strip()]
        existing = next(r for r in reversed(rows) if r.get("date") == date_str)
        return {**existing, "duplicate": True}
    weights = forward_weights(prices, day)
    prev = _last_weights(log_path)
    value = START_EQUITY
    if state_path.exists():
        try:
            value = float(json.loads(state_path.read_text(encoding="utf-8")).get("value", START_EQUITY))
        except Exception:
            value = START_EQUITY
    # Daily mark-to-market from previous weights' closes is applied by the
    # caller loop in run_daily; a single record is the starting point.
    asset_prices = {}
    for col in prices.columns:
        try:
            v = prices.loc[day, col]
            asset_prices[str(col)] = None if v is None or (isinstance(v, float) and v != v) else round(float(v), 8)
        except Exception:  # noqa: BLE001 - missing price stays declared
            asset_prices[str(col)] = None
    row = {
        "date": date_str,
        "recorded_at": datetime.now(UTC).isoformat(),
        "weights": {k: round(v, 8) for k, v in sorted(weights.items())},
        "asset_prices": asset_prices,
        "portfolio_value": round(value, 8),
        "equity": round(value, 8),
        "cash_weight": round(1.0 - sum(weights.values()), 8),
        "rebalance": bool(not prev or weights != prev),
        "config": {"ma_days": FROZEN["ma_days"], "mode": "risk_parity", "cost_per_side": 0.0015},
    }
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
    state_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(state_path, {"value": value, "date": date_str, "weights": row["weights"]})
    return row
