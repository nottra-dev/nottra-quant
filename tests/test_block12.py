"""Block 12: protections fire on hand-built data, profiles respect caps,
the dashboard commands really change process state."""

from datetime import UTC, datetime, timedelta

import pytest

from nottra_quant import dashboard, session
from nottra_quant.agent import Proposal, ProposalLog, decision_score
from nottra_quant.profiles import (
    AGGRESSIVE_LEVERAGE,
    PROFILES,
    apply_breaker,
)
from nottra_quant.protection import ProtectionGuard, ProtectionLimits

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def guard(tmp_path, **overrides):
    return ProtectionGuard(ProtectionLimits(**overrides), tmp_path / "state.json")


# B9 daily loss measured on equity, written to the log
def test_daily_loss_halts_and_writes_log(tmp_path):
    from nottra_quant.decisions import DecisionLog

    log = DecisionLog(tmp_path / "decisions.sqlite")
    limits = ProtectionLimits(max_daily_loss_pct=0.02)
    g = ProtectionGuard(limits, tmp_path / "state.json", log=log)
    assert g.gate(10_000, NOW) is None
    block = g.gate(9_700, NOW + timedelta(hours=1))
    assert block.limit == "daily_loss"
    events = log.protection_events()
    assert any(e["limit_name"] == "daily_loss" for e in events)
    log.close()


# B10 hysteresis: cooldown before resume
def test_kill_switch_cooldown_refuses_early_resume(tmp_path):
    g = guard(tmp_path, max_drawdown_pct=0.15, kill_switch_cooldown_hours=24.0)
    g.gate(10_000, NOW)
    g.gate(8_400, NOW + timedelta(hours=1))
    assert g.state.halted is True
    early = g.resume(NOW + timedelta(hours=2), "troppo presto")
    assert "raffreddamento" in early
    assert g.state.halted is True
    late = g.resume(NOW + timedelta(hours=30), "dopo cooldown")
    assert late.startswith("resumed")
    assert g.state.halted is False


# B11 concentration brakes
def test_concentration_brakes_fire(tmp_path):
    g = guard(tmp_path)
    block = g.concentration_block(equity=10_000, asset_exposure=3_500, new_stake=1_000)
    assert block is not None and block.limit == "single_asset"
    block = g.concentration_block(equity=10_000, total_exposure=9_500, new_stake=1_000)
    assert block.limit == "total_exposure"
    block = g.concentration_block(equity=10_000, new_leverage=1.5)
    assert block.limit == "leverage"
    assert g.concentration_block(equity=10_000, new_stake=1_000, new_leverage=1.0) is None


# B13 breaker levels with hysteresis (each step a new UTC day, so the
# daily-loss stop does not mask the breaker)
def test_breaker_levels_and_hysteresis(tmp_path):
    g = guard(tmp_path)
    g.gate(10_000, NOW)
    # drawdown 6% -> level 1 only, entries still allowed, stake halved
    assert g.gate(9_400, NOW + timedelta(days=1)) is None
    assert g.state.breaker_level == 1
    stake, _note = g.allowed_stake(9_400, 1_700)
    assert stake <= 9_400 * 0.20 * 0.5 + 1e-9
    # drawdown 11% -> level 2 blocks entries
    block = g.gate(8_900, NOW + timedelta(days=2))
    assert block is not None and block.limit == "breaker_stop"
    # recover to 9.5% drawdown: hysteresis keeps level 2 until < 8%
    block = g.gate(9_050, NOW + timedelta(days=3))
    assert block is not None and block.limit == "breaker_stop"
    # recover to 7% drawdown: level drops back to 1
    assert g.gate(9_300, NOW + timedelta(days=4)) is None
    assert g.state.breaker_level == 1


# B12 freshness via data gate already covered; disabled switch honoured
def test_disabled_protection_switch(tmp_path):
    g = guard(tmp_path)
    g.set_limit_enabled("daily_loss", False)
    g.gate(10_000, NOW)
    assert g.gate(9_000, NOW + timedelta(hours=1)) is None
    g.set_limit_enabled("daily_loss", True)
    assert g.state.disabled_limits == []


# B14 breaker replay reduces the worst drawdown on a collapsing series
def test_breaker_replay_limits_damage():
    monthly = [-0.05] * 6 + [0.02] * 6
    protected = apply_breaker(monthly)
    def maxdd(values):
        import numpy as np

        eq = np.cumprod(1.0 + np.asarray(values, dtype=float))
        peak = np.maximum.accumulate(eq)
        return float(np.min(eq / peak - 1.0))
    assert maxdd(protected) > maxdd(monthly)


