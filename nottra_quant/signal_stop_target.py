"""Block 56: stop loss and targets for every signal of the paper agent.

Rules (declared here, written in docs/block56.md later):

- stop: ``long`` -> ``entry - k * ATR(14)``; ``short`` -> ``entry + k * ATR(14)``
  with ``k = atr_multiplier`` (default 1.5). Alternative structure rule:
  ``long`` -> stop = min of the last ``structure_window`` lows;
  ``short`` -> stop = max of the last ``structure_window`` highs.
- target 1 = entry +/- 1R, target 2 = entry +/- 2R, with
  ``R = |entry - stop|``.
- Prices are rounded to ``tick_size`` when the config provides it.

A signal without enough candles for the ATR window, or with a zero ATR,
has no stop/target: the result says so (``missing_reason``) and no value
is invented.
"""
from __future__ import annotations

from typing import Any

import pandas as pd

from .indicators import atr_series

DEFAULT_CONFIG: dict[str, Any] = {
    "atr_period": 14,
    "atr_multiplier": 1.5,
    "stop_rule": "atr",
    "structure_window": 20,
    "tp_ratios": (1.0, 2.0),
    "tick_size": None,
    "paper_equity": 10000.0,
    "risk_per_operation_pct": 1.0,
}

MISSING_FRAME = "frame vuoto"
MISSING_WINDOW = "non abbastanza candele per il ATR"
MISSING_ATR_ZERO = "ATR zero"
MISSING_SIGNAL = "segnale non valido (serve symbol, direction long/short, entry_price > 0, validity_hours > 0)"


def load_config(overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    """Merge ``overrides`` over the defaults."""
    cfg = dict(DEFAULT_CONFIG)
    if overrides:
        cfg.update(overrides)
    return cfg


def _signal_problem(signal: Any) -> str | None:
    if not isinstance(signal, dict):
        return MISSING_SIGNAL
    if signal.get("direction") not in ("long", "short"):
        return MISSING_SIGNAL
    entry = signal.get("entry_price")
    if isinstance(entry, bool) or not isinstance(entry, (int, float)) or entry <= 0:
        return MISSING_SIGNAL
    if not signal.get("symbol"):
        return MISSING_SIGNAL
    validity = signal.get("validity_hours")
    if isinstance(validity, bool) or not isinstance(validity, (int, float)) or validity <= 0:
        return MISSING_SIGNAL
    return None


def _round_to_tick(value: float, tick: float | None) -> float:
    if tick is not None and float(tick) > 0:
        return round(value / float(tick)) * float(tick)
    return value


def compute_stop_target(
    signal: dict[str, Any],
    frame: pd.DataFrame,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute stop, TP1 and TP2 for one signal.

    ``frame`` must have columns ``high``, ``low``, ``close``.
    """
    cfg = load_config(config)
    problem = _signal_problem(signal)
    if problem is not None:
        return {
            "symbol": signal.get("symbol") if isinstance(signal, dict) else None,
            "direction": signal.get("direction") if isinstance(signal, dict) else None,
            "entry_price": None,
            "stop_price": None,
            "tp1_price": None,
            "tp2_price": None,
            "risk": None,
            "missing_reason": problem,
            "validity_hours": None,
            "size_eur": None,
        }
    direction = signal["direction"]
    entry = float(signal["entry_price"])
    stop: float | None = None
    missing: str | None = None
    if frame is None or not isinstance(frame, pd.DataFrame) or frame.empty:
        missing = MISSING_FRAME
    else:
        try:
            n = len(frame)
            if cfg["stop_rule"] == "atr":
                if n < int(cfg["atr_period"]):
                    missing = MISSING_WINDOW
                else:
                    atr_values = atr_series(frame, period=int(cfg["atr_period"]))
                    atr = float(atr_values.iloc[-1])
                    if atr != atr or atr <= 0:  # NaN or zero
                        missing = MISSING_ATR_ZERO
                    else:
                        k = float(cfg["atr_multiplier"])
                        stop = entry - k * atr if direction == "long" else entry + k * atr
            else:
                w = max(1, int(cfg["structure_window"]))
                lows = pd.to_numeric(frame["low"], errors="coerce").iloc[-w:]
                highs = pd.to_numeric(frame["high"], errors="coerce").iloc[-w:]
                if lows.dropna().empty or highs.dropna().empty:
                    missing = MISSING_FRAME
                else:
                    stop = float(lows.min()) if direction == "long" else float(highs.max())
        except (KeyError, ValueError, TypeError):
            missing = MISSING_FRAME
    result: dict[str, Any] = {
        "symbol": signal["symbol"],
        "direction": direction,
        "entry_price": entry,
        "stop_price": None,
        "tp1_price": None,
        "tp2_price": None,
        "risk": None,
        "missing_reason": missing,
        "validity_hours": signal["validity_hours"],
        "size_eur": float(cfg["paper_equity"])
        * float(cfg["risk_per_operation_pct"])
        / 100.0,
        "distances": {},
    }
    if stop is not None and missing is None:
        risk = abs(entry - stop)
        sign = 1.0 if direction == "long" else -1.0
        tp1 = _round_to_tick(entry + sign * risk * float(cfg["tp_ratios"][0]), cfg["tick_size"])
        tp2 = _round_to_tick(entry + sign * risk * float(cfg["tp_ratios"][1]), cfg["tick_size"])
        stop = _round_to_tick(stop, cfg["tick_size"])
        result["stop_price"] = stop
        result["tp1_price"] = tp1
        result["tp2_price"] = tp2
        result["risk"] = risk
        result["distances"] = {
            name: {
                "abs": round(abs(price - entry), 6),
                "pct": round(abs(price - entry) / entry * 100.0, 4),
            }
            for name, price in (("stop", stop), ("tp1", tp1), ("tp2", tp2))
        }
    return result
