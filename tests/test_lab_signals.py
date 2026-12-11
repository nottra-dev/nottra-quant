"""Lab signals: expected signal on fake candles, filters held, no lookahead."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from nottra_quant.lab_config import lab_defaults, lab_grid, lab_names
from nottra_quant.lab_signals import (
    breakout_entry,
    breakout_exit,
    breakout_indicators,
    context_veto_series,
    lab_trend_entry,
    lab_trend_exit,
    meanrev_time_entry,
    meanrev_time_exit,
    momentum_series,
    resample_candles,
)

START = datetime(2024, 1, 1, tzinfo=UTC)


def candles(count: int = 900, seed: int = 7, uptrend: bool = False) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    drift = 0.0015 if uptrend else 0.0
    steps = rng.normal(drift, 0.008, count)
    price = 100.0 * np.exp(np.cumsum(steps))
    spread = price * (0.004 + rng.random(count) * 0.008)
    frames = pd.DataFrame(
        {
            "date": [START + timedelta(hours=i) for i in range(count)],
            "open": price * (1 + rng.normal(0, 0.001, count)),
            "high": price + spread,
            "low": price - spread,
            "close": price,
            "volume": 50 + rng.random(count) * 100,
        }
    )
    frames = frames.sort_values("date").reset_index(drop=True)
    return frames


TREND_CASES = [
    ("TrendH1", 600),
    ("TrendH4", 600),
    ("TrendD1", 400),
]

LOOKAHEAD_CASES = [
    (lab_trend_entry, "TrendH1"),
    (lab_trend_exit, "TrendH1"),
    (meanrev_time_entry, "MeanRevTime"),
    (meanrev_time_exit, "MeanRevTime"),
    (breakout_entry, "BreakoutVol"),
    (breakout_exit, "BreakoutVol"),
]


def test_every_declared_strategy_has_defaults_and_a_grid():
    names = lab_names()
    expected = {
        "TrendH1",
        "TrendH4",
        "TrendD1",
        "MeanRevTime",
        "BreakoutVol",
        "RelativeMomentum",
        "TrendContext",
        "BuyHoldRef",
    }
    assert expected.issubset(set(names))
    for name in names:
        assert lab_defaults(name) is not None
        assert len(lab_grid(name)) >= 1


@pytest.mark.parametrize(("name", "count"), TREND_CASES)
def test_trend_entry_fires_on_an_uptrend(name, count):
    params = lab_defaults(name)
    entries = lab_trend_entry(candles(count=count, uptrend=True), params)
    assert entries.dtype == bool
    assert entries.any()


@pytest.mark.parametrize(("function", "name"), LOOKAHEAD_CASES)
def test_truncated_future_does_not_change_lab_signals(function, name):
    params = lab_defaults(name)
    df = candles(count=900, seed=11)
    full = function(df, params)
    for cut in (500, 700, 850):
        part = function(df.iloc[:cut].reset_index(drop=True), params)
        assert full.iloc[:cut].reset_index(drop=True).equals(part)


@pytest.mark.parametrize(("function", "name"), LOOKAHEAD_CASES)
def test_changed_future_does_not_change_lab_signals(function, name):
    params = lab_defaults(name)
    df = candles(count=900, seed=11)
    full = function(df, params)
    for cut in (500, 700):
        perturbed = df.copy()
        perturbed.loc[cut:, ["open", "high", "low", "close"]] *= 4.0
        changed = function(perturbed, params)
        assert full.iloc[:cut].equals(changed.iloc[:cut])


def test_trend_entry_respects_the_adx_filter():
    params = dict(lab_defaults("TrendH1"))
    params["adx_min"] = 100000.0
    entries = lab_trend_entry(candles(count=600, uptrend=True), params)
    assert not entries.any()


def test_trend_entry_respects_the_rsi_cap():
    params = dict(lab_defaults("TrendH1"))
    params["rsi_max"] = 0.0
    entries = lab_trend_entry(candles(count=600, uptrend=True), params)
    assert not entries.any()


def test_meanrev_entry_needs_a_below_band_close():
    params = lab_defaults("MeanRevTime")
    df = candles(count=600, seed=5)
    entries = meanrev_time_entry(df, params)
    if entries.any():
        from nottra_quant.lab_signals import meanrev_time_indicators

        indicators = meanrev_time_indicators(df, params)
        assert (indicators.loc[entries, "close"] < indicators.loc[entries, "bb_lower"]).all()


def test_breakout_entry_needs_a_new_high_and_volatility_in_band():
    params = lab_defaults("BreakoutVol")
    df = candles(count=800, seed=9, uptrend=True)
    entries = breakout_entry(df, params)
    assert entries.any()
    indicators = breakout_indicators(df, params)
    selected = indicators.loc[entries]
    assert (selected["close"] > selected["prev_high"]).all()
    assert (selected["realised_vol_pct"] >= params["vol_min_pct"]).all()
    assert (selected["realised_vol_pct"] <= params["vol_max_pct"]).all()


def test_breakout_with_impossible_volatility_floor_never_fires():
    params = dict(lab_defaults("BreakoutVol"))
    params["vol_min_pct"] = 1000.0
    entries = breakout_entry(candles(count=600, uptrend=True), params)
    assert not entries.any()


def test_momentum_switches_only_past_the_gap():
    n = 400
    dates = [START + timedelta(hours=i) for i in range(n)]
    btc_close = 100.0 * (1.0015 ** np.arange(n))
    eth_close = 100.0 * (1.0005 ** np.arange(n))
    btc = pd.DataFrame(
        {
            "date": dates,
            "open": btc_close,
            "high": btc_close * 1.01,
            "low": btc_close * 0.99,
            "close": btc_close,
            "volume": 10.0,
        }
    )
    eth = pd.DataFrame(
        {
            "date": dates,
            "open": eth_close,
            "high": eth_close * 1.01,
            "low": eth_close * 0.99,
            "close": eth_close,
            "volume": 10.0,
        }
    )
    params = {"window_hours": 24, "switch_gap_pct": 2.0, "ema_trend": 168}
    picks = momentum_series(btc, eth, params)
    assert set(picks.unique()).issubset({"BTC/USDT", "ETH/USDT"})
    assert (picks.iloc[-1] == "BTC/USDT")


def test_context_veto_series_blocks_on_fear_and_crowded_funding():
    dates = pd.Series(
        [
            datetime(2024, 1, 1, 10, tzinfo=UTC),
            datetime(2024, 1, 2, 10, tzinfo=UTC),
            datetime(2024, 1, 3, 10, tzinfo=UTC),
            datetime(2024, 1, 4, 10, tzinfo=UTC),
        ]
    )
    fg = {"2024-01-01": 10, "2024-01-02": 50, "2024-01-03": None, "2024-01-04": 80}
    funding = {"2024-01-03T10": 0.01}
    params = {"fear_greed_min": 20, "funding_max": 0.001}
    veto = context_veto_series(dates, fg, funding, params)
    assert list(veto) == [True, False, True, False]


def test_resample_daily_keeps_every_day_once():
    df = candles(count=24 * 10, seed=3)
    daily = resample_candles(df, "1d")
    assert len(daily) == 10
    assert daily["date"].is_monotonic_increasing
    four = resample_candles(df, "4h")
    assert len(four) == 60
    one = resample_candles(df, "1h")
    assert len(one) == len(df)
