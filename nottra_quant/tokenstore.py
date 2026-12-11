"""Local dashboard token: generated on first start, kept out of the repo.

The file ``paper/dashboard_token.txt`` holds one random token with mode 0600.
It is never printed and never written to a log. Reading the dashboard needs
no token; commands (pause, stop, restart, risk-resume) need the token. A
wrong token is a 401 and the attempt is logged without the token itself.
"""

from __future__ import annotations

import hmac
import json
import secrets
from datetime import UTC, datetime
from pathlib import Path

from .files import atomic_write_text

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT / "paper"
TOKEN_PATH = PAPER / "dashboard_token.txt"
AUDIT_LOG = PAPER / "dashboard_audit.jsonl"


def token_path() -> Path:
    return TOKEN_PATH


def ensure_token(path: Path | None = None) -> str:
    """Create the token on first use. Returns the token, creates nothing twice."""
    target = Path(path) if path is not None else TOKEN_PATH
    if target.exists():
        return target.read_text(encoding="utf-8").strip()
    token = secrets.token_urlsafe(32)
    atomic_write_text(target, token + "\n", mode=0o600)
    return token


def read_token(path: Path | None = None) -> str:
    target = Path(path) if path is not None else TOKEN_PATH
    if not target.exists():
        return ""
    return target.read_text(encoding="utf-8").strip()


def token_ok(provided: str | None, expected: str) -> bool:
    if not provided or not expected:
        return False
    return hmac.compare_digest(provided, expected)


def audit(event: str, detail: str = "", path: Path | None = None) -> None:
    """Append one audit row. The token itself is never written."""
    target = Path(path) if path is not None else AUDIT_LOG
    target.parent.mkdir(parents=True, exist_ok=True)
    row = {
        "ts": datetime.now(UTC).isoformat(),
        "event": event,
        "detail": detail,
    }
    with target.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row) + "\n")


def file_mode(path: Path | None = None) -> int | None:
    target = Path(path) if path is not None else TOKEN_PATH
    if not target.exists():
        return None
    return target.stat().st_mode & 0o777
