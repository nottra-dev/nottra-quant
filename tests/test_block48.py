"""Block 48: anti-loss engine, six rules, before/after and dashboard switches."""

from __future__ import annotations

import json
import math
import sqlite3
import threading
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from nottra_quant import agent as agent_mod
from nottra_quant import antiloss, block48_measure, cli, dashboard, site_generator
from tests.test_block32 import NOW, ROW, _news_payload, _scan

ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


def _cfg(**changes) -> antiloss.AntiLossConfig:
    return antiloss.AntiLossConfig(**changes)


def _good_kwargs(cfg: antiloss.AntiLossConfig, **changes):
    base = {
        "equity": 1000.0,
        "entry": 100.0,
        "atr_pct": 2.0,
        "adx": 25.0,
        "range_pct": 0.5,
        "now": T0,
        "state": antiloss.AntiLossState(),
        "cfg": cfg,
        "expected_move_pct": 1.0,
        "source": "test",
    }
    base.update(changes)
    return base


# --- Rule 3: cost filter -------------------------------------------------

def test_cost_threshold_reached_and_just_over_allows():
    cfg = _cfg()
    threshold = antiloss.total_cost_breakdown(cfg)["threshold_pct"]
    at = antiloss.check_cost(threshold, cfg)
    assert at["ok"] is True
    assert "costo ok" in at["reason"]
    over = antiloss.check_cost(threshold + 0.0001, cfg)
    assert over["ok"] is True
    just_below = antiloss.check_cost(threshold - 0.0001, cfg)
    assert just_below["ok"] is False


def test_cost_filter_rejects_with_exact_phrase_and_two_numbers():
    cfg = _cfg()
    res = antiloss.check_cost(0.1100, cfg)
    assert res["ok"] is False
    costs = antiloss.total_cost_breakdown(cfg)
    reason = res["reason"]
    assert reason.startswith("non entro: costo troppo alto")
    assert "0,1100%" in reason
    assert "0,2083%" in reason
    assert "0,6250%" in reason
    assert costs["total_cost_pct"] == pytest.approx(0.208322)
    assert costs["threshold_pct"] == pytest.approx(0.624966)
    assert "commissioni 0,2000%" in reason
    assert "slippage misurato 0,0083%" in reason
    assert "spread misurato 0,000022%" in reason


def test_cost_filter_off_does_not_block():
    cfg = _cfg(cost_filter_enabled=False)
    res = antiloss.check_cost(0.01, cfg)
    assert res["ok"] is True
    assert "regola 3 spenta" in res["reason"]


def test_cost_filter_missing_move_is_non_misurato():
    cfg = _cfg()
    res = antiloss.check_cost(None, cfg)
    assert res["ok"] is False
    assert res["reason"].startswith("non misurato")
    assert "regola 3" in res["reason"]
    off = antiloss.check_cost(None, _cfg(cost_filter_enabled=False))
    assert off["ok"] is True
    assert "regola 3 spenta" in off["reason"]


# --- Rule 4: regime filter ----------------------------------------------

def test_regime_flat_blocks_at_threshold_and_allows_just_above():
    cfg = _cfg()
    low = antiloss.regime_decision(adx=19.99, range_pct=0.5, atr_pct=0.3, cfg=cfg)
    assert low["label"] == "piatto"
    assert low["blocked"] is True
    assert low["decider"] == "filtro di regime (regola 4)"
    assert "BLOCCA" in low["decision"]
    at = antiloss.regime_decision(adx=20.0, range_pct=0.5, atr_pct=0.3, cfg=cfg)
    assert at["label"] == "in movimento"
    assert at["blocked"] is False
    narrow = antiloss.regime_decision(adx=25.0, range_pct=0.0999, atr_pct=0.3, cfg=cfg)
    assert narrow["label"] == "piatto"
    assert narrow["blocked"] is True
    wide = antiloss.regime_decision(adx=25.0, range_pct=0.10, atr_pct=0.3, cfg=cfg)
    assert wide["blocked"] is False


def test_regime_off_allows_flat_and_missing():
    cfg = _cfg(regime_filter_enabled=False)
    flat = antiloss.regime_decision(adx=5.0, range_pct=0.01, atr_pct=0.1, cfg=cfg)
    assert flat["blocked"] is False
    assert "spenta" in flat["decider"]
    missing = antiloss.regime_decision(adx=None, range_pct=None, atr_pct=None, cfg=cfg)
    assert missing["available"] is False
    assert missing["label"] == "non misurato"
    assert missing["blocked"] is False


