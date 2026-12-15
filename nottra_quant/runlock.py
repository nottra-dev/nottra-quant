"""One execution at a time for CLI commands that write shared files.

A lock is a file created with O_CREAT|O_EXCL. If another process already
holds the same lock, the command stops with a clear Italian message instead
of writing on top of the other run. A lock older than six hours (for example
after a PC stop mid-write) is treated as stale and replaced once. Tests can
move the lock folder with the environment variable ``NOTTRA_LOCK_DIR``.
"""

from __future__ import annotations

import contextlib
import json
import os
import time
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STALE_SECONDS = 6 * 3600


class LockBusy(RuntimeError):
    """Raised when another run already holds the same lock."""


def lock_dir() -> Path:
    override = os.environ.get("NOTTRA_LOCK_DIR")
    return Path(override) if override else ROOT / "paper" / "locks"


@contextlib.contextmanager
def exclusive_run(
    name: str,
    *,
    lock_dir_path: Path | None = None,
    stale_seconds: float = STALE_SECONDS,
) -> Iterator[Path]:
    """Hold ``<name>.lock`` until the block ends; stop early if it is busy."""
    folder = Path(lock_dir_path) if lock_dir_path is not None else lock_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}.lock"
    payload = json.dumps(
        {"pid": os.getpid(), "at": time.time(), "name": name}
    ).encode("utf-8")
    for attempt in range(2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            try:
                age = time.time() - path.stat().st_mtime
            except OSError:
                age = 0.0
            if attempt == 0 and age > stale_seconds:
                with contextlib.suppress(OSError):
                    path.unlink()
                continue
            raise LockBusy(
                f"un'altra esecuzione di '{name}' e' in corso (lock: {path})"
            ) from None
        try:
            os.write(fd, payload)
        finally:
            os.close(fd)
        break
    try:
        yield path
    finally:
        with contextlib.suppress(OSError):
            path.unlink()
