"""Block 43: three public exchange feeds, read-only, no keys.

Binance, Coinbase and Kraken expose a public ticker: no account, no key,
no order, no balance. This module probes the three feeds for one or more
symbols, measures the gap against the project's own market price
(Yahoo/CoinGecko chain, same moment), and saves the proof with the exact
read time of every row.

Declared rules (reports/block43_declaration.json, written before the run):

- order of choice for chart and agent: Binance, then Coinbase, then
  Kraken;
- a saved reading is reused only when it is fresh (24 hours); otherwise
  a live probe runs;
- when every public feed is down the caller falls back to the market
  price and writes the reason: no price is ever invented;
- the gap threshold stays 0.2% from Block 42; the same ``compute_gap``
  and the same label functions are reused, never rewritten here;
- tests never touch the network: ``public_feed_enabled`` is False under
  pytest unless NOTTRA_PUBLIC_FEED=1 is set explicitly.
"""

from __future__ import annotations

import html
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from . import feed_binance, feed_coinbase, feed_kraken
from .feed_labels import (
    GAP_THRESHOLD_PCT,
    MARKET_SOURCES,
    compute_gap,
    gap_text,
    market_label,
)

ROOT = Path(__file__).resolve().parents[1]
REPORT_JSON = ROOT / "reports" / "block43_feeds.json"
REPORT_MD = ROOT / "reports" / "block43_feeds.md"

FRESH_HOURS = 24.0
FEED_SYMBOLS = ("BTC/USD", "XRP/USD")
CONNECTORS = (feed_binance, feed_coinbase, feed_kraken)
EXCHANGE_ORDER = tuple(mod.NAME for mod in CONNECTORS)


def public_feed_enabled() -> bool:
    """True only when a real public read is allowed.

    Tests must never touch the network: under pytest the answer is False
    unless the operator sets NOTTRA_PUBLIC_FEED=1 on purpose.
    """
    flag = os.environ.get("NOTTRA_PUBLIC_FEED", "").strip().lower()
    if flag in ("0", "false", "no", "off"):
        return False
    return not (os.environ.get("PYTEST_CURRENT_TEST") and flag != "1")


def connectors(modules: Any = None) -> list[Any]:
    return list(modules or CONNECTORS)


def supported(symbol: str) -> bool:
    return symbol in feed_binance.SYMBOLS


# --------------------------------------------------------------------
# Market reference: the project's own price, labelled, same moment
# --------------------------------------------------------------------

def market_reference(symbol: str, *, now: datetime | None = None,
                     session: Any = None) -> dict[str, Any]:
    """Latest market close from the declared chain, with its own timestamp.

    Crypto uses the existing ``fetch_daily_close`` chain (Coinbase, then
    Yahoo, then CoinGecko). When the chain is down the chart frame is the
    declared fallback. Nothing is invented: a failure stays declared.
    """
    ref = now or datetime.now(UTC)
    asset = symbol.split("/")[0].upper()
    out: dict[str, Any] = {
        "symbol": symbol, "price": None, "source_raw": "", "source": "",
        "label": "", "at": None, "available": False, "reason": "",
    }
    try:
        from .data_sources import fetch_daily_close

        answer = fetch_daily_close(asset, session=session,
                                   start=ref - timedelta(days=7), end=ref)
        frame = answer["frame"]
        last = frame.iloc[-1]
        source_raw = str(answer.get("source") or "")
        out.update({
            "price": float(last["close"]),
            "source_raw": source_raw,
            "source": MARKET_SOURCES.get(source_raw.lower(), source_raw),
            "label": market_label(source_raw),
            "at": str(last["date"]),
            "available": True,
        })
        return out
    except Exception as exc:  # noqa: BLE001 - declared fallback, never invented
        out["reason"] = f"catena di mercato non disponibile ({type(exc).__name__})"
    try:
        from .chart import load_chart_frame
        from .transparency import source_label

        frame, source_raw = load_chart_frame(symbol, "1h", now=ref)
        last = frame.iloc[-1]
        out.update({
            "price": float(last["close"]),
            "source_raw": source_raw,
            "source": source_label(source_raw),
            "label": market_label(source_raw),
            "at": str(last["date"]),
            "available": True,
            "reason": "",
            "fallback_from": "catena giornaliera",
        })
        return out
    except Exception as exc:  # noqa: BLE001
        out["reason"] = (
            f"{out['reason']}; anche il frame del grafico è giù ({type(exc).__name__})"
            if out["reason"] else f"frame del grafico non disponibile ({type(exc).__name__})"
        )
        return out


