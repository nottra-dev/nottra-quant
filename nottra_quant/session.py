"""Paper session control: pause, stop and restart the dry run.

Local files only: ``paper/control.json`` for the pause flag,
``paper/dryrun.pid`` for the process id and ``paper/dryrun.log`` for the output.
No exchange key, no live order: the process is a Freqtrade dry run.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from .files import atomic_write_json, atomic_write_text

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT / "paper"
CONTROL = PAPER / "control.json"
PID_FILE = PAPER / "dryrun.pid"
LOG_FILE = PAPER / "dryrun.log"
PROTECTION_STATE = PAPER / "protection_state.json"


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def control_state(path: Path | None = None) -> dict:
    target = Path(path) if path is not None else CONTROL
    if not target.exists():
        return {"paused": False, "reason": "", "changed_at": ""}
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"paused": False, "reason": "unreadable control file", "changed_at": ""}
    return {
        "paused": bool(payload.get("paused", False)),
        "reason": str(payload.get("reason", "")),
        "changed_at": str(payload.get("changed_at", "")),
    }


def set_paused(paused: bool, reason: str = "", path: Path | None = None) -> str:
    target = Path(path) if path is not None else CONTROL
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {"paused": paused, "reason": reason, "changed_at": now_iso()}
    atomic_write_json(target, payload)
    state = "paused" if paused else "resumed"
    suffix = f": {reason}" if reason else ""
    return f"session {state}{suffix}"


def is_paused(path: Path | None = None) -> bool:
    return control_state(path)["paused"]


def _pid(path: Path) -> int | None:
    if not path.exists():
        return None
    try:
        return int(path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def is_running(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def running_pid(pid_file: Path | None = None) -> int | None:
    pid = _pid(Path(pid_file) if pid_file is not None else PID_FILE)
    return pid if is_running(pid) else None


def start(pid_file: Path | None = None, log_file: Path | None = None) -> str:
    """Start the Freqtrade dry run in the background, with the decision log on."""
    target_pid = Path(pid_file) if pid_file is not None else PID_FILE
    target_log = Path(log_file) if log_file is not None else LOG_FILE
    pid = running_pid(target_pid)
    if pid:
        return f"already running: pid {pid}"
    if is_paused():
        return "not started: the session is paused. Use restart or risk-resume."
    target_log.parent.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable,
        "-m",
        "freqtrade",
        "trade",
        "--config",
        str(ROOT / "configs" / "paper.json"),
        "--strategy",
        "PaperSmoke",
        "--strategy-path",
        str(ROOT / "strategies"),
        "--db-url",
        f"sqlite:///{(PAPER / 'trades.sqlite').as_posix()}",
    ]
    environment = dict(os.environ)
    environment["NOTTRA_LOG_DECISIONS"] = "1"
    environment.setdefault("NOTTRA_DECISIONS_DB", str(PAPER / "decisions.sqlite"))
    with target_log.open("a", encoding="utf-8") as handle:
        process = subprocess.Popen(  # noqa: S603 - fixed command, no shell
            command,
            cwd=ROOT,
            stdout=handle,
            stderr=subprocess.STDOUT,
            env=environment,
            start_new_session=True,
        )
    atomic_write_text(target_pid, str(process.pid))
    return f"started pid {process.pid}, log {target_log}"


def stop(pid_file: Path | None = None) -> str:
    target = Path(pid_file) if pid_file is not None else PID_FILE
    pid = running_pid(target)
    if not pid:
        target.unlink(missing_ok=True)
        return "not running"
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        target.unlink(missing_ok=True)
        return f"pid {pid} already gone"
    target.unlink(missing_ok=True)
    return f"stop sent to pid {pid}"


def reset_protection_state(path: Path | None = None) -> str | None:
    """Archive the state of the previous session, so a new one starts clean."""
    target = Path(path) if path is not None else PROTECTION_STATE
    if not target.exists():
        return None
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    archived = target.with_name(f"{target.stem}.{stamp}.json")
    target.replace(archived)
    return str(archived)


def restart(pid_file: Path | None = None, log_file: Path | None = None) -> str:
    first = stop(pid_file)
    archived = reset_protection_state()
    set_paused(False, "restart")
    second = start(pid_file, log_file)
    note = f"; archived {archived}" if archived else ""
    return f"{first}; {second}{note}"


def status(pid_file: Path | None = None) -> dict:
    pid = running_pid(pid_file)
    state = control_state()
    return {"running": bool(pid), "pid": pid, "paused": state["paused"], "reason": state["reason"]}
