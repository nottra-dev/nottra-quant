"""Environment check: one table, one line per check, a fix for every red line.

``nottra-quant doctor`` answers the first questions of anyone who clones the
repo: is this Python new enough, are the dependencies installed, is there
room on disk, can I write the data folder, is the dashboard port free, and
can this machine reach the public sources the dashboard reads? Each row has
a status (``ok`` / ``warn`` / ``fail``), the measured value, and — when the
row is not ``ok`` — a concrete suggestion. Nothing here writes project
state except creating the data folders it checks.
"""

from __future__ import annotations

import importlib
import os
import shutil
import socket
import subprocess
import sys
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

from .sqlite_health import check_sqlite

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "user_data" / "data" / "coinbase"
PAPER_DIR = ROOT / "paper"
PORT_DEFAULT = 8787
MIN_FREE_BYTES = 500 * 1024 * 1024
CLOCK_LIMIT_S = 120.0
CLOCK_SOURCE_URL = "https://www.google.com"
FIX_CLOCK = ("Windows: w32tm /resync /force (service w32time, server "
             "time.windows.com). A wrong clock shifts every task and tick.")
CONTEXT_SOURCES = (
    ("Coinbase market data", "api.exchange.coinbase.com", 443),
    ("Coinbase live feed", "ws-feed.exchange.coinbase.com", 443),
    ("Fear & Greed index", "api.alternative.me", 443),
    ("Kraken reserve price", "api.kraken.com", 443),
)
REQUIRED_MODULES = ("freqtrade", "pandas", "numpy", "matplotlib", "websockets")


@dataclass
class Check:
    name: str
    status: str  # ok | warn | fail
    detail: str
    fix: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "status": self.status,
            "detail": self.detail,
            "fix": self.fix,
        }


def check_python() -> Check:
    version = sys.version_info
    detail = f"Python {version.major}.{version.minor}.{version.micro} ({sys.executable})"
    if (3, 12) <= (version.major, version.minor) < (3, 15):
        return Check("Python version", "ok", detail)
    return Check(
        "Python version",
        "fail",
        detail + " — need 3.12 to under 3.15",
        "Install Python 3.13 from python.org or your package manager, then re-run ./start.sh.",
    )


def check_dependencies(modules: tuple[str, ...] = REQUIRED_MODULES) -> Check:
    missing: list[str] = []
    for name in modules:
        try:
            importlib.import_module(name)
        except Exception:  # noqa: BLE001 - any import problem counts as missing
            missing.append(name)
    detail = (
        f"{len(modules) - len(missing)}/{len(modules)} modules import"
        + (f"; missing: {', '.join(missing)}" if missing else "")
    )
    if not missing:
        return Check("Dependencies", "ok", detail)
    return Check(
        "Dependencies",
        "fail",
        detail,
        "Run: pip install -r requirements-dev.txt  (or ./start.sh, which does it for you).",
    )


def check_disk(path: Path = DATA_DIR, *, usage: Callable[[Path], Any] = shutil.disk_usage) -> Check:
    try:
        total, _used, free = usage(path if path.exists() else ROOT)
    except OSError as exc:
        return Check(
            "Disk space",
            "fail",
            f"cannot read disk usage at {path}: {exc.__class__.__name__}",
            "Check the folder exists and that you can read this drive.",
        )
    free_gb = free / 1e9
    detail = f"{free_gb:.1f} GB free of {total / 1e9:.1f} GB at {path}"
    if free >= MIN_FREE_BYTES:
        return Check("Disk space", "ok", detail)
    return Check(
        "Disk space",
        "warn",
        detail + " — under 0.5 GB free",
        "Free space or move the data cache: the candle downloads need room to grow.",
    )


def check_data_folder(path: Path = DATA_DIR) -> Check:
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return Check(
            "Data folder write",
            "fail",
            f"cannot create {path}: {exc.__class__.__name__}",
            "Run from a folder you own, or fix the permissions on user_data/.",
        )
    probe = path / ".doctor_write_test"
    try:
        probe.write_text(datetime.now(UTC).isoformat(), encoding="utf-8")
        probe.unlink(missing_ok=True)
    except OSError as exc:
        return Check(
            "Data folder write",
            "fail",
            f"{path} exists but is not writable: {exc.__class__.__name__}",
            f"Give yourself write access to {path}, then re-run doctor.",
        )
    return Check("Data folder write", "ok", f"{path} is writable")


