"""Lookahead guard: future candles must not change past signals.

Two checks per strategy:
1. truncate the data set: signals for the remaining rows must be identical;
2. change every future price: signals before the change must be identical.
"""

from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from nottra_quant.signals import (
    MEANREV_DEFAULTS,
    TREND_DEFAULTS,
    meanrev_entry,
    meanrev_exit,
    trend_entry,
    trend_exit,
    trend_indicators,
)

START = datetime(2023, 1, 1, tzinfo=UTC)
CASES = [
    (trend_entry, TREND_DEFAULTS, 260),
    (trend_exit, TREND_DEFAULTS, 260),
    (meanrev_entry, MEANREV_DEFAULTS, 260),
    (meanrev_exit, MEANREV_DEFAULTS, 260),
]


def candles(count: int = 900, seed: int = 11) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    steps = rng.normal(0.0004, 0.012, count)
    price = 100.0 * np.exp(np.cumsum(steps))
    spread = price * (0.004 + rng.random(count) * 0.008)
    return pd.DataFrame(
        {
            "date": [START + timedelta(hours=i) for i in range(count)],
            "open": price * (1 + rng.normal(0, 0.001, count)),
            "high": price + spread,
            "low": price - spread,
            "close": price,
            "volume": 50 + rng.random(count) * 100,
        }
    )


@pytest.mark.parametrize(("function", "params", "warmup"), CASES)
def test_truncated_future_does_not_change_past_signals(function, params, warmup):
    df = candles()
    full = function(df, params)
    for cut in (500, 700, 850):
        part = function(df.iloc[:cut].reset_index(drop=True), params)
        assert full.iloc[:cut].reset_index(drop=True).equals(part)


@pytest.mark.parametrize(("function", "params", "warmup"), CASES)
def test_changed_future_does_not_change_past_signals(function, params, warmup):
    df = candles()
    full = function(df, params)
    for cut in (500, 700):
        perturbed = df.copy()
        perturbed.loc[cut:, ["open", "high", "low", "close"]] *= 4.0
        changed = function(perturbed, params)
        assert full.iloc[:cut].equals(changed.iloc[:cut])


def test_trend_entry_only_fires_when_the_filter_holds():
    df = candles(count=500, seed=3)
    entries = trend_entry(df, TREND_DEFAULTS)
    indicators = trend_indicators(df, TREND_DEFAULTS)
    assert entries.any()
    # Fast EMA above slow EMA, price above the slow EMA, ATR inside the band.
    selected = indicators.loc[entries]
    assert (selected["ema_fast"] > selected["ema_slow"]).all()
    assert (selected["close"] > selected["ema_slow"]).all()
    assert (selected["atr_pct"] >= TREND_DEFAULTS["atr_min_pct"]).all()
    assert (selected["atr_pct"] <= TREND_DEFAULTS["atr_max_pct"]).all()
    assert (selected["rsi"] < TREND_DEFAULTS["rsi_max"]).all()


def test_meanrev_entry_is_a_boolean_series_without_nan():
    df = candles(count=600)
    entries = meanrev_entry(df, MEANREV_DEFAULTS)
    assert entries.dtype == bool
    assert entries.index.equals(df.index)
