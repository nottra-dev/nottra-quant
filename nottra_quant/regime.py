"""Market regime detection.

The regime describes how the market looks right now, using only candles that
are already closed:

- ``atr_pct``: average true range as a percentage of price (how much it moves),
- ``range_pct``: (high - low) / close of the current candle (how wide it is),
- ``adx``: trend strength.

A market is *unstable* when volatility, candle width or trend strength is above
the limit. The strategy then stays out, or uses a smaller stake in the paper
broker. Every input is a trailing indicator, so the rule cannot look ahead.

Block 6 adds a four-label classification on top of the same indicators, used
by the walk-forward measurement, the dashboard and each strategy declaration:

- ``fragile``: volatility is high (ATR% above the fragile limit, or the candle
  is unusually wide) — an extreme event may be unfolding;
- ``trend_up`` / ``trend_down``: price above/below the 50 and 200 period moving
  averages, with the 50 above/below the 200;
- ``range``: everything else.

Liquidity (volume against its own trailing average) is reported as an
indicator but does not change the label by itself: a quiet market with no
volume is still a range. Every indicator is trailing, so the label of a candle
never uses a future candle. The binary ``calm``/``unstable`` label above is
unchanged: existing strategies and the dashboard keep working.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import pandas as pd

from .indicators import adx_series, atr_series

REGIMES = ("trend_up", "trend_down", "range", "fragile")
KIND = "unknown"


@dataclass(frozen=True)
class RegimeLimits:
    atr_pct_max: float = 3.0
    range_pct_max: float = 4.0
    adx_max: float = 40.0
    unstable_stake_factor: float = 0.5
    # Four-label classification (Block 6). A 1h candle ATR is far smaller
    # than a 1d one, so the fragile limit is read per timeframe by callers.
    fragile_atr_pct_1d: float = 6.0
    fragile_range_pct_1d: float = 8.0
    atr_window: int = 14
    ma_fast: int = 50
    ma_slow: int = 200
    volume_window: int = 20
    volume_min_ratio: float = 0.0

    def validate(self) -> None:
        if self.atr_pct_max <= 0 or self.range_pct_max <= 0 or self.adx_max <= 0:
            raise ValueError("regime limits must be positive")
        if not 0 < self.unstable_stake_factor <= 1:
            raise ValueError("unstable stake factor must be in (0, 1]")
        if self.fragile_atr_pct_1d <= 0 or self.fragile_range_pct_1d <= 0:
            raise ValueError("fragile limits must be positive")
        if self.ma_fast < 1 or self.ma_slow <= self.ma_fast:
            raise ValueError("moving averages must satisfy 1 <= ma_fast < ma_slow")
        if self.volume_window < 2:
            raise ValueError("volume window must be at least 2")
        if self.atr_window < 2:
            raise ValueError("atr window must be at least 2")
        if self.volume_min_ratio < 0:
            raise ValueError("volume_min_ratio must be >= 0")

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


LIMITS = RegimeLimits()


def regime_indicators(dataframe: pd.DataFrame, limits: RegimeLimits | None = None) -> pd.DataFrame:
    lim = limits or LIMITS
    lim.validate()
    df = dataframe.copy()
    df["atr"] = atr_series(df, lim.atr_window)
    df["atr_pct"] = df["atr"] / df["close"] * 100.0
    df["adx"] = adx_series(df, 14)
    df["range_pct"] = (df["high"] - df["low"]) / df["close"] * 100.0
    return df


def unstable_mask(dataframe: pd.DataFrame, limits: RegimeLimits = LIMITS) -> pd.Series:
    """True when the market is too violent for a position."""
    limits.validate()
    df = regime_indicators(dataframe, limits)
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
    df = regime_indicators(dataframe, limits)
    mask = unstable_mask(dataframe, limits)
    return {
        "candles": int(len(df)),
        "unstable_share_pct": float(mask.mean() * 100.0) if len(df) else 0.0,
        "atr_pct_mean": float(df["atr_pct"].mean()) if len(df) else 0.0,
        "range_pct_mean": float(df["range_pct"].mean()) if len(df) else 0.0,
        "adx_mean": float(df["adx"].mean()) if len(df) else 0.0,
        "limits": limits.as_dict(),
    }


# --------------------------------------------------------------------------
# Four-label regime (Block 6)
# --------------------------------------------------------------------------

def _sma(close: pd.Series, window: int) -> pd.Series:
    return close.rolling(window, min_periods=window).mean()


def extended_indicators(
    dataframe: pd.DataFrame, limits: RegimeLimits = LIMITS, timeframe: str = "1d"
) -> pd.DataFrame:
    """regime_indicators plus MA50/MA200 distance and volume ratio.

    ``timeframe`` only selects the fragile thresholds: a 1h ATR% of 2% is a
    violent hour, a 1d ATR% of 2% is calm. The 1h/4h thresholds scale the
    daily ones by the square root of the candles per day, which is the
    standard volatility scaling and is declared here, not hidden.
    """
    limits.validate()
    df = regime_indicators(dataframe, limits)
    df["ma50"] = _sma(df["close"], limits.ma_fast)
    df["ma200"] = _sma(df["close"], limits.ma_slow)
    df["ma50_pct"] = (df["close"] / df["ma50"] - 1.0) * 100.0
    df["ma200_pct"] = (df["close"] / df["ma200"] - 1.0) * 100.0
    vol_mean = df["volume"].rolling(limits.volume_window, min_periods=limits.volume_window).mean()
    df["volume_ratio"] = df["volume"] / vol_mean
    scales = {"1d": 1.0, "12h": 1.0, "1h": 24.0, "4h": 6.0, "6h": 4.0, "2h": 12.0,
              "30m": 48.0, "15m": 96.0, "5m": 288.0, "1m": 1440.0}
    per_day = scales.get(timeframe, 1.0)
    root = per_day ** 0.5
    df["fragile_atr_pct"] = limits.fragile_atr_pct_1d / root
    df["fragile_range_pct"] = limits.fragile_range_pct_1d / root
    return df


def classify_regimes(
    dataframe: pd.DataFrame, limits: RegimeLimits = LIMITS, timeframe: str = "1d"
) -> pd.Series:
    """One label per candle: trend_up, trend_down, range or fragile.

    Trailing only: every input at row i uses candles up to i. Rows without
    enough history (no MA200 yet) are ``range`` — the honest answer is "no
    trend can be certified yet", and the caller can see the candle count.
    """
    df = extended_indicators(dataframe, limits, timeframe)
    up = (
        (df["close"] > df["ma50"])
        & (df["close"] > df["ma200"])
        & (df["ma50"] > df["ma200"])
    )
    down = (
        (df["close"] < df["ma50"])
        & (df["close"] < df["ma200"])
        & (df["ma50"] < df["ma200"])
    )
    fragile = (df["atr_pct"] > df["fragile_atr_pct"]) | (
        df["range_pct"] > df["fragile_range_pct"]
    )
    liquid = df["volume_ratio"] >= limits.volume_min_ratio
    labels = pd.Series("range", index=df.index, dtype=object)
    labels[up.fillna(False) & liquid.fillna(True)] = "trend_up"
    labels[down.fillna(False) & liquid.fillna(True)] = "trend_down"
    labels[fragile.fillna(False)] = "fragile"
    return labels


def regime_reason(row: Any) -> str:
    """One plain-language sentence explaining a single classified candle."""
    label = str(row.get("regime", ""))
    text = []
    if row.get("atr_pct") is not None and not pd.isna(row.get("atr_pct")):
        text.append(f"ATR {float(row['atr_pct']):.2f}%")
    if row.get("ma50_pct") is not None and not pd.isna(row.get("ma50_pct")):
        text.append(f"price vs MA{50} {float(row['ma50_pct']):+.2f}%")
    if row.get("ma200_pct") is not None and not pd.isna(row.get("ma200_pct")):
        text.append(f"vs MA200 {float(row['ma200_pct']):+.2f}%")
    if row.get("volume_ratio") is not None and not pd.isna(row.get("volume_ratio")):
        text.append(f"volume x{float(row['volume_ratio']):.2f} of its average")
    base = ", ".join(text) if text else "not enough history for MA200"
    return f"{label}: {base}"


def current_regime(
    dataframe: pd.DataFrame, limits: RegimeLimits = LIMITS, timeframe: str = "1d"
) -> dict[str, Any]:
    """Latest candle regime with its indicators and a plain reason."""
    if len(dataframe) == 0:
        return {"available": False, "reason": "no candles", "regime": None}
    df = extended_indicators(dataframe, limits, timeframe)
    labels = classify_regimes(dataframe, limits, timeframe)
    last = df.iloc[-1]
    label = str(labels.iloc[-1])
    row = {
        "regime": label,
        "atr_pct": None if pd.isna(last.get("atr_pct")) else round(float(last["atr_pct"]), 4),
        "range_pct": None if pd.isna(last.get("range_pct")) else round(float(last["range_pct"]), 4),
        "ma50_pct": None if pd.isna(last.get("ma50_pct")) else round(float(last["ma50_pct"]), 4),
        "ma200_pct": None if pd.isna(last.get("ma200_pct")) else round(float(last["ma200_pct"]), 4),
        "volume_ratio": None if pd.isna(last.get("volume_ratio")) else round(float(last["volume_ratio"]), 4),
        "adx": None if pd.isna(last.get("adx")) else round(float(last["adx"]), 2),
    }
    return {
        "available": True,
        "candle": str(dataframe["date"].iloc[-1]) if "date" in dataframe else None,
        "candles": int(len(dataframe)),
        **row,
        "reason": regime_reason(row),
        "limits": limits.as_dict(),
    }