# --------------------------------------------------------------------
# One measured run: every exchange, every symbol, exact read time
# --------------------------------------------------------------------

def _exchange_summary(name: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    mine = [r for r in rows if r["exchange"] == name]
    ok = [r for r in mine if r.get("available")]
    first = mine[0] if mine else {}
    return {
        "exchange": name,
        "reachable": bool(ok),
        "symbols_ok": len(ok),
        "symbols_tried": len(mine),
        "response_ms": ok[0].get("response_ms") if ok else first.get("response_ms"),
        "http_status": ok[0].get("http_status") if ok else first.get("http_status"),
        "prices": {r["symbol"]: r.get("price") for r in ok},
        "read_at": ok[0].get("read_at") if ok else first.get("read_at"),
        "reason": "" if ok else (first.get("reason") or "nessuna lettura"),
    }


def run_feeds(symbols: Any = None, *, now: datetime | None = None,
              session: Any = None, connectors_list: Any = None,
              market_fn: Any = None) -> dict[str, Any]:
    """Read every public feed once per symbol and measure the gap.

    ``read_at`` is the exact moment of each read (UTC ISO). With ``now``
    fixed the whole run is reproducible (tests); without it every row
    carries the real clock time of its own request.
    """
    started = now or datetime.now(UTC)
    wanted = [str(s) for s in (symbols or FEED_SYMBOLS)]
    mods = connectors(connectors_list)
    mkt_fn = market_fn or (lambda sym: market_reference(sym, now=now, session=session))
    markets = {sym: mkt_fn(sym) for sym in wanted}
    rows: list[dict[str, Any]] = []
    for mod in mods:
        for sym in wanted:
            quote = mod.fetch_price(sym, session=session, now=now)
            mkt = markets.get(sym) or {}
            gap = compute_gap(
                quote.get("price") if quote.get("available") else None,
                mkt.get("price"), sym,
                broker_source=quote.get("exchange", ""),
                market_source=mkt.get("source", ""),
            )
            rows.append({
                **quote,
                "market_price": mkt.get("price"),
                "market_source": mkt.get("source", ""),
                "market_source_raw": mkt.get("source_raw", ""),
                "market_at": mkt.get("at"),
                "market_available": bool(mkt.get("available")),
                "gap": gap,
                "gap_line": gap_text(gap),
            })
    exchanges = [_exchange_summary(mod.NAME, rows) for mod in mods]
    reachable = [e for e in exchanges if e["reachable"]]
    chosen: dict[str, Any] = {}
    for sym in wanted:
        pick = None
        for name in [e["exchange"] for e in exchanges]:
            found = next((r for r in rows if r["exchange"] == name
                          and r["symbol"] == sym and r.get("available")), None)
            if found is not None:
                pick = {
                    "exchange": name, "price": found.get("price"),
                    "read_at": found.get("read_at"),
                    "feed_id": found.get("feed_id"),
                    "feed_label": found.get("feed_label"),
                    "gap": found.get("gap"),
                }
                break
        chosen[sym] = pick or {
            "exchange": "", "price": None, "read_at": "",
            "feed_id": "market", "feed_label": "prezzo di mercato",
            "reason": "nessun exchange pubblico raggiungibile",
        }
    measured = bool(reachable)
    if measured:
        measured_note = (
            f"{len(reachable)} exchange pubblici su {len(exchanges)} hanno risposto "
            f"({', '.join(e['exchange'] for e in reachable)}); nessuna chiave, "
            "nessun ordine, sola lettura"
        )
    else:
        measured_note = (
            "nessun exchange pubblico ha risposto: grafico e agente restano "
            "sul prezzo di mercato e scrivono il motivo"
        )
    chosen_parts = []
    for sym, pick in chosen.items():
        if pick.get("price") is not None:
            chosen_parts.append(f"{sym} da {pick['exchange']} a {pick['price']}")
        else:
            chosen_parts.append(f"{sym} dal mercato ({pick.get('reason')})")
    return {
        "block": 43,
        "generated_at": started.isoformat(),
        "threshold_pct": GAP_THRESHOLD_PCT,
        "exchange_order": [e["exchange"] for e in exchanges],
        "symbols": wanted,
        "exchanges": exchanges,
        "rows": rows,
        "chosen": chosen,
        "chosen_note": "; ".join(chosen_parts),
        "real_exchange_measured": measured,
        "measured_note": measured_note,
        "not_measured": [
            "nessun ordine vero: i connettori leggono solo il prezzo pubblico",
            "nessun saldo o conto privato: nessuna chiave è usata",
            "lo scarto tra exchange non dice quale prezzo sia il tuo: per quello serve il feed del tuo broker",
        ],
        "note": (
            "Prezzi pubblici veri, letti una volta per exchange e simbolo. "
            "Lo scarto è calcolato contro il prezzo di mercato del progetto "
            "nello stesso momento; due letture non sono la stessa asta, quindi "
            "un piccolo scarto è normale ed è scritto, mai nascosto."
        ),
    }


# --------------------------------------------------------------------
# Readable Italian table and saved reports
# --------------------------------------------------------------------

def _fmt_price(value: Any) -> str:
    if value is None:
        return "non letto"
    text = f"{float(value):.8f}".rstrip("0").rstrip(".")
    return text or "0"


def _fmt_ms(value: Any) -> str:
    return "non misurato" if value is None else f"{value} ms"


def _fmt_gap(gap: dict[str, Any]) -> str:
    if not gap or not gap.get("available"):
        return "non misurato"
    return (f"{gap['gap_points']:+.6f} pt "
            f"({gap['gap_pct_of_market']:+.4f}%)")


def feeds_table_text(result: dict[str, Any]) -> str:
    """The Italian table: exchange, answer, time, price, market, gap, clock."""
    head = ["Exchange", "Simbolo", "Raggiungibile", "Tempo", "Prezzo letto",
            "Mercato", "Scarto", "Letto alle (UTC)"]
    body: list[list[str]] = []
    for row in result.get("rows") or []:
        body.append([
            str(row.get("exchange") or ""),
            str(row.get("symbol") or ""),
            "sì" if row.get("available") else "no",
            _fmt_ms(row.get("response_ms")),
            _fmt_price(row.get("price")),
            f"{_fmt_price(row.get('market_price'))} ({row.get('market_source') or 'mercato'})",
            _fmt_gap(row.get("gap") or {}),
            str(row.get("read_at") or "non letto"),
        ])
    widths = [len(h) for h in head]
    for line in body:
        for pos, cell in enumerate(line):
            widths[pos] = max(widths[pos], len(cell))
    lines = ["  ".join(h.ljust(widths[pos]) for pos, h in enumerate(head))]
    lines.append("  ".join("-" * widths[pos] for pos in range(len(head))))
    for line in body:
        lines.append("  ".join(cell.ljust(widths[pos]) for pos, cell in enumerate(line)))
    lines.append("")
    lines.append(f"soglia scarto dichiarata: {GAP_THRESHOLD_PCT}% "
                 "(oltre soglia i due mondi non coincidono)")
    lines.append(f"feed scelto: {result.get('chosen_note') or 'nessuno'}")
    problems = [r for r in (result.get("rows") or []) if not r.get("available")]
    for row in problems:
        status = row.get("http_status")
        code = f"HTTP {status}" if status is not None else "senza codice HTTP"
        lines.append(f"- {row.get('exchange')} {row.get('symbol')}: {code} — "
                     f"{row.get('reason') or 'motivo non dichiarato'}")
    return "\n".join(lines)


def write_reports(result: dict[str, Any]) -> dict[str, str]:
    REPORT_JSON.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON.write_text(json.dumps(result, indent=1, default=str),
                           encoding="utf-8")
    lines = [
        "# Block 43: tre exchange pubblici, letti davvero (paper, sola lettura)",
        "",
        f"- lettura: {result.get('generated_at')}",
        f"- esito: {result.get('measured_note')}",
        f"- soglia scarto dichiarata: {result.get('threshold_pct')}%",
        f"- ordine di scelta: {' → '.join(result.get('exchange_order') or [])}",
        "",
        "```",
        feeds_table_text(result),
        "```",
        "",
        "## Cosa resta non misurato",
        "",
        *[f"- {item}" for item in result.get("not_measured") or []],
        "",
        str(result.get("note") or ""),
    ]
    REPORT_MD.write_text("\n".join(lines), encoding="utf-8")
    return {"json": str(REPORT_JSON), "md": str(REPORT_MD)}


def load_report(path: Path | None = None) -> dict[str, Any]:
    """Read the saved Block 43 proof. Missing or bad file = declared empty."""
    target = Path(path) if path is not None else REPORT_JSON
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"available": False, "rows": [], "exchanges": [],
                "reason": "report Blocco 43 assente o illeggibile: esegui `feeds`"}
    if not isinstance(raw, dict):
        return {"available": False, "rows": [], "exchanges": [],
                "reason": "report Blocco 43 in formato inatteso"}
    raw["available"] = True
    return raw


