"""Real-world context sources: public, free, no account, no key.

Each source answers with the same shape: name, value, the UTC time of the
attempt, the latency in milliseconds, the time of the data itself when the
source gives one, and a status: ``ok``, ``in ritardo`` (slow) or ``caduta``
(down). A down source stays visible as down, with the reason. Nothing here is
estimated: a missing field is reported as missing, never invented.

Sources, each with a reserve where one exists without a key:

- Fear & Greed Index (Alternative.me), one value per day;
- global market: BTC dominance and total capitalisation (CoinGecko first,
  CoinLore as reserve);
- derivatives: funding rate and open interest (Bybit first, Binance futures
  as reserve). Binance exposes no USD open-interest field, so the reserve
  reports the contract count and marks the USD value as not available;
- RSS headlines live in ``dashboard.py`` and are added by the page.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any

from .net import fetch_with_retry, http_json, timed_call

FEAR_GREED_URL = "https://api.alternative.me/fng/?limit=2"
FEAR_GREED_HISTORY_URL = "https://api.alternative.me/fng/?limit=2500"
COINGECKO_GLOBAL_URL = "https://api.coingecko.com/api/v3/global"
COINLORE_GLOBAL_URL = "https://api.coinlore.net/api/global/"
BYBIT_TICKER_URL = "https://api.bybit.com/v5/market/tickers?category=linear&symbol={symbol}"
BINANCE_PREMIUM_URL = "https://fapi.binance.com/fapi/v1/premiumIndex?symbol={symbol}"
BINANCE_OPEN_INTEREST_URL = "https://fapi.binance.com/fapi/v1/openInterest?symbol={symbol}"

SLOW_MS = 5000.0

__all__ = [
    "context_overview",
    "derivatives",
    "fear_greed",
    "fear_greed_history",
    "fetch_with_retry",
    "global_market",
    "parse_binance_open_interest",
    "parse_binance_premium",
    "parse_bybit_ticker",
    "parse_coingecko_global",
    "parse_coinlore_global",
    "parse_fear_greed",
    "source_status",
]


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _http_json(url: str, timeout: float = 6.0) -> dict[str, Any]:
    return http_json(url, timeout)


def source_status(ok: bool, latency_ms: float, slow_ms: float = SLOW_MS) -> str:
    if not ok:
        return "caduta"
    return "in ritardo" if latency_ms >= slow_ms else "ok"


def _epoch_iso(seconds: float | None) -> str | None:
    if seconds is None:
        return None
    return datetime.fromtimestamp(seconds, tz=UTC).isoformat()


def _result(
    name: str,
    ok: bool,
    value: Any,
    latency_ms: float,
    attempts: int,
    errors: dict[str, str] | None = None,
    source_ts: str | None = None,
    attempted_at: str | None = None,
    slow_ms: float = SLOW_MS,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "name": name,
        "available": ok and value is not None,
        "status": source_status(ok, latency_ms, slow_ms),
        "value": value,
        "fetched_at": attempted_at or now_iso(),
        "latency_ms": round(latency_ms, 1),
        "attempts": attempts,
        "source_ts": source_ts,
        "errors": errors or {},
    }
    if not payload["available"] and errors:
        payload["reason"] = "; ".join(f"{key}: {text}" for key, text in errors.items())
    return payload


def parse_fear_greed(payload: dict[str, Any]) -> dict[str, Any]:
    rows = payload.get("data") or []
    if not rows:
        raise ValueError("no data rows in the Fear & Greed answer")
    newest = rows[0]
    return {
        "value": int(newest["value"]),
        "classification": str(newest.get("value_classification", "")),
        "source_ts": _epoch_iso(float(newest["timestamp"])),
        "source": "alternative.me",
    }


def fear_greed(
    fetcher: Any = None,
    url: str = FEAR_GREED_URL,
    attempts: int = 3,
    base_delay: float = 0.5,
    sleep: Any = time.sleep,
    slow_ms: float = SLOW_MS,
) -> dict[str, Any]:
    fetch = fetcher or _http_json
    attempted_at = now_iso()
    raw, latency, error, used = timed_call(
        lambda: fetch(url, timeout=6.0), attempts=attempts, base_delay=base_delay, sleep=sleep
    )
    if error is not None:
        return _result(
            "Fear & Greed Index", False, None, latency, used,
            errors={"alternative.me": error}, attempted_at=attempted_at, slow_ms=slow_ms,
        )
    try:
        value = parse_fear_greed(raw)
    except (KeyError, TypeError, ValueError) as exc:
        return _result(
            "Fear & Greed Index", False, None, latency, used,
            errors={"alternative.me": f"{exc.__class__.__name__}: {exc}"},
            attempted_at=attempted_at, slow_ms=slow_ms,
        )
    return _result(
        "Fear & Greed Index", True, value, latency, used,
        source_ts=value["source_ts"], attempted_at=attempted_at, slow_ms=slow_ms,
    )


def fear_greed_history(
    fetcher: Any = None,
    url: str = FEAR_GREED_HISTORY_URL,
    attempts: int = 3,
    base_delay: float = 0.5,
    sleep: Any = time.sleep,
) -> list[dict[str, Any]]:
    """Daily rows, oldest first: [{date, value, classification}]. Raises on failure."""
    fetch = fetcher or _http_json
    payload = fetch_with_retry(
        lambda: fetch(url, timeout=15.0), attempts=attempts, base_delay=base_delay, sleep=sleep
    )
    rows = []
    for row in payload.get("data") or []:
        rows.append(
            {
                "date": _epoch_iso(float(row["timestamp"])) or "",
                "value": int(row["value"]),
                "classification": str(row.get("value_classification", "")),
            }
        )
    rows.sort(key=lambda item: item["date"])
    return rows


def parse_coingecko_global(payload: dict[str, Any]) -> dict[str, Any]:
    data = payload.get("data") or {}
    percentages = data.get("market_cap_percentage") or {}
    totals = data.get("total_market_cap") or {}
    return {
        "source": "coingecko",
        "btc_dominance_pct": percentages.get("btc"),
        "eth_dominance_pct": percentages.get("eth"),
        "total_market_cap_usd": totals.get("usd"),
        "source_ts": _epoch_iso(data.get("updated_at")),
    }


def parse_coinlore_global(payload: Any) -> dict[str, Any]:
    rows = payload if isinstance(payload, list) else payload.get("data", [])
    if not rows:
        raise ValueError("no rows in the CoinLore answer")
    row = rows[0]

    def number(key: str) -> float | None:
        raw = row.get(key)
        try:
            return float(raw) if raw is not None else None
        except (TypeError, ValueError):
            return None

    return {
        "source": "coinlore (fallback)",
        "btc_dominance_pct": number("btc_d"),
        "eth_dominance_pct": number("eth_d"),
        "total_market_cap_usd": number("total_mcap"),
        "source_ts": None,
    }


def _has_global_value(value: dict[str, Any]) -> bool:
    return value.get("btc_dominance_pct") is not None or value.get("total_market_cap_usd") is not None


def global_market(
    fetcher: Any = None,
    primary_url: str = COINGECKO_GLOBAL_URL,
    reserve_url: str = COINLORE_GLOBAL_URL,
    attempts: int = 3,
    base_delay: float = 0.5,
    sleep: Any = time.sleep,
    slow_ms: float = SLOW_MS,
) -> dict[str, Any]:
    fetch = fetcher or _http_json
    attempted_at = now_iso()
    errors: dict[str, str] = {}
    raw, latency, error, used = timed_call(
        lambda: fetch(primary_url, timeout=6.0),
        attempts=attempts, base_delay=base_delay, sleep=sleep,
    )
    value: dict[str, Any] | None = None
    total_latency = latency
    total_used = used
    if error is not None:
        errors["coingecko"] = error
    else:
        try:
            value = parse_coingecko_global(raw)
            if not _has_global_value(value):
                errors["coingecko"] = "btc dominance and total capitalisation fields missing"
                value = None
        except (TypeError, ValueError, AttributeError) as exc:
            errors["coingecko"] = f"{exc.__class__.__name__}: {exc}"[:200]
            value = None
    if value is None:
        raw2, latency2, error2, used2 = timed_call(
            lambda: fetch(reserve_url, timeout=6.0),
            attempts=attempts, base_delay=base_delay, sleep=sleep,
        )
        total_latency += latency2
        total_used += used2
        if error2 is not None:
            errors["coinlore"] = error2
        else:
            try:
                value = parse_coinlore_global(raw2)
            except (TypeError, ValueError, AttributeError, KeyError) as exc:
                errors["coinlore"] = f"{exc.__class__.__name__}: {exc}"[:200]
    if value is None:
        return _result(
            "Global market (dominance, capitalisation)", False, None,
            total_latency, total_used, errors=errors,
            attempted_at=attempted_at, slow_ms=slow_ms,
        )
    return _result(
        "Global market (dominance, capitalisation)", True, value,
        total_latency, total_used, errors=errors,
        source_ts=value.get("source_ts"), attempted_at=attempted_at, slow_ms=slow_ms,
    )


def parse_bybit_ticker(payload: dict[str, Any]) -> dict[str, Any]:
    listing = ((payload.get("result") or {}).get("list") or [None])[0]
    if listing is None:
        raise ValueError("no ticker in the Bybit answer")
    ts_ms = listing.get("timestamp")
    source_ts = None
    if ts_ms is not None:
        source_ts = _epoch_iso(float(ts_ms) / 1000.0)
    return {
        "source": "bybit",
        "symbol": str(listing.get("symbol", "")),
        "funding_rate": listing.get("fundingRate"),
        "open_interest_contracts": listing.get("openInterest"),
        "open_interest_usd": listing.get("openInterestValue"),
        "source_ts": source_ts,
    }


def parse_binance_premium(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "source": "binance futures (fallback)",
        "symbol": str(payload.get("symbol", "")),
        "funding_rate": payload.get("lastFundingRate"),
        "open_interest_contracts": None,
        "open_interest_usd": None,
        "source_ts": _epoch_iso(float(payload["time"]) / 1000.0) if payload.get("time") else None,
    }


def parse_binance_open_interest(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "open_interest_contracts": payload.get("openInterest"),
        "source_ts": _epoch_iso(float(payload["time"]) / 1000.0) if payload.get("time") else None,
    }


def derivatives(
    fetcher: Any = None,
    bybit_url: str = BYBIT_TICKER_URL,
    binance_premium_url: str = BINANCE_PREMIUM_URL,
    binance_oi_url: str = BINANCE_OPEN_INTEREST_URL,
    symbol: str = "BTCUSDT",
    attempts: int = 3,
    base_delay: float = 0.5,
    sleep: Any = time.sleep,
    slow_ms: float = SLOW_MS,
) -> dict[str, Any]:
    fetch = fetcher or _http_json
    attempted_at = now_iso()
    errors: dict[str, str] = {}
    raw, latency, error, used = timed_call(
        lambda: fetch(bybit_url.format(symbol=symbol), timeout=6.0),
        attempts=attempts, base_delay=base_delay, sleep=sleep,
    )
    value: dict[str, Any] | None = None
    total_latency = latency
    total_used = used
    if error is not None:
        errors["bybit"] = error
    else:
        try:
            value = parse_bybit_ticker(raw)
        except (TypeError, ValueError, AttributeError) as exc:
            errors["bybit"] = f"{exc.__class__.__name__}: {exc}"[:200]
    if value is None:
        premium, latency_p, error_p, used_p = timed_call(
            lambda: fetch(binance_premium_url.format(symbol=symbol), timeout=6.0),
            attempts=attempts, base_delay=base_delay, sleep=sleep,
        )
        total_latency += latency_p
        total_used += used_p
        if error_p is not None:
            errors["binance futures"] = error_p
        else:
            try:
                value = parse_binance_premium(premium)
            except (TypeError, ValueError, AttributeError, KeyError) as exc:
                errors["binance futures"] = f"{exc.__class__.__name__}: {exc}"[:200]
        if value is not None:
            oi_raw, latency_o, error_o, used_o = timed_call(
                lambda: fetch(binance_oi_url.format(symbol=symbol), timeout=6.0),
                attempts=attempts, base_delay=base_delay, sleep=sleep,
            )
            total_latency += latency_o
            total_used += used_o
            if error_o is not None:
                errors["binance futures open interest"] = error_o
            else:
                try:
                    oi = parse_binance_open_interest(oi_raw)
                    value["open_interest_contracts"] = oi["open_interest_contracts"]
                    if oi["source_ts"]:
                        value["source_ts"] = oi["source_ts"]
                except (TypeError, ValueError, AttributeError, KeyError) as exc:
                    errors["binance futures open interest"] = f"{exc.__class__.__name__}: {exc}"[:200]
    if value is None:
        return _result(
            "Derivatives (funding, open interest)", False, None,
            total_latency, total_used, errors=errors,
            attempted_at=attempted_at, slow_ms=slow_ms,
        )
    return _result(
        "Derivatives (funding, open interest)", True, value,
        total_latency, total_used, errors=errors,
        source_ts=value.get("source_ts"), attempted_at=attempted_at, slow_ms=slow_ms,
    )


def context_overview(**kwargs: Any) -> dict[str, Any]:
    """The three non-RSS context sources, each with its own status."""
    sources = [fear_greed(**kwargs), global_market(**kwargs), derivatives(**kwargs)]
    return {
        "available": any(item["available"] for item in sources),
        "fetched_at": now_iso(),
        "sources": sources,
        "note": "context only: these values describe the market around the system; "
        "whether they help the decisions is measured in reports/comparison.md",
    }
