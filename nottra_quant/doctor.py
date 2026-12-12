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
import shutil
import socket
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "user_data" / "data" / "coinbase"
PAPER_DIR = ROOT / "paper"
PORT_DEFAULT = 8787
MIN_FREE_BYTES = 500 * 1024 * 1024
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


def check_port(port: int = PORT_DEFAULT, host: str = "127.0.0.1") -> Check:
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        probe.bind((host, port))
    except OSError:
        return Check(
            "Dashboard port",
            "warn",
            f"{host}:{port} is already in use",
            f"Use another port: nottra-quant dashboard --port {port + 100}",
        )
    finally:
        probe.close()
    return Check("Dashboard port", "ok", f"{host}:{port} is free")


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
        check_port(port),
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