# C17 aggressive profile never exceeds the declared leverage ceiling
def test_aggressive_leverage_ceiling_declared():
    assert PROFILES["aggressivo"]["leverage"] <= AGGRESSIVE_LEVERAGE
    assert PROFILES["aggressivo"]["leverage"] == pytest.approx(1.5)
    assert PROFILES["prudente"]["leverage"] == pytest.approx(1.0)
    payload_months_gross = [PROFILES["aggressivo"]["leverage"]] 
    assert max(payload_months_gross) <= 1.5


# D18 score: factors present, missing declared, never predicts
def test_decision_score_factors():
    score = decision_score(regime_label="calmo", sentiment_score=0.6,
                           news_available=True, risk_parity_weight=0.25,
                           signals={"trend": True, "context": False})
    assert -1.0 <= score["score"] <= 1.0
    names = {f["name"] for f in score["factors"]}
    assert names == {"regime", "sentiment_news", "risk_parity", "risk_parity_extended", "signals"}  # Block 18 extra factor, weight 0.0
    assert "non prevede il futuro" in score["note"]
    empty = decision_score()
    assert empty["available_factors"] == 0
    assert all(not f["available"] for f in empty["factors"])


def test_proposal_persists_decision_score(tmp_path):
    log = ProposalLog(tmp_path / "p.sqlite")
    proposal = Proposal(
        ts=NOW.isoformat(), action="none", pair="BTC/USDT", strategy="x",
        size_pct=None, price=None, reason="test", consensus=0, consensus_needed=2,
    )
    proposal.decision_score = decision_score(regime_label="calmo", signals={})
    log.record(proposal)
    rows = log.rows()
    ids = {r.id for r in rows}
    assert int(proposal.id) in ids
    got = log.get(int(proposal.id))
    assert got.decision_score["factors"]
    log.close()


# A5 real state change: emergency-stop pauses, resume clears, switch persists
def test_dashboard_actions_change_real_state(tmp_path, monkeypatch):
    control = tmp_path / "control.json"
    monkeypatch.setattr(session, "CONTROL", control)
    monkeypatch.setattr(session, "is_paused", lambda path=None: session.control_state(path)["paused"])
    out = dashboard.run_action("emergency-stop")
    assert out["code"] == 0
    assert session.control_state()["paused"] is True
    out = dashboard.run_action("resume")
    assert out["code"] == 0
    assert session.control_state()["paused"] is False


def test_protection_switch_endpoint_state(tmp_path, monkeypatch):
    state = tmp_path / "protection_state.json"
    monkeypatch.setattr(dashboard, "PROTECTION_STATE", state)
    result = dashboard.set_protection_switch("daily_loss", False)
    assert result["ok"] is True
    guard_after = ProtectionGuard(ProtectionLimits(), state)
    assert "daily_loss" in (guard_after.state.disabled_limits or [])


# A6 italian reason
def test_italian_reason_stop():
    row = {"signal": "exit", "reason": "stoploss hit"}
    assert dashboard.italian_reason(row) == "venduto perché stop colpito"
    row = {"signal": "enter", "reason": "trend signal"}
    assert dashboard.italian_reason(row).startswith("comprato perché")


# A3 stale tick never presented as live price
def test_live_ticks_stale_note(tmp_path):
    from nottra_quant.livefeed import LiveFeed

    feed = LiveFeed(pair="BTC-USD")
    payload = dashboard.live_ticks(feed)
    assert payload["available"] is False
    assert payload["stale_note"] is not None


def test_status_page_and_activity_shape(tmp_path, monkeypatch):
    monkeypatch.setattr(dashboard, "TRADES_DB", tmp_path / "missing.sqlite")
    monkeypatch.setattr(dashboard.equity_history, "HISTORY_PATH", tmp_path / "h.jsonl")
    page = dashboard.status_page(price=None, feed=None)
    assert "read_at" in page and "variation_week" in page
    assert page["variation_week"]["note"] == "non misurato: storico insufficiente" or page["variation_week"]["value_pct"] is None
    activity = dashboard.activity_log(limit=50)
    assert activity["count"] <= 50


def test_profiles_breaker_and_stats_helpers():
    import pandas as pd

    from nottra_quant.profiles import _forced_pause_episodes, _stats

    assert _forced_pause_episodes([-0.15, 0.0, -0.15]) >= 1
    assert _forced_pause_episodes([]) == 0
    start = pd.Timestamp("2024-01-01", tz="UTC")
    end = pd.Timestamp("2024-07-01", tz="UTC")
    data = _stats([0.01, -0.02, 0.03], start, end)
    assert data["worst_month_pct"] == pytest.approx(-2.0)
    assert data["months"] == 3
    assert _stats([], start, end)["total_return_pct"] is None
