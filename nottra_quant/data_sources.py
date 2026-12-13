"""Block 27: multiple data sources with automatic fall-over.

Preference order (declared, same for every instrument):

1. Twelve Data (only if a key is set)
2. Finnhub (only if a key is set)
3. Yahoo Finance chart API (no key, always available)
Plus, for crypto only, CoinGecko (free, no key) as the last safety net
after Yahoo, and Coinbase stays the crypto candle source of the cache.

Keys live ONLY in ``configs/data_keys.local.json`` (git-ignored). No key
is ever written to a log, message, report, dashboard payload or error
text: every error string here is built from the URL *without* the key
and the exception class name only.

Fall-over rule: if a source errors, times out or answers HTTP 429
(rate limit), the next source is tried without stopping the system.
The source that answered is returned in the result and logged. If
every source is down, ``fetch_daily_close`` raises
``DataUnavailable`` ("dati non disponibili"): no price is ever invented.
"""
from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import requests

from .data import coinbase_ohlc, normalize_candles

ROOT = Path(__file__).resolve().parents[1]
KEYS_PATH = ROOT / "configs" / "data_keys.local.json"
LOG = logging.getLogger("nottra_quant.data_sources")

TWELVEDATA_URL = "https://api.twelvedata.com/time_series"
FINNHUB_URL = "https://finnhub.io/api/v1/stock/candle"
YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?period1={p1}&period2={p2}&interval=1d"
COINGECKO_URL = "https://api.coingecko.com/api/v3/coins/{cid}/ohlc?vs_currency=usd&days=1"
COINBASE_CANDLES = "https://api.exchange.coinbase.com/products/{product}/candles"

# Asset -> vendor symbols. Only declared mappings are fetched; an asset
# without a mapping for a source is skipped for that source, never guessed.
YAHOO_TICKERS = {
    "GOLD": "GC=F", "SILVER": "SI=F", "OIL": "CL=F", "SP500": "^GSPC",
    "AAPL": "AAPL", "MSFT": "MSFT", "QQQ": "QQQ", "SPY": "SPY", "IWM": "IWM",
    "EFA": "EFA", "GLD": "GLD", "TLT": "TLT", "BTC": "BTC-USD", "ETH": "ETH-USD",
    "SOL": "SOL-USD", "BNB": "BNB-USD", "XRP": "XRP-USD",
}
FINNHUB_TICKERS = {
    "AAPL": "AAPL", "MSFT": "MSFT", "QQQ": "QQQ", "SPY": "SPY", "IWM": "IWM",
    "EFA": "EFA", "GLD": "GLD", "TLT": "TLT", "SP500": "^GSPC", "GOLD": "GC=F",
    "SILVER": "SI=F", "OIL": "CL=F",
}
TWELVEDATA_TICKERS = {
    "AAPL": "AAPL", "MSFT": "MSFT", "QQQ": "QQQ", "SPY": "SPY", "IWM": "IWM",
    "EFA": "EFA", "GLD": "GLD", "TLT": "TLT", "SP500": "SPX", "GOLD": "XAU/USD",
    "SILVER": "XAG/USD", "OIL": "WTI/USD", "BTC": "BTC/USD", "ETH": "ETH/USD",
    "SOL": "SOL/USD", "BNB": "BNB/USD", "XRP": "XRP/USD",
}
CRYPTO_PAIRS = {
    "BTC": "BTC/USD", "ETH": "ETH/USD", "SOL": "SOL/USD", "BNB": "BNB/USD", "XRP": "XRP/USD",
}
COINGECKO_IDS = {
    "BTC": "bitcoin", "ETH": "ethereum", "SOL": "solana", "BNB": "binancecoin", "XRP": "ripple",
}

STATUS_IN_USE = "in uso"
STATUS_NO_KEY = "chiave assente"
STATUS_UNREACHABLE = "non raggiungibile"
STATUS_RATE_LIMIT = "limite superato"


class DataUnavailable(RuntimeError):
    """All sources down. Declared, never filled with invented prices."""


def _scrub(text: str, *secrets: str) -> str:
    out = str(text)
    for s in secrets:
        if s:
            out = out.replace(s, "***")
    return out


