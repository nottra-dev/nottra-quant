"""Block 42: every price says which feed it came from.

Rules declared in ``reports/block42_declaration.json`` before any run:

- If a read-only exchange connection exists (the git-ignored local key
  file from Block 28), chart and agent prices come from THAT feed,
  fetched read-only (ticker only: no order, no balance write). The
  header above the chart shows the exact instrument, the feed name
  and the age of the quote.
- Without a connected exchange, prices are market prices and are
  labelled "prezzo di mercato" with the exact source name. No price
  ever appears without a label.
- The gap (broker price minus market price) is always shown next to
  the broker price, in points and in percent of the market price, and
  in pips where a pip size is declared. Over the declared 0.2%
  threshold the gap is highlighted: the two worlds do not coincide
  and results on the two feeds are not comparable.
- Paper trades store the feed they were opened on. Statistics over
  trades of different feeds are declared as mixed; the honest
  per-feed numbers stay separate.

No real exchange was connected to prove this block ("non misurato con
exchange reale"): the connected path is proved with a declared
simulated broker feed, offline, clearly labelled as simulated.
"""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .transparency import age_label

ROOT = Path(__file__).resolve().parents[1]
REPORT_JSON = ROOT / "reports" / "block42_feed.json"
REPORT_MD = ROOT / "reports" / "block42_feed.md"

# Declared before the run (block42_declaration.json).
GAP_THRESHOLD_PCT = 0.2
MARKET_LABEL = "prezzo di mercato"
UNKNOWN_FEED = "non dichiarata"

# Pip sizes already declared for the chart radar (chart.PIP_SIZES). Kept
# here as the single source for gap-in-pips; mirrored values, no new size.
PIP_SIZES_FEED = {
    "EUR/USD": 0.0001,
    "GBP/USD": 0.0001,
    "USD/JPY": 0.01,
    "XAU/USD": 0.01,
    "GOLD": 0.01,
}

# Read-only market source names, exactly as the payloads already carry
# them (transparency.source_label). Anything not in this map is still
# shown verbatim, never hidden.
MARKET_SOURCES = {
    "yahoo": "Yahoo",
    "twelve_data": "Twelve Data",
    "finnhub": "Finnhub",
    "coingecko": "CoinGecko",
    "coinbase": "Coinbase",
}


def feed_label(source_raw: Any, *, kind: str | None = None) -> dict[str, Any]:
    """Mandatory label for one price: never empty, never a bare source.

    ``kind`` is "broker" for a connected exchange feed, "market" for a
    public market source, "simulated" for the declared offline fake.
    When kind is missing it is derived from the source name: a source
    that is not a known market source is treated as broker-side, so an
    unlabelled price cannot slip through as market.
    """
    raw = str(source_raw or "").strip()
    if kind is None:
        kind = "market" if raw.lower() in MARKET_SOURCES else "broker"
    if kind == "simulated":
        label = f"feed simulato: {raw or 'broker simulato'}"
        feed_id = f"simulated:{raw.lower() or 'simulato'}"
    elif kind == "broker":
        label = f"feed broker {raw}" if raw else "feed broker (nome non dichiarato)"
        feed_id = f"broker:{raw.lower()}" if raw else "broker:"
    else:
        name = MARKET_SOURCES.get(raw.lower(), raw)
        label = f"{MARKET_LABEL} · {name}" if name else MARKET_LABEL
        feed_id = f"market:{raw.lower()}" if raw else "market:"
    return {"feed_id": feed_id, "feed_kind": kind, "feed_label": label,
            "source_raw": raw}


def market_label(source_raw: Any) -> str:
    name = MARKET_SOURCES.get(str(source_raw or "").strip().lower(),
                              str(source_raw or "").strip())
    return f"{MARKET_LABEL} · {name}" if name else MARKET_LABEL


