"""Live price feed over the public Coinbase websocket, with REST fallback.

No key, no account. The feed subscribes to the public ``ticker`` channel for
``BTC-USD``, keeps the last trade price and the exchange timestamp that came
with it, and measures the latency as *local receive time minus exchange
event time* — a measured difference of two clocks, never an estimate of
network speed.

If the socket drops, the feed reconnects with growing waits (1s, 2s, 4s, …
capped) and, while it is down, the dashboard price falls back to the REST
ticker (Coinbase, then Kraken). Every transition is written to the decision
log (``protection_events`` with ``limit_name`` = ``livefeed``) so the page
never shows a dead feed as live.

Only ``websockets`` (already a transitive dependency of Freqtrade through
aiohttp's ecosystem and pinned in ``requirements.txt`` from block 5) is used.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

COINBASE_WS_URL = "wss://ws-feed.exchange.coinbase.com"
DEFAULT_PAIR = "BTC-USD"
STALE_SECONDS = 20.0


def parse_coinbase_ticker(message: Any) -> dict[str, Any] | None:
    """One ticker message -> price + exchange time. Anything else -> None."""
    if not isinstance(message, dict) or message.get("type") != "ticker":
        return None
    try:
        price = float(message["price"])
    except (KeyError, TypeError, ValueError):
        return None
    raw_time = message.get("time")
    exchange_ts: datetime | None = None
    if isinstance(raw_time, str) and raw_time:
        try:
            parsed = datetime.fromisoformat(raw_time.replace("Z", "+00:00"))
            exchange_ts = parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
        except ValueError:
            exchange_ts = None
    return {"price": price, "exchange_ts": exchange_ts, "raw_time": raw_time}


def backoff_delay(attempt: int, base: float = 1.0, cap: float = 30.0) -> float:
    """Growing wait before reconnect attempt ``attempt`` (0-based)."""
    return min(cap, base * (2.0**attempt))


class LiveFeed:
    """One websocket connection, kept alive in a background thread.

    The object is importable and testable without a network: callers can feed
    it parsed ticks through :meth:`ingest` and read :meth:`status` at any
    time. ``on_transition`` is called with a short string whenever the state
    changes (connected / disconnected / reconnecting), so the dashboard can
    log the event once, not on every poll.
    """

    def __init__(
        self,
        url: str = COINBASE_WS_URL,
        pair: str = DEFAULT_PAIR,
        *,
        rest_price: Callable[[], dict[str, Any]] | None = None,
        on_transition: Callable[[str], None] | None = None,
        base_delay: float = 1.0,
        cap_delay: float = 30.0,
        stale_seconds: float = STALE_SECONDS,
    ) -> None:
        self.url = url
        self.pair = pair
        self._rest_price = rest_price
        self._on_transition = on_transition
        self._base_delay = base_delay
        self._cap_delay = cap_delay
        self._stale_seconds = stale_seconds
        self._lock = threading.Lock()
        self._price: float | None = None
        self._exchange_ts: datetime | None = None
        self._received_at: datetime | None = None
        self._received_monotonic: float | None = None
        self._state = "disconnected"
        self._attempts = 0
        self._last_error: str | None = None
        self._rest_note: str | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._loop: asyncio.AbstractEventLoop | None = None
        self.tick_log: list[dict[str, Any]] = []

    # -- state -----------------------------------------------------------
    def _set_state(self, state: str) -> None:
        changed = False
        with self._lock:
            if self._state != state:
                self._state = state
                changed = True
        if changed and self._on_transition is not None:
            with contextlib.suppress(Exception):  # logging must never kill the feed
                self._on_transition(state)

    def ingest(self, tick: dict[str, Any], received_at: datetime | None = None) -> None:
        """Store one parsed tick. The latency is measured here."""
        received = received_at or datetime.now(UTC)
        exchange_ts = tick.get("exchange_ts")
        latency_ms = None
        if exchange_ts is not None:
            latency_ms = round((received - exchange_ts).total_seconds() * 1000.0, 1)
        self.tick_log.append(
            {
                "price": float(tick["price"]),
                "exchange_ts": exchange_ts.isoformat() if exchange_ts else None,
                "received_at": received.isoformat(),
                "latency_ms": latency_ms,
            }
        )
        with self._lock:
            self._price = float(tick["price"])
            self._exchange_ts = tick.get("exchange_ts")
            self._received_at = received
            self._received_monotonic = time.monotonic()
            self._attempts = 0
            self._last_error = None
            self._rest_note = None
        self._set_state("connected")

    def mark_disconnected(self, error: str | None = None) -> None:
        with self._lock:
            self._attempts += 1
            if error:
                self._last_error = error[:200]
        self._set_state("reconnecting")

    def note_rest_fallback(self, note: str) -> None:
        with self._lock:
            self._rest_note = note[:200]

    def tick_stats(self, limit: int | None = None) -> dict[str, Any]:
        rows = self.tick_log if limit is None else self.tick_log[-limit:]
        latencies = [r["latency_ms"] for r in rows if r.get("latency_ms") is not None]
        stats: dict[str, Any] = {
            "ticks": len(rows),
            "first_received_at": rows[0]["received_at"] if rows else None,
            "last_received_at": rows[-1]["received_at"] if rows else None,
            "first_price": rows[0]["price"] if rows else None,
            "last_price": rows[-1]["price"] if rows else None,
        }
        if latencies:
            stats["latency_min_ms"] = min(latencies)
            stats["latency_avg_ms"] = round(sum(latencies) / len(latencies), 1)
            stats["latency_max_ms"] = max(latencies)
            stats["latency_samples"] = len(latencies)
        else:
            stats.update({"latency_min_ms": None, "latency_avg_ms": None,
                          "latency_max_ms": None, "latency_samples": 0})
        return stats

    def is_fresh(self) -> bool:
        with self._lock:
            received = self._received_monotonic
        if received is None:
            return False
        return (time.monotonic() - received) <= self._stale_seconds

    def _fresh_locked(self) -> bool:
        # caller holds the lock
        if self._received_monotonic is None:
            return False
        return (time.monotonic() - self._received_monotonic) <= self._stale_seconds

    def status(self) -> dict[str, Any]:
        with self._lock:
            price = self._price
            exchange_ts = self._exchange_ts
            received_at = self._received_at
            state = self._state
            attempts = self._attempts
            last_error = self._last_error
            rest_note = self._rest_note
        fresh = False
        with self._lock:
            fresh = price is not None and self._fresh_locked()
        latency_ms: float | None = None
        if exchange_ts is not None and received_at is not None:
            latency_ms = round((received_at - exchange_ts).total_seconds() * 1000.0, 1)
        return {
            "available": bool(fresh and self._state == "connected"),
            "state": state,
            "pair": self.pair,
            "url": self.url,
            "price": price if fresh else None,
            "last_price_seen": price,
            "exchange_ts": exchange_ts.isoformat() if exchange_ts else None,
            "received_at": received_at.isoformat() if received_at else None,
            "latency_ms": latency_ms,
            "latency_note": (
                "measured: local receive time minus the exchange event time "
                "carried by the tick"
                if latency_ms is not None
                else "no exchange timestamp received yet"
            ),
            "attempts": attempts,
            "next_delay_s": round(backoff_delay(attempts, self._base_delay, self._cap_delay), 1),
            "last_error": last_error,
            "rest_note": rest_note,
            "stale_seconds": self._stale_seconds,
        }

    def price_payload(self) -> dict[str, Any]:
        """Dashboard shape: live websocket price, or REST while down/stale."""
        current = self.status()
        if current["available"]:
            return {
                "available": True,
                "pair": "BTC/USD",
                "source": "coinbase-ws",
                "price": current["price"],
                "quote": "USD",
                "ts": current["received_at"],
                "exchange_ts": current["exchange_ts"],
                "latency_ms": current["latency_ms"],
                "feed_state": current["state"],
            }
        payload: dict[str, Any] = {
            "available": False,
            "pair": "BTC/USD",
            "source": "non disponibile",
            "price": None,
            "quote": "USD",
            "ts": datetime.now(UTC).isoformat(),
            "feed_state": current["state"],
            "feed_note": (
                "live feed down or stale; showing the REST price and saying so"
            ),
            "last_price_seen": current["last_price_seen"],
            "last_received_at": current["received_at"],
            "attempts": current["attempts"],
            "last_error": current["last_error"],
        }
        if self._rest_price is not None:
            try:
                rest = self._rest_price()
            except Exception as exc:  # noqa: BLE001 - the page must degrade, not crash
                rest = {"available": False, "reason": f"{exc.__class__.__name__}: {exc}"[:200]}
            payload["rest"] = rest
            if rest.get("available"):
                payload["available"] = True
                payload["source"] = f"rest:{rest.get('source', 'unknown')}"
                payload["price"] = rest.get("price")
                payload["ts"] = rest.get("ts")
                self.note_rest_fallback(
                    f"REST {rest.get('source')} at {rest.get('price')}"
                )
            else:
                payload["reason"] = rest.get("reason") or "REST price unavailable"
        return payload

    # -- background run ---------------------------------------------------
    def start(self) -> threading.Thread:
        if self._thread is not None and self._thread.is_alive():
            return self._thread
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run_thread, name="nottra-livefeed", daemon=True
        )
        self._thread.start()
        return self._thread

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        loop = self._loop
        if loop is not None and loop.is_running():
            loop.call_soon_threadsafe(loop.stop)
        if self._thread is not None:
            self._thread.join(timeout=timeout)
        self._set_state("disconnected")

    def _run_thread(self) -> None:
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._run())
        except Exception:  # noqa: BLE001 - the thread must end cleanly
            pass
        finally:
            with contextlib.suppress(Exception):
                loop.close()
            self._loop = None

    async def _run(self) -> None:
        import websockets

        subscribe = json.dumps(
            {
                "type": "subscribe",
                "product_ids": [self.pair],
                "channels": ["ticker"],
            }
        )
        while not self._stop.is_set():
            self._set_state("connecting")
            try:
                async with websockets.connect(
                    self.url, open_timeout=15, ping_interval=20, ping_timeout=20
                ) as socket:
                    await socket.send(subscribe)
                    self._set_state("connected")
                    while not self._stop.is_set():
                        try:
                            raw = await asyncio.wait_for(socket.recv(), timeout=5.0)
                        except TimeoutError:
                            continue
                        tick = parse_coinbase_ticker(json.loads(raw))
                        if tick is not None:
                            self.ingest(tick)
            except Exception as exc:  # noqa: BLE001 - any drop reconnects
                if self._stop.is_set():
                    break
                self.mark_disconnected(f"{exc.__class__.__name__}: {exc}"[:200])
                delay = backoff_delay(self._attempts, self._base_delay, self._cap_delay)
                # Interruptible wait: sleep in short slices so stop() is honoured.
                waited = 0.0
                while waited < delay and not self._stop.is_set():
                    step = min(0.25, delay - waited)
                    await asyncio.sleep(step)
                    waited += step


def log_transition(db_path: str | Path, state: str) -> None:
    """Write one live-feed transition to the decision log, once per change."""
    from .decisions import DecisionLog

    reasons = {
        "connected": "live feed connected (Coinbase websocket, public ticker)",
        "reconnecting": "live feed lost; reconnecting with growing waits; "
        "the dashboard falls back to the REST price and says so",
        "connecting": "live feed connecting",
        "disconnected": "live feed stopped",
    }
    reason = reasons.get(state, f"live feed state: {state}")
    log = DecisionLog(db_path)
    try:
        log.record_protection(
            datetime.now(UTC), DEFAULT_PAIR.replace("-", "/"), "livefeed", reason
        )
    finally:
        log.close()