def _parse_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp if stamp.tzinfo is not None else stamp.replace(tzinfo=UTC)


def quote_from_report(symbol: str, *, now: datetime | None = None,
                      report: dict[str, Any] | None = None,
                      max_age_hours: float = FRESH_HOURS) -> dict[str, Any] | None:
    """First fresh saved reading for one symbol, in the declared order."""
    ref = now or datetime.now(UTC)
    data = report if report is not None else load_report()
    if not data.get("available"):
        return None
    order = list(data.get("exchange_order") or EXCHANGE_ORDER)
    rows = list(data.get("rows") or [])
    rows.sort(key=lambda r: (order.index(r.get("exchange")) if r.get("exchange") in order else len(order)))
    for row in rows:
        if row.get("symbol") != symbol or not row.get("available"):
            continue
        if row.get("price") is None:
            continue
        stamp = _parse_dt(row.get("read_at"))
        if stamp is None:
            continue
        age_h = max(0.0, (ref - stamp).total_seconds()) / 3600.0
        if age_h > max_age_hours:
            continue
        return {
            "available": True,
            "price": float(row["price"]),
            "exchange": row.get("exchange") or "",
            "symbol": symbol,
            "feed_id": row.get("feed_id") or f"public:{str(row.get('exchange')).lower()}",
            "feed_kind": "broker",
            "feed_label": row.get("feed_label") or f"feed exchange pubblico {row.get('exchange')}",
            "read_at": row.get("read_at"),
            "quoted_at": row.get("read_at"),
            "age_hours": round(age_h, 4),
            "gap": row.get("gap"),
            "source": "report",
            "report_generated_at": data.get("generated_at"),
        }
    return None


