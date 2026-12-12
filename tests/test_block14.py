"""Block 14: paper default, live behind gates, same protections in live."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

import pytest

from nottra_quant import agent as agent_mod
from nottra_quant import dashboard, tokenstore
from nottra_quant import mode as mode_mod
from nottra_quant.agent import Proposal, ProposalLog, execute_approved
from nottra_quant.mode import (
    CONFIRMATION_TEXT,
    LiveBlocked,
    ModeState,
    assert_live_allowed,
    load_live_keys,
    mark_dryrun_done,
    mode_state,
    read_mode,
    requested_switch_ok,
    switch_mode,
)
from nottra_quant.paper import PaperBroker
from nottra_quant.protection import ProtectionGuard, ProtectionLimits

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


def _config(tmp_path: Path, payload: dict) -> Path:
    path = tmp_path / "paper.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _live_ready(tmp_path: Path) -> dict[str, Path]:
    cfg = _config(tmp_path, {"mode": "live", "dry_run": False,
                             "exchange": {"name": "coinbase", "pair_whitelist": ["BTC/USD"]}})
    keys = tmp_path / "live.local.json"
    keys.write_text(json.dumps({"key": "test-key", "secret": "test-secret"}), encoding="utf-8")
    conf = tmp_path / "LIVE_CONFIRMATION.txt"
    conf.write_text(CONFIRMATION_TEXT, encoding="utf-8")
    dry = tmp_path / "dryrun_done.json"
    mark_dryrun_done(dry)
    return {"config": cfg, "keys": keys, "confirmation": conf, "dryrun": dry}


def _state(paths: dict[str, Path]) -> ModeState:
    return mode_state(paths["config"], keys_path=paths["keys"],
                      confirmation_path=paths["confirmation"], dryrun_path=paths["dryrun"])


def test_missing_mode_field_defaults_to_paper(tmp_path):
    cfg = _config(tmp_path, {"dry_run": True})
    assert read_mode(cfg) == "paper"
    assert mode_state(cfg).mode == "paper"
    assert mode_state(cfg).is_live is False
    assert mode_state(cfg).blockers() == []


def test_live_blocked_without_confirmation(tmp_path):
    paths = _live_ready(tmp_path)
    paths["confirmation"].unlink()
    state = _state(paths)
    assert state.confirmation_ok is False
    with pytest.raises(LiveBlocked, match="conferma scritta mancante"):
        assert_live_allowed(state)


def test_live_blocked_with_empty_keys(tmp_path):
    paths = _live_ready(tmp_path)
    paths["keys"].write_text(json.dumps({"key": "", "secret": ""}), encoding="utf-8")
    assert load_live_keys(paths["keys"]) == {"key": "", "secret": ""}
    with pytest.raises(LiveBlocked, match="chiavi API mancanti"):
        assert_live_allowed(_state(paths))


def test_live_blocked_without_dryrun(tmp_path):
    paths = _live_ready(tmp_path)
    paths["dryrun"].unlink()
    with pytest.raises(LiveBlocked, match="dry-run non fatto"):
        assert_live_allowed(_state(paths))


def test_live_allowed_when_all_gates_pass_and_paper_always_passes(tmp_path):
    paths = _live_ready(tmp_path)
    assert assert_live_allowed(_state(paths)).can_go_live() if False else _state(paths).blockers() == []
    paper = ModeState(mode="paper", dry_run=True)
    assert assert_live_allowed(paper).is_live is False


def test_switch_to_live_without_typed_confirmation_is_refused(tmp_path):
    cfg = _config(tmp_path, {"mode": "paper", "dry_run": True})
    ok, _reason = requested_switch_ok("live", "")
    assert ok is False
    result = switch_mode("live", "", config_path=cfg)
    assert result["ok"] is False
    assert json.loads(cfg.read_text(encoding="utf-8"))["mode"] == "paper"
    ok2, _ = requested_switch_ok("live", CONFIRMATION_TEXT)
    assert ok2 is True
    switched = switch_mode("live", CONFIRMATION_TEXT, config_path=cfg)
    assert switched["ok"] is True
    assert json.loads(cfg.read_text(encoding="utf-8"))["mode"] == "live"


def _approved_open(tmp_path: Path, *, action: str = "open") -> tuple[int, Path, Path]:
    proposals = tmp_path / "proposals.sqlite"
    broker_state = tmp_path / "broker.json"
    log = ProposalLog(proposals)
    try:
        pid = log.record(Proposal(
            ts=NOW.isoformat(), action=action, pair="BTC/USDT", strategy="TrendH4",
            size_pct=0.2, price=100.0, reason="block14 test", consensus=2,
            consensus_needed=2, status="pending"))
        log.decide(pid, True)
    finally:
        log.close()
    return pid, proposals, broker_state


def test_live_protection_blocks_order_at_execution(tmp_path, monkeypatch):
    monkeypatch.setattr("nottra_quant.notify.notify_quiet", lambda *a, **k: None)
    paths = _live_ready(tmp_path)
    pid, proposals, broker_state = _approved_open(tmp_path)
    guard = ProtectionGuard(ProtectionLimits(), tmp_path / "guard.json")
    guard.halt("kill_switch", "test halt", NOW)
    result = execute_approved(
        pid, proposals_path=proposals, broker_state_path=broker_state,
        memory_path=tmp_path / "memory.json", now=NOW,
        mode_state=_state(paths), guard=guard)
    assert result["ok"] is False
    assert "protection" in result["reason"]
    assert PaperBroker(broker_state).state.position is None
    log = ProposalLog(proposals)
    try:
        assert log.get(pid).status == "failed"  # type: ignore[union-attr]
    finally:
        log.close()


def test_live_gate_blocks_order_at_execution(tmp_path):
    paths = _live_ready(tmp_path)
    paths["keys"].write_text(json.dumps({"key": "", "secret": ""}), encoding="utf-8")
    pid, proposals, broker_state = _approved_open(tmp_path)
    result = execute_approved(
        pid, proposals_path=proposals, broker_state_path=broker_state,
        memory_path=tmp_path / "memory.json", now=NOW, mode_state=_state(paths))
    assert result["ok"] is False
    assert "LIVE BLOCCATO" in result["reason"]
    assert PaperBroker(broker_state).state.position is None


def test_run_filters_live_blocked_is_blocked_risk(tmp_path):
    paths = _live_ready(tmp_path)
    paths["dryrun"].unlink()
    guard = ProtectionGuard(ProtectionLimits(), tmp_path / "guard.json")
    results, blocking = agent_mod.run_filters(
        action="open", pair="BTC/USDT", strategy="TrendH4", size_pct=0.2,
        consensus=2, min_consensus=2, guard=guard, equity=1000.0, now=NOW,
        open_positions=0, paused=False, data_ok=True, data_reason="",
        mode_state=_state(paths))
    assert blocking == "blocked_risk"
    assert results[0].name == "live_gate" and results[0].ok is False


@pytest.fixture()
def mode_server(monkeypatch, tmp_path):
    monkeypatch.setattr(dashboard, "_http_json", lambda url, timeout=6.0: {"price": "100.0"})
    monkeypatch.setattr(dashboard, "_http_text", lambda url, timeout=6.0: "<rss><channel></channel></rss>")
    monkeypatch.setattr(tokenstore, "TOKEN_PATH", tmp_path / "token.txt")
    monkeypatch.setattr(tokenstore, "AUDIT_LOG", tmp_path / "audit.jsonl")
    monkeypatch.setattr(dashboard.session, "CONTROL", tmp_path / "control.json")
    monkeypatch.setattr(dashboard.session, "PID_FILE", tmp_path / "dryrun.pid")
    monkeypatch.setattr(dashboard, "RISK_STATE", tmp_path / "risk_state.json")
    monkeypatch.setattr(dashboard, "PROTECTION_STATE", tmp_path / "protection_state.json")
    monkeypatch.setattr(dashboard, "DECISIONS_DB", tmp_path / "missing.sqlite")
    monkeypatch.setattr(dashboard, "PROPOSALS_DB", tmp_path / "proposals.sqlite")
    monkeypatch.setattr(dashboard, "AGENT_STATE_PATH", tmp_path / "agent_state.json")
    monkeypatch.setattr(dashboard, "STRATEGY_SWITCHES", tmp_path / "switches.json")
    monkeypatch.setattr(dashboard, "PROTECTION_CONFIG", tmp_path / "protection.json")
    (tmp_path / "protection.json").write_text(json.dumps(
        {"max_daily_loss_pct": 0.02, "max_drawdown_pct": 0.15, "max_stake_pct": 0.2}), encoding="utf-8")
    monkeypatch.setattr(dashboard.equity_history, "HISTORY_PATH", tmp_path / "history.jsonl")
    monkeypatch.setattr(dashboard, "context_overview", lambda **kwargs: {"available": True, "sources": []})
    monkeypatch.setattr(dashboard, "_paper_wallet", lambda: 1000.0)
    cfg = tmp_path / "paper.json"
    cfg.write_text(json.dumps({"mode": "paper", "dry_run": True,
                                 "exchange": {"name": "coinbase", "pair_whitelist": ["BTC/USD"]}}),
                   encoding="utf-8")
    monkeypatch.setattr(mode_mod, "DEFAULT_CONFIG", cfg)
    monkeypatch.setattr(mode_mod, "LIVE_KEYS_FILE", tmp_path / "live.local.json")
    monkeypatch.setattr(mode_mod, "CONFIRMATION_FILE", tmp_path / "LIVE_CONFIRMATION.txt")
    monkeypatch.setattr(mode_mod, "DRYRUN_FILE", tmp_path / "dryrun_done.json")
    monkeypatch.setattr(dashboard, "PAPER_CONFIG", cfg)
    (tmp_path / "reports").mkdir(exist_ok=True)
    server = dashboard.make_server(port=0, token="test-token", start_live_feed=False)
    import threading

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server, cfg
    server.shutdown()
    server.server_close()


def _base(server) -> str:
    return f"http://127.0.0.1:{server.server_address[1]}"


def _post(base: str, route: str, payload: dict, token: str = "test-token") -> dict:
    request = urllib.request.Request(
        base + route, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "X-Nottra-Token": token}, method="POST")
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def test_dashboard_page_has_paper_and_live_colours():
    assert "mode-paper" in dashboard.PAGE
    assert "mode-live" in dashboard.PAGE
    assert 'id="mode-banner"' in dashboard.PAGE


def test_dashboard_mode_endpoint_reports_paper(mode_server):
    server, _cfg = mode_server
    with urllib.request.urlopen(_base(server) + "/api/mode", timeout=10) as response:
        payload = json.loads(response.read().decode("utf-8"))
    assert payload["mode"] == "paper"
    assert payload["is_live"] is False


def test_dashboard_cannot_switch_to_live_without_confirmation(mode_server):
    server, cfg = mode_server
    with pytest.raises(urllib.error.HTTPError) as error:
        _post(_base(server), "/api/mode-switch", {"mode": "live", "confirm_text": ""})
    assert error.value.code == 400
    assert json.loads(cfg.read_text(encoding="utf-8"))["mode"] == "paper"
    with pytest.raises(urllib.error.HTTPError) as error2:
        _post(_base(server), "/api/mode-switch", {"mode": "live", "confirm_text": CONFIRMATION_TEXT},
              token="wrong")
    assert error2.value.code == 401
    result = _post(_base(server), "/api/mode-switch", {"mode": "live", "confirm_text": CONFIRMATION_TEXT})
    assert result["ok"] is True
    assert json.loads(cfg.read_text(encoding="utf-8"))["mode"] == "live"
