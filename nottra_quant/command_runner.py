"""Block 45: dashboard commands, one real process at a time.

Every button runs the same CLI command a person would type, as a child
process. The output streams to a file, so the page can show the last lines
while the command runs and a crash cannot kill the dashboard.

Paper only: the registry has no command that can touch real money. A future
command that could must declare ``requires_confirmation`` and the operator
must type its name as confirmation, or ``start`` refuses it.

State (current job and last job) is one atomic JSON file under
``paper/commands``. The audit log is one JSON line per finished job. When
the dashboard starts, a job left "in corso" becomes "interrotto" with the
reason: no button stays disabled after a PC restart.
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .files import atomic_write_json

ROOT = Path(__file__).resolve().parents[1]
STATE_DIR = ROOT / "paper" / "commands"
CLI_PREFIX = ("-m", "nottra_quant.cli")

# The real CLI commands, with the words the page shows. ``paper`` is True on
# every row: the dashboard must not offer a live-trading command.
COMMANDS: tuple[dict[str, Any], ...] = (
    {
        "name": "scan",
        "label": "Scansione",
        "args": ["scan"],
        "description": "scanner su tutti i mercati, dieci risultati",
        "paper": True,
        "requires_confirmation": False,
    },
    {
        "name": "guardians",
        "label": "Guardiani",
        "args": ["guardians"],
        "description": "sei guardiani: compiti, registro, prezzo, dati, disco",
        "paper": True,
        "requires_confirmation": False,
    },
    {
        "name": "weekly",
        "label": "Settimanale",
        "args": ["weekly"],
        "description": "revisione settimanale del paper trading",
        "paper": True,
        "requires_confirmation": False,
    },
    {
        "name": "forward-paper",
        "label": "Forward paper",
        "args": ["forward-paper"],
        "description": "un punto forward paper, rischio paritario congelato",
        "paper": True,
        "requires_confirmation": False,
    },
    {
        "name": "lab",
        "label": "Laboratorio",
        "args": ["lab"],
        "description": "laboratorio strategie, tabella e report",
        "paper": True,
        "requires_confirmation": False,
    },
    {
        "name": "feeds",
        "label": "Feed",
        "args": ["feeds"],
        "description": "una lettura reale dei tre feed pubblici",
        "paper": True,
        "requires_confirmation": False,
    },
    {
        "name": "doctor",
        "label": "Doctor",
        "args": ["doctor"],
        "description": "Python, dipendenze, disco, porte e rete",
        "paper": True,
        "requires_confirmation": False,
    },
)


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(moment: datetime) -> str:
    return moment.isoformat()


def _ms(started: datetime, ended: datetime) -> float:
    return round((ended - started).total_seconds() * 1000.0, 1)


class CommandRunner:
    """Start real commands, one at a time, and keep the audit on disk."""

    def __init__(
        self,
        state_dir: str | Path | None = None,
        commands: tuple[dict[str, Any], ...] | None = None,
        prefix: tuple[str, ...] | None = None,
        python: str | None = None,
    ) -> None:
        self.dir = Path(state_dir) if state_dir is not None else STATE_DIR
        self.state_path = self.dir / "state.json"
        self.audit_path = self.dir / "audit.jsonl"
        self.log_dir = self.dir / "logs"
        self.commands = tuple(dict(row) for row in (commands if commands is not None else COMMANDS))
        self.prefix = tuple(prefix if prefix is not None else CLI_PREFIX)
        self.python = python or sys.executable
        self.lock = threading.Lock()
        self._files: dict[str, Any] = {}
        self._state = self._load_state()
        self.recover()

    # -- state ---------------------------------------------------------

    def _load_state(self) -> dict[str, Any]:
        try:
            raw = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"current": None, "last": None}
        if not isinstance(raw, dict):
            return {"current": None, "last": None}
        return {"current": raw.get("current"), "last": raw.get("last")}

    def _save_locked(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        atomic_write_json(self.state_path, self._state)

    def _audit_locked(self, job: dict[str, Any]) -> None:
        row = {
            "ts": job.get("ended_at") or _iso(_now()),
            "id": job.get("id"),
            "command": job.get("command"),
            "label": job.get("label"),
            "actor": job.get("actor"),
            "started_at": job.get("started_at"),
            "ended_at": job.get("ended_at"),
            "duration_ms": job.get("duration_ms"),
            "outcome": job.get("status"),
            "exit_code": job.get("exit_code"),
            "error": job.get("error") or "",
        }
        self.dir.mkdir(parents=True, exist_ok=True)
        with self.audit_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    def _history_locked(self) -> list[dict[str, Any]]:
        try:
            lines = self.audit_path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        rows: list[dict[str, Any]] = []
        for line in lines[-300:]:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                rows.append(row)
        return list(reversed(rows))

    def recover(self) -> dict[str, Any] | None:
        """Mark a job left running by a stopped dashboard as interrupted."""
        with self.lock:
            current = self._state.get("current")
            if not isinstance(current, dict) or current.get("status") != "in corso":
                return None
            ended = _now()
            started = self._parse_time(current.get("started_at")) or ended
            job = dict(current)
            job.update(
                {
                    "status": "interrotto",
                    "ended_at": _iso(ended),
                    "duration_ms": _ms(started, ended),
                    "exit_code": None,
                    "error": (
                        "interrotto: la dashboard era spenta quando il comando doveva finire "
                        "(PC spento o riavvio). Il processo non e' piu' attivo."
                    ),
                }
            )
            self._state = {"current": None, "last": job}
            self._save_locked()
            self._audit_locked(job)
            return job

    # -- helpers -------------------------------------------------------

    @staticmethod
    def _parse_time(value: Any) -> datetime | None:
        try:
            return datetime.fromisoformat(str(value))
        except (TypeError, ValueError):
            return None

    def _find(self, name: str) -> dict[str, Any] | None:
        for row in self.commands:
            if row.get("name") == name:
                return row
        return None

    def _tail(self, log_path: str | None, lines: int) -> list[str]:
        if not log_path:
            return []
        path = Path(log_path)
        try:
            with path.open("rb") as handle:
                handle.seek(0, 2)
                size = handle.tell()
                handle.seek(max(0, size - 24000))
                raw = handle.read()
        except OSError:
            return []
        text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
        return text.splitlines()[-lines:]

    def _error_from_log(self, log_path: str | None) -> str:
        lines = [line.strip() for line in self._tail(log_path, 8) if line.strip()]
        if not lines:
            return ""
        message = " | ".join(lines[-6:])
        return message[:600]

    def _with_tail(self, job: dict[str, Any] | None, lines: int = 80) -> dict[str, Any] | None:
        if not job:
            return None
        copy = dict(job)
        copy["tail"] = self._tail(job.get("log"), lines)
        return copy

    # -- actions -------------------------------------------------------

    def start(
        self,
        name: str,
        actor: str = "locale",
        confirm_text: str = "",
    ) -> tuple[int, dict[str, Any]]:
        """Start one real command, or refuse with the true reason."""
        config = self._find(name)
        if config is None:
            return 400, {"error": f"comando sconosciuto: {name}"}
        if not config.get("paper"):
            return 403, {"error": "solo comandi paper: questo comando potrebbe toccare soldi veri"}
        if config.get("requires_confirmation") and (confirm_text or "").strip() != name:
            return 400, {
                "error": (
                    "conferma richiesta: scrivi il nome del comando per confermare "
                    "(i comandi paper non la chiedono)"
                )
            }
        with self.lock:
            current = self._state.get("current")
            if isinstance(current, dict) and current.get("status") == "in corso":
                return 409, {
                    "error": f"in corso: {current.get('label') or current.get('command')}",
                    "current": self._with_tail(current),
                }
            if self.dir.joinpath("state.json").exists():
                self._state = {**self._state, "current": None}
            self.log_dir.mkdir(parents=True, exist_ok=True)
            started = _now()
            job_id = started.strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:6]
            log_path = self.log_dir / f"{job_id}.log"
            handle = log_path.open("w", encoding="utf-8")
            # -u: the child writes each line at once, so the page shows the
            # output while the command runs (a pipe would buffer it).
            argv = [self.python, "-u", *self.prefix, *[str(part) for part in config.get("args") or []]]
            try:
                proc = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
                    argv,
                    cwd=str(ROOT),
                    stdout=handle,
                    stderr=subprocess.STDOUT,
                    text=True,
                )
            except OSError as exc:
                handle.close()
                return 500, {"error": f"avvio fallito: {exc.__class__.__name__}: {exc}"}
            handle.write(f"[dashboard] avviato: {config['name']} ({config.get('label')}) alle {_iso(started)}\n")
            handle.flush()
            job = {
                "id": job_id,
                "command": config["name"],
                "label": config.get("label") or config["name"],
                "status": "in corso",
                "started_at": _iso(started),
                "ended_at": None,
                "duration_ms": None,
                "exit_code": None,
                "error": "",
                "actor": actor,
                "log": str(log_path),
            }
            self._state = {"current": job, "last": self._state.get("last")}
            self._save_locked()
            self._files[job_id] = handle
            threading.Thread(
                target=self._watch,
                args=(proc, dict(job), handle),
                daemon=True,
                name=f"cmd-{job_id}",
            ).start()
            return 202, {"ok": True, "job": self._with_tail(job)}

    def _watch(self, proc: subprocess.Popen[str], job: dict[str, Any], handle: Any) -> None:
        exit_code = proc.wait()
        try:
            handle.write(f"\n[dashboard] uscita {exit_code} alle {_iso(_now())}\n")
            handle.flush()
        except OSError:
            pass
        try:
            handle.close()
        finally:
            with self.lock:
                ended = _now()
                started = self._parse_time(job.get("started_at")) or ended
                finished = dict(job)
                finished.update(
                    {
                        "status": "finito" if exit_code == 0 else "fallito",
                        "ended_at": _iso(ended),
                        "duration_ms": _ms(started, ended),
                        "exit_code": exit_code,
                    }
                )
                if exit_code != 0:
                    finished["error"] = (
                        self._error_from_log(job.get("log"))
                        or f"uscita {exit_code} senza messaggio di errore"
                    )
                self._state = {"current": None, "last": finished}
                self._save_locked()
                self._audit_locked(finished)
                self._files.pop(job.get("id") or "", None)

    def snapshot(
        self,
        command: str | None = None,
        outcome: str | None = None,
        tail_lines: int = 80,
    ) -> dict[str, Any]:
        """Everything the page needs in one read; filters apply to history."""
        with self.lock:
            current = self._state.get("current")
            last = self._state.get("last")
            history = self._history_locked()
        current_job = self._with_tail(current, tail_lines)
        last_job = self._with_tail(last, tail_lines)
        rows = [
            row
            for row in history
            if (not command or row.get("command") == command)
            and (not outcome or row.get("outcome") == outcome)
        ]
        return {
            "now": _iso(_now()),
            "commands": [
                {
                    "name": row["name"],
                    "label": row.get("label") or row["name"],
                    "description": row.get("description") or "",
                    "paper": bool(row.get("paper")),
                }
                for row in self.commands
            ],
            "current": current_job,
            "last": last_job,
            "running": bool(current_job),
            "history": rows[:100],
            "filters": {"command": command, "outcome": outcome},
            "state_dir": str(self.dir),
            "paper_only": all(bool(row.get("paper")) for row in self.commands),
        }
