"""Block 32: free RSS headlines for the agent, matched to one asset.

The agent reads recent financial headlines and summarises them in
Italian, citing source and date. If nothing matches, it says so and
moves on: it never invents a story. The parser exists for tests with
fake feeds written in the test, so no network is needed there.
"""

from __future__ import annotations

import re
import time
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

def _parse_feed(xml_text: str, source: str, limit: int = 6) -> list[dict[str, Any]]:
    from .dashboard import parse_feed

    return parse_feed(xml_text, source, limit=limit)


def _http(url: str, timeout: float = 6.0) -> str:
    from .dashboard import _http_text

    return _http_text(url, timeout)

# Free public RSS feeds, no key and no card. Each entry: (source name, url).
# MarketWatch and CNBC carry general market news; Cointelegraph carries
# crypto (BTC, ETH, SOL, BNB, XRP). CoinDesk returned a security check
# page instead of XML in the Block 32 live try, so it is not listed.
FREE_FEEDS: tuple[tuple[str, str], ...] = (
    ("MarketWatch", "https://feeds.marketwatch.com/marketwatch/topstories/"),
    ("CNBC", "https://www.cnbc.com/id/100003114/device/rss/rss.html"),
    ("Cointelegraph", "https://cointelegraph.com/rss"),
)

MAX_AGE_DAYS = 7
MAX_ITEMS_PER_ASSET = 3
PAYLOAD_TTL_S = 600.0

_cache: dict[str, Any] = {"at": 0.0, "payload": None}

ALIASES: dict[str, tuple[str, ...]] = {
    "BTC": ("bitcoin", "btc"),
    "ETH": ("ethereum", "ether", "eth"),
    "SOL": ("solana", "sol"),
    "BNB": ("bnb", "binance coin"),
    "XRP": ("xrp", "ripple"),
    "AAPL": ("apple", "aapl"),
    "MSFT": ("microsoft", "msft"),
    "QQQ": ("qqq", "nasdaq-100"),
    "SP500": ("s&p 500", "s&p500", "spx"),
    "SPY": ("spy", "s&p 500", "s&p500"),
    "IWM": ("iwm", "russell 2000"),
    "EFA": ("efa",),
    "GLD": ("gold etf", "gld"),
    "GOLD": ("gold price", "gold futures"),
    "SILVER": ("silver price", "silver futures"),
    "OIL": ("oil prices", "crude oil", "wti", "brent"),
    "TLT": ("treasury yields", "tlt", "bond yields"),
}


def _date_iso(raw: str, ts: float) -> str:
    if ts and ts > 0:
        return datetime.fromtimestamp(ts, tz=UTC).date().isoformat()
    if raw:
        try:
            parsed = parsedate_to_datetime(raw)
        except (TypeError, ValueError):
            return ""
        if parsed is not None:
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=UTC)
            return parsed.astimezone(UTC).date().isoformat()
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00")).date().isoformat()
        except ValueError:
            return ""
    return ""


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def _matches(title: str, asset: str) -> bool:
    low = title.lower()
    for alias in ALIASES.get(asset, ()):
        if re.search(r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])", low):
            return True
    return asset.lower() in _words(title) and len(asset) >= 3


def parse_feed_items(xml_text: str, source: str) -> list[dict[str, Any]]:
    """Parse one RSS/Atom feed into normalised item dicts (for tests too)."""
    items = _parse_feed(xml_text, source, limit=100)
    out: list[dict[str, Any]] = []
    for item in items:
        out.append(
            {
                "source": str(item.get("source") or source),
                "title": " ".join(str(item.get("title") or "").split()),
                "link": str(item.get("link") or ""),
                "date": _date_iso(str(item.get("date") or ""), float(item.get("published_ts") or 0.0)),
                "published_ts": float(item.get("published_ts") or 0.0),
            }
        )
    return [item for item in out if item["title"]]


def fetch_all(feeds: tuple[tuple[str, str], ...] = FREE_FEEDS, *, now_ts: float | None = None) -> dict[str, Any]:
    """Fetch every free feed once. Errors are declared per source."""
    cached = _cache["payload"]
    if cached is not None and now_ts is None and time.time() - _cache["at"] < PAYLOAD_TTL_S:
        return cached
    cutoff = (now_ts if now_ts is not None else time.time()) - MAX_AGE_DAYS * 86400.0
    items: list[dict[str, Any]] = []
    errors: dict[str, str] = {}
    for name, url in feeds:
        try:
            raw = _http(url, timeout=10.0)
            for item in parse_feed_items(raw, name):
                if item["published_ts"] and item["published_ts"] < cutoff:
                    continue
                items.append(item)
        except Exception as exc:  # noqa: BLE001 - declared, never fatal
            errors[name] = f"{exc.__class__.__name__}: {exc}"[:200]
    items.sort(key=lambda item: item["published_ts"], reverse=True)
    payload: dict[str, Any] = {
        "items": items,
        "errors": errors,
        "fetched_at": datetime.now(UTC).isoformat(),
        "total_seen": len(items),
    }
    if now_ts is None:
        _cache.update({"at": time.time(), "payload": payload})
    return payload


def news_for_asset(asset: str, payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Recent items that name this asset (title match), newest first, max 3."""
    items = payload.get("items") or []
    matched = [item for item in items if _matches(str(item.get("title") or ""), asset)]
    matched.sort(key=lambda item: float(item.get("published_ts") or 0.0), reverse=True)
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for item in matched:
        key = str(item.get("title") or "").lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
        if len(out) >= MAX_ITEMS_PER_ASSET:
            break
    return out


def _summary_line(item: dict[str, Any]) -> str:
    title = str(item.get("title") or "").strip()
    source = str(item.get("source") or "?")
    day = str(item.get("date") or "data non dichiarata")
    return f"{title} ({source}, {day})"


def summarise_news(items: list[dict[str, Any]], asset: str) -> list[str]:
    """Italian summary lines. Empty input gives the honest no-news line."""
    if not items:
        return [f"nessuna notizia recente per {asset} nelle fonti gratuite controllate"]
    return [_summary_line(item) for item in items[:3]]
