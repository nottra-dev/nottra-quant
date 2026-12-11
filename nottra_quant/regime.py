"""Market regime detection.

The regime describes how the market looks right now, using only candles that
are already closed:

- ``atr_pct``: average true range as a percentage of price (how much it moves),
- ``range_pct``: (high - low) / close of the current candle (how wide it is),
- ``adx``: trend strength.

A market is *unstable* when volatility, candle width or trend strength is above
the limit. The strategy then stays out, or uses a smaller stake in the paper
broker. Every input is a trailing indicator, so the rule cannot look ahead.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import pandas as pd
import talib.abstract as ta


@dataclass(frozen=True)
class RegimeLimits:
    atr_pct_max: float = 3.0
    range_pct_max: float = 4.0
    adx_max: float = 40.0
    unstable_stake_factor: float = 0.5

    def validate(self) -> None:
        if self.atr_pct_max <= 0 or self.range_pct_max <= 0 or self.adx_max <= 0:
            raise ValueError("regime limits must be positive")
        if not 0 < self.unstable_stake_factor <= 1:
            raise ValueError("unstable stake factor must be in (0, 1]")

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


LIMITS = RegimeLimits()


def regime_indicators(dataframe: pd.DataFrame) -> pd.DataFrame:
    df = dataframe.copy()
    df["atr"] = ta.ATR(df, timeperiod=14)
    df["atr_pct"] = df["atr"] / df["close"] * 100.0
    df["adx"] = ta.ADX(df, timeperiod=14)
    df["range_pct"] = (df["high"] - df["low"]) / df["close"] * 100.0
    return df


def unstable_mask(dataframe: pd.DataFrame, limits: RegimeLimits = LIMITS) -> pd.Series:
    """True when the market is too violent for a position."""
    limits.validate()
    df = regime_indicators(dataframe)
    condition = (
        (df["atr_pct"] > limits.atr_pct_max)
        | (df["range_pct"] > limits.range_pct_max)
        | (df["adx"] > limits.adx_max)
    )
    return condition.fillna(True)


def regime_label(dataframe: pd.DataFrame, limits: RegimeLimits = LIMITS) -> pd.Series:
    labels = pd.Series("calm", index=dataframe.index, dtype=object)
    labels[unstable_mask(dataframe, limits)] = "unstable"
    return labels


def describe(dataframe: pd.DataFrame, limits: RegimeLimits = LIMITS) -> dict[str, Any]:
    """Share of unstable candles and the mean inputs. Used by the report."""
    df = regime_indicators(dataframe)
    mask = unstable_mask(dataframe, limits)
    return {
        "candles": int(len(df)),
        "unstable_share_pct": float(mask.mean() * 100.0) if len(df) else 0.0,
        "atr_pct_mean": float(df["atr_pct"].mean()) if len(df) else 0.0,
        "range_pct_mean": float(df["range_pct"].mean()) if len(df) else 0.0,
        "adx_mean": float(df["adx"].mean()) if len(df) else 0.0,
        "limits": limits.as_dict(),
    }
