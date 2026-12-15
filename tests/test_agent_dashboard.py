"""Block 4: agent filters, memory, dashboard v2 data, limits, CSV, token gates."""

from __future__ import annotations

import csv
import io
import json
import sqlite3
import threading
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

from nottra_quant import agent as agent_mod
from nottra_quant import dashboard
from nottra_quant.decisions import DecisionLog
from nottra_quant.paper import PaperBroker
from nottra_quant.protection import ProtectionGuard, ProtectionLimits

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def fake_candles(rows: int = 260, start: float = 100.0, step: float = 0.01) -> pd.DataFrame:
    closes = [start + i * step for i in range(rows)]
    return pd.DataFrame(
        {
            "date": pd.date_range("2026-01-01", periods=rows, freq="h", tz="UTC"),
            "open": closes,
            "high": [c * 1.001 for c in closes],
            "low": [c * 0.999 for c in closes],
            "close": closes,
            "volume": [10.0] * rows,
        }
    )


def make_trades_db(path: Path, *, open_trade: bool = True) -> Path:
    connection = sqlite3.connect(path)
    connection.execute(
        "create table trades (id integer primary key, pair text, strategy text, enter_tag text,"
        " is_short integer, open_rate real, open_date text, close_date text, amount real,"
        " stake_amount real, close_profit_abs real, is_open integer)"
    )
    opened = (NOW - timedelta(hours=2)).isoformat()
    if open_trade:
        connection.execute(
            "insert into trades values (1, 'BTC/USD', 'PaperSmoke', 'smoke entry', 0, 100.0, ?,"
            " null, 2.0, 200.0, null, 1)",
            (opened,),
        )
    connection.execute(
        "insert into trades values (2, 'BTC/USD', 'PaperSmoke', 'smoke', 0, 90.0,"
        " '2026-12-10T10:00:00+00:00', '2026-12-10T11:00:00+00:00', 1.0, 90.0, -4.5, 0)"
    )
    connection.execute(
        "insert into trades values (3, 'BTC/USD', 'PaperSmoke', 'smoke', 0, 95.0,"
        " '2026-12-10T12:00:00+00:00', '2026-12-10T13:00:00+00:00', 1.0, 95.0, 3.0, 0)"
    )
    connection.commit()
    connection.close()
    return path


def lab_payload() -> dict:
    return {
        "available": True,
        "generated_at": "2026-12-11T00:00:00+00:00",
        "best_by_return": "TrendH4",
        "strategies": {
            "TrendH4": {"label": "Trend 4h", "metrics": {"total_return_pct": 1.0}},
            "TrendH1": {"label": "Trend 1h", "metrics": {"total_return_pct": -2.0}},
        },
        "switches": {"TrendH4": True, "TrendH1": True},
    }


def test_positions_read_real_rows_and_measure_pnl(tmp_path):
    path = make_trades_db(tmp_path / "trades.sqlite")
    payload = dashboard.open_positions(path, price=110.0)
    assert payload["available"] is True
    assert payload["count"] == 1
    row = payload["positions"][0]
    assert row["pair"] == "BTC/USD"
    assert row["entry_price"] == 100.0
    assert row["current_price"] == 110.0
    assert row["pnl_pct"] == pytest.approx(10.0)
    assert row["pnl_eur"] == pytest.approx(20.0)
    assert row["held_hours"] is not None and row["held_hours"] >= 0
    assert row["entry_reason"] == "smoke entry"


def test_positions_without_price_say_not_available_not_zero(tmp_path):
    path = make_trades_db(tmp_path / "trades.sqlite")
    payload = dashboard.open_positions(path, price=None)
    row = payload["positions"][0]
    assert row["pnl_pct"] is None
    assert row["pnl_eur"] is None
    assert "not available" in row["pnl_note"]


def test_positions_without_file_say_why(tmp_path):
    payload = dashboard.open_positions(tmp_path / "missing.sqlite")
    assert payload["available"] is False
    assert "non disponibile" in payload["reason"]


def test_closed_results_read_file_rows(tmp_path):
    path = make_trades_db(tmp_path / "trades.sqlite")
    payload = dashboard.closed_trade_results(path)
    assert payload["count"] == 2
    assert payload["results"] == [-4.5, 3.0]


