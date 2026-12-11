"""Atomic file writes for every state file.

A reader must never see half a JSON document. The text goes to a temporary
file in the same folder, is flushed to disk, and is then renamed over the
target. The rename is atomic on the same filesystem, so a crash leaves either
the old file or the new one, never a torn one.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any


def atomic_write_text(path: str | Path, text: str, mode: int | None = None) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=target.name + ".", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        if mode is not None:
            tmp.chmod(mode)
        tmp.replace(target)
        if mode is not None:
            target.chmod(mode)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return target


def atomic_write_json(
    path: str | Path, payload: Any, mode: int | None = None, indent: int = 2
) -> Path:
    return atomic_write_text(path, json.dumps(payload, indent=indent, default=str), mode)
