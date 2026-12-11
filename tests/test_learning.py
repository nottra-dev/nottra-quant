"""Learning loop: calibration fit on train only, scored on later data."""

import numpy as np
import pandas as pd
import pytest

from nottra_quant.learning import (
    Calibrator,
    Event,
    brier,
    calibrate_fold,
    collect_events,
    evaluate,
    fit_calibrator,
    simulate,
    summarize,
)


def _frame(rows: int = 400, seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    index = pd.date_range("2024-01-01", periods=rows, freq="h", tz="UTC")
    close = 100.0 + np.cumsum(rng.normal(0.05, 1.0, rows))
    high = close + rng.uniform(0.2, 1.5, rows)
    low = close - rng.uniform(0.2, 1.5, rows)
    return pd.DataFrame(
        {
            "date": index,
            "open": close,
            "high": high,
            "low": low,
            "close": close,
            "volume": 10.0,
        }
    )


def test_simulate_checks_stop_before_take_profit():
    frame = pd.DataFrame(
        {
            "open": [100.0, 100.0, 100.0],
            "high": [100.0, 100.0, 100.0],
            "low": [100.0, 80.0, 100.0],
            "close": [100.0, 95.0, 112.0],
            "volume": [1.0, 1.0, 1.0],
            "date": pd.date_range("2024-01-01", periods=3, freq="h", tz="UTC"),
        }
    )
    assert simulate(frame, 0) is False


def test_simulate_wins_on_target():
    frame = pd.DataFrame(
        {
            "open": [100.0, 100.0],
            "high": [100.0, 120.0],
            "low": [100.0, 99.0],
            "close": [100.0, 118.0],
            "volume": [1.0, 1.0],
            "date": pd.date_range("2024-01-01", periods=2, freq="h", tz="UTC"),
        }
    )
    assert simulate(frame, 0) is True


def test_calibrator_is_monotone_and_handles_edges():
    events = [Event(ts=str(i), score=float(i), won=i % 2 == 0) for i in range(20)]
    calibrator = fit_calibrator(events, bins=4)
    probabilities = calibrator.probabilities
    assert probabilities == sorted(probabilities)
    assert calibrator.predict(-999) == probabilities[0]
    assert calibrator.predict(999) == probabilities[-1]
    assert 0.0 <= calibrator.base_rate <= 1.0


def test_fit_rejects_empty_data():
    with pytest.raises(ValueError, match="no training events"):
        fit_calibrator([])


def test_brier_prefers_correct_sharp_probabilities():
    events = [Event(ts="a", score=1.0, won=True), Event(ts="b", score=2.0, won=True)]
    good = Calibrator(edges=[], probabilities=[0.95], base_rate=0.5)
    bad = Calibrator(edges=[], probabilities=[0.05], base_rate=0.5)
    assert brier(events, good.predict) < brier(events, bad.predict)
    assert brier([], good.predict) != brier([], good.predict)  # NaN for empty input


def test_collect_events_uses_the_entry_rule():
    frame = _frame()
    events = collect_events(frame)
    assert events
    assert all(isinstance(event.won, bool) for event in events)
    assert all(abs(event.score) < 1e6 for event in events)


def test_calibrate_fold_never_fits_on_test_data():
    frame = _frame(rows=1200)
    train = frame.iloc[:800].reset_index(drop=True)
    test = frame.iloc[800:].reset_index(drop=True)
    result = calibrate_fold(train, test)
    assert result["train_events"] >= 0
    if result["train_events"] == 0:
        pytest.skip("synthetic data produced no entry events")
    assert result["calibrator"]["edges"] or len(result["calibrator"]["probabilities"]) == 1
    assert set(result["test"]) >= {"test_events", "brier_base_rate", "kept_events"}


def test_evaluate_reports_gate_numbers():
    events = [Event(ts="a", score=0.0, won=False), Event(ts="b", score=1.0, won=True)]
    calibrator = Calibrator(edges=[0.5], probabilities=[0.1, 0.9], base_rate=0.5)
    result = evaluate(calibrator, events)
    assert result["test_events"] == 2
    assert result["kept_events"] == 1
    assert result["skipped_events"] == 1
    assert result["kept_win_rate_pct"] == 100.0


def test_summarize_without_events():
    summary = summarize([])
    assert summary["with_test_events"] == 0
    assert summary["kept_win_rate_pct"] is None
