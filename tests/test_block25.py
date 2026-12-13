"""Block 25: anti-hang launcher — log, real timeout, one retry.

The launcher is ``scripts/run_task.ps1``. These tests run it for real
with a fake command that sleeps: with a 3-second timeout the attempt
must be killed near 3 s (not at the fake 60 s sleep), a ``TIMEOUT``
line must land in the task log, and the retry must run a second
attempt. A fast command must pass with exit 0 and START/END/OK lines.
Windows-only: the launcher is PowerShell.
"""
from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RUN_TASK = ROOT / "scripts" / "run_task.ps1"
pytestmark = pytest.mark.skipif(os.name != "nt", reason="launcher is Windows PowerShell")


def _run_launcher(tmp_path: Path, name: str, script_body: str,
                  timeout_s: int = 3, retries: int = 1) -> tuple[subprocess.CompletedProcess, Path]:
    fake = tmp_path / "fake_cmd.py"
    fake.write_text(script_body, encoding="utf-8")
    log_dir = tmp_path / "logs"
    env = dict(os.environ)
    env["TASK_LOG_DIR"] = str(log_dir)
    env["TASK_TIMEOUT_S"] = str(timeout_s)
    env["TASK_RETRIES"] = str(retries)
    env["TASK_PYTHON"] = os.sys.executable
    proc = subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
         "-File", str(RUN_TASK), "-Name", name,
         "-CommandArgs", f"{fake}"],
        capture_output=True, text=True, timeout=120, env=env, cwd=str(ROOT),
    )
    return proc, log_dir / f"{name}.log"


def test_launcher_timeout_kills_and_retries(tmp_path: Path) -> None:
    body = "import time\nprint('fake start', flush=True)\ntime.sleep(60)\nprint('fake done', flush=True)\n"
    t0 = time.time()
    proc, log = _run_launcher(tmp_path, "sleeper", body, timeout_s=3, retries=1)
    elapsed = time.time() - t0
    text = log.read_text(encoding="utf-8")
    # Two attempts (first + one retry), each killed near 3 s, never 60 s.
    assert elapsed < 40
    assert text.count("TIMEOUT") == 2
    assert "attempt=1" in text and "attempt=2" in text
    assert "FAIL" in text
    assert proc.returncode != 0
    assert "fake done" not in text


def test_launcher_fast_command_ok(tmp_path: Path) -> None:
    body = "print('hello from fake')\n"
    proc, log = _run_launcher(tmp_path, "fast", body, timeout_s=30, retries=1)
    text = log.read_text(encoding="utf-8")
    assert proc.returncode == 0
    assert "START" in text and "END" in text and "exit=0" in text
    assert "OK" in text
    assert "hello from fake" in text
    assert "TIMEOUT" not in text


def test_launcher_failure_retries_once(tmp_path: Path) -> None:
    body = "import sys\nprint('boom', flush=True)\nsys.exit(3)\n"
    proc, log = _run_launcher(tmp_path, "failer", body, timeout_s=30, retries=1)
    text = log.read_text(encoding="utf-8")
    assert proc.returncode == 3
    assert text.count("START") == 2
    assert text.count("attempt=1") >= 1 and "attempt=2" in text
    assert "boom" in text
