"""Supervisor: restarts the dry run when the process dies, with a ceiling.

The ceiling is ``max_restarts`` restarts inside a rolling hour. Every restart
and every refusal is written to ``paper/supervisor.log.jsonl`` with the time
and the reason. Past the ceiling the supervisor stops trying and marks the
session as stopped for good, so a broken loop cannot restart forever.
"""

from __future__ import annotations

import json
import threading
from collections import deque
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from . import session
from .files import atomic_write_json
from .metrics import parse_ts

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT / "paper"
LOG_PATH = PAPER / "supervisor.log.jsonl"
STATE_PATH = PAPER / "supervisor_state.json"
WINDOW = timedelta(hours=1)


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _read_log(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows


def append_log(entry: dict[str, Any], path: Path | None = None) -> dict[str, Any]:
    target = Path(path) if path is not None else LOG_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    row = {"ts": now_iso(), **entry}
    with target.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row) + "\n")
    return row


def load_state(path: Path | None = None) -> dict[str, Any]:
    target = Path(path) if path is not None else STATE_PATH
    if not target.exists():
        return {"restarts": [], "stopped_forever": False, "reason": "", "updated_at": ""}
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"restarts": [], "stopped_forever": False, "reason": "unreadable state", "updated_at": ""}
    return {
        "restarts": list(payload.get("restarts", [])),
        "stopped_forever": bool(payload.get("stopped_forever", False)),
        "reason": str(payload.get("reason", "")),
        "updated_at": str(payload.get("updated_at", "")),
    }


def save_state(state: dict[str, Any], path: Path | None = None) -> None:
    target = Path(path) if path is not None else STATE_PATH
    state["updated_at"] = now_iso()
    atomic_write_json(target, state)


def _prune(restarts: list[str], now: datetime) -> list[str]:
    cutoff = now - WINDOW
    kept: list[str] = []
    for stamp in restarts:
        try:
            if parse_ts(stamp) >= cutoff:
                kept.append(stamp)
        except (TypeError, ValueError):
            continue
    return kept


class Supervisor:
    """Watch one dry-run process. The clock and the starter are injectable."""

    def __init__(
        self,
        max_restarts: int = 5,
        interval_seconds: float = 5.0,
        pid_file: Path | None = None,
        log_file: Path | None = None,
        state_path: Path | None = None,
        log_path: Path | None = None,
        starter: Any = None,
    ) -> None:
        if max_restarts < 1:
            raise ValueError("max_restarts must be >= 1")
        self.max_restarts = max_restarts
        self.interval_seconds = interval_seconds
        self.pid_file = pid_file or session.PID_FILE
        self.log_file = log_file or session.LOG_FILE
        self.state_path = Path(state_path) if state_path is not None else STATE_PATH
        self.log_path = Path(log_path) if log_path is not None else LOG_PATH
        self.starter = starter
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def state(self) -> dict[str, Any]:
        raw = load_state(self.state_path)
        now = datetime.now(UTC)
        restarts = _prune(raw["restarts"], now)
        return {
            "running": session.running_pid(self.pid_file) is not None,
            "pid": session.running_pid(self.pid_file),
            "restarts_last_hour": len(restarts),
            "max_restarts_per_hour": self.max_restarts,
            "stopped_forever": raw["stopped_forever"],
            "reason": raw["reason"],
            "paused": session.is_paused(),
            "last_events": _read_log(self.log_path)[-8:],
        }

    def check_once(self, now: datetime | None = None) -> dict[str, Any]:
        """One watch step. Restarts a dead process unless paused or over the ceiling."""
        stamp = parse_ts(now) if now is not None else datetime.now(UTC)
        raw = load_state(self.state_path)
        restarts = _prune(raw["restarts"], stamp)
        raw["restarts"] = restarts
        if raw["stopped_forever"]:
            return {"action": "stopped_forever", "reason": raw["reason"]}
        if session.is_paused():
            append_log(
                {"event": "paused", "reason": "session is paused, not restarted"},
                self.log_path,
            )
            save_state(raw, self.state_path)
            return {"action": "paused", "reason": "session is paused"}
        pid = session.running_pid(self.pid_file)
        if pid is not None:
            save_state(raw, self.state_path)
            return {"action": "running", "pid": pid}
        if len(restarts) >= self.max_restarts:
            reason = (
                f"restart ceiling reached: {len(restarts)} restarts in the last hour "
                f"(limit {self.max_restarts}); stopped for good"
            )
            raw["stopped_forever"] = True
            raw["reason"] = reason
            append_log({"event": "stopped_forever", "reason": reason}, self.log_path)
            save_state(raw, self.state_path)
            return {"action": "stopped_forever", "reason": reason}
        reason = "dry-run process not running"
        starter = self.starter or (lambda: session.start(self.pid_file, self.log_file))
        message = starter()
        if "started pid" in str(message):
            restarts.append(stamp.isoformat())
            raw["restarts"] = restarts
            append_log(
                {"event": "restart", "reason": reason, "detail": str(message)},
                self.log_path,
            )
            save_state(raw, self.state_path)
            return {"action": "restarted", "reason": reason, "detail": str(message)}
        # The starter refused (for example the session is paused): that is not a restart.
        append_log({"event": "start_refused", "reason": reason, "detail": str(message)}, self.log_path)
        save_state(raw, self.state_path)
        return {"action": "start_refused", "reason": reason, "detail": str(message)}

    def run_forever(self) -> None:
        while not self._stop.is_set():
            self.check_once()
            self._stop.wait(self.interval_seconds)

    def start(self) -> threading.Thread:
        thread = threading.Thread(target=self.run_forever, daemon=True, name="nottra-supervisor")
        thread.start()
        self._thread = thread
        return thread

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)


class RestartCounter:
    """In-memory rolling counter, kept for tests and short scripts."""

    def __init__(self, max_restarts: int = 5) -> None:
        self.max_restarts = max_restarts
        self._stamps: deque[datetime] = deque()

    def record(self, now: datetime) -> bool:
        """Record one restart. False when the ceiling for the hour is reached."""
        stamp = parse_ts(now)
        cutoff = stamp - WINDOW
        while self._stamps and self._stamps[0] < cutoff:
            self._stamps.popleft()
        if len(self._stamps) >= self.max_restarts:
            return False
        self._stamps.append(stamp)
        return True

    def count(self, now: datetime) -> int:
        stamp = parse_ts(now)
        cutoff = stamp - WINDOW
        return sum(1 for item in self._stamps if item >= cutoff)