def load_keys(path: Path | None = None) -> dict[str, str]:
    """Read configs/data_keys.local.json. Missing/bad file = {} (no key)."""
    target = Path(path) if path is not None else KEYS_PATH
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - absent or bad file means no keys
        return {}
    if not isinstance(data, dict):
        return {}
    keys = {}
    for name in ("twelve_data", "finnhub"):
        value = str(data.get(name) or "").strip()
        if value:
            keys[name] = value
    return keys


def _get(http: Any, url: str, *, params: dict[str, Any] | None = None,
         headers: dict[str, str] | None = None, timeout: float = 15.0) -> Any:
    """One GET with a clean labelled error (never the URL with a key)."""
    try:
        resp = http.get(url, params=params, headers=headers, timeout=timeout)
    except Exception as exc:  # noqa: BLE001 - timeout/conn error -> fall over
        raise DataUnavailable(f"request failed: {exc.__class__.__name__}") from None
    if resp.status_code == 429:
        raise DataUnavailable("HTTP 429 rate limit")
    if resp.status_code >= 400:
        raise DataUnavailable(f"HTTP {resp.status_code}")
    return resp


def _empty() -> pd.DataFrame:
    return pd.DataFrame(columns=["date", "close"])


# --------------------------------------------------------------- fetchers
def fetch_twelvedata(asset: str, key: str, session: Any = None,
                     start: datetime | None = None, end: datetime | None = None) -> pd.DataFrame:
    symbol = TWELVEDATA_TICKERS.get(asset)
    if not symbol or not key:
        return _empty()
    http = session or requests
    end = end or datetime.now(UTC)
    start = start or (end - timedelta(days=365))
    params = {
        "symbol": symbol, "interval": "1day",
        "start_date": start.strftime("%Y-%m-%d"), "end_date": end.strftime("%Y-%m-%d"),
        "apikey": key, "outputsize": 5000, "format": "JSON",
    }
    resp = _get(http, TWELVEDATA_URL, params=params)
    payload = resp.json()
    if payload.get("status") == "error" or not payload.get("values"):
        raise DataUnavailable("twelve data: no values")
    rows = [{"date": pd.Timestamp(v["datetime"], tz="UTC"), "close": float(v["close"])}
            for v in payload["values"]]
    frame = pd.DataFrame(rows).sort_values("date").reset_index(drop=True)
    return frame


def fetch_finnhub(asset: str, key: str, session: Any = None,
                  start: datetime | None = None, end: datetime | None = None) -> pd.DataFrame:
    symbol = FINNHUB_TICKERS.get(asset)
    if not symbol or not key:
        return _empty()
    http = session or requests
    end = end or datetime.now(UTC)
    start = start or (end - timedelta(days=365))
    params = {"symbol": symbol, "resolution": "D",
              "from": int(start.timestamp()), "to": int(end.timestamp()), "token": key}
    resp = _get(http, FINNHUB_URL, params=params)
    payload = resp.json()
    closes = payload.get("c") or []
    stamps = payload.get("t") or []
    if payload.get("s") != "ok" or not closes:
        raise DataUnavailable("finnhub: no candles")
    frame = pd.DataFrame({"date": pd.to_datetime(stamps, unit="s", utc=True), "close": closes})
    frame["close"] = pd.to_numeric(frame["close"], errors="coerce")
    return frame.dropna(subset=["close"]).sort_values("date").reset_index(drop=True)


def fetch_yahoo(asset: str, session: Any = None,
                start: datetime | None = None, end: datetime | None = None) -> pd.DataFrame:
    ticker = YAHOO_TICKERS.get(asset)
    if not ticker:
        return _empty()
    http = session or requests
    end = end or datetime.now(UTC)
    start = start or datetime(2016, 1, 1, tzinfo=UTC)
    url = YAHOO_URL.format(ticker=ticker, p1=int(start.timestamp()), p2=int(end.timestamp()))
    resp = _get(http, url, headers={"User-Agent": "Mozilla/5.0 (nottra-quant research)"})
    payload = resp.json()
    result = (payload.get("chart") or {}).get("result") or []
    if not result:
        raise DataUnavailable(f"yahoo: empty response for {asset}")
    block = result[0]
    stamps = block.get("timestamp") or []
    closes = (((block.get("indicators") or {}).get("quote") or [{}])[0].get("close") or [])
    frame = pd.DataFrame({"date": pd.to_datetime(stamps, unit="s", utc=True), "close": closes})
    frame["close"] = pd.to_numeric(frame["close"], errors="coerce")
    return frame.dropna(subset=["close"]).sort_values("date").reset_index(drop=True)


