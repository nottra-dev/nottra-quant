"""Dashboard and session tests: price reserve, risk state, registry, HTTP, buttons."""

import json
import sqlite3
import sys
import threading
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

import pytest

from nottra_quant import dashboard, session
from nottra_quant.decisions import DecisionLog
from nottra_quant.protection import ProtectionGuard, ProtectionLimits

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def test_coinbase_answer_is_used(monkeypatch):
    monkeypatch.setattr(dashboard, "_http_json", lambda url, timeout=6.0: {"price": "101.50"})
    payload = dashboard.live_price()
    assert payload["available"] is True
    assert payload["source"] == "coinbase"
    assert payload["price"] == pytest.approx(101.5)


def test_kraken_takes_over_when_coinbase_fails(monkeypatch):
    def fake(url, timeout=6.0):
        if "coinbase" in url:
            raise TimeoutError("coinbase down")
        return {"result": {"XXBTZUSD": {"c": ["102.25", "1"]}, "last": 1}}

    monkeypatch.setattr(dashboard, "_http_json", fake)
    payload = dashboard.live_price()
    assert payload["source"] == "kraken"
    assert payload["price"] == pytest.approx(102.25)
    assert "coinbase" in payload["errors"]


def test_both_sources_down_says_non_disponibile(monkeypatch):
    def fake(url, timeout=6.0):
        raise TimeoutError("no network")

    monkeypatch.setattr(dashboard, "_http_json", fake)
    payload = dashboard.live_price()
    assert payload["available"] is False
    assert payload["source"] == "non disponibile"
    assert payload["price"] is None


def test_feed_parsing_reads_rss_items():
    xml = (
        '<?xml version="1.0"?><rss><channel>'
        "<item><title>Bitcoin moves</title><link>https://example.org/a</link>"
        "<pubDate>Wed, 10 Dec 2026 10:00:00 GMT</pubDate></item>"
        "<item><title>Second</title><link>https://example.org/b</link></item>"
        "</channel></rss>"
    )
    items = dashboard.parse_feed(xml, "CoinDesk")
    assert [item["title"] for item in items] == ["Bitcoin moves", "Second"]
    assert items[0]["link"] == "https://example.org/a"
    assert items[0]["published_ts"] > 0


def test_news_keeps_items_and_reports_the_broken_feed(monkeypatch):
    dashboard._news_cache.update({"at": 0.0, "payload": None})

    def fake(url, timeout=6.0):
        if "coindesk" in url:
            return "<rss><channel><item><title>A</title><link>x</link></item></channel></rss>"
        raise TimeoutError("feed down")

    monkeypatch.setattr(dashboard, "_http_text", fake)
    payload = dashboard.news(ttl=0)
    assert payload["available"] is True
    assert payload["items"][0]["title"] == "A"
    assert "Cointelegraph" in payload["errors"]


def test_registry_reads_refusals_and_decisions(tmp_path):
    path = tmp_path / "decisions.sqlite"
    log = DecisionLog(path)
    try:
        log.record(NOW, "BTC/USDT", "enter", 100.0, {}, "entry rule matched")
        log.record_protection(NOW, "BTC/USDT", "kill_switch", "drawdown 16.00% >= 15.00%")
    finally:
        log.close()
    payload = dashboard.registry(path)
    assert payload["available"] is True
    assert payload["protection_events"][0]["limit_name"] == "kill_switch"
    assert payload["decisions"][0]["reason"] == "entry rule matched"


def test_registry_without_a_database_says_so(tmp_path):
    payload = dashboard.registry(tmp_path / "missing.sqlite")
    assert payload["available"] is False
    assert "no decision log" in payload["reason"]


