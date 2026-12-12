"""Simple, declared sentiment from public RSS and the Fear & Greed Index.

No model, no key, no paid service. The score in [-1, +1] is built only from
two inputs that anyone can check by hand:

- news component: among the RSS headlines of the last 24 hours (CoinDesk and
  Cointelegraph, public feeds), the share containing a strongly negative
  word (crash, hack, fraud, bankruptcy, collapse, lawsuit, exploit, plunge,
  scandal, arrested, ...). Keyword counting is crude by design: every word
  is listed in :data:`NEGATIVE_WORDS`, so the number can be reproduced.
- market component: the latest Fear & Greed value (alternative.me), mapped
  linearly from [0, 100] to [-1, +1].

``score = 0.5 * news_component + 0.5 * market_component`` where the news
component is ``-(negative_share)`` scaled to [-1, 0]... in plain words: more
very negative headlines push the score down, greed pushes it up. A missing
source does not break anything: its component is dropped and the score is
renormalised over the sources that answered, with the reason named.

The stake rule (measured in the walk-forward, see ``market_eval``): when the
score is at most -0.5 ("molto negativo"), the stake is halved. Whether that
helps is a measurement, not an assumption; the config keeps it off unless
the measurement says otherwise.
"""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

FEEDS = (
    ("CoinDesk", "https://www.coindesk.com/arc/outboundfeeds/rss/"),
    ("Cointelegraph", "https://cointelegraph.com/rss"),
)
NEWS_WINDOW_HOURS = 24.0
ROOT = Path(__file__).resolve().parents[1]
NEWS_ARCHIVE = ROOT / "reports" / "news_archive.jsonl"
NEGATIVE_WORDS = (
    "crash", "crackdown", "plunge", "hack", "hacked", "exploit", "breach",
    "fraud", "scam", "bankruptcy", "bankrupt", "collapse", "collapsed",
    "lawsuit", "sued", "sec charges", "arrested", "seized", "freeze",
    "frozen", "insolvency", "default", "outage", "halted", "dumped",
    "sell-off", "selloff", "bear", "losses", "fine", "penalty", "warning",
    "risk warning", "investigation", "probe",
)
SCORE_THRESHOLD = -0.5
SCORE_FACTOR = 0.5
CACHE_TTL_S = 300.0

_cache: dict[str, Any] = {"at": 0.0, "payload": None}


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def news_component(items: list[dict[str, Any]], now: datetime | None = None) -> dict[str, Any]:
    """Count very negative headlines in the last 24h window."""
    stamp = now or datetime.now(UTC)
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=UTC)
    cutoff = stamp.timestamp() - NEWS_WINDOW_HOURS * 3600.0
    window = [
        item for item in items
        if float(item.get("published_ts") or 0) >= cutoff > 0
    ]
    if not window:
        cutoff_alt = stamp.timestamp() - NEWS_WINDOW_HOURS * 3600.0
        window = [
            item for item in items
            if float(item.get("published_ts") or 0) >= cutoff_alt
            and float(item.get("published_ts") or 0) > 0
        ]
    negative = [
        item for item in window
        if any(word in str(item.get("title", "")).lower() for word in NEGATIVE_WORDS)
    ]
    share = len(negative) / len(window) if window else 0.0
    return {
        "items_24h": len(window),
        "negative_24h": len(negative),
        "negative_share": round(share, 4),
        "negative_titles": [str(item.get("title", ""))[:120] for item in negative],
        "component": round(-share, 4) if window else None,
        "window_hours": NEWS_WINDOW_HOURS,
    }


def fear_greed_component(value: int | None) -> float | None:
    if value is None:
        return None
    return round((float(value) - 50.0) / 50.0, 4)


def combine_sentiment(
    news_part: dict[str, Any] | None, fg_value: int | None
) -> dict[str, Any]:
    """Weighted average of the components that exist, renormalised."""
    parts: list[tuple[str, float]] = []
    if news_part and news_part.get("component") is not None:
        parts.append(("news", float(news_part["component"])))
    fg = fear_greed_component(fg_value)
    if fg is not None:
        parts.append(("fear_greed", fg))
    if not parts:
        return {
            "available": False,
            "score": None,
            "reason": "both news and Fear & Greed are unavailable",
            "news": news_part,
            "fear_greed": fg_value,
            "components_used": [],
        }
    total = sum(value for _name, value in parts)
    score = round(total / len(parts), 4)
    score = max(-1.0, min(1.0, score))
    labels = [name for name, _value in parts]
    return {
        "available": True,
        "score": score,
        "news": news_part,
        "fear_greed": fg_value,
        "fear_greed_component": fg,
        "components_used": labels,
        "explanation": (
            "average of: " + ", ".join(
                f"{name} {dict(parts)[name]:+.2f}" for name in labels
            ) + f" = {score:+.2f} in [-1, +1]"
        ),
    }


