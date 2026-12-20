"""Block 58: trade reali pubblici (Kraken), con lato aggressore.

Fonte: Kraken public Trades (https://api.kraken.com/0/public/Trades).
Ogni trade viene normalizzato in un dict con prezzo, quantita', timestamp
(UTC e Europe/Rome), lato aggressore (buy/sell) e tipo ordine (market/limit).

Se la fonte non risponde, le funzioni restituiscono
None o una lista vuota e un messaggio chiaro: nessun numero viene inventato.
"""
from __future__ import annotations

import json
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ROME = ZoneInfo("Europe/Rome")
SOURCE = "Kraken pubblico (Trades)"
PAIR_DEFAULT = "XBTUSD"
TRADES_URL = "https://api.kraken.com/0/public/Trades"
PAGE_SIZE = 1000  # limite di pagina della fonte

SIDE_MAP = {"b": "buy", "s": "sell", "buy": "buy", "sell": "sell"}
TYPE_MAP = {"m": "market", "l": "limit", "market": "market", "limit": "limit"}


def _utc_now() -> datetime:
    return datetime.now(UTC)


def rome_now() -> datetime:
    return _utc_now().astimezone(ROME)


def parse_trade_row(row: Any) -> dict[str, Any] | None:
    """Normalizza una riga grezza Kraken in un dict. None se malformata."""
    if not isinstance(row, (list, tuple)) or len(row) < 4:
        return None
    price_raw, volume_raw, time_raw = row[0], row[1], row[2]
    side_raw, type_raw = row[3], row[4] if len(row) > 4 else ""
    trade_id = row[6] if len(row) > 6 else None
    try:
        price = float(price_raw)
        volume = float(volume_raw)
        ts = float(time_raw)
    except (TypeError, ValueError):
        return None
    if price <= 0 or volume <= 0 or ts <= 0:
        return None
    dt_utc = datetime.fromtimestamp(ts, tz=UTC)
    return {
        "price": price,
        "volume": volume,
        "time_utc": dt_utc.isoformat(),
        "time_rome": dt_utc.astimezone(ROME).isoformat(),
        "side": SIDE_MAP.get(str(side_raw).lower(), "unknown"),
        "order_type": TYPE_MAP.get(str(type_raw).lower(), "unknown"),
        "trade_id": trade_id,
    }


def fetch_trades_page(pair: str, since: str | None = None) -> tuple[list[dict[str, Any]], str | None, str | None]:
    """Una pagina di trade. Ritorna (trade, next_since, errore).

    errore e' None se tutto ok, altrimenti un messaggio in italiano.
    """
    url = f"{TRADES_URL}?pair={pair}&count={PAGE_SIZE}"
    if since is not None:
        url += f"&since={since}"
    try:
        with urllib.request.urlopen(url, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        return [], None, f"fonte non raggiungibile ({type(exc).__name__})"
    errors = (data or {}).get("error") or []
    if errors:
        return [], None, f"errore API Kraken: {errors}"
    result = (data or {}).get("result") or {}
    raw_list: list[Any] = []
    for key, value in result.items():
        if key == "last":
            continue
        if isinstance(value, list):
            raw_list = value
            break
    last = result.get("last")
    trades = [t for t in (parse_trade_row(r) for r in raw_list) if t is not None]
    return trades, (str(last) if last is not None else None), None


def fetch_trades(pair: str = PAIR_DEFAULT, max_trades: int = 10000,
                 max_pages: int = 100) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Scarica fino a max_trades trade paginando. Ritorna (trade, meta).

    meta contiene: source, pair, downloaded_at_utc, downloaded_at_rome,
    count, coverage_from, coverage_to, pages, error (None se ok).
    """
    meta: dict[str, Any] = {
        "source": SOURCE,
        "pair": pair,
        "downloaded_at_utc": _utc_now().isoformat(),
        "downloaded_at_rome": rome_now().isoformat(),
        "count": 0,
        "coverage_from": None,
        "coverage_to": None,
        "pages": 0,
        "error": None,
    }
    all_trades: list[dict[str, Any]] = []
    seen_ids: set[Any] = set()
    since: str | None = None
    pages = 0
    while len(all_trades) < max_trades and pages < max_pages:
        trades, next_since, err = fetch_trades_page(pair, since)
        pages += 1
        if err is not None:
            meta["error"] = err
            break
        new = 0
        for t in trades:
            tid = t.get("trade_id")
            if tid is not None and tid in seen_ids:
                continue
            if tid is not None:
                seen_ids.add(tid)
            all_trades.append(t)
            new += 1
        if new == 0:
            break
        since = next_since
        if since is None:
            break
        if len(all_trades) >= max_trades:
            break
    all_trades = all_trades[:max_trades]
    meta["pages"] = pages
    meta["count"] = len(all_trades)
    if all_trades:
        times = [t["time_utc"] for t in all_trades]
        meta["coverage_from"] = min(times)
        meta["coverage_to"] = max(times)
    return all_trades, meta


def save_trades(path: str, trades: list[dict[str, Any]], meta: dict[str, Any]) -> None:
    payload = {"meta": meta, "trades": trades}
    Path(path).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

