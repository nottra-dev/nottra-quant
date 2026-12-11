"""Walk-forward fold rules."""

from datetime import UTC, datetime, timedelta

import pytest

from nottra_quant import walkforward
from nottra_quant.walkforward import Fold, make_folds, run_walkforward


def test_folds_are_consecutive_and_do_not_overlap():
    folds = make_folds(
        datetime(2023, 1, 1, tzinfo=UTC),
        datetime(2024, 1, 1, tzinfo=UTC),
        train_days=90,
        test_days=30,
        count=3,
    )
    assert len(folds) == 3
    for previous, current in zip(folds, folds[1:], strict=False):
        assert previous.test_end == current.test_start
    for fold in folds:
        assert fold.train_end == fold.test_start
        assert fold.train_start < fold.train_end
        assert fold.test_start < fold.test_end


def test_parameters_come_from_the_training_window_only():
    folds = make_folds(
        datetime(2023, 1, 1, tzinfo=UTC),
        datetime(2023, 6, 1, tzinfo=UTC),
        train_days=60,
        test_days=30,
        count=2,
    )
    for fold in folds:
        train_end = datetime.fromisoformat(fold.train_end)
        test_start = datetime.fromisoformat(fold.test_start)
        assert train_end == test_start


def test_not_enough_history_raises():
    with pytest.raises(ValueError, match="not enough history"):
        make_folds(
            datetime(2024, 1, 1, tzinfo=UTC),
            datetime(2024, 2, 1, tzinfo=UTC),
            train_days=90,
            test_days=30,
            count=4,
        )


def _fake_stats(timerange: str) -> dict:
    """Two winning trades inside the requested window, in Freqtrade shape."""
    start_text, _end_text = timerange.split("-")
    start = datetime.strptime(start_text, "%Y%m%d").replace(tzinfo=UTC) + timedelta(days=5)
    trades = []
    for index in range(2):
        open_date = start + timedelta(days=index)
        trades.append(
            {
                "pair": "BTC/USDT",
                "open_date": open_date.isoformat(),
                "close_date": (open_date + timedelta(hours=6)).isoformat(),
                "open_rate": 100.0,
                "close_rate": 101.0,
                "amount": 1.0,
                "stake_amount": 100.0,
                "fee_open": 0.0015,
                "fee_close": 0.0015,
                "profit_abs": 5.0,
                "profit_ratio": 0.05,
                "exit_reason": "roi",
                "enter_tag": "test",
                "leverage": 1.0,
            }
        )
    return {"trades": trades, "starting_balance": 1000.0}


def test_run_walkforward_selects_on_train_and_reports_test(monkeypatch):
    calls = []

    def fake_backtest(strategy, params, timerange, start_balance, name, freqai=False):
        calls.append(
            (strategy, tuple(sorted(params.items())), timerange, start_balance, name, freqai)
        )
        return _fake_stats(timerange)

    monkeypatch.setattr(walkforward, "_run_backtest", fake_backtest)
    result = run_walkforward(
        datetime(2023, 1, 1, tzinfo=UTC),
        datetime(2023, 2, 25, tzinfo=UTC),
        train_days=40,
        test_days=15,
        count=1,
    )
    assert set(result["strategies"]) == {"TrendVol", "MeanRevRegime", "BuyHold"}
    for strategy, data in result["strategies"].items():
        assert len(data["folds"]) == 1
        fold = data["folds"][0]
        assert fold["selected_params"] in walkforward.GRIDS[strategy]
        assert len(fold["test_trades"]) == 2
        assert data["aggregate"]["trades"] == 2
        assert data["aggregate"]["total_return_pct"] > 0
        assert data["final_balance"] > 1000.0
    assert len(result["buy_hold_by_fold"]) == 1
    # Training runs use the full grid; the test run uses the selected parameters only.
    train_calls = [c for c in calls if c[4].endswith("_train")]
    test_calls = [c for c in calls if c[4].endswith("_test")]
    assert len(train_calls) == len(walkforward.GRIDS["TrendVol"]) + len(
        walkforward.GRIDS["MeanRevRegime"]
    ) + 1
    assert len(test_calls) == 3
    # No strategy of the main study asks for the local model.
    assert all(call[5] is False for call in calls)


def test_timerange_format():
    fold = Fold(
        index=0,
        train_start="2023-01-01T00:00:00+00:00",
        train_end="2023-03-01T00:00:00+00:00",
        test_start="2023-03-01T00:00:00+00:00",
        test_end="2023-04-01T00:00:00+00:00",
    )
    assert fold.train_range == "20230101-20230301"
    assert fold.test_range == "20230301-20230401"


def test_freqai_strategy_asks_for_the_local_model(monkeypatch):
    seen = {}

    def fake_backtest(strategy, params, timerange, start_balance, name, freqai=False):
        seen[name] = freqai
        return _fake_stats(timerange)

    monkeypatch.setattr(walkforward, "_run_backtest", fake_backtest)
    run_walkforward(
        datetime(2023, 1, 1, tzinfo=UTC),
        datetime(2023, 2, 25, tzinfo=UTC),
        train_days=40,
        test_days=15,
        count=1,
        strategies=["TrendFreqAI"],
    )
    assert seen == {"TrendFreqAI_f0_train": True, "TrendFreqAI_f0_test": True}
