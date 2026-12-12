"""Capital protection: every limit must fire for real, on fake data."""

from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest

from nottra_quant.decisions import DecisionLog
from nottra_quant.protection import (
    ProtectionGuard,
    ProtectionLimits,
    apply_regime_stake,
    data_health,
    load_limits,
    regime_stake_factor,
)

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def frame_ending(end: datetime, count: int = 48) -> pd.DataFrame:
    dates = [end - timedelta(hours=count - 1 - index) for index in range(count)]
    return pd.DataFrame({"date": pd.to_datetime(dates, utc=True), "close": 100.0})


def guard(tmp_path, **overrides) -> ProtectionGuard:
    limits = ProtectionLimits(**overrides)
    return ProtectionGuard(limits, tmp_path / "protection_state.json")


def test_daily_loss_stop_blocks_entries_until_the_next_day(tmp_path):
    protection = guard(tmp_path, max_daily_loss_pct=0.02)
    assert protection.gate(10_000, NOW) is None
    block = protection.gate(9_750, NOW + timedelta(hours=1))
    assert block is not None
    assert block.limit == "daily_loss"
    assert "2.00%" in block.reason
    # Same day, better equity: still blocked.
    assert protection.gate(9_990, NOW + timedelta(hours=2)).limit == "daily_loss"
    # New UTC day: the anchor moves and entries are allowed again.
    assert protection.gate(9_750, NOW + timedelta(days=1)) is None


def test_drawdown_kill_switch_halts_and_survives_a_restart(tmp_path):
    protection = guard(tmp_path, max_drawdown_pct=0.15)
    protection.gate(10_000, NOW)
    block = protection.gate(8_400, NOW + timedelta(hours=2))
    assert block is not None
    assert block.limit == "kill_switch"
    assert "drawdown 16.00%" in block.reason
    # A restart reads the same state file and stays halted, even next day.
    again = guard(tmp_path, max_drawdown_pct=0.15)
    assert again.state.halted is True
    assert again.gate(8_400, NOW + timedelta(days=1)).limit == "kill_switch"


def test_resume_clears_the_kill_switch_and_rebases_the_peak(tmp_path):
    protection = guard(tmp_path, max_drawdown_pct=0.15)
    protection.gate(10_000, NOW)
    protection.gate(8_400, NOW + timedelta(hours=2))
    assert protection.state.halted is True
    assert protection.resume(NOW + timedelta(days=2), "checked by hand").startswith("resumed")
    assert protection.state.halted is False
    assert protection.state.peak_equity == pytest.approx(8_400)
    assert protection.gate(8_400, NOW + timedelta(days=2)) is None
    assert protection.resume(NOW + timedelta(days=2)) == "not halted"


def test_stale_candle_blocks_the_decision(tmp_path):
    limits = ProtectionLimits(max_data_age_minutes=90)
    old = frame_ending(NOW - timedelta(hours=4))
    ok, reason = data_health(old, NOW, limits)
    assert ok is False
    assert "240 minutes old" in reason
    fresh = frame_ending(NOW - timedelta(minutes=60))
    assert data_health(fresh, NOW, limits)[0] is True
    protection = guard(tmp_path)
    block = protection.gate(10_000, NOW, data_ok=ok, data_reason=reason)
    assert block.limit == "data"
    assert "old" in block.reason


def test_gap_in_the_data_blocks_the_decision(tmp_path):
    limits = ProtectionLimits(max_gap_minutes=90)
    full = frame_ending(NOW - timedelta(minutes=60))
    holed = pd.concat([full.iloc[:10], full.iloc[16:]]).reset_index(drop=True)
    ok, reason = data_health(holed, NOW, limits)
    assert ok is False
    assert "gap of 420 minutes" in reason
    assert data_health(full, NOW, limits)[0] is True
    assert data_health(None, NOW, limits) == (False, "no candles to decide on")
    protection = guard(tmp_path)
    assert protection.gate(10_000, NOW, data_ok=ok, data_reason=reason).limit == "data"


