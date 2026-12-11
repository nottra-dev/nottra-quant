"""Decision log: persistence, idempotence, outcome attachment."""

from datetime import UTC, datetime, timedelta

import pytest

from nottra_quant.decisions import DecisionLog


def _ts(minutes: int) -> str:
    return (datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=minutes)).isoformat()


def test_record_is_persistent_and_idempotent(tmp_path):
    path = tmp_path / "decisions.sqlite"
    log = DecisionLog(path)
    assert log.record(_ts(0), "BTC/USDT", "enter", 100.0, {"rsi": 55.2}, "trend up")
    assert log.record(_ts(1), "BTC/USDT", "hold", 101.0, {}, "no rule matched")
    # Freqtrade calls the strategy again on the same closed candle.
    assert not log.record(_ts(1), "BTC/USDT", "hold", 101.0, {}, "no rule matched")
    log.close()

    reopened = DecisionLog(path)
    rows = reopened.rows()
    reopened.close()
    assert len(rows) == 2
    assert rows[0].signal == "hold"
    assert rows[1].indicators == {"rsi": 55.2}


def test_unknown_signal_is_rejected(tmp_path):
    with DecisionLog(tmp_path / "d.sqlite") as log, pytest.raises(ValueError, match="unknown signal"):
        log.record(_ts(0), "BTC/USDT", "maybe", 1.0)


def test_outcomes_follow_the_next_exit(tmp_path):
    with DecisionLog(tmp_path / "d.sqlite") as log:
        log.record(_ts(0), "BTC/USDT", "enter", 100.0, {}, "enter")
        log.record(_ts(60), "BTC/USDT", "exit", 110.0, {}, "exit")
        log.record(_ts(120), "BTC/USDT", "enter", 200.0, {}, "enter")
        log.record(_ts(180), "BTC/USDT", "exit", 190.0, {}, "exit")
        log.record(_ts(240), "ETH/USDT", "enter", 50.0, {}, "no exit yet")
        assert log.attach_outcomes() == 2
        entries = [row for row in log.rows() if row.signal == "enter"]
        by_price = {row.price: row for row in entries}
        assert by_price[100.0].outcome in {"win", "loss"}
        wins = [row for row in entries if row.outcome == "win"]
        assert len(wins) == 1
        assert wins[0].outcome_pct == pytest.approx(10.0)
        summary = log.summary()
        assert summary["decisions"]["enter"] == 3
        assert summary["entries_by_outcome"]["unknown"] == 1
        assert summary["mean_outcome_pct"] == pytest.approx(2.5)
