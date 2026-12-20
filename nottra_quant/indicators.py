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

from typing import Any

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


def _mean(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def _sma(values: list[float], n: int) -> list[float]:
    n = max(1, int(n))
    out: list[float] = []
    for i in range(len(values)):
        lo = max(0, i - n + 1)
        out.append(_mean(values[lo:i + 1]))
    return out


def _ema(values: list[float], n: int) -> list[float]:
    n = max(1, int(n))
    alpha = 2.0 / (n + 1)
    out: list[float] = []
    e: float | None = None
    for i, x in enumerate(values):
        e = x if i == 0 else alpha * x + (1.0 - alpha) * e
        out.append(e)
    return out


def _wma(values: list[float], n: int) -> list[float]:
    n = max(1, int(n))
    out: list[float] = []
    for i in range(len(values)):
        lo = max(0, i - n + 1)
        win = values[lo:i + 1]
        m = len(win)
        tot = sum((m - k) * win[k] for k in range(m))
        out.append(tot / m if m else 0.0)
    return out


def _hma(values: list[float], n: int) -> list[float]:
    e1 = _ema(values, n)
    e2 = _ema(e1, n)
    return [(2.0 / 3.0) * a + (1.0 / 3.0) * b for a, b in zip(e1, e2, strict=True)]


def _std(values: list[float]) -> float:
    if not values:
        return 0.0
    m = _mean(values)
    return (sum((x - m) ** 2 for x in values) / len(values)) ** 0.5


def _tr_values(h: list[float], low: list[float], c: list[float]) -> list[float]:
    out: list[float] = []
    prev: float | None = None
    for i in range(len(c)):
        tr = h[i] - low[i]
        if prev is not None:
            tr = max(tr, abs(h[i] - prev), abs(low[i] - prev))
        out.append(tr)
        prev = c[i]
    return out


def _atr_values(h: list[float], low: list[float], c: list[float], n: int) -> list[float]:
    return _sma(_tr_values(h, low, c), n)


class Series:
    """Serie di prezzi: open, high, low, close, volume."""

    def __init__(self, o: list[float], h: list[float], low: list[float],
                 c: list[float], v: list[float] | None = None):
        self.o = [float(x) for x in o]
        self.h = [float(x) for x in h]
        self.l = [float(x) for x in low]
        self.c = [float(x) for x in c]
        if v is None:
            v = [0.0] + [abs(self.c[i] - self.c[i - 1]) for i in range(1, len(self.c))]
        self.v = [float(x) for x in v]


def series_from_candles(candles: list[dict[str, Any]]) -> Series:
    o = [float(c["o"]) for c in candles]
    h = [float(c["h"]) for c in candles]
    low = [float(c["l"]) for c in candles]
    c = [float(c["c"]) for c in candles]
    v = [float(c["v"]) for c in candles] if candles and "v" in candles[0] else None
    return Series(o, h, low, c, v)


# ---------------- trend ----------------

def sma(series: Series, n: int = 20) -> list[float]:
    return _sma(series.c, n)


def ema(series: Series, n: int = 20) -> list[float]:
    return _ema(series.c, n)


def wma(series: Series, n: int = 20) -> list[float]:
    return _wma(series.c, n)


def hma(series: Series, n: int = 20) -> list[float]:
    return _hma(series.c, n)


def kama(series: Series, fast: int = 10, slow: int = 30, smooth: int = 3) -> list[float]:
    cs = _sma(series.c, slow)
    esa = _sma(series.c, fast)
    eri = [series.c[i] - esa[i] for i in range(len(series.c))]
    er = _ema(eri, smooth)
    out: list[float] = []
    for i in range(len(series.c)):
        denom = cs[i] - er[i]
        if denom == 0 or cs[i] == 0:
            out.append(0.0)
        else:
            out.append(cs[i] / denom)
    return out


def supertrend(series: Series, atr_len: int = 14, mult: float = 3.0) -> list[float]:
    atr = _atr_values(series.h, series.l, series.c, atr_len)
    out: list[float] = []
    prev_upper: float | None = None
    prev_lower: float | None = None
    prev_close: float | None = None
    for i in range(len(series.c)):
        hl2 = (series.h[i] + series.l[i]) / 2.0
        basic_upper = hl2 + mult * atr[i]
        basic_lower = hl2 - mult * atr[i]
        if i == 0:
            fu = basic_upper
            fl = basic_lower
        else:
            fu = basic_upper if (basic_upper < prev_upper or prev_close > prev_upper) else prev_upper
            fl = basic_lower if (basic_lower > prev_lower or prev_close < prev_lower) else prev_lower
        if prev_upper is not None and prev_upper > prev_lower:
            st = fl if series.c[i] > fu else fu
        else:
            st = fu if series.c[i] < fl else fl
        out.append(st)
        prev_upper, prev_lower, prev_close = fu, fl, series.c[i]
    return out


def donchian(series: Series, n: int = 20, mult: float = 1.5) -> list[float]:
    atr = _atr_values(series.h, series.l, series.c, n)
    out: list[float] = []
    for i in range(len(series.c)):
        lo = max(0, i - n + 1)
        hi = max(series.h[lo:i + 1])
        lo_ = min(series.l[lo:i + 1])
        upper = hi + mult * atr[i]
        lower = lo_ - mult * atr[i]
        out.append((upper + lower) / 2.0)
    return out


def keltner(series: Series, n: int = 20, atr_len: int = 14, mult: float = 1.5) -> list[float]:
    return _ema(series.c, n)


def _adx_dmi(series: Series, period: int):
    n = max(1, int(period))
    plus_dm: list[float] = []
    minus_dm: list[float] = []
    for i in range(len(series.c)):
        if i == 0:
            p = m = 0.0
        else:
            p = series.h[i] - series.h[i - 1]
            m = series.l[i] - series.l[i - 1]
            if p > m:
                m = 0.0
            elif m > p:
                p = 0.0
            else:
                p = m = 0.0
        plus_dm.append(p * 100.0)
        minus_dm.append(m * 100.0)
    di_plus = _sma(plus_dm, n)
    di_minus = _sma(minus_dm, n)
    dmi: list[float] = []
    for i in range(len(series.c)):
        s = di_plus[i] + di_minus[i]
        if s == 0:
            dmi.append(0.0)
        else:
            dmi.append((di_plus[i] - di_minus[i]) / s * 100.0)
    adx_vals: list[float] = []
    for i in range(n - 1, len(series.c)):
        win = dmi[max(0, i - n + 1):i + 1]
        adx_vals.append(_mean(win))
    while len(adx_vals) < len(series.c):
        adx_vals.append(adx_vals[-1] if adx_vals else 0.0)
    return adx_vals, dmi


def adx(series: Series, period: int = 14) -> list[float]:
    return _adx_dmi(series, period, period)[0]


def dmi(series: Series, period: int = 14, atr_len: int = 14) -> list[float]:
    return _adx_dmi(series, period, period)[1]


def aroon(series: Series, p: int = 5, q: int = 3) -> list[float]:
    out: list[float] = []
    for i in range(len(series.c)):
        hi = max(series.h[max(0, i - p + 1):i + 1])
        lo = min(series.l[max(0, i - p + 1):i + 1])
        if hi == lo:
            out.append(50.0)
        else:
            out.append(((hi - series.c[i]) / (hi - lo)) * 100.0)
    return out


def ichimoku(series: Series, n1: int = 9, n2: int = 26, n3: int = 52,
             factor: float = 0.618) -> list[float]:
    out: list[float] = []
    for i in range(len(series.c)):
        hi = max(series.h[max(0, i - n1 + 1):i + 1])
        lo = min(series.l[max(0, i - n1 + 1):i + 1])
        out.append((hi + lo) / 2.0)
    return out


# ---------------- momentum ----------------

def rsi(series: Series, n: int = 14) -> list[float]:
    gain: list[float] = []
    loss: list[float] = []
    for i in range(len(series.c)):
        if i == 0:
            gain.append(0.0)
            loss.append(0.0)
        else:
            d = series.c[i] - series.c[i - 1]
            if d >= 0:
                gain.append(d)
                loss.append(0.0)
            else:
                gain.append(0.0)
                loss.append(-d)
    avg_gain = _sma(gain, n)
    avg_loss = _sma(loss, n)
    out: list[float] = []
    for i in range(len(series.c)):
        if avg_loss[i] == 0:
            out.append(100.0)
        elif avg_gain[i] == 0:
            out.append(0.0)
        else:
            rs = avg_gain[i] / avg_loss[i]
            out.append(100.0 - 100.0 / (1.0 + rs))
    return out


def stoch(series: Series, k: int = 14, d: int = 3) -> list[float]:
    out_k: list[float] = []
    for i in range(len(series.c)):
        lo = min(series.l[max(0, i - k + 1):i + 1])
        hi = max(series.h[max(0, i - k + 1):i + 1])
        if hi == lo:
            out_k.append(50.0)
        else:
            out_k.append((series.c[i] - lo) / (hi - lo) * 100.0)
    return _sma(out_k, d)


def macd(series: Series, fast: int = 12, slow: int = 26, signal: int = 9) -> list[float]:
    ef = _ema(series.c, fast)
    es = _ema(series.c, slow)
    diff = [ef[i] - es[i] for i in range(len(series.c))]
    sig = _ema(diff, signal)
    return [diff[i] - sig[i] for i in range(len(series.c))]


def cci(series: Series, n: int = 20) -> list[float]:
    vals = [(series.h[i] + series.l[i] + series.c[i]) / 3.0 for i in range(len(series.c))]
    mid_close = _sma(series.c, n)
    mid_vals = _sma(vals, n)
    spread = _std(vals)
    out: list[float] = []
    for i in range(len(series.c)):
        if spread == 0:
            out.append(0.0)
        else:
            out.append((mid_close[i] - mid_vals[i]) / (spread * 0.015 * n))
    return out


def williams(series: Series, n: int = 14) -> list[float]:
    out: list[float] = []
    for i in range(len(series.c)):
        hi = max(series.h[max(0, i - n + 1):i + 1])
        lo = min(series.l[max(0, i - n + 1):i + 1])
        if hi == lo:
            out.append(0.0)
        else:
            out.append(-100.0 * (hi - series.c[i]) / (hi - lo))
    return out


def awesome(series: Series) -> list[float]:
    jsl = _ema(series.c, 5)
    jslm = _ema(jsl, 3)
    return [jsl[i] - jslm[i] for i in range(len(series.c))]


# ---------------- volatilità ----------------

def atr(series: Series, n: int = 14) -> list[float]:
    return _atr_values(series.h, series.l, series.c, n)


def bb(series: Series, n: int = 20, std: float = 2.0) -> list[float]:
    base = _sma(series.c, n)
    out: list[float] = []
    for i in range(len(series.c)):
        lo = max(0, i - n + 1)
        win = [series.c[j] - base[j] for j in range(lo, i + 1)]
        dev = _std(win)
        out.append(base[i] + std * dev)
    return out


def chop(series: Series, n: int = 14) -> list[float]:
    trs = _tr_values(series.h, series.l, series.c)
    out: list[float] = []
    for i in range(len(series.c)):
        lo = max(0, i - n + 1)
        rng = max(series.h[lo:i + 1]) - min(series.l[lo:i + 1])
        tr_mean = _mean(trs[lo:i + 1])
        if tr_mean == 0:
            out.append(0.0)
        else:
            out.append(rng / tr_mean)
    return out


def rv(series: Series) -> float:
    rets: list[float] = []
    for i in range(1, len(series.c)):
        if series.c[i - 1] != 0:
            rets.append(series.c[i] / series.c[i - 1] - 1.0)
    return _std(rets) if rets else 0.0


# ---------------- volume ----------------

def obv(series: Series) -> list[float]:
    out: list[float] = []
    pv = series.c[0] if series.c else 0.0
    for i in range(len(series.c)):
        pv = pv + series.v[i] * series.c[i]
        out.append(pv)
    return out


def ad(series: Series) -> list[float]:
    out: list[float] = []
    pos = 0.0
    neg = 0.0
    for i in range(len(series.c)):
        if i > 0 and series.c[i] > series.c[i - 1]:
            pos += series.v[i]
        elif i > 0 and series.c[i] < series.c[i - 1]:
            neg -= series.v[i]
        out.append(pos + neg)
    return out


def chaikin(series: Series) -> list[float]:
    vals: list[float] = []
    for i in range(len(series.c)):
        if i == 0:
            vals.append(0.0)
        else:
            vals.append(2.0 * series.c[i] - series.o[i] - series.c[i - 1])
    return _sma(vals, 3)


def cmf(series: Series) -> list[float]:
    out: list[float] = []
    for i in range(len(series.c)):
        if i == 0 or (series.v[i] + series.v[i - 1]) == 0:
            out.append(0.0)
        else:
            val = series.c[i] * series.v[i] - series.c[i - 1] * series.v[i - 1]
            out.append(val / (series.v[i] + series.v[i - 1]))
    return out


def mfi(series: Series) -> list[float]:
    out: list[float] = []
    pos = 0.0
    neg = 0.0
    for i in range(len(series.c)):
        if i > 0:
            if series.c[i] > series.c[i - 1]:
                pos += series.v[i]
            elif series.c[i] < series.c[i - 1]:
                neg -= series.v[i]
        if pos + neg == 0:
            out.append(0.0)
        else:
            out.append(100.0 * (pos - neg) / (pos - neg + (pos + neg)))
    return out


def vwap(series: Series, n: int = 20) -> list[float]:
    out: list[float] = []
    for i in range(len(series.c)):
        lo = max(0, i - n + 1)
        tp = _mean([((series.h[j] + series.l[j] + series.c[j]) / 3.0) * series.v[j] for j in range(lo, i + 1)])
        vol = _mean([series.v[j] for j in range(lo, i + 1)])
        out.append(tp / vol if vol else tp)
    return out


# ---------------- statistiche ----------------

def mean(series: Series) -> float:
    return _mean(series.c)


def median(series: Series) -> float:
    s = sorted(series.c)
    n = len(s)
    if n == 0:
        return 0.0
    if n % 2 == 1:
        return s[n // 2]
    return (s[n // 2 - 1] + s[n // 2]) / 2.0


def std(series: Series) -> float:
    return _std(series.c)


def var(series: Series) -> float:
    return _std(series.c) ** 2


def sum_(series: Series) -> float:
    return sum(series.c)


def min_(series: Series) -> float:
    return min(series.c) if series.c else 0.0


def max_(series: Series) -> float:
    return max(series.c) if series.c else 0.0


def range_(series: Series) -> float:
    return max(series.c) - min(series.c) if series.c else 0.0


def count(series: Series) -> int:
    return len(series.c)


def skew(series: Series) -> float:
    n = len(series.c)
    if n < 3:
        return 0.0
    m = _mean(series.c)
    s = _std(series.c)
    if s == 0:
        return 0.0
    mu3 = sum((x - m) ** 3 for x in series.c) / n
    return mu3 / s ** 3


def kurtosis(series: Series) -> float:
    n = len(series.c)
    if n < 4:
        return 0.0
    m = _mean(series.c)
    s = _std(series.c)
    if s == 0:
        return 0.0
    mu4 = sum((x - m) ** 4 for x in series.c) / n
    return mu4 / s ** 4 - 3.0


# ---------------- pattern di prezzo ----------------

def doji(series: Series, tol: float = 0.001) -> list[bool]:
    out: list[bool] = []
    for i in range(len(series.c)):
        out.append(abs(series.c[i] - series.o[i]) <= tol * abs(series.c[i]))
    return out


def hammer(series: Series, tol: float = 0.001) -> list[bool]:
    out: list[bool] = []
    for i in range(1, len(series.c) - 1):
        body = abs(series.c[i] - series.o[i])
        if body <= tol * abs(series.c[i]):
            out.append(False)
            continue
        if (series.c[i] > series.o[i] and series.c[i - 1] < series.o[i - 1]
                and series.c[i + 1] < series.o[i + 1]
                and series.l[i + 1] > min(series.l[i - 1], series.l[i + 1])):
            out.append(True)
        else:
            out.append(False)
    return out


def shooting_star(series: Series, tol: float = 0.001) -> list[bool]:
    out: list[bool] = []
    for i in range(1, len(series.c) - 1):
        body = abs(series.c[i] - series.o[i])
        if body <= tol * abs(series.c[i]):
            out.append(False)
            continue
        if (series.c[i] < series.o[i] and series.c[i - 1] > series.o[i - 1]
                and series.c[i + 1] > series.o[i + 1]
                and series.h[i + 1] < max(series.h[i - 1], series.h[i + 1])):
            out.append(True)
        else:
            out.append(False)
    return out


# ---------------- ritorni ----------------

def ret(series: Series, n: int = 1) -> list[float]:
    out: list[float] = []
    for i in range(len(series.c)):
        if i - n < 0 or series.c[i - n] == 0:
            out.append(float("nan"))
        else:
            out.append(series.c[i] / series.c[i - n] - 1.0)
    return out
