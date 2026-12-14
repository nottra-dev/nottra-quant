"""Pure signal logic for the strategy lab.

Every function takes a candle frame and a parameter dict and returns a boolean
series. All inputs are trailing (closed candles only), so a truncated data set
must give identical signals for the candles it still contains; the lookahead
tests prove that.

The momentum strategy needs both pairs at once. ``momentum_series`` takes the
two frames aligned on the same index and returns the chosen pair per candle,
with hysteresis: the holding switches only when the gap between the two
returns passes ``switch_gap_pct``, so it does not trade on noise.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .data import timeframe_delta


class _LazyTalib:
    """Defers ``talib.abstract`` until a lab function actually runs, so
    importing this module (e.g. ``nottra-quant ci``) does not need the
    TA-Lib C library."""

    _mod: Any = None

    def __getattr__(self, name: str) -> Any:
        if _LazyTalib._mod is None:
            import talib.abstract as _ta

            _LazyTalib._mod = _ta
        return getattr(_LazyTalib._mod, name)


ta = _LazyTalib()  # type: ignore[assignment]


def lab_trend_indicators(dataframe: pd.DataFrame, params: dict[str, Any]) -> pd.DataFrame:
    df = dataframe.copy()
    df["ema_fast"] = ta.EMA(df, timeperiod=int(params["ema_fast"]))
    df["ema_slow"] = ta.EMA(df, timeperiod=int(params["ema_slow"]))
    df["adx"] = ta.ADX(df, timeperiod=14)
    df["rsi"] = ta.RSI(df, timeperiod=14)
    df["atr"] = ta.ATR(df, timeperiod=14)
    df["atr_pct"] = df["atr"] / df["close"] * 100.0
    return df


def lab_trend_entry(dataframe: pd.DataFrame, params: dict[str, Any]) -> pd.Series:
    """Long when the fast average leads the slow one, price is above the slow
    average, the trend is strong enough (ADX), not stretched (RSI) and the
    volatility sits inside the declared band."""
    df = lab_trend_indicators(dataframe, params)
    condition = (
        (df["ema_fast"] > df["ema_slow"])
        & (df["close"] > df["ema_slow"])
        & (df["adx"] >= float(params["adx_min"]))
        & (df["rsi"] < float(params["rsi_max"]))
        & (df["atr_pct"] >= float(params["atr_min_pct"]))
        & (df["atr_pct"] <= float(params["atr_max_pct"]))
        & (df["volume"] > 0)
    )
    return condition.fillna(False)


def lab_trend_exit(dataframe: pd.DataFrame, params: dict[str, Any]) -> pd.Series:
    """Leave when the fast average falls back under the slow one."""
    df = lab_trend_indicators(dataframe, params)
    return (df["ema_fast"] < df["ema_slow"]).fillna(False)


def meanrev_time_indicators(dataframe: pd.DataFrame, params: dict[str, Any]) -> pd.DataFrame:
    df = dataframe.copy()
    bands = ta.BBANDS(
        df,
        timeperiod=int(params["bb_period"]),
        nbdevup=float(params["bb_std"]),
        nbdevdn=float(params["bb_std"]),
    )
    df["bb_upper"] = bands["upperband"]
    df["bb_middle"] = bands["middleband"]
    df["bb_lower"] = bands["lowerband"]
    df["rsi"] = ta.RSI(df, timeperiod=14)
    df["trend_ema"] = ta.EMA(df, timeperiod=int(params["trend_ema"]))
    return df


def meanrev_time_entry(dataframe: pd.DataFrame, params: dict[str, Any]) -> pd.Series:
    """Buy a close below the lower band while price is above the long average
    (uptrend pullback) and RSI is oversold."""
    df = meanrev_time_indicators(dataframe, params)
    condition = (
        (df["close"] < df["bb_lower"])
        & (df["rsi"] < float(params["rsi_buy"]))
        & (df["close"] > df["trend_ema"])
        & (df["volume"] > 0)
    )
    return condition.fillna(False)


def meanrev_time_exit(dataframe: pd.DataFrame, params: dict[str, Any]) -> pd.Series:
    """Exit at the middle band or when RSI is no longer oversold. The time
    stop is enforced by the strategy (max_hold_hours)."""
    df = meanrev_time_indicators(dataframe, params)
    condition = (df["close"] > df["bb_middle"]) | (df["rsi"] > float(params["rsi_sell"]))
    return condition.fillna(False)


def breakout_indicators(dataframe: pd.DataFrame, params: dict[str, Any]) -> pd.DataFrame:
    df = dataframe.copy()
    lookback = int(params["lookback"])
    exit_lookback = int(params["exit_lookback"])
    prev_high = df["high"].shift(1)
    prev_low = df["low"].shift(1)
    df["prev_high"] = prev_high.rolling(lookback).max()
    df["prev_low"] = prev_low.rolling(lookback).min()
    df["exit_low"] = prev_low.rolling(exit_lookback).min()
    df["exit_high"] = prev_high.rolling(exit_lookback).max()
    returns = np.log(df["close"] / df["close"].shift(1))
    df["realised_vol_pct"] = returns.rolling(int(params["vol_window"])).std() * 100.0
    df["trend_ema"] = ta.EMA(df, timeperiod=int(params["ema_slow"]))
    return df


def breakout_entry(dataframe: pd.DataFrame, params: dict[str, Any]) -> pd.Series:
    """Long on a close above the highest high of the previous N candles, with
    realised volatility inside the declared band and price above the long
    average (the breakout must agree with the large trend)."""
    df = breakout_indicators(dataframe, params)
    condition = (
        (df["close"] > df["prev_high"])
        & (df["close"] > df["trend_ema"])
        & (df["realised_vol_pct"] >= float(params["vol_min_pct"]))
        & (df["realised_vol_pct"] <= float(params["vol_max_pct"]))
        & (df["volume"] > 0)
    )
    return condition.fillna(False)


def breakout_exit(dataframe: pd.DataFrame, params: dict[str, Any]) -> pd.Series:
    """Leave when the close falls below the lowest low of the last candles."""
    df = breakout_indicators(dataframe, params)
    return (df["close"] < df["exit_low"]).fillna(False)


def align_pairs(
    btc: pd.DataFrame, eth: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Inner-join the two frames on the candle date; drop incomplete rows."""
    if len(btc) == 0 or len(eth) == 0:
        empty = btc.iloc[0:0].copy()
        return empty, empty.copy()
    merged = btc[["date", "close"]].merge(
        eth[["date", "close"]], on="date", suffixes=("_btc", "_eth")
    )
    merged = merged.dropna(subset=["close_btc", "close_eth"]).reset_index(drop=True)
    btc_aligned = btc.set_index("date").loc[merged["date"]].reset_index()
    eth_aligned = eth.set_index("date").loc[merged["date"]].reset_index()
    return btc_aligned, eth_aligned