def chosen_public_quote(symbol: str, *, now: datetime | None = None,
                        session: Any = None, report: dict[str, Any] | None = None,
                        connectors_list: Any = None,
                        allow_live: bool = True) -> dict[str, Any]:
    """First reachable public exchange feed for one symbol.

    A fresh saved reading wins (same proof already measured). Otherwise
    the three feeds are probed live in the declared order. When all are
    down the answer is available=False with the real HTTP codes: the
    caller falls back to the market and writes that reason.
    """
    ref = now or datetime.now(UTC)
    if not supported(symbol):
        return {"available": False, "symbol": symbol, "source": "feed pubblico",
                "reason": f"simbolo non coperto dai feed pubblici: {symbol}",
                "http_status": None, "attempts": []}
    if not public_feed_enabled() and not allow_live:
        return {"available": False, "symbol": symbol, "source": "guardia test",
                "reason": "feed pubblico disattivato sotto pytest (NOTTRA_PUBLIC_FEED=1 per provarlo)",
                "http_status": None, "attempts": []}
    saved = quote_from_report(symbol, now=ref, report=report)
    if saved is not None:
        return saved
    attempts: list[dict[str, Any]] = []
    mods = connectors(connectors_list)
    if not allow_live:
        return {"available": False, "symbol": symbol, "source": "feed pubblico",
                "reason": "lettura live non consentita", "http_status": None,
                "attempts": attempts}
    for mod in mods:
        quote = mod.fetch_price(symbol, session=session, now=now)
        attempts.append({
            "exchange": quote.get("exchange"), "available": bool(quote.get("available")),
            "http_status": quote.get("http_status"), "response_ms": quote.get("response_ms"),
            "reason": quote.get("reason") or "",
        })
        if quote.get("available") and quote.get("price") is not None:
            return {
                "available": True,
                "price": float(quote["price"]),
                "exchange": quote.get("exchange") or "",
                "symbol": symbol,
                "feed_id": quote.get("feed_id") or "",
                "feed_kind": "broker",
                "feed_label": quote.get("feed_label") or "",
                "read_at": quote.get("read_at"),
                "quoted_at": quote.get("quoted_at"),
                "age_hours": 0.0,
                "gap": None,
                "source": "live",
                "attempts": attempts,
            }
    detail = "; ".join(
        f"{a['exchange']} "
        + (f"HTTP {a['http_status']}" if a.get("http_status") is not None else "senza HTTP")
        + (f" ({a['reason']})" if a.get("reason") else "")
        for a in attempts
    ) or "nessun connettore pubblico configurato"
    return {"available": False, "symbol": symbol, "source": "feed pubblico",
            "reason": f"tutti gli exchange pubblici sono giù: {detail}",
            "http_status": attempts[0].get("http_status") if attempts else None,
            "attempts": attempts}


