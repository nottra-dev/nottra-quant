"""Block 43: Binance public spot price, read-only, no key.

Endpoint: GET https://api.binance.com/api/v3/ticker/price?symbol=BTCUSDT
No account and no key are needed for this public price read. One retry
on timeout or network error. On HTTP error the real code is recorded.
No price is ever invented: a failure returns available=False.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any

NAME = "Binance"
URL = "https://api.binance.com/api/v3/ticker/price"
TIMEOUT_S = 10.0
MAX_ATTEMPTS = 2  # first try + one retry

SYMBOLS = {
    "BTC/USD": "BTCUSDT",
    "XRP/USD": "XRPUSDT",
    "ETH/USD": "ETHUSDT",
    "SOL/USD": "SOLUSDT",
    "BNB/USD": "BNBUSDT",
}


def venue_symbol(symbol: str) -> str:
    return SYMBOLS.get(symbol, symbol.replace("/", "") + "USDT")


def parse_binance(body: Any, symbol: str) -> float:
    """Parse one real Binance ticker/price body. Raises ValueError if bad."""
    if not isinstance(body, dict) or "price" not in body:
        raise ValueError("_binance_missing_price")
    return float(body["price"])


def _unavailable(symbol: str, reason: str, ms: int, http_status: int | None,
                 read_at: str | None = None) -> dict[str, Any]:
    return {
        "exchange": NAME, "symbol": symbol, "price": None, "available": False,
        "feed_id": f"public:{NAME.lower()}", "feed_kind": "broker",
        "feed_label": f"feed exchange pubblico {NAME}",
        "source": NAME, "quoted_at": None, "age_s": None,
        "response_ms": ms, "http_status": http_status, "reason": reason,
        "read_at": read_at or datetime.now(UTC).isoformat(),
    }


def fetch_price(symbol: str, *, session: Any = None, timeout: float = TIMEOUT_S,
                now: datetime | None = None) -> dict[str, Any]:
    """Read one public Binance price. Never raises; failure is declared."""
    import requests

    http = session or requests
    ref = now or datetime.now(UTC)
    venue = venue_symbol(symbol)
    last_err = "unknown"
    last_status: int | None = None
    started = time.perf_counter()
    for attempt in range(MAX_ATTEMPTS):
        try:
            resp = http.get(URL, params={"symbol": venue},
                            headers={"User-Agent": "nottra-quant research"},
                            timeout=timeout)
        except Exception as exc:  # noqa: BLE001 - timeout/conn error -> one retry
            last_err = f"timeout/connessione ({type(exc).__name__})"
            last_status = None
            if attempt + 1 < MAX_ATTEMPTS:
                continue
            ms = round((time.perf_counter() - started) * 1000)
            return _unavailable(symbol, last_err, ms, last_status, ref.isoformat())
        last_status = int(resp.status_code)
        if resp.status_code >= 400:
            last_err = f"HTTP {resp.status_code}"
            if attempt + 1 < MAX_ATTEMPTS:
                continue
            break
        try:
            price = parse_binance(resp.json(), symbol)
        except (TypeError, ValueError):
            ms = round((time.perf_counter() - started) * 1000)
            return _unavailable(symbol, "risposta senza prezzo leggibile", ms,
                                last_status, ref.isoformat())
        ms = round((time.perf_counter() - started) * 1000)
        return {
            "exchange": NAME, "symbol": symbol, "venue_symbol": venue,
            "price": price, "available": True,
            "feed_id": f"public:{NAME.lower()}", "feed_kind": "broker",
            "feed_label": f"feed exchange pubblico {NAME}",
            "source": NAME, "quoted_at": ref.isoformat(), "age_s": 0.0,
            "response_ms": ms, "http_status": last_status, "reason": "",
            "read_at": ref.isoformat(),
        }
    ms = round((time.perf_counter() - started) * 1000)
    return _unavailable(symbol, last_err, ms, last_status, ref.isoformat())
