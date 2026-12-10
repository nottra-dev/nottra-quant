"""Metrics tests with values computed by hand."""

from datetime import UTC, datetime, timedelta

import pytest

from nottra_quant.metrics import (
    Trade,
    compute_metrics,
    daily_returns,
    max_drawdown,
    sharpe_ratio,
    sortino_ratio,
)

START = datetime(2024, 1, 1, tzinfo=UTC)


def trade(day: int, profit: float, duration_hours: int = 12, start_balance: float = 1000.0) -> Trade:
    open_date = START + timedelta(days=day - 1)
    return Trade(
        pair="BTC/USDT",
        open_date=open_date,
        close_date=open_date + timedelta(hours=duration_hours),
        open_rate=100.0,
        close_rate=100.0 + profit / 10,
        amount=10.0,
        stake=start_balance * 0.2,
        fee_open=0.001,
        fee_close=0.001,
        profit_abs=profit,
        profit_ratio=profit / (start_balance * 0.2),
        exit_reason="test",
    )


def test_hand_computed_trade_metrics():
    trades = [trade(1, 100), trade(2, -50), trade(3, 25), trade(4, -10)]
    result = compute_metrics(
        trades, 1000.0, START, START + timedelta(days=4), buy_hold_return=0.05
    )

    assert result.trades == 4
    assert result.wins == 2
    assert result.losses == 2
    assert result.win_rate == pytest.approx(0.5)
    assert result.gross_profit == pytest.approx(125.0)
    assert result.gross_loss == pytest.approx(60.0)
    assert result.profit_factor == pytest.approx(125 / 60)
    assert result.expectancy_abs == pytest.approx(16.25)
    # profit_ratio values: 0.5, -0.25, 0.125, -0.05. Mean = 0.08125.
    assert result.expectancy_pct == pytest.approx(0.08125)
    assert result.final_balance == pytest.approx(1065.0)
    assert result.total_return_pct == pytest.approx(6.5)
    # Equity went 1000 -> 1100 -> 1050 -> 1075 -> 1065. Worst drop is 50/1100.
    assert result.max_drawdown_pct == pytest.approx(50 / 1100 * 100)
    # 4 trades x 12 hours in a 96 hour window = 50%.
    assert result.exposure_pct == pytest.approx(50.0)
    assert result.buy_hold_return_pct == pytest.approx(5.0)


def test_exposure_is_fraction_of_period():
    trades = [trade(1, 10, duration_hours=24), trade(3, 10, duration_hours=12)]
    result = compute_metrics(trades, 1000.0, START, START + timedelta(days=4))
    assert result.exposure_pct == pytest.approx((24 + 12) / (4 * 24) * 100)


def test_max_drawdown_multiple_peaks():
    # 120 -> 90 is a 25% drop, worse than 130 -> 104.
    assert max_drawdown([100, 120, 90, 130, 104]) == pytest.approx(0.25)


def test_profit_factor_without_losses_is_none():
    result = compute_metrics([trade(1, 10)], 1000.0, START, START + timedelta(days=1))
    assert result.profit_factor is None


def test_sharpe_matches_manual_formula():
    returns = [0.01, -0.01, 0.02, 0.0]
    mean = sum(returns) / 4
    var = sum((r - mean) ** 2 for r in returns) / 3
    expected = mean / var**0.5 * 365**0.5
    assert sharpe_ratio(returns) == pytest.approx(expected)


def test_sortino_matches_manual_formula():
    returns = [0.01, -0.01, 0.02, -0.02]
    mean = sum(returns) / 4
    downside = (0.01**2 + 0.02**2) / 4
    expected = mean / downside**0.5 * 365**0.5
    assert sortino_ratio(returns) == pytest.approx(expected)


def test_sortino_without_downside_is_none():
    assert sortino_ratio([0.01, 0.02]) is None


def test_daily_returns_use_realized_equity_only():
    trades = [trade(2, 100)]
    returns = daily_returns(trades, 1000.0, START, START + timedelta(days=3))
    # Three full days. Day 1 flat, day 2 +10%, day 3 flat.
    assert returns == pytest.approx([0.0, 0.10, 0.0])


def test_metrics_with_no_trades():
    result = compute_metrics([], 1000.0, START, START + timedelta(days=1))
    assert result.trades == 0
    assert result.expectancy_abs == 0.0
    assert result.max_drawdown_pct == 0.0
    assert result.sharpe is None
    assert result.exposure_pct == 0.0
