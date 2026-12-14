"""Technical indicators written in pandas/numpy (Block 36).

This module replaces TA-Lib. Every function is trailing: the value at row
``i`` uses only rows up to ``i``, so a truncated frame gives identical
values for the rows it still contains. No lookahead, no C library.

Formulas (declared, plain words):

- EMA: exponential moving average. ``alpha = 2 / (period + 1)``, seeded with
  the SMA of the first ``period`` values, exactly like TA-Lib.
- SMA: simple moving average of the last ``period`` closes.
- ATR: Wilder's average true range. True range is the largest of
  high-low, |high - previous close|, |low - previous close|; the average
  is Wilder-smoothed (alpha = 1/period), seeded with the SMA of the first
  ``period`` true ranges.
- RSI: Wilder's relative strength index over 14 changes. Gains and losses
  are Wilder-smoothed; RSI = 100 - 100 / (1 + avg_gain / avg_loss).
- ADX: Wilder's average directional movement index over 14 candles.
- Bollinger bands: SMA +/- ``std`` * rolling standard deviation (ddof=1,
  the TA-Lib default).
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def _wilder_smooth(values: np.ndarray, period: int) -> np.ndarray:
    """Wilder smoothing with an SMA seed, matching TA-Lib's seeding."""
    out = np.full(len(values), np.nan)
    if len(values) < period or period < 1:
        return out
    seed = float(np.nanmean(values[:period]))
    out[period - 1] = seed
    alpha = 1.0 / period
    prev = seed
    for i in range(period, len(values)):
        v = values[i]
        prev = v if np.isnan(v) else prev + alpha * (v - prev)
        out[i] = prev
    return out


def ema_series(close: pd.Series, period: int) -> pd.Series:
    """Exponential moving average, TA-Lib seeding (SMA of the first period)."""
    period = max(1, int(period))
    values = pd.to_numeric(close, errors="coerce").to_numpy(dtype=float)
    out = np.full(len(values), np.nan)
    if len(values) < period:
        return pd.Series(out, index=close.index, name="ema")
    alpha = 2.0 / (period + 1.0)
    seed = float(np.nanmean(values[:period]))
    out[period - 1] = seed
    prev = seed
    for i in range(period, len(values)):
        v = values[i]
        prev = v if np.isnan(v) else alpha * v + (1.0 - alpha) * prev
        out[i] = prev
    return pd.Series(out, index=close.index, name="ema")


def sma_series(close: pd.Series, period: int) -> pd.Series:
    """Simple moving average; NaN until ``period`` values exist."""
    period = max(1, int(period))
    return pd.to_numeric(close, errors="coerce").rolling(period, min_periods=period).mean()


def true_range(frame: pd.DataFrame) -> pd.Series:
    """Largest of high-low, |high-prev close|, |low-prev close|."""
    high = pd.to_numeric(frame["high"], errors="coerce")
    low = pd.to_numeric(frame["low"], errors="coerce")
    prev_close = pd.to_numeric(frame["close"], errors="coerce").shift(1)
    hl = high - low
    hc = (high - prev_close).abs()
    lc = (low - prev_close).abs()
    return pd.concat([hl, hc, lc], axis=1).max(axis=1)


def atr_series(frame: pd.DataFrame, period: int = 14) -> pd.Series:
    """Wilder's Average True Range."""
    period = max(2, int(period))
    tr = true_range(frame).to_numpy(dtype=float)
    return pd.Series(_wilder_smooth(tr, period), index=frame.index, name="atr")


def rsi_series(close: pd.Series, period: int = 14) -> pd.Series:
    """Wilder's RSI. 100 when there are gains and no losses, 50 when flat."""
    period = max(2, int(period))
    values = pd.to_numeric(close, errors="coerce")
    out = np.full(len(values), np.nan)
    if len(values) <= period:
        return pd.Series(out, index=close.index, name="rsi")
    delta = values.diff()
    gains = delta.clip(lower=0.0).to_numpy(dtype=float)
    losses = (-delta.clip(upper=0.0)).to_numpy(dtype=float)
    avg_gain = _wilder_smooth(gains[1:], period)
    avg_loss = _wilder_smooth(losses[1:], period)
    rsi_tail = np.where(
        avg_loss == 0,
        np.where(avg_gain == 0, 50.0, 100.0),
        100.0 - 100.0 / (1.0 + avg_gain / np.where(avg_loss == 0, np.nan, avg_loss)),
    )
    out[period:] = rsi_tail[period - 1 :]
    return pd.Series(out, index=close.index, name="rsi")


def adx_series(frame: pd.DataFrame, period: int = 14) -> pd.Series:
    """Wilder's ADX: smoothed directional movement over smoothed TR."""
    period = max(2, int(period))
    high = pd.to_numeric(frame["high"], errors="coerce")
    low = pd.to_numeric(frame["low"], errors="coerce")
    up = high.diff()
    down = (-low.diff())
    plus_dm = np.where((up > down) & (up > 0), up.to_numpy(dtype=float), 0.0)
    minus_dm = np.where((down > up) & (down > 0), down.to_numpy(dtype=float), 0.0)
    tr = true_range(frame).to_numpy(dtype=float)
    sm_tr = _wilder_smooth(tr[1:], period)
    sm_plus = _wilder_smooth(plus_dm[1:], period)
    sm_minus = _wilder_smooth(minus_dm[1:], period)
    with np.errstate(divide="ignore", invalid="ignore"):
        plus_di = np.where(sm_tr > 0, 100.0 * sm_plus / sm_tr, 0.0)
        minus_di = np.where(sm_tr > 0, 100.0 * sm_minus / sm_tr, 0.0)
    dx = np.where(
        (plus_di + minus_di) > 0,
        100.0 * np.abs(plus_di - minus_di) / np.where((plus_di + minus_di) == 0, np.nan, plus_di + minus_di),
        0.0,
    )
    sm_dx = _wilder_smooth(dx, period)
    # ADX needs one Wilder seed for DX, then smoothing: first value at
    # input index period (DX start) + period - 1 = 2*period - 1.
    out = np.full(len(frame), np.nan)
    start = period + period - 1  # 0-based index into the original frame
    if start < len(out) and len(sm_dx) >= period:
        out[start:] = sm_dx[period - 1 : period - 1 + (len(out) - start)]
    return pd.Series(out, index=frame.index, name="adx")


def bbands_series(
    close: pd.Series, period: int = 20, nbdevup: float = 2.0, nbdevdn: float = 2.0
) -> pd.DataFrame:
    """Bollinger bands: SMA +/- k * rolling std (ddof=1, TA-Lib default)."""
    period = max(2, int(period))
    values = pd.to_numeric(close, errors="coerce")
    middle = values.rolling(period, min_periods=period).mean()
    std = values.rolling(period, min_periods=period).std(ddof=1)
    return pd.DataFrame(
        {
            "upperband": middle + float(nbdevup) * std,
            "middleband": middle,
            "lowerband": middle - float(nbdevdn) * std,
        },
        index=close.index,
    )
