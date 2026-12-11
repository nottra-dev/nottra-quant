"""Tiny network helpers shared by the dashboard and the context sources.

Every call is public and read-only. ``fetch_with_retry`` adds a growing wait
between attempts and a hard cap on the number of attempts, so a dead source
fails in seconds instead of hanging the page.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

DEFAULT_TIMEOUT = 6.0
USER_AGENT = "nottra-quant-dashboard/0.1 (local)"


def http_text(url: str, timeout: float = DEFAULT_TIMEOUT) -> str:
    from urllib.request import Request, urlopen

    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed https urls
        return response.read().decode("utf-8", errors="replace")


def http_json(url: str, timeout: float = DEFAULT_TIMEOUT) -> dict[str, Any]:
    return json.loads(http_text(url, timeout))


def fetch_with_retry(
    fn: Callable[[], Any],
    attempts: int = 3,
    base_delay: float = 0.5,
    sleep: Callable[[float], None] = time.sleep,
) -> Any:
    """Call ``fn`` up to ``attempts`` times, waiting longer after each failure.

    The waits are base_delay, 2x, 4x, ... The last exception is re-raised.
    """
    if attempts < 1:
        raise ValueError("attempts must be >= 1")
    last_error: Exception | None = None
    for index in range(attempts):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - the caller decides what a failure means
            last_error = exc
            if index < attempts - 1:
                sleep(base_delay * (2**index))
    assert last_error is not None
    raise last_error


def timed_call(
    fn: Callable[[], Any],
    attempts: int = 3,
    base_delay: float = 0.5,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.perf_counter,
) -> tuple[Any, float, str | None, int]:
    """Run ``fn`` with retry. Return (value, latency_ms, error, attempts_used)."""
    calls = {"n": 0}

    def counted() -> Any:
        calls["n"] += 1
        return fn()

    start = clock()
    try:
        value = fetch_with_retry(counted, attempts=attempts, base_delay=base_delay, sleep=sleep)
        return value, (clock() - start) * 1000.0, None, calls["n"]
    except Exception as exc:  # noqa: BLE001
        return None, (clock() - start) * 1000.0, f"{exc.__class__.__name__}: {exc}"[:200], calls["n"]
