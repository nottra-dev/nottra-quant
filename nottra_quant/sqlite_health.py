"""Read-only SQLite checks with a clear message when a file is damaged.

The paper system writes its logs from the dashboard, from the CLI and from the
dry-run process. If the PC stops during a write, or two processes write the
same file without coordination, SQLite can leave a damaged b-tree. This module
opens the file read-only, runs ``PRAGMA integrity_check`` and reports the real
error. It never changes the file.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any


def check_sqlite(path: str | Path) -> dict[str, Any]:
    """Return ok, reason and the file path. Read-only, never repairs."""
    target = Path(path)
    if not target.exists():
        return {"ok": False, "reason": "file non trovato", "path": str(target)}
    try:
        uri = target.resolve().as_uri() + "?mode=ro"
        connection = sqlite3.connect(uri, uri=True, timeout=2.0)
        try:
            rows = connection.execute("PRAGMA integrity_check").fetchall()
        finally:
            connection.close()
    except (sqlite3.Error, OSError) as exc:
        return {
            "ok": False,
            "reason": f"{exc.__class__.__name__}: {exc}",
            "path": str(target),
        }
    problems = [str(row[0]) for row in rows if str(row[0]).strip().lower() != "ok"]
    return {
        "ok": not problems,
        "reason": "; ".join(problems)[:500] if problems else "ok",
        "path": str(target),
    }


def corrupt_message(path: str | Path, reason: str) -> str:
    """Plain Italian explanation with the probable cause and the safe steps."""
    return (
        f"FILE SQLITE DANNEGGIATO: {path} non si legge ({reason}).\n"
        "Il file NON e' stato modificato da questo controllo.\n"
        "Perche' succede: il PC si e' spento durante una scrittura, oppure due "
        "processi (dashboard, CLI, Freqtrade) hanno scritto lo stesso file insieme.\n"
        "Cosa fare: ferma dashboard e Freqtrade, copia il file da parte, poi "
        "ripristina un backup. Se non hai un backup, il registro va ricreato: "
        "le righe non leggibili non si recuperano da sole."
    )