def fetch_coingecko(asset: str, session: Any = None,
                    start: datetime | None = None, end: datetime | None = None) -> pd.DataFrame:
    cid = COINGECKO_IDS.get(asset)
    if not cid:
        return _empty()
    http = session or requests
    url = COINGECKO_URL.format(cid=cid)
    resp = _get(http, url, headers={"User-Agent": "Mozilla/5.0 (nottra-quant research)"})
    rows = resp.json()
    if not rows:
        raise DataUnavailable("coingecko: empty response")
    frame = pd.DataFrame([{"date": pd.to_datetime(r[0], unit="ms", utc=True), "close": float(r[3])}
                          for r in rows if len(r) >= 4])
    return frame.dropna(subset=["close"]).sort_values("date").reset_index(drop=True)


def fetch_coinbase_close(asset: str, session: Any = None,
                         start: datetime | None = None, end: datetime | None = None) -> pd.DataFrame:
    pair = CRYPTO_PAIRS.get(asset)
    if not pair:
        return _empty()
    end = end or datetime.now(UTC)
    start = start or (end - timedelta(days=3650))
    frame = normalize_candles(coinbase_ohlc(pair, "1d", start, end, session=session, pause=0.05))
    if frame.empty:
        return _empty()
    return frame[["date", "close"]].sort_values("date").reset_index(drop=True)


# --------------------------------------------------------------- fall-over
def source_chain(asset: str, keys: dict[str, str]) -> list[tuple[str, Callable]]:
    """Declared preference order for one asset. Keyless sources always in."""
    chain: list[tuple[str, Callable]] = []
    if keys.get("twelve_data"):
        chain.append(("twelve_data", lambda a, s=None, st=None, en=None: fetch_twelvedata(a, keys["twelve_data"], session=s, start=st, end=en)))
    if keys.get("finnhub"):
        chain.append(("finnhub", lambda a, s=None, st=None, en=None: fetch_finnhub(a, keys["finnhub"], session=s, start=st, end=en)))
    if asset in CRYPTO_PAIRS:
        chain.append(("coinbase", lambda a, s=None, st=None, en=None: fetch_coinbase_close(a, session=s, start=st, end=en)))
    chain.append(("yahoo", lambda a, s=None, st=None, en=None: fetch_yahoo(a, session=s, start=st, end=en)))
    if asset in COINGECKO_IDS:
        chain.append(("coingecko", lambda a, s=None, st=None, en=None: fetch_coingecko(a, session=s, start=st, end=en)))
    return chain


def fetch_daily_close(asset: str, keys: dict[str, str] | None = None,
                      session: Any = None, start: datetime | None = None,
                      end: datetime | None = None,
                      chain: list[tuple[str, Any]] | None = None) -> dict[str, Any]:
    """Try each source in order; first non-empty answer wins.

    Returns {asset, source, frame, attempts:[{source, ok, error}]}.
    Raises DataUnavailable when every source fails or answers empty:
    the caller must declare "dati non disponibili", never invent prices.
    """
    if keys is None:
        keys = load_keys()
    use_chain = chain if chain is not None else source_chain(asset, keys)
    attempts: list[dict[str, Any]] = []
    secrets = tuple(keys.values())
    for name, fn in use_chain:
        try:
            frame = fn(asset, session, start, end)
        except DataUnavailable as exc:
            attempts.append({"source": name, "ok": False, "error": _scrub(str(exc), *secrets)})
            LOG.warning("data source %s down for %s: %s", name, asset, attempts[-1]["error"])
            continue
        except Exception as exc:  # noqa: BLE001 - any failure falls over
            attempts.append({"source": name, "ok": False,
                             "error": _scrub(f"{exc.__class__.__name__}: {exc}", *secrets)[:200]})
            LOG.warning("data source %s down for %s: %s", name, asset, attempts[-1]["error"])
            continue
        if frame is None or len(frame) == 0:
            attempts.append({"source": name, "ok": False, "error": "empty response"})
            continue
        attempts.append({"source": name, "ok": True, "error": None})
        LOG.info("data source %s answered for %s (%d rows)", name, asset, len(frame))
        return {"asset": asset, "source": name, "frame": frame, "attempts": attempts}
    detail = "; ".join(f"{a['source']}: {a['error']}" for a in attempts) or "no source configured"
    raise DataUnavailable(_scrub(f"dati non disponibili per {asset} ({detail})", *secrets))