def momentum_series(
    btc: pd.DataFrame, eth: pd.DataFrame, params: dict[str, Any]
) -> pd.Series:
    """Chosen pair per candle ("BTC/USDT" or "ETH/USDT"), with hysteresis.

    Returns are computed over ``window_hours``. When the gap between the two
    returns is at most ``switch_gap_pct``, the current holding is kept. Before
    enough history exists the choice is the stronger of the raw returns.
    """
    btc_a, eth_a = align_pairs(btc, eth)
    index = btc_a.index
    if len(btc_a) == 0:
        return pd.Series(dtype=object, index=index)
    window = int(params["window_hours"])
    gap_threshold = float(params["switch_gap_pct"]) / 100.0
    ret_btc = btc_a["close"].pct_change(window)
    ret_eth = eth_a["close"].pct_change(window)
    choices: list[str] = []
    current = ""
    for pos in range(len(btc_a)):
        rb = ret_btc.iloc[pos] if pos >= window else np.nan
        re_ = ret_eth.iloc[pos] if pos >= window else np.nan
        if pd.isna(rb) or pd.isna(re_):
            # Not enough history yet: keep the stronger raw return.
            rb_raw = float(btc_a["close"].iloc[pos]) / float(btc_a["close"].iloc[0]) - 1.0
            re_raw = float(eth_a["close"].iloc[pos]) / float(eth_a["close"].iloc[0]) - 1.0
            current = "BTC/USDT" if rb_raw >= re_raw else "ETH/USDT"
            choices.append(current)
            continue
        gap = float(rb) - float(re_)
        if not current:
            current = "BTC/USDT" if gap >= 0 else "ETH/USDT"
        elif current == "BTC/USDT" and gap < -gap_threshold:
            current = "ETH/USDT"
        elif current == "ETH/USDT" and gap > gap_threshold:
            current = "BTC/USDT"
        choices.append(current)
    return pd.Series(choices, index=index, dtype=object)


def momentum_frames(
    btc: pd.DataFrame, eth: pd.DataFrame, params: dict[str, Any]
) -> dict[str, pd.DataFrame]:
    """Both frames with a ``momentum_pick`` column, used by the strategy."""
    btc_a, eth_a = align_pairs(btc, eth)
    picks = momentum_series(btc_a, eth_a, params)
    out_btc = btc_a.copy()
    out_eth = eth_a.copy()
    out_btc["momentum_pick"] = picks.values
    out_eth["momentum_pick"] = picks.values
    return {"BTC/USDT": out_btc, "ETH/USDT": out_eth}


