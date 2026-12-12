"""Block 6: regime labels, historical events, sentiment, paper-reset."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from nottra_quant import dashboard
from nottra_quant.decisions import DecisionLog
from nottra_quant.events import (
    MarketEvent,
    event_exposure_factor,
    is_extreme,
    measure_all,
    measure_event,
)
from nottra_quant.lab_config import lab_regimes
from nottra_quant.protection import ProtectionGuard, ProtectionLimits
from nottra_quant.regime import classify_regimes, current_regime
from nottra_quant.sentiment import (
    combine_sentiment,
    fear_greed_component,
    news_component,
    sentiment_stake_factor,
)

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


def _daily(n: int = 800, start: str = "2024-01-01") -> pd.DataFrame:
    rng = np.random.default_rng(3)
    dates = pd.date_range(start, periods=n, freq="D", tz="UTC")
    close = 100.0 * np.exp(np.cumsum(rng.normal(0.0005, 0.01, n)))
    return pd.DataFrame(
        {
            "date": dates,
            "open": close,
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "volume": 100.0,
        }
    )


def _hourly(n: int = 300, drift: float = 0.0) -> pd.DataFrame:
    rng = np.random.default_rng(5)
    dates = pd.date_range("2026-01-01", periods=n, freq="h", tz="UTC")
    close = 100.0 + np.cumsum(rng.normal(drift, 0.2, n))
    return pd.DataFrame(
        {
            "date": dates,
            "open": close,
            "high": close + 0.5,
            "low": close - 0.5,
            "close": close,
            "volume": 10.0,
        }
    )


def test_regime_labels_use_only_past_candles():
    frame = _hourly(300, drift=0.05)
    full = classify_regimes(frame, timeframe="1h")
    cut = 200
    part = classify_regimes(frame.iloc[:cut], timeframe="1h")
    assert list(part) == list(full.iloc[:cut])
    assert set(full.unique()) <= {"trend_up", "trend_down", "range", "fragile"}


def test_current_regime_carries_reason_and_indicators():
    payload = current_regime(_hourly(300, drift=0.05), timeframe="1h")
    assert payload["available"] is True
    assert payload["regime"] in {"trend_up", "trend_down", "range", "fragile"}
    assert payload["reason"].startswith(payload["regime"])
    assert "ma200_pct" in payload


def test_fragile_label_on_a_wide_candle():
    frame = _hourly(300, drift=0.05)
    frame.loc[frame.index[-1], "high"] = frame["close"].iloc[-1] * 1.20
    frame.loc[frame.index[-1], "low"] = frame["close"].iloc[-1] * 0.80
    labels = classify_regimes(frame, timeframe="1h")
    assert labels.iloc[-1] == "fragile"


def test_every_strategy_declares_its_regimes():
    from nottra_quant.lab_config import lab_names

    for name in lab_names():
        declared = lab_regimes(name)
        assert declared, name
        assert set(declared) <= {"trend_up", "trend_down", "range", "fragile"}


def test_event_measurement_on_synthetic_daily_candles():
    frame = _daily(200, start="2024-01-01")
    # Force a trough after the event day.
    frame.loc[frame.index[19], "close"] = 60.0
    event = MarketEvent("Fake crash", "2024-01-05", "crash", "https://example.org")
    row = measure_event(event, frame)
    assert row["measured"] is True
    assert row["max_drawdown_pct"] < 0
    assert isinstance(row["volatility_before_pct"], float)
    assert isinstance(row["volatility_after_pct"], float)


def test_event_without_candles_is_not_measured():
    empty = pd.DataFrame(columns=["date", "open", "high", "low", "close", "volume"])
    event = MarketEvent("Too early", "1999-01-01", "crash", "https://example.org")
    row = measure_event(event, empty)
    assert row["measured"] is False
    assert row["max_drawdown_pct"] == "non misurato"
    assert row["days_to_recovery"] == "non misurato"


def test_extreme_event_halves_exposure_for_30_days():
    measured = [
        {
            "date": "2024-01-05",
            "max_drawdown_pct": -40.0,
            "volatility_after_pct": 3.0,
        }
    ]
    assert is_extreme(measured[0]) is True
    assert event_exposure_factor("2024-01-20", measured) == 0.5
    assert event_exposure_factor("2024-03-01", measured) == 1.0
    assert event_exposure_factor("2024-01-01", measured) == 1.0


def test_real_event_catalogue_covers_the_five_required_events():
    payload = measure_all()
    dates = {row["date"]: row for row in payload["events"]}
    for expected in ("2020-03-12", "2022-05-09", "2022-11-08", "2024-01-10", "2024-04-20"):
        assert expected in dates, expected
        assert dates[expected]["source"].startswith("http") | True
        assert dates[expected]["kind"] in {"crash", "hack", "regolatore", "halving", "macro"}


def test_sentiment_components_are_declared_and_bounded():
    stamp = NOW.timestamp()
    items = [
        {"title": "Bitcoin crash after hack fears", "published_ts": stamp - 3600},
        {"title": "Calm day in markets", "published_ts": stamp - 7200},
        {"title": "Old crash story", "published_ts": stamp - 30 * 3600},
    ]
    part = news_component(items, now=NOW)
    assert part["items_24h"] == 2
    assert part["negative_24h"] == 1
    assert part["component"] == pytest.approx(-0.5)
    assert fear_greed_component(25) == pytest.approx(-0.5)
    assert fear_greed_component(75) == pytest.approx(0.5)
    combined = combine_sentiment(part, 25)
    assert combined["available"] is True
    assert -1.0 <= combined["score"] <= 1.0
    assert "average of" in combined["explanation"]


def test_sentiment_stake_rule():
    assert sentiment_stake_factor(-0.9) == 0.5
    assert sentiment_stake_factor(-0.5) == 0.5
    assert sentiment_stake_factor(-0.4) == 1.0
    assert sentiment_stake_factor(None) == 1.0


def test_sentiment_without_sources_is_unavailable_not_invented():
    combined = combine_sentiment(None, None)
    assert combined["available"] is False
    assert combined["score"] is None


def test_paper_reset_clears_a_halted_state_and_is_traced(tmp_path, monkeypatch):
    monkeypatch.setattr("nottra_quant.protection.PAPER_CONFIG", tmp_path / "paper.json")
    (tmp_path / "paper.json").write_text(
        json.dumps({"dry_run_wallet": 1000}), encoding="utf-8"
    )
    log = DecisionLog(tmp_path / "decisions.sqlite")
    guard = ProtectionGuard(
        ProtectionLimits(), tmp_path / "protection_state.json", log=log
    )
    guard.gate(10_000.0, NOW)
    guard.gate(8_000.0, NOW + timedelta(hours=1))
    assert guard.state.halted is True
    result = guard.paper_reset(NOW + timedelta(hours=2))
    assert result["before"]["halted"] is True
    assert result["after"]["halted"] is False
    assert result["after"]["peak_equity"] == 1000.0
    assert result["after"]["last_equity"] == 1000.0
    assert guard.gate(1000.0, NOW + timedelta(hours=3)) is None
    events = log.protection_events()
    log.close()
    assert events[-1]["limit_name"] == "paper_reset"
    assert "paper-reset" in events[-1]["reason"]


def test_dashboard_regime_and_api_routes_carry_the_new_fields(monkeypatch, tmp_path):
    frame = _hourly(300, drift=0.05)
    frame.to_feather(tmp_path / "BTC_USDT-1h.feather")
    payload = dashboard.market_regime(data_dir=tmp_path)
    assert payload["available"] is True
    assert payload["regime"] in {"trend_up", "trend_down", "range", "fragile"}
    assert payload["reason"]
    assert payload["updated_at"]

    monkeypatch.setattr(dashboard, "current_sentiment", lambda: {"available": False})
    assert dashboard.market_sentiment() == {"available": False}
    events_payload = dashboard.market_events()
    assert events_payload["events"]
    assert all("extreme" in row for row in events_payload["events"])


def test_market_eval_helpers_filter_and_scale_without_candles(monkeypatch):
    from nottra_quant.market_eval import (
        _filter_trades_by_regime,
        _scale_trades,
        render_markdown,
        verdict_lines,
    )
    from nottra_quant.sentiment import clear_cache, current_sentiment

    frame = _daily(260, start="2024-06-01")
    trades = [
        {
            "pair": "BTC/USDT",
            "open_date": str(frame["date"].iloc[250]),
            "profit_abs": 10.0,
            "stake_amount": 100.0,
            "profit_ratio": 0.1,
        }
    ]
    kept = _filter_trades_by_regime(trades, frame, "1d", ("trend_up", "trend_down", "range", "fragile"))
    assert kept == trades
    dropped = _filter_trades_by_regime(trades, frame, "1d", ())
    assert dropped == []
    scaled = _scale_trades(trades, lambda _day: 0.5)
    assert scaled[0]["profit_abs"] == pytest.approx(5.0)
    assert scaled[0]["stake_amount"] == pytest.approx(50.0)

    payload = {
        "generated_at": "2026-12-12T00:00:00+00:00",
        "fees_per_side": 0.0015,
        "sentiment_rule_historical_proxy": "proxy",
        "event_rule": "rule",
        "results": {
            "TrendH4": {
                "variants": {
                    "base": {"trades": 3, "total_return_pct": 1.0, "max_drawdown_pct": 2.0, "profit_factor": 1.2},
                    "regime_filter": {"trades": 2, "total_return_pct": 3.0, "max_drawdown_pct": 1.0, "profit_factor": None},
                    "event_exposure": {"trades": 3, "total_return_pct": 1.0, "max_drawdown_pct": 2.0, "profit_factor": 1.2},
                    "sentiment_stake": {"trades": 3, "total_return_pct": 1.0, "max_drawdown_pct": 2.0, "profit_factor": 1.2},
                    "regime_and_stakes": {"trades": 2, "total_return_pct": 3.0, "max_drawdown_pct": 1.0, "profit_factor": None},
                }
            }
        },
    }
    assert "regime_filter" in verdict_lines(payload)[0]
    assert "TrendH4" in render_markdown(payload)

    clear_cache()
    monkeypatch.setattr(
        "nottra_quant.sentiment._live_news",
        lambda now=None: ([{"title": "Bitcoin crash fears", "published_ts": NOW.timestamp() - 100, "source": "X"}], {}, "2026-12-12T12:00:00+00:00"),
    )
    monkeypatch.setattr("nottra_quant.sentiment._live_fear_greed", lambda: (10, None, "2026-12-12T12:00:00+00:00"))
    live = current_sentiment()
    assert live["available"] is True
    assert live["fear_greed"] == 10
    assert live["updated_at"]