def compute_gap(broker_price: float | None, market_price: float | None,
                symbol: str = "", *,
                broker_source: str = "", market_source: str = "",
                threshold_pct: float = GAP_THRESHOLD_PCT) -> dict[str, Any]:
    """Broker minus market, in points, percent and (where declared) pips.

    Both prices and both sources are always returned. Above the
    declared threshold the state is "scarto oltre soglia" so the page
    can highlight it and say the two worlds do not coincide.
    """
    out: dict[str, Any] = {
        "available": False,
        "broker_price": broker_price,
        "market_price": market_price,
        "broker_source": str(broker_source or ""),
        "market_source": str(market_source or ""),
        "threshold_pct": threshold_pct,
        "gap_points": None, "gap_pct_of_market": None, "gap_pips": None,
        "pip_size": PIP_SIZES_FEED.get(symbol),
        "unit": "pip" if symbol in PIP_SIZES_FEED else "punti di prezzo",
        "over_threshold": None,
        "state": "non misurato: manca un prezzo",
        "comparable": None,
    }
    if broker_price is None or market_price is None:
        return out
    b, m = float(broker_price), float(market_price)
    if not (math.isfinite(b) and math.isfinite(m)) or m == 0:
        return out
    gap = b - m
    pct = gap / m * 100.0
    pip = PIP_SIZES_FEED.get(symbol)
    out.update({
        "available": True,
        "gap_points": round(gap, 6),
        "gap_pct_of_market": round(pct, 4),
        "gap_pips": round(gap / pip, 1) if pip else None,
        "over_threshold": abs(pct) > threshold_pct,
        "comparable": abs(pct) <= threshold_pct,
        "state": (
            "scarto oltre soglia: i due mondi non coincidono, "
            "i risultati non sono confrontabili"
            if abs(pct) > threshold_pct else
            "scarto dentro la soglia dichiarata"
        ),
    })
    return out


def gap_text(gap: dict[str, Any]) -> str:
    """One plain line: both prices, both sources, gap, rising/falling."""
    if not gap.get("available"):
        return "scarto non misurato: manca un prezzo"
    unit = "pip" if gap.get("gap_pips") is not None else "punti"
    val = gap.get("gap_pips") if gap.get("gap_pips") is not None else gap.get("gap_points")
    sign = "+" if (val or 0) > 0 else ""
    line = (
        f"feed {gap.get('broker_price')} ({gap.get('broker_source') or 'broker'}) "
        f"− mercato {gap.get('market_price')} ({gap.get('market_source') or 'mercato'}) "
        f"= scarto {sign}{val} {unit} ({sign}{(gap.get('gap_pct_of_market') or 0):.4f}%)"
    )
    if gap.get("over_threshold"):
        line += " — oltre la soglia 0,2%: i due mondi non coincidono"
    return line


def price_header(symbol: str, *, feed_price: float | None,
                 feed_source: str, feed_kind: str | None,
                 market_price: float | None = None,
                 market_source: str = "",
                 quoted_at: Any = None,
                 now: datetime | None = None) -> dict[str, Any]:
    """The header line above the chart: instrument · feed · age, and the
    market price with the gap next to it when a broker feed is in use."""
    ref = now or datetime.now(UTC)
    label = feed_label(feed_source, kind=feed_kind)
    age_s: float | None = None
    age_txt = "età non disponibile"
    stamp = _parse_dt(quoted_at)
    if stamp is not None:
        age_s = round((ref - stamp).total_seconds(), 1)
        age_txt = age_label(max(0.0, age_s) / 60.0)
    gap = compute_gap(feed_price, market_price, symbol,
                      broker_source=feed_source,
                      market_source=market_source or "mercato")
    is_broker = label["feed_kind"] in ("broker", "simulated")
    parts = [f"{symbol} · {label['feed_label']} · {age_txt}"]
    if is_broker and gap.get("available"):
        parts.append(gap_text(gap))
    elif is_broker:
        if market_price is None:
            parts.append("prezzo di mercato: non disponibile, scarto non misurato")
        else:
            parts.append(
                f"scarto non misurato: prezzo feed non disponibile; "
                f"mercato {market_price} ({market_source or 'mercato'})"
            )
    return {
        "symbol": symbol,
        "feed_id": label["feed_id"],
        "feed_kind": label["feed_kind"],
        "feed_label": label["feed_label"],
        "feed_price": feed_price,
        "feed_age_s": age_s,
        "feed_age_label": age_txt,
        "market_price": market_price,
        "market_label": market_label(market_source),
        "gap": gap,
        "header": " · ".join(parts),
    }


