"""Block 43: Kraken public Ticker, read-only, no key.

Endpoint: GET https://api.kraken.com/0/public/Ticker?pair=XBTUSD
The last-traded price is result.<pair>.c[0]. Public pair names differ
(XBT for BTC, XXRPZUSD for XRP); the connector returns the first result
key when the pair key is generic. One retry on timeout or network error.
HTTP errors and a non-empty error list are recorded with their real code.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any

NAME = "Kraken"
URL = "https://api.kraken.com/0/public/Ticker"
TIMEOUT_S = 10.0
MAX_ATTEMPTS = 2

SYMBOLS = {
    "BTC/USD": "XBTUSD",
    "XRP/USD": "XRPUSD",
    "ETH/USD": "ETHUSD",
    "SOL/USD": "SOLUSD",
    "BNB/USD": "BNBUSD",
}


def venue_symbol(symbol: str) -> str:
    return SYMBOLS.get(symbol, symbol.replace("/", ""))


def parse_kraken(body: Any, symbol: str) -> float:
    """Parse one real Kraken Ticker body. Raises ValueError if bad."""
    if not isinstance(body, dict):
        raise ValueError("_kraken_missing_price")
    errors = body.get("error") or []
    if errors:
        raise ValueError("_kraken_api_error")
    result = body.get("result") or {}
    if not result:
        raise ValueError("_kraken_missing_price")
    first = next(iter(result.values()))
    last = (first.get("c") or [None])[0]
    if last is None:
        raise ValueError("_kraken_missing_price")
    return float(last)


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
    """Read one public Kraken last-trade price. Never raises."""
    import requests

    http = session or requests
    ref = now or datetime.now(UTC)
    venue = venue_symbol(symbol)
    last_err = "unknown"
    last_status: int | None = None
    started = time.perf_counter()
    for attempt in range(MAX_ATTEMPTS):
        try:
            resp = http.get(URL, params={"pair": venue},
                            headers={"User-Agent": "nottra-quant research"},
                            timeout=timeout)
        except Exception as exc:  # noqa: BLE001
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
            price = parse_kraken(resp.json(), symbol)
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