def _live_news(now: datetime | None = None) -> tuple[list[dict[str, Any]], dict[str, str], str]:
    from .dashboard import _http_text, parse_feed

    items: list[dict[str, Any]] = []
    errors: dict[str, str] = {}
    for name, url in FEEDS:
        try:
            items.extend(parse_feed(_http_text(url, timeout=8.0), name, limit=25))
        except Exception as exc:  # noqa: BLE001 - a dead feed is reported, not fatal
            errors[name] = f"{exc.__class__.__name__}: {exc}"[:200]
    items.sort(key=lambda item: float(item.get("published_ts") or 0), reverse=True)
    return items[:25], errors, now_iso()


def _live_fear_greed() -> tuple[int | None, str | None, str]:
    from .context import fear_greed

    result = fear_greed()
    value = (result.get("value") or {}).get("value") if result.get("available") else None
    reason = None if result.get("available") else result.get("reason")
    return value, reason, str(result.get("fetched_at") or now_iso())


def current_sentiment(now: datetime | None = None, use_cache: bool = True) -> dict[str, Any]:
    """RSS + Fear & Greed right now, with cache and per-source errors."""
    if use_cache and _cache["payload"] is not None and time.time() - float(_cache["at"]) < CACHE_TTL_S:
        return _cache["payload"]
    items, errors, news_at = _live_news(now)
    archive = archive_news(items, news_at)
    fg_value, fg_reason, fg_at = _live_fear_greed()
    news_part = news_component(items, now)
    combined = combine_sentiment(news_part, fg_value)
    # The news component needs a real window; with no dated item it is None.
    payload = {
        "available": combined["available"],
        "score": combined["score"],
        "explanation": combined.get("explanation") or combined.get("reason"),
        "news": news_part,
        "fear_greed": fg_value,
        "fear_greed_component": combined.get("fear_greed_component"),
        "components_used": combined.get("components_used") or [],
        "items": items,
        "news_errors": errors,
        "fear_greed_error": fg_reason,
        "news_fetched_at": news_at,
        "archived_now": archive["archived_now"],
        "archive_total": archive["archive_total"],
        "archive_path": archive["path"],
        "fear_greed_fetched_at": fg_at,
        "updated_at": now_iso(),
        "threshold": SCORE_THRESHOLD,
        "stake_factor_when_very_negative": SCORE_FACTOR,
        "rule": (
            f"stake x{SCORE_FACTOR:g} when score <= {SCORE_THRESHOLD:g}; "
            "measured in the walk-forward, kept off unless it helps"
        ),
    }
    _cache.update({"at": time.time(), "payload": payload})
    return payload


def sentiment_stake_factor(score: float | None) -> float:
    """1.0 normally, SCORE_FACTOR when the score is very negative."""
    if score is None:
        return 1.0
    return SCORE_FACTOR if score <= SCORE_THRESHOLD else 1.0


def _archive_stamp(item: dict[str, Any], fetched_at: str) -> dict[str, Any]:
    ts = float(item.get("published_ts") or 0)
    published = (
        datetime.fromtimestamp(ts, tz=UTC).isoformat() if ts > 0 else None
    )
    return {
        "title": str(item.get("title", "")),
        "source": str(item.get("source", "")),
        "link": str(item.get("link", "")),
        "published_at": published,
        "published_ts": ts or None,
        "fetched_at": fetched_at,
        "negative_word": any(
            word in str(item.get("title", "")).lower() for word in NEGATIVE_WORDS
        ),
    }


def archive_news(items: list[dict[str, Any]], fetched_at: str | None = None,
                 path: Path | None = None) -> dict[str, Any]:
    """Append fetched headlines to the JSONL archive on disk.

    Each line is one news item with its real publish and fetch times, so a
    future measurement can score sentiment from true historical headlines
    instead of the Fear & Greed proxy. Returns counts; never raises on a
    single bad item."""
    target = Path(path) if path is not None else NEWS_ARCHIVE
    stamp = fetched_at or now_iso()
    rows = [_archive_stamp(item, stamp) for item in items]
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    total = archive_count(target)
    return {"archived_now": len(rows), "archive_total": total, "path": str(target)}


def archive_count(path: Path | None = None) -> int:
    target = Path(path) if path is not None else NEWS_ARCHIVE
    if not target.exists():
        return 0
    with target.open(encoding="utf-8") as handle:
        return sum(1 for line in handle if line.strip())


def clear_cache() -> None:
    _cache.update({"at": 0.0, "payload": None})