def ema_series(close: pd.Series, period: int) -> pd.Series:
    return ta.EMA(close, timeperiod=int(period))


def context_veto_series(
    dates: pd.Series,
    fear_greed: dict[str, int | None],
    funding: dict[str, float | None],
    params: dict[str, Any],
) -> pd.Series:
    """True where the context veto blocks the entry on that candle's day.

    The veto blocks when the daily Fear & Greed value is at most
    ``fear_greed_min`` (extreme fear) or when the funding rate is above
    ``funding_max`` (crowded long). A missing value never blocks by itself:
    the other input can still veto, and the strategy logs the veto reason.
    """
    fg_min = float(params["fear_greed_min"])
    funding_max = float(params["funding_max"])
    blocked = pd.Series(False, index=dates.index)
    for pos, stamp in enumerate(dates):
        day = pd.Timestamp(stamp).strftime("%Y-%m-%d")
        hour = pd.Timestamp(stamp).strftime("%Y-%m-%dT%H")
        fg = fear_greed.get(day)
        if fg is not None and fg <= fg_min:
            blocked.iloc[pos] = True
            continue
        rate = funding.get(hour)
        if rate is not None and rate > funding_max:
            blocked.iloc[pos] = True
    return blocked


def resample_candles(frame: pd.DataFrame, timeframe: str) -> pd.DataFrame:
    """Aggregate 1h candles into the strategy timeframe (4h or 1d).

    The bucket is labelled by its start. A partial final bucket is dropped
    only when empty; every bucket keeps open = first open, high = max,
    low = min, close = last close, volume = sum.
    """
    if timeframe in ("1h", ""):
        return frame.copy()
    delta = timeframe_delta(timeframe)
    if len(frame) == 0:
        return frame.copy()
    df = frame.copy()
    df["date"] = pd.to_datetime(df["date"], utc=True)
    origin = pd.Timestamp("1970-01-01", tz="UTC")
    df["_bucket"] = ((df["date"] - origin) // delta)
    df["_start"] = origin + df["_bucket"] * delta
    grouped = df.groupby("_start", sort=True)
    out = pd.DataFrame(
        {
            "date": grouped["date"].first().index,
            "open": grouped["open"].first(),
            "high": grouped["high"].max(),
            "low": grouped["low"].min(),
            "close": grouped["close"].last(),
            "volume": grouped["volume"].sum(),
        }
    ).reset_index(drop=True)
    out["date"] = pd.to_datetime(out["date"], utc=True)
    return out


def warmup_candles(params: dict[str, Any]) -> int:
    """Candles the lab strategies need before the first honest signal."""
    values = [
        int(params.get("ema_slow", 0) or 0),
        int(params.get("trend_ema", 0) or 0),
        int(params.get("ema_trend", 0) or 0),
        int(params.get("window_hours", 0) or 0),
        int(params.get("lookback", 0) or 0),
        int(params.get("bb_period", 0) or 0),
        int(params.get("atr_period", 0) or 0),
        int(params.get("adx_period", 0) or 0),
        int(params.get("vol_window", 0) or 0),
    ]
    return max(values) + 5


# ---------------------------------------------------------------------------
# Block 8: four new logics
# ---------------------------------------------------------------------------

def _atr_pct(df: pd.DataFrame, period: int) -> pd.Series:
    atr = ta.ATR(df, timeperiod=max(2, int(period)))
    return atr / df["close"] * 100.0


def volnorm_entry(dataframe: pd.DataFrame, params: dict[str, Any]) -> pd.Series:
    """Trend entry like lab_trend_entry, but the volatility band is relative:
    ATR% must sit inside [atr_ref * lo, atr_ref * hi], where ``atr_ref`` is
    the median ATR% over the reference window. Position size (handled in
    the simulator) shrinks when volatility is high versus the reference."""
    df = lab_trend_indicators(dataframe, params)
    ref = int(params.get("atr_ref_window", 168) or 168)
    atr_ref = df["atr_pct"].rolling(ref, min_periods=max(10, ref // 2)).median()
    df["atr_ref"] = atr_ref
    lo = float(params.get("atr_lo_factor", 0.5))
    hi = float(params.get("atr_hi_factor", 2.5))
    condition = (
        (df["ema_fast"] > df["ema_slow"])
        & (df["close"] > df["ema_slow"])
        & (df["adx"] >= float(params["adx_min"]))
        & (df["rsi"] < float(params["rsi_max"]))
        & (df["atr_pct"] >= atr_ref * lo)
        & (df["atr_pct"] <= atr_ref * hi)
        & (df["volume"] > 0)
    )
    return condition.fillna(False)


def volnorm_size_factor(dataframe: pd.DataFrame, params: dict[str, Any]) -> pd.Series:
    """Size factor in (0, 1]: full size at or below the reference ATR% scaled
    by atr_full_factor, shrinking as ATR% grows above it, floor at
    min_factor. Trailing only."""
    df = dataframe.copy()
    period = int(params.get("atr_period", 14) or 14)
    df["atr_pct"] = _atr_pct(df, period)
    ref = int(params.get("atr_ref_window", 168) or 168)
    atr_ref = df["atr_pct"].rolling(ref, min_periods=max(10, ref // 2)).median()
    full_at = atr_ref * float(params.get("atr_full_factor", 1.0))
    hi_at = atr_ref * float(params.get("atr_hi_factor", 2.5))
    ratio = (df["atr_pct"] - full_at) / (hi_at - full_at).replace(0, np.nan)
    min_factor = float(params.get("min_size_factor", 0.25))
    factor = 1.0 - ratio.clip(lower=0.0, upper=1.0) * (1.0 - min_factor)
    return factor.fillna(1.0).clip(lower=min_factor, upper=1.0)


def meanrev_range_entry(dataframe: pd.DataFrame, params: dict[str, Any]) -> pd.Series:
    """Buy only in a flat market: close below the lower Bollinger band while
    the long average is flat (slope near zero) and ADX is low (no trend).
    Tight stop and max hold time are enforced by the simulator."""
    df = meanrev_time_indicators(dataframe, params)
    df["adx"] = ta.ADX(df, timeperiod=int(params.get("adx_period", 14) or 14))
    slope = df["trend_ema"].pct_change(int(params.get("slope_lookback", 24) or 24)) * 100.0
    flat = slope.abs() <= float(params.get("flat_slope_max_pct", 1.0))
    condition = (
        (df["close"] < df["bb_lower"])
        & (df["rsi"] < float(params["rsi_buy"]))
        & (df["adx"] <= float(params.get("adx_max", 20.0)))
        & flat
        & (df["volume"] > 0)
    )
    return condition.fillna(False)


def meanrev_range_exit(dataframe: pd.DataFrame, params: dict[str, Any]) -> pd.Series:
    df = meanrev_time_indicators(dataframe, params)
    condition = (df["close"] > df["bb_middle"]) | (df["rsi"] > float(params["rsi_sell"]))
    return condition.fillna(False)


def breakout2_entry(dataframe: pd.DataFrame, params: dict[str, Any]) -> pd.Series:
    """Breakout with two-candle volume confirmation: close above the highest
    high of the previous N candles, and volume above its moving average
    multiplier for the signal candle AND the candle before it."""
    df = breakout_indicators(dataframe, params)
    vol_avg = df["volume"].rolling(int(params.get("vol_avg_window", 20) or 20)).mean()
    mult = float(params.get("vol_mult", 1.5))
    vol_ok = (df["volume"] >= vol_avg * mult) & (df["volume"].shift(1) >= vol_avg.shift(1) * mult)
    condition = (
        (df["close"] > df["prev_high"])
        & vol_ok
        & (df["close"] > df["trend_ema"])
        & (df["realised_vol_pct"] >= float(params["vol_min_pct"]))
        & (df["realised_vol_pct"] <= float(params["vol_max_pct"]))
        & (df["volume"] > 0)
    )
    return condition.fillna(False)


def cashstrong_entry(dataframe: pd.DataFrame, params: dict[str, Any]) -> pd.Series:
    """Cash by default: enter only when many strong signals agree at once:
    fast above slow EMA, price above slow EMA, close above the previous
    N-candle high, ADX at least adx_min, RSI in a middle band, volume at
    least vol_mult times its average, and ATR% inside the declared band."""
    df = lab_trend_indicators(dataframe, params)
    lookback = int(params.get("lookback", 20) or 20)
    prev_high = df["high"].shift(1).rolling(lookback).max()
    vol_avg = df["volume"].rolling(int(params.get("vol_avg_window", 20) or 20)).mean()
    condition = (
        (df["ema_fast"] > df["ema_slow"])
        & (df["close"] > df["ema_slow"])
        & (df["close"] > prev_high)
        & (df["adx"] >= float(params["adx_min"]))
        & (df["rsi"] >= float(params.get("rsi_min", 50.0)))
        & (df["rsi"] <= float(params["rsi_max"]))
        & (df["volume"] >= vol_avg * float(params.get("vol_mult", 1.5)))
        & (df["atr_pct"] >= float(params["atr_min_pct"]))
        & (df["atr_pct"] <= float(params["atr_max_pct"]))
        & (df["volume"] > 0)
    )
    return condition.fillna(False)
