"""Supervisor: restarts a dead dry run, stops for good past the ceiling.

The starter is a fake that writes a pid file pointing at a real sleep process,
so the tests prove the process handling without starting Freqtrade.
"""

import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta

import pytest

from nottra_quant import session, supervisor
from nottra_quant.supervisor import RestartCounter, Supervisor


@pytest.fixture
def sleeper(tmp_path):
    children: list[subprocess.Popen] = []

    def start(pid_rel: str = "dryrun.pid"):
        pid_file = tmp_path / pid_rel
        child = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(60)"],  # noqa: S603 - fixed code
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        children.append(child)
        pid_file.write_text(str(child.pid), encoding="utf-8")
        return f"started pid {child.pid}, log {tmp_path / 'dryrun.log'}"

    yield start
    for child in children:
        try:
            child.kill()
            child.wait(timeout=5)
        except Exception:  # noqa: BLE001 - cleanup only
            pass


def kill_recorded(tmp_path, pid_rel: str = "dryrun.pid") -> None:
    pid = int((tmp_path / pid_rel).read_text(encoding="utf-8").strip())
    if sys.platform.startswith("win"):
        # os.kill(pid, 9) is a no-op for a foreign process on Windows;
        # taskkill /F actually terminates it.
        subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True, check=False)  # noqa: S603 - pid read from the test pid file
    else:
        os.kill(pid, 9)
    deadline = time.time() + 10
    while session.is_running(pid):
        # A zombie still answers os.kill(pid, 0). Reap it when it is ours.
        try:
            if sys.platform.startswith("win"):
                # Windows has no waitpid/WNOHANG; child.kill() in the
                # fixture teardown reaps the process instead.
                pass
            else:
                done, _ = os.waitpid(pid, os.WNOHANG)
                if done == pid:
                    return
        except ChildProcessError:
            pass
        if time.time() > deadline:
            raise AssertionError(f"pid {pid} did not die")
        time.sleep(0.05)


def make_watch(tmp_path, sleeper, max_restarts: int = 5) -> Supervisor:
    return Supervisor(
        max_restarts=max_restarts,
        pid_file=tmp_path / "dryrun.pid",
        log_file=tmp_path / "dryrun.log",
        state_path=tmp_path / "supervisor_state.json",
        log_path=tmp_path / "supervisor.log.jsonl",
        starter=lambda: sleeper(),
    )


def test_running_process_is_left_alone(tmp_path, sleeper):
    watch = make_watch(tmp_path, sleeper)
    watcher_first_start = sleeper()
    assert "started pid" in watcher_first_start
    result = watch.check_once()
    assert result["action"] == "running"


def test_dead_process_is_restarted_and_logged(tmp_path, sleeper):
    watch = make_watch(tmp_path, sleeper)
    sleeper()
    kill_recorded(tmp_path)
    result = watch.check_once()
    assert result["action"] == "restarted"
    assert session.running_pid(tmp_path / "dryrun.pid") is not None
    rows = [json.loads(line) for line in
            (tmp_path / "supervisor.log.jsonl").read_text(encoding="utf-8").splitlines() if line]
    assert rows[-1]["event"] == "restart"
    assert "not running" in rows[-1]["reason"]


def test_ceiling_stops_the_restart_loop_for_good(tmp_path, sleeper):
    watch = make_watch(tmp_path, sleeper, max_restarts=2)
    sleeper()
    for _ in range(2):
        kill_recorded(tmp_path)
        assert watch.check_once()["action"] == "restarted"
    kill_recorded(tmp_path)
    result = watch.check_once()
    assert result["action"] == "stopped_forever"
    assert "ceiling" in result["reason"]
    assert watch.state()["stopped_forever"] is True
    # And it stays stopped: no more restarts, ever.
    assert watch.check_once()["action"] == "stopped_forever"
    assert session.running_pid(tmp_path / "dryrun.pid") is None


def test_paused_session_is_not_restarted(tmp_path, sleeper, monkeypatch):
    control = tmp_path / "control.json"
    control.write_text('{"paused": true}', encoding="utf-8")
    monkeypatch.setattr(session, "CONTROL", control)
    watch = make_watch(tmp_path, sleeper)
    result = watch.check_once()
    assert result["action"] == "paused"
    assert not (tmp_path / "dryrun.pid").exists()


def test_restart_counter_rolls_over_after_an_hour():
    counter = RestartCounter(max_restarts=2)
    base = datetime(2026, 1, 1, tzinfo=UTC)
    assert counter.record(base) is True
    assert counter.record(base + timedelta(minutes=10)) is True
    assert counter.record(base + timedelta(minutes=20)) is False
    assert counter.record(base + timedelta(hours=2)) is True
    assert counter.count(base + timedelta(hours=2)) == 1


def test_state_round_trip(tmp_path):
    path = tmp_path / "state.json"
    supervisor.save_state({"restarts": ["2026-01-01T00:00:00+00:00"],
                           "stopped_forever": False, "reason": ""}, path)
    loaded = supervisor.load_state(path)
    assert loaded["restarts"] == ["2026-01-01T00:00:00+00:00"]
    assert loaded["updated_at"]