def test_regime_missing_data_is_non_misurato_and_blocks_when_on():
    cfg = _cfg(portfolio_stop_enabled=False, volatility_size_enabled=False)
    res = antiloss.evaluate_entry(**{
        **_good_kwargs(cfg),
        "adx": None, "range_pct": None, "atr_pct": None,
        "expected_move_pct": None,
    })
    # cost is checked first and is non misurato too
    assert res["allowed"] is False
    assert res["blocked_by"] == "cost_filter"
    regime_check = next(c for c in res["checks"] if c["rule"] == "regime_filter")
    assert regime_check["ok"] is False
    assert regime_check["reason"].startswith("non misurato")


# --- Rule 2: volatility sizing ------------------------------------------

def test_volatility_sizing_units_from_real_stop_and_smaller_when_agitated():
    cfg = _cfg()
    calm = antiloss.position_plan(equity=1000.0, entry=100.0, atr_pct=1.0, cfg=cfg)
    assert calm["stop_pct"] == pytest.approx(2.0)
    assert calm["stop_price"] == pytest.approx(98.0)
    assert calm["units_by_risk"] == pytest.approx(10.0 / 2.0)
    assert calm["capped"] is True
    assert calm["stake"] == pytest.approx(200.0)
    agitated = antiloss.position_plan(equity=1000.0, entry=100.0, atr_pct=3.0, cfg=cfg)
    assert agitated["stop_pct"] == pytest.approx(6.0)
    assert agitated["units_by_risk"] == pytest.approx(10.0 / 6.0)
    assert agitated["units"] == pytest.approx(10.0 / 6.0)
    assert agitated["stake"] == pytest.approx(100.0 * (10.0 / 6.0))
    assert agitated["units"] < calm["units"]
    assert agitated["stake"] < calm["stake"]
    assert agitated["actual_risk_usd"] == pytest.approx(10.0)
    assert agitated["actual_risk_pct"] == pytest.approx(1.0)


def test_volatility_sizing_stop_clamped_and_rule_off_is_fixed_stake():
    cfg = _cfg()
    tiny = antiloss.position_plan(equity=1000.0, entry=100.0, atr_pct=0.1, cfg=cfg)
    assert tiny["stop_pct"] == pytest.approx(1.0)
    huge = antiloss.position_plan(equity=1000.0, entry=100.0, atr_pct=20.0, cfg=cfg)
    assert huge["stop_pct"] == pytest.approx(10.0)
    off = _cfg(volatility_size_enabled=False)
    fixed = antiloss.position_plan(equity=1000.0, entry=100.0, atr_pct=20.0, cfg=off)
    assert fixed["stake"] == pytest.approx(200.0)
    assert fixed["units"] == pytest.approx(2.0)
    assert "regola 2 spenta" in fixed["note"]


# --- Rule 1: portfolio stop ---------------------------------------------

def test_portfolio_stop_threshold_and_just_before():
    cfg = _cfg()
    state = antiloss.AntiLossState()
    antiloss.observe_equity(state, 1000.0, T0, cfg)
    antiloss.observe_equity(state, 900.01, T0 + timedelta(minutes=1), cfg)
    assert state.portfolio_stop_active is False
    antiloss.observe_equity(state, 900.0, T0 + timedelta(minutes=2), cfg)
    assert state.portfolio_stop_active is True
    assert state.portfolio_stop_reason.startswith("STOP DI PORTAFOGLIO:")


def test_portfolio_stop_just_over_threshold_blocks_entries_and_rule_off_does_not():
    cfg = _cfg()
    state = antiloss.AntiLossState()
    antiloss.observe_equity(state, 1000.0, T0, cfg)
    antiloss.observe_equity(state, 899.99, T0 + timedelta(minutes=1), cfg)
    res = antiloss.evaluate_entry(**_good_kwargs(cfg, state=state, now=T0 + timedelta(minutes=2)))
    assert res["allowed"] is False
    assert res["blocked_by"] == "portfolio_stop"
    assert "STOP DI PORTAFOGLIO" in res["reason"]
    off = _cfg(portfolio_stop_enabled=False)
    state_off = antiloss.AntiLossState()
    antiloss.observe_equity(state_off, 1000.0, T0, off)
    antiloss.observe_equity(state_off, 800.0, T0 + timedelta(minutes=1), off)
    assert state_off.portfolio_stop_active is False
    res_off = antiloss.evaluate_entry(**_good_kwargs(off, state=state_off, now=T0 + timedelta(minutes=2)))
    assert res_off["allowed"] is True