def _parse_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def connected_exchange(keys_path: Path | None = None) -> dict[str, Any]:
    """Is a read-only exchange connection configured on this PC?

    Reads only the git-ignored local key file (Block 28). Returns the
    exchange name, never key values. No file means "not connected":
    the caller then stays on market prices, labelled as such.
    """
    from .exchange_link import _load_keys  # noqa: PLC2701 - same project

    stored = _load_keys(keys_path)
    name = str(stored.get("exchange") or "").strip()
    if not name:
        return {"connected": False, "exchange": "",
                "note": "nessun exchange collegato: prezzi di mercato"}
    return {"connected": True, "exchange": name,
            "note": "exchange collegato in sola lettura (chiavi solo nel file locale)"}


def trade_feed(row: dict[str, Any]) -> str:
    """Feed id stored on one paper trade row; old rows stay undeclared."""
    fid = str(row.get("feed_id") or "").strip()
    if fid:
        return fid
    label = str(row.get("feed_label") or "").strip()
    return label or UNKNOWN_FEED


def feed_split(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Count trades per feed. Mixing different feeds is declared.

    Returns per-feed counts and statistics (win/loss counts over closed
    trades with a measured pnl). When more than one feed is present,
    ``mixed`` is True and a combined figure is labelled as mixed with
    its composition — never summed in silence.
    """
    groups: dict[str, dict[str, Any]] = {}
    for row in rows:
        fid = trade_feed(row)
        g = groups.setdefault(fid, {"feed_id": fid, "trades": 0, "closed": 0,
                                    "wins": 0, "losses": 0, "pnl_abs_sum": 0.0})
        g["trades"] += 1
        pnl = row.get("pnl_abs")
        if pnl is None:
            pnl = row.get("close_profit_abs")
        if row.get("is_open"):
            continue
        if pnl is None:
            continue
        g["closed"] += 1
        g["pnl_abs_sum"] = round(g["pnl_abs_sum"] + float(pnl), 4)
        if float(pnl) > 0:
            g["wins"] += 1
        elif float(pnl) < 0:
            g["losses"] += 1
    feeds = [groups[k] for k in sorted(groups)]
    mixed = len(feeds) > 1
    total_closed = sum(g["closed"] for g in feeds)
    combined = None
    if mixed and total_closed:
        combined = {
            "declared_mixed": True,
            "composition": {g["feed_id"]: g["trades"] for g in feeds},
            "closed": total_closed,
            "wins": sum(g["wins"] for g in feeds),
            "losses": sum(g["losses"] for g in feeds),
            "pnl_abs_sum": round(sum(g["pnl_abs_sum"] for g in feeds), 4),
            "note": ("statistica su più feed insieme, dichiarata come tale: "
                     f"{', '.join(g['feed_id'] for g in feeds)}"),
        }
    return {"feeds": feeds, "mixed": mixed, "combined": combined,
            "total": len(rows)}


def check_no_silent_mix(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Gate used before publishing statistics: mixed feeds must be labelled.

    Returns ok=True only when either a single feed is present or the
    caller-facing combined figure carries the declared_mixed label.
    """
    split = feed_split(rows)
    if not split["mixed"]:
        return {"ok": True, "mixed": False, "reason": "un solo feed"}
    combined = split["combined"]
    ok = bool(combined and combined.get("declared_mixed"))
    return {"ok": ok, "mixed": True,
            "reason": ("più feed sommati solo con etichetta dichiarata"
                       if ok else "feed diversi senza etichetta: vietato")}


class SimulatedBrokerFeed:
    """Declared offline fake broker feed (the 11 November shape).

    Deterministic: gold market 2640.00, broker quote 2750.00, so the
    gap is exactly +110.00 points. Labelled simulated everywhere; it
    never pretends to be a real exchange and uses no network and no key.
    """

    name = "broker simulato"

    def __init__(self, quotes: dict[str, float] | None = None,
                 *, age_s: float = 4.0) -> None:
        self.quotes = dict(quotes or {"XAU/USD": 2750.00, "BTC/USD": 101500.0})
        self.age_s = float(age_s)

    def ticker(self, symbol: str, *, now: datetime | None = None) -> dict[str, Any]:
        ref = now or datetime.now(UTC)
        price = self.quotes.get(symbol)
        quoted = ref.timestamp() - self.age_s
        label = feed_label(self.name, kind="simulated")
        return {
            "symbol": symbol,
            "price": price,
            "available": price is not None,
            "feed_id": label["feed_id"],
            "feed_kind": "simulated",
            "feed_label": label["feed_label"],
            "source": self.name,
            "quoted_at": datetime.fromtimestamp(quoted, tz=UTC).isoformat(),
            "age_s": self.age_s,
        }


def broker_ticker(symbol: str, exchange_name: str, *, now: datetime | None = None) -> dict[str, Any]:
    """Read-only broker quote for one instrument (Block 42, point 1).

    Uses the saved ccxt connection from the git-ignored local key file:
    one ``fetch_ticker`` call, no order, no balance read, and the key
    material is never copied into the returned dict. When anything
    fails the quote is reported as unavailable with a plain reason and
    NO price is invented.
    """
    import time as _time

    from .exchange_link import CCXT_IDS, _load_keys, _scrub  # noqa: PLC2701

    stored = _load_keys()
    key = str(stored.get("key") or "").strip()
    secret = str(stored.get("secret") or "").strip()
    name = str(stored.get("exchange") or exchange_name or "").strip()
    unavailable = {
        "symbol": symbol, "price": None, "available": False,
        "feed_id": f"broker:{name.lower()}", "feed_kind": "broker",
        "feed_label": feed_label(name, kind="broker")["feed_label"],
        "source": name, "quoted_at": None, "age_s": None,
    }
    if not key or not secret or name not in CCXT_IDS:
        unavailable["reason"] = "exchange non collegato o nome non riconosciuto"
        return unavailable
    try:
        import ccxt

        client_cls = getattr(ccxt, CCXT_IDS[name])
        client = client_cls({"apiKey": key, "secret": secret,
                             "timeout": 15000, "enableRateLimit": True})
        tick = client.fetch_ticker(symbol.replace("/USD", "/USDT"))
    except Exception as exc:  # noqa: BLE001 - declared, never invented
        unavailable["reason"] = _scrub(f"feed broker non letto ({type(exc).__name__})", key, secret)
        return unavailable
    price = (tick or {}).get("last")
    if price is None:
        unavailable["reason"] = "feed broker senza ultimo prezzo"
        return unavailable
    stamp = (tick or {}).get("timestamp")
    quoted = (datetime.fromtimestamp(stamp / 1000.0, tz=UTC)
              if isinstance(stamp, (int, float)) else (now or datetime.now(UTC)))
    age_s = max(0.0, ((now or datetime.now(UTC)) - quoted).total_seconds())
    return {
        "symbol": symbol, "price": float(price), "available": True,
        "feed_id": f"broker:{name.lower()}", "feed_kind": "broker",
        "feed_label": feed_label(name, kind="broker")["feed_label"],
        "source": name, "quoted_at": quoted.isoformat(),
        "age_s": round(age_s, 1), "_queried_at": _time.time(),
    }


def run_block42(*, now: datetime | None = None) -> dict[str, Any]:
    """Measure the simulated-broker gap against the market, publish nothing
    invented: the main proof is the declared simulated pair (market
    2640.00, broker 2750.00, the 11 November shape). A second, separate
    check runs the same broker quote against the real Yahoo gold close
    already on disk, labelled as such."""
    ref = now or datetime.now(UTC)
    feed = SimulatedBrokerFeed()
    tick = feed.ticker("XAU/USD", now=ref)
    sim_market = 2640.00
    gap = compute_gap(tick["price"], sim_market, "XAU/USD",
                      broker_source=tick["source"],
                      market_source="mercato simulato")
    header = price_header("XAU/USD", feed_price=tick["price"],
                          feed_source=tick["source"], feed_kind="simulated",
                          market_price=sim_market,
                          market_source="mercato simulato",
                          quoted_at=tick["quoted_at"], now=ref)
    real_price = None
    real_source = ""
    real_at = ""
    try:
        from .walkforward40 import long_frame

        frame = long_frame("XAU/USD")
        last = frame.iloc[-1]
        real_price = float(last["close"])
        real_at = str(last["date"])
        real_source = "Yahoo GC=F (serie storica locale)"
    except Exception as exc:  # noqa: BLE001 - declared, never invented
        real_source = f"non disponibile ({type(exc).__name__})"
    real_gap = compute_gap(tick["price"], real_price, "XAU/USD",
                           broker_source=tick["source"],
                           market_source=real_source or "mercato")
    conn = connected_exchange()
    return {
        "generated_at": ref.isoformat(),
        "real_exchange_measured": False,
        "real_exchange_note": (
            "non misurato con exchange reale: nessun collegamento reale "
            "su questo PC oggi; prova con feed broker simulato dichiarato"
        ),
        "connected_exchange": conn,
        "threshold_pct": GAP_THRESHOLD_PCT,
        "simulated_feed": tick,
        "market": {"price": sim_market, "source": "mercato simulato",
                   "label": market_label("mercato simulato"),
                   "at": tick["quoted_at"]},
        "real_market_control": {
            "price": real_price, "source": real_source,
            "label": market_label(real_source), "at": real_at,
            "gap": real_gap, "gap_line": gap_text(real_gap),
        },
        "gap": gap,
        "gap_line": gap_text(gap),
        "header": header,
        "note": ("Esempio simulato dichiarato, non un exchange reale. "
                 "Su questo feed simulato i conti tornano; sul mercato no: "
                 "lo scarto \u00e8 scritto sopra, mai nascosto."),
    }


def write_reports(result: dict[str, Any]) -> dict[str, Any]:
    REPORT_JSON.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON.write_text(json.dumps(result, indent=1, default=str),
                           encoding="utf-8")
    g = result["gap"]
    ctrl = result.get("real_market_control") or {}
    lines = [
        "# Block 42: il prezzo dice da dove viene (paper)",
        "",
        f"- exchange reale misurato: no ({result['real_exchange_note']})",
        f"- soglia scarto dichiarata: {result['threshold_pct']}%",
        f"- feed simulato: {result['simulated_feed']['feed_label']} "
        f"XAU/USD {result['simulated_feed']['price']} "
        f"({result['simulated_feed']['source']}), et\u00e0 "
        f"{result['simulated_feed']['age_s']} s",
        f"- mercato simulato: {result['market']['price']} "
        f"({result['market']['source']})",
        f"- scarto: {result['gap_line']}",
        f"- stato: {g.get('state')}",
        "",
        "## Controllo separato: stesso broker simulato contro la chiusura vera",
        "",
        f"- mercato vero: {ctrl.get('price')} ({ctrl.get('source')}) al {ctrl.get('at')}",
        f"- scarto: {ctrl.get('gap_line')}",
        "",
        result["note"],
    ]
    REPORT_MD.write_text("\n".join(lines), encoding="utf-8")
    return {"json": str(REPORT_JSON), "md": str(REPORT_MD)}
