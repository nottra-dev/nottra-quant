"""Blocco 67: agente autonomo in paper e limiti di sicurezza."""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

import pytest

import nottra_quant.autonomous as auto
import nottra_quant.dashboard as dashboard
from nottra_quant.autonomous import AutonomousAgent, AutonomousConfig, daily_signals, load_config

TS = "2026-12-24T10:00:00+00:00"


def _write(path: Path, payload: dict) -> Path:
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _make_agent(tmp_path: Path, cfg: dict, mode: str = "paper") -> AutonomousAgent:
    config_path = tmp_path / "config.json"
    _write(config_path, {"paper_only": True, "starting_capital": 10000.0, **cfg})
    mode_path = tmp_path / "paper.json"
    _write(mode_path, {"mode": mode, "dry_run": mode != "live"})
    return AutonomousAgent(
        config_path=config_path,
        state_path=tmp_path / "state.json",
        account_path=tmp_path / "account.json",
        decisions_path=tmp_path / "decisions.jsonl",
        mode_config_path=mode_path,
    )


def _buy(pair: str = "AAA", price: float = 100.0) -> dict:
    return {pair: {"action": "buy", "reason": "rottura del massimo 20", "numbers": {"prezzo": price}}}


def test_project_config_is_safe():
    cfg = load_config(Path("configs/autonomous.json"))
    assert cfg.paper_only is True
    assert 0 < cfg.max_risk_per_trade <= 0.02
    assert 1 <= cfg.max_positions <= 10
    assert 0 < cfg.max_daily_loss_pct <= 0.10


def test_bad_config_values_are_clamped(tmp_path):
    p = tmp_path / "bad.json"
    _write(p, {"paper_only": True, "max_risk_per_trade": 5.0, "max_positions": 99,
               "max_daily_loss_pct": 0.9, "fee_rate": 0.5, "slippage_level": "boh"})
    cfg = load_config(p)
    assert cfg.max_risk_per_trade == 0.02
    assert cfg.max_positions == 10
    assert cfg.max_daily_loss_pct == 0.10
    assert cfg.fee_rate == 0.01
    assert cfg.slippage_level == "medium"


def test_refuses_live_mode(tmp_path):
    agent = _make_agent(tmp_path, {"max_positions": 3}, mode="live")
    res = agent.start(TS)
    assert res["ok"] is False and res["blocked"] is True
    out = agent.cycle(_buy(), {"AAA": 100.0}, TS)
    assert out["ok"] is False and out["ran"] is False and out["blocked"] is True
    assert len(agent.account.state.positions) == 0
    assert out["status"]["state"] == "Bloccato"
    assert agent.restart(TS)["ok"] is False


def test_refuses_paper_only_false(tmp_path):
    agent = _make_agent(tmp_path, {"paper_only": False})
    assert agent.start(TS)["ok"] is False
    assert agent.cycle(_buy(), {"AAA": 100.0}, TS)["blocked"] is True
    assert not agent.account.state.positions