# --------------------------------------------------------------- probing
_PROBE_ASSET = "SP500"
_PROBE_CRYPTO = "BTC"


def _probe_one(name: str, fn: Any, asset: str, session: Any = None) -> dict[str, Any]:
    t0 = time.perf_counter()
    try:
        frame = fn(asset, session, None, None)
    except DataUnavailable as exc:
        ms = round((time.perf_counter() - t0) * 1000)
        status = STATUS_RATE_LIMIT if "429" in str(exc) else STATUS_UNREACHABLE
        return {"source": name, "asset": asset, "status": status,
                "ms": ms, "error": str(exc)[:160]}
    except Exception as exc:  # noqa: BLE001
        ms = round((time.perf_counter() - t0) * 1000)
        return {"source": name, "asset": asset, "status": STATUS_UNREACHABLE,
                "ms": ms, "error": f"{exc.__class__.__name__}"[:160]}
    ms = round((time.perf_counter() - t0) * 1000)
    if frame is None or len(frame) == 0:
        return {"source": name, "asset": asset, "status": STATUS_UNREACHABLE,
                "ms": ms, "error": "empty response"}
    return {"source": name, "asset": asset, "status": STATUS_IN_USE,
            "ms": ms, "rows": int(len(frame)), "error": None}


def probe_sources(keys: dict[str, str] | None = None, session: Any = None) -> list[dict[str, Any]]:
    """One real request per source. Statuses: in uso / chiave assente /
    non raggiungibile / limite superato, with response time in ms."""
    if keys is None:
        keys = load_keys()
    td = keys.get("twelve_data")
    fh = keys.get("finnhub")
    plan: list[tuple[str, Any, str]] = [
        ("twelve_data", (lambda a, s=None, st=None, en=None: fetch_twelvedata(a, td, session=s, start=st, end=en)) if td else None, _PROBE_ASSET),
        ("finnhub", (lambda a, s=None, st=None, en=None: fetch_finnhub(a, fh, session=s, start=st, end=en)) if fh else None, _PROBE_ASSET),
        ("yahoo", lambda a, s=None, st=None, en=None: fetch_yahoo(a, session=s, start=st, end=en), _PROBE_ASSET),
        ("coingecko", lambda a, s=None, st=None, en=None: fetch_coingecko(a, session=s, start=st, end=en), _PROBE_CRYPTO),
        ("coinbase", lambda a, s=None, st=None, en=None: fetch_coinbase_close(a, session=s, start=st, end=en), _PROBE_CRYPTO),
    ]
    out: list[dict[str, Any]] = []
    for name, fn, asset in plan:
        if fn is None:
            out.append({"source": name, "asset": asset, "status": STATUS_NO_KEY, "ms": None, "error": None})
        else:
            out.append(_probe_one(name, fn, asset, session))
    return out


def sources_status(keys: dict[str, str] | None = None, session: Any = None) -> dict[str, Any]:
    """Dashboard payload: per-source status + the source used now."""
    rows = probe_sources(keys=keys, session=session)
    used = None
    try:
        res = fetch_daily_close(_PROBE_ASSET, keys=keys, session=session)
        used = res["source"]
    except DataUnavailable:
        used = None
    return {
        "available": True,
        "checked_at": datetime.now(UTC).isoformat(),
        "used_now": used,
        "sources": rows,
    }