def test_risk_bars_change_with_the_limit_value(tmp_path, monkeypatch):
    state = tmp_path / "protection_state.json"
    state.write_text(
        json.dumps(
            {
                "peak_equity": 1000.0,
                "last_equity": 950.0,
                "day_start_equity": 1000.0,
                "day": NOW.date().isoformat(),
            }
        ),
        encoding="utf-8",
    )
    config = tmp_path / "protection.json"
    config.write_text(
        json.dumps({"max_daily_loss_pct": 0.10, "max_drawdown_pct": 0.10,
                    "breaker_reduce_pct": 0.03, "breaker_stop_pct": 0.06,
                    "breaker_hysteresis_pct": 0.01}),
        encoding="utf-8",
    )
    monkeypatch.setattr(dashboard, "PROTECTION_STATE", state)
    monkeypatch.setattr(dashboard, "PROTECTION_CONFIG", config)
    monkeypatch.setattr(dashboard, "RISK_STATE", tmp_path / "risk_state.json")
    monkeypatch.setattr(dashboard, "_paper_wallet", lambda: 950.0)
    monkeypatch.setattr(dashboard, "TRADES_DB", tmp_path / "missing.sqlite")
    monkeypatch.setattr(dashboard.equity_history, "HISTORY_PATH", tmp_path / "history.jsonl")
    payload = dashboard.risk_bars()
    assert payload["drawdown"]["used_pct"] == pytest.approx(50.0)
    assert payload["daily_loss"]["used_pct"] == pytest.approx(50.0)
    config.write_text(
        json.dumps({"max_daily_loss_pct": 0.05, "max_drawdown_pct": 0.05,
                    "breaker_reduce_pct": 0.02, "breaker_stop_pct": 0.04,
                    "breaker_hysteresis_pct": 0.01}),
        encoding="utf-8",
    )
    tighter = dashboard.risk_bars()
    assert tighter["drawdown"]["used_pct"] == pytest.approx(100.0)
    assert tighter["drawdown"]["state"] == "beyond the limit"


def test_decision_records_join_risk_block_and_filter(tmp_path, monkeypatch):
    decisions = tmp_path / "decisions.sqlite"
    log = DecisionLog(decisions)
    try:
        log.record(NOW, "BTC/USDT", "enter", 100.0, {}, "entry rule matched")
        log.record_protection(NOW, "BTC/USDT", "kill_switch", "drawdown 16% over limit")
        later = NOW + timedelta(hours=1)
        log.record(later, "BTC/USDT", "hold", 101.0, {}, "no rule matched")
    finally:
        log.close()
    monkeypatch.setattr(dashboard, "PROPOSALS_DB", tmp_path / "missing_proposals.sqlite")
    payload = dashboard.decision_records(decisions)
    assert payload["available"] is True
    blocked = [row for row in payload["records"] if row["blocked_by_risk"]]
    assert len(blocked) == 1
    assert blocked[0]["risk_block"]["limit_name"] == "kill_switch"
    filtered = dashboard.decision_records(decisions, outcome="blocked")
    assert len(filtered["records"]) == 1


def test_decisions_csv_has_real_rows(tmp_path, monkeypatch):
    decisions = tmp_path / "decisions.sqlite"
    log = DecisionLog(decisions)
    try:
        log.record(NOW, "BTC/USDT", "enter", 100.0, {}, "entry rule matched")
    finally:
        log.close()
    monkeypatch.setattr(dashboard, "PROPOSALS_DB", tmp_path / "missing.sqlite")
    text = dashboard.decisions_csv(decisions)
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[0][0] == "ts"
    assert len(rows) == 2
    assert "entry rule matched" in rows[1][5]


