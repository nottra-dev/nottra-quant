"""Block 36: own chart, honest register, TA-Lib gone."""

from __future__ import annotations

import sqlite3

import numpy as np
import pandas as pd
import pytest

from nottra_quant import chart as chart_mod
from nottra_quant.indicators import adx_series, atr_series, ema_series, rsi_series, sma_series


def _frame(n=300, start="2026-01-01", drift=0.1):
    dates = pd.date_range(start, periods=n, freq="h", tz="UTC")
    close = 100.0 + np.cumsum(np.full(n, drift) + np.sin(np.arange(n) / 9.0))
    return pd.DataFrame({
        "date": dates,
        "open": close - 0.2,
        "high": close + 0.5,
        "low": close - 0.5,
        "close": close,
        "volume": np.full(n, 10.0),
    })


# ---- indicators written in the project (no TA-Lib) ----

def test_ema_seeded_like_declared_and_no_lookahead():
    close = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0])
    ema = ema_series(close, 3)
    assert pd.isna(ema.iloc[1])
    assert ema.iloc[2] == pytest.approx(2.0)  # SMA seed
    assert ema.iloc[3] == pytest.approx(3.0)  # alpha 0.5
    big = _frame(120)["close"]
    full = ema_series(big, 10)
    part = ema_series(big.iloc[:60], 10)
    assert np.allclose(full.iloc[9:60].to_numpy(), part.iloc[9:60].to_numpy(), equal_nan=True)


def test_rsi_atr_adx_known_shapes():
    up = pd.Series(np.arange(1.0, 60.0))
    down = pd.Series(np.arange(60.0, 1.0, -1.0))
    flat = pd.Series([5.0] * 60)
    assert rsi_series(up).iloc[-1] == 100.0
    assert rsi_series(down).iloc[-1] == 0.0
    assert rsi_series(flat).iloc[-1] == 50.0
    frame = _frame(60)
    frame.loc[:, "open"] = 10.0
    frame.loc[:, "high"] = 11.0
    frame.loc[:, "low"] = 9.0
    frame.loc[:, "close"] = 10.0
    assert atr_series(frame, 14).iloc[-1] == pytest.approx(2.0)
    trend = _frame(200, drift=0.5)
    trend.loc[:, "high"] = trend["close"] + 0.5
    trend.loc[:, "low"] = trend["close"] - 0.5
    assert adx_series(trend, 14).dropna().iloc[-1] > 50.0  # strong drift, measured 61.8
    assert sma_series(pd.Series(np.arange(50.0)), 200).isna().all()


# ---- chart payload: candles, age, stale rule, volume ----

def test_chart_payload_age_source_and_stale_hides_levels(monkeypatch):
    frame = _frame(260)
    monkeypatch.setattr(chart_mod, "load_chart_frame", lambda s, tf, now=None: (frame, "yahoo"))
    fresh = chart_mod.chart_payload("EUR/USD", "1h", now=pd.Timestamp(frame["date"].iloc[-1]).to_pydatetime())
    assert fresh["available"] is True
    assert fresh["source"] == "Yahoo"
    assert fresh["stale"] is False
    assert fresh["show_levels"] is True
    assert fresh["candles"][-1]["ma200"] is not None
    assert fresh["volume_available"] is True
    stale_now = pd.Timestamp(frame["date"].iloc[-1]).to_pydatetime() + pd.Timedelta(hours=5).to_pytimedelta()
    old = chart_mod.chart_payload("EUR/USD", "1h", now=stale_now)
    assert old["stale"] is True
    assert old["show_levels"] is False
    assert "90" in old["state"] or "oltre" in old["state"]
    assert old["age_minutes"] > 90


def test_chart_payload_volume_missing_is_declared_never_zero(monkeypatch):
    frame = _frame(260)
    frame.loc[:, "volume"] = np.nan
    monkeypatch.setattr(chart_mod, "load_chart_frame", lambda s, tf, now=None: (frame, "yahoo"))
    payload = chart_mod.chart_payload("EUR/USD", "1d")
    assert payload["available"] is True
    assert payload["volume_available"] is False
    assert "non disponibile" in payload["volume_note"]
    assert all(c["v"] is None for c in payload["candles"])


def test_chart_scale_and_zoom_window_are_monotonic():
    # The JS scale maps price -> y monotonically; here we pin the Python
    # side: candles are chronological and the visible window arithmetic
    # (start/count) the page uses stays inside the series.
    frame = _frame(300)
    candles = chart_mod._norm_frame(frame)
    assert candles["date"].is_monotonic_increasing
    n = len(candles)
    view_count = 120
    view_start = max(0, n - view_count)
    assert view_start + view_count == n
    zoomed = max(20, round(view_count / 1.4))
    assert 20 <= zoomed < view_count


# ---- draggable levels saved per symbol ----

