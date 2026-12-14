"""Pure signal logic for the three strategies.

The strategies in ``strategies/`` only call these functions. Keeping the logic
pure makes it easy to test for lookahead: a truncated data set must produce
exactly the same signals for the candles it still contains.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

TREND_DEFAULTS: dict[str, Any] = {
    "ema_fast": 50,
    "ema_slow": 200,
    "atr_min_pct": 0.5,
    "atr_max_pct": 6.0,
    "rsi_max": 70.0,
    "rsi_exit": 75.0,
}

MEANREV_DEFAULTS: dict[str, Any] = {
    "rsi_buy": 30.0,
    "rsi_sell": 55.0,
    "adx_max": 25.0,
    "bb_std": 2.0,
    "trend_ema": 200,
}


def trend_indicators(dataframe: pd.DataFrame, params: dict[str, Any]) -> pd.DataFrame:
    import talib.abstract as ta

    df = dataframe.copy()
    df["ema_fast"] = ta.EMA(df, timeperiod=int(params["ema_fast"]))
    df["ema_slow"] = ta.EMA(df, timeperiod=int(params["ema_slow"]))
    df["atr"] = ta.ATR(df, timeperiod=14)
    df["atr_pct"] = df["atr"] / df["close"] * 100.0
    df["rsi"] = ta.RSI(df, timeperiod=14)
    return df


def trend_entry(dataframe: pd.DataFrame, params: dict[str, Any]) -> pd.Series:
    """Long when the fast EMA leads the slow EMA, price is above both, and
    volatility (ATR as % of price) is inside a healthy band."""
    df = trend_indicators(dataframe, params)
    condition = (
        (df["ema_fast"] > df["ema_slow"])
        & (df["close"] > df["ema_slow"])
        & (df["atr_pct"] >= float(params["atr_min_pct"]))
        & (df["atr_pct"] <= float(params["atr_max_pct"]))
        & (df["rsi"] < float(params["rsi_max"]))
        & (df["volume"] > 0)
    )
    return condition.fillna(False)


def trend_exit(dataframe: pd.DataFrame, params: dict[str, Any]) -> pd.Series:
    """Leave when the trend flips or momentum is stretched."""
    df = trend_indicators(dataframe, params)
    condition = (df["ema_fast"] < df["ema_slow"]) | (df["rsi"] > float(params["rsi_exit"]))
    return condition.fillna(False)


def meanrev_indicators(dataframe: pd.DataFrame, params: dict[str, Any]) -> pd.DataFrame:
    import talib.abstract as ta

    df = dataframe.copy()
    bands = ta.BBANDS(
        df, timeperiod=20, nbdevup=float(params["bb_std"]), nbdevdn=float(params["bb_std"])
    )
    df["bb_upper"] = bands["upperband"]
    df["bb_middle"] = bands["middleband"]
    df["bb_lower"] = bands["lowerband"]
    df["rsi"] = ta.RSI(df, timeperiod=14)
    df["adx"] = ta.ADX(df, timeperiod=14)
    df["trend_ema"] = ta.EMA(df, timeperiod=int(params["trend_ema"]))
    return df


def meanrev_entry(dataframe: pd.DataFrame, params: dict[str, Any]) -> pd.Series:
    """Buy a pullback below the lower band, only in a calm uptrend.

    The regime filter has two parts: price above the long EMA (bull regime)
    and ADX below the threshold (no strong directional trend, so the move is
    more likely to revert).
    """
    df = meanrev_indicators(dataframe, params)
    condition = (
        (df["close"] < df["bb_lower"])
        & (df["rsi"] < float(params["rsi_buy"]))
        & (df["adx"] < float(params["adx_max"]))
        & (df["close"] > df["trend_ema"])
        & (df["volume"] > 0)
    )
    return condition.fillna(False)


def meanrev_exit(dataframe: pd.DataFrame, params: dict[str, Any]) -> pd.Series:
    df = meanrev_indicators(dataframe, params)
    condition = (df["close"] > df["bb_middle"]) | (df["rsi"] > float(params["rsi_sell"]))
    return condition.fillna(False)


def buyhold_entry(dataframe: pd.DataFrame, params: dict[str, Any] | None = None) -> pd.Series:
    """Buy on every candle; with one open trade the first fill is the only fill."""
    return (dataframe["volume"] > 0).fillna(False)


def buyhold_exit(dataframe: pd.DataFrame, params: dict[str, Any] | None = None) -> pd.Series:
    return pd.Series(False, index=dataframe.index)