def test_equity_csv_has_real_rows(tmp_path, monkeypatch):
    history = tmp_path / "equity_history.jsonl"
    history.write_text(
        json.dumps({"ts": "2026-12-11T10:00:00+00:00", "equity": 1000.0, "drawdown_pct": 0.0})
        + "\n"
        + json.dumps({"ts": "2026-12-11T11:00:00+00:00", "equity": 990.0, "drawdown_pct": 1.0})
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(dashboard.equity_history, "HISTORY_PATH", history)
    rows = list(csv.reader(io.StringIO(dashboard.equity_csv())))
    assert rows[0] == ["ts", "equity", "drawdown_pct"]
    assert len(rows) == 3
    assert rows[2][1] == "990.0"


def test_limit_change_needs_explicit_confirmation(tmp_path):
    config = tmp_path / "protection.json"
    config.write_text(
        json.dumps({"max_daily_loss_pct": 0.02, "max_drawdown_pct": 0.15, "max_stake_pct": 0.2}),
        encoding="utf-8",
    )
    refused = dashboard.update_limits(config_path=config, daily_pct=5.0)
    assert refused["ok"] is False
    assert "confirm" in refused["reason"]
    assert json.loads(config.read_text(encoding="utf-8"))["max_daily_loss_pct"] == 0.02
    saved = dashboard.update_limits(
        config_path=config, daily_pct=5.0, stake_pct=25.0, confirm=True
    )
    assert saved["ok"] is True
    payload = json.loads(config.read_text(encoding="utf-8"))
    assert payload["max_daily_loss_pct"] == pytest.approx(0.05)
    assert payload["max_stake_pct"] == pytest.approx(0.25)


def test_limit_validation_rejects_bad_values(tmp_path):
    config = tmp_path / "protection.json"
    config.write_text(json.dumps({"max_daily_loss_pct": 0.02}), encoding="utf-8")
    with pytest.raises(ValueError):
        dashboard.update_limits(config_path=config, daily_pct=150.0, confirm=True)
    with pytest.raises(ValueError):
        dashboard.update_limits(config_path=config, stake_pct=0.0, confirm=True)


def test_proposal_memory_round_trip_and_lesson(tmp_path):
    memory_path = tmp_path / "memory.json"
    assert agent_mod.load_memory(memory_path)["available"] is False
    agent_mod.save_memory_entry(
        {"ts": NOW.isoformat(), "action": "close", "outcome": "loss", "result_pct": -1.25,
         "summary": "closed after a loss"},
        memory_path,
    )
    loaded = agent_mod.load_memory(memory_path)
    assert loaded["available"] is True
    assert len(loaded["entries"]) == 1
    lesson = agent_mod.memory_lesson_for("close", loaded)
    assert lesson is not None and lesson["outcome"] == "loss"
    assert agent_mod.memory_lesson_for("open", loaded) is None


def test_risk_filter_blocks_a_proposal_and_writes_the_reason(tmp_path):
    guard = ProtectionGuard(ProtectionLimits(), tmp_path / "state.json")
    results, blocking = agent_mod.run_filters(
        action="open",
        pair="BTC/USDT",
        strategy="TrendH4",
        size_pct=0.2,
        consensus=4,
        min_consensus=2,
        guard=guard,
        equity=10_000.0,
        now=NOW,
        open_positions=0,
        paused=True,
        data_ok=True,
        data_reason="",
    )
    assert blocking == "blocked_risk"
    assert results[0].ok is False
    assert "paus" in results[0].reason


def test_consensus_filter_blocks_below_threshold():
    guard = ProtectionGuard(ProtectionLimits(), None)
    results, blocking = agent_mod.run_filters(
        action="open",
        pair="BTC/USDT",
        strategy="TrendH4",
        size_pct=0.2,
        consensus=1,
        min_consensus=3,
        guard=guard,
        equity=10_000.0,
        now=NOW,
        open_positions=0,
        paused=False,
        data_ok=True,
        data_reason="",
    )
    assert blocking == "below_consensus"
    assert results[-1].name == "consensus"
    assert results[-1].ok is False


def test_off_strategy_blocks(tmp_path):
    guard = ProtectionGuard(ProtectionLimits(), tmp_path / "state.json")
    results, blocking = agent_mod.run_filters(
        action="open",
        pair="BTC/USDT",
        strategy=None,
        size_pct=0.2,
        consensus=4,
        min_consensus=2,
        guard=guard,
        equity=10_000.0,
        now=NOW,
        open_positions=0,
        paused=False,
        data_ok=True,
        data_reason="",
    )
    assert blocking == "blocked_off"
    assert any(item.name == "strategy" and not item.ok for item in results)


def test_collect_signals_counts_agreement():
    signals, notes = agent_mod.collect_signals(
        fake_candles(),
        fear_greed={"value": {"value": 50}},
        funding={"value": {"funding_rate": 0.0001}},
        lab=lab_payload(),
        strategy="TrendH4",
    )
    assert signals["context"] is True
    assert signals["lab_best"] is True
    assert agent_mod.count_consensus(signals) >= 2
    assert isinstance(notes, list)


def test_propose_writes_blocked_record_when_paused(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    frame = fake_candles()
    frame.to_feather(data_dir / "BTC_USDT-1h.feather")
    broker = PaperBroker(tmp_path / "agent_state.json", start_balance=10_000.0)
    broker.save()
    guard = ProtectionGuard(ProtectionLimits(), tmp_path / "guard_state.json")
    proposal = agent_mod.propose(
        config=agent_mod.AgentConfig(min_consensus=1, size_pct=0.2),
        data_dir=data_dir,
        lab=lab_payload(),
        fear_greed={"value": {"value": 50}},
        funding={"value": {"funding_rate": 0.0001}},
        price=102.0,
        broker_state_path=tmp_path / "agent_state.json",
        proposals_path=tmp_path / "proposals.sqlite",
        memory_path=tmp_path / "memory.json",
        guard=guard,
        now=NOW,
        paused=True,
        decisions_path=tmp_path / "decisions.sqlite",
    )
    assert proposal.status in ("blocked_risk", "pending", "below_consensus")
    if proposal.action != "none":
        assert proposal.status == "blocked_risk"
    stored = agent_mod.ProposalLog(tmp_path / "proposals.sqlite")
    try:
        assert stored.summary()["total"] == 1
    finally:
        stored.close()


def test_approved_open_then_approved_close_writes_memory(tmp_path):
    proposals_path = tmp_path / "proposals.sqlite"
    state_path = tmp_path / "agent_state.json"
    memory_path = tmp_path / "memory.json"
    log = agent_mod.ProposalLog(proposals_path)
    try:
        open_id = log.record(
            agent_mod.Proposal(
                ts=NOW.isoformat(), action="open", pair="BTC/USDT", strategy="TrendH4",
                size_pct=0.2, price=100.0, reason="test open", consensus=3,
                consensus_needed=2, status="pending",
            )
        )
        log.decide(open_id, True)
    finally:
        log.close()
    opened = agent_mod.execute_approved(
        open_id, proposals_path=proposals_path, broker_state_path=state_path,
        memory_path=memory_path, now=NOW,
    )
    assert opened["ok"] is True
    broker = PaperBroker(state_path)
    assert broker.state.position is not None

    close_id = None
    log = agent_mod.ProposalLog(proposals_path)
    try:
        close_id = log.record(
            agent_mod.Proposal(
                ts=(NOW + timedelta(hours=1)).isoformat(), action="close", pair="BTC/USDT",
                strategy="TrendH4", size_pct=None, price=110.0, reason="test close",
                consensus=2, consensus_needed=2, status="pending",
            )
        )
        log.decide(close_id, True)
    finally:
        log.close()
    closed = agent_mod.execute_approved(
        close_id, proposals_path=proposals_path, broker_state_path=state_path,
        memory_path=memory_path, now=NOW + timedelta(hours=1),
    )
    assert closed["ok"] is True
    memory = agent_mod.load_memory(memory_path)
    assert memory["available"] is True
    assert memory["entries"][-1]["action"] == "close"
    assert memory["entries"][-1]["outcome"] in ("win", "loss")


def test_rejected_proposal_stays_in_the_log_with_reason(tmp_path):
    path = tmp_path / "proposals.sqlite"
    log = agent_mod.ProposalLog(path)
    try:
        pid = log.record(
            agent_mod.Proposal(
                ts=NOW.isoformat(), action="open", pair="BTC/USDT", strategy="TrendH4",
                size_pct=0.2, price=100.0, reason="test", consensus=2,
                consensus_needed=2, status="pending",
            )
        )
        decided = log.decide(pid, False, "price already moved")
        stored = log.get(pid)
    finally:
        log.close()
    assert decided is not None and decided.status == "rejected"
    assert stored is not None and stored.reject_reason == "price already moved"


def test_switch_round_trip(tmp_path, monkeypatch):
    lab_file = tmp_path / "strategy_lab.json"
    lab_file.write_text(
        json.dumps(
            {
                "generated_at": "2026-12-11T00:00:00+00:00",
                "strategies": {
                    "TrendH4": {"metrics": {"total_return_pct": 1.0}},
                    "TrendH1": {"metrics": {"total_return_pct": -1.0}},
                },
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(agent_mod, "ROOT", tmp_path)
    (tmp_path / "reports").mkdir(exist_ok=True)
    (tmp_path / "reports" / "strategy_lab.json").write_text(lab_file.read_text(encoding="utf-8"))
    data = agent_mod.lab_on_off(tmp_path / "switches.json")
    assert data["switches"]["TrendH4"] is True
    result = agent_mod.set_switch("TrendH4", False, tmp_path / "switches.json")
    assert result["ok"] is True
    data = agent_mod.lab_on_off(tmp_path / "switches.json")
    assert data["switches"]["TrendH4"] is False
    assert agent_mod.active_strategy(data) == "TrendH1"


@pytest.fixture
def server2(monkeypatch, tmp_path):
    monkeypatch.setattr(dashboard, "_http_json", lambda url, timeout=6.0: {"price": "100.0"})
    monkeypatch.setattr(dashboard, "_http_text", lambda url, timeout=6.0: "<rss><channel></channel></rss>")
    monkeypatch.setattr(dashboard.tokenstore, "TOKEN_PATH", tmp_path / "token.txt")
    monkeypatch.setattr(dashboard.tokenstore, "AUDIT_LOG", tmp_path / "audit.jsonl")
    monkeypatch.setattr(dashboard.session, "CONTROL", tmp_path / "control.json")
    monkeypatch.setattr(dashboard.session, "PID_FILE", tmp_path / "dryrun.pid")
    monkeypatch.setattr(dashboard, "RISK_STATE", tmp_path / "risk_state.json")
    monkeypatch.setattr(dashboard, "PROTECTION_STATE", tmp_path / "protection_state.json")
    monkeypatch.setattr(dashboard, "DECISIONS_DB", tmp_path / "missing.sqlite")
    trades = make_trades_db(tmp_path / "trades.sqlite")
    monkeypatch.setattr(dashboard, "TRADES_DB", trades)
    monkeypatch.setattr(dashboard, "PROPOSALS_DB", tmp_path / "proposals.sqlite")
    monkeypatch.setattr(dashboard, "AGENT_STATE_PATH", tmp_path / "agent_state.json")
    monkeypatch.setattr(dashboard, "STRATEGY_SWITCHES", tmp_path / "switches.json")
    monkeypatch.setattr(dashboard, "PROTECTION_CONFIG", tmp_path / "protection.json")
    (tmp_path / "protection.json").write_text(
        json.dumps({"max_daily_loss_pct": 0.02, "max_drawdown_pct": 0.15, "max_stake_pct": 0.2}),
        encoding="utf-8",
    )
    monkeypatch.setattr(dashboard.equity_history, "HISTORY_PATH", tmp_path / "history.jsonl")
    monkeypatch.setattr(dashboard, "context_overview", lambda **kwargs: {"available": True, "sources": []})
    monkeypatch.setattr(dashboard, "_paper_wallet", lambda: 1000.0)
    (tmp_path / "reports").mkdir(exist_ok=True)
    lab_file = tmp_path / "reports" / "strategy_lab.json"
    lab_file.write_text(
        json.dumps(
            {
                "generated_at": "2026-12-11T00:00:00+00:00",
                "fee_rate_per_side": 0.0015,
                "strategies": {
                    "TrendH4": {
                        "label": "Trend 4h",
                        "metrics": {"trades": 5, "total_return_pct": 1.0, "profit_factor": 1.1,
                                    "max_drawdown_pct": 2.0, "win_rate": 0.4},
                        "equity_curve": [{"ts": "2026-01-01T00:00:00+00:00", "equity": 10000.0}],
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(dashboard, "LAB_PATH", lab_file)
    monkeypatch.setattr(agent_mod, "ROOT", tmp_path)
    instance = dashboard.make_server(port=0, token="test-token")
    thread = threading.Thread(target=instance.serve_forever, daemon=True)
    thread.start()
    yield instance
    instance.shutdown()
    instance.server_close()


def _base2(server) -> str:
    return f"http://127.0.0.1:{server.server_address[1]}"


def _post(base: str, route: str, payload: dict, token: str = "test-token") -> dict:
    request = urllib.request.Request(
        base + route,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "X-Nottra-Token": token},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def test_new_apis_answer_and_degrade(server2):
    base = _base2(server2)
    for route in ("/api/positions", "/api/risk-bars", "/api/decisions-log", "/api/charts",
                  "/api/agent", "/api/agent-memory", "/api/limits", "/api/health", "/api/strategies"):
        with urllib.request.urlopen(base + route, timeout=20) as response:
            assert response.status == 200, route
            json.loads(response.read().decode("utf-8"))
    with urllib.request.urlopen(base + "/api/positions", timeout=20) as response:
        payload = json.loads(response.read().decode("utf-8"))
    assert payload["available"] is True
    assert payload["count"] == 1
    with urllib.request.urlopen(base + "/api/health", timeout=20) as response:
        health = json.loads(response.read().decode("utf-8"))
    assert "message" in health
    for route in ("/api/export/decisions.csv", "/api/export/equity.csv"):
        with urllib.request.urlopen(base + route, timeout=20) as response:
            assert response.status == 200
            body = response.read().decode("utf-8")
            assert "ts" in body.splitlines()[0]


def test_strategy_switch_needs_token(server2):
    base = _base2(server2)
    with pytest.raises(urllib.error.HTTPError) as error:
        _post(base, "/api/strategy-switch", {"name": "TrendH4", "on": False}, token="wrong")
    assert error.value.code == 401
    result = _post(base, "/api/strategy-switch", {"name": "TrendH4", "on": False})
    assert result["ok"] is True
    with urllib.request.urlopen(base + "/api/strategies", timeout=20) as response:
        payload = json.loads(response.read().decode("utf-8"))
    assert payload["switches"]["TrendH4"] is False


def test_limit_post_needs_token_and_confirmation(server2):
    base = _base2(server2)
    with pytest.raises(urllib.error.HTTPError) as error:
        _post(base, "/api/limits", {"max_daily_loss_pct": 5, "confirm": True}, token="wrong")
    assert error.value.code == 401
    with pytest.raises(urllib.error.HTTPError) as error:
        _post(base, "/api/limits", {"max_daily_loss_pct": 5, "confirm": False})
    assert error.value.code == 400
    result = _post(base, "/api/limits", {"max_daily_loss_pct": 5, "confirm": True})
    assert result["ok"] is True
    with urllib.request.urlopen(base + "/api/limits", timeout=20) as response:
        payload = json.loads(response.read().decode("utf-8"))
    assert payload["max_daily_loss_pct"] == pytest.approx(5.0)


def test_agent_decide_post_approves_and_rejects(server2, tmp_path):
    log = agent_mod.ProposalLog(tmp_path / "proposals.sqlite")
    try:
        first = log.record(
            agent_mod.Proposal(
                ts=NOW.isoformat(), action="open", pair="BTC/USDT", strategy="TrendH4",
                size_pct=0.2, price=100.0, reason="test", consensus=2,
                consensus_needed=2, status="pending",
            )
        )
        second = log.record(
            agent_mod.Proposal(
                ts=NOW.isoformat(), action="open", pair="BTC/USDT", strategy="TrendH4",
                size_pct=0.2, price=100.0, reason="test", consensus=2,
                consensus_needed=2, status="pending",
            )
        )
    finally:
        log.close()
    base = _base2(server2)
    with pytest.raises(urllib.error.HTTPError) as error:
        _post(base, "/api/agent-decide", {"id": first, "approved": True}, token="wrong")
    assert error.value.code == 401
    approved = _post(base, "/api/agent-decide", {"id": first, "approved": True})
    assert approved["proposal"]["status"] == "executed"
    rejected = _post(base, "/api/agent-decide", {"id": second, "approved": False, "reason": "no thanks"})
    assert rejected["proposal"]["status"] == "rejected"
    assert rejected["proposal"]["reject_reason"] == "no thanks"


def test_page_mentions_new_controls(server2):
    with urllib.request.urlopen(_base2(server2) + "/", timeout=10) as response:
        body = response.read().decode("utf-8")
    for needle in ("Posizioni aperte", "Agente — proposte con spiegazione (Block 32)", "Limiti di rischio (token + conferma)", "Registro decisioni",
                   "Scarica decisioni CSV", "ultimo aggiornamento", "Salute del processo"):
        assert needle in body, needle