def test_risk_state_merges_wallet_and_guard_state(tmp_path, monkeypatch):
    trades = tmp_path / "trades.sqlite"
    connection = sqlite3.connect(trades)
    connection.execute("create table trades (close_date text, close_profit_abs real)")
    connection.execute("insert into trades values ('2026-12-10', -50.0)")
    connection.execute("insert into trades values ('2026-12-11', 20.0)")
    connection.commit()
    connection.close()
    state = tmp_path / "protection_state.json"
    state.write_text(
        json.dumps(
            {
                "peak_equity": 1100.0,
                "last_equity": 970.0,
                "halted": True,
                "halt_reason": "drawdown 16.00% >= 15.00%",
                "day": "2026-12-11",
                "day_start_equity": 1000.0,
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(dashboard, "TRADES_DB", trades)
    monkeypatch.setattr(dashboard, "_paper_wallet", lambda: 1000.0)
    out = tmp_path / "risk_state.json"
    payload = dashboard.risk_state(state_path=state, out_path=out)
    assert payload["equity"] == pytest.approx(970.0)
    assert payload["drawdown_pct"] == pytest.approx(11.8181, abs=1e-3)
    assert payload["daily_loss_pct"] == pytest.approx(3.0)
    assert payload["halted"] is True
    assert json.loads(out.read_text(encoding="utf-8"))["halted"] is True


def test_regime_says_non_disponibile_without_candles(tmp_path):
    payload = dashboard.market_regime(data_dir=tmp_path)
    assert payload["available"] is False
    assert "no cached candles" in payload["reason"]


def test_guard_blocks_when_the_session_is_paused(tmp_path):
    protection = ProtectionGuard(ProtectionLimits(), tmp_path / "state.json")
    block = protection.gate(10_000, NOW, paused=True)
    assert block is not None
    assert block.limit == "paused"


def test_pause_and_resume_write_the_control_file(tmp_path):
    control = tmp_path / "control.json"
    assert session.is_paused(control) is False
    assert session.set_paused(True, "test pause", control).startswith("session paused")
    assert session.is_paused(control) is True
    assert session.control_state(control)["reason"] == "test pause"
    session.set_paused(False, "", control)
    assert session.is_paused(control) is False


def test_stop_without_a_process_says_not_running(tmp_path):
    assert session.stop(tmp_path / "missing.pid") == "not running"


def test_start_refuses_when_paused(tmp_path, monkeypatch):
    control = tmp_path / "control.json"
    control.write_text('{"paused": true}', encoding="utf-8")
    monkeypatch.setattr(session, "CONTROL", control)
    message = session.start(tmp_path / "pid", tmp_path / "log")
    assert "paused" in message


def test_server_refuses_a_public_host():
    with pytest.raises(ValueError, match="127.0.0.1"):
        dashboard.make_server(host="0.0.0.0", port=0)


@pytest.fixture
def server(monkeypatch, tmp_path):
    monkeypatch.setattr(dashboard, "_http_json", lambda url, timeout=6.0: {"price": "100.0"})
    monkeypatch.setattr(dashboard, "_http_text", lambda url, timeout=6.0: "<rss><channel></channel></rss>")
    monkeypatch.setattr(dashboard.tokenstore, "TOKEN_PATH", tmp_path / "dashboard_token.txt")
    monkeypatch.setattr(dashboard.tokenstore, "AUDIT_LOG", tmp_path / "dashboard_audit.jsonl")
    monkeypatch.setattr(dashboard.session, "CONTROL", tmp_path / "control.json")
    monkeypatch.setattr(dashboard.session, "PID_FILE", tmp_path / "dryrun.pid")
    monkeypatch.setattr(dashboard, "RISK_STATE", tmp_path / "risk_state.json")
    monkeypatch.setattr(dashboard, "PROTECTION_STATE", tmp_path / "protection_state.json")
    monkeypatch.setattr(dashboard, "DECISIONS_DB", tmp_path / "missing.sqlite")
    monkeypatch.setattr(dashboard, "TRADES_DB", tmp_path / "missing_trades.sqlite")
    monkeypatch.setattr(dashboard.equity_history, "HISTORY_PATH", tmp_path / "equity_history.jsonl")
    fake_context = {
        "available": True,
        "fetched_at": "2026-12-11T00:00:00+00:00",
        "sources": [
            {
                "name": "Fear & Greed Index",
                "available": True,
                "status": "ok",
                "value": {"value": 33, "classification": "Fear"},
                "fetched_at": "2026-12-11T00:00:00+00:00",
                "latency_ms": 120.0,
                "attempts": 1,
                "source_ts": None,
                "errors": {},
            }
        ],
    }
    monkeypatch.setattr(dashboard, "context_overview", lambda **kwargs: fake_context)
    instance = dashboard.make_server(port=0, token="test-token")
    thread = threading.Thread(target=instance.serve_forever, daemon=True)
    thread.start()
    yield instance
    instance.shutdown()
    instance.server_close()


def _base(server) -> str:
    return f"http://127.0.0.1:{server.server_address[1]}"


def test_page_has_the_warning_and_the_apis_answer(server):
    base = _base(server)
    with urllib.request.urlopen(base + "/", timeout=10) as response:
        body = response.read().decode("utf-8")
        assert response.status == 200
        assert "does not predict the future" in body
        assert "simulated" in body
    routes = (
        "/api/price", "/api/risk", "/api/regime", "/api/registry", "/api/news",
        "/api/status", "/api/trends", "/api/context", "/api/context-note",
        "/api/supervisor", "/api/equity-history?window=all",
    )
    for route in routes:
        with urllib.request.urlopen(base + route, timeout=20) as response:
            assert response.status == 200
            json.loads(response.read().decode("utf-8"))
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(base + "/api/nothing", timeout=10)
    assert error.value.code == 404


def test_buttons_call_the_real_command(server, monkeypatch):
    seen = {}
    monkeypatch.setattr(
        dashboard,
        "run_action",
        lambda action: seen.setdefault("action", action) and {"code": 0, "output": "ok", "action": action},
    )
    request = urllib.request.Request(
        _base(server) + "/api/action",
        data=json.dumps({"action": "pause"}).encode(),
        headers={"Content-Type": "application/json", "X-Nottra-Token": "test-token"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        assert response.status == 200
        payload = json.loads(response.read().decode("utf-8"))
    assert seen["action"] == "pause"
    assert payload["code"] == 0


def test_an_unknown_button_is_rejected(server):
    request = urllib.request.Request(
        _base(server) + "/api/action",
        data=json.dumps({"action": "rm -rf"}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(request, timeout=10)
    assert error.value.code == 400



def test_restart_archives_the_old_protection_state(tmp_path):
    state = tmp_path / "protection_state.json"
    state.write_text('{"peak_equity": 1.0}', encoding="utf-8")
    archived = session.reset_protection_state(state)
    assert archived is not None
    assert Path(archived).exists()
    assert not state.exists()
    assert session.reset_protection_state(state) is None


def test_reading_needs_no_token_but_a_command_does(server):
    base = _base(server)
    with urllib.request.urlopen(base + "/api/status", timeout=10) as response:
        assert response.status == 200
    request = urllib.request.Request(
        base + "/api/action",
        data=json.dumps({"action": "pause"}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(request, timeout=10)
    assert error.value.code == 401


def test_wrong_token_is_401_and_the_attempt_is_logged(server, tmp_path):
    request = urllib.request.Request(
        _base(server) + "/api/action",
        data=json.dumps({"action": "stop"}).encode(),
        headers={"Content-Type": "application/json", "X-Nottra-Token": "wrong-token-value"},
        method="POST",
    )
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(request, timeout=10)
    assert error.value.code == 401
    audit = tmp_path / "dashboard_audit.jsonl"
    assert audit.exists()
    text = audit.read_text(encoding="utf-8")
    assert "action_denied" in text
    assert "wrong-token-value" not in text
    assert "test-token" not in text


def test_token_in_the_body_also_works(server, monkeypatch):
    monkeypatch.setattr(
        dashboard, "run_action",
        lambda action: {"code": 0, "output": "ok", "action": action},
    )
    request = urllib.request.Request(
        _base(server) + "/api/action",
        data=json.dumps({"action": "pause", "token": "test-token"}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        assert response.status == 200


def test_equity_history_route_without_history(tmp_path, server):
    payload = dashboard.equity_history.load_history("all")
    assert payload["available"] is False
    base = _base(server)
    with urllib.request.urlopen(base + "/api/equity-history?window=7d", timeout=10) as response:
        body = json.loads(response.read().decode("utf-8"))
    assert body["available"] is False
    assert body["reason"] == "nessuno storico"


def test_equity_history_route_with_points(server):
    dashboard.equity_history.record_point(1000.0, 1000.0, min_interval_seconds=0)
    with urllib.request.urlopen(_base(server) + "/api/equity-history?window=all", timeout=10) as response:
        body = json.loads(response.read().decode("utf-8"))
    assert body["available"] is True
    assert body["points"] == 1


def test_unknown_history_window_is_400(server):
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(_base(server) + "/api/equity-history?window=year", timeout=10)
    assert error.value.code == 400


def test_context_note_without_measurement_says_so(server, tmp_path):
    payload = dashboard.comparison_note(tmp_path / "comparison.md")
    assert payload["available"] is False
    assert "non disponibile" in payload["text"]


def test_context_note_reads_the_verdict_line(tmp_path):
    target = tmp_path / "comparison.md"
    target.write_text("# t\n\n**Verdict: the context gate did not improve it.**\n", encoding="utf-8")
    payload = dashboard.comparison_note(target)
    assert payload["available"] is True
    assert "did not improve" in payload["text"]


def test_token_file_is_created_with_mode_600(tmp_path, monkeypatch):
    # POSIX permission bits exist only on POSIX; Windows reports 0o666-ish
    # modes regardless of chmod, so the bit check is skipped there.
    if sys.platform.startswith("win"):
        pytest.skip("POSIX file modes are not available on Windows")
    target = tmp_path / "dashboard_token.txt"
    monkeypatch.setattr(dashboard.tokenstore, "TOKEN_PATH", target)
    token = dashboard.tokenstore.ensure_token()
    assert token
    assert dashboard.tokenstore.file_mode() == 0o600
    assert dashboard.tokenstore.ensure_token() == token


def test_context_route_answers_with_sources(server):
    with urllib.request.urlopen(_base(server) + "/api/context", timeout=10) as response:
        body = json.loads(response.read().decode("utf-8"))
    assert body["available"] is True
    assert body["sources"][0]["status"] == "ok"
