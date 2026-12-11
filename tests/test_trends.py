"""Trends from downloaded candles: variations, MA distance, volatility, regime changes."""

from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest

from nottra_quant import trends
from nottra_quant.data import normalize_candles

START = datetime(2026, 1, 1, tzinfo=UTC)


def make_frame(hours: int, start_price: float = 100.0, step_pct: float = 0.001) -> pd.DataFrame:
    rows = []
    price = start_price
    wiggle = [0.0, 0.002, -0.0015, 0.001]
    for index in range(hours):
        rows.append(
            {
                "date": START + timedelta(hours=index),
                "open": price,
                "high": price * 1.002,
                "low": price * 0.998,
                "close": price * (1.0 + wiggle[index % len(wiggle)]),
                "volume": 10.0,
            }
        )
        price *= 1.0 + step_pct
    return normalize_candles(pd.DataFrame(rows))


def write_cache(tmp_path, pair: str, frame: pd.DataFrame) -> None:
    tmp_path.mkdir(parents=True, exist_ok=True)
    frame.to_feather(tmp_path / f"{pair.replace('/', '_')}-1h.feather", compression="lz4")


def test_variation_uses_the_candle_at_the_window_start():
    frame = make_frame(50)
    value = trends.pct_change(frame, 24)
    assert value["available"] is True
    expected = (frame["close"].iloc[-1] / frame["close"].iloc[-25] - 1.0) * 100.0
    assert value["pct"] == pytest.approx(expected, rel=1e-6)


def test_distance_to_moving_averages():
    frame = make_frame(60)
    ma20 = trends.distance_to_ma(frame, 20)
    ma50 = trends.distance_to_ma(frame, 50)
    assert ma20["available"] is True and ma50["available"] is True
    assert ma20["pct"] > 0  # rising series: last close above its mean
    assert trends.distance_to_ma(frame, 500)["available"] is False


def test_realised_volatility_from_returns():
    frame = make_frame(48)
    result = trends.realized_volatility_24h(frame, "1h")
    assert result["available"] is True
    assert result["pct"] > 0


def test_relative_strength_btc_against_eth():
    btc = make_frame(48, 100.0, 0.002)
    eth = make_frame(48, 100.0, 0.0)
    value, reason = trends.relative_strength_value(btc, eth, 24)
    assert value is not None, reason
    assert value["spread_pct"] == pytest.approx(value["base_pct"], rel=1e-3)
    assert value["other_pct"] == pytest.approx(0.0, abs=1e-6)


def test_regime_changes_are_counted_with_the_list():
    frame = make_frame(200)
    result = trends.regime_changes_24h(frame)
    assert result["available"] is True
    assert result["count"] == len(result["changes"])
    for change in result["changes"]:
        assert change["from"] != change["to"]


def test_gaps_make_the_variation_non_disponibile():
    frame = make_frame(50)
    frame = pd.concat([frame.iloc[:10], frame.iloc[30:]], ignore_index=True)
    # Last candle is hour 49; hour 49 minus 25h = hour 24, inside the hole
    # (hours 10..29 are missing), so there is no honest base candle.
    value = trends.pct_change(frame, 25)
    assert value["available"] is False
    assert "gap" in value["reason"]


def test_trend_report_without_cache_says_non_disponibile(tmp_path):
    payload = trends.trend_report(data_dir=tmp_path)
    assert payload["available"] is False
    assert "no cached candles" in payload["reason"]


def test_trend_report_with_real_files(tmp_path):
    write_cache(tmp_path, "BTC/USDT", make_frame(200))
    write_cache(tmp_path, "ETH/USDT", make_frame(200, 50.0, 0.0005))
    payload = trends.trend_report(data_dir=tmp_path)
    assert payload["available"] is True
    assert payload["variations_pct"]["24h"]["available"] is True
    assert payload["variations_pct"]["7d"]["available"] is True  # 200 hours back
    assert payload["relative_strength"]["available"] is True
    assert payload["regime_changes_24h"]["available"] is True
    assert payload["as_of"]


def test_count_regime_changes_on_a_crafted_series():
    dates = pd.date_range("2026-01-01", periods=5, freq="h", tz="UTC")
    labels = pd.Series(["calm", "calm", "unstable", "unstable", "calm"])
    result = trends.count_regime_changes(labels, dates, hours=24)
    assert result["count"] == 2
    assert result["changes"][0]["from"] == "calmo"
    assert result["changes"][0]["to"] == "instabile"