def test_opens_position_with_stop_target_risk_and_reason(tmp_path):
    agent = _make_agent(tmp_path, {"max_risk_per_trade": 0.005, "max_positions": 3,
                                   "stop_pct": 0.08, "take_profit_pct": 0.20})
    assert agent.start(TS)["ok"] is True
    out = agent.cycle(_buy(price=100.0), {"AAA": 100.0}, TS)
    assert out["ran"] is True and out["halted"] is False
    pos = agent.account.state.positions[0]
    assert pos.pair == "AAA"
    assert pos.stop_price == pytest.approx(92.0)
    assert pos.take_price == pytest.approx(120.0)
    # rischio a stop ~ 0,5% del patrimonio paper
    risk_usd = pos.amount * (pos.entry_price - pos.stop_price)
    assert risk_usd == pytest.approx(50.0, rel=0.02)
    actions = [d for d in agent.state["decisions"] if d["action"] == "apri"]
    assert actions and "stop" in actions[0]["reason"] and "0.50%" in actions[0]["reason"]
    assert actions[0]["numbers"]["stop"] == 92.0
    lines = (tmp_path / "decisions.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert json.loads(lines[-1])["paper_only"] is True


def test_max_positions_limit(tmp_path):
    agent = _make_agent(tmp_path, {"max_positions": 2, "stop_pct": 0.08})
    agent.start(TS)
    signals = {s: {"action": "buy", "reason": "test", "numbers": {}} for s in ("AAA", "BBB", "CCC")}
    agent.cycle(signals, {"AAA": 100.0, "BBB": 100.0, "CCC": 100.0}, TS)
    assert len(agent.account.state.positions) == 2
    skipped = [d for d in agent.state["decisions"] if d["action"] == "nessuna azione"]
    assert skipped and "massimo 2" in skipped[0]["reason"]


def test_daily_loss_limit_closes_and_stops(tmp_path):
    agent = _make_agent(tmp_path, {
        "max_risk_per_trade": 0.02, "max_positions": 1, "max_daily_loss_pct": 0.005,
        "stop_pct": 0.08, "max_stake_pct": 0.5,
    })
    agent.start(TS)
    agent.cycle(_buy(price=100.0), {"AAA": 100.0}, TS)
    assert len(agent.account.state.positions) == 1
    out = agent.cycle({}, {"AAA": 96.5}, "2026-12-24T11:00:00+00:00")
    assert out["halted"] is True
    assert out["status"]["state"] == "Fermo"
    assert len(agent.account.state.positions) == 0
    assert agent.account.state.trades[-1].exit_reason == "daily_loss_stop"
    assert "perdita giornaliera" in (agent.state["halt_reason"] or "").lower()
    # fermo: un nuovo segnale non apre nulla
    out2 = agent.cycle(_buy(price=96.5), {"AAA": 96.5}, "2026-12-24T12:00:00+00:00")
    assert out2["ran"] is False and not agent.account.state.positions
    # il nuovo giorno da solo non riapre: serve Riavvia
    out3 = agent.cycle(_buy(price=96.5), {"AAA": 96.5}, "2026-12-25T12:00:00+00:00")
    assert out3["ran"] is False and not agent.account.state.positions
    assert agent.restart("2026-12-25T12:05:00+00:00")["ok"] is True
    out4 = agent.cycle(_buy(price=96.5), {"AAA": 96.5}, "2026-12-25T12:10:00+00:00")
    assert out4["ran"] is True and len(agent.account.state.positions) == 1


def test_stop_and_restart(tmp_path):
    agent = _make_agent(tmp_path, {"max_positions": 3})
    agent.start(TS)
    res = agent.stop(ts="2026-12-24T10:05:00+00:00")
    assert res["ok"] and res["status"]["state"] == "Fermo"
    out = agent.cycle(_buy(), {"AAA": 100.0}, "2026-12-24T10:10:00+00:00")
    assert out["ran"] is False and not agent.account.state.positions
    assert agent.start("2026-12-24T10:11:00+00:00")["ok"] is False  # deve prima riavviare
    assert agent.restart("2026-12-24T10:12:00+00:00")["ok"] is True
    out = agent.cycle(_buy(), {"AAA": 100.0}, "2026-12-24T10:13:00+00:00")
    assert out["ran"] is True and len(agent.account.state.positions) == 1


def test_stop_and_target_exit_recorded(tmp_path):
    agent = _make_agent(tmp_path, {"max_positions": 1, "stop_pct": 0.08, "take_profit_pct": 0.20})
    agent.start(TS)
    agent.cycle(_buy(price=100.0), {"AAA": 100.0}, TS)
    out = agent.cycle({}, {"AAA": 121.0}, "2026-12-24T11:00:00+00:00")
    closes = [d for d in agent.state["decisions"] if d["action"] == "chiudi"]
    assert closes and "target" in closes[0]["reason"]
    assert out["status"]["account"]["trades_count"] == 1


def test_every_cycle_is_explained(tmp_path):
    agent = _make_agent(tmp_path, {"max_positions": 3})
    agent.start(TS)
    agent.cycle({}, {}, "2026-12-24T10:30:00+00:00")
    last = agent.state["decisions"][-1]
    assert last["action"] == "nessuna azione" and "nessuna operazione" in last["reason"]


def test_daily_signals_breakout_and_stale(tmp_path):
    rows = ["date,open,high,low,close,volume"]
    start = date.today() - timedelta(days=39)
    close = 100.0
    for i in range(40):
        d = (start + timedelta(days=i)).isoformat() + "T00:00:00Z"
        rows.append(f"{d},{close},{close + 1},{close - 1},{close},1000")
    base = tmp_path / "AAA.csv"
    base.write_text("\n".join(rows) + "\n", encoding="utf-8")
    sig, prices = daily_signals(tmp_path, AutonomousConfig())
    assert prices["AAA"] == pytest.approx(100.0)
    if sig["AAA"]["action"] == "buy":
        assert ">=" in sig["AAA"]["reason"]
    else:
        assert sig["AAA"]["action"] == "hold"
    # ultima chiusura sopra il massimo delle 20 sedute precedenti -> buy
    last = rows[-1].split(",")
    rows[-1] = ",".join([last[0], "105", "121", "104", "120", "1000"])
    base.write_text("\n".join(rows) + "\n", encoding="utf-8")
    sig2, _ = daily_signals(tmp_path, AutonomousConfig())
    assert sig2["AAA"]["action"] == "buy"
    assert "massimo" in sig2["AAA"]["reason"]


def test_dashboard_autonomous_endpoints(tmp_path, monkeypatch):
    monkeypatch.setattr(auto, "CONFIG_PATH", Path("configs/autonomous.json"))
    monkeypatch.setattr(auto, "STATE_PATH", tmp_path / "state.json")
    monkeypatch.setattr(auto, "ACCOUNT_PATH", tmp_path / "account.json")
    monkeypatch.setattr(auto, "DECISIONS_PATH", tmp_path / "decisions.jsonl")
    monkeypatch.setattr(auto, "MODE_CONFIG", _write(tmp_path / "paper.json", {"mode": "paper"}))
    server = dashboard.make_server(port=0, token="t67", start_live_feed=False)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with urllib.request.urlopen(base + "/api/autonomous", timeout=10) as r:
            assert r.status == 200
            data = json.loads(r.read().decode("utf-8"))
        assert data["paper_only"] is True
        assert data["state"] in ("Spento", "Attivo", "Fermo", "Bloccato")
        assert data["limits"]["max_positions"] >= 1
        # senza token il comando viene rifiutato
        req = urllib.request.Request(base + "/api/autonomous-action", data=b'{"action":"start"}',
                                     headers={"Content-Type": "application/json"}, method="POST")
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(req, timeout=10)
        assert exc.value.code == 401
        # con token: avvio e stop dell'agente paper
        for action in ("start", "stop"):
            req = urllib.request.Request(
                base + "/api/autonomous-action",
                data=json.dumps({"action": action}).encode(),
                headers={"Content-Type": "application/json", "X-Nottra-Token": "t67"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10) as r:
                assert r.status == 200
                res = json.loads(r.read().decode("utf-8"))
            assert res["ok"] is True
        with urllib.request.urlopen(base + "/api/autonomous", timeout=10) as r:
            data = json.loads(r.read().decode("utf-8"))
        assert data["state"] == "Fermo"
    finally:
        server.shutdown()
        server.server_close()