def test_portfolio_stop_resumes_only_after_window_or_explicit_command():
    cfg = _cfg(portfolio_stop_window_hours=24.0)
    state = antiloss.AntiLossState()
    antiloss.observe_equity(state, 1000.0, T0, cfg)
    antiloss.observe_equity(state, 900.0, T0 + timedelta(hours=1), cfg)
    assert state.portfolio_stop_active is True
    antiloss.refresh_stops(state, cfg, T0 + timedelta(hours=24, minutes=59))
    assert state.portfolio_stop_active is True
    antiloss.refresh_stops(state, cfg, T0 + timedelta(hours=25))
    assert state.portfolio_stop_active is False
    # explicit command clears immediately and rebases the peak
    state2 = antiloss.AntiLossState()
    antiloss.observe_equity(state2, 1000.0, T0, cfg)
    antiloss.observe_equity(state2, 900.0, T0 + timedelta(hours=1), cfg)
    message = antiloss.resume_all(state2, T0 + timedelta(hours=2), cfg)
    assert state2.portfolio_stop_active is False
    assert state2.peak_equity == pytest.approx(900.0)
    assert "ripreso" in message
    # zero window means only explicit command
    cfg_zero = _cfg(portfolio_stop_window_hours=0.0)
    state3 = antiloss.AntiLossState()
    antiloss.observe_equity(state3, 1000.0, T0, cfg_zero)
    antiloss.observe_equity(state3, 900.0, T0 + timedelta(hours=1), cfg_zero)
    assert state3.portfolio_stop_until is None
    antiloss.refresh_stops(state3, cfg_zero, T0 + timedelta(days=30))
    assert state3.portfolio_stop_active is True


# --- Rule 5: losing streak ----------------------------------------------

def test_loss_streak_threshold_and_just_below():
    cfg = _cfg(loss_streak_limit=3)
    state = antiloss.AntiLossState()
    antiloss.record_trade_result(state, -1.0, T0, cfg)
    antiloss.record_trade_result(state, -1.0, T0 + timedelta(minutes=1), cfg)
    assert state.consecutive_losses == 2
    assert state.streak_stop_active is False
    res = antiloss.evaluate_entry(**_good_kwargs(cfg, state=state, now=T0 + timedelta(minutes=2)))
    assert res["allowed"] is True
    antiloss.record_trade_result(state, -1.0, T0 + timedelta(minutes=3), cfg)
    assert state.consecutive_losses == 3
    assert state.streak_stop_active is True
    res2 = antiloss.evaluate_entry(**_good_kwargs(cfg, state=state, now=T0 + timedelta(minutes=4)))
    assert res2["allowed"] is False
    assert res2["blocked_by"] == "loss_streak"
    assert "BLOCCO PERDITE CONSECUTIVE" in res2["reason"]


def test_loss_streak_n_configurable_win_resets_and_off_does_not_block():
    cfg = _cfg(loss_streak_limit=2)
    state = antiloss.AntiLossState()
    antiloss.record_trade_result(state, -1.0, T0, cfg)
    assert state.streak_stop_active is False
    antiloss.record_trade_result(state, 2.0, T0 + timedelta(minutes=1), cfg)
    assert state.consecutive_losses == 0
    antiloss.record_trade_result(state, -1.0, T0 + timedelta(minutes=2), cfg)
    assert state.streak_stop_active is False
    antiloss.record_trade_result(state, -1.0, T0 + timedelta(minutes=3), cfg)
    assert state.streak_stop_active is True
    off = _cfg(loss_streak_enabled=False, loss_streak_limit=2)
    state_off = antiloss.AntiLossState()
    for i in range(5):
        antiloss.record_trade_result(state_off, -1.0, T0 + timedelta(minutes=i), off)
    assert state_off.consecutive_losses == 5
    assert state_off.streak_stop_active is False
    res = antiloss.evaluate_entry(**_good_kwargs(off, state=state_off, now=T0 + timedelta(minutes=10)))
    assert res["allowed"] is True


def test_loss_streak_window_and_explicit_resume():
    cfg = _cfg(loss_streak_window_hours=12.0)
    state = antiloss.AntiLossState()
    for i in range(3):
        antiloss.record_trade_result(state, -0.5, T0 + timedelta(minutes=i), cfg)
    assert state.streak_stop_active is True
    antiloss.refresh_stops(state, cfg, T0 + timedelta(hours=11))
    assert state.streak_stop_active is True
    antiloss.refresh_stops(state, cfg, T0 + timedelta(hours=13))
    assert state.streak_stop_active is False
    state2 = antiloss.AntiLossState()
    for i in range(3):
        antiloss.record_trade_result(state2, -0.5, T0 + timedelta(minutes=i), cfg)
    msg = antiloss.resume_all(state2, T0 + timedelta(minutes=5), cfg)
    assert state2.streak_stop_active is False
    assert state2.consecutive_losses == 0
    assert "perdite consecutive" in msg


# --- Combined rules and full evaluation ---------------------------------

