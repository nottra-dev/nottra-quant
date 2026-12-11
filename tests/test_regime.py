"""Regime detection: calm markets pass, violent markets are blocked."""

import numpy as np
import pandas as pd
import pytest

from nottra_quant.regime import (
    LIMITS,
    RegimeLimits,
    describe,
    regime_indicators,
    regime_label,
    unstable_mask,
)


def _frame(rows: int = 80, width: float = 0.5, drift: float = 0.0) -> pd.DataFrame:
    rng = np.random.default_rng(11)
    index = pd.date_range("2026-01-01", periods=rows, freq="h", tz="UTC")
    close = 100.0 + np.cumsum(rng.normal(drift, 0.15, rows))
    return pd.DataFrame(
        {
            "date": index,
            "open": close,
            "high": close + width,
            "low": close - width,
            "close": close,
            "volume": 10.0,
        }
    )


def test_calm_market_is_not_blocked():
    frame = _frame()
    assert not unstable_mask(frame).iloc[-1]
    assert regime_label(frame).iloc[-1] == "calm"


def test_wide_candles_are_blocked():
    frame = _frame()
    frame.loc[frame.index[-1], "high"] = frame["close"].iloc[-1] * 1.10
    frame.loc[frame.index[-1], "low"] = frame["close"].iloc[-1] * 0.94
    assert bool(unstable_mask(frame).iloc[-1])


def test_violent_trend_is_blocked_by_adx():
    frame = _frame(rows=120, drift=2.0)
    indicators = regime_indicators(frame)
    assert indicators["adx"].iloc[-1] > LIMITS.adx_max
    assert bool(unstable_mask(frame).iloc[-1])


def test_limits_are_validated():
    with pytest.raises(ValueError, match="positive"):
        unstable_mask(_frame(), RegimeLimits(atr_pct_max=0))
    with pytest.raises(ValueError, match="stake factor"):
        RegimeLimits(unstable_stake_factor=0).validate()


def test_describe_reports_share_of_unstable_candles():
    info = describe(_frame())
    assert info["candles"] == 80
    assert 0.0 <= info["unstable_share_pct"] <= 100.0
    assert info["limits"]["atr_pct_max"] == LIMITS.atr_pct_max
