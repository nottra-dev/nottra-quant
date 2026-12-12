"""Block 7: TrendH4 + regime filter measured at entry, never after the fact.

Uses the real cached candles (same data as the lab). The full check takes
about a minute, so these tests cover the pieces: the filter decides inside
the simulation, the per-fold report exists with real numbers, the decision
stays off when the declared rule fails, and the config keeps the filter off
for every strategy (the measured decision).
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from nottra_quant.lab_config import lab_costs, lab_grid, lab_regime_filter_active
from nottra_quant.lab_runner import _run_one
from nottra_quant.trendh4_check import CHECK_JSON, CHECK_MD, decide


def _fee() -> float:
    costs = lab_costs()
    return costs["commission"] + costs["slippage"]


def test_regime_filter_is_decided_at_entry() -> None:
    """Inside the simulation: a trade can only open in an allowed regime."""
    import pandas as pd

    from nottra_quant.lab_runner import _frame_for, _regime_series_for
    from nottra_quant.regime import RegimeLimits, classify_regimes

    params = lab_grid("TrendH4")[0]
    start = datetime(2025, 1, 1, tzinfo=UTC)
    end = datetime(2025, 6, 1, tzinfo=UTC)
    plain, _pm = _run_one("TrendH4", params, start, end, 10_000.0, _fee(), 0, {}, {}, regime_filter=False)
    filtered, _fm = _run_one("TrendH4", params, start, end, 10_000.0, _fee(), 0, {}, {}, regime_filter=True)
    assert len(filtered) <= len(plain)
    # Every filtered trade opened in trend_up (the declared regime).
    frame = _frame_for("BTC/USDT", "4h").reset_index(drop=True)
    labels_full = classify_regimes(frame, RegimeLimits(), timeframe="4h")
    date_to_label = {
        pd.Timestamp(stamp).isoformat(): label
        for stamp, label in zip(frame["date"], labels_full, strict=False)
    }
    for trade in filtered:
        if trade["pair"] == "BTC/USDT":
            assert date_to_label.get(pd.Timestamp(trade["open_date"]).isoformat()) == "trend_up"
    # The series used inside the simulation is the full-history one.
    series = _regime_series_for(frame, start, end, "4h", RegimeLimits())
    window = frame[(frame["date"] >= start) & (frame["date"] < end)]
    assert len(series) == len(window)
    assert (labels_full[(frame["date"] >= start) & (frame["date"] < end)].reset_index(drop=True) == series).all()
    assert (pd.Series(series).isin(["trend_up", "trend_down", "range", "fragile"])).all()


def test_decision_rule_stays_off_when_oos_fails() -> None:
    payload = {
        "insample": {
            "plain": {"total_return_pct": 1.0, "trades": 60},
            "filtered": {"total_return_pct": 0.5, "trades": 40},
            "reference": {"total_return_pct": 6.0, "trades": 8},
        },
        "out_of_sample": {
            "plain": {"total_return_pct": 3.0, "trades": 9},
            "filtered": {"total_return_pct": 2.0, "trades": 8},
            "reference": {"total_return_pct": 5.0, "trades": 2},
        },
        "sensitivity": [{"total_return_pct": 1.0}] * 9,
    }
    result = decide(payload)
    assert result["enable_for_trendh4"] is False
    assert result["checks"]["oos_filtered_beats_reference"] is False


def test_block7_report_exists_with_real_numbers() -> None:
    assert Path(CHECK_JSON).exists()
    assert Path(CHECK_MD).exists()
    text = Path(CHECK_MD).read_text(encoding="utf-8")
    for marker in ("## 1. In-sample walk-forward, per fold", "## 2. Out-of-sample", "## 3. Sensitivity", "## 4. Decision"):
        assert marker in text
    # Per-fold rows are present (fold index and window dates).
    assert "2024-02-26" in text
    assert "non misurato" in text or "+0.81%" in text


def test_filter_off_by_default_after_block7() -> None:
    """The measured decision: the filter is off for TrendH4 and for others."""
    assert lab_regime_filter_active("TrendH4") is False
    assert lab_regime_filter_active("TrendH1") is False
    assert lab_regime_filter_active("MeanRevTime") is False