def test_two_rules_together_block_and_both_are_reported():
    cfg = _cfg()
    state = antiloss.AntiLossState()
    antiloss.observe_equity(state, 1000.0, T0, cfg)
    antiloss.observe_equity(state, 900.0, T0 + timedelta(hours=1), cfg)
    for i in range(3):
        antiloss.record_trade_result(state, -1.0, T0 + timedelta(hours=1, minutes=i), cfg)
    res = antiloss.evaluate_entry(**_good_kwargs(cfg, state=state, now=T0 + timedelta(hours=2)))
    assert res["allowed"] is False
    assert res["blocked_by"] == "portfolio_stop"
    failed = {c["rule"] for c in res["checks"] if not c["ok"]}
    assert {"portfolio_stop", "loss_streak"}.issubset(failed)
    reasons = " ".join(c["reason"] for c in res["checks"] if not c["ok"])
    assert "STOP DI PORTAFOGLIO" in reasons
    assert "BLOCCO PERDITE CONSECUTIVE" in reasons
    assert state.blocked_counts["portfolio_stop"] == 1


def test_evaluate_entry_allows_when_every_rule_passes_and_updates_last_decision():
    cfg = _cfg()
    state = antiloss.AntiLossState()
    res = antiloss.evaluate_entry(**_good_kwargs(cfg, state=state))
    assert res["allowed"] is True
    assert res["blocked_by"] is None
    assert res["reason"] == "ingresso permesso: tutte le regole sono passate"
    assert all(c["ok"] for c in res["checks"])
    assert state.last_decision["allowed"] is True
    assert state.last_decision["rule_label"] is None
    assert [c["rule"] for c in res["checks"]] == [
        "portfolio_stop", "loss_streak", "cost_filter", "regime_filter", "volatility_size",
    ]


def test_two_market_rules_together_cost_and_regime_both_fail():
    cfg = _cfg(portfolio_stop_enabled=False)
    res = antiloss.evaluate_entry(**_good_kwargs(
        cfg, atr_pct=0.11, adx=10.0, range_pct=0.05, expected_move_pct=0.11,
    ))
    assert res["allowed"] is False
    assert res["blocked_by"] == "cost_filter"
    failed = {c["rule"] for c in res["checks"] if not c["ok"]}
    assert {"cost_filter", "regime_filter"} == failed
    assert res["reason"].startswith("non entro: costo troppo alto")


# --- Config, state, switches --------------------------------------------

def test_config_json_has_six_real_switches_and_persists_toggles(tmp_path):
    cfg_path = tmp_path / "antiloss.json"
    antiloss.save_config(_cfg(), cfg_path)
    loaded = antiloss.load_config(cfg_path)
    assert loaded == _cfg()
    for rule in antiloss.RULES:
        off = antiloss.set_rule_enabled(rule, False, cfg_path)
        assert off.rule_enabled(rule) is False
        payload = antiloss.status_payload(off, antiloss.AntiLossState())
        entry = next(r for r in payload["rules"] if r["name"] == rule)
        assert entry["on"] is False
        assert entry["value"]
        assert entry["why"]
        back = antiloss.set_rule_enabled(rule, True, cfg_path)
        assert back.rule_enabled(rule) is True
    with pytest.raises(ValueError):
        antiloss.set_rule_enabled("not_a_rule", False, cfg_path)
    with pytest.raises(ValueError):
        antiloss.AntiLossConfig(portfolio_stop_pct=0).validate()


def test_status_payload_lists_six_rules_and_state(tmp_path, monkeypatch):
    cfg_path = tmp_path / "antiloss.json"
    state_path = tmp_path / "state.json"
    antiloss.save_config(_cfg(), cfg_path)
    state = antiloss.AntiLossState()
    antiloss.evaluate_entry(**_good_kwargs(_cfg(), state=state))
    antiloss.save_state(state, state_path)
    loaded = antiloss.load_state(state_path)
    payload = antiloss.status_payload(antiloss.load_config(cfg_path), loaded)
    assert len(payload["rules"]) == 6
    assert {r["name"] for r in payload["rules"]} == set(antiloss.RULES)
    assert all(r["on"] is True for r in payload["rules"])
    assert payload["state"]["last_decision"]["allowed"] is True
    assert payload["resume_command"] == "nottra-quant risk-resume"
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    broken = antiloss.load_state(bad)
    assert broken.load_error
    assert broken.portfolio_stop_active is False


# --- Rule 6: survival simulation ----------------------------------------

def test_survival_missing_candidates_is_non_misurato():
    res = antiloss.survival_simulation([], _cfg())
    assert res["measured"] is False
    assert res["status"] == "non misurato"
    assert "non misurato" in res["reason"]


def test_survival_rule_off_declares_no_simulation():
    res = antiloss.survival_simulation(
        [{"return_pct": 5.0, "atr_pct": 2.0, "adx": 30.0, "range_pct": 0.5, "entry": 100.0}],
        _cfg(survival_sim_enabled=False),
    )
    assert res["measured"] is True
    assert res["enabled"] is False
    assert "spenta" in res["reason"]


