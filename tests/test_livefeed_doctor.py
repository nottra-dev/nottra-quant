"""Live feed (real websocket server on localhost, fake ticks), doctor, ci.

The network tests here are explicit: a local websocket server sends fake
tick messages with known exchange timestamps, so the latency assertion is a
real measured difference between two timestamps, not a mock of the code
under test. The drop test closes the server socket and checks that the
dashboard price falls back to REST and says so in the decision log.
"""

from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from nottra_quant import dashboard as dashboard_mod
from nottra_quant import doctor as doctor_mod
from nottra_quant import livefeed as feed_mod
from nottra_quant.dashboard import make_server
from nottra_quant.decisions import DecisionLog
from nottra_quant.livefeed import LiveFeed, backoff_delay, parse_coinbase_ticker


def free_port() -> int:
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    return port


def wait_for(predicate, timeout: float = 20.0, step: float = 0.1) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(step)
    return False


# ---------------------------------------------------------------- parsing


def test_parse_coinbase_ticker_extracts_price_and_exchange_time() -> None:
    tick = parse_coinbase_ticker(
        {"type": "ticker", "price": "46677.50", "time": "2026-12-11T19:32:38.184523Z"}
    )
    assert tick is not None
    assert tick["price"] == 46677.50
    assert tick["exchange_ts"] == datetime(2026, 12, 11, 19, 32, 38, 184523, tzinfo=UTC)
    assert parse_coinbase_ticker({"type": "subscriptions"}) is None
    assert parse_coinbase_ticker({"type": "ticker"}) is None
    assert parse_coinbase_ticker("not a dict") is None


def test_latency_is_measured_not_estimated() -> None:
    exchange = datetime(2026, 12, 11, 19, 32, 38, tzinfo=UTC)
    received = exchange + timedelta(milliseconds=250)
    feed = LiveFeed("ws://127.0.0.1:1", stale_seconds=60.0)
    feed.ingest({"price": 100.0, "exchange_ts": exchange}, received_at=received)
    status = feed.status()
    assert status["available"] is True
    assert status["latency_ms"] == 250.0
    assert "minus the exchange event time" in status["latency_note"]


def test_backoff_grows_and_caps() -> None:
    delays = [backoff_delay(i, base=1.0, cap=8.0) for i in range(5)]
    assert delays == [1.0, 2.0, 4.0, 8.0, 8.0]


def test_stale_feed_falls_back_to_rest_and_says_so() -> None:
    exchange = datetime.now(UTC) - timedelta(seconds=120)
    feed = LiveFeed(
        "ws://127.0.0.1:1",
        rest_price=lambda: {
            "available": True,
            "source": "coinbase",
            "price": 42.5,
            "quote": "USD",
            "ts": datetime.now(UTC).isoformat(),
        },
        stale_seconds=0.05,
    )
    feed.ingest({"price": 10.0, "exchange_ts": exchange})
    feed.mark_disconnected("boom")
    payload = feed.price_payload()
    assert payload["available"] is True
    assert payload["source"] == "rest:coinbase"
    assert payload["price"] == 42.5
    assert payload["feed_state"] == "reconnecting"
    assert "REST" in payload["feed_note"]


# ---------------------------------------------------------------- real socket


