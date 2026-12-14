"""Block 45: dashboard commands, one real process at a time."""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request

import pytest

from nottra_quant import dashboard
from nottra_quant.command_runner import COMMANDS, CommandRunner

TEST_COMMANDS = (
    {
        "name": "saluta",
        "label": "Saluta",
        "args": ["-c", "import time;print('riga uno');time.sleep(0.4);print('riga due')"],
        "description": "scrive due righe",
        "paper": True,
        "requires_confirmation": False,
    },
    {
        "name": "fallisce",
        "label": "Fallisce",
        "args": ["-c", "import sys;print('errore vero: file mancante');sys.exit(3)"],
        "description": "esce con errore",
        "paper": True,
        "requires_confirmation": False,
    },
    {
        "name": "progresso",
        "label": "Progresso",
        "args": ["-c", "import time;print('prima riga', flush=True);time.sleep(1.2);print('dopo la pausa', flush=True)"],
        "description": "scrive mentre gira",
        "paper": True,
        "requires_confirmation": False,
    },
    {
        "name": "lento",
        "label": "Lento",
        "args": ["-c", "import time;print('inizio');time.sleep(2.0);print('fine')"],
        "description": "dura due secondi",
        "paper": True,
        "requires_confirmation": False,
    },
)


def _runner(tmp_path, commands=TEST_COMMANDS) -> CommandRunner:
    return CommandRunner(state_dir=tmp_path / "commands", commands=commands, prefix=())


def _wait_until(predicate, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.05)
    raise AssertionError("condition not reached in time")


def test_registry_is_paper_only_and_covers_the_seven_real_functions():
    names = [row["name"] for row in COMMANDS]
    assert names == ["scan", "guardians", "weekly", "forward-paper", "lab", "feeds", "doctor"]
    assert all(row["paper"] is True for row in COMMANDS)
    assert all(row["requires_confirmation"] is False for row in COMMANDS)
    assert all(row["description"] for row in COMMANDS)
    joined = " ".join(" ".join(row["args"]) for row in COMMANDS).lower()
    assert "live" not in joined and "order" not in joined


def test_start_and_finish_show_output_duration_and_audit(tmp_path):
    runner = _runner(tmp_path)
    code, payload = runner.start("saluta", actor="tester@127.0.0.1")
    assert code == 202 and payload["ok"] is True
    _wait_until(lambda: runner.snapshot()["running"] is False)
    snapshot = runner.snapshot()
    job = snapshot["last"]
    assert job["status"] == "finito"
    assert job["exit_code"] == 0
    assert job["duration_ms"] is not None and job["duration_ms"] >= 0
    assert "riga due" in "\n".join(job["tail"])
    assert snapshot["history"][0]["outcome"] == "finito"
    assert snapshot["history"][0]["actor"] == "tester@127.0.0.1"
    assert (tmp_path / "commands" / "audit.jsonl").exists()


def test_second_command_is_refused_with_the_running_name(tmp_path):
    runner = _runner(tmp_path)
    assert runner.start("lento")[0] == 202
    code, payload = runner.start("saluta")
    assert code == 409
    assert payload["error"] == "in corso: Lento"
    snapshot = runner.snapshot()
    assert snapshot["running"] is True
    assert snapshot["current"]["command"] == "lento"
    _wait_until(lambda: runner.snapshot()["running"] is False)


def test_output_streams_while_the_command_runs(tmp_path):
    runner = _runner(tmp_path)
    assert runner.start("progresso")[0] == 202
    _wait_until(lambda: "prima riga" in runner.snapshot()["current"]["tail"], timeout=8)
    early = runner.snapshot()["current"]["tail"]
    assert "prima riga" in early
    assert "dopo la pausa" not in early
    _wait_until(lambda: runner.snapshot()["running"] is False)
    late = runner.snapshot()["last"]["tail"]
    assert "dopo la pausa" in late


def test_failed_command_keeps_the_real_error_text(tmp_path):
    runner = _runner(tmp_path)
    assert runner.start("fallisce")[0] == 202
    _wait_until(lambda: runner.snapshot()["running"] is False)
    job = runner.snapshot()["last"]
    assert job["status"] == "fallito"
    assert job["exit_code"] == 3
    assert "errore vero: file mancante" in job["error"]
    assert "errore vero: file mancante" in "\n".join(job["tail"])


def test_audit_survives_a_restart_and_supports_filters(tmp_path):
    first = _runner(tmp_path)
    first.start("saluta")
    _wait_until(lambda: first.snapshot()["running"] is False)
    first.start("fallisce")
    _wait_until(lambda: first.snapshot()["running"] is False)
    restarted = _runner(tmp_path)
    everything = restarted.snapshot()
    assert len(everything["history"]) == 2
    only_failed = restarted.snapshot(outcome="fallito")
    assert len(only_failed["history"]) == 1
    assert only_failed["history"][0]["command"] == "fallisce"
    only_saluta = restarted.snapshot(command="saluta")
    assert len(only_saluta["history"]) == 1
    assert only_saluta["history"][0]["outcome"] == "finito"


