"""Block 11 forward paper: frozen risk parity, monthly rebalance.

Daily JSONL register: date, weights, portfolio value, equity.
Start equity 10000 paper USD. No invented values: value carries forward
from state; weights come only from real downloaded closes.

Block 21 fix: the point date is the day the command runs (UTC), not the
last close date in the cache. Before the fix a run on a later day was
rejected as a duplicate of the stale cache date and wrote no new point.
The valuation uses the latest available close at or before that date for
each asset (declared ``price_as_of`` per asset); a missing price stays
``None``. When the target weights change, turnover cost (0.15%/side) is
charged on the change; otherwise equity moves with the previous weights
marked to the latest closes. State keeps the cash weights, so a cash day
stays flat instead of silently resetting to the start equity.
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
COST_PER_SIDE = 0.0015
EXPLANATION = (
    "Il forward paper usa pesi fissi di rischio paritario e scrive un punto al giorno "
    "senza guardare il futuro; ogni punto viene dalle chiusure reali piu' recenti."
)


def _rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if line.strip():
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    return [r for r in rows if isinstance(r, dict)]


def _last_weights(path: Path) -> dict[str, float]:
    rows = _rows(Path(path))
    if not rows:
        return {}
    weights = rows[-1].get("weights") or {}
    return {str(k): float(v) for k, v in weights.items() if isinstance(v, (int, float))}


def _existing_dates(path: Path) -> set[str]:
    return {str(r.get("date")) for r in _rows(Path(path)) if r.get("date")}


def forward_status(log_path: Path = LOG) -> dict[str, Any]:
    """Last forward point + staleness warning (>2 days), for the dashboard."""
    dates = sorted(_existing_dates(Path(log_path)))
    if not dates:
        return {"available": False, "last_date": None, "points": 0,
                "stale": True, "warning": "nessun punto forward registrato",
                "explanation": EXPLANATION}
    last = dates[-1]
    try:
        age = (datetime.now(UTC).date() - datetime.fromisoformat(last).date()).days
    except ValueError:
        age = None
    stale = age is None or age > 2
    return {"available": True, "last_date": last, "points": len(dates),
            "age_days": age, "stale": stale,
            "explanation": EXPLANATION,
            "warning": (f"ultimo punto forward del {last}: sono passati {age} giorni (>2)" if stale else "")}


def record_once(log_path: Path = LOG, state_path: Path = STATE,
                today: str | None = None) -> dict[str, Any]:
    """Write today's forward point (UTC day); same day again = duplicate.

    ``today`` is injectable for tests. The signal date stays the latest
    cached close day (declared), the register date stays the run day.
    """
    prices = load_prices()
    if prices.empty:
        raise ValueError("no cached daily prices available")
    run_day_str = today or datetime.now(UTC).date().isoformat()
    signal_day = prices.index.max()
    existing_dates = _existing_dates(Path(log_path))
    if run_day_str in existing_dates:
        rows = _rows(Path(log_path))
        existing = next(r for r in reversed(rows) if str(r.get("date")) == run_day_str)
        return {**existing, "duplicate": True}
    weights = forward_weights(prices, signal_day)
    prev_weights = _last_weights(Path(log_path))
    prev_rows = _rows(Path(log_path))
    prev_value = START_EQUITY
    prev_prices: dict[str, float] = {}
    for row in reversed(prev_rows):
        v = row.get("equity", row.get("portfolio_value"))
        if isinstance(v, (int, float)):
            prev_value = float(v)
            prev_prices = {str(k): float(x) for k, x in (row.get("asset_prices") or {}).items()
                           if isinstance(x, (int, float))}
            break
    if prev_rows and Path(state_path).exists():
        try:
            st = json.loads(Path(state_path).read_text(encoding="utf-8"))
            if isinstance(st.get("value"), (int, float)):
                prev_value = float(st["value"])
        except Exception:  # noqa: BLE001 - register value stays the source of truth
            pass
    # Latest close at or before the signal day, per asset (never invented).
    asset_prices: dict[str, float | None] = {}
    price_as_of: dict[str, str | None] = {}
    for col in prices.columns:
        s = prices[col].dropna()
        s = s[s.index <= signal_day]
        if s.empty:
            asset_prices[str(col)] = None
            price_as_of[str(col)] = None
        else:
            asset_prices[str(col)] = round(float(s.iloc[-1]), 8)
            price_as_of[str(col)] = str(s.index[-1].date())
    # Daily mark-to-market with the previous weights, then (only when the
    # target changes) the 0.15%/side turnover cost on the weight change.
    value = prev_value
    if prev_rows and prev_weights:
        moved = 0.0
        for name, w in prev_weights.items():
            before = prev_prices.get(name)
            now_price = asset_prices.get(name)
            if before and now_price:
                moved += float(w) * (now_price / before - 1.0)
        value *= 1.0 + moved
    if weights != prev_weights:
        names = set(weights) | set(prev_weights)
        turnover = sum(abs(float(weights.get(n, 0.0)) - float(prev_weights.get(n, 0.0)))
                       for n in names)
        value *= 1.0 - turnover * COST_PER_SIDE
    row = {
        "date": run_day_str,
        "recorded_at": datetime.now(UTC).isoformat(),
        "signal_date": str(signal_day.date()),
        "weights": {k: round(v, 8) for k, v in sorted(weights.items())},
        "asset_prices": asset_prices,
        "price_as_of": price_as_of,
        "portfolio_value": round(value, 8),
        "equity": round(value, 8),
        "cash_weight": round(1.0 - sum(weights.values()), 8),
        "rebalance": bool(weights != prev_weights),
        "config": {"ma_days": FROZEN["ma_days"], "mode": "risk_parity", "cost_per_side": COST_PER_SIDE},
    }
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
    state_path = Path(state_path)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(state_path, {"value": row["equity"], "date": run_day_str,
                                   "weights": row["weights"]})
    return row