class FakeCoinbaseFeed:
    """A tiny websocket server that behaves like the public ticker channel.

    It counts connections and can drop every socket (simulated outage).
    """

    def __init__(self) -> None:
        self.port = free_port()
        self.connections = 0
        self.drop = False
        self._stop = threading.Event()
        self._open: set = set()
        self._lock = threading.Lock()
        self._loop = None
        self._generation = 0
        self.thread = threading.Thread(target=self._serve, daemon=True)

    def start(self) -> FakeCoinbaseFeed:
        self.thread.start()
        assert wait_for(lambda: self._accepting(), timeout=10.0)
        return self

    def _accepting(self) -> bool:
        try:
            with socket.create_connection(("127.0.0.1", self.port), timeout=0.5):
                return True
        except OSError:
            return False

    def crash(self) -> None:
        """Simulate an outage: abort every client socket from the server loop.

        transport.abort() (not close) kills the TCP connection at once:
        the client sees a dropped connection without a close frame, and the
        handler coroutine ends immediately, so the server accepts new clients
        as soon as it heals.
        """
        self.drop = True
        loop = self._loop
        if loop is not None:
            with self._lock:
                sockets = list(self._open)
            for ws in sockets:
                loop.call_soon_threadsafe(lambda w=ws: w.transport.abort())

    def heal(self) -> None:
        with self._lock:
            self._generation += 1
        self.drop = False

    def _serve(self) -> None:
        import websockets

        async def handler(websocket) -> None:
            self.connections += 1
            generation = self._generation
            with self._lock:
                self._open.add(websocket)
            try:
                await websocket.send(json.dumps({"type": "subscriptions", "channels": []}))
                while not self.drop and not self._stop.is_set() and generation == self._generation:
                    now = datetime.now(UTC)
                    message = {
                        "type": "ticker",
                        "price": "50000.00",
                        "time": now.isoformat().replace("+00:00", "Z"),
                    }
                    await websocket.send(json.dumps(message))
                    await asyncio.sleep(0.2)
            except Exception:  # noqa: BLE001 - a dropped socket is the test
                pass
            finally:
                with self._lock:
                    self._open.discard(websocket)

        async def main() -> None:
            self._loop = asyncio.get_running_loop()
            async with websockets.serve(handler, "127.0.0.1", self.port):
                while not self._stop.is_set():
                    await asyncio.sleep(0.1)

        loop = asyncio.new_event_loop()
        self._loop = loop
        try:
            loop.run_until_complete(main())
        finally:
            loop.close()

    def stop(self) -> None:
        self._stop.set()
        self.thread.join(timeout=3.0)


def wait_for_price(feed: LiveFeed, timeout: float = 25.0) -> bool:
    return wait_for(lambda: feed.status()["price"] is not None, timeout=timeout)


def test_livefeed_connects_to_fake_server_and_measures_latency() -> None:
    server = FakeCoinbaseFeed().start()
    feed = LiveFeed(f"ws://127.0.0.1:{server.port}", stale_seconds=10.0)
    try:
        feed.start()
        assert wait_for_price(feed)
        status = feed.status()
        assert status["state"] == "connected"
        assert status["price"] == 50000.0
        assert status["latency_ms"] is not None
        assert 0 <= status["latency_ms"] < 5000
        assert status["received_at"] is not None
        assert status["exchange_ts"] is not None
    finally:
        feed.stop(timeout=3.0)
        server.stop()


def test_livefeed_reconnects_after_server_drop_and_falls_back_to_rest() -> None:
    server = FakeCoinbaseFeed().start()
    transitions: list[str] = []
    feed = LiveFeed(
        f"ws://127.0.0.1:{server.port}",
        rest_price=lambda: {
            "available": True,
            "source": "coinbase",
            "price": 49_999.0,
            "quote": "USD",
            "ts": datetime.now(UTC).isoformat(),
        },
        on_transition=transitions.append,
        stale_seconds=1.0,
    )
    try:
        feed.start()
        assert wait_for_price(feed)
        server.crash()
        # closing the fake sockets from the handler thread is enough:
        # wait for the client feed to notice the drop.
        assert wait_for(lambda: feed.status()["state"] == "reconnecting", timeout=15.0)
        payload = feed.price_payload()
        assert payload["source"].startswith("rest:")
        assert payload["price"] == 49_999.0
        assert "reconnecting" in transitions
        server.heal()
        assert wait_for(lambda: feed.status()["state"] == "connected", timeout=25.0)
        assert server.connections >= 2
    finally:
        feed.stop(timeout=3.0)
        server.stop()