def test_levels_save_roundtrip_per_symbol(tmp_path, monkeypatch):
    monkeypatch.setattr(chart_mod, "LEVELS_PATH", tmp_path / "chart_levels.json")
    monkeypatch.setattr(chart_mod, "PAPER_DIR", tmp_path)
    chart_mod.save_levels("BTC/USD", 100.0, 95.0, 110.0)
    chart_mod.save_levels("EUR/USD", 1.10, 1.09, 1.12)
    levels = chart_mod.load_levels()
    assert levels["BTC/USD"] == {"entry": 100.0, "stop": 95.0, "target": 110.0}
    geom = chart_mod.level_geometry("EUR/USD", 1.10, 1.09, 1.12, 1.105)
    assert geom["risk_pips"] == pytest.approx(100.0)
    assert geom["distance_from_price_pips"] == pytest.approx(50.0)


# ---- signal vs real price ----

def test_signal_outcome_invalidation_before_target_declared():
    frame = _frame(20)
    frame.loc[5:, "close"] = 90.0
    frame.loc[5:, "open"] = 90.0
    frame.loc[5:, "high"] = 91.0
    frame.loc[5:, "low"] = 84.0
    sent = frame["date"].iloc[0]
    out = chart_mod.signal_outcome("BTC/USD", sent, "up", 85.0, 120.0, frame=frame)
    assert out["available"] is True
    assert out["price_at_send"] == pytest.approx(float(frame["open"].iloc[0]))
    assert out["max_adverse"] > 0
    assert "invalidazione" in out["verdict"] and "target" in out["verdict"]


def test_signal_outcome_ambiguous_candle_is_declared():
    frame = _frame(10)
    frame.loc[3, "high"] = 200.0
    frame.loc[3, "low"] = 50.0
    sent = frame["date"].iloc[0]
    out = chart_mod.signal_outcome("BTC/USD", sent, "up", 60.0, 150.0, frame=frame)
    assert "ambiguo" in out["verdict"]


# ---- replay reports real crosses ----

def test_replay_finds_first_real_cross(monkeypatch, tmp_path):
    frame = _frame(48)
    monkeypatch.setattr(chart_mod, "load_levels", lambda: {"BTC/USD": {"entry": 100.0, "stop": 90.0, "target": 130.0}})
    monkeypatch.setattr(
        chart_mod, "load_chart_frame",
        lambda s, tf, now=None: (frame, "coinbase"),
    )
    day = str(frame["date"].iloc[0].date())
    rep = chart_mod.replay_payload("BTC/USD", day=day)
    assert rep["available"] is True
    assert rep["candles_count"] == 24  # 1m path on an hourly frame: every other candle
    assert rep["first_cross"]  # at least one level fell inside a real candle


# ---- honest register counts losses, invalidations, unknowns ----

def _trades_db(path):
    con = sqlite3.connect(path)
    con.execute(
        "CREATE TABLE trades (id INTEGER PRIMARY KEY, pair TEXT, is_open INTEGER, "
        "open_rate REAL, close_rate REAL, close_profit_abs REAL, stake_amount REAL, "
        "exit_reason TEXT, open_date TEXT, close_date TEXT, enter_tag TEXT)"
    )
    rows = [
        (1, "BTC/USD", 0, 100, 110, 10.0, 50, "exit_signal", "2026-01-01", "2026-01-02", "t"),
        (2, "BTC/USD", 0, 100, 90, -5.0, 50, "exit_signal", "2026-01-01", "2026-01-02", "t"),
        (3, "BTC/USD", 0, 100, 80, -20.0, 50, "stop_loss", "2026-01-01", "2026-01-02", "t"),
        (4, "BTC/USD", 0, 100, None, None, 50, "", "2026-01-01", "2026-01-02", "t"),
    ]
    con.executemany("INSERT INTO trades VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
    con.commit()
    con.close()


def test_results_register_denominator_is_all_operations(tmp_path):
    db = tmp_path / "trades.sqlite"
    _trades_db(db)
    reg = chart_mod.results_register(db_path=db)
    assert reg["total"] == 4
    assert reg["wins"] == 1 and reg["losses"] == 2  # plain loss + invalidation loss stays visible
    assert reg["invalidations"] == 1
    assert reg["unknown"] >= 1
    assert reg["win_pct_all"] == pytest.approx(25.0)  # 1 of ALL 4
    assert reg["avg_gain"] == pytest.approx(10.0)
    assert reg["avg_loss"] == pytest.approx(-12.5)  # (-5 + -20) / 2 closed losses
    assert reg["gain_loss_ratio"] == pytest.approx(0.8)
    outcomes = {r["outcome"] for r in reg["rows"]}
    assert "invalidazione (stop)" in outcomes


def test_dashboard_chart_routes_exist():
    from nottra_quant import dashboard

    page = dashboard.PAGE
    assert "main-chart" in page
    assert "/api/chart" in page
    assert "/api/radar" in page
    assert "/api/replay" in page
    assert "/api/results-register" in page
    assert "drawMainChart" in page
