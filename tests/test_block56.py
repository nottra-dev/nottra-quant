"""Block 56: stop and target per signal (hand-built cases)."""
from __future__ import annotations

import math

import pandas as pd

from nottra_quant.signal_stop_target import (
    MISSING_ATR_ZERO,
    MISSING_FRAME,
    MISSING_SIGNAL,
    MISSING_WINDOW,
    compute_stop_target,
    load_config,
)


def _frame(n: int, base: float = 100.0, step: float = 0.5) -> pd.DataFrame:
    idx = pd.date_range("2026-01-01", periods=n, freq="1h")
    close = [base + i * step for i in range(n)]
    frame = pd.DataFrame(
        {
            "high": [c + 1.0 for c in close],
            "low": [c - 1.0 for c in close],
            "close": close,
        },
        index=idx,
    )
    return frame


def test_long_with_atr_has_stop_tp1_tp2_and_distances():
    signal = {"symbol": "BTC", "direction": "long", "entry_price": 100.0, "validity_hours": 24.0}
    frame = _frame(20)
    out = compute_stop_target(signal, frame)
    assert out["missing_reason"] is None
    assert out["stop_price"] is not None
    assert out["tp1_price"] is not None
    assert out["tp2_price"] is not None
    entry = out["entry_price"]
    stop = out["stop_price"]
    tp1 = out["tp1_price"]
    tp2 = out["tp2_price"]
    assert stop < entry  # long: stop below entry
    assert tp1 > entry
    assert tp2 > tp1
    risk = abs(entry - stop)
    assert math.isclose(out["risk"], risk, rel_tol=1e-9)
    assert math.isclose(tp1 - entry, risk, rel_tol=1e-9)
    assert math.isclose(tp2 - entry, 2.0 * risk, rel_tol=1e-9)
    assert set(out["distances"]) == {"stop", "tp1", "tp2"}
    assert out["distances"]["stop"]["abs"] == round(abs(entry - stop), 6)
    assert out["distances"]["tp1"]["abs"] == round(tp1 - entry, 6)
    assert out["distances"]["tp2"]["abs"] == round(tp2 - entry, 6)


def test_short_with_structure_uses_max_high():
    signal = {"symbol": "BTC", "direction": "short", "entry_price": 100.0, "validity_hours": 24.0}
    frame = _frame(20)
    cfg = {"stop_rule": "structure", "structure_window": 3}
    out = compute_stop_target(signal, frame, cfg)
    assert out["missing_reason"] is None
    assert out["stop_price"] > out["entry_price"]  # short: stop above entry
    assert out["tp1_price"] < out["entry_price"]
    assert out["tp2_price"] < out["tp1_price"]


def test_long_with_structure_uses_min_low():
    signal = {"symbol": "BTC", "direction": "long", "entry_price": 100.0, "validity_hours": 24.0}
    frame = _frame(20)
    cfg = {"stop_rule": "structure", "structure_window": 3}
    out = compute_stop_target(signal, frame, cfg)
    expected = float(frame["low"].iloc[-3:].min())
    assert math.isclose(out["stop_price"], expected, rel_tol=1e-9)


def test_short_with_atr_is_above_entry():
    signal = {"symbol": "BTC", "direction": "short", "entry_price": 100.0, "validity_hours": 24.0}
    frame = _frame(20)
    out = compute_stop_target(signal, frame)
    assert out["missing_reason"] is None
    assert out["stop_price"] > out["entry_price"]
    assert out["tp1_price"] < out["entry_price"]
    assert out["tp2_price"] < out["tp1_price"]


def test_short_with_structure_uses_max_high_value():
    signal = {"symbol": "BTC", "direction": "short", "entry_price": 100.0, "validity_hours": 24.0}
    frame = _frame(20)
    cfg = {"stop_rule": "structure", "structure_window": 3}
    out = compute_stop_target(signal, frame, cfg)
    expected = float(frame["high"].iloc[-3:].max())
    assert math.isclose(out["stop_price"], expected, rel_tol=1e-9)


def test_frame_too_short_reports_missing_window():
    signal = {"symbol": "BTC", "direction": "long", "entry_price": 100.0, "validity_hours": 24.0}
    frame = _frame(5)
    out = compute_stop_target(signal, frame)
    assert out["missing_reason"] == MISSING_WINDOW
    assert out["stop_price"] is None


def test_zero_atr_reports_missing_atr_zero():
    import pandas as pd

    idx = pd.date_range("2026-01-01", periods=20, freq="1h")
    frame = pd.DataFrame({"high": [100.0] * 20, "low": [100.0] * 20, "close": [100.0] * 20}, index=idx)
    signal = {"symbol": "BTC", "direction": "long", "entry_price": 100.0, "validity_hours": 24.0}
    out = compute_stop_target(signal, frame)
    assert out["missing_reason"] == MISSING_ATR_ZERO
    assert out["stop_price"] is None


def test_invalid_signal_reports_missing_signal():
    out = compute_stop_target({"symbol": "BTC", "direction": "up", "entry_price": 1.0, "validity_hours": 1.0}, _frame(20))
    assert out["missing_reason"] == MISSING_SIGNAL


def test_empty_frame_reports_missing_frame():
    signal = {"symbol": "BTC", "direction": "long", "entry_price": 100.0, "validity_hours": 24.0}
    out = compute_stop_target(signal, None)
    assert out["missing_reason"] == MISSING_FRAME


def test_tick_size_rounds_prices():
    signal = {"symbol": "BTC", "direction": "long", "entry_price": 100.0, "validity_hours": 24.0}
    frame = _frame(20)
    cfg = {"tick_size": 0.01}
    out = compute_stop_target(signal, frame, cfg)
    for key in ("stop_price", "tp1_price", "tp2_price"):
        value = out[key]
        assert value is not None
        assert abs(value / 0.01 - round(value / 0.01)) < 1e-6


def test_load_config_merges_defaults():
    cfg = load_config({"atr_multiplier": 2.0})
    assert cfg["atr_multiplier"] == 2.0
    assert cfg["stop_rule"] == "atr"
    assert cfg["tp_ratios"] == (1.0, 2.0)


def test_render_signal_table_shows_values_and_filters():
    from nottra_quant.signal_table import render_signal_table

    sigs = [
        {
            "symbol": "BTC", "direction": "long", "status": "aperto",
            "entry_price": 100.0, "stop_price": 95.0, "tp1_price": 105.0,
            "tp2_price": 110.0,
        },
        {
            "symbol": "ETH", "direction": "short", "status": "chiuso",
            "entry_price": 50.0, "stop_price": None, "tp1_price": None,
            "tp2_price": None, "exit_price": 48.0, "result_R": -0.04,
            "result_eur": -10.0, "reason": "target",
        },
    ]
    html = render_signal_table(sigs)
    assert "BTC" in html and "ETH" in html
    assert "non misurato" in html
    assert 'data-sym="BTC"' in html and 'data-status="aperto"' in html
    assert 'data-sym="ETH"' in html and 'data-status="chiuso"' in html
    assert "target" in html


def test_render_signal_table_empty():
    from nottra_quant.signal_table import render_signal_table

    html = render_signal_table([])
    assert "nessun segnale" in html
    assert "non misurato" in html