def test_dashboard_price_uses_live_feed(tmp_path: Path) -> None:
    """Integration: /api/price and /api/live-feed served over real HTTP."""
    import urllib.request

    server = FakeCoinbaseFeed().start()
    http = make_server(
        "127.0.0.1",
        free_port(),
        live_ws_url=f"ws://127.0.0.1:{server.port}",
        token="test-token",
    )
    thread = threading.Thread(target=http.serve_forever, daemon=True)
    thread.start()
    try:
        port = http.server_address[1]
        assert wait_for(lambda: http.live_feed.status()["price"] is not None, timeout=25.0)
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/price", timeout=10) as resp:
            payload = json.loads(resp.read().decode())
        assert payload["source"] == "coinbase-ws"
        assert payload["price"] == 50000.0
        assert payload["latency_ms"] is not None
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/live-feed", timeout=10) as resp:
            feed_status = json.loads(resp.read().decode())
        assert feed_status["available"] is True
        assert feed_status["received_at"] is not None
    finally:
        http.shutdown()
        http.server_close()
        if http.live_feed is not None:
            http.live_feed.stop(timeout=3.0)
        server.stop()


def test_livefeed_transition_written_to_decision_log(tmp_path: Path) -> None:
    db = tmp_path / "decisions.sqlite"
    feed_mod.log_transition(db, "reconnecting")
    log = DecisionLog(db)
    try:
        events = log.protection_events(limit=5)
    finally:
        log.close()
    assert events
    assert events[0]["limit_name"] == "livefeed"
    assert "REST" in events[0]["reason"]


# ---------------------------------------------------------------- doctor


def test_doctor_python_check_reports_version() -> None:
    import sys

    check = doctor_mod.check_python()
    assert check.status == "ok"
    assert f"{sys.version_info.major}.{sys.version_info.minor}" in check.detail


def test_doctor_dependencies_missing_module_has_fix() -> None:
    check = doctor_mod.check_dependencies(("definitely_missing_module_xyz",))
    assert check.status == "fail"
    assert "requirements-dev.txt" in check.fix


def test_doctor_data_folder_writable(tmp_path: Path) -> None:
    check = doctor_mod.check_data_folder(tmp_path / "data")
    assert check.status == "ok"
    assert not (tmp_path / "data" / ".doctor_write_test").exists()


def test_doctor_port_busy_warns_with_fix() -> None:
    blocker = socket.socket()
    blocker.bind(("127.0.0.1", 0))
    port = blocker.getsockname()[1]
    try:
        check = doctor_mod.check_port(port)
    finally:
        blocker.close()
    assert check.status == "warn"
    assert "--port" in check.fix


def test_doctor_disk_warns_when_low(tmp_path: Path) -> None:
    def usage(_p):
        return (10_000_000_000, 9_999_999_999, 1)

    check = doctor_mod.check_disk(tmp_path, usage=usage)
    assert check.status == "warn"
    assert check.fix


def test_doctor_network_reachable_and_unreachable() -> None:
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]
    try:
        ok = doctor_mod.check_reachable("local", "127.0.0.1", port)
        refused = doctor_mod.check_reachable("nowhere", "127.0.0.1", free_port(), timeout=0.5)
    finally:
        listener.close()
    assert ok.status == "ok"
    assert refused.status == "warn"
    assert "firewall" in refused.fix


def test_doctor_runs_full_table(tmp_path: Path) -> None:
    result = doctor_mod.doctor(port=free_port(), data_dir=tmp_path / "data")
    names = {row["name"] for row in result["checks"]}
    assert "Python version" in names
    assert "Dependencies" in names
    assert "Disk space" in names
    assert "Data folder write" in names
    assert "Dashboard port" in names
    assert any(n.startswith("Network:") for n in names)
    assert "ok" in result["table"]


def test_risk_state_lives_outside_reports() -> None:
    assert dashboard_mod.RISK_STATE.parent.name == "paper"
    assert dashboard_mod.RISK_STATE.name == "risk_state.json"