def test_position_limit_blocks_the_second_position(tmp_path):
    protection = guard(tmp_path, max_open_positions=1)
    assert protection.gate(10_000, NOW, open_positions=0) is None
    block = protection.gate(10_000, NOW, open_positions=1)
    assert block.limit == "max_positions"
    assert "limit 1" in block.reason


def test_max_stake_caps_the_size_before_the_entry(tmp_path):
    protection = guard(tmp_path, max_stake_pct=0.20)
    stake, note = protection.allowed_stake(10_000, 5_000)
    assert stake == pytest.approx(2_000)
    assert "cap" in note
    small, note = protection.allowed_stake(10_000, 1_500)
    assert small == pytest.approx(1_500)
    assert note == ""


def test_regime_cuts_the_stake_or_stops_the_entry(tmp_path):
    limits = ProtectionLimits(unstable_stake_factor=0.5)
    assert regime_stake_factor(False, limits) == 1.0
    assert apply_regime_stake(2_000, False, limits) == (2_000, "")
    stake, note = apply_regime_stake(2_000, True, limits)
    assert stake == pytest.approx(1_000)
    assert "x0.5" in note
    zero = ProtectionLimits(unstable_stake_factor=0.0)
    assert apply_regime_stake(2_000, True, zero) == (0.0, "unstable regime: no entry")


def test_limits_come_from_the_file_then_from_the_environment(tmp_path, monkeypatch):
    config = tmp_path / "protection.json"
    config.write_text('{"max_daily_loss_pct": 0.05}', encoding="utf-8")
    limits = load_limits(config)
    assert limits.max_daily_loss_pct == pytest.approx(0.05)
    assert limits.max_drawdown_pct == pytest.approx(0.15)
    monkeypatch.setenv("NOTTRA_PROT_MAX_STAKE_PCT", "0.1")
    monkeypatch.setenv("NOTTRA_PROT_MAX_OPEN_POSITIONS", "2")
    overridden = load_limits(config)
    assert overridden.max_stake_pct == pytest.approx(0.1)
    assert overridden.max_open_positions == 2


def test_unknown_key_and_bad_values_are_rejected(tmp_path):
    config = tmp_path / "protection.json"
    config.write_text('{"max_daily_loss": 0.05}', encoding="utf-8")
    with pytest.raises(ValueError, match="unknown protection keys"):
        load_limits(config)
    with pytest.raises(ValueError, match="max_stake_pct"):
        ProtectionLimits(max_stake_pct=2.0).validate()
    with pytest.raises(ValueError, match="max_drawdown_pct"):
        ProtectionLimits(max_drawdown_pct=0).validate()


def test_a_refusal_is_written_to_the_registry(tmp_path):
    log = DecisionLog(tmp_path / "decisions.sqlite")
    try:
        protection = ProtectionGuard(ProtectionLimits(), tmp_path / "state.json", log)
        protection.gate(10_000, NOW)
        block = protection.gate(8_000, NOW + timedelta(hours=1))
        protection.record_block(block, "BTC/USDT", NOW + timedelta(hours=1), 47_000.0)
        events = log.protection_events()
        # Block 13 declares every breaker change in the same register, so a
        # -20% drawdown that halts the system writes two rows: the breaker
        # jump (0 -> 3, at the kill-switch threshold) via gate(), then the
        # kill_switch refusal via record_block().
        by_limit = {event["limit_name"]: event for event in events}
        assert set(by_limit) == {"breaker_change", "kill_switch"}
        assert "drawdown" in by_limit["kill_switch"]["reason"]
        assert log.summary()["protection_blocks"] == {
            "breaker_change": 1, "kill_switch": 1}
    finally:
        log.close()


def test_status_reports_the_numbers_for_the_operator(tmp_path):
    protection = guard(tmp_path, max_daily_loss_pct=0.02)
    protection.gate(10_000, NOW)
    protection.gate(9_800, NOW + timedelta(hours=1))
    status = protection.status()
    assert status["daily_loss_pct"] == pytest.approx(2.0, abs=0.01)
    assert status["state"]["halted"] is False
    assert status["limits"]["max_open_positions"] == 1