def apply_public_feed(feed_info: dict[str, Any], symbol: str, *,
                      last_close: float | None, source_raw: str,
                      now: datetime) -> dict[str, Any]:
    """Chart/web payload header: public exchange price when reachable.

    Block 42 labels stay in charge: broker kind, feed label, market price
    next to it, gap in points and percent. When no feed answers, the
    market price stays and ``public_feed`` carries the real reason.
    """
    from .feed_labels import price_header

    pub = chosen_public_quote(symbol, now=now, allow_live=public_feed_enabled())
    info = dict(feed_info)
    if not pub.get("available"):
        info["public_feed"] = {
            "available": False,
            "reason": pub.get("reason") or "nessun exchange pubblico raggiungibile",
            "fell_back_to": "prezzo di mercato",
            "note": "exchange pubblico non raggiungibile: il grafico usa il mercato e scrive il motivo",
        }
        return info
    hdr = price_header(
        symbol, feed_price=pub["price"], feed_source=pub.get("exchange") or "",
        feed_kind="broker", market_price=last_close, market_source=source_raw,
        quoted_at=pub.get("read_at"), now=now,
    )
    hdr["feed_label"] = pub.get("feed_label") or hdr["feed_label"]
    parts = [f"{symbol} · {hdr['feed_label']} · {hdr['feed_age_label']}"]
    if hdr["gap"].get("available"):
        parts.append(gap_text(hdr["gap"]))
    parts.append("exchange pubblico senza chiavi")
    hdr["header"] = " · ".join(parts)
    info.update({
        "feed_id": hdr["feed_id"],
        "feed_kind": "broker",
        "feed_label": hdr["feed_label"],
        "feed_price": pub["price"],
        "market_price": last_close,
        "market_label": hdr["market_label"],
        "gap": hdr["gap"],
        "header": hdr["header"],
        "feed_age_s": hdr["feed_age_s"],
        "public_feed": {
            "available": True,
            "exchange": pub.get("exchange"),
            "read_at": pub.get("read_at"),
            "source": pub.get("source"),
            "note": "exchange pubblico, sola lettura, nessuna chiave",
        },
    })
    return info


def feeds_table_html(result: dict[str, Any]) -> str:
    """The /limiti table: the proof, every row with its exact UTC time."""
    head = ("Exchange", "Simbolo", "Raggiungibile", "Tempo di risposta",
            "Prezzo letto", "Mercato", "Scarto", "Letto alle (UTC)")
    rows_html: list[str] = []
    for row in result.get("rows") or []:
        gap = _fmt_gap(row.get("gap") or {})
        rows_html.append(
            "<tr>"
            f"<td>{html.escape(str(row.get('exchange') or ''))}</td>"
            f"<td>{html.escape(str(row.get('symbol') or ''))}</td>"
            f"<td>{'sì' if row.get('available') else 'no'}</td>"
            f"<td>{html.escape(_fmt_ms(row.get('response_ms')))}</td>"
            f"<td>{html.escape(_fmt_price(row.get('price')))}</td>"
            f"<td>{html.escape(_fmt_price(row.get('market_price')))}"
            f" ({html.escape(str(row.get('market_source') or 'mercato'))})</td>"
            f"<td>{html.escape(gap)}</td>"
            f"<td>{html.escape(str(row.get('read_at') or 'non letto'))}</td>"
            "</tr>"
        )
    header = "".join(f"<th>{html.escape(h)}</th>" for h in head)
    notes = []
    for row in result.get("rows") or []:
        if row.get("available"):
            continue
        status = row.get("http_status")
        code = f"HTTP {status}" if status is not None else "senza codice HTTP"
        notes.append(
            f"<li>{html.escape(str(row.get('exchange') or ''))} "
            f"{html.escape(str(row.get('symbol') or ''))}: {html.escape(code)} — "
            f"{html.escape(str(row.get('reason') or 'motivo non dichiarato'))}</li>"
        )
    note_html = f"<ul>{''.join(notes)}</ul>" if notes else ""
    return (
        '<div class="table-wrap"><table><thead><tr>'
        f"{header}</tr></thead><tbody>{''.join(rows_html)}</tbody></table></div>"
        f"{note_html}"
    )
