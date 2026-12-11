"""Trends calculated from the candles already downloaded. Never estimated.

Every number comes from the cached Coinbase candles in
``user_data/data/coinbase`` and is labelled with the time of the last candle
used. When the cache is missing, too short, or has a hole where a window
should start, the answer is "non disponibile" with the reason.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import pandas as pd

from .data import TIMEFRAME_MINUTES, load_cached_ohlcv
from .regime import RegimeLimits, regime_label

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "user_data" / "data" / "coinbase"
LABEL_IT = {"calm": "calmo", "unstable": "instabile"}


def _load(pair: str, timeframe: str, data_dir: Path | None) -> tuple[pd.DataFrame | None, str]:
    base = Path(data_dir) if data_dir is not None else DATA_DIR
    path = base / f"{pair.replace('/', '_')}-{timeframe}.feather"
    if not path.exists():
        return None, f"no cached candles at {path.name}"
    frame = load_cached_ohlcv(path).sort_values("date").reset_index(drop=True)
    return frame, path.name


def _pct_change_value(frame: pd.DataFrame, hours: float) -> tuple[float | None, str]:
    if len(frame) < 2:
        return None, "not enough candles"
    dates = pd.to_datetime(frame["date"], utc=True)
    target = dates.iloc[-1] - pd.Timedelta(hours=hours)
    index = int(dates.searchsorted(target, side="right")) - 1
    if index < 0:
        return None, f"not enough history for a {hours:g}h variation"
    # The base candle must be close to the target: a hole makes it a guess.
    step = float((dates.iloc[-1] - dates.iloc[-2]).total_seconds()) if len(dates) > 1 else 0.0
    gap = float((target - dates.iloc[index]).total_seconds())
    if step > 0 and gap > 2.5 * step:
        return None, f"gap in the cached candles before the {hours:g}h window"
    base = float(frame["close"].iloc[index])
    last = float(frame["close"].iloc[-1])
    if base <= 0:
        return None, "base close is not positive"
    return (last / base - 1.0) * 100.0, ""


def pct_change(frame: pd.DataFrame, hours: float) -> dict[str, Any]:
    value, reason = _pct_change_value(frame, hours)
    return {"available": value is not None, "pct": value, "reason": reason or None}


def distance_to_ma(frame: pd.DataFrame, window: int) -> dict[str, Any]:
    if len(frame) < window:
        return {"available": False, "pct": None, "reason": f"need {window} candles, have {len(frame)}"}
    mean = float(frame["close"].tail(window).mean())
    last = float(frame["close"].iloc[-1])
    if mean <= 0:
        return {"available": False, "pct": None, "reason": "moving average is not positive"}
    return {"available": True, "pct": round((last / mean - 1.0) * 100.0, 4), "reason": None}


def realized_volatility_24h_value(frame: pd.DataFrame, timeframe: str) -> tuple[float | None, str]:
    """Volatility over a 24h horizon: stdev of log returns x sqrt(candles in 24h)."""
    minutes = TIMEFRAME_MINUTES[timeframe]
    per_day = max(1, round(24 * 60 / minutes))
    closes = frame["close"].tail(per_day + 1)
    if len(closes) < max(3, per_day // 2):
        return None, f"need about {per_day} candles for 24h volatility, have {len(closes) - 1}"
    returns = closes.pct_change().dropna()
    if len(returns) < 2 or float(returns.std(ddof=1)) == 0.0:
        return None, "returns have no spread in the last 24h"
    log_returns = returns.apply(math.log1p)
    return float(log_returns.std(ddof=1)) * math.sqrt(per_day) * 100.0, ""


def realized_volatility_24h(frame: pd.DataFrame, timeframe: str = "1h") -> dict[str, Any]:
    value, reason = realized_volatility_24h_value(frame, timeframe)
    return {
        "available": value is not None,
        "pct": round(value, 4) if value is not None else None,
        "reason": reason or None,
        "formula": "stdev of log returns over the last 24h x sqrt(candles in 24h)",
    }


def relative_strength_value(
    base_frame: pd.DataFrame, other_frame: pd.DataFrame, hours: float
) -> tuple[dict[str, Any] | None, str]:
    merged = pd.merge(
        base_frame[["date", "close"]], other_frame[["date", "close"]],
        on="date", suffixes=("_base", "_other"),
    )
    if len(merged) < 2:
        return None, "the two candle files share fewer than 2 timestamps"
    base_pct, base_reason = _pct_change_value(
        merged.rename(columns={"close_base": "close"}), hours
    )
    other_pct, other_reason = _pct_change_value(
        merged.rename(columns={"close_other": "close"}), hours
    )
    reason = base_reason or other_reason
    if base_pct is None or other_pct is None:
        return None, reason or "variation not available on the shared timestamps"
    return {
        "available": True,
        "base_pct": round(base_pct, 4),
        "other_pct": round(other_pct, 4),
        "spread_pct": round(base_pct - other_pct, 4),
        "reason": None,
    }, ""


def count_regime_changes(
    labels: pd.Series, dates: pd.Series, hours: float = 24.0
) -> dict[str, Any]:
    if len(labels) == 0:
        return {"available": False, "count": None, "changes": [], "reason": "no candles"}
    stamps = pd.to_datetime(pd.Series(list(dates)), utc=True).reset_index(drop=True)
    start = stamps.iloc[-1] - pd.Timedelta(hours=hours)
    window = pd.DataFrame({"date": stamps, "label": labels.values})
    window = window[window["date"] >= start].reset_index(drop=True)
    changes = []
    for index in range(1, len(window)):
        before = str(window["label"].iloc[index - 1])
        after = str(window["label"].iloc[index])
        if before != after:
            changes.append(
                {
                    "ts": str(window["date"].iloc[index]),
                    "from": LABEL_IT.get(before, before),
                    "to": LABEL_IT.get(after, after),
                }
            )
    return {"available": True, "count": len(changes), "changes": changes, "reason": None}


def regime_changes_24h(frame: pd.DataFrame, limits: RegimeLimits | None = None) -> dict[str, Any]:
    labels = regime_label(frame, limits or RegimeLimits())
    return count_regime_changes(labels, frame["date"], hours=24.0)


def trend_report(
    pair: str = "BTC/USDT",
    other_pair: str = "ETH/USDT",
    timeframe: str = "1h",
    data_dir: Path | None = None,
) -> dict[str, Any]:
    frame, source = _load(pair, timeframe, data_dir)
    if frame is None:
        return {"available": False, "reason": source, "pair": pair, "timeframe": timeframe}
    variations = {
        "1h": pct_change(frame, 1),
        "24h": pct_change(frame, 24),
        "7d": pct_change(frame, 168),
    }
    payload: dict[str, Any] = {
        "available": True,
        "pair": pair,
        "other_pair": other_pair,
        "timeframe": timeframe,
        "source": source,
        "as_of": str(frame["date"].iloc[-1]),
        "candles": int(len(frame)),
        "variations_pct": variations,
        "distance_ma20_pct": distance_to_ma(frame, 20),
        "distance_ma50_pct": distance_to_ma(frame, 50),
        "realized_volatility_24h_pct": realized_volatility_24h(frame, timeframe),
        "regime_changes_24h": regime_changes_24h(frame),
    }
    other, other_source = _load(other_pair, timeframe, data_dir)
    if other is None:
        payload["relative_strength"] = {
            "available": False, "reason": other_source, "spread_pct": None,
            "base_pct": None, "other_pct": None,
        }
    else:
        value, reason = relative_strength_value(frame, other, 24)
        payload["relative_strength"] = value or {
            "available": False, "reason": reason, "spread_pct": None,
            "base_pct": None, "other_pct": None,
        }
        payload["relative_strength"]["window_hours"] = 24
    return payload