def test_survival_10000_accounts_on_real_shaped_candidates():
    # Same shape as the real 42 candidates: low ATR 1m so the cost rule blocks.
    blocked = [
        {"return_pct": -0.5 if i % 3 else 1.2, "atr_pct": 0.11, "adx": 18.0,
         "range_pct": 0.08, "entry": 47000.0}
        for i in range(42)
    ]
    res = antiloss.survival_simulation(blocked, _cfg(), seed=20261215)
    assert res["measured"] is True
    assert res["accounts"] == 10000
    assert res["evaluations_total"] == 420000
    assert res["executed_trades_total"] == 0
    assert res["probability_below_limit_pct"] == 0.0
    assert res["worst_final_equity"] == 1000.0
    assert res["median_final_equity"] == 1000.0
    # Allowed high-move candidates exercise the risk rules and the stop.
    active = [
        {"return_pct": 5.0 if i % 3 else -4.0, "atr_pct": 2.0, "adx": 30.0,
         "range_pct": 0.5, "entry": 100.0}
        for i in range(6)
    ]
    res2 = antiloss.survival_simulation(active, _cfg(), n_accounts=10000, seed=7)
    assert res2["accounts"] == 10000
    assert res2["executed_trades_total"] > 0
    assert 0.0 <= res2["probability_below_limit_pct"] <= 100.0
    assert res2["worst_final_equity"] <= res2["median_final_equity"] <= res2["best_final_equity"]
    assert res2["worst_losing_streak"] >= 0
    again = antiloss.survival_simulation(active, _cfg(), n_accounts=10000, seed=7)
    assert again == res2


# --- Real report and before/after ---------------------------------------

def test_real_block48_report_before_after_and_survival():
    report = json.loads((ROOT / "reports" / "block48.json").read_text(encoding="utf-8"))
    assert report["measured"] is True
    assert report["sources"]["trades_count"] == 42
    before, after = report["before"], report["after"]
    assert before["operations"] == 42
    assert before["wins"] == 3
    assert before["win_rate_text"] == "7.14%"
    assert before["max_drawdown_pct"] == pytest.approx(0.7765)
    assert before["return_pct"] == pytest.approx(-0.7765)
    assert after["operations"] == 0
    assert after["win_rate_pct"] is None
    assert after["win_rate_text"] == "non misurato (0 operazioni)"
    assert after["max_drawdown_pct"] == 0.0
    assert after["return_pct"] == 0.0
    assert after["blocked_by_rule"] == {"cost_filter": 42}
    assert after["failed_by_rule"]["regime_filter"] == 23
    assert len(report["rules"]) == 6
    assert all(rule["on"] for rule in report["rules"])
    assert report["cost"]["total_cost_pct"] == pytest.approx(0.208322)
    assert report["cost"]["threshold_pct"] == pytest.approx(0.624966)
    assert report["period"]
    survival = report["survival"]
    assert survival["measured"] is True
    assert survival["accounts"] == 10000
    assert survival["probability_below_limit_pct"] == 0.0
    assert survival["worst_losing_streak"] == 0
    assert survival["worst_final_equity"] == 1000.0
    assert survival["median_final_equity"] == 1000.0
    rejected = report["rejected"]
    assert len(rejected) == 42
    assert all(r["reason"].startswith("non entro: costo troppo alto") for r in rejected)
    assert all(r["blocked_by"] == "cost_filter" for r in rejected)
    latest = report["latest_block"]
    assert latest["rule_label"] == "Regola 3 - filtro sul costo"
    assert "non entro: costo troppo alto" in latest["reason"]


# --- Agent integration ---------------------------------------------------

def test_agent_proposal_blocked_names_rule_and_persists(tmp_path):
    db = tmp_path / "proposals.sqlite"
    state_path = tmp_path / "al_state.json"
    cfg_path = tmp_path / "al_config.json"
    antiloss.save_config(_cfg(), cfg_path)
    row = {**ROW, "atr_pct": 0.11, "adx": 25.0, "range_pct": 0.5}
    created = agent_mod.propose_from_scanner(
        top=1, proposals_path=db, scan=_scan([row]), news_payload=_news_payload(),
        now=NOW, antiloss_config=antiloss.load_config(cfg_path),
        antiloss_state_path=state_path,
    )
    assert len(created) == 1
    proposal = created[0]
    assert proposal.action == "none"
    assert proposal.status == "blocked_risk"
    assert proposal.blocked_rule == "cost_filter"
    assert "non entro: costo troppo alto" in proposal.reason
    assert "0,1100%" in proposal.reason and "0,6250%" in proposal.reason
    assert any(f["name"] == "antiloss_cost_filter" and not f["ok"] for f in proposal.filters)
    log = agent_mod.ProposalLog(db)
    try:
        stored = log.get(proposal.id)
        assert stored is not None
        assert stored.blocked_rule == "cost_filter"
        assert "non entro: costo troppo alto" in stored.reject_reason
    finally:
        log.close()
    saved = antiloss.load_state(state_path)
    assert saved.last_decision["blocked_by"] == "cost_filter"
    assert saved.last_decision["rule_label"] == "Regola 3 - filtro sul costo"