def port_owner(port: int, host: str = "127.0.0.1") -> dict[str, Any]:
    """Who listens on this port: pid and process name, or a clear unknown.

    Windows uses netstat plus tasklist; other systems use lsof. The function
    never kills anything; it only reports what the OS says.
    """
    owner: dict[str, Any] = {"port": port, "host": host, "pid": None, "process": ""}
    if os.name == "nt":
        try:
            listing = subprocess.run(
                ["netstat", "-ano", "-p", "tcp"],
                capture_output=True, text=True, timeout=10, check=False,
            ).stdout
        except (OSError, subprocess.SubprocessError):
            return owner
        for line in listing.splitlines():
            parts = line.split()
            if len(parts) < 5 or parts[3].upper() != "LISTENING":
                continue
            if not parts[1].endswith(f":{port}"):
                continue
            try:
                owner["pid"] = int(parts[4])
            except ValueError:
                continue
            try:
                tasks = subprocess.run(
                    ["tasklist", "/FI", f"PID eq {owner['pid']}", "/FO", "CSV", "/NH"],
                    capture_output=True, text=True, timeout=10, check=False,
                ).stdout.strip()
                if tasks.startswith('"'):
                    owner["process"] = tasks.split('"')[1]
            except (OSError, subprocess.SubprocessError):
                pass
            return owner
        return owner
    try:
        listing = subprocess.run(
            ["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-Fpc"],
            capture_output=True, text=True, timeout=10, check=False,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return owner
    for line in listing.splitlines():
        if line.startswith("p"):
            owner["pid"] = int(line[1:]) if line[1:].isdigit() else None
        elif line.startswith("c"):
            owner["process"] = line[1:]
    return owner


def port_busy_note(port: int, host: str = "127.0.0.1") -> str:
    owner = port_owner(port, host)
    pid = owner.get("pid")
    process = owner.get("process") or "processo non identificato"
    position = f"{host}:{port}"
    if pid:
        return f"{position} e' occupata da {process} (PID {pid})"
    return f"{position} e' occupata, ma il sistema non dice quale processo"


def check_port(port: int = PORT_DEFAULT, host: str = "127.0.0.1") -> Check:
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        probe.bind((host, port))
    except OSError:
        owner = port_owner(port, host)
        pid = owner.get("pid")
        stop = f"Ferma il processo PID {pid}" if pid else "Ferma il processo che la usa"
        return Check(
            "Dashboard port",
            "warn",
            port_busy_note(port, host),
            f"{stop}, oppure usa un'altra porta: nottra-quant dashboard --port {port + 100}",
        )
    finally:
        probe.close()
    return Check("Dashboard port", "ok", f"{host}:{port} is free")


def check_database(name: str, path: Path) -> Check:
    """Detect a damaged SQLite file before a command crashes with a traceback."""
    if not path.exists():
        return Check(name, "ok", f"{path} non ancora creato (normale al primo avvio)")
    health = check_sqlite(path)
    if health["ok"]:
        return Check(name, "ok", f"{path} leggibile, integrity_check ok")
    return Check(
        name,
        "fail",
        f"{path} danneggiato: {health['reason']}",
        "Ferma dashboard e Freqtrade, copia il file da parte, ripristina un backup. "
        "Il controllo non modifica il file.",
    )


def check_reachable(
    name: str,
    host: str,
    port: int,
    *,
    timeout: float = 4.0,
    opener: Callable[..., socket.socket] = socket.create_connection,
) -> Check:
    try:
        connection = opener((host, port), timeout=timeout)
    except OSError as exc:
        return Check(
            f"Network: {name}",
            "warn",
            f"{host}:{port} did not answer ({exc.__class__.__name__})",
            "Check your internet connection and any firewall or VPN that blocks "
            "outbound 443. The dashboard degrades to «non disponibile» without it.",
        )
    connection.close()
    return Check(f"Network: {name}", "ok", f"{host}:{port} answered")


def clock_offset_seconds(external_epoch: float, local_epoch: float) -> float:
    """Signed offset in seconds: local clock minus external clock."""
    return float(local_epoch) - float(external_epoch)


def evaluate_clock(offset: float | None) -> Check:
    """Pure clock verdict from a measured offset (None = not readable)."""
    if offset is None:
        return Check("Clock", "warn",
                     "external time not readable (no Date header)", FIX_CLOCK)
    detail = f"offset {offset:+.1f}s vs {CLOCK_SOURCE_URL} (limit {CLOCK_LIMIT_S:.0f}s)"
    if abs(offset) > CLOCK_LIMIT_S:
        return Check("Clock", "fail", detail, FIX_CLOCK)
    return Check("Clock", "ok", detail)


def _http_date_epoch(url: str = CLOCK_SOURCE_URL, *,
                     opener: Callable[..., Any] = urllib.request.urlopen,
                     timeout: float = 6.0) -> float | None:
    """Epoch seconds from an HTTPS ``Date`` header, or None if unreadable.

    A HEAD request is enough: the header carries the server time. Nothing
    is invented when the answer has no usable Date.
    """
    request = urllib.request.Request(url, method="HEAD",
                                     headers={"User-Agent": "nottra-quant-doctor"})
    try:
        with opener(request, timeout=timeout) as response:
            headers = getattr(response, "headers", None) or getattr(response, "info", lambda: {})()
            raw = None
            for key in ("Date", "date"):
                try:
                    raw = headers.get(key)
                except Exception:  # noqa: BLE001 - odd header objects in tests
                    raw = None
                if raw:
                    break
    except Exception:  # noqa: BLE001 - any network failure means unreadable
        return None
    if not raw:
        return None
    try:
        moment = parsedate_to_datetime(str(raw))
    except (TypeError, ValueError):
        return None
    if moment is None:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.timestamp()


def check_clock(*, source_epoch: float | None = None,
                local_epoch: float | None = None,
                fetcher: Callable[[], float | None] | None = None) -> Check:
    """Clock check: PC clock vs an external HTTPS Date header."""
    if fetcher is not None:
        external = fetcher()
    elif source_epoch is not None:
        external = source_epoch
    else:
        external = _http_date_epoch()
    local = datetime.now(UTC).timestamp() if local_epoch is None else float(local_epoch)
    if external is None:
        return evaluate_clock(None)
    return evaluate_clock(clock_offset_seconds(external, local))


def run_checks(
    *,
    port: int = PORT_DEFAULT,
    data_dir: Path = DATA_DIR,
    modules: tuple[str, ...] = REQUIRED_MODULES,
) -> list[Check]:
    checks = [
        check_python(),
        check_dependencies(modules),
        check_disk(data_dir),
        check_data_folder(data_dir),
        check_database("Decision log", PAPER_DIR / "decisions.sqlite"),
        check_database("Trades database", PAPER_DIR / "trades.sqlite"),
        check_port(port),
        check_clock(),
    ]
    for name, host, source_port in CONTEXT_SOURCES:
        checks.append(check_reachable(name, host, source_port))
    return checks


def render_table(checks: list[Check]) -> str:
    marks = {"ok": "OK  ", "warn": "WARN", "fail": "FAIL"}
    width = max(len(c.name) for c in checks)
    lines = [
        f"{'check':<{width}}  {'status':<6}  detail",
        f"{'-' * width}  {'-' * 6}  {'-' * 40}",
    ]
    for check in checks:
        lines.append(f"{check.name:<{width}}  {marks.get(check.status, check.status):<6}  {check.detail}")
        if check.fix:
            lines.append(f"{' ' * width}  {'':<6}  -> fix: {check.fix}")
    ok = sum(1 for c in checks if c.status == "ok")
    warn = sum(1 for c in checks if c.status == "warn")
    fail = sum(1 for c in checks if c.status == "fail")
    lines.append("")
    lines.append(f"{ok} ok, {warn} warnings, {fail} failures out of {len(checks)} checks")
    return "\n".join(lines)


def doctor(
    port: int = PORT_DEFAULT,
    data_dir: Path = DATA_DIR,
    modules: tuple[str, ...] = REQUIRED_MODULES,
) -> dict[str, Any]:
    checks = run_checks(port=port, data_dir=data_dir, modules=modules)
    return {
        "checked_at": datetime.now(UTC).isoformat(),
        "checks": [c.as_dict() for c in checks],
        "ok": sum(1 for c in checks if c.status == "ok"),
        "warn": sum(1 for c in checks if c.status == "warn"),
        "fail": sum(1 for c in checks if c.status == "fail"),
        "table": render_table(checks),
    }
