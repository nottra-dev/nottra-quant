"""Risk rule tests: sizing, stops, daily and weekly loss stops, no leverage."""

from datetime import UTC, datetime, timedelta

import pytest

from nottra_quant.risk import (
    RiskGuard,
    RiskLimits,
    position_size,
    start_of_day,
    start_of_week,
    stop_price,
    take_profit_price,
)

NOW = datetime(2024, 3, 6, 12, 0, tzinfo=UTC)  # a Wednesday


def test_sizing_is_fixed_percent_of_equity():
    limits = RiskLimits(stake_pct=0.2)
    assert position_size(10_000, limits) == pytest.approx(2_000)
    assert position_size(5_000, limits) == pytest.approx(1_000)
    assert position_size(0, limits) == 0.0


def test_stop_and_take_prices():
    limits = RiskLimits(stoploss_pct=0.05, takeprofit_pct=0.10)
    assert stop_price(100.0, limits) == pytest.approx(95.0)
    assert take_profit_price(100.0, limits) == pytest.approx(110.0)


def test_validation_rejects_leverage():
    with pytest.raises(ValueError, match="leverage"):
        RiskLimits(leverage=2.0).validate()


def test_validation_rejects_bad_stake():
    with pytest.raises(ValueError):
        RiskLimits(stake_pct=1.5).validate()


def test_daily_loss_stop_blocks_then_resets_next_day():
    limits = RiskLimits(max_daily_loss_pct=0.03, max_weekly_loss_pct=0.5)
    guard = RiskGuard(limits, equity=10_000, now=NOW)
    assert guard.can_open(NOW, 10_000)[0] is True
    # A 3% loss hits the daily stop.
    allowed, reason = guard.can_open(NOW, 9_700)
    assert allowed is False
    assert "daily loss stop" in reason
    # The next UTC day resets the anchor and the block.
    tomorrow = NOW + timedelta(days=1)
    assert guard.can_open(tomorrow, 9_700)[0] is True


def test_weekly_loss_stop_blocks_even_without_daily_hit():
    limits = RiskLimits(max_daily_loss_pct=0.20, max_weekly_loss_pct=0.07)
    guard = RiskGuard(limits, equity=10_000, now=NOW)
    # Two days with 4% losses: no daily stop, but the weekly one triggers.
    day2 = NOW + timedelta(days=1)
    assert guard.can_open(day2, 9_600)[0] is True
    day3 = NOW + timedelta(days=2)
    allowed, reason = guard.can_open(day3, 9_200)
    assert allowed is False
    assert "weekly loss stop" in reason


def test_block_lifts_at_new_week():
    limits = RiskLimits(max_daily_loss_pct=0.5, max_weekly_loss_pct=0.05)
    guard = RiskGuard(limits, equity=10_000, now=NOW)
    assert guard.can_open(NOW, 9_400)[0] is False
    next_week = start_of_week(NOW) + timedelta(days=7, hours=1)
    assert guard.can_open(next_week, 9_400)[0] is True


def test_max_open_trades_blocks_new_entry():
    limits = RiskLimits(max_open_trades=1)
    guard = RiskGuard(limits, equity=10_000, now=NOW)
    allowed, reason = guard.can_open(NOW, 10_000, open_trades=1)
    assert allowed is False
    assert "max_open_trades" in reason


def test_day_and_week_start_are_utc():
    ts = datetime(2024, 3, 6, 23, 30, tzinfo=UTC)
    assert start_of_day(ts) == datetime(2024, 3, 6, tzinfo=UTC)
    assert start_of_week(ts) == datetime(2024, 3, 4, tzinfo=UTC)