def test_agent_proposal_missing_features_declares_non_misurato(tmp_path):
    db = tmp_path / "proposals.sqlite"
    state_path = tmp_path / "al_state.json"
    created = agent_mod.propose_from_scanner(
        top=1, proposals_path=db, scan=_scan([ROW]), news_payload=_news_payload(),
        now=NOW, antiloss_config=_cfg(), antiloss_state_path=state_path,
    )
    proposal = created[0]
    assert proposal.status == "blocked_risk"
    assert proposal.blocked_rule == "cost_filter"
    assert "non misurato" in proposal.reason


def test_agent_proposal_portfolio_stop_takes_first_rule(tmp_path):
    db = tmp_path / "proposals.sqlite"
    state_path = tmp_path / "al_state.json"
    state = antiloss.AntiLossState(
        peak_equity=1000.0, last_equity=900.0, portfolio_stop_active=True,
        portfolio_stop_at=T0.isoformat(),
        portfolio_stop_until=(T0 + timedelta(days=30)).isoformat(),
        portfolio_stop_reason="STOP DI PORTAFOGLIO: test",
    )
    antiloss.save_state(state, state_path)
    created = agent_mod.propose_from_scanner(
        top=1, proposals_path=db, scan=_scan([ROW]), news_payload=_news_payload(),
        now=T0, antiloss_config=_cfg(), antiloss_state_path=state_path,
    )
    proposal = created[0]
    assert proposal.status == "blocked_risk"
    assert proposal.blocked_rule == "portfolio_stop"
    assert "STOP DI PORTAFOGLIO" in proposal.reason


# --- Dashboard payload, API and UI --------------------------------------

def test_dashboard_antiloss_payload_and_switch_persist(tmp_path, monkeypatch):
    cfg_path = tmp_path / "antiloss.json"
    state_path = tmp_path / "state.json"
    report_path = tmp_path / "block48.json"
    antiloss.save_config(_cfg(), cfg_path)
    report_path.write_text(
        (ROOT / "reports" / "block48.json").read_text(encoding="utf-8"), encoding="utf-8"
    )
    monkeypatch.setattr(
        antiloss, "current_regime_now",
        lambda cfg=None, candles_path=None: {
            "available": True, "label": "piatto", "flat": True, "blocked": True,
            "adx": 18.1, "range_pct": 0.2, "atr_pct": 0.2,
            "thresholds": {"adx_min": 20.0, "range_min_pct": 0.1},
            "decider": "filtro di regime (regola 4)",
            "decision": "BLOCCA nuovi ingressi: mercato piatto",
            "reason": "regime piatto: ADX 18,10 < 20,00", "source": "test",
            "candle": "2026-12-15 14:19:00+00:00",
        },
    )
    payload = dashboard.antiloss_payload(cfg_path, state_path, report_path)
    assert payload["available"] is True
    assert len(payload["rules"]) == 6
    assert payload["regime"]["label"] == "piatto"
    assert payload["regime"]["decider"] == "filtro di regime (regola 4)"
    assert payload["report"]["before"]["operations"] == 42
    assert payload["report"]["after"]["operations"] == 0
    # state file may not exist: fallback from report latest_block gives the block
    assert payload["state"]["last_decision"]["blocked_by"] == "cost_filter"
    assert "non entro: costo troppo alto" in payload["state"]["last_decision"]["reason"]
    result = dashboard.set_antiloss_switch("cost_filter", False, cfg_path)
    assert result["ok"] is True and result["on"] is False
    assert antiloss.load_config(cfg_path).cost_filter_enabled is False
    assert dashboard.set_antiloss_switch("nope", False, cfg_path)["ok"] is False


def test_dashboard_antiloss_payload_declares_non_misurato(tmp_path, monkeypatch):
    cfg_path = tmp_path / "antiloss.json"
    antiloss.save_config(_cfg(), cfg_path)
    monkeypatch.setattr(
        antiloss, "current_regime_now",
        lambda cfg=None, candles_path=None: {
            "available": False, "label": "non misurato", "blocked": False,
            "decider": "filtro di regime (regola 4)",
            "decision": "non misurato: ADX o range assenti, nessun ingresso",
            "reason": "non misurato: candele insufficienti per ADX/range",
        },
    )
    payload = dashboard.antiloss_payload(cfg_path, tmp_path / "missing_state.json", tmp_path / "missing_report.json")
    assert payload["regime"]["label"] == "non misurato"
    assert payload["report"]["before"] is None
    assert payload["report"]["survival"] is None


