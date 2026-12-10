"""Paper trading: one complete cycle, fees, slippage, stops and persistence."""

from datetime import UTC, datetime, timedelta

import pytest

from nottra_quant.paper import PaperBroker, PaperState
from nottra_quant.risk import RiskLimits

START = datetime(2024, 1, 1, tzinfo=UTC)


def candle(day: int, open_: float, high: float, low: float, close: float, hour: int = 0):
    return {
        "date": (START + timedelta(days=day, hours=hour)).isoformat(),
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "pair": "BTC/USDT",
    }


@pytest.fixture
def broker(tmp_path):
    return PaperBroker(
        tmp_path / "state.json",
        limits=RiskLimits(stake_pct=0.20, stoploss_pct=0.05, takeprofit_pct=0.10),
        start_balance=10_000.0,
        fee_rate=0.001,
        slippage_pct=0.0005,
    )


def test_full_cycle_signal_fill_position_exit(broker):
    events = broker.on_candle(candle(0, 100, 101, 99, 100), signal="enter")
    assert events == ["entry"]
    pos = broker.state.position
    assert pos is not None

    # Hand math: 20% of 10,000 = 2,000 stake, 0.1% fee, 0.05% slippage.
    assert pos.stake == pytest.approx(2_000.0)
    assert pos.entry_price == pytest.approx(100.05)
    assert pos.entry_fee == pytest.approx(2.0)
    assert pos.amount == pytest.approx(1_998.0 / 100.05)
    assert pos.stop_price == pytest.approx(100.05 * 0.95)
    assert pos.take_price == pytest.approx(100.05 * 1.10)
    assert broker.state.cash == pytest.approx(8_000.0)

    # The next candle touches the take profit level.
    events = broker.on_candle(candle(1, 102, 111, 101, 110))
    assert events == ["take_profit"]
    assert broker.state.position is None
    trade = broker.state.trades[0]
    expected_fill = 110.055 * 0.9995
    expected_gross = pos.amount * expected_fill
    expected_fee = expected_gross * 0.001
    expected_pnl = expected_gross - expected_fee - 2_000.0
    assert trade.exit_price == pytest.approx(expected_fill)
    assert trade.fee_paid == pytest.approx(2.0 + expected_fee)
    assert trade.pnl_abs == pytest.approx(expected_pnl)
    assert trade.pnl_pct == pytest.approx(expected_pnl / 2_000.0)
    assert broker.state.cash == pytest.approx(8_000.0 + expected_gross - expected_fee)
    assert broker.equity == pytest.approx(broker.state.cash)


def test_stop_loss_cycle(broker):
    broker.on_candle(candle(0, 100, 101, 99, 100), signal="enter")
    pos = broker.state.position
    events = broker.on_candle(candle(1, 99, 99, 90, 92))
    assert events == ["stop_loss"]
    trade = broker.state.trades[0]
    assert trade.exit_reason == "stop_loss"
    # Exact: stop price with exit slippage and exit fee, against the 2,000 stake.
    expected_fill = pos.stop_price * 0.9995
    expected_gross = pos.amount * expected_fill
    expected_pnl = expected_gross - expected_gross * 0.001 - 2_000.0
    assert trade.pnl_abs == pytest.approx(expected_pnl)
    assert trade.pnl_abs < 0


def test_stop_wins_when_stop_and_take_are_both_touched(broker):
    broker.on_candle(candle(0, 100, 101, 99, 100), signal="enter")
    events = broker.on_candle(candle(1, 100, 200, 1, 100))
    assert events == ["stop_loss"]


def test_state_survives_restart(broker, tmp_path):
    broker.on_candle(candle(0, 100, 101, 99, 100), signal="enter")
    broker.save()
    reloaded = PaperBroker(tmp_path / "state.json", start_balance=10_000.0)
    assert reloaded.state.position is not None
    assert reloaded.state.position.amount == pytest.approx(broker.state.position.amount)
    assert reloaded.state.cash == pytest.approx(broker.state.cash)
    events = reloaded.on_candle(candle(1, 102, 111, 101, 110))
    assert events == ["take_profit"]
    assert len(reloaded.state.trades) == 1


def test_daily_loss_stop_blocks_entries(broker):
    # Force a 4% loss inside one day, which is above the 3% default daily limit.
    broker.state.day_start_equity = 10_000.0
    broker.state.day_anchor = START.date().isoformat() + "T00:00:00+00:00"
    broker.state.cash = 9_600.0
    events = broker.on_candle(candle(0, 100, 101, 99, 100, hour=12), signal="enter")
    assert events == ["entry_blocked"]
    assert broker.state.blocked_reason is not None
    assert "daily loss stop" in broker.state.blocked_reason


def test_reset_state(tmp_path):
    path = tmp_path / "state.json"
    PaperBroker.reset_state(path, start_balance=5_000.0)
    broker = PaperBroker(path)
    assert broker.state == PaperState(cash=5_000.0)
    assert broker.equity == 5_000.0