def test_a_job_left_running_becomes_interrotto_after_restart(tmp_path):
    state_dir = tmp_path / "commands"
    state_dir.mkdir(parents=True)
    state = {
        "current": {
            "id": "20260101T000000-dead00",
            "command": "scan",
            "label": "Scansione",
            "status": "in corso",
            "started_at": "2026-01-01T00:00:00+00:00",
            "ended_at": None,
            "duration_ms": None,
            "exit_code": None,
            "error": "",
            "actor": "tester@127.0.0.1",
            "log": str(state_dir / "logs" / "missing.log"),
        },
        "last": None,
    }
    (state_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")
    runner = _runner(tmp_path)
    snapshot = runner.snapshot()
    assert snapshot["running"] is False
    assert snapshot["current"] is None
    assert snapshot["last"]["status"] == "interrotto"
    assert "interrotto" in snapshot["last"]["error"]
    assert snapshot["history"][0]["outcome"] == "interrotto"
    # The next start is allowed: the button is not stuck.
    assert runner.start("saluta")[0] == 202
    _wait_until(lambda: runner.snapshot()["running"] is False)


def test_a_command_that_could_touch_real_money_cannot_start(tmp_path):
    guarded = (
        {"name": "compra", "label": "Compra", "args": ["-c", "print('no')"],
         "description": "danaro vero", "paper": False, "requires_confirmation": True},
        {"name": "conferma", "label": "Conferma", "args": ["-c", "print('ok')"],
         "description": "chiede conferma", "paper": True, "requires_confirmation": True},
    )
    runner = _runner(tmp_path, guarded)
    assert runner.start("compra")[0] == 403
    code, payload = runner.start("conferma")
    assert code == 400 and "conferma" in payload["error"]
    code, _ = runner.start("conferma", confirm_text="conferma")
    assert code == 202
    _wait_until(lambda: runner.snapshot()["running"] is False)


def test_http_api_starts_refuses_and_lists(tmp_path):
    runner = _runner(tmp_path)
    server = dashboard.make_server(
        port=0, token="test-token", start_live_feed=False, command_runner=runner
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with urllib.request.urlopen(base + "/api/commands", timeout=10) as response:
            body = json.loads(response.read())
        assert response.status == 200
        assert [row["name"] for row in body["commands"]] == [row["name"] for row in TEST_COMMANDS]
        assert body["paper_only"] is True

        def post(command, token="test-token"):
            headers = {"Content-Type": "application/json"}
            if token:
                headers["X-Nottra-Token"] = token
            request = urllib.request.Request(
                base + "/api/commands/start",
                data=json.dumps({"command": command}).encode(),
                headers=headers,
                method="POST",
            )
            try:
                with urllib.request.urlopen(request, timeout=10) as response:
                    return response.status, json.loads(response.read())
            except urllib.error.HTTPError as error:
                return error.code, json.loads(error.read())

        assert post("lento", token="")[0] == 401
        assert post("rm -rf")[0] == 400
        code, payload = post("lento")
        assert code == 202 and payload["job"]["command"] == "lento"
        code, payload = post("saluta")
        assert code == 409 and payload["error"] == "in corso: Lento"

        with urllib.request.urlopen(base + "/api/commands?outcome=finito", timeout=10) as response:
            filtered = json.loads(response.read())
        assert filtered["filters"]["outcome"] == "finito"
        _wait_until(lambda: runner.snapshot()["running"] is False)
        with urllib.request.urlopen(base + "/api/commands", timeout=10) as response:
            after = json.loads(response.read())
        assert after["history"][0]["outcome"] == "finito"
    finally:
        server.shutdown()
        server.server_close()


def test_dashboard_binds_loopback_only_and_shows_the_section():
    with pytest.raises(ValueError, match="127.0.0.1"):
        dashboard.make_server(host="0.0.0.0", port=0, start_live_feed=False)
    page = dashboard.PAGE
    assert 'id="comandi"' in page
    assert "in corso: " in page
    assert "paper/commands/audit.jsonl" in page
    assert "new EventSource(\"/api/commands/events\")" in page
    assert 'id="cmd-filter-command"' in page and 'id="cmd-filter-outcome"' in page


def test_events_stream_sends_a_snapshot(tmp_path):
    runner = _runner(tmp_path)
    server = dashboard.make_server(
        port=0, token="test-token", start_live_feed=False, command_runner=runner
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with urllib.request.urlopen(base + "/api/commands/events", timeout=10) as response:
            assert response.status == 200
            assert response.headers.get("Content-Type", "").startswith("text/event-stream")
            line = response.readline().decode("utf-8", errors="replace")
        assert line.startswith("data: ")
        payload = json.loads(line[len("data: "):])
        assert payload["paper_only"] is True
        assert payload["commands"]
    finally:
        server.shutdown()
        server.server_close()