def test_dashboard_antiloss_api_switch_requires_token(tmp_path, monkeypatch):
    cfg_path = tmp_path / "antiloss.json"
    state_path = tmp_path / "state.json"
    antiloss.save_config(_cfg(), cfg_path)
    monkeypatch.setattr(dashboard, "ANTILOSS_CONFIG", cfg_path)
    monkeypatch.setattr(dashboard, "ANTILOSS_STATE", state_path)
    monkeypatch.setattr(dashboard, "ANTILOSS_REPORT", tmp_path / "missing_report.json")
    monkeypatch.setattr(
        antiloss, "current_regime_now",
        lambda cfg=None, candles_path=None: {
            "available": False, "label": "non misurato", "blocked": False,
            "adx": None, "range_pct": None, "atr_pct": None,
            "thresholds": {"adx_min": 20.0, "range_min_pct": 0.1},
            "decider": "filtro di regime (regola 4)",
            "decision": "non misurato: ADX o range assenti, nessun ingresso",
            "reason": "non misurato: candele insufficienti", "source": "test",
            "candle": None,
        },
    )
    monkeypatch.setattr(dashboard.tokenstore, "TOKEN_PATH", tmp_path / "token.txt")
    monkeypatch.setattr(dashboard.tokenstore, "AUDIT_LOG", tmp_path / "audit.jsonl")
    instance = dashboard.make_server(port=0, token="test-token", start_live_feed=False)
    thread = threading.Thread(target=instance.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{instance.server_address[1]}"
    try:
        with urllib.request.urlopen(base + "/api/antiloss", timeout=20) as response:
            assert response.status == 200
            data = json.loads(response.read().decode("utf-8"))
        assert data["available"] is True
        assert len(data["rules"]) == 6
        assert data["regime"]["label"] == "non misurato"
        request = urllib.request.Request(
            base + "/api/antiloss-switch",
            data=json.dumps({"name": "cost_filter", "on": False}).encode(),
            headers={"Content-Type": "application/json", "X-Nottra-Token": "wrong"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(request, timeout=20)
        assert exc.value.code == 401
        assert antiloss.load_config(cfg_path).cost_filter_enabled is True
        request = urllib.request.Request(
            base + "/api/antiloss-switch",
            data=json.dumps({"name": "cost_filter", "on": False}).encode(),
            headers={"Content-Type": "application/json", "X-Nottra-Token": "test-token"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=20) as response:
            toggled = json.loads(response.read().decode("utf-8"))
        assert response.status == 200
        assert toggled["ok"] is True and toggled["on"] is False
        assert antiloss.load_config(cfg_path).cost_filter_enabled is False
    finally:
        instance.shutdown()
        instance.server_close()


def test_dashboard_page_contains_antiloss_controls():
    page = dashboard.PAGE
    assert 'id="antiloss"' in page
    assert "Motore anti-perdita" in page
    assert '<div class="v63-bn">blocco 48-50</div>' in page
    assert "/api/antiloss" in page
    assert "/api/antiloss-switch" in page
    assert "data-antiloss" in page
    assert "Regola che lo ha fermato" in page
    assert "risk-resume" in page
    assert "Prima / dopo" in page
    assert "Simulazione di sopravvivenza" in page


# --- CLI explicit resume ------------------------------------------------

def test_cli_risk_resume_clears_antiloss_stops(tmp_path, monkeypatch, capsys):
    cfg_path = tmp_path / "antiloss.json"
    state_path = tmp_path / "antiloss_state.json"
    antiloss.save_config(_cfg(), cfg_path)
    now = datetime.now(UTC)
    state = antiloss.AntiLossState(
        peak_equity=1000.0, last_equity=900.0,
        portfolio_stop_active=True,
        portfolio_stop_at=now.isoformat(),
        portfolio_stop_until=(now + timedelta(days=5)).isoformat(),
        portfolio_stop_reason="STOP DI PORTAFOGLIO: test",
        consecutive_losses=3,
        streak_stop_active=True,
        streak_stop_reason="BLOCCO PERDITE CONSECUTIVE: test",
    )
    antiloss.save_state(state, state_path)
    monkeypatch.setattr(antiloss, "CONFIG_PATH", cfg_path)
    monkeypatch.setattr(antiloss, "STATE_PATH", state_path)
    protection_config = tmp_path / "protection.json"
    protection_config.write_text(
        json.dumps({"max_daily_loss_pct": 0.02, "max_drawdown_pct": 0.15, "max_stake_pct": 0.2}),
        encoding="utf-8",
    )
    args = SimpleNamespace(
        config=str(protection_config), state=str(tmp_path / "protection_state.json"),
        note="revisione fatta",
    )
    cli.risk_resume(args)
    out = capsys.readouterr().out
    assert "risk-resume:" in out
    assert "antiloss-resume: ripreso" in out
    assert "stop di portafoglio" in out
    assert "blocco perdite consecutive" in out
    saved = antiloss.load_state(state_path)
    assert saved.portfolio_stop_active is False
    assert saved.streak_stop_active is False
    assert saved.consecutive_losses == 0
    assert saved.peak_equity == pytest.approx(900.0)


# --- Site section -------------------------------------------------------

def test_current_regime_now_missing_corrupt_and_real(tmp_path):
    missing = antiloss.current_regime_now(_cfg(), tmp_path / "missing.feather")
    assert missing["available"] is False
    assert missing["label"] == "non misurato"
    assert "assenti" in missing["reason"]
    broken = tmp_path / "broken.feather"
    broken.write_text("not a feather", encoding="utf-8")
    corrupt = antiloss.current_regime_now(_cfg(), broken)
    assert corrupt["available"] is False
    assert corrupt["label"] == "non misurato"
    assert "illeggibili" in corrupt["reason"]
    if antiloss.CANDLES_1M.exists():
        real = antiloss.current_regime_now(_cfg(), antiloss.CANDLES_1M)
        assert real["available"] is True
        assert real["label"] in {"piatto", "in movimento", "instabile"}
        assert real["candle"]
        assert real["decider"] == "filtro di regime (regola 4)"
        assert real["source"] == str(antiloss.CANDLES_1M)


def test_measure_build_report_synthetic_read_only_and_markdown(tmp_path):
    candles = []
    base = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    for i in range(120):
        close = 100.0 + 3.0 * math.sin(i / 6.0) + i * 0.02
        candles.append({
            "date": base + timedelta(minutes=i),
            "open": close - 0.05,
            "high": close + 0.2,
            "low": close - 0.2,
            "close": close,
            "volume": 10.0,
        })
    feather = tmp_path / "candles.feather"
    pd.DataFrame(candles).to_feather(feather)
    db = tmp_path / "trades.sqlite"
    connection = sqlite3.connect(db)
    connection.execute(
        "create table trades (id integer primary key, pair text, strategy text, "
        "open_date text, close_date text, open_rate real, close_rate real, "
        "open_rate_requested real, close_rate_requested real, stake_amount real, "
        "fee_open_cost real, fee_close_cost real, close_profit_abs real, "
        "close_profit real, exit_reason text)"
    )
    for row_id, (minute, pnl) in enumerate(((100, 1.5), (110, -0.8)), start=1):
        stamp = (base + timedelta(minutes=minute)).isoformat()
        connection.execute(
            "insert into trades values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (row_id, "BTC/USD", "PaperSmoke", stamp, stamp, 105.0, 105.1,
             105.01, 105.09, 200.0, 0.3, 0.3, pnl, pnl / 200.0, "test"),
        )
    connection.commit()
    connection.close()
    cfg_path = tmp_path / "antiloss.json"
    antiloss.save_config(_cfg(), cfg_path)
    report = block48_measure.build_report(
        config_path=cfg_path, trades_path=db, candles_path=feather,
        write=False, run_simulation=False,
    )
    assert report["measured"] is True
    assert report["before"]["operations"] == 2
    assert report["after"]["operations"] == 0
    assert report["survival"]["measured"] is False
    markdown = block48_measure.render_markdown(report)
    assert "# Block 48 - Motore anti-perdita" in markdown
    assert "| Operazioni | 2 | 0 |" in markdown
    assert "non misurato" in markdown
    assert "non entro: costo troppo alto" in markdown


def test_measure_build_report_non_misurato_when_sources_missing(tmp_path):
    report = block48_measure.build_report(
        trades_path=tmp_path / "missing.sqlite",
        candles_path=tmp_path / "missing.feather",
        write=False, run_simulation=False,
    )
    assert report["measured"] is False
    assert "non misurato" in report["reason"]
    markdown = block48_measure.render_markdown(report)
    assert "Stato: **non misurato**" in markdown


def test_site_block48_section_shows_table_and_non_misurato_when_missing(tmp_path, monkeypatch):
    section = site_generator.render_block48_section()
    assert "Motore anti-perdita (Block 48-49)" in section
    assert "Orizzonte predefinito agente: 1h" in section
    assert "Motore per mercato e orizzonte" in section
    assert "Prima (nessuna regola)" in section
    assert "Dopo (sei regole)" in section
    assert "57" in section
    assert "43,86%" in section
    assert "1,2228%" in section
    assert "Costo massimo perche almeno un orizzonte passi" in section
    assert "1,1871%" in section
    assert "Non misurato (0 operazioni eseguite" in section
    assert "fonte ufficiale Coinbase" in section
    assert "Simulazione di sopravvivenza" in section
    monkeypatch.setattr(site_generator, "ROOT", tmp_path)
    missing = site_generator.render_block48_section()
    assert "non misurato" in missing
