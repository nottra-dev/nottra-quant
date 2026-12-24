"""Local dashboard: the real state of the paper system, in one page.

It reads files and the SQLite logs, it asks two public price sources, and it
runs the same commands a person would type. It never invents a number: when a
value is missing the page prints "non disponibile" with the reason and the
time of the attempt.

What it shows:

- prices: Coinbase first, Kraken as a reserve, and the page says which one
  answered;
- risk: the risk snapshot in ``paper/risk_state.json`` plus the paper databases, and the equity
  history chart from ``reports/equity_history.jsonl``;
- registry: the last protection refusals and the last decisions, with reasons;
- regime: ATR, candle width and ADX from the cached candles;
- trends: variations, distance from the moving averages, realised volatility,
  BTC against ETH, regime changes — all from the candles already downloaded;
- context: Fear & Greed, global dominance and capitalisation, funding rate and
  open interest, each with name, value, fetch time, latency and status;
- headlines: CoinDesk and Cointelegraph RSS, only for context;
- session: the dry-run supervisor and its restart record.

Commands need the local token (``paper/dashboard_token.txt``, mode 0600).
Reading needs none. No key, no paid service, no personal data, and the server
binds 127.0.0.1 only.
"""

from __future__ import annotations

import contextlib
import getpass
import json
import math
import sqlite3
import sys
import threading
import time
import webbrowser
from datetime import UTC, date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from . import antiloss, equity_history, session, tokenstore
from . import mode as mode_mod
from .backtest_fast import BacktestConfig, result_to_dict, run_backtest
from .command_runner import CommandRunner
from .context import context_overview
from .costs import TIMEFRAME
from .dashboard_v63 import build_v63_page as _build_v63
from .data import load_cached_ohlcv
from .design_css import DASHBOARD_ONLY_CSS, SHARED_CSS
from .events import is_extreme, measure_all
from .files import atomic_write_json
from .lab_config import load_lab_config
from .net import fetch_with_retry, http_json, http_text
from .protection import ProtectionGuard, load_limits
from .sentiment import current_sentiment
from .sqlite_health import check_sqlite, corrupt_message
from .supervisor import Supervisor

ROOT = Path(__file__).resolve().parents[1]

_agent_mod: Any = None


class _LazyAgentModule:
    """Defers the ``agent`` import until a dashboard handler actually
    uses it, so news parsing and the Block 35 endpoints stay light."""

    def __getattr__(self, name: str) -> Any:
        global _agent_mod
        if _agent_mod is None:
            from . import agent as _agent

            _agent_mod = _agent
        return getattr(_agent_mod, name)


agent_mod = _LazyAgentModule()  # type: ignore[assignment]
REPORTS = ROOT / "reports"
PAPER = ROOT / "paper"
# The live risk snapshot is rewritten on every read, so it lives with the
# other paper runtime state (git-ignored), not in the tracked reports
# folder. The file name stays risk_state.json.
RISK_STATE = PAPER / "risk_state.json"
PROTECTION_STATE = PAPER / "protection_state.json"
DECISIONS_DB = PAPER / "decisions.sqlite"
TRADES_DB = PAPER / "trades.sqlite"
PAPER_CONFIG = ROOT / "configs" / "paper.json"
PROTECTION_CONFIG = ROOT / "configs" / "protection.json"
ANTILOSS_CONFIG = ROOT / "configs" / "antiloss.json"
ANTILOSS_STATE = ROOT / "paper" / "antiloss_state.json"
ANTILOSS_REPORT = ROOT / "reports" / "block50.json"
ANTILOSS_REPORT_FALLBACK = ROOT / "reports" / "block49.json"
ANTILOSS_REPORT_FALLBACK_2 = ROOT / "reports" / "block48.json"
DATA_DIR = ROOT / "user_data" / "data" / "coinbase"

COINBASE_URL = "https://api.exchange.coinbase.com/products/{pair}/ticker"
COINBASE_WS_URL = "wss://ws-feed.exchange.coinbase.com"
KRAKEN_URL = "https://api.kraken.com/0/public/Ticker?pair={pair}"
FEEDS = (
    ("CoinDesk", "https://www.coindesk.com/arc/outboundfeeds/rss/"),
    ("Cointelegraph", "https://cointelegraph.com/rss"),
)
NEWS_TTL = 300.0
CONTEXT_TTL = 120.0
ACTIONS = ("pause", "stop", "restart", "risk-resume", "start", "resume", "emergency-stop")
# Block 12 A5: one switch per protection. Names match protection.py limits.
PROTECTION_SWITCHES = ("daily_loss", "kill_switch", "breaker_reduce", "breaker_stop", "data", "single_asset", "total_exposure", "leverage")

_news_cache: dict[str, Any] = {"at": 0.0, "payload": None}
_command_runner: CommandRunner | None = None
_command_runner_lock = threading.Lock()


def dashboard_command_runner(server: Any = None) -> CommandRunner:
    """One runner per process; tests can inject their own on the server."""
    injected = getattr(server, "command_runner", None) if server is not None else None
    if injected is not None:
        return injected
    global _command_runner
    with _command_runner_lock:
        if _command_runner is None:
            _command_runner = CommandRunner()
    return _command_runner
_context_cache: dict[str, Any] = {"at": 0.0, "payload": None}
_supervisor_lock = threading.Lock()
_supervisor: Supervisor | None = None


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def unavailable(reason: str) -> dict[str, Any]:
    return {"available": False, "reason": reason, "ts": now_iso()}


def _http_text(url: str, timeout: float = 6.0) -> str:
    return fetch_with_retry(lambda: http_text(url, timeout), attempts=2, base_delay=0.5)


def _http_json(url: str, timeout: float = 6.0) -> dict[str, Any]:
    return http_json(url, timeout)


def coinbase_price(pair: str = "BTC/USD", url_template: str = COINBASE_URL) -> float:
    payload = _http_json(url_template.format(pair=pair.replace("/", "-")))
    return float(payload["price"])


def kraken_price(pair: str = "BTC/USD", url_template: str = KRAKEN_URL) -> float:
    symbol = {"BTC/USD": "XBTUSD", "ETH/USD": "ETHUSD"}.get(pair, "XBTUSD")
    payload = _http_json(url_template.format(pair=symbol))
    result = payload["result"]
    ticker = next(value for key, value in result.items() if key != "last")
    return float(ticker["c"][0])


def live_price(
    pair: str = "BTC/USD",
    coinbase_url: str = COINBASE_URL,
    kraken_url: str = KRAKEN_URL,
) -> dict[str, Any]:
    """Coinbase first, Kraken as a reserve. The answer names the source used."""
    errors: dict[str, str] = {}
    attempted_at = now_iso()
    try:
        price = coinbase_price(pair, coinbase_url)
        return {
            "available": True,
            "pair": pair,
            "source": "coinbase",
            "price": price,
            "quote": "USD",
            "ts": now_iso(),
            "attempted_at": attempted_at,
            "errors": errors,
        }
    except Exception as exc:  # noqa: BLE001 - any network problem moves to the reserve
        errors["coinbase"] = f"{exc.__class__.__name__}: {exc}"[:200]
    try:
        price = kraken_price(pair, kraken_url)
        return {
            "available": True,
            "pair": pair,
            "source": "kraken",
            "price": price,
            "quote": "USD",
            "ts": now_iso(),
            "attempted_at": attempted_at,
            "errors": errors,
            "note": "Coinbase did not answer, Kraken did",
        }
    except Exception as exc:  # noqa: BLE001
        errors["kraken"] = f"{exc.__class__.__name__}: {exc}"[:200]
    return {
        "available": False,
        "pair": pair,
        "source": "non disponibile",
        "price": None,
        "quote": "USD",
        "ts": now_iso(),
        "attempted_at": attempted_at,
        "errors": errors,
        "reason": "both price sources failed",
    }


def _local_name(tag: str) -> str:
    return tag.split("}")[-1]


def _feed_timestamp(raw: str) -> float:
    if not raw:
        return 0.0
    from email.utils import parsedate_to_datetime

    try:
        return parsedate_to_datetime(raw).timestamp()
    except (TypeError, ValueError):
        pass
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def parse_feed(xml_text: str, source: str, limit: int = 6) -> list[dict[str, Any]]:
    """RSS 2.0 and Atom entries, without extra libraries."""
    import xml.etree.ElementTree as ET

    root = ET.fromstring(xml_text)
    items: list[dict[str, Any]] = []
    for element in root.iter():
        if _local_name(element.tag) not in ("item", "entry"):
            continue
        fields: dict[str, str] = {}
        link = ""
        for child in element:
            name = _local_name(child.tag)
            if name == "link" and child.get("href"):
                link = child.get("href", "")
                continue
            if child.text and name not in fields:
                fields[name] = child.text.strip()
        published = fields.get("pubDate") or fields.get("published") or fields.get("date") or ""
        items.append(
            {
                "source": source,
                "title": fields.get("title", ""),
                "link": link or fields.get("link", ""),
                "date": published,
                "published_ts": _feed_timestamp(published),
            }
        )
        if len(items) >= limit:
            break
    return items


def news(ttl: float = NEWS_TTL) -> dict[str, Any]:
    """Headlines for context only. They never feed a decision."""
    cached = _news_cache["payload"]
    if cached and time.time() - _news_cache["at"] < ttl:
        return cached
    items: list[dict[str, Any]] = []
    errors: dict[str, str] = {}
    attempted_at = now_iso()
    for name, url in FEEDS:
        try:
            items.extend(parse_feed(_http_text(url), name))
        except Exception as exc:  # noqa: BLE001
            errors[name] = f"{exc.__class__.__name__}: {exc}"[:200]
    items.sort(key=lambda item: item["published_ts"], reverse=True)
    payload = {
        "available": bool(items),
        "items": items[:10],
        "errors": errors,
        "fetched_at": now_iso(),
        "attempted_at": attempted_at,
        "note": "context only: these headlines are not used to decide anything",
    }
    _news_cache.update({"at": time.time(), "payload": payload})
    return payload


def context(ttl: float = CONTEXT_TTL) -> dict[str, Any]:
    """Fear & Greed, global market and derivatives, with a short cache."""
    cached = _context_cache["payload"]
    if cached and time.time() - _context_cache["at"] < ttl:
        return cached
    payload = context_overview()
    _context_cache.update({"at": time.time(), "payload": payload})
    return payload


def trends(data_dir: Path | None = None) -> dict[str, Any]:
    try:
        from .trends import trend_report
    except ImportError as exc:
        return unavailable(f"trend report unavailable: {exc.__class__.__name__}: {exc}")

    try:
        return trend_report(data_dir=data_dir)
    except ImportError as exc:
        return unavailable(f"trend report unavailable: {exc.__class__.__name__}: {exc}")


def comparison_note(path: Path | None = None) -> dict[str, Any]:
    """The measured answer to 'does the context help?', in one readable line."""
    target = Path(path) if path is not None else REPORTS / "comparison.md"
    if not target.exists():
        return {
            "available": False,
            "text": "non disponibile: run nottra-quant compare-context first",
            "path": str(target),
        }
    verdict = ""
    for line in target.read_text(encoding="utf-8").splitlines():
        if line.startswith("**Verdict:"):
            verdict = line.removeprefix("**Verdict:").strip().rstrip("*").strip()
            break
    if not verdict:
        verdict = "no verdict line found in comparison.md"
    return {"available": True, "text": verdict, "path": str(target)}


LAB_PATH = REPORTS / "strategy_lab.json"
PROPOSALS_DB = PAPER / "proposals.sqlite"
AGENT_STATE_PATH = PAPER / "agent_state.json"
STRATEGY_SWITCHES = PAPER / "strategy_switches.json"
EUR_NOTE = "EUR amounts are the USD paper amounts (the paper wallet is USD)."
POSITION_TTL_S = 30.0
_position_cache: dict[str, Any] = {"at": 0.0, "payload": None}

def _eur(value: float | None) -> float | None:
    return None if value is None else round(float(value), 4)


def _parse_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def open_positions(db_path: Path | None = None, price: float | None = None) -> dict[str, Any]:
    """Open paper trades from the Freqtrade dry-run file. Never a fake zero."""
    path = Path(db_path) if db_path is not None else TRADES_DB
    if not path.exists():
        return {
            "available": False,
            "reason": f"non disponibile: no dry-run trades file at {path}",
            "positions": [],
            "ts": now_iso(),
        }
    try:
        connection = sqlite3.connect(str(path))
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            "select id, pair, strategy, enter_tag, is_short, open_rate, open_date,"
            " amount, stake_amount, close_profit_abs from trades where is_open = 1"
            " order by open_date"
        ).fetchall()
        connection.close()
    except sqlite3.Error as exc:
        return {
            "available": False,
            "reason": f"non disponibile: trades file unreadable ({exc.__class__.__name__})",
            "positions": [],
            "ts": now_iso(),
        }
    now = datetime.now(UTC)
    positions: list[dict[str, Any]] = []
    for row in rows:
        opened = _parse_dt(row["open_date"])
        held_s = (now - opened).total_seconds() if opened else None
        pnl_pct = None
        pnl_eur = None
        if price is not None and row["open_rate"]:
            direction = -1.0 if row["is_short"] else 1.0
            pnl_pct = direction * (float(price) / float(row["open_rate"]) - 1.0) * 100.0
            amount = float(row["amount"] or 0.0)
            entry_value = amount * float(row["open_rate"])
            pnl_eur = direction * amount * float(price) - entry_value
            # Entry fee already sits inside stake_amount in the dry run; the
            # exit fee is not known yet, so the estimate is labelled.
        positions.append(
            {
                "id": row["id"],
                "pair": row["pair"],
                "strategy": row["strategy"] or "non disponibile",
                "direction": "short" if row["is_short"] else "long",
                "entry_price": row["open_rate"],
                "open_date": str(row["open_date"]) if row["open_date"] else None,
                "current_price": price,
                "pnl_pct": None if pnl_pct is None else round(pnl_pct, 4),
                "pnl_eur": _eur(pnl_eur),
                "pnl_note": (
                    "estimate at the current price, before the exit fee"
                    if price is not None
                    else "current price not available, so no profit estimate"
                ),
                "held_hours": None if held_s is None else round(held_s / 3600.0, 2),
                "stake": row["stake_amount"],
                "entry_reason": row["enter_tag"] or "non disponibile: no enter_tag stored",
            }
        )
    return {
        "available": True,
        "count": len(positions),
        "positions": positions,
        "price_used": price,
        "eur_note": EUR_NOTE,
        "ts": now_iso(),
        "source": str(path),
    }


def cached_positions() -> dict[str, Any]:
    """Positions measured with the live BTC price, cached for 30 seconds."""
    stamp = time.monotonic()
    if _position_cache["payload"] is not None and stamp - float(_position_cache["at"]) < POSITION_TTL_S:
        return _position_cache["payload"]
    price_payload = live_price()
    price = price_payload.get("price") if price_payload.get("available") else None
    payload = open_positions(price=price)
    payload["price_payload"] = price_payload
    _position_cache.update({"at": stamp, "payload": payload})
    return payload


def closed_trade_results(db_path: Path | None = None, limit: int = 500) -> dict[str, Any]:
    path = Path(db_path) if db_path is not None else TRADES_DB
    if not path.exists():
        return {"available": False, "reason": f"non disponibile: no dry-run trades file at {path}", "results": []}
    try:
        connection = sqlite3.connect(str(path))
        rows = connection.execute(
            "select close_profit_abs from trades"
            " where is_open = 0 and close_date is not null and close_profit_abs is not null order by close_date limit ?",
            (int(limit),),
        ).fetchall()
        connection.close()
    except sqlite3.Error as exc:
        return {"available": False, "reason": f"non disponibile: trades file unreadable ({exc.__class__.__name__})", "results": []}
    results = [float(row[0]) for row in rows if row[0] is not None]
    return {"available": True, "count": len(results), "results": results, "source": str(path)}


def paper_ops() -> dict[str, Any]:
    """Block 63: simple paper operations table (open + closed) from the dry-run DB."""
    path = TRADES_DB
    if not path.exists():
        return {"available": False, "reason": f"non disponibile: no trades file at {path}",
                "open": [], "closed": [], "summary": {"gains": 0.0, "losses": 0.0, "total": 0.0, "count": 0}}
    try:
        connection = sqlite3.connect(str(path))
        open_rows = connection.execute(
            "select pair, open_date, open_rate, stake_amount, is_short from trades where is_open = 1"
        ).fetchall()
        closed_rows = connection.execute(
            "select pair, open_date, close_date, close_profit_abs, exit_reason, is_short"
            " from trades where is_open = 0 order by close_date limit 500"
        ).fetchall()
        connection.close()
    except sqlite3.Error as exc:
        return {"available": False, "reason": f"non disponibile: trades file unreadable ({exc.__class__.__name__})",
                "open": [], "closed": [], "summary": {"gains": 0.0, "losses": 0.0, "total": 0.0, "count": 0}}
    closed = [{"pair": r[0], "open_date": r[1], "close_date": r[2],
               "pnl": float(r[3] or 0.0), "exit_reason": r[4], "is_short": bool(r[5])}
              for r in closed_rows]
    open_list = [{"pair": r[0], "open_date": r[1], "open_rate": r[2],
                  "stake_amount": r[3], "is_short": bool(r[4])} for r in open_rows]
    gains = round(sum(t["pnl"] for t in closed if t["pnl"] > 0), 2)
    losses = round(sum(t["pnl"] for t in closed if t["pnl"] < 0), 2)
    return {"available": True, "open": open_list, "closed": closed,
            "summary": {"gains": gains, "losses": losses, "total": round(gains + losses, 2),
                        "count": len(closed)}, "read_at": now_iso()}


def risk_bars() -> dict[str, Any]:
    """Daily loss and drawdown against their limits, as measured ratios."""
    payload = risk_state()
    daily = payload.get("daily_loss_pct")
    daily_limit = payload.get("daily_limit_pct")
    drawdown = payload.get("drawdown_pct")
    drawdown_limit = payload.get("drawdown_limit_pct")

    def bar(value: Any, limit: Any) -> dict[str, Any]:
        if value is None or limit is None or float(limit) <= 0:
            return {"available": False, "reason": "non disponibile: value or limit missing", "used_pct": None}
        used = float(value) / float(limit) * 100.0
        return {
            "available": True,
            "value_pct": round(float(value), 2),
            "limit_pct": round(float(limit), 2),
            "used_pct": round(used, 1),
            "remaining_pct": round(max(0.0, float(limit) - float(value)), 2),
            "state": "beyond the limit" if used >= 100 else ("close to the limit" if used >= 75 else "within the limit"),
        }

    return {
        "available": payload.get("available", False),
        "daily_loss": bar(daily, daily_limit),
        "drawdown": bar(drawdown, drawdown_limit),
        "equity": payload.get("equity"),
        "updated_at": payload.get("updated_at"),
        "eur_note": EUR_NOTE,
    }


def decision_records(
    db_path: Path | None = None,
    limit: int = 100,
    strategy: str | None = None,
    outcome: str | None = None,
) -> dict[str, Any]:
    """Decision register with the risk block that belongs to each row.

    ``decisions`` has no strategy column. The strategy (and the entry reason)
    come from the matching executed agent proposal when the time and pair
    line up, so the filter never invents a strategy the log does not hold.
    """
    path = Path(db_path) if db_path is not None else DECISIONS_DB
    if not path.exists():
        return {"available": False, "reason": "Registro decisioni non disponibile: nessun registro decisioni", "records": [], "explain": "Nessun file registro decisioni. Si crea al primo avvio del sistema."}
    try:
        connection = sqlite3.connect(str(path))
        connection.row_factory = sqlite3.Row
        rows = [
            dict(row)
            for row in connection.execute(
                "select ts, pair, signal, price, reason, outcome, outcome_pct from decisions"
                " order by ts desc limit ?",
                (int(limit),),
            ).fetchall()
        ]
        blocks = [
            dict(row)
            for row in connection.execute(
                "select ts, pair, limit_name, reason from protection_events"
                " order by ts desc limit ?",
                (int(limit) + 50,),
            ).fetchall()
        ]
        connection.close()
    except sqlite3.Error as exc:
        return {"available": False, "reason": "Registro decisioni non disponibile: " + str(exc), "records": [], "explain": corrupt_message(str(path), str(exc))}
    proposals = agent_proposals(limit=200).get("proposals") or []
    executed = [item for item in proposals if item.get("status") in ("executed", "approved", "pending")]
    records: list[dict[str, Any]] = []
    for row in rows:
        mine = None
        for item in executed:
            if item.get("pair") == row.get("pair") and str(item.get("ts", ""))[:19] == str(row.get("ts", ""))[:19]:
                mine = item
                break
        block = None
        for event in blocks:
            if event.get("pair") == row.get("pair") and str(event.get("ts", ""))[:19] == str(row.get("ts", ""))[:19]:
                block = event
                break
        records.append(
            {
                **row,
                "strategy": (mine or {}).get("strategy") or "non disponibile",
                "blocked_by_risk": block is not None,
                "risk_block": block,
            }
        )
    if strategy:
        records = [r for r in records if r.get("strategy") == strategy]
    if outcome:
        wanted = "blocked" if outcome == "blocked" else outcome
        if wanted == "blocked":
            records = [r for r in records if r.get("blocked_by_risk")]
        else:
            records = [r for r in records if (r.get("outcome") or "") == wanted]
    strategies = sorted({r["strategy"] for r in records})
    return {"available": True, "records": records, "strategies": strategies, "source": str(path)}


def agent_proposals(
    limit: int = 50,
    status: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    path = Path(db_path) if db_path is not None else PROPOSALS_DB
    if not path.exists():
        return {"available": False, "reason": "non disponibile: no agent proposal log yet. Run nottra-quant agent.", "proposals": []}
    log = agent_mod.ProposalLog(path)
    try:
        rows = log.rows(limit=limit, status=status)
        pending = log.pending(limit=20)
        summary = log.summary()
    finally:
        log.close()
    return {
        "available": True,
        "proposals": [row.as_dict() for row in rows],
        "pending": [row.as_dict() for row in pending],
        "summary": summary,
        "source": str(path),
    }


def agent_memory(path: Path | None = None) -> dict[str, Any]:
    payload = agent_mod.load_memory(path if path is not None else agent_mod.MEMORY_PATH)
    if not payload.get("available"):
        return {"available": False, "reason": f"non disponibile: {payload.get('reason')}", "entries": [], "count": 0}
    entries = list(payload.get("entries") or [])
    return {"available": True, "count": len(entries), "entries": entries[-50:], "path": payload.get("path")}


def strategies_with_state(path: Path | None = None) -> dict[str, Any]:
    payload = agent_mod.lab_on_off(STRATEGY_SWITCHES)
    memory = agent_memory()
    return {
        "available": payload.get("available", False),
        "reason": payload.get("reason"),
        "path": payload.get("path"),
        "generated_at": payload.get("generated_at"),
        "best_by_return": payload.get("best_by_return"),
        "strategies": payload.get("strategies") or {},
        "switches": payload.get("switches") or {},
        "memory_count": memory.get("count", 0),
    }


def limit_values() -> dict[str, Any]:
    limits = load_limits(PROTECTION_CONFIG)
    return {
        "available": PROTECTION_CONFIG.exists(),
        "path": str(PROTECTION_CONFIG),
        "max_daily_loss_pct": round(limits.max_daily_loss_pct * 100.0, 2),
        "max_drawdown_pct": round(limits.max_drawdown_pct * 100.0, 2),
        "max_stake_pct": round(limits.max_stake_pct * 100.0, 2),
        "limits": limits.as_dict(),
    }


def validate_limit_values(
    daily_pct: float | None = None,
    drawdown_pct: float | None = None,
    stake_pct: float | None = None,
) -> dict[str, float]:
    values: dict[str, float] = {}
    if daily_pct is not None:
        if not 0 < daily_pct < 100:
            raise ValueError("daily loss limit must be between 0 and 100 percent")
        values["max_daily_loss_pct"] = daily_pct / 100.0
    if drawdown_pct is not None:
        if not 0 < drawdown_pct < 100:
            raise ValueError("drawdown limit must be between 0 and 100 percent")
        values["max_drawdown_pct"] = drawdown_pct / 100.0
    if stake_pct is not None:
        if not 0 < stake_pct <= 100:
            raise ValueError("stake limit must be between 0 and 100 percent")
        values["max_stake_pct"] = stake_pct / 100.0
    return values


def update_limits(
    *,
    config_path: Path | None = None,
    daily_pct: float | None = None,
    drawdown_pct: float | None = None,
    stake_pct: float | None = None,
    confirm: bool = False,
) -> dict[str, Any]:
    """Change protection limits on file. Explicit confirmation is required."""
    if not confirm:
        return {"ok": False, "reason": "confirmation required: send confirm=true with the new values"}
    values = validate_limit_values(daily_pct, drawdown_pct, stake_pct)
    if not values:
        return {"ok": False, "reason": "no limit value was sent"}
    target = Path(config_path) if config_path is not None else PROTECTION_CONFIG
    current: dict[str, Any] = {}
    if target.exists():
        try:
            loaded = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                current = loaded
        except (OSError, ValueError) as exc:
            return {"ok": False, "reason": f"protection config unreadable: {exc.__class__.__name__}"}
    merged = {**current, **values}
    limits = load_limits(target)  # validate the file we are about to change
    patched = {**limits.as_dict(), **values}
    from .protection import ProtectionLimits

    candidate = ProtectionLimits(**patched)
    candidate.validate()
    atomic_write_json(  # noqa: F821 - imported at module level below
        target, merged
    )
    return {"ok": True, "limits": candidate.as_dict(), "path": str(target), "changed": values}


def exposure_series(db_path: Path | None = None) -> dict[str, Any]:
    """Exposure over time from the dry-run trades file: stake share of equity."""
    path = Path(db_path) if db_path is not None else TRADES_DB
    if not path.exists():
        return {"available": False, "reason": f"non disponibile: no dry-run trades file at {path}", "series": []}
    try:
        connection = sqlite3.connect(str(path))
        rows = connection.execute(
            "select open_date, close_date, stake_amount from trades order by open_date"
        ).fetchall()
        connection.close()
    except sqlite3.Error as exc:
        return {"available": False, "reason": f"non disponibile: trades file unreadable ({exc.__class__.__name__})", "series": []}
    if not rows:
        return {"available": True, "series": [], "note": "non disponibile: no trades in the file yet", "path": str(path)}
    # Equity per date comes from the closed-profit ledger; before the first
    # close the wallet alone is the measured equity.
    wallet = _paper_wallet()
    if wallet is None:
        return {"available": False, "reason": "non disponibile: dry wallet missing in configs/paper.json", "series": []}
    points: list[dict[str, Any]] = []
    stamps: list[str] = []
    for open_date, close_date, _stake in rows:
        for stamp in (open_date, close_date):
            if stamp and str(stamp) not in stamps:
                stamps.append(str(stamp))
    stamps.sort()
    for stamp in stamps:
        open_stake = 0.0
        for open_date, close_date, stake in rows:
            if str(open_date) <= stamp and (close_date is None or str(close_date) > stamp):
                open_stake += float(stake or 0.0)
        # closed profit up to this stamp
        closed = 0.0
        try:
            conn = sqlite3.connect(str(path))
            row = conn.execute(
                "select coalesce(sum(close_profit_abs), 0) from trades"
                " where close_date is not null and close_date <= ?",
                (stamp,),
            ).fetchone()
            conn.close()
            closed = float(row[0] or 0.0)
        except sqlite3.Error:
            closed = 0.0
        equity = wallet + closed
        points.append(
            {
                "ts": stamp,
                "exposure_pct": round(open_stake / equity * 100.0, 2) if equity > 0 else None,
                "open_stake": round(open_stake, 2),
                "equity": round(equity, 2),
            }
        )
    return {"available": True, "series": points, "path": str(path), "eur_note": EUR_NOTE}


def _lab_best_curve(lab: dict[str, Any]) -> list[Any]:
    best = lab.get("best_by_return")
    for row in lab.get("strategies") or []:
        if row.get("name") == best:
            return row.get("equity_curve") or []
    return []


def charts_payload() -> dict[str, Any]:
    history = equity_history.load_history("all")
    lab = strategies_lab()
    exposure = exposure_series()
    results = closed_trade_results()
    return {
        "available": history.get("available") or lab.get("available") or exposure.get("available"),
        "equity_history": history,
        "lab_best_curve": _lab_best_curve(lab),
        "lab_reference_curve": lab.get("reference_curve") or [],
        "exposure": exposure,
        "trade_results": results,
    }


def run_backtest_api(strategy: str = "buy_hold", slippage: str = "medium") -> dict[str, Any]:
    """Run a backtest on cached BTC daily candles (paper, no real money)."""
    path = ROOT / "user_data" / "data" / "coinbase" / "BTC_USD-1d.feather"
    if not path.exists():
        return {"available": False, "reason": "nessun dato cached per BTC 1d"}
    try:
        import pandas as pd
        df = pd.read_feather(path)
    except Exception as exc:
        return {"available": False, "reason": f"lettura dati fallita: {exc}"}
    candles = [{"open": float(r["open"]), "high": float(r["high"]),
                "low": float(r["low"]), "close": float(r["close"])}
               for _, r in df.iterrows()]

    def buy_hold(hist):
        return 1 if len(hist) == 1 else 0

    def sma_cross(hist):
        if len(hist) < 50:
            return 0
        a = sum(x["close"] for x in hist[-20:]) / 20
        b = sum(x["close"] for x in hist[-50:]) / 50
        return 1 if a > b else -1

    def momentum(hist):
        if len(hist) < 11:
            return 0
        if hist[-1]["close"] > hist[-11]["close"]:
            return 1
        if hist[-1]["close"] < hist[-11]["close"]:
            return -1
        return 0

    strats = {"buy_hold": buy_hold, "sma_cross": sma_cross, "momentum": momentum}
    fn = strats.get(strategy, buy_hold)
    try:
        cfg = BacktestConfig(fee_rate=0.001, slippage_level=slippage)
    except Exception:
        cfg = BacktestConfig(fee_rate=0.001, slippage_level="medium")
    result = run_backtest(candles, fn, cfg)
    out = result_to_dict(result)
    out["available"] = True
    out["strategy"] = strategy
    out["instrument"] = "BTC"
    out["timeframe"] = "1d"
    out["bars"] = len(candles)
    # downsample equity curve for the browser
    ec = result.equity_curve
    step = max(1, len(ec) // 60)
    out["equity_curve"] = ec[::step]
    return out


def _csv_cell(value: Any) -> Any:
    """CSV-safe cell: non-finite numbers are declared empty, never 'nan'."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "si" if value else "no"
    if isinstance(value, float):
        return value if math.isfinite(value) else ""
    return value


def decisions_csv(db_path: Path | None = None, limit: int = 1000) -> str:
    import csv
    import io

    if not isinstance(limit, int) or limit < 1:
        limit = 1000
    payload = decision_records(db_path=db_path, limit=limit)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["ts", "pair", "strategy", "signal", "price", "reason", "outcome", "outcome_pct", "blocked_by_risk", "risk_block"])
    for row in payload.get("records") or []:
        if not isinstance(row, dict):
            continue
        writer.writerow(
            [
                row.get("ts") or "",
                row.get("pair") or "",
                row.get("strategy") or "",
                row.get("signal") or "",
                _csv_cell(row.get("price")),
                row.get("reason") or "",
                row.get("outcome") or "",
                _csv_cell(row.get("outcome_pct")),
                _csv_cell(bool(row.get("blocked_by_risk"))),
                (row.get("risk_block") or {}).get("reason", "")
                if isinstance(row.get("risk_block"), dict) else "",
            ]
        )
    return buffer.getvalue()


def equity_csv(window: str = "all") -> str:
    import csv
    import io

    payload = equity_history.load_history(window)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["ts", "equity", "drawdown_pct"])
    for row in payload.get("series") or []:
        if not isinstance(row, dict):
            continue
        writer.writerow(
            [row.get("ts") or "", _csv_cell(row.get("equity")), _csv_cell(row.get("drawdown_pct"))]
        )
    return buffer.getvalue()


def process_health() -> dict[str, Any]:
    """Is the dry-run paper process alive? Age of the newest decision."""
    status = session.status()
    running = bool(status.get("running"))
    last = None
    payload = registry(limit=1)
    decisions = payload.get("decisions") or []
    if decisions:
        last = decisions[0].get("ts")
    age_s = None
    parsed = _parse_dt(last)
    if parsed is not None:
        age_s = round((datetime.now(UTC) - parsed).total_seconds(), 1)
    stale = (not running) or (age_s is not None and age_s > 600)
    return {
        "running": running,
        "pid": status.get("pid"),
        "paused": status.get("paused"),
        "last_decision_ts": last,
        "last_decision_age_s": age_s,
        "stale": stale,
        "message": (
            "processo paper non in esecuzione o nessuna decisione recente: valori vecchi, non live"
            if stale
            else "processo paper in esecuzione e decisioni recenti"
        ),
        "checked_at": now_iso(),
    }



def strategies_lab(path: Path | None = None) -> dict[str, Any]:
    """The strategy lab table, read from the file the lab command wrote.

    The page never computes or types a number: it reads
    ``reports/strategy_lab.json``. When the file is missing the card says
    so, with the command that produces it.
    """
    target = Path(path) if path is not None else LAB_PATH
    if not target.exists():
        return {
            "available": False,
            "reason": "non disponibile: run nottra-quant strategies first",
            "path": str(target),
            "strategies": [],
        }
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {
            "available": False,
            "reason": f"non disponibile: strategy_lab.json unreadable ({exc.__class__.__name__})",
            "path": str(target),
            "strategies": [],
        }
    results = payload.get("strategies") or {}
    rows: list[dict[str, Any]] = []
    for name, data in results.items():
        metrics = (data or {}).get("metrics") or {}
        rows.append(
            {
                "name": name,
                "label": (data or {}).get("label") or name,
                "trades": metrics.get("trades"),
                "total_return_pct": metrics.get("total_return_pct"),
                "expectancy_abs": metrics.get("expectancy_abs"),
                "profit_factor": metrics.get("profit_factor"),
                "max_drawdown_pct": metrics.get("max_drawdown_pct"),
                "win_rate": metrics.get("win_rate"),
                "avg_hours": metrics.get("avg_trade_duration_hours"),
                "equity_curve": (data or {}).get("equity_curve") or [],
            }
        )
    best_name: str | None = None
    best_value: float | None = None
    for row in rows:
        if row["name"] == "BuyHoldRef":
            continue
        value = row["total_return_pct"]
        if value is None:
            continue
        if best_value is None or float(value) > best_value:
            best_name, best_value = row["name"], float(value)
    return {
        "available": True,
        "generated_at": payload.get("generated_at"),
        "fee_rate_per_side": payload.get("fee_rate_per_side"),
        "best_by_return": best_name,
        "strategies": rows,
        "reference_curve": (
            (results.get("BuyHoldRef") or {}).get("equity_curve") or []
        ),
        "path": str(target),
    }


def market_regime(pair: str = "BTC/USDT", data_dir: Path | None = None) -> dict[str, Any]:
    base = Path(data_dir) if data_dir is not None else DATA_DIR
    path = base / f"{pair.replace('/', '_')}-{TIMEFRAME}.feather"
    if not path.exists():
        return unavailable(f"no cached candles at {path.name}")
    from .regime import RegimeLimits, current_regime, regime_indicators, unstable_mask

    limits = RegimeLimits()
    dataframe = load_cached_ohlcv(path).tail(400)
    if len(dataframe) < 50:
        return unavailable("not enough candles for ATR and ADX")
    try:
        frame = regime_indicators(dataframe)
        blocked = unstable_mask(dataframe, limits)
    except Exception as exc:  # noqa: BLE001 - declare it, do not 500
        return unavailable(f"regime indicators unavailable: {exc.__class__.__name__}: {exc}")
    row = frame.iloc[-1]
    current = current_regime(dataframe, limits, timeframe=TIMEFRAME)
    return {
        "available": True,
        "pair": pair,
        "candle": str(row["date"]),
        "atr_pct": round(float(row["atr_pct"]), 4),
        "range_pct": round(float(row["range_pct"]), 4),
        "adx": round(float(row["adx"]), 2),
        "label": "instabile" if bool(blocked.iloc[-1]) else "calmo",
        "regime": current.get("regime"),
        "reason": current.get("reason"),
        "ma50_pct": current.get("ma50_pct"),
        "ma200_pct": current.get("ma200_pct"),
        "volume_ratio": current.get("volume_ratio"),
        "updated_at": now_iso(),
        "limits": limits.as_dict(),
        "filter_strategies": load_lab_config().get("regime_filter_strategies"),
        "filter_note": load_lab_config().get("regime_filter_note"),
        "source": path.name,
    }


def market_events() -> dict[str, Any]:
    """Historical events measured now on the daily candles. No network."""
    payload = measure_all()
    rows = []
    for row in payload["events"]:
        rows.append({**row, "extreme": is_extreme(row)})
    return {
        "available": bool(payload.get("candles")),
        "events": rows,
        "extreme_rule": payload.get("extreme_rule"),
        "pair": payload.get("pair"),
        "timeframe": payload.get("timeframe"),
        "first_candle": payload.get("first_candle"),
        "last_candle": payload.get("last_candle"),
        "generated_at": payload.get("generated_at"),
        "updated_at": payload.get("generated_at"),
    }


def market_sentiment() -> dict[str, Any]:
    """Declared sentiment score with its sources and fetch times."""
    return current_sentiment()


def _paper_wallet() -> float | None:
    if not PAPER_CONFIG.exists():
        return None
    try:
        payload = json.loads(PAPER_CONFIG.read_text(encoding="utf-8"))
        return float(payload.get("dry_run_wallet"))
    except (OSError, ValueError, TypeError):
        return None


def equity_from_trades(db_path: Path | None = None) -> float | None:
    """Dry wallet plus the profit of the closed trades. No exchange call."""
    wallet = _paper_wallet()
    path = Path(db_path) if db_path is not None else TRADES_DB
    if wallet is None or not path.exists():
        return wallet
    connection = sqlite3.connect(path)
    try:
        row = connection.execute(
            "select coalesce(sum(close_profit_abs), 0) from trades where close_date is not null"
        ).fetchone()
    except sqlite3.Error:
        return wallet
    finally:
        connection.close()
    return round(wallet + float(row[0] or 0.0), 4)


def risk_state(
    config: Path | None = None,
    state_path: Path | None = None,
    out_path: Path | None = None,
    write: bool = True,
) -> dict[str, Any]:
    """Merge the guard state, the paper wallet and the configured limits."""
    limits = load_limits(Path(config) if config is not None else PROTECTION_CONFIG)
    state_file = Path(state_path) if state_path is not None else PROTECTION_STATE
    raw: dict[str, Any] = {}
    if state_file.exists():
        try:
            raw = json.loads(state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = {}
    state_day = raw.get("day") or None
    stale = False
    if state_day:
        try:
            stale = (datetime.now(UTC).date() - date.fromisoformat(state_day)).days > 2
        except ValueError:
            stale = True
    equity = equity_from_trades()
    if equity is None and raw.get("last_equity"):
        equity = float(raw["last_equity"])
    peak = max(float(raw.get("peak_equity") or 0.0), float(equity or 0.0)) or None
    day_start = float(raw.get("day_start_equity") or 0.0)
    drawdown = None
    if equity is not None and peak:
        drawdown = round(max(0.0, 1.0 - equity / peak) * 100.0, 4)
    daily = None
    if equity is not None and day_start > 0:
        daily = round(max(0.0, 1.0 - equity / day_start) * 100.0, 4)
    payload = {
        "available": equity is not None,
        "equity": equity,
        "peak_equity": peak,
        "drawdown_pct": drawdown,
        "drawdown_limit_pct": round(limits.max_drawdown_pct * 100.0, 2),
        "daily_loss_pct": daily,
        "daily_limit_pct": round(limits.max_daily_loss_pct * 100.0, 2),
        "halted": bool(raw.get("halted", False)),
        "halt_reason": raw.get("halt_reason") or None,
        "day": raw.get("day") or None,
        "state_day": state_day,
        "state_stale": stale,
        "paused": session.is_paused(),
        "session": session.status(),
        "limits": limits.as_dict(),
        "updated_at": now_iso(),
        "sources": {
            "protection_state": str(state_file),
            "trades_db": str(TRADES_DB),
            "equity": "dry wallet plus closed profit",
        },
    }
    if equity is not None:
        # One measured point per cycle. The chart reads only these rows.
        equity_history.record_point(equity, peak, drawdown)
    if write:
        target = Path(out_path) if out_path is not None else RISK_STATE
        atomic_write_json(target, payload)
    return payload


def write_risk_state(guard: ProtectionGuard | None = None) -> dict[str, Any]:
    """Refresh the risk snapshot in the paper folder. Called by the risk command and the page."""
    state_path = None
    if guard is not None and guard.state_path is not None:
        state_path = guard.state_path
        guard.save()
    return risk_state(state_path=state_path)


def registry(db_path: Path | None = None, limit: int = 8) -> dict[str, Any]:
    path = Path(db_path) if db_path is not None else DECISIONS_DB
    if not path.exists():
        return {
            "available": False,
            "reason": "no decision log yet",
            "protection_events": [],
            "decisions": [],
            "db": str(path),
        }
    try:
        connection = sqlite3.connect(str(path))
    except sqlite3.Error as exc:
        return {
            "available": False,
            "reason": "Registro decisioni non disponibile: " + str(exc),
            "explain": corrupt_message(str(path), str(exc)),
            "protection_events": [],
            "decisions": [],
            "db": str(path),
        }
    connection.row_factory = sqlite3.Row
    events: list[dict[str, Any]] = []
    decisions: list[dict[str, Any]] = []
    try:
        events = [
            dict(row)
            for row in connection.execute(
                "select ts, pair, limit_name, reason from protection_events "
                "order by id desc limit ?",
                (limit,),
            )
        ]
    except sqlite3.Error:
        events = []
    try:
        decisions = [
            dict(row)
            for row in connection.execute(
                "select ts, pair, signal, price, reason, outcome, outcome_pct "
                "from decisions order by ts desc limit ?",
                (limit,),
            )
        ]
    except sqlite3.Error:
        decisions = []
    finally:
        import contextlib
        with contextlib.suppress(sqlite3.Error):
            connection.close()
    if not events and not decisions:
        # could be corrupt; check integrity
        health = check_sqlite(path)
        if not health["ok"]:
            return {
                "available": False,
                "reason": "Registro decisioni non disponibile: " + health["reason"],
                "explain": corrupt_message(str(path), health["reason"]),
                "protection_events": [],
                "decisions": [],
                "db": str(path),
            }
    return {
        "available": True,
        "db": str(path),
        "protection_events": events,
        "decisions": decisions,
    }


def get_supervisor() -> Supervisor:
    global _supervisor
    with _supervisor_lock:
        if _supervisor is None:
            _supervisor = Supervisor()
        return _supervisor


def _to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def run_action(action: str) -> dict[str, Any]:
    """Run the real command, exactly as a person would type it."""
    if action not in ACTIONS:
        return {"code": 2, "output": f"unknown action: {action}", "action": action}
    import subprocess

    cli_action = {"start": "start", "resume": "resume", "emergency-stop": "stop"}.get(action, action)
    # Avvia/Riprendi/Stop di emergenza (A5) act on the paper session files
    # and the dry-run process directly; verified by a real state change.
    if action in ("start", "resume"):
        message = session.set_paused(False, f"{action} from dashboard")
        note = session.start(mode_state=mode_mod.mode_state()) if action == "start" else "resumed (no new process)"
        return {"code": 0, "output": f"{message}; {note}", "action": action,
                "state": session.status()}
    if action == "emergency-stop":
        message = session.set_paused(True, "emergenza: stop richiesto dalla dashboard")
        note = session.stop()
        return {"code": 0, "output": f"{message}; {note}", "action": action,
                "state": session.status()}
    command = [sys.executable, "-m", "nottra_quant.cli", cli_action]
    completed = subprocess.run(  # noqa: S603 - fixed command, no shell
        command,
        cwd=ROOT,
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        timeout=120,
        check=False,
    )
    output = (completed.stdout + completed.stderr).strip()
    return {"code": completed.returncode, "output": output, "action": action}


def status_page(price: float | None = None, feed: Any = None) -> dict[str, Any]:
    """Block 12 A1: the Stato page payload. Every number carries its read time."""
    risk = risk_state()
    history = equity_history.load_history("all")
    series = history.get("series") or []
    read_at = now_iso()

    def variation(days: int) -> dict[str, Any]:
        target = None
        for row in reversed(series):
            stamp = _parse_dt(row.get("ts"))
            if stamp is None:
                continue
            age = (datetime.now(UTC) - stamp).days
            if age >= days:
                target = row
                break
        if target is None or risk.get("equity") is None or not target.get("equity"):
            return {"value_pct": None, "base_ts": None,
                    "note": "non misurato: storico insufficiente"}
        base = float(target["equity"])
        return {"value_pct": round((float(risk["equity"]) / base - 1.0) * 100.0, 4),
                "base_ts": target.get("ts"), "base_equity": base}

    positions_payload = open_positions(price=price)
    positions: list[dict[str, Any]] = []
    from .risk import RiskLimits, stop_price, take_profit_price

    risk_limits = RiskLimits()
    for pos in positions_payload.get("positions") or []:
        entry = pos.get("entry_price")
        dist_stop = dist_target = None
        if entry and price:
            direction = -1.0 if pos.get("direction") == "short" else 1.0
            stop = stop_price(float(entry), risk_limits) if direction > 0 else float(entry) * (1.0 + risk_limits.stoploss_pct)
            target = take_profit_price(float(entry), risk_limits) if direction > 0 else float(entry) * (1.0 - risk_limits.takeprofit_pct)
            dist_stop = round((float(price) / stop - 1.0) * 100.0 * direction, 4) if stop else None
            dist_target = round((target / float(price) - 1.0) * 100.0 * direction, 4) if target and price else None
        positions.append({**pos, "distance_stop_pct": dist_stop,
                          "distance_target_pct": dist_target,
                          "read_at": read_at})
    price_payload: dict[str, Any] = {}
    if feed is not None:
        price_payload = feed.price_payload()
    return {
        "available": risk.get("available", False),
        "read_at": read_at,
        "equity": risk.get("equity"),
        "equity_read_at": risk.get("updated_at"),
        "variation_today": variation(0),
        "variation_week": variation(7),
        "variation_month": variation(30),
        "positions": positions,
        "positions_available": positions_payload.get("available", False),
        "positions_reason": positions_payload.get("reason"),
        "price": price_payload,
        "mode": mode_mod.mode_state().to_dict(),
        "history_points": history.get("points", 0),
        "source": "wallet paper + profitti chiusi (trades.sqlite) e stato protezioni",
    }


def activity_log(limit: int = 50) -> dict[str, Any]:
    """Block 12 A6: last 50 entries in plain Italian, with the decision score."""
    records = decision_records(limit=limit)
    items: list[dict[str, Any]] = []
    for row in records.get("records") or []:
        reason_it = italian_reason(row)
        items.append({**row, "reason_it": reason_it})
    return {"available": records.get("available", False),
            "reason": records.get("reason"),
            "count": len(items), "records": items, "read_at": now_iso()}


def italian_reason(row: dict[str, Any]) -> str:
    """Plain-Italian motive from the structured row; never invents a cause."""
    signal = str(row.get("signal") or "")
    reason = str(row.get("reason") or "")
    block = row.get("risk_block") if isinstance(row.get("risk_block"), dict) else None
    if block and block.get("reason"):
        return f"bloccato dalla protezione: {block['reason']}"
    low = reason.lower()
    if "stop" in low and signal in ("exit", "close"):
        return "venduto perché stop colpito"
    if "take" in low or "target" in low:
        return "venduto perché target raggiunto"
    if signal == "exit":
        return f"venduto: {reason}" if reason else "venduto (motivo non scritto nel registro)"
    if signal == "enter":
        return f"comprato perché: {reason}" if reason else "comprato (motivo non scritto nel registro)"
    if signal == "hold":
        return f"tenuto senza nuove operazioni: {reason}" if reason else "nessuna operazione"
    return reason or "non misurato: motivo non scritto nel registro"


def set_protection_switch(name: str, on: bool) -> dict[str, Any]:
    """A5: one real switch per protection, persisted in the guard state."""
    if name not in PROTECTION_SWITCHES:
        return {"ok": False, "reason": f"unknown protection: {name}"}
    guard = ProtectionGuard(load_limits(PROTECTION_CONFIG), PROTECTION_STATE)
    guard.set_limit_enabled(name, on)
    return {"ok": True, "name": name, "on": on,
            "disabled": list(guard.state.disabled_limits or []),
            "state": session.status(), "read_at": now_iso()}


def antiloss_payload(
    config_path: Path | None = None,
    state_path: Path | None = None,
    report_path: Path | None = None,
) -> dict[str, Any]:
    """Block 48: six rules, current values, switches, live regime and before/after."""
    try:
        cfg = antiloss.load_config(config_path if config_path is not None else ANTILOSS_CONFIG)
    except (OSError, ValueError) as exc:
        return {"available": False, "reason": f"config antiloss illeggibile: {exc.__class__.__name__}"}
    state = antiloss.load_state(state_path if state_path is not None else ANTILOSS_STATE)
    payload = antiloss.status_payload(cfg, state)
    if report_path is not None:
        report_file = Path(report_path)
    elif ANTILOSS_REPORT.exists():
        report_file = ANTILOSS_REPORT
    elif ANTILOSS_REPORT_FALLBACK.exists():
        report_file = ANTILOSS_REPORT_FALLBACK
    else:
        report_file = ANTILOSS_REPORT_FALLBACK_2
    report: dict[str, Any] = {}
    if report_file.exists():
        try:
            loaded = json.loads(report_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                report = loaded
        except (OSError, ValueError):
            report = {}
    is_block50 = report.get("block") == 50
    is_block49 = report.get("block") == 49 and isinstance(report.get("chosen"), dict)
    chosen = report.get("chosen") if (is_block49 or is_block50) else None
    if not payload["state"].get("last_decision") and report.get("latest_block"):
        block = report["latest_block"]
        payload["state"]["last_decision"] = {
            "ts": block.get("ts"), "allowed": block.get("allowed"),
            "blocked_by": block.get("blocked_by"), "rule_label": block.get("rule_label"),
            "reason": block.get("reason"), "entry": block.get("entry"),
        }
    payload["regime"] = antiloss.current_regime_now(cfg)
    if is_block50:
        payload["report"] = {
            "block": 50,
            "generated_at": report.get("generated_at"),
            "measured": report.get("measured", False),
            "default_horizon": report.get("default_horizon"),
            "default_horizon_reason": report.get("default_horizon_reason"),
            "exit_config_reason": report.get("exit_config_reason") or (chosen or {}).get("reason"),
            "chosen": chosen,
            "selection": report.get("selection"),
            "grid": report.get("grid"),
            "split": report.get("split"),
            "source": report.get("source"),
            "fees": report.get("fees"),
            "final_table": report.get("final_table"),
            "markets": report.get("markets"),
            "non_measured": report.get("non_measured"),
            "portfolio": report.get("portfolio"),
            "before_after": report.get("before_after"),
            "before": (report.get("before_after") or {}).get("before"),
            "after": (report.get("before_after") or {}).get("after"),
            "worst_losing_streak": report.get("worst_losing_streak"),
            "survival": report.get("survival"),
            "exits": report.get("exits"),
            "rules": report.get("rules"),
            "chosen_market_label": report.get("chosen_market_label"),
            "report_path": str(report_file),
        }
    else:
        payload["report"] = {
            "generated_at": report.get("generated_at"),
            "before": (chosen or {}).get("before") if is_block49 else report.get("before"),
            "after": (chosen or {}).get("after") if is_block49 else report.get("after"),
            "survival": report.get("survival"),
            "sources": report.get("sources"),
            "cost": report.get("cost") or ({
                "total_cost_pct": ((chosen or {}).get("total_cost_pct")),
                "threshold_pct": ((chosen or {}).get("threshold_pct")),
                "multiple": 3.0,
            } if is_block49 else None),
            "fees": report.get("fees"),
            "horizons": report.get("final_table"),
            "non_measured": report.get("non_measured"),
            "max_cost": report.get("max_cost"),
            "chosen": chosen,
            "default_horizon": report.get("default_horizon"),
            "default_horizon_reason": report.get("default_horizon_reason"),
            "chosen_market_label": report.get("chosen_market_label"),
            "measured": report.get("measured", False),
            "report_path": str(report_file),
        }
    payload["source"] = str(ANTILOSS_CONFIG)
    return payload


def set_antiloss_switch(name: str, on: bool, config_path: Path | None = None) -> dict[str, Any]:
    """One real switch per anti-loss rule, persisted in configs/antiloss.json."""
    if name not in antiloss.ALL_RULES:
        return {"ok": False, "reason": f"unknown antiloss rule: {name}"}
    try:
        cfg = antiloss.set_rule_enabled(
            name, bool(on), config_path if config_path is not None else ANTILOSS_CONFIG
        )
    except (OSError, ValueError) as exc:
        return {"ok": False, "reason": f"antiloss switch failed: {exc.__class__.__name__}: {exc}"}
    return {
        "ok": True, "name": name, "on": bool(on),
        "enabled": cfg.rule_enabled(name), "read_at": now_iso(),
    }


def live_ticks(feed: Any, limit: int = 120) -> dict[str, Any]:
    """A3/A4: recent measured ticks for the real-time price curve."""
    if feed is None:
        return {"available": False, "reason": "non disponibile: feed non avviato su questo server",
                "ticks": [], "read_at": now_iso()}
    status = feed.status()
    ticks = list(getattr(feed, "tick_log", []) or [])[-limit:]
    payload = feed.price_payload()
    stale_note = None
    if not status.get("available"):
        stale_note = ("dati in ritardo, fonte REST" if payload.get("available")
                      else "ultimo tick alle " + str(status.get("received_at") or "non disponibile"))
    return {"available": bool(ticks), "ticks": ticks, "status": status,
            "price": payload, "stale_note": stale_note, "read_at": now_iso()}


PAGE = """<!doctype html>
<html lang="it">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>nottra-quant — dashboard locale</title>
<meta name="description" content="Dashboard locale di nottra-quant: prezzo BTC, patrimonio paper, segnali, operazioni simulate e avvisi. Solo 127.0.0.1, solo paper trading.">
<link rel="icon" href="/favicon.ico" sizes="any">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<style>
/*CSS34*/
</style>
</head>
<body class="dash">
<a href="#contenuto">Salta al contenuto</a>
<header>
  <h1>nottra-quant — dashboard locale</h1>
  <p class="banner">Questo sistema non prevede il futuro. Tutto il trading e' simulato.</p>
  <p id="mode-banner" class="mode-paper">modalita: caricamento...</p>
  <p class="muted">Solo 127.0.0.1 - nessuna chiave - nessun servizio a pagamento - nessun dato personale - i comandi richiedono il token locale</p>
  <p class="muted">ultimo aggiornamento: <span id="updated-at">...</span></p>
<nav class="topnav" aria-label="sezioni">
  <a href="#stato-adesso">1. Stato adesso</a>
  <a href="#antiloss">Motore anti-perdita (Block 48)</a>
  <a href="#scanner">Scanner (Block 51)</a>
  <a href="#robustezza">Robustezza (Block 52)</a>
  <a href="#comandi">Comandi (Block 45)</a>
  <a href="#fonti-dati">2. Fonti dati</a>
  <a href="#decisioni-evidenza">3. Decisioni e posizioni</a>
  <a href="#laboratorio">4. Laboratorio strategie</a>
  <a href="#avvisi-work">5. Avvisi</a>
  <a href="#collegamento-exchange">6. Collegamento exchange</a>
  <a href="#aiuto">7. Aiuto</a>
  <a href="#grafico">Grafico (Block 36)</a>
  <a href="/grafico_intraday">Grafico intraday (Block 56)</a>
  <a href="/indicazioni">Catalogo indicatori (Block 57)</a>
  <a href="/footprint">Footprint e volume profile (Block 58)</a>
  <a href="#costi-tasse">8. Costi e tasse</a>
  <a href="#trasparenza">9. Trasparenza</a>
</nav>

</header>
<main id="contenuto">
<section id="stato-adesso">
    <h2>Stato adesso</h2>
    <p class="lead">Qui vedi subito se il sistema &egrave; in simulazione (paper) o con soldi veri (live), quanto vale il patrimonio e quanto hai perso oggi. I numeri grandi sono quelli che contano.</p>
    <div id="stato-cards" class="cards"></div>
    <div id="stato">...</div>
    <div style="margin-top:10px">
      <button onclick="act('start')">Avvia</button>
      <button onclick="act('pause')">Pausa</button>
      <button onclick="act('resume')">Riprendi</button>
      <button onclick="act('emergency-stop')" class="danger">Stop di emergenza</button>
    </div>
    <div id="protection-switches" class="muted"></div>
  </section>
<section id="antiloss">
    <h2>Motore anti-perdita (Block 48-50)</h2>
    <p class="lead">Sei regole misurate sui dati reali, fee ufficiali per mercato, quattro uscite con interruttore (stop mobile ATR, prendita parziale, tempo massimo, stop a pari), dati 1h su cinque mercati divisi 70/30 e confronto portafoglio contro singolo mercato. Ogni ingresso rifiutato dice quale regola lo ha fermato. Lo stop di portafoglio riparte solo con un comando esplicito (<code>nottra-quant risk-resume</code>) o dopo la finestra scelta.</p>
    <div id="antiloss-host" role="status" aria-live="polite">caricamento regole anti-perdita...</div>
    <div style="margin-top:8px"><button onclick="act('risk-resume')">Riprendi stop (comando esplicito risk-resume)</button></div>
  </section>
<section id="comandi">
    <h2>Comandi (Block 45)</h2>
    <p class="lead">Ogni pulsante esegue il comando vero, come se lo scrivessi nel terminale. Un comando per volta: mentre uno gira, gli altri sono spenti. Solo paper trading, nessun ordine vero, nessuna chiave nel browser.</p>
    <div id="cmd-busy" class="muted"></div>
    <div id="comandi-buttons" class="cmd-grid"></div>
    <div id="cmd-start-error" class="errmsg"></div>
    <div id="cmd-sync" class="muted">ritardo schermo: non misurato (serve un comando finito mentre la pagina guarda)</div>
    <div id="comandi-panel" class="cmd-panel muted">nessun comando lanciato in questa installazione</div>
    <h3 style="font-size:15px;margin:14px 0 6px">Registro delle azioni</h3>
    <div class="cmd-filters">
      <label>comando<select id="cmd-filter-command" onchange="loadCommands()"><option value="">tutti</option></select></label>
      <label>esito<select id="cmd-filter-outcome" onchange="loadCommands()"><option value="">tutti</option><option value="finito">finito</option><option value="fallito">fallito</option><option value="interrotto">interrotto</option></select></label>
      <label><span>&nbsp;</span><button onclick="loadCommands()">Aggiorna</button></label>
      <label><span>&nbsp;</span><span id="cmd-sse" class="muted">eventi del server: collegamento...</span></label>
    </div>
    <div id="cmd-audit" class="cmd-audit">...</div>
    <div class="muted">Registro su file: <code>paper/commands/audit.jsonl</code> (righe una per comando, con chi e quando). Resta dopo il riavvio. Stato del comando in <code>paper/commands/state.json</code>.</div>
  </section>
<section>
    <h2>Curva del patrimonio e del prezzo in tempo reale</h2>
    <canvas id="stato-chart" width="640" height="180"></canvas>
    <div id="stato-chart-meta" class="muted"></div>
  </section>
<section>
    <h2>Registro attività (ultime 50)</h2>
    <div id="activity">...</div>
  </section>
<section id="fonti-dati">
    <h2>Fonti dati (Block 27)</h2>
    <p class="lead">Lo stato di ogni fonte prezzi: verde se risponde, rossa se &egrave; gi&ugrave; o manca la chiave. La riga dice anche quale fonte &egrave; in uso adesso.</p>
    <div class="muted">Ordine: Twelve Data (se c'&egrave; la chiave), Finnhub (se c'&egrave; la chiave), Yahoo (sempre), CoinGecko per le crypto. Chiavi solo in <code>configs/data_keys.local.json</code> (mai nel repo). Se una fonte cade, il sistema passa alla successiva e scrive quale ha risposto.</div>
    <div id="data-sources">...</div>
  </section>
  <section id="decisioni-evidenza">
    <h2>Decisioni e posizioni</h2>
    <p class="lead">Qui vedi cosa il sistema ha deciso, cosa ha proposto e le operazioni aperte. Ogni decisione &egrave; scritta con il motivo.</p>

<section class="grp-decisioni">
    <h2>Posizioni aperte</h2>
    <p class="lead">Le operazioni aperte adesso, con entrata, prezzo ora e distanza da stop e obiettivo.</p>
    <div id="positions">...</div>
  </section>
<section class="grp-decisioni" id="agente-sec">
    <h2>Agente — proposte con spiegazione (Block 32)</h2>
    <p class="lead">L'agente legge lo scanner e le notizie gratuite, poi propone. Nessuna proposta si esegue da sola: serve il tuo clic su Approva. Tocca una riga per il dettaglio con numeri e fonti.</p>
    <div class="agent-wrap"><div id="agent">...</div></div>
    <div id="agent-detail"></div>
  </section>
<section class="grp-decisioni">
    <h2>Registro decisioni</h2>
    <p class="lead">Il registro di ogni decisione passata: strategia, esito e motivo.</p>
    <label>strategia <select id="decision-strategy"><option value="">tutte</option></select></label>
    <label>esito <select id="decision-outcome"><option value="">tutti</option><option value="win">vincente</option><option value="loss">perdente</option><option value="blocked">bloccata dal rischio</option></select></label>
    <button onclick="loadDecisionLog()">Filtra</button>
    <div id="decision-log">...</div>
    <div><a href="/api/export/decisions.csv">Scarica decisioni CSV</a> - <a href="/api/export/equity.csv">Scarica patrimonio CSV</a></div>
    <p class="muted">Il primo file ha una riga per decisione registrata (ora, coppia, strategia, segnale, prezzo, motivo, esito, blocco di rischio). Il secondo ha una riga per punto di patrimonio (ora, patrimonio, drawdown). Se il registro manca o e' vuoto, il file contiene solo l'intestazione e nessun numero inventato.</p>
  </section>
<section class="grp-decisioni">
    <h2>Ultime decisioni</h2>
    <p class="lead">Le ultime decisioni del sistema, in ordine di tempo.</p>
    <div id="decisions" class="muted">...</div>
  </section>
<section class="grp-decisioni">
    <h2>Laboratorio strategie (paper)</h2>
    <p class="lead">Backtest su candele reali cached (BTC, 1d). Nessun soldo vero.</p>
    <label>strategia <select id="lab-strategy"><option value="buy_hold">buy &amp; hold</option><option value="sma_cross">sma cross 20/50</option><option value="momentum">momentum 10</option></select></label>
    <label>slippage <select id="lab-slippage"><option value="low">basso</option><option value="medium">medio</option><option value="high">alto</option></select></label>
    <button onclick="runLab()">Esegui backtest</button>
    <div id="lab-result" class="muted">...</div>
  </section>
<section class="grp-decisioni">
    <h2>Grafici: esposizione e risultati delle operazioni</h2>
    <p class="lead">Grafici di esposizione e risultati delle operazioni chiuse.</p>
    <canvas id="exposure-chart" width="640" height="180"></canvas>
    <div id="exposure-meta" class="muted"></div>
    <canvas id="results-chart" width="640" height="180"></canvas>
    <div id="results-meta" class="muted"></div>
  </section>
<section class="grp-decisioni">
    <h2>Storico patrimonio</h2>
    <p class="lead">L'andamento del patrimonio nel tempo, con il massimo calo (drawdown).</p>
    <div>
      <button onclick="setWindow('24h')">24 ore</button>
      <button onclick="setWindow('7d')">7 giorni</button>
      <button onclick="setWindow('all')">tutto</button>
    </div>
    <p class="muted">Ogni punto e' il patrimonio paper misurato in un ciclo. Verde = patrimonio, rosso = calo dal massimo (drawdown). La finestra scelta vale per il grafico e per il file CSV: 24 ore, 7 giorni o tutto lo storico.</p>
    <canvas id="chart" width="640" height="180"></canvas>
    <div id="history-meta" class="muted"></div>
  </section>
<section class="grp-decisioni">
    <h2>Regime di mercato</h2>
    <p class="lead">Il regime di mercato letto dai dati: tendenza o laterale.</p>
    <div id="regime">...</div>
  </section>
<section class="grp-decisioni">
    <h2>Tendenze (dalle candele scaricate)</h2>
    <p class="lead">Le tendenze ricavate dalle candele scaricate.</p>
    <div id="trends">...</div>
  </section>
<section class="grp-decisioni">
    <h2>Contesto intorno al mercato</h2>
    <p class="lead">Il contesto intorno al mercato: notizie e indicatori pubblici.</p>
    <div id="context">...</div>
    <div id="context-note" class="muted"></div>
  </section>
<section class="grp-decisioni">
    <h2>Strategie (laboratorio strategie)</h2>
    <p class="lead">Le strategie del laboratorio con i loro numeri misurati.</p>
    <div id="strategies">...</div>
    <canvas id="lab-chart" width="640" height="180"></canvas>
    <div id="lab-meta" class="muted"></div>
  </section>
<section class="grp-decisioni">
    <h2>Prezzo in tempo reale (websocket)</h2>
    <p class="lead">Il prezzo in tempo reale dal feed pubblico, con l'ora dell'ultimo tick.</p>
    <div id="live-feed">...</div>
  </section>
<section class="grp-decisioni">
    <h2>Prezzo</h2>
    <p class="lead">Il prezzo corrente letto dalle fonti pubbliche.</p>
    <div id="price" class="big">...</div>
    <div id="price-meta" class="muted"></div>
  </section>
<section class="grp-decisioni">
    <h2>Rischio</h2>
    <p class="lead">Rischio attuale: perdita giornaliera e calo massimo rispetto ai limiti.</p>
    <div id="risk">...</div>
    <div id="risk-bars"></div>
  </section>
<section class="grp-decisioni">
    <h2>Supervisore</h2>
    <p class="lead">Lo stato del supervisore che tiene in vita i processi locali.</p>
    <div id="supervisor">...</div>
  </section>
  </section>

<section id="laboratorio">
    <h2>Laboratorio strategie (Block 26)</h2>
    <p class="lead">Le strategie provate con lo stesso motore e gli stessi costi. La tabella &egrave; ordinata per Sharpe (qualit&agrave; del rendimento rispetto al rischio). Nessun rendimento &egrave; promesso.</p>
    <div class="muted">Catalogo provato con un solo motore (costi 0,15%/lato, ribilancio mensile). Fuori campione: 2023-05-07 \u2192 2026-12-12. Prova precedente: 2019-01-01 \u2192 2023-05-06. Cancello scritto prima dei risultati in <code>reports/block26-gate.md</code>: batte la risk parity attuale, resta positiva a costi 0,30%/lato, non crolla nella prova. Rigenera con <code>nottra-quant lab</code>. Paper trading: nessun rendimento &egrave; promesso.</div>
    <div id="lab26">...</div>
  </section>
<section id="confronto-motori">
    <h2>Confronto motori (Block 29)</h2>
    <p class="lead">Il nuovo portafoglio delle 9 strategie ammesse contro la risk parity attuale e contro lo S&amp;P 500 compra e tieni. Stesso motore, stessi costi, fuori campione. Se non batte la migliore, non si usa: il report lo dice.</p>
    <div id="engine29">...</div>
  </section>
<section id="scanner">
    <h2>Scanner (Block 51) — 29 mercati, motivi con numeri e punteggio</h2>
    <p class="lead">Mercati già seguiti più azioni e indici dalla fonte gratuita. Ogni riga mostra prezzo con orario, variazione, segnale con il motivo e i numeri veri, regola che l'ha generato, esito storico sugli ultimi 30/60/100 segnali e punteggio qualità 0-100 con cinque componenti cliccabili. Un segnale che non passa le regole anti-perdita compare come scartato con la regola che l'ha fermato. Nessun segnale è un consiglio.</p>
    <div class="scan51-top">
      <div class="scan51-status" id="scan51-updated">caricamento ultimo giro...</div>
      <div><button type="button" id="scan51-refresh">Aggiorna ora</button></div>
    </div>
    <div class="scan51-src-list" id="scan51-sources" aria-live="polite"></div>
    <div class="scan51-cards" id="scan51-cards"></div>
    <div class="scan51-toolbar" role="search" aria-label="Filtri scanner">
      <label>Cerca <input type="search" id="scan51-q" placeholder="simbolo, nome, regola..." autocomplete="off"></label>
      <label>Direzione <select id="scan51-direction"><option value="tutte">tutte</option><option value="rialzista">rialzista</option><option value="ribassista">ribassista</option><option value="nessun segnale">nessun segnale</option></select></label>
      <label>Ordina <select id="scan51-sort"><option value="score">punteggio</option><option value="change_pct">variazione</option><option value="price">prezzo</option><option value="name">nome</option><option value="signal">segnale</option></select></label>
      <label class="scan51-check"><input type="checkbox" id="scan51-valid"> Solo ingressi validi</label>
      <label class="scan51-check"><input type="checkbox" id="scan51-cost"> Solo mercati che passano il costo</label>
    </div>
    <details class="scan51-runs" id="scan51-diff-details" open><summary>Variazione rispetto al giro precedente (Block 54)</summary><div id="scan51-diff">...</div></details>
    <details class="scan51-runs" id="scan51-runs"><summary>Storico ultimi giri (file runtime)</summary><div id="scan51-runs-body">...</div></details>
    <div id="scanner-host" class="scan51-tablewrap" role="region" aria-live="polite" aria-label="Tabella scanner Block 51">...</div>
  </section>
<section id="robustezza">
    <h2>Robustezza (Block 52)</h2>
    <p class="lead">Walk-forward, costi, bootstrap, regimi, verdetto del motore. Solo numeri misurati.</p>
    <div id="robustezza-host">caricamento...</div>
  </section>
<section id="avvisi-work">
    <h2>Avvisi</h2>
    <p class="lead">Gli avvisi recenti del sistema: guasti, protezioni scattate, dati non disponibili. Se qualcosa &egrave; rosso, leggi qui cosa &egrave; successo.</p>
    <div id="avvisi">...</div>
  </section>
<section>
    <h2>Registro forward</h2>
    <p class="lead">La prova in avanti (forward): i punti scritti giorno per giorno senza guardare il futuro.</p>
    <div id="forward-status">...</div>
  </section>
<section>
    <h2>Rifiuti delle protezioni</h2>
    <p class="lead">Le operazioni fermate dalle protezioni, con il motivo.</p>
    <div id="events" class="muted">...</div>
  </section>
<section id="guardiani">
    <h2>Guardiani (Block 20-21, launcher Block 25)</h2>
    <p class="lead">I controlli automatici giornalieri e settimanali: se trovano un guasto, mandano un avviso.</p>
    <div class="muted">Tre task pianificati: <code>NottraQuant-ForwardDaily</code> (ogni giorno 08:05 locali, scrive il punto forward), <code>NottraQuant-WeeklySunday</code> (domenica 20:00 locali, report settimanale), <code>NottraQuant-GuardiansDaily</code> (ogni giorno 08:10 e 20:10 locali, esegue i sette controlli e manda l'avviso se trova un guasto). Controllo: <code>Get-ScheduledTaskInfo -TaskName &lt;nome&gt;</code> in PowerShell. Ogni task passa da <code>scripts/run_task.ps1</code>: log in <code>logs/tasks/forward.log</code>, <code>guardians.log</code>, <code>weekly.log</code> (inizio, fine, esito, ultime righe), timeout di 10 minuti con riga <code>TIMEOUT</code> e un nuovo tentativo. Blocco: ultima riga <code>START</code> senza <code>END</code> = in corso o fermato; <code>TIMEOUT</code> due volte = il comando si blocca; <code>FAIL ... exit=N</code> = errore del comando, righe <code>OUT</code> sopra.</div>
    <div id="guardians">...</div>
  </section>
<section id="salute">
    <h2>Salute sistema</h2>
    <p class="lead">Lo stato dei processi e degli strumenti di controllo di questo PC.</p>
    <div id="sys-health">...</div>
  </section>
<section>
    <h2>Salute del processo</h2>
    <p class="lead">Lo stato dei processi locali del sistema.</p>
    <div id="health">...</div>
  </section>
  <section id="collegamento-exchange">
    <h2>Collegamento exchange</h2>
    <p class="lead">In 3 passi colleghi il tuo exchange per leggere il saldo. Il sistema non invia mai ordini da questa pagina. Paper resta la modalit&agrave; di partenza.</p>
    <ol>
      <li>Passo 1 — scegli l'exchange dall'elenco.</li>
      <li>Passo 2 — incolla chiave e segreto (consigliati permessi di sola lettura, senza prelievo e senza trading).</li>
      <li>Passo 3 — premi &laquo;Prova collegamento&raquo;: leggiamo solo il saldo.</li>
    </ol>
    <form id="exchange-form" onsubmit="probeExchange(event)" autocomplete="off">
      <label class="field">1. Exchange
        <select id="exch-select"></select>
      </label>
      <label class="field">2a. Chiave API
        <input type="password" id="exch-key" placeholder="incolla qui la chiave" autocomplete="off">
      </label>
      <label class="field">2b. Segreto API
        <input type="password" id="exch-secret" placeholder="incolla qui il segreto" autocomplete="off">
      </label>
      <button type="submit" id="exch-probe">3. Prova collegamento</button>
      <div id="exch-out" class="muted" role="status" aria-live="polite"></div>
    </form>
    <div class="warnbox"><strong>Attenzione — soldi veri.</strong> Passare a live usa denaro reale e pu&ograve; perdere tutto. Paper resta il default: per passare a live servono la frase di conferma scritta a mano, le chiavi solo in <code>configs/live.local.json</code> e una sessione paper completata. Nessun guadagno &egrave; promesso.
      <div style="margin-top:8px">
        <label class="field">Frase di conferma (per live)
          <input type="text" id="mode-confirm" placeholder="scrivi la frase esatta" autocomplete="off">
        </label>
        <button type="button" id="mode-live-btn" class="danger" onclick="setMode('live')">Passa a live</button>
        <button type="button" id="mode-paper-btn" onclick="setMode('paper')">Torna a paper</button>
        <div id="mode-out" class="muted" role="status" aria-live="polite"></div>
      </div>
    </div>
    <p class="muted">Le chiavi vanno solo in <code>configs/live.local.json</code> (in .gitignore, mai nel repo). Non compaiono mai nei log, nei messaggi di errore o in questa pagina. Il campo si svuota dopo l'invio.</p>
  </section>

<section id="universo-esteso">
    <h2>Universo esteso (ETF e azioni)</h2>
    <p class="lead">ETF e azioni seguiti come contesto: servono per confrontare, non per promettere.</p>
    <div id="ext-universe">...</div>
  </section>
<section id="apprendimento">
    <h2>Apprendimento walk-forward (Block 19)</h2>
    <p class="lead">Cosa ha imparato il sistema dal passato, senza guardare il futuro.</p>
    <div id="wf-register">...</div>
  </section>
<section>
    <h2>Limiti di rischio (token + conferma)</h2>
    <p class="lead">I limiti di protezione: perdita giornaliera, calo massimo e quota massima per operazione. Cambiarli richiede token e conferma.</p>
    <div id="limits-note" class="muted"></div>
    <label>perdita giornaliera % <input type="number" id="limit-daily" step="0.1" min="0.1" max="99.9"></label><br>
    <label>calo massimo % <input type="number" id="limit-drawdown" step="0.1" min="0.1" max="99.9"></label><br>
    <label>quota per operazione % <input type="number" id="limit-stake" step="1" min="1" max="100"></label><br>
    <p class="muted">Perdita giornaliera: quanto si puo' perdere in un giorno prima di fermarsi. Calo massimo: quanto si puo' scendere dal massimo del patrimonio prima del blocco. Quota per operazione: quanta parte del patrimonio si rischia in una singola operazione.</p>
    <button onclick="saveLimits()">Salva limiti</button>
    <div id="limits-out" class="muted"></div>
  </section>
<section>
    <h2>Sessione</h2>
    <p class="lead">Token locale e comandi di sessione: avvia, pausa, ferma. Sul PC locale e solo da questo browser.</p>
    <div id="session">...</div>
    <div style="margin-top:10px">
      <input type="password" id="token" placeholder="token locale" autocomplete="off">
      <button onclick="saveToken()">Salva token</button>
      <button onclick="act('pause')">Pausa</button>
      <button onclick="act('stop')" class="danger">Ferma</button>
      <button onclick="act('restart')">Riavvio</button>
      <button onclick="act('risk-resume')">riprendi dopo blocco</button>
    </div>
    <pre id="out">nessun comando eseguito</pre>
  </section>
<section>
    <h2>Come funziona</h2>
    <p class="lead">Cosa fa il sistema, in parole semplici.</p>
    <div id="come-funziona">
      <p><strong> Cosa fa l'agente.</strong> Ogni ciclo legge prezzi e contesto, propone al massimo un'operazione paper (apri, chiudi, riduci o niente) e la proposta passa tre filtri: limiti di rischio, strategia attiva, consenso dei segnali. Nessuna proposta si esegue da sola: serve l'approvazione di una persona.</p>
      <p><strong>Da dove prende i dati.</strong> Candele pubbliche Coinbase (senza chiave), contesto pubblico (Fear &amp; Greed, funding), RSS CoinDesk/Cointelegraph, e i file locali del paper. Il prezzo in tempo reale arriva dal websocket pubblico Coinbase; se cade, la pagina passa a REST e lo scrive («dati in ritardo, fonte REST»); se manca il tick, mostra l'ora vecchia dichiarata. Mai un prezzo inventato.</p>
      <p><strong>Ogni quanto decide.</strong> A ogni ciclo dell'agente, sulle candele chiuse: i tempi esatti sono scritti nel registro attività, con ora e motivo.</p>
      <p><strong>Cosa NON fa.</strong> Non fa trading reale, non usa chiavi exchange, non promette rendimenti, non afferma di prevedere il futuro: reagisce ai dati e riduce il rischio. Le protezioni possono solo fermare o ridurre, mai aprire.</p>
    </div>
  </section>
  <section id="aiuto">
    <h2>Aiuto</h2>
    <p class="lead">Cosa fa il sistema in parole semplici, e come risolvere gli errori pi&ugrave; comuni.</p>
    <p><strong>Cosa fa.</strong> Legge i prezzi dalle fonti pubbliche, propone al massimo un'operazione di simulazione per ciclo e la sottopone a tre filtri (limiti di rischio, strategia attiva, consenso dei segnali). Nessuna proposta si esegue da sola: serve l'approvazione di una persona. Le protezioni possono solo fermare o ridurre, mai aprire.</p>
    <p><strong>Cosa NON fa.</strong> Non fa trading reale di partenza (paper &egrave; il default), non promette rendimenti, non afferma di prevedere il futuro: reagisce ai dati e riduce il rischio. Se tutte le fonti dati sono gi&ugrave;, dichiara &laquo;dati non disponibili&raquo; e non inventa prezzi.</p>
    <h2 style="font-size:15px;margin-top:14px">Errori comuni e come risolverli</h2>
    <table>
      <thead><tr><th>errore</th><th>cosa significa</th><th>cosa fare</th></tr></thead>
      <tbody>
        <tr><td>dati non disponibili</td><td>tutte le fonti prezzi sono gi&ugrave; o in ritardo</td><td>controlla la connessione; riprova tra qualche minuto; non inventare prezzi</td></tr>
        <tr><td>chiave sbagliata</td><td>chiave o segreto non riconosciuti dall'exchange</td><td>ricopia chiave e segreto; controlla che non ci siano spazi</td></tr>
        <tr><td>permessi insufficienti</td><td>la chiave non pu&ograve; leggere il saldo</td><td>nell'exchange abilita la sola lettura del saldo (niente prelievo, niente trading)</td></tr>
        <tr><td>exchange non raggiungibile</td><td>rete o exchange gi&ugrave;</td><td>controlla internet e riprova; se persiste, l'exchange &egrave; fermo</td></tr>
        <tr><td>limite di richieste</td><td>hai superato le richieste consentite (HTTP 429)</td><td>aspetta qualche minuto e riprova; il sistema passa da solo alla fonte successiva</td></tr>
        <tr><td>token mancante (401)</td><td>i comandi richiedono il token locale</td><td>inserisci il token in «Sessione» e premi «Salva token»</td></tr>
      </tbody>
    </table>
    <p class="muted">Guida passo-passo completa: <code>docs/guida-dashboard.md</code>. Stato delle misure non ancora fatte: <code>docs/not-measured.md</code>.</p>
  </section>

<section>
    <h2>Titoli (solo contesto)</h2>
    <p class="lead">Titoli recenti: solo contesto, non sono un segnale di acquisto o vendita.</p>
    <div id="news" class="muted">...</div>
    <div id="news-meta" class="muted"></div>
  </section>
<section>
    <h2>Sentiment (notizie + paura e avidita')</h2>
    <p class="lead">L'umore delle notizie e l'indice Fear &amp; Greed: solo contesto.</p>
    <div id="sentiment">...</div>
  </section>
<section>
    <h2>Eventi storici di mercato (misurati)</h2>
    <p class="lead">Eventi storici di mercato misurati sui dati, per confronto.</p>
    <div id="market-events">...</div>
  </section>
<section id="grafico">
    <h2>Grafico nostro — candele, livelli trascinabili, replay (Block 36)</h2>
    <p class="lead">Disegnato a mano su canvas, nessun motore esterno. Sopra al grafico stanno sempre fonte ed età del dato: se il dato intraday supera i 90 minuti, il grafico lo scrive in cima e NON disegna i livelli di ingresso. Le perdite restano in vista, nel registro qui sotto.</p>
    <div class="controls">
      <label>Simbolo
        <select id="chart-symbol"><option>BTC/USD</option><option>ETH/USD</option><option>EUR/USD</option><option>GBP/USD</option><option>USD/JPY</option><option>XAU/USD</option><option>SOL/USD</option><option>BNB/USD</option><option>XRP/USD</option><option>GOLD</option><option>SILVER</option><option>OIL</option><option>SP500</option><option>SPY</option><option>QQQ</option><option>AAPL</option><option>MSFT</option><option>IWM</option><option>EFA</option><option>GLD</option><option>TLT</option></select>
      </label>
      <span id="chart-tf-buttons">
        <button type="button" data-tf="15m">15m</button><button type="button" data-tf="1h">1h</button><button type="button" data-tf="1d">1D</button><button type="button" data-tf="1w">1W</button>
      </span>
      <button type="button" id="chart-zoom-out">Zoom −</button>
      <button type="button" id="chart-zoom-in">Zoom +</button>
      <button type="button" id="chart-reset-view">Vista intera</button>
    </div>
    <p id="chart-head" class="muted" role="status" aria-live="polite">caricamento grafico…</p>
    <canvas id="main-chart" width="1100" height="520" aria-label="Grafico a candele"></canvas>
    <p id="chart-cross" class="muted">Mirino: muovi il mouse sul grafico per prezzo e ora sotto il cursore. Trascina per spostare la vista. Rotella: zoom.</p>
    <div class="cards" id="chart-indicators"></div>
    <p id="chart-notes" class="muted"></p>
    <h3>Pannello opportunità (radar)</h3>
    <p class="lead">Simbolo, direzione dichiarata dai livelli trascinati, livello di invalidazione, distanza in pip dal prezzo ora, età del segnale. Nessun punteggio di acquisto o vendita, nessuna freccia.</p>
    <button type="button" id="radar-refresh">Aggiorna radar</button>
    <div id="radar-host" role="status" aria-live="polite">…</div>
    <h3>Replay di una giornata</h3>
    <p class="lead">Fa scorrere le candele vere di un giorno e mostra quando ogni livello salvato sarebbe scattato, col prezzo vero candela per candela.</p>
    <label class="field">Giorno (YYYY-MM-DD, vuoto = oggi)
      <input type="date" id="replay-day">
    </label>
    <button type="button" id="replay-run">Avvia replay</button>
    <button type="button" id="replay-step" disabled>Passo avanti</button>
    <button type="button" id="replay-stop" disabled>Ferma</button>
    <div id="replay-host" role="status" aria-live="polite">…</div>
    <h3>Registro risultati onesto</h3>
    <p class="lead">Conta tutte le operazioni, perdite incluse: invalidazioni come perdite, scadute e ignote dichiarate. La percentuale è su TUTTE le operazioni.</p>
    <div id="results-host" role="status" aria-live="polite">…</div>
  </section>
<section id="costi-tasse">
    <h2>Costi, tasse e prezzo netto (Block 35)</h2>
    <p class="lead">Il portafoglio adottato (Block 29) al lordo e al netto: cambia commissione, slippage e imposta e i numeri si ricalcolano subito. I numeri lordi restano visibili accanto a quelli netti, cosi' si vede quanto mangiano i costi. Imposta italiana sulle plusvalenze: default 26%.</p>
    <form id="cost-form" onsubmit="return loadCosts(event)">
      <label class="field">Commissione per operazione (% per lato)
        <input type="number" id="cost-fee" step="0.01" min="0" value="0.15">
      </label>
      <label class="field">Slippage (% per lato)
        <input type="number" id="cost-slip" step="0.01" min="0" value="0">
      </label>
      <label class="field">Imposta sulle plusvalenze (%)
        <input type="number" id="cost-tax" step="0.5" min="0" max="100" value="26">
      </label>
      <button type="submit" id="cost-recalc">Ricalcola</button>
    </form>
    <div id="costs-host" role="status" aria-live="polite">...</div>
  </section>
<section id="notizie-contesto">
    <h2>Notizie accanto agli asset — contesto, non consiglio</h2>
    <p class="lead">Titoli recenti collegati a ogni asset dalle fonti gratuite gia' in uso (MarketWatch, CNBC, Cointelegraph), con data e fonte. Contesto, non un consiglio: nessun punteggio suggerisce di comprare o vendere.</p>
    <div id="news-context-host">...</div>
  </section>
<section id="trasparenza">
    <h2>Trasparenza: cosa dichiariamo e come lo dimostriamo (Block 35)</h2>
    <p class="lead">Sinistra: cosa dichiariamo. Destra: la prova che esiste davvero, con il comando o il file. Limiti veri, scritti qui senza nasconderli: il software non prevede il futuro e non da' consigli di investimento.</p>
    <div id="transparency-host">...</div>
  </section>
</main>
<script>
const NA = "non disponibile";
let windowName = "7d";
function esc(text) {
  return String(text == null ? "" : text).replace(/[&<>"']/g, c => (
    {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]
  ));
}
function num(value, digits = 2) {
  return value == null ? NA : Number(value).toFixed(digits);
}
function pct(value) {
  return value == null ? NA : Number(value).toFixed(2) + "%";
}
function statusClass(status) {
  return status === "ok" ? "ok" : (status === "in ritardo" ? "warn" : "bad");
}
async function getJson(url) {
  let response;
  try {
    response = await fetch(url, {cache: "no-store"});
  } catch (first) {
    await new Promise(function (r) { setTimeout(r, 400); });
    response = await fetch(url, {cache: "no-store"});
  }
  return {status: response.status, body: await response.json()};
}
function saveToken() {
  const value = document.getElementById("token").value.trim();
  const out = document.getElementById("out");
  if (!value) { out.textContent = "nessun token inserito: scrivi il token locale nel campo"; return; }
  localStorage.setItem("nottra-token", value);
  out.textContent = "token salvato solo in questo browser";
}
function setWindow(name) { windowName = name; drawHistory(); }
function drawChart(series) {
  const canvas = document.getElementById("chart");
  const ctx = canvas.getContext("2d");
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  const clean = (series || []).filter(p => p && Number.isFinite(Number(p.equity)) && Number.isFinite(Number(p.drawdown_pct)));
  if (!clean.length) return;
  const values = clean.map(p => Number(p.equity));
  const drawdowns = clean.map(p => Number(p.drawdown_pct));
  function scale(data) {
    let lo = Math.min(...data), hi = Math.max(...data);
    if (!Number.isFinite(lo) || !Number.isFinite(hi)) return [0, 1];
    if (hi === lo) { const span = Math.max(1, Math.abs(hi) * 0.05); hi += span; lo -= span; }
    if (hi - lo === 0 || !Number.isFinite(hi - lo)) return [0, 1];
    return [lo, hi];
  }
  function plot(data, color, invert) {
    const [lo, hi] = scale(data);
    ctx.strokeStyle = color; ctx.fillStyle = color; ctx.lineWidth = 2;
    ctx.beginPath();
    data.forEach((value, i) => {
      const x = clean.length === 1 ? canvas.width / 2 : i / (clean.length - 1) * (canvas.width - 16) + 8;
      let y = (value - lo) / (hi - lo);
      if (invert) y = 1 - y;
      const yy = canvas.height - 10 - y * (canvas.height - 20);
      if (i === 0) ctx.moveTo(x, yy); else ctx.lineTo(x, yy);
    });
    ctx.stroke();
    if (data.length === 1) {
      let y = (data[0] - lo) / (hi - lo);
      if (invert) y = 1 - y;
      ctx.beginPath();
      ctx.arc(canvas.width / 2, canvas.height - 10 - y * (canvas.height - 20), 4, 0, Math.PI * 2);
      ctx.fill();
    }
  }
  plot(values, "#3fb950", false);
  plot(drawdowns, "#ff7b72", true);
}
async function drawHistory() {
  const history = (await getJson("/api/equity-history?window=" + windowName)).body;
  const meta = document.getElementById("history-meta");
  if (!history.available) {
    drawChart([]);
    meta.textContent = "non disponibile: " + history.reason + " - " + history.starts_from;
    return;
  }
  drawChart(history.series);
  meta.textContent = history.points + " punti - dal " + history.first_ts + " al " + history.last_ts +
    " - finestra " + (history.window_label || history.window || windowName) +
    " - verde patrimonio, rosso drawdown";
}
let labBestCurve = null;
let labRefCurve = null;
function drawLabChart(best, reference) {
  const canvas = document.getElementById("lab-chart");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  const series = [];
  if (best && best.length) series.push({points: best, color: "#3fb950"});
  if (reference && reference.length) series.push({points: reference, color: "#58a6ff"});
  if (!series.length) {
    ctx.fillStyle = "#8b949e";
    ctx.font = "12px sans-serif";
    ctx.fillText("non disponibile: nessuna curva nel file del laboratorio", 10, 24);
    return;
  }
  let lo = Infinity, hi = -Infinity, n = 0;
  for (const s of series) {
    for (const p of s.points) {
      if (p.equity == null) continue;
      lo = Math.min(lo, p.equity); hi = Math.max(hi, p.equity); n += 1;
    }
  }
  if (!n) return;
  if (hi === lo) { hi += 1; lo -= 1; }
  ctx.strokeStyle = "#30363d";
  for (let g = 0; g <= 4; g++) {
    const y = 10 + g * (canvas.height - 20) / 4;
    ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(canvas.width, y); ctx.stroke();
  }
  for (const s of series) {
    ctx.strokeStyle = s.color;
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    let started = false;
    s.points.forEach((p, i) => {
      if (p.equity == null) return;
      const x = s.points.length > 1 ? i * (canvas.width - 4) / (s.points.length - 1) + 2 : 2;
      const y = canvas.height - 10 - (p.equity - lo) / (hi - lo) * (canvas.height - 20);
      if (!started) { ctx.moveTo(x, y); started = true; } else ctx.lineTo(x, y);
    });
    ctx.stroke();
  }
}
async function loadStrategiesLegacy() {
  const host = document.getElementById("strategies");
  if (!host) return;
  try {
    const {body} = await getJson("/api/strategies");
    if (!body.available) {
      host.textContent = body.reason || NA;
      drawLabChart(null, null);
      return;
    }
    const rows = (body.strategies || []).map(s =>
      "<tr><td>" + esc(s.label) + "</td><td>" + esc(s.trades) + "</td><td>" +
      pct(s.total_return_pct) + "</td><td>" + num(s.expectancy_abs) + "</td><td>" +
      num(s.profit_factor) + "</td><td>" + pct(s.max_drawdown_pct) + "</td><td>" +
      (s.win_rate == null ? NA : (s.win_rate * 100).toFixed(1) + "%") + "</td><td>" +
      num(s.avg_hours, 1) + "</td></tr>"
    ).join("");
    host.innerHTML = "<table><thead><tr><th>strategia</th><th>operazioni</th><th>rendimento</th>" +
      "<th>media per operazione</th><th>rapporto profitti/perdite</th><th>calo massimo</th><th>percentuale vincenti</th>" +
      "<th>ore medie</th></tr></thead><tbody>" + rows + "</tbody></table>";
    const best = (body.strategies || []).find(s => s.name === body.best_by_return);
    labBestCurve = best ? best.equity_curve : null;
    labRefCurve = body.reference_curve || null;
    drawLabChart(labBestCurve, labRefCurve);
    const meta = document.getElementById("lab-meta");
    if (meta) meta.textContent =
      "verde migliore per rendimento (" + (best ? esc(best.label) : NA) +
      "), blu compra e tieni - generato il " + esc(body.generated_at || NA) +
      " - costi per lato " + esc(body.fee_rate_per_side) +
      " - fonte " + esc(body.path);
  } catch (err) {
    host.textContent = NA + ": " + err;
  }
}
function tokenValue() {
  const typed = document.getElementById("token");
  return (typed && typed.value.trim()) || localStorage.getItem("nottra-token") || "";
}
async function postJson(url, body) {
  const response = await fetch(url, {method: "POST", headers: {"Content-Type": "application/json", "X-Nottra-Token": tokenValue()}, body: JSON.stringify(body)});
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || data.reason || ("HTTP " + response.status));
  return data;
}
function drawBars(host, bars) {
  if (!host) return;
  const defs = [["daily loss", bars.daily_loss], ["drawdown", bars.drawdown]];
  host.innerHTML = defs.map(function (pair) {
    const name = pair[0], b = pair[1] || {};
    if (!b.available) return "<div>" + esc(name) + ": " + esc(b.reason || NA) + "</div>";
    const used = Math.min(100, Math.max(0, b.used_pct || 0));
    const cls = used >= 100 ? "badbar" : (used >= 75 ? "warnbar" : "");
    return "<div><strong>" + esc(name) + "</strong> " + pct(b.value_pct) + " of " + pct(b.limit_pct) +
      " - " + num(b.used_pct, 0) + "% used, " + pct(b.remaining_pct) + " left - " + esc(b.state) +
      "</div><div class='bar'><div class='" + cls + "' style='width:" + used + "%'></div></div>";
  }).join("");
}
async function loadHealth() {
  const host = document.getElementById("health"); if (!host) return;
  try {
    const h = (await getJson("/api/health")).body;
    host.innerHTML = h.stale
      ? "<div class='bad'>" + esc(h.message) + "</div><div class='muted'>last decision: " + esc(h.last_decision_ts || NA) +
        " - age " + (h.last_decision_age_s == null ? NA : h.last_decision_age_s + " s") +
        " - checked " + esc(h.checked_at) + "</div>"
      : "<div class='ok'>" + esc(h.message) + "</div><div class='muted'>pid " + esc(h.pid || NA) +
        " - last decision " + esc(h.last_decision_ts || NA) + "</div>";
  } catch (err) { host.textContent = NA + ": " + err; }
}
async function loadExtUniverse() {
  const host = document.getElementById("ext-universe"); if (!host) return;
  try {
    const data = (await getJson("/api/extended-universe")).body;
    const rows = (data.instruments || []).map(function (r) {
      const price = (r.price === null || r.price === undefined) ? "non scaricato" : r.price.toFixed(2) + " " + (r.currency || "");
      const stato = !r.available ? "non disponibile" : (r.stale ? "dato vecchio" : "aggiornato");
      return "<tr><td>" + esc(r.symbol) + "</td><td>" + esc(r.name || "") + "</td><td>" +
        esc(r.market || "") + "</td><td>" + esc(price) + "</td><td>" +
        esc(r.last_date || "—") + "</td><td>" + esc(stato) + "</td></tr>";
    }).join("");
    host.innerHTML = "<table><thead><tr><th>Simbolo</th><th>Nome</th><th>Mercato</th><th>Prezzo (ultima chiusura)</th><th>Data ultimo dato</th><th>Stato</th></tr></thead><tbody>" +
      rows + "</tbody></table><p class='muted'>" + esc(data.note || "") +
      " Fonte: " + esc(data.source || "") + ". Lettura: " + esc(data.read_at || "") + "</p>";
  } catch (e) { host.textContent = "Universo esteso non disponibile: " + e.message; }
}
async function loadWfRegister() {
  const host = document.getElementById("wf-register"); if (!host) return;
  try {
    const data = (await getJson("/api/block19")).body;
    const fmtP = function (v) { return (v === null || v === undefined) ? "non misurato" : v.toFixed(2) + "%"; };
    const fmtN = function (v) { return (v === null || v === undefined) ? "non misurato" : v.toFixed(2); };
    const stato = data.available ? [(data.walkforward_active ? "walk-forward ATTIVO" : "walk-forward SPENTO (parametri fissi)")].join("") : "non disponibile";
    const res = data.results || {};
    const lines = [];
    if (data.available) {
      const rF = res.fixed || {}, rW = res.walkforward || {}, rC = res.cash || {};
      lines.push("<table><thead><tr><th>Riga</th><th>Rendimento</th><th>Drawdown max</th><th>Peggior mese</th><th>Sharpe</th><th>Operazioni</th></tr></thead><tbody>");
      lines.push("<tr><td>Parametri fissi</td><td>" + fmtP(rF.total_return_pct) + "</td><td>" + fmtP(rF.max_drawdown_pct) + "</td><td>" + fmtP(rF.worst_month_pct) + "</td><td>" + fmtN(rF.sharpe) + "</td><td>" + (rF.operations ?? "non misurato") + "</td></tr>");
      lines.push("<tr><td>Walk-forward</td><td>" + fmtP(rW.total_return_pct) + "</td><td>" + fmtP(rW.max_drawdown_pct) + "</td><td>" + fmtP(rW.worst_month_pct) + "</td><td>" + fmtN(rW.sharpe) + "</td><td>" + (rW.operations ?? "non misurato") + "</td></tr>");
      lines.push("<tr><td>Nessuna operazione (cassa)</td><td>" + fmtP(rC.total_return_pct) + "</td><td>" + fmtP(rC.max_drawdown_pct) + "</td><td>" + fmtP(rC.worst_month_pct) + "</td><td>" + fmtN(rC.sharpe) + "</td><td>" + (rC.operations ?? "non misurato") + "</td></tr>");
      lines.push("</tbody></table>");
      lines.push("<p class='muted'>" + esc(stato) + " — finestre vinte: " + esc(String(data.beat_folds ?? "non misurato")) + "/" + esc(String(data.folds_total ?? "non misurato")) + ", vantaggio Sharpe: " + esc(String(data.pooled_sharpe_edge ?? "non misurato")) + ". Generato: " + esc(data.generated_at || "") + "</p>");
    }
    const rows = (data.folds || []).map(function (f) {
      const ch = f.chosen || {};
      const cap = ch.cap === null || ch.cap === undefined ? "nessuno" : Math.round(ch.cap * 100) + "%";
      return "<tr><td>" + esc(String(f.fold)) + "</td><td>" + esc(f.test_start || "") + " → " + esc(f.test_end || "") + "</td><td>MA " + esc(String(ch.ma_days ?? "")) + "</td><td>" + esc(cap) + "</td><td>" + esc(f.reason_it || "") + "</td><td>" + fmtP((f.test_walkforward || {}).total_return_pct) + "</td></tr>";
    }).join("");
    if (rows) lines.push("<table><thead><tr><th>Finestra</th><th>Prova</th><th>Media mobile</th><th>Tetto</th><th>Perché (italiano)</th><th>Risultato prova walk-forward</th></tr></thead><tbody>" + rows + "</tbody></table>");
    if (!data.available) lines.push("<p class='muted'>" + esc(data.reason || "") + "</p>");
    host.innerHTML = lines.join("");
  } catch (e) { host.textContent = "Registro walk-forward non disponibile: " + e.message; }
}
async function loadDataSources() {
  const host = document.getElementById("data-sources"); if (!host) return;
  try {
    const rep = (await getJson("/api/data-sources")).body;
    const dot = {"in uso": "🟢", "chiave assente": "🔴", "non raggiungibile": "🔴", "limite superato": "🔴"};
    const rows = (rep.sources || []).map(function (s) {
      return "<tr><td>" + (dot[s.status] || "⚪") + " " + esc(s.status) + "</td><td>" + esc(s.source) + "</td><td>" + esc(s.asset || "") + "</td><td>" + (s.ms == null ? "-" : esc(s.ms) + " ms") + "</td><td>" + esc(s.error || "") + "</td></tr>";
    }).join("");
    host.innerHTML = "<div class='muted'>fonte usata adesso: <b>" + esc(rep.used_now || "nessuna (dati non disponibili)") + "</b> \u2014 controllo: " + esc(rep.checked_at || "") + "</div>" +
      "<table><thead><tr><th>stato</th><th>fonte</th><th>prova su</th><th>tempo</th><th>errore</th></tr></thead><tbody>" + rows + "</tbody></table>";
  } catch (err) { host.textContent = "Fonti dati non disponibili: " + err; }
}
async function loadLab26() {
  const host = document.getElementById("lab26"); if (!host) return;
  try {
    const rep = (await getJson("/api/lab")).body;
    if (!rep.available) { host.textContent = rep.reason || "..."; return; }
    const rows = (rep.strategies || []).map(function (s, i) {
      const o = s.oos || {};
      const p = s.prior || {};
      const adm = s.admitted ? "<span class='ok'>ammessa</span>" : "<span class='warn'>scartata</span>";
      return "<tr><td>" + (i + 1) + "</td><td>" + esc(s.name) + "<div class='muted'>" + esc(s.description || "") + "</div></td><td>" + adm + "</td><td>" + num(o.sharpe) + "</td><td>" + pct(o.total_return_pct) + "</td><td>" + pct(o.max_drawdown_pct) + "</td><td>" + num(s.oos_turnover) + "</td><td>" + pct(s.stress_total_return_pct) + "</td><td>" + pct(p.total_return_pct) + "</td></tr>";
    }).join("");
    host.innerHTML = "<div class='muted'>generato: " + esc(rep.generated_at || "") + " \u2014 Sharpe riferimento: " + num(rep.reference_sharpe) + "</div>" +
      "<table><thead><tr><th>#</th><th>strategia</th><th>esito</th><th>Sharpe</th><th>rendimento</th><th>max drawdown</th><th>turnover</th><th>a 0,30%/lato</th><th>prova prima</th></tr></thead><tbody>" + rows + "</tbody></table>";
  } catch (err) { host.textContent = "Laboratorio non disponibile: " + err; }
}
async function loadEngine29() {
  const host = document.getElementById("engine29"); if (!host) return;
  try {
    const rep = (await getJson("/api/block29")).body;
    if (!rep.available) { host.textContent = rep.reason || "..."; return; }
    const row = function (label, r) {
      return "<tr><td>" + esc(label) + "</td><td>" + num(r.sharpe) + "</td><td>" + pct(r.total_return_pct) + "</td><td>" + pct(r.max_drawdown_pct) + "</td><td>" + num(r.turnover) + "</td></tr>";
    };
    const v = rep.variants || {}, rf = rep.references || {}, d = rep.declared || {}, sc = rep.scenarios || {};
    const names = {base: "Portafoglio base", with_regime: "base + regime", with_vol_target: "base + vol target 15%", with_disagreement: "base + prudenza", full: "full"};
    let html = "<div class='muted'>fuori campione " + esc((rep.oos || {}).start || "") + " \u2192 " + esc((rep.oos || {}).end || "") + " \u2014 adottato: " + (d.adopted ? "<span class='ok'>s\u00ec (" + esc(d.adopted_variant || "") + ")</span>" : "<span class='warn'>no — non si usa</span>") + "</div>";
    html += "<table><thead><tr><th>motore</th><th>Sharpe</th><th>rendimento</th><th>max drawdown</th><th>turnover</th></tr></thead><tbody>";
    html += Object.keys(names).map(function (k) { return row(names[k], v[k] || {}); }).join("");
    html += row("Risk parity attuale", rf.risk_parity_current || {});
    html += row("SP500 compra e tieni", rf.sp500_buy_hold || {});
    html += "</tbody></table>";
    const sv = (sc.variants || {}).base || {}, wr = ((sc.variants || {}).full || {});
    html += "<div class='muted'>scenario -20% in un mese: portafoglio base " + pct(sv.shock_minus20_month_pct) + ", full " + pct(wr.shock_minus20_month_pct) + "; peggior mese reale: " + esc(((sc.worst_real_month_base || {}).month_ending) || "n.d.") + "</div>";
    host.innerHTML = html;
  } catch (err) { host.textContent = "Confronto motori non disponibile: " + err; }
}
const SCAN51 = { data: null, query: "", direction: "tutte", sort: "score", sortDir: "desc", validOnly: false, costOnly: false, selected: null, openComp: {}, loading: false, lastFetch: 0, errorUntil: 0 };
function s51Num(v, digits) {
  if (v === null || v === undefined || !isFinite(Number(v))) return "non misurato";
  const d = digits === undefined ? 2 : digits;
  return Number(v).toLocaleString("it-IT", {minimumFractionDigits: d, maximumFractionDigits: d});
}
function s51Pct(v, digits, signed) {
  if (v === null || v === undefined || !isFinite(Number(v))) return "non misurato";
  const n = Number(v);
  const d = digits === undefined ? 2 : digits;
  const text = s51Num(Math.abs(n), d) + "%";
  if (n > 0) return (signed === false ? "" : "+") + text;
  if (n < 0) return "-" + text;
  return text;
}
function s51Price(v) {
  if (v === null || v === undefined || !isFinite(Number(v))) return "non misurato";
  const n = Number(v);
  const a = Math.abs(n);
  const d = a >= 1000 ? 2 : (a >= 1 ? 4 : 6);
  return s51Num(n, d);
}
function s51Utc(iso) {
  if (!iso) return "non misurato";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return String(iso);
  const p = function (n) { return String(n).padStart(2, "0"); };
  return d.getUTCFullYear() + "-" + p(d.getUTCMonth() + 1) + "-" + p(d.getUTCDate()) + " " + p(d.getUTCHours()) + ":" + p(d.getUTCMinutes()) + " UTC";
}
function s51BadgeClass(status) {
  if (status === "ok" || status === "ingresso valido" || status === "misurato") return "ok";
  if (status === "scartato" || status === "giu" || status === "dato fermo" || status === "dati mancanti") return "bad";
  return "warn";
}
function s51ScoreBar(score) {
  if (score === null || score === undefined) return "<span class='badge warn'>non misurato</span>";
  const v = Math.max(0, Math.min(100, Number(score)));
  const cls = v >= 70 ? "hi" : (v >= 45 ? "mid" : "lo");
  return "<strong>" + s51Num(v, 1) + "</strong><span class='muted'>/100</span><div class='scan51-bar'><span class='" + cls + "' style='width:" + v + "%'></span></div>";
}
function s51ChartSVG(row) {
  const spark = (row.spark || []).filter(function (p) { return p && p.c !== null && p.c !== undefined && isFinite(Number(p.c)); });
  if (spark.length < 2) return "<div class='muted'>grafico non misurato: candele insufficienti</div>";
  const closes = spark.map(function (p) { return Number(p.c); });
  const lo = Math.min.apply(null, closes), hi = Math.max.apply(null, closes);
  const span = (hi - lo) || Math.max(Math.abs(hi) * 0.001, 1e-9);
  const W = 300, H = 100, pad = 7;
  const pts = closes.map(function (c, i) {
    const x = pad + i * (W - 2 * pad) / Math.max(1, closes.length - 1);
    const y = H - pad - (c - lo) / span * (H - 2 * pad);
    return x.toFixed(1) + "," + y.toFixed(1);
  }).join(" ");
  const color = closes[closes.length - 1] >= closes[0] ? "#3fb950" : "#ff7b72";
  return "<svg class='scan51-chart' viewBox='0 0 300 100' preserveAspectRatio='none' role='img' aria-label='grafico prezzo ultime " + closes.length + " sedute chiuse, da " + s51Price(lo) + " a " + s51Price(hi) + "'>" +
    "<line x1='0' y1='25' x2='300' y2='25' stroke='#21262d' stroke-width='1'></line>" +
    "<line x1='0' y1='50' x2='300' y2='50' stroke='#21262d' stroke-width='1'></line>" +
    "<line x1='0' y1='75' x2='300' y2='75' stroke='#21262d' stroke-width='1'></line>" +
    "<polyline fill='none' stroke='" + color + "' stroke-width='2' points='" + pts + "'></polyline>" +
    "</svg><div class='muted'>" + spark.length + " sedute chiuse: min " + s51Price(lo) + " · max " + s51Price(hi) + " · ultima " + s51Price(closes[closes.length - 1]) + "</div>";
}
function s51HistoryTable(row) {
  const hist = row.rule_history || ((SCAN51.data || {}).history || {})[row.rule];
  if (!hist) return "<p class='muted'>Esito storico: non misurato (nessuna regola applicabile).</p>";
  let html = "<table class='scan51-history-table'><thead><tr><th>Finestra</th><th>Segnali</th><th>Target toccati</th><th>Guadagno medio</th><th>Tempo medio</th></tr></thead><tbody>";
  ["30", "60", "100"].forEach(function (w) {
    const st = (hist.windows || {})[w] || {};
    if (st.measured) {
      html += "<tr><td>ultimi " + w + "</td><td class='scan51-num'>" + st.evaluated + "</td><td>" + st.target_hit_count + "/" + st.evaluated + " (" + s51Num(st.target_hit_pct, 1) + "%)</td><td class='scan51-num'>" + s51Pct(st.avg_gain_pct, 2) + "</td><td class='scan51-num'>" + s51Num(st.avg_time_bars, 2) + " sedute</td></tr>";
    } else {
      html += "<tr><td>ultimi " + w + "</td><td colspan='4'><span class='badge warn'>non misurato</span> <span class='muted'>" + esc(st.reason || ("servono " + w + " segnali chiusi")) + "</span></td></tr>";
    }
  });
  html += "</tbody></table><p class='muted'>Regola " + esc(hist.rule) + ": ingresso alla chiusura del segnale, target " + (hist.direction === "short" ? "-" : "+") + s51Num(hist.target_pct, 1) + "% toccato da massimo/minimo entro " + hist.horizon_bars + " sedute, altrimenti uscita alla chiusura della " + hist.horizon_bars + "a seduta. Guadagno medio su tutti i segnali chiusi, senza costi. Segnali chiusi totali: " + hist.total_closed + ".</p>";
  return html;
}
function s51Detail(row) {
  const comps = row.components || {};
  const keys = ["trend", "volume", "volatility", "regime", "cost"];
  let compHtml = "<div class='scan51-comp-grid'>";
  keys.forEach(function (k) {
    const c = comps[k] || {label: k, value: null, weight: "", formula: "", detail: "non misurato"};
    const openKey = row.asset + ":" + k;
    const open = !!SCAN51.openComp[openKey];
    compHtml += "<button type='button' class='scan51-comp' data-scan51-comp='" + k + "' data-scan51-row='" + esc(row.asset) + "' aria-expanded='" + (open ? "true" : "false") + "'><span class='lbl'>" + esc(c.label) + "</span><span class='val'>" + (c.measured ? s51Num(c.value, 1) + "/100" : "non misurato") + "</span><span class='w'>peso " + esc(String(c.weight)) + "%</span></button>";
  });
  compHtml += "</div>";
  keys.forEach(function (k) {
    const c = comps[k] || {};
    if (!SCAN51.openComp[row.asset + ":" + k]) return;
    compHtml += "<div class='scan51-comp-detail'><strong>" + esc(c.label || k) + "</strong> — " + esc(c.detail || "non misurato") + "<br>Formula: " + esc(c.formula || "non misurata") + (c.measured ? " · valore grezzo: " + esc(String(c.raw)) : "") + "</div>";
  });
  let checksHtml = "";
  if (row.anti_loss && (row.anti_loss.checks || []).length) {
    checksHtml = "<ul class='scan51-check-list'>" + row.anti_loss.checks.map(function (ch) {
      return "<li><span class='badge " + (ch.ok ? "ok" : "bad") + "'>" + (ch.ok ? "ok" : "no") + "</span><span><strong>" + esc(ch.label) + "</strong>: " + esc(ch.reason) + "</span></li>";
    }).join("") + "</ul>";
  } else if (row.entry_status === "scartato") {
    checksHtml = "<p class='muted'>" + esc(row.blocked_rule_label || "regola") + ": " + esc(row.blocked_reason || "non misurato") + "</p>";
  } else if (row.entry_status === "nessun segnale") {
    checksHtml = "<p class='muted'>Nessun segnale generato: il motore anti-perdita non deve fermare nulla. Motivo con numeri: " + esc(row.reason) + "</p>";
  } else {
    checksHtml = "<p class='muted'>Stato motore: " + esc(row.entry_status || "non misurato") + (row.blocked_reason ? " — " + esc(row.blocked_reason) : "") + "</p>";
  }
  const ind = row.indicators || {};
  const statusBadge = "<span class='badge " + s51BadgeClass(row.entry_status) + "'>" + esc(row.entry_status || "non misurato") + "</span>";
  const sigBadge = row.signal === "rialzista" ? "ok" : (row.signal === "ribassista" ? "bad" : "warn");
  const priceTitle = row.price_at ? " title='" + esc(row.price_at) + "'" : "";
  return "<div class='scan51-panel'>" +
    "<div class='scan51-panel-head'><div><strong>" + esc(row.asset) + " · " + esc(row.name) + "</strong> <span class='badge'>" + esc(row.kind) + "</span> <span class='badge " + sigBadge + "'>" + esc(row.signal) + "</span> " + statusBadge + "</div><div class='muted'>" + esc(row.rule_label || "") + "</div></div>" +
    "<div class='scan51-grid2'>" +
      "<div class='scan51-box'><h4>Grafico e prezzo</h4>" + s51ChartSVG(row) + "<dl class='scan51-kv'><dt>Prezzo</dt><dd>" + s51Price(row.price) + " " + esc(row.currency) + "</dd><dt>Orario</dt><dd" + priceTitle + ">" + esc(row.price_at || "non misurato") + "</dd><dt>Variazione</dt><dd class='" + ((Number(row.change_pct) || 0) >= 0 ? "scan51-pos" : "scan51-neg") + "'>" + s51Pct(row.change_pct, 2) + "</dd><dt>Ultima candela chiusa</dt><dd>" + esc(row.data_at || "non misurato") + "</dd><dt>Fonte</dt><dd>" + esc(row.source || "non dichiarata") + " <span class='badge " + s51BadgeClass(row.source_status === "ok" ? "ok" : "warn") + "'>" + esc(row.source_status || "non dichiarato") + "</span></dd></dl></div>" +
      "<div class='scan51-box'><h4>Segnale e motore anti-perdita</h4><p><strong>Regola:</strong> " + esc(row.rule_label || "nessuna") + " <span class='muted'>(" + esc(row.rule || "") + ")</span></p><p class='scan51-reason-cell'>" + esc(row.reason || "non misurato") + "</p>" + checksHtml + "</div>" +
      "<div class='scan51-box'><h4>Punteggio qualità: " + (row.score === null || row.score === undefined ? "non misurato" : s51Num(row.score, 1) + "/100") + "</h4><p class='muted'>" + esc(row.score_formula || (SCAN51.data.config || {}).score_formula || "") + "</p>" + compHtml + (row.score_measured ? "" : "<p class='muted'>Componenti mancanti: " + esc((row.score_missing || []).join(", ") || "non misurato") + "</p>") + "</div>" +
    "</div>" +
    "<div class='scan51-grid2'>" +
      "<div class='scan51-box'><h4>Esito storico della regola</h4>" + s51HistoryTable(row) + "</div>" +
      "<div class='scan51-box'><h4>Indicatori misurati (ultima candela chiusa)</h4><dl class='scan51-kv'><dt>RSI 14</dt><dd>" + s51Num(ind.rsi14, 1) + "</dd><dt>Media 20 / 50 / 200</dt><dd>" + s51Price(ind.sma20) + " / " + s51Price(ind.sma50) + " / " + s51Price(ind.sma200) + "</dd><dt>Prezzo vs medie</dt><dd>" + s51Pct(ind.ma20_pct, 2) + " vs 20 · " + s51Pct(ind.ma50_pct, 2) + " vs 50 · " + s51Pct(ind.ma200_pct, 2) + " vs 200</dd><dt>ADX 14</dt><dd>" + s51Num(ind.adx14, 1) + "</dd><dt>ATR 14 / range</dt><dd>" + s51Pct(ind.atr_pct, 2, false) + " / " + s51Pct(ind.range_pct, 2, false) + "</dd><dt>Volume vs media 20</dt><dd>" + s51Num(ind.volume_ratio, 2) + " volte (media " + s51Num(ind.volume_mean20, 0) + ")" + (row.cost_check && !row.cost_check.ok ? "<br><span class='muted'>" + esc(row.cost_check.reason || "") + "</span>" : "") + "</dd><dt>Volatilità 20 sedute</dt><dd>" + s51Pct(ind.volatility_20d_pct, 1, false) + " annualizzata</dd></dl></div>" +
    "</div></div>";
}
function s51FilteredRows() {
  const rep = SCAN51.data || {};
  const rows = (rep.rows || []).slice();
  const q = (SCAN51.query || "").trim().toLowerCase();
  const out = rows.filter(function (r) {
    if (q) {
      const hay = [r.asset, r.name, r.kind, r.ticker, r.signal, r.rule, r.rule_label, r.reason].join(" ").toLowerCase();
      if (hay.indexOf(q) < 0) return false;
    }
    if (SCAN51.direction !== "tutte" && r.signal !== SCAN51.direction) return false;
    if (SCAN51.validOnly && r.entry_status !== "ingresso valido") return false;
    if (SCAN51.costOnly && r.cost_ok !== true) return false;
    return true;
  });
  const key = SCAN51.sort;
  const dir = SCAN51.sortDir === "asc" ? 1 : -1;
  out.sort(function (a, b) {
    let va = a[key], vb = b[key];
    if (key === "signal") { va = a.signal + " " + a.rule; vb = b.signal + " " + b.rule; }
    if (va === null || va === undefined) return 1;
    if (vb === null || vb === undefined) return -1;
    if (typeof va === "string" || typeof vb === "string") return String(va).localeCompare(String(vb)) * (dir);
    return (Number(va) - Number(vb)) * dir;
  });
  return out;
}
function scan51RenderTable() {
  const host = document.getElementById("scanner-host"); if (!host) return;
  const rows = s51FilteredRows();
  const th = function (label, key, cls) {
    const active = SCAN51.sort === key;
    const aria = active ? (SCAN51.sortDir === "asc" ? "ascending" : "descending") : "none";
    return "<th class='" + (cls || "") + "'><button type='button' aria-sort='" + aria + "' aria-label='Ordina per " + esc(label) + "' data-scan-sort='" + key + "'>" + esc(label) + (active ? (SCAN51.sortDir === "asc" ? " ↑" : " ↓") : "") + "</button></th>";
  };
  let html = "<table class='scan51'><thead><tr>" + th("Mercato", "name") + th("Prezzo e orario", "price") + th("Variazione", "change_pct") + th("Segnale e motivo", "signal") + th("Punteggio qualità", "score") + th("Motore", "entry_status") + "<th></th></tr></thead><tbody>";
  if (!rows.length) {
    html += "<tr><td colspan='7' class='muted'>Nessun mercato corrisponde ai filtri. Azzera la ricerca o cambia i filtri.</td></tr>";
  }
  rows.forEach(function (r) {
    const selected = SCAN51.selected === r.asset;
    const sigBadge = r.signal === "rialzista" ? "ok" : (r.signal === "ribassista" ? "bad" : (r.signal === "nessun segnale" ? "" : "warn"));
    const statusCls = s51BadgeClass(r.entry_status);
    const blocked = r.blocked_rule_label ? "<div class='scan51-sub'>" + esc(r.blocked_rule_label) + "</div>" : "";
    const chgCls = r.change_pct === null || r.change_pct === undefined ? "" : (Number(r.change_pct) >= 0 ? "scan51-pos" : "scan51-neg");
    let chips = "";
    if (r.components && Object.keys(r.components).length) {
      const short = {trend: "T", volume: "V", volatility: "Vol", regime: "R", cost: "C"};
      chips = "<div class='scan51-chips'>" + ["trend", "volume", "volatility", "regime", "cost"].map(function (k) {
        const c = r.components[k] || {};
        return "<button type='button' class='scan51-chip' data-scan51-comp='" + k + "' data-scan51-row='" + esc(r.asset) + "' title='" + esc(c.label || k) + "' aria-label='Componente " + esc(c.label || k) + " di " + esc(r.asset) + "'>" + short[k] + " " + (c.measured ? s51Num(c.value, 0) : "?") + "</button>";
      }).join("") + "</div>";
    }
    const srcBadge = r.source_status && r.source_status !== "ok" ? " <span class='badge warn'>" + esc(r.source_status) + "</span>" : "";
    html += "<tr class='scan51-row" + (selected ? " selected" : "") + "' data-scan51-row='" + esc(r.asset) + "' tabindex='0' aria-expanded='" + (selected ? "true" : "false") + "'>" +
      "<td class='scan51-c-sym'><div class='scan51-sym'>" + esc(r.asset) + "</div><div class='scan51-sub'>" + esc(r.name) + " · " + esc(r.kind) + "</div></td>" +
      "<td class='scan51-c-price'><div class='scan51-num'>" + s51Price(r.price) + " " + esc(r.currency) + "</div><div class='scan51-sub'>" + esc(s51Utc(r.price_at)) + "</div><div class='scan51-sub'>" + esc(r.source || "") + srcBadge + "</div></td>" +
      "<td class='scan51-num scan51-c-chg " + chgCls + "'>" + s51Pct(r.change_pct, 2) + "</td>" +
      "<td class='scan51-c-sig'><span class='badge " + sigBadge + "'>" + esc(r.signal) + "</span><div class='scan51-sub'><strong>" + esc(r.rule || "") + "</strong></div><div class='scan51-reason-cell scan51-sm-hide'>" + esc(r.reason || "non misurato") + "</div></td>" +
      "<td class='scan51-c-score'>" + s51ScoreBar(r.score) + chips + "</td>" +
      "<td class='scan51-c-status'><span class='badge " + statusCls + "'>" + esc(r.entry_status || "non misurato") + "</span>" + blocked + "</td>" +
      "<td class='scan51-c-act'><button type='button' class='scan51-chip' data-scan51-toggle='" + esc(r.asset) + "' aria-label='Apri scheda di " + esc(r.asset) + "'>" + (selected ? "Chiudi" : "Scheda") + "</button></td></tr>";
    if (selected) html += "<tr class='scan51-detail'><td colspan='7'>" + s51Detail(r) + "</td></tr>";
  });
  html += "</tbody></table>";
  host.innerHTML = html;
}
function scan51Render() {
  const rep = SCAN51.data; if (!rep) return;
  const sum = rep.summary || {};
  const updated = document.getElementById("scan51-updated");
  if (updated) {
    const threshold = Number((rep.config || {}).refresh_max_age_s || 300);
    const genMs = Date.parse(rep.generated_at || "");
    const ageS = isNaN(genMs) ? null : Math.max(0, Math.round((Date.now() - genMs) / 1000));
    const ageTxt = ageS === null ? "eta' dati: non misurato" : ("eta' dati: " + ageS + " s");
    const staleData = ageS !== null && ageS > threshold;
    const updatedCount = (rep.rows || []).filter(function (r) { return r.stale !== true && r.data_status === "ok"; }).length;
    const healthCls = rep.refresh_error ? "bad" : (staleData ? "warn" : "ok");
    const healthTxt = rep.refresh_error ? "ultimo giro: FALLITO" : (staleData ? "ultimo giro: OK ma dati vecchi oltre " + threshold + " s" : "ultimo giro: OK");
    updated.innerHTML = "<span class='scan51-pill " + healthCls + "'>" + esc(healthTxt) + "</span>" +
      "<span class='scan51-pill " + (rep.data_mode === "rete" ? "ok" : "warn") + "'>ultimo giro " + esc(s51Utc(rep.generated_at)) + "</span>" +
      "<span class='scan51-pill'>" + esc(ageTxt) + (staleData ? " (soglia " + esc(threshold) + " s superata)" : "") + "</span>" +
      "<span class='scan51-pill'>fonti: " + esc((rep.sources || []).map(function (s) { return (s.label || s.provider) + " " + s.status; }).join(", ") || "non misurato") + "</span>" +
      "<span class='scan51-pill'>mercati aggiornati " + esc(updatedCount) + "/" + esc((rep.rows || []).length) + "</span>" +
      "<span class='scan51-pill'>" + esc(sum.mercati || 0) + " mercati</span>" +
      "<span class='scan51-pill'>aggiornamento automatico ogni 15 s (dati ogni " + esc(threshold) + " s)</span>" +
      (rep.refresh_error ? "<span class='scan51-pill bad'>ultimo aggiornamento non riuscito: " + esc(rep.refresh_error) + "</span>" : "");
  }
  const srcHost = document.getElementById("scan51-sources");
  if (srcHost) {
    const srcs = rep.sources || [];
    srcHost.innerHTML = srcs.length ? srcs.map(function (s) {
      const st = s.status === "ok" ? "ok" : (s.status === "giu" ? "bad" : "warn");
      return "<span class='scan51-pill " + st + "' title='" + esc(s.last_error || "") + "'>fonte " + esc(s.label || s.provider) + ": " + esc(s.status) + " · ok " + esc(s.ok) + " · errori " + esc(s.failed) + (s.cache ? " · cache " + esc(s.cache) : "") + "</span>";
    }).join("") : "<span class='muted'>stato fonti: non misurato</span>";
  }
  const cards = document.getElementById("scan51-cards");
  if (cards) {
    const cardData = [
      ["Mercati", sum.mercati == null ? "non misurato" : sum.mercati, "punteggio misurato " + (sum.punteggio_misurato == null ? "non misurato" : sum.punteggio_misurato)],
      ["Ingressi validi", sum.ingressi_validi == null ? "non misurato" : sum.ingressi_validi, "passano tutte le regole anti-perdita"],
      ["Scartati", sum.scartati == null ? "non misurato" : sum.scartati, "fermati da una regola anti-perdita"],
      ["Nessun segnale", sum.nessun_segnale == null ? "non misurato" : sum.nessun_segnale, "nessuna regola soddisfatta"],
      ["Punteggio medio", sum.punteggio_medio == null ? "non misurato" : s51Num(sum.punteggio_medio, 1), "copertura " + (sum.copertura_punteggio_pct == null ? "non misurato" : s51Num(sum.copertura_punteggio_pct, 1) + "%")],
      ["Storico giri", rep.runtime_history_count == null ? "non misurato" : rep.runtime_history_count, "file runtime paper/scanner51"],
    ];
    cards.innerHTML = cardData.map(function (c) { return "<div class='scan51-card'><div class='k'>" + esc(c[0]) + "</div><div class='v'>" + esc(c[1]) + "</div><div class='s'>" + esc(c[2]) + "</div></div>"; }).join("");
  }
  const diffHost = document.getElementById("scan51-diff");
  if (diffHost) {
    const d = rep.diff || {};
    if (!d.available) {
      diffHost.innerHTML = "<p class='muted'>Variazione non disponibile: " + esc(d.reason || "nessun giro precedente nel repo") + ".</p>" +
        "<p class='muted'>Giro corrente: " + esc(s51Utc(d.current_generated_at || rep.generated_at)) + " · fonte: " + esc(d.source_current || "reports/block51.json") + "</p>";
    } else {
      const c = d.counts || {};
      const pill = function (label, val) { return "<span class='scan51-pill'>" + esc(label) + " " + esc(val == null ? "non misurato" : val) + "</span>"; };
      const list = function (items, fn) {
        if (!items || !items.length) return "<span class='muted'>nessuna</span>";
        return items.map(fn).join(" · ");
      };
      let h = "<p class='muted'>Giro corrente: " + esc(s51Utc(d.current_generated_at)) + " (" + esc(d.source_current || "") + ") · giro precedente: " + esc(s51Utc(d.previous_generated_at)) + " (" + esc(d.source_previous || "") + ")</p>";
      h += pill("Nuovi entrati", c.added) + pill("Usciti", c.removed) + pill("Punteggio salito", c.score_up) + pill("Punteggio sceso", c.score_down) + pill("Segnale cambiato", c.signal_changed) + pill("Esito motore cambiato", c.entry_changed) + pill("Invariati", c.unchanged);
      h += "<p><strong>Nuovi mercati:</strong> " + list(d.added, function (x) { return esc(x.asset) + " (" + esc(x.signal) + ")"; }) + "</p>";
      h += "<p><strong>Mercati usciti:</strong> " + list(d.removed, function (x) { return esc(x.asset); }) + "</p>";
      h += "<p><strong>Cambi di forza:</strong> " + list(d.score_changes, function (x) { return esc(x.asset) + ": " + esc(s51Num(x.previous, 2)) + " → " + esc(s51Num(x.current, 2)) + " (" + esc(x.delta > 0 ? "+" : "") + esc(s51Num(x.delta, 2)) + ")"; }) + "</p>";
      h += "<p><strong>Cambi di direzione o regola:</strong> " + list(d.signal_changes, function (x) { return esc(x.asset) + ": " + esc(x.previous) + " → " + esc(x.current); }) + "</p>";
      h += "<p><strong>Cambi esito motore:</strong> " + list(d.entry_changes, function (x) { return esc(x.asset) + ": " + esc(x.previous) + " → " + esc(x.current); }) + "</p>";
      diffHost.innerHTML = h;
    }
  }
  const runsHost = document.getElementById("scan51-runs-body");
  if (runsHost) {
    const runs = (rep.runtime_history || []).slice().reverse();
    runsHost.innerHTML = runs.length ? runs.slice(0, 8).map(function (x) {
      return "<div>" + esc(s51Utc(x.generated_at)) + " · " + esc(x.data_mode || "") + " · mercati " + esc(x.markets) + " · ingressi " + esc(x.valid_entries) + " · scartati " + esc(x.discarded) + " · nessun segnale " + esc(x.no_signal) + " · non misurato " + esc(x.not_measured) + " · punteggio medio " + esc(x.avg_score == null ? "non misurato" : s51Num(x.avg_score, 1)) + "</div>";
    }).join("") : "<div class='muted'>nessun giro precedente nel file runtime</div>";
  }
  scan51RenderTable();
}
async function loadScanner51(auto, force) {
  const host = document.getElementById("scanner-host"); if (!host) return;
  if (SCAN51.loading) return;
  const now = Date.now();
  if (!auto && !force && SCAN51.lastFetch && now - SCAN51.lastFetch < 8000) return;
  if (auto && !force && now < SCAN51.errorUntil) return;
  SCAN51.loading = true;
  const btn = document.getElementById("scan51-refresh");
  if (force && btn) { btn.disabled = true; btn.textContent = "Aggiornamento..."; }
  try {
    const url = force ? "/api/scanner51?force=1" : (auto ? "/api/scanner51?auto=1" : "/api/scanner51");
    const res = await getJson(url);
    if (res.status && res.status !== 200) throw new Error("HTTP " + res.status);
    const rep = res.body || {};
    SCAN51.lastFetch = Date.now();
    if (!rep.available) { host.textContent = rep.reason || "Scanner Block 51 non disponibile"; return; }
    if (rep.refresh_error) SCAN51.errorUntil = Date.now() + 60000;
    SCAN51.data = rep;
    if (!SCAN51.selected || !(rep.rows || []).some(function (r) { return r.asset === SCAN51.selected; })) {
      const first = (rep.rows || []).find(function (r) { return r.entry_status === "ingresso valido"; }) || (rep.rows || []).find(function (r) { return r.rule !== "nessuna"; }) || (rep.rows || [])[0];
      SCAN51.selected = first ? first.asset : null;
    }
    scan51Render();
  } catch (err) {
    if (SCAN51.data) { scan51Render(); } else { host.textContent = "Scanner Block 51 non disponibile: " + err; }
  } finally {
    SCAN51.loading = false;
    if (btn) { btn.disabled = false; btn.textContent = "Aggiorna ora"; }
  }
}
async function loadRobustness() {
  const host = document.getElementById("robustezza-host"); if (!host) return;
  try {
    const {body} = await getJson("/api/robustness");
    const cand = body.candidate_strategies || {};
    let candHtml = "<table><thead><tr><th>Strategia</th><th>Verdetto</th><th>Ops</th><th>Rendimento</th><th>Calo max</th><th>Slippage</th><th>Motivo</th></tr></thead><tbody>";
    Object.keys(cand).forEach(function (k) {
      const v = cand[k] || {};
      candHtml += "<tr><td>" + esc(v.name || k) + "</td><td>" + esc(v.verdict || "non misurato") + "</td><td>" + esc(v.operations != null ? v.operations : "non misurato") + "</td><td>" + esc(v.return_pct != null ? v.return_pct : "non misurato") + "</td><td>" + esc(v.max_drawdown_pct != null ? v.max_drawdown_pct : "non misurato") + "</td><td>" + esc(v.slippage_return_pct != null ? v.slippage_return_pct : "non misurato") + "</td><td>" + esc(v.reason || "") + "</td></tr>";
    });
    candHtml += "</tbody></table>";
    host.innerHTML = "<div>misurato: " + esc(body.measured) + "</div>" +
      "<div class='muted'>Fonte: " + esc(body.source_file || "reports/block52.json") + " · Coinbase Exchange candele 1h reali; fee Coinbase Advanced · generato: " + esc(body.generated_at || "non misurato") + "</div>" +
      "<div>verdetto: " + esc(body.verdict || "non misurato") + "</div>" +
      "<div>operazioni fuori campione: " + esc((body.out_of_sample || {}).operations == null ? "non misurato" : body.out_of_sample.operations) + "</div>" +
      "<div>rendimento fuori campione: " + esc((body.out_of_sample || {}).return_pct == null ? "non misurato" : body.out_of_sample.return_pct) + "</div>" +
      "<h3>Strategie candidate</h3>" +
      "<div class='muted'>fonte: Coinbase Advanced 1h; fee 0,09% maker / 0,10% taker; generato: " + esc(body.generated_at || "non misurato") + "</div>" +
      "<div class='robust-table'>" + candHtml + "</div>";
  } catch (err) { host.textContent = "non misurato: " + err; }
}
loadRobustness();
document.addEventListener("input", function (event) {
  if (!event.target) return;
  if (event.target.id === "scan51-q") { SCAN51.query = event.target.value || ""; scan51RenderTable(); }
});
document.addEventListener("change", function (event) {
  if (!event.target) return;
  const id = event.target.id;
  if (id === "scan51-direction") { SCAN51.direction = event.target.value; scan51RenderTable(); }
  if (id === "scan51-sort") { SCAN51.sort = event.target.value; SCAN51.sortDir = (event.target.value === "name" || event.target.value === "signal") ? "asc" : "desc"; scan51RenderTable(); }
  if (id === "scan51-valid") { SCAN51.validOnly = !!event.target.checked; scan51RenderTable(); }
  if (id === "scan51-cost") { SCAN51.costOnly = !!event.target.checked; scan51RenderTable(); }
});
document.addEventListener("click", function (event) {
  const target = event.target;
  if (!target || !target.closest) return;
  if (target.closest("#scan51-refresh")) { loadScanner51(false, true); return; }
  const comp = target.closest("[data-scan51-comp]");
  if (comp) {
    const asset = comp.getAttribute("data-scan51-row") || "";
    const key = comp.getAttribute("data-scan51-comp") || "";
    const openKey = asset + ":" + key;
    SCAN51.openComp[openKey] = !SCAN51.openComp[openKey];
    SCAN51.selected = asset;
    scan51RenderTable();
    return;
  }
  const toggle = target.closest("[data-scan51-toggle]");
  if (toggle) {
    const asset = toggle.getAttribute("data-scan51-toggle") || "";
    SCAN51.selected = SCAN51.selected === asset ? null : asset;
    scan51RenderTable();
    return;
  }
  const sortBtn = target.closest("[data-scan-sort]");
  if (sortBtn) {
    const key = sortBtn.getAttribute("data-scan-sort") || "score";
    if (SCAN51.sort === key) SCAN51.sortDir = SCAN51.sortDir === "asc" ? "desc" : "asc";
    else { SCAN51.sort = key; SCAN51.sortDir = (key === "name" || key === "signal") ? "asc" : "desc"; }
    const sel = document.getElementById("scan51-sort"); if (sel) sel.value = SCAN51.sort;
    scan51RenderTable();
    return;
  }
  const row = target.closest("tr[data-scan51-row]");
  if (row) {
    const asset = row.getAttribute("data-scan51-row") || "";
    SCAN51.selected = SCAN51.selected === asset ? null : asset;
    scan51RenderTable();
  }
});
document.addEventListener("keydown", function (event) {
  if (!event.target || !event.target.matches) return;
  if (event.key === "Enter" || event.key === " ") {
    if (event.target.matches("tr[data-scan51-row]")) {
      event.preventDefault();
      const asset = event.target.getAttribute("data-scan51-row") || "";
      SCAN51.selected = SCAN51.selected === asset ? null : asset;
      scan51RenderTable();
    }
  }
});
async function loadGuardians() {
  const host = document.getElementById("guardians"); if (!host) return;
  try {
    const rep = (await getJson("/api/guardians")).body;
    const dot = {ok: "🟢", attenzione: "🟡", guasto: "🔴"};
    const rows = (rep.checks || []).map(function (c) {
      return "<tr><td>" + (dot[c.status] || "⚪") + " " + esc(c.status) + "</td><td>" + esc(c.name) +
        (c.explanation ? "<div class='muted'>" + esc(c.explanation) + "</div>" : "") +
        "</td><td>" + esc(c.proof || "") + (c.fix ? "<div class='warn'>" + esc(c.fix) + "</div>" : "") + "</td></tr>";
    }).join("");
    host.innerHTML = "<div class='muted'>controllo: " + esc(rep.checked_at || "") + " \u2014 esito: " + esc(rep.overall || "") + "</div>" +
      "<table><thead><tr><th>stato</th><th>controllo</th><th>prova</th></tr></thead><tbody>" + rows + "</tbody></table>";
  } catch (err) { host.textContent = "Guardiani non disponibili: " + err; }
}
async function loadSysHealth() {
  const host = document.getElementById("sys-health"); if (!host) return;
  try {
    const rep = (await getJson("/api/system-health")).body;
    const dot = {ok: "🟢", warn: "🟡", fail: "🔴", na: "⚪"};
    const rows = (rep.checks || []).map(function (c) {
      return "<tr><td>" + (dot[c.status] || "⚪") + " " + esc(c.status) + "</td><td>" + esc(c.name) +
        "</td><td>" + esc(c.proof || "") + (c.fix ? "<div class='warn'>" + esc(c.fix) + "</div>" : "") + "</td></tr>";
    }).join("");
    host.innerHTML = "<div class='muted'>controllo: " + esc(rep.checked_at || "") + " — esito: " + esc(rep.status || "") + "</div>" +
      "<table><thead><tr><th>stato</th><th>controllo</th><th>prova</th></tr></thead><tbody>" + rows + "</tbody></table>";
  } catch (err) { host.textContent = NA + ": " + err; }
}
async function loadPositions() {
  const host = document.getElementById("positions"); if (!host) return;
  try {
    const p = (await getJson("/api/positions")).body;
    if (!p.available) { host.textContent = esc(p.reason || NA); return; }
    if (!p.positions.length) { host.textContent = "nessuna posizione aperta (misurato: il file operazioni non ha operazioni aperte)"; return; }
    host.innerHTML = "<table><thead><tr><th>pair</th><th>direction</th><th>entry</th><th>now</th><th>pnl %</th><th>pnl EUR</th><th>held (h)</th><th>reason</th></tr></thead><tbody>" +
      p.positions.map(function (x) {
        const cls = x.pnl_pct == null ? "" : (x.pnl_pct >= 0 ? "ok" : "bad");
        return "<tr><td>" + esc(x.pair) + "</td><td>" + esc(x.direction) + "</td><td>" + num(x.entry_price) +
          "</td><td>" + num(x.current_price) + "</td><td class='" + cls + "'>" + pct(x.pnl_pct) +
          "</td><td class='" + cls + "'>" + num(x.pnl_eur) + "</td><td>" + num(x.held_hours, 1) +
          "</td><td>" + esc(x.entry_reason) + "</td></tr>";
      }).join("") + "</tbody></table><div class='muted'>" + esc(p.eur_note || "") + " - " + esc(p.positions[0].pnl_note || "") + "</div>";
  } catch (err) { host.textContent = NA + ": " + err; }
}
async function loadAgent() {
  const host = document.getElementById("agent"); if (!host) return;
  try {
    const a = (await getJson("/api/agent")).body;
    if (!a.available) { host.textContent = esc(a.reason || NA); return; }
    const rows = (a.proposals || []).slice(0, 12).map(function (x) {
      const pending = x.status === "pending";
      const expl = (x.decision_score && x.decision_score.explanation) || (x.signals && x.signals.explanation) || null;
      const newsCount = expl ? (expl.news_count || 0) : 0;
      const newsLine = expl ? (expl.news && expl.news[0] ? esc(expl.news[0]) : "") : "";
      return "<tr data-agent-id='" + esc(String(x.id)) + "' style='cursor:pointer'><td>" + esc(String(x.ts).slice(0, 19)) + "</td><td>" + esc(x.action) + " " + esc(x.pair) +
        "</td><td>" + esc(x.status) + "</td><td>" + esc(x.reason || "") + "</td><td>" + newsCount + (newsLine ? "<div class='muted'>" + newsLine + "</div>" : "") +
        (pending ? "<div class='agent-actions'><button onclick='event.stopPropagation();decideAgent(" + x.id + ", true)'>Approva</button>" +
          "<button onclick='event.stopPropagation();decideAgent(" + x.id + ", false)'>Rifiuta</button></div>" : "") + "</td></tr>";
    }).join("");
    host.innerHTML = rows ? "<table class='scan'><thead><tr><th>ora</th><th>azione</th><th>stato</th><th>motivo scanner</th><th>notizie e decisione</th></tr></thead><tbody>" + rows + "</tbody></table>" : "nessuna proposta. Esegui: nottra-quant agent propose --top 3";
    host.querySelectorAll("tr[data-agent-id]").forEach(function (tr) {
      tr.addEventListener("click", function () { showAgentDetail(tr.getAttribute("data-agent-id")); });
    });
  } catch (err) { host.textContent = NA + ": " + err; }
}
async function showAgentDetail(id) {
  const host = document.getElementById("agent-detail"); if (!host) return;
  try {
    const a = (await getJson("/api/agent")).body;
    const x = (a.proposals || []).find(function (r) { return String(r.id) === String(id); });
    if (!x) { host.textContent = "proposta non trovata"; return; }
    const expl = (x.decision_score && x.decision_score.explanation) || (x.signals && x.signals.explanation) || null;
    let html = "<h3>Dettaglio proposta #" + esc(String(x.id)) + " — " + esc(x.action) + " " + esc(x.pair) + " [" + esc(x.status) + "]</h3>";
    html += "<p>Ora: " + esc(String(x.ts).slice(0, 19)) + " · Strategia: " + esc(x.strategy || "") + " · Prezzo usato: " + esc(x.price == null ? "non disponibile" : String(x.price)) + "</p>";
    if (expl) {
      html += "<h3>Cosa dice lo scanner (numeri)</h3><ul>" + (expl.scanner || []).map(function (s) { return "<li>" + esc(s) + "</li>"; }).join("") + "</ul>";
      html += "<h3>Cosa dicono le notizie (con fonte)</h3><ul>" + (expl.news || []).map(function (s) { return "<li>" + esc(s) + "</li>"; }).join("") + "</ul>";
      html += "<h3>Cosa farebbe l'agente e perché</h3><p>" + esc(expl.proposal || "") + "</p>";
    } else {
      html += "<p>Spiegazione a tre parti non disponibile per questa proposta. Motivo registrato: " + esc(x.reason || "") + "</p>";
    }
    if (x.reject_reason) html += "<p class='warn'>" + esc(x.reject_reason) + "</p>";
    if (x.status === "pending") {
      html += "<div class='agent-actions'><button onclick='decideAgent(" + x.id + ", true)'>Approva</button><button onclick='decideAgent(" + x.id + ", false)'>Rifiuta</button></div>";
    }
    host.innerHTML = "<div class='agent-detail'>" + html + "</div>";
  } catch (err) { host.textContent = NA + ": " + err; }
}
async function decideAgent(id, approved) {
  const out = document.getElementById("out");
  try {
    const data = await postJson("/api/agent-decide", {id: id, approved: approved, reason: approved ? "" : "rifiutata in dashboard (Block 32)"});
    const prop = data.proposal || {};
    if (out) out.textContent = "proposta " + id + ": " + esc(prop.status || "?") + " - " + esc(data.reason || "");
  } catch (err) { if (out) out.textContent = "proposta " + id + " non eseguita: " + err.message; }
  loadAgent(); loadPositions();
}
async function loadDecisionLog() {
  const host = document.getElementById("decision-log"); if (!host) return;
  const strategy = (document.getElementById("decision-strategy") || {}).value || "";
  const outcome = (document.getElementById("decision-outcome") || {}).value || "";
  const query = "?limit=100" + (strategy ? "&strategy=" + encodeURIComponent(strategy) : "") + (outcome ? "&outcome=" + encodeURIComponent(outcome) : "");
  try {
    const payload = (await getJson("/api/decisions-log" + query)).body;
    if (!payload.available) { host.textContent = esc(payload.reason || NA); return; }
    const select = document.getElementById("decision-strategy");
    if (select && select.options.length <= 1) {
      (payload.strategies || []).forEach(function (name) {
        if (name === "non disponibile") return;
        const option = document.createElement("option"); option.value = name; option.textContent = name; select.appendChild(option);
      });
    }
    if (!payload.records.length) { host.textContent = "nessuna decisione con questo filtro"; return; }
    host.innerHTML = "<table><thead><tr><th>ora</th><th>coppia</th><th>strategia</th><th>segnale</th><th>prezzo</th><th>rischio</th><th>esito</th><th>motivo</th></tr></thead><tbody>" +
      payload.records.map(function (r) {
        return "<tr><td>" + esc(String(r.ts).slice(0, 19)) + "</td><td>" + esc(r.pair) + "</td><td>" + esc(r.strategy) +
          "</td><td>" + esc(r.signal) + "</td><td>" + num(r.price) + "</td><td>" +
          (r.blocked_by_risk ? "<span class='bad'>bloccata: " + esc((r.risk_block || {}).reason || "") + "</span>" : "permessa") +
          "</td><td>" + esc(r.outcome || "aperta") + (r.outcome_pct == null ? "" : " " + pct(r.outcome_pct)) +
          "</td><td>" + esc(r.reason) + "</td></tr>";
      }).join("") + "</tbody></table>";
  } catch (err) { host.textContent = NA + ": " + err; }
}

async function runLab() {
  const host = document.getElementById("lab-result"); if (!host) return;
  const strategy = (document.getElementById("lab-strategy") || {}).value || "buy_hold";
  const slippage = (document.getElementById("lab-slippage") || {}).value || "medium";
  host.textContent = "esecuzione...";
  try {
    const payload = (await getJson("/api/backtest?strategy=" + encodeURIComponent(strategy) + "&slippage=" + encodeURIComponent(slippage))).body;
    if (!payload.available) { host.textContent = esc(payload.reason || NA); return; }
    host.innerHTML = "<p><strong>" + esc(strategy) + "</strong> su " + esc(payload.instrument) + " " + esc(payload.timeframe) + " (" + payload.bars + " barre)</p>" +
      "<table><tr><th>trade</th><td>" + payload.num_trades + "</td></tr>" +
      "<tr><th>% win</th><td>" + payload.win_rate + "</td></tr>" +
      "<tr><th>rendimento %</th><td>" + payload.total_return_pct + "</td></tr>" +
      "<tr><th>max drawdown %</th><td>" + payload.max_drawdown_pct + "</td></tr>" +
      "<tr><th>profit factor</th><td>" + (payload.profit_factor == null ? "n/a" : payload.profit_factor) + "</td></tr>" +
      "<tr><th>sharpe</th><td>" + (payload.sharpe == null ? "n/a" : payload.sharpe) + "</td></tr>" +
      "<tr><th>esposizione %</th><td>" + payload.exposure_pct + "</td></tr>" +
      "<tr><th>tempo ms</th><td>" + payload.elapsed_ms.toFixed(1) + "</td></tr></table>" +
      \"<p class='muted'>Paper trading: nessun soldo vero. Costi: fee 0.1% + slippage \" + esc(slippage) + \".</p>\";
  } catch (e) { host.textContent = "errore: " + e; }
}

function drawSimpleChart(canvasId, points, key, color) {
  const canvas = document.getElementById(canvasId); if (!canvas) return;
  const ctx = canvas.getContext("2d"); ctx.clearRect(0, 0, canvas.width, canvas.height);
  const values = (points || []).map(function (p) { return p[key]; }).filter(function (v) { return v != null; });
  ctx.fillStyle = "#8b949e"; ctx.font = "12px sans-serif";
  if (!values.length) { ctx.fillText("non disponibile: no measured points", 10, 24); return; }
  let lo = Math.min.apply(null, values.concat([0])), hi = Math.max.apply(null, values);
  if (hi === lo) { hi += 1; lo -= 1; }
  ctx.strokeStyle = "#30363d";
  for (let g = 0; g <= 4; g++) { const y = 10 + g * (canvas.height - 20) / 4; ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(canvas.width, y); ctx.stroke(); }
  ctx.strokeStyle = color; ctx.lineWidth = 1.5; ctx.beginPath();
  let started = false;
  points.forEach(function (p, i) {
    if (p[key] == null) return;
    const x = points.length > 1 ? i * (canvas.width - 4) / (points.length - 1) + 2 : 2;
    const y = canvas.height - 10 - (p[key] - lo) / (hi - lo) * (canvas.height - 20);
    if (!started) { ctx.moveTo(x, y); started = true; } else ctx.lineTo(x, y);
  });
  ctx.stroke();
}
async function loadCharts() {
  try {
    const charts = (await getJson("/api/charts")).body;
    const exposure = charts.exposure || {};
    drawSimpleChart("exposure-chart", exposure.series || [], "exposure_pct", "#58a6ff");
    const em = document.getElementById("exposure-meta");
    if (em) em.textContent = exposure.available ? (exposure.series || []).length + " points - blue exposure % of equity" : esc(exposure.reason || NA);
    const results = charts.trade_results || {};
    const hist = (results.results || []).map(function (v, i) { return {i: i, value: v}; });
    drawSimpleChart("results-chart", hist, "value", "#3fb950");
    const rm = document.getElementById("results-meta");
    if (rm) rm.textContent = results.available ? results.count + " closed trades - green EUR result per trade, in order" : esc(results.reason || NA);
  } catch (err) {
    const em = document.getElementById("exposure-meta");
    if (em) em.textContent = NA + ": " + err;
  }
}
async function loadLimitsView() {
  try {
    const limits = (await getJson("/api/limits")).body;
    if (limits.available) {
      document.getElementById("limit-daily").value = limits.max_daily_loss_pct;
      document.getElementById("limit-drawdown").value = limits.max_drawdown_pct;
      document.getElementById("limit-stake").value = limits.max_stake_pct;
    }
    const note = document.getElementById("limits-note");
    if (note) note.textContent = limits.available ? ("current limits from " + limits.path) : esc(limits.reason || NA);
  } catch (err) { /* the limits form stays empty and says nothing false */ }
}
async function saveLimits() {
  const out = document.getElementById("limits-out");
  const body = {
    max_daily_loss_pct: document.getElementById("limit-daily").value,
    max_drawdown_pct: document.getElementById("limit-drawdown").value,
    max_stake_pct: document.getElementById("limit-stake").value,
    confirm: false
  };
  try {
    await postJson("/api/limits", body);
  } catch (err) {
    if (out) out.textContent = "first step: " + err.message;
  }
  if (!confirm("Save these protection limits? They apply at once.")) {
    if (out) out.textContent = "not saved: confirmation declined";
    return;
  }
  body.confirm = true;
  try {
    const data = await postJson("/api/limits", body);
    if (out) out.textContent = "saved: " + JSON.stringify(data.limits || data);
  } catch (err) { if (out) out.textContent = "not saved: " + err.message; }
  refresh();
}
async function toggleStrategy(name, on) {
  const out = document.getElementById("out");
  try {
    const data = await postJson("/api/strategy-switch", {name: name, on: on});
    if (out) out.textContent = "strategia " + name + ": " + (data.on ? "attiva" : "spenta");
  } catch (err) { if (out) out.textContent = "cambio strategia non riuscito: " + err.message; }
  loadStrategies2();
}
async function loadStrategies2() {
  const host = document.getElementById("strategies");
  if (!host) return;
  try {
    const body = (await getJson("/api/strategies")).body;
    if (!body.available) { host.textContent = esc(body.reason || NA); return; }
    const rows = (body.strategies || []).map(function (s) {
      const on = body.switches && body.switches[s.name] !== false;
      const label = s.label || s.name;
      const metrics = s.metrics || s;
      return "<tr><td>" + esc(label) + "</td><td>" + esc(s.name) + "</td><td>" + esc(metrics.trades) +
        "</td><td>" + pct(metrics.total_return_pct) + "</td><td>" + num(metrics.profit_factor) +
        "</td><td>" + pct(metrics.max_drawdown_pct) + "</td><td>" +
        (metrics.win_rate == null ? NA : (metrics.win_rate * 100).toFixed(1) + "%") + "</td><td>" +
        (on ? "<span class='ok'>attiva</span> <button class='switch-btn' data-name='" + esc(s.name) + "' data-on='false'>Spegni</button>"
             : "<span class='warn'>spenta</span> <button class='switch-btn' data-name='" + esc(s.name) + "' data-on='true'>Accendi</button>") +
        "</td></tr>";
    }).join("");
    host.innerHTML = "<table><thead><tr><th>strategia</th><th>nome</th><th>operazioni</th><th>rendimento</th><th>rapporto profitti/perdite</th><th>calo massimo</th><th>percentuale vincenti</th><th>stato</th></tr></thead><tbody>" + rows + "</tbody></table>";
    host.querySelectorAll(".switch-btn").forEach(function (b) {
      b.addEventListener("click", function () { toggleStrategy(b.dataset.name, b.dataset.on === "true"); });
    });
  } catch (err) { host.textContent = NA + ": " + err; }
}
const chartState = {symbol: "BTC/USD", tf: "1h", candles: [], viewStart: 0, viewCount: 120, cross: null, drag: null, levels: {}, payload: null, drawMs: null, replay: null, replayPos: 0};
function chartEsc(s) { return esc(s); }
function fmtPrice(v) {
  if (v == null) return NA;
  const a = Math.abs(Number(v));
  if (a >= 1000) return Number(v).toFixed(2);
  if (a >= 10) return Number(v).toFixed(3);
  if (a >= 1) return Number(v).toFixed(4);
  return Number(v).toFixed(5);
}
async function loadChart() {
  const sym = document.getElementById("chart-symbol");
  if (sym) chartState.symbol = sym.value;
  const host = document.getElementById("chart-head");
  try {
    const rep = (await getJson("/api/chart?symbol=" + encodeURIComponent(chartState.symbol) + "&tf=" + encodeURIComponent(chartState.tf))).body;
    chartState.payload = rep;
    if (!rep.available) {
      if (host) host.textContent = "Grafico " + NA + ": " + (rep.reason || "");
      loadRadar(); loadResults();
      return;
    }
    chartState.candles = rep.candles || [];
    chartState.levels = rep.levels || {};
    const n = chartState.candles.length;
    chartState.viewCount = Math.min(n, Math.max(30, chartState.viewCount || 120));
    chartState.viewStart = Math.max(0, n - chartState.viewCount);
    if (host) {
      host.textContent = rep.symbol + " " + rep.timeframe + " · fonte: " + rep.source + " · dato: " + rep.data_at +
        " · età " + rep.age_label + " (" + rep.age_minutes + " min)" +
        (rep.session_label ? " · " + rep.session_label : "") +
        (rep.stale ? " · " + rep.state : "") +
        " · volume: " + rep.volume_note;
    }
    renderIndicators(rep);
    drawMainChart();
    loadRadar(); loadResults();
  } catch (err) {
    if (host) host.textContent = "Grafico " + NA + ": " + err;
  }
}
function renderIndicators(rep) {
  const host = document.getElementById("chart-indicators");
  const notesHost = document.getElementById("chart-notes");
  if (!host) return;
  const candles = rep.candles || [];
  const last = candles.length ? candles[candles.length - 1] : {};
  const card = function (label, value, sub) {
    return "<div class='card'><div class='label'>" + esc(label) + "</div><div class='value'>" + esc(value) +
      "</div><div class='sub'>" + esc(sub) + "</div></div>";
  };
  host.innerHTML =
    card("Prezzo (chiusura)", fmtPrice(last.c), rep.data_at || "") +
    card("Media mobile 200", fmtPrice(last.ma200), last.ma200 == null ? "servono 200 chiusure" : "media delle ultime 200 chiusure") +
    card("Distanza dalla media 200", last.dist_ma200_pct == null ? NA : Number(last.dist_ma200_pct).toFixed(2) + "%", "(chiusura / media 200 − 1) × 100") +
    card("ATR 14", fmtPrice(last.atr), "escursione media Wilder, in punti prezzo") +
    card("RSI 14", last.rsi == null ? NA : Number(last.rsi).toFixed(1), "0-100: forza relativa di Wilder");
  if (notesHost) {
    const n = rep.notes || {};
    notesHost.textContent = [n.ma200, n.atr, n.rsi, n.ma200_distance, n.volume].filter(Boolean).join(" ");
  }
}
function chartColors() {
  const cs = getComputedStyle(document.documentElement);
  const get = function (name, fb) { const v = cs.getPropertyValue(name).trim(); return v || fb; };
  return {
    pos: get("--pos", "#3fb950"), neg: get("--neg", "#ff7b72"), line: get("--line", "#30363d"),
    txt: get("--txt", "#e6edf3"), muted: get("--muted", "#a7b3c0"), warn: get("--warn", "#e3b341"),
    accent: get("--accent", "#58a6ff"), inset: get("--inset", "#0b0f14"), panel2: get("--panel2", "#1c232e")
  };
}
function drawMainChart() {
  const canvas = document.getElementById("main-chart");
  if (!canvas) return;
  const t0 = performance.now();
  const ctx = canvas.getContext("2d");
  const rect = canvas.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  const W = Math.max(320, Math.round(rect.width || canvas.width));
  const H = Math.max(260, Math.round(rect.height || canvas.height));
  if (canvas.width !== W * dpr || canvas.height !== H * dpr) { canvas.width = W * dpr; canvas.height = H * dpr; }
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const C = chartColors();
  ctx.fillStyle = C.inset; ctx.fillRect(0, 0, W, H);
  const candles = chartState.candles;
  const rep = chartState.payload || {};
  const start = Math.max(0, Math.min(chartState.viewStart, Math.max(0, candles.length - 1)));
  const count = Math.max(5, Math.min(chartState.viewCount, candles.length - start || 5));
  const view = candles.slice(start, start + count);
  const padR = 74, padB = 26, padT = 30, padL = 8;
  const plotW = Math.max(40, W - padL - padR), plotH = Math.max(60, H - padT - padB);
  const volH = rep.volume_available ? Math.round(plotH * 0.16) : 0;
  const priceH = plotH - volH - 6;
  let hi = -Infinity, lo = Infinity, vmax = 0;
  view.forEach(function (c) { hi = Math.max(hi, c.h); lo = Math.min(lo, c.l); if (c.v != null) vmax = Math.max(vmax, c.v); });
  const span = (hi - lo) || Math.abs(hi || 1) * 0.01 || 1;
  hi += span * 0.06; lo -= span * 0.06;
  const xFor = function (i) { return padL + plotW * (i + 0.5) / Math.max(1, view.length); };
  const yFor = function (p) { return padT + priceH * (1 - (p - lo) / (hi - lo)); };
  const step = plotW / Math.max(1, view.length);
  const bodyW = Math.max(1, Math.min(14, step * 0.62));
  // grid + price axis (5 lines)
  ctx.font = "11px system-ui, sans-serif"; ctx.textBaseline = "middle";
  for (let g = 0; g <= 4; g++) {
    const p = lo + (hi - lo) * g / 4;
    const y = yFor(p);
    ctx.strokeStyle = C.line; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(padL + plotW, y); ctx.stroke();
    ctx.fillStyle = C.muted; ctx.textAlign = "left";
    ctx.fillText(fmtPrice(p), padL + plotW + 6, y);
  }
  // MA200 line
  ctx.strokeStyle = C.accent; ctx.lineWidth = 1.5; ctx.beginPath();
  let started = false;
  view.forEach(function (c, i) {
    if (c.ma200 == null) { started = false; return; }
    const x = xFor(i), y = yFor(c.ma200);
    if (!started) { ctx.moveTo(x, y); started = true; } else ctx.lineTo(x, y);
  });
  ctx.stroke();
  // candles + volume
  const volTop = padT + priceH + 6;
  view.forEach(function (c, i) {
    const x = xFor(i);
    const up = c.c >= c.o;
    ctx.strokeStyle = up ? C.pos : C.neg; ctx.fillStyle = up ? C.pos : C.neg;
    ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(x, yFor(c.h)); ctx.lineTo(x, yFor(c.l)); ctx.stroke();
    const y1 = yFor(c.o), y2 = yFor(c.c);
    ctx.fillRect(x - bodyW / 2, Math.min(y1, y2), bodyW, Math.max(1, Math.abs(y2 - y1)));
    if (volH > 0 && c.v != null && vmax > 0) {
      const vh = Math.max(1, volH * c.v / vmax);
      ctx.globalAlpha = 0.55;
      ctx.fillRect(x - bodyW / 2, volTop + volH - vh, bodyW, vh);
      ctx.globalAlpha = 1;
    }
  });
  // time labels (about 6)
  ctx.fillStyle = C.muted; ctx.textAlign = "center";
  const every = Math.max(1, Math.floor(view.length / 6));
  for (let i = 0; i < view.length; i += every) {
    const label = String(view[i].t || "").slice(5, 16).replace("T", " ");
    ctx.fillText(label, xFor(i), padT + plotH + 12);
  }
  // header inside canvas: source + age, stale warning on top
  ctx.textAlign = "left"; ctx.font = "600 13px system-ui, sans-serif";
  ctx.fillStyle = rep.stale ? C.warn : C.txt;
  const headText = (rep.symbol || "") + " " + (rep.timeframe || "") + " · " + (rep.source || NA) + " · " +
    (rep.age_label || NA) + (rep.session_label ? ", " + rep.session_label : "");
  ctx.fillText(headText, padL, 14);
  if (rep.stale) {
    ctx.fillStyle = C.warn;
    ctx.fillText(rep.state || "dato non aggiornato: livelli nascosti", padL, 27);
  }
  // draggable levels: only when fresh (Block 36 honesty rule)
  const levels = chartState.levels || {};
  if (!rep.stale) {
    const drawLevel = function (key, color, label) {
      const v = levels[key];
      if (v == null) return;
      const y = yFor(Number(v));
      ctx.strokeStyle = color; ctx.lineWidth = 1.5; ctx.setLineDash([6, 4]);
      ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(padL + plotW, y); ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = color; ctx.font = "600 11px system-ui, sans-serif";
      ctx.fillText(label + " " + fmtPrice(v), padL + 4, Math.max(8, y - 8));
      // handle
      ctx.fillRect(padL + plotW - 10, y - 5, 8, 10);
    };
    drawLevel("entry", C.accent, "INGRESSO");
    drawLevel("stop", C.neg, "INVALIDAZIONE");
    drawLevel("target", C.pos, "TARGET");
  }
  // crosshair
  if (chartState.cross && chartState.cross.inside) {
    const cx = chartState.cross.x, cy = chartState.cross.y;
    ctx.strokeStyle = C.muted; ctx.lineWidth = 1; ctx.setLineDash([3, 3]);
    ctx.beginPath(); ctx.moveTo(cx, padT); ctx.lineTo(cx, padT + plotH);
    ctx.moveTo(padL, cy); ctx.lineTo(padL + plotW, cy); ctx.stroke(); ctx.setLineDash([]);
    if (chartState.cross.price != null) {
      ctx.fillStyle = C.panel2; ctx.fillRect(padL + plotW + 2, cy - 9, padR - 4, 18);
      ctx.fillStyle = C.txt; ctx.font = "11px system-ui, sans-serif";
      ctx.fillText(fmtPrice(chartState.cross.price), padL + plotW + 6, cy);
    }
  }
  // save the geometry for pointer handlers
  chartState.geom = {padL: padL, padT: padT, plotW: plotW, plotH: plotH, priceH: priceH, lo: lo, hi: hi, start: start, count: count, W: W, H: H};
  chartState.drawMs = Math.round((performance.now() - t0) * 10) / 10;
  const crossHost = document.getElementById("chart-cross");
  if (crossHost && chartState.drawMs != null) {
    crossHost.textContent = "Disegno: " + chartState.drawMs + " ms con " + count + " candele in vista (" + candles.length + " caricate). Mirino: muovi il mouse sul grafico per prezzo e ora sotto il cursore. Trascina per spostare la vista. Rotella: zoom.";
  }
}
function priceAtY(y) {
  const g = chartState.geom; if (!g) return null;
  if (y < g.padT || y > g.padT + g.priceH) return null;
  return g.lo + (g.hi - g.lo) * (1 - (y - g.padT) / g.priceH);
}
async function saveChartLevels() {
  const lv = chartState.levels || {};
  try {
    await postJson("/api/chart-levels", {symbol: chartState.symbol, entry: lv.entry ?? null, stop: lv.stop ?? null, target: lv.target ?? null});
  } catch (err) { /* declared below by radar */ }
  loadRadar();
}
function initChartPointer() {
  const canvas = document.getElementById("main-chart");
  if (!canvas) return;
  const canvasPos = function (ev) {
    const r = canvas.getBoundingClientRect();
    return {x: ev.clientX - r.left, y: ev.clientY - r.top, rect: r};
  };
  const indexAtX = function (x) {
    const g = chartState.geom; if (!g) return null;
    const rel = (x - g.padL) / Math.max(1, g.plotW);
    if (rel < 0 || rel > 1) return null;
    return g.start + Math.floor(rel * g.count);
  };
  const levelAtY = function (y) {
    const g = chartState.geom; const rep = chartState.payload || {};
    if (!g || rep.stale) return null;
    const lv = chartState.levels || {};
    let best = null;
    ["entry", "stop", "target"].forEach(function (k) {
      if (lv[k] == null) return;
      const ly = g.padT + g.priceH * (1 - (Number(lv[k]) - g.lo) / (g.hi - g.lo));
      const d = Math.abs(y - ly);
      if (d < 9 && (best == null || d < best.d)) best = {key: k, d: d};
    });
    return best ? best.key : null;
  };
  canvas.addEventListener("pointermove", function (ev) {
    const pos = canvasPos(ev);
    const g = chartState.geom;
    const idx = indexAtX(pos.x);
    const price = priceAtY(pos.y);
    const candle = idx != null && chartState.candles[idx] ? chartState.candles[idx] : null;
    chartState.cross = {x: pos.x, y: pos.y, price: price, inside: true};
    const host = document.getElementById("chart-cross");
    if (host) {
      const tail = "Mirino: " + (candle ? esc(candle.t) + " · O " + fmtPrice(candle.o) + " H " + fmtPrice(candle.h) + " L " + fmtPrice(candle.l) + " C " + fmtPrice(candle.c) : NA) +
        " · prezzo sotto il cursore: " + fmtPrice(price) + ". Trascina una linea (ingresso/invalidazione/target) per spostarla; i numeri si aggiornano mentre trascini.";
      host.dataset.tail = tail.replace(/&[^;]+;/g, "");
      host.innerHTML = tail;
    }
    if (chartState.drag && chartState.drag.kind === "level") {
      const p = priceAtY(pos.y);
      if (p != null) {
        chartState.levels[chartState.drag.key] = Math.round(p * 1e6) / 1e6;
        drawMainChart();
      }
      return;
    }
    if (chartState.drag && chartState.drag.kind === "pan") {
      const g2 = chartState.geom;
      const dx = pos.x - chartState.drag.x0;
      const per = g2 ? g2.plotW / Math.max(1, g2.count) : 10;
      const shift = Math.round(dx / Math.max(1, per));
      const n = chartState.candles.length;
      chartState.viewStart = Math.max(0, Math.min(n - chartState.viewCount, chartState.drag.start0 - shift));
      drawMainChart();
      return;
    }
    drawMainChart();
  });
  canvas.addEventListener("pointerdown", function (ev) {
    const pos = canvasPos(ev);
    const key = levelAtY(pos.y);
    if (key) {
      chartState.drag = {kind: "level", key: key};
      canvas.setPointerCapture(ev.pointerId);
      return;
    }
    chartState.drag = {kind: "pan", x0: pos.x, start0: chartState.viewStart};
    canvas.setPointerCapture(ev.pointerId);
  });
  const endDrag = function () {
    if (chartState.drag && chartState.drag.kind === "level") saveChartLevels();
    chartState.drag = null;
  };
  canvas.addEventListener("pointerup", endDrag);
  canvas.addEventListener("pointercancel", endDrag);
  canvas.addEventListener("pointerleave", function () {
    chartState.cross = null;
    drawMainChart();
  });
  canvas.addEventListener("wheel", function (ev) {
    ev.preventDefault();
    const factor = ev.deltaY < 0 ? 0.8 : 1.25;
    const n = chartState.candles.length;
    chartState.viewCount = Math.max(20, Math.min(n || 900, Math.round(chartState.viewCount * factor)));
    chartState.viewStart = Math.max(0, Math.min(n - chartState.viewCount, chartState.viewStart));
    drawMainChart();
  }, {passive: false});
  const sym = document.getElementById("chart-symbol");
  if (sym) sym.addEventListener("change", function () { chartState.viewCount = 120; loadChart(); });
  document.querySelectorAll("#chart-tf-buttons button").forEach(function (b) {
    b.addEventListener("click", function () {
      chartState.tf = b.dataset.tf; chartState.viewCount = 120; loadChart();
    });
  });
  const out = document.getElementById("chart-zoom-out");
  if (out) out.addEventListener("click", function () {
    const n = chartState.candles.length;
    chartState.viewCount = Math.min(n || 900, Math.round(chartState.viewCount * 1.4));
    chartState.viewStart = Math.max(0, n - chartState.viewCount);
    drawMainChart();
  });
  const inn = document.getElementById("chart-zoom-in");
  if (inn) inn.addEventListener("click", function () {
    chartState.viewCount = Math.max(20, Math.round(chartState.viewCount / 1.4));
    const n = chartState.candles.length;
    chartState.viewStart = Math.max(0, Math.min(n - chartState.viewCount, chartState.viewStart));
    drawMainChart();
  });
  const reset = document.getElementById("chart-reset-view");
  if (reset) reset.addEventListener("click", function () {
    chartState.viewCount = Math.min(chartState.candles.length || 120, 120);
    chartState.viewStart = Math.max(0, chartState.candles.length - chartState.viewCount);
    drawMainChart();
  });
  const rr = document.getElementById("radar-refresh");
  if (rr) rr.addEventListener("click", loadRadar);
  const run = document.getElementById("replay-run");
  if (run) run.addEventListener("click", loadReplay);
  const stepBtn = document.getElementById("replay-step");
  if (stepBtn) stepBtn.addEventListener("click", stepReplay);
  const stopBtn = document.getElementById("replay-stop");
  if (stopBtn) stopBtn.addEventListener("click", stopReplay);
}
async function loadRadar() {
  const host = document.getElementById("radar-host");
  if (!host) return;
  try {
    const rep = (await getJson("/api/radar")).body;
    if (!rep.rows || !rep.rows.length) {
      host.innerHTML = "<p class='muted'>Nessun livello salvato: trascina ingresso, invalidazione e target sul grafico e si salvano da soli per simbolo.</p>";
      return;
    }
    let html = "<table><thead><tr><th>Simbolo</th><th>Direzione (dai livelli)</th><th>Invalidazione</th><th>Distanza dal prezzo</th><th>Rischio</th><th>Età del segnale</th><th>Stato</th></tr></thead><tbody>";
    html += rep.rows.map(function (r) {
      if (!r.available) return "<tr><td>" + esc(r.symbol) + "</td><td colspan='6'>" + esc(r.state || NA) + "</td></tr>";
      const dist = (r.distance_pips != null ? r.distance_pips + " pip" : (r.distance_units != null ? r.distance_units + " " + (r.unit || "") : NA));
      const risk = (r.risk_pips != null ? r.risk_pips + " pip" : (r.risk_units != null ? r.risk_units + " " + (r.unit || "") : NA));
      return "<tr><td><strong>" + esc(r.symbol) + "</strong></td><td>" + esc(r.direction) +
        "</td><td class='num'>" + fmtPrice(r.invalidation) + "</td><td class='num'>" + esc(dist) +
        "</td><td class='num'>" + esc(risk) + "</td><td>" + esc(r.signal_age_label) +
        "</td><td>" + esc(r.state) + "</td></tr>";
    }).join("");
    html += "</tbody></table><p class='muted'>" + esc(rep.label || "") + "</p>";
    host.innerHTML = html;
  } catch (err) { host.textContent = "Radar " + NA + ": " + err; }
}
async function loadReplay() {
  const host = document.getElementById("replay-host");
  const day = (document.getElementById("replay-day") || {}).value || "";
  try {
    const rep = (await getJson("/api/replay?symbol=" + encodeURIComponent(chartState.symbol) + (day ? "&day=" + encodeURIComponent(day) : ""))).body;
    if (!rep.available) { host.textContent = rep.reason || NA; return; }
    chartState.replay = rep;
    chartState.replayPos = 0;
    document.getElementById("replay-step").disabled = false;
    document.getElementById("replay-stop").disabled = false;
    renderReplay();
  } catch (err) { host.textContent = "Replay " + NA + ": " + err; }
}
function renderReplay() {
  const host = document.getElementById("replay-host");
  const rep = chartState.replay;
  if (!host || !rep) return;
  const steps = rep.candles || [];
  const pos = Math.min(chartState.replayPos, steps.length);
  const shown = steps.slice(0, pos);
  const last = shown.length ? shown[shown.length - 1] : null;
  const evs = (rep.events || []).filter(function (e) { return shown.some(function (s) { return s.t === e.candle_at; }); });
  let html = "<p class='muted'>Replay " + esc(rep.symbol) + " · " + esc(rep.day) + " · fonte: " + esc(rep.source) +
    " · passo " + pos + "/" + steps.length +
    (last ? " · ultima candela " + esc(last.t) + " C " + fmtPrice(last.c) : "") + "</p>";
  html += "<canvas id='replay-chart' width='1100' height='220'></canvas>";
  html += evs.length
    ? "<ul>" + evs.map(function (e) { return "<li>" + esc(e.level) + " a " + fmtPrice(e.price_level) + " · " + esc(e.candle_at) + " · " + esc(e.note) + "</li>"; }).join("") + "</ul>"
    : "<p class='muted'>Nessun livello salvato è scattato fin qui in questo giorno.</p>";
  host.innerHTML = html;
  const cv = document.getElementById("replay-chart");
  if (cv && shown.length) {
    const ctx = cv.getContext("2d");
    const C = chartColors();
    ctx.fillStyle = C.inset; ctx.fillRect(0, 0, cv.width, cv.height);
    let hi = -Infinity, lo = Infinity;
    shown.forEach(function (c) { hi = Math.max(hi, c.h); lo = Math.min(lo, c.l); });
    const span = (hi - lo) || 1; hi += span * 0.05; lo -= span * 0.05;
    const step = (cv.width - 90) / Math.max(1, shown.length);
    shown.forEach(function (c, i) {
      const x = 6 + step * (i + 0.5);
      const y = function (p) { return 10 + (cv.height - 30) * (1 - (p - lo) / (hi - lo)); };
      const up = c.c >= c.o;
      ctx.strokeStyle = up ? C.pos : C.neg; ctx.fillStyle = up ? C.pos : C.neg;
      ctx.beginPath(); ctx.moveTo(x, y(c.h)); ctx.lineTo(x, y(c.l)); ctx.stroke();
      ctx.fillRect(x - Math.max(1, step * 0.3), Math.min(y(c.o), y(c.c)), Math.max(1, step * 0.6), Math.max(1, Math.abs(y(c.c) - y(c.o))));
    });
    ctx.fillStyle = C.muted; ctx.font = "11px system-ui, sans-serif"; ctx.textAlign = "left";
    ctx.fillText(fmtPrice(hi), cv.width - 80, 14);
    ctx.fillText(fmtPrice(lo), cv.width - 80, cv.height - 12);
  }
}
function stepReplay() {
  const rep = chartState.replay;
  if (!rep) return;
  chartState.replayPos = Math.min((rep.candles || []).length, chartState.replayPos + 1);
  renderReplay();
  if (chartState.replayPos >= (rep.candles || []).length) {
    document.getElementById("replay-step").disabled = true;
  }
}
function stopReplay() {
  chartState.replayPos = (chartState.replay ? (chartState.replay.candles || []).length : 0);
  renderReplay();
  document.getElementById("replay-step").disabled = true;
}
async function loadResults() {
  const host = document.getElementById("results-host");
  if (!host) return;
  try {
    const rep = (await getJson("/api/results-register")).body;
    if (!rep.available) { host.textContent = rep.label || NA; return; }
    const row = function (label, value) {
      return "<div class='card'><div class='label'>" + esc(label) + "</div><div class='value'>" + esc(value) + "</div></div>";
    };
    let html = "<div class='cards'>" +
      row("Operazioni (tutte)", rep.total) +
      row("In attivo, % su tutte", rep.win_pct_all == null ? NA : rep.win_pct_all + "%") +
      row("In perdita + invalidazioni, % su tutte", rep.loss_pct_all == null ? NA : rep.loss_pct_all + "%") +
      row("Invalidazioni", rep.invalidations) +
      row("Ignote / scadute", rep.unknown) +
      row("Guadagno medio", rep.avg_gain == null ? NA : num(rep.avg_gain)) +
      row("Perdita media", rep.avg_loss == null ? NA : num(rep.avg_loss)) +
      row("Rapporto guadagno/perdita medi", rep.gain_loss_ratio == null ? NA : rep.gain_loss_ratio) +
      row("Risultato atteso per operazione", rep.expectancy == null ? NA : num(rep.expectancy)) +
      "</div>";
    html += "<p class='muted'>" + esc(rep.label) + " " + esc(rep.note || "") + " Fonte: " + esc(rep.source || "") + "</p>";
    const rows = (rep.rows || []).slice().reverse().slice(0, 30);
    html += "<table><thead><tr><th>id</th><th>Simbolo</th><th>Esito</th><th>P&amp;L</th><th>Motivo uscita</th><th>Chiusura</th></tr></thead><tbody>" +
      rows.map(function (r) {
        return "<tr><td>" + esc(r.id) + "</td><td>" + esc(r.symbol) + "</td><td>" + esc(r.outcome) +
          "</td><td class='num'>" + (r.pnl_abs == null ? NA : num(r.pnl_abs)) + "</td><td>" + esc(r.exit_reason) +
          "</td><td>" + esc(r.close_date || NA) + "</td></tr>";
      }).join("") + "</tbody></table>";
    const diag = rep.diagnosis || {};
    if (diag.available) {
      const held = diag.held_longer || {};
      html += "<div class='cards'>" +
        row("Operazioni al giorno (media)", diag.avg_per_day) +
        row("Durata mediana in posizione (min)", diag.hold_minutes_median) +
        row("Rientri entro 5 min", String(diag.reentry_under_5min) + "/" + String(diag.gaps_measured)) +
        row("Costo giro vs movimento mediano (x)", diag.cost_share_of_move) +
        row("Perdite che sarebbero vincenti da aperte piu a lungo", held.would_win == null ? NA : String(held.would_win) + "/" + String(held.checked_with_data) + " (" + String(held.granularity) + ", " + String(held.source || "") + ")") +
        "</div>";
    }
    const sc = rep.scaling_study || {};
    if (sc.available && sc.per_symbol) {
      const reached = sc.objective_85_reached;
      html += "<p class='muted'><strong>Obiettivo 85% (verifica BTC, dopo uscita a pezzi): " +
        (reached ? "raggiunto" : "NON raggiunto") + "</strong></p>";
      const cell = function (r, k) { return (!r || r[k] == null) ? NA : r[k]; };
      const lines = Object.keys(sc.per_symbol).map(function (sym) {
        const e = sc.per_symbol[sym];
        if (!e.available) return "<tr><td>" + esc(sym) + "</td><td>" + esc(e.round_trip_pct) + "%</td><td colspan='7'>non misurato: " + esc(e.reason || "") + "</td></tr>";
        return ["before", "after"].map(function (when) {
          const b = e[when] || {}; const sel = b.best_selection || {}; const ver = b.best_verification || {};
          return "<tr><td>" + esc(sym) + "</td><td>" + esc(e.round_trip_pct) + "%</td><td>" + (when === "after" ? "dopo" : "prima") +
            "</td><td>" + esc(cell(sel, "n")) + " opr., vincenti " + esc(cell(sel, "win_rate_pct")) + "%, atteso " + esc(cell(sel, "expectancy_pct")) + "%</td>" +
            "<td>" + esc(cell(ver, "n")) + " opr., vincenti " + esc(cell(ver, "win_rate_pct")) + "%</td>" +
            "<td>" + esc(cell(ver, "avg_win_pct")) + "%</td><td>" + esc(cell(ver, "avg_loss_pct")) + "%</td>" +
            "<td>" + esc(cell(ver, "win_loss_ratio")) + "</td><td>" + esc(cell(ver, "expectancy_pct")) + "%</td></tr>";
        }).join("");
      }).join("");
      html += "<table><thead><tr><th>Simbolo</th><th>Costo giro</th><th>Fase</th><th>Scelta</th><th>Verifica vincenti</th><th>Guad. medio ver.</th><th>Perd. media ver.</th><th>Rapporto</th><th>Atteso ver.</th></tr></thead><tbody>" + lines + "</tbody></table>";
    }
    const wf40 = rep.walkforward40 || {};
    if (wf40.available && wf40.per_symbol) {
      html += "<p class='muted'><strong>Obiettivo 85% con campione sufficiente (almeno 100 operazioni): " +
        (wf40.objective_85_reached_big_sample ? "raggiunto" : "NON raggiunto") + "</strong></p>";
      const c40 = function (r, k) { return (!r || r[k] == null) ? NA : r[k]; };
      const lines40 = Object.keys(wf40.per_symbol).map(function (sym) {
        const e = wf40.per_symbol[sym];
        if (!e.available) return "<tr><td>" + esc(sym) + "</td><td colspan='8'>non misurato: " + esc(e.reason || "") + "</td></tr>";
        const big = e.big_verification || {}; const r = big.result || {}; const oos = r.oos_from_2024 || {};
        return "<tr><td>" + esc(sym) + "</td><td>" + esc(e.round_trip_pct) + "%</td><td>" + esc(big.trades) + " opr. dal " + esc(big.start_used) +
          (big.enough_trades ? " (campione sufficiente)" : " (campione non sufficiente)") + "</td>" +
          "<td>" + esc(c40(r, "win_rate_pct")) + "% su " + esc(big.trades) + "</td>" +
          "<td>" + esc(c40(r, "avg_win_pct")) + "%</td><td>" + esc(c40(r, "avg_loss_pct")) + "%</td>" +
          "<td>" + esc(c40(r, "win_loss_ratio")) + "</td><td>" + esc(c40(r, "expectancy_pct")) + "%</td>" +
          "<td>" + esc(c40(oos, "win_rate_pct")) + "% su " + esc(r.oos_trades_2024) + "</td>" +
          "<td>" + esc(c40(oos, "expectancy_pct")) + "%</td></tr>";
      }).join("");
      html += "<table><thead><tr><th>Simbolo</th><th>Costo giro</th><th>Campione</th><th>Vincenti 2019+</th><th>Guad. medio</th><th>Perd. media</th><th>Rapporto</th><th>Atteso</th><th>Vincenti fuori campione</th><th>Atteso fuori campione</th></tr></thead><tbody>" + lines40 + "</tbody></table>";
    }
        const pf41 = rep.portfolio41 || {};
    if (pf41.available && pf41.portfolio) {
      const p41 = pf41.portfolio; const b41 = pf41.benchmark_5050 || {}; const e41 = pf41.euro_100 || {};
      const rej41 = Object.keys(pf41.rejected_counts || {}).map(function (k) { return k + ": " + pf41.rejected_counts[k]; }).join(", ");
      const by41 = Object.keys(pf41.accepted_by_symbol || {}).map(function (s) { return s + ": " + pf41.accepted_by_symbol[s] + " opr."; }).join(" · ");
      html += "<p class='muted'><strong>Portafoglio Blocco 41 (cinque simboli, regole dichiarate prima): " +
        esc(p41.win_rate_pct) + "% su " + esc(p41.n) + " opr., rendimento " + esc(p41.return_pct) + "%, caduta massima " +
        esc(p41.max_drawdown_pct) + "%.</strong> Accettate: " + esc(by41) + ". Rifiutate dalle regole: " + esc(rej41 || NA) + "</p>";
      html += "<table><thead><tr><th>Portafoglio 41</th><th>Numero vero</th><th>50/50 SPY/TLT (stesso periodo)</th></tr></thead><tbody>" +
        "<tr><td>Da 100 €</td><td>" + esc(p41.return_pct) + "% su " + esc(p41.n) + " opr.</td><td>" + esc(b41.end_eur == null ? NA : b41.end_eur + " € (" + b41.return_pct + "%)") + "</td></tr>" +
        "<tr><td>Caduta massima</td><td>" + esc(p41.max_drawdown_pct) + "%</td><td>" + esc(b41.max_drawdown_pct == null ? NA : b41.max_drawdown_pct + "%") + "</td></tr>" +
        "<tr><td>Guad. medio / perd. media</td><td>" + esc(p41.avg_win_pct) + "% / " + esc(p41.avg_loss_pct) + "%</td><td>non misurato</td></tr>" +
        "<tr><td>Conto in euro: dopo 100 opr. (rischio 1%)</td><td colspan='2'>" + esc(e41.left_eur == null ? NA : e41.left_eur + " €") + " (su " + esc(e41.measured_trades || NA) + " opr. misurate)</td></tr>" +
        "<tr><td>Se va male (100 € meno la caduta massima)</td><td colspan='2'>" + esc(e41.worst_case_eur == null ? NA : e41.worst_case_eur + " €") + "</td></tr>" +
        "</tbody></table>";
      const corr41 = pf41.correlation_full_period || {};
      const syms41 = pf41.symbols || [];
      if (syms41.length && Object.keys(corr41).length) {
        html += "<p class='muted'><strong>Correlazioni vere</strong>: " + syms41.map(function (s) {
          return esc(s); }).join(", ") + " — sopra 0,6 contano come una posizione sola; coppie raggruppate: " +
          esc(JSON.stringify(pf41.correlation_grouped_pairs_full_period || [])) + "</p>";
        html += "<table><thead><tr><th></th>" + syms41.map(function (s) { return "<th>" + esc(s) + "</th>"; }).join("") +
          "</tr></thead><tbody>" + syms41.map(function (a) {
            return "<tr><td><strong>" + esc(a) + "</strong></td>" + syms41.map(function (b) {
              const v = (corr41[a] || {})[b];
              return "<td class='num'>" + (v == null ? NA : esc(v)) + "</td>";
            }).join("") + "</tr>";
          }).join("") + "</tbody></table>";
      }
    }
    host.innerHTML = html;
  } catch (err) { host.textContent = "Registro " + NA + ": " + err; }
}
async function loadCosts(event) {
  if (event) event.preventDefault();
  const host = document.getElementById("costs-host"); if (!host) return false;
  const fee = document.getElementById("cost-fee").value;
  const slip = document.getElementById("cost-slip").value;
  const tax = document.getElementById("cost-tax").value;
  try {
    const rep = (await getJson("/api/costs?fee=" + encodeURIComponent(fee) + "&slip=" + encodeURIComponent(slip) + "&tax=" + encodeURIComponent(tax))).body;
    if (!rep.available) { host.textContent = rep.reason || "..."; return false; }
    const pc = function (v) { return v == null ? NA : num(v) + "%"; };
    let html = "<div class='muted'>fonte: " + esc(rep.source_file || "") + " - fuori campione " + esc(rep.oos_start || "") + " -&gt; " + esc(rep.oos_end || "") + "; costo dichiarato nel report: " + esc(rep.declared_cost_pct_per_side) + "% per lato; note: " + esc((rep.adopted || {}).method_note || "") + "</div>";
    html += "<table><thead><tr><th>motore</th><th>lordo misurato %</th><th>netto di commissioni e slippage %</th><th>imposta %</th><th>netto finale %</th><th>differenza lordo-netto (pp)</th></tr></thead><tbody>";
    html += (rep.rows || []).map(function (r) {
      return "<tr><td>" + esc(r.label) + (r.adopted ? " <span class='badge ok'>adottato</span>" : "") + "</td><td class='num'>" + pc(r.gross_measured_pct) + "</td><td class='num'>" + pc(r.net_of_costs_pct) + "</td><td class='num'>" + pc(r.tax_amount_pct) + "</td><td class='num'>" + pc(r.net_pct) + "</td><td class='num'>" + pc(r.cost_drag_pp) + "</td></tr>";
    }).join("");
    html += "</tbody></table><div class='muted'>" + esc(rep.note || "") + " " + esc((rep.adopted || {}).tax_note || "") + "</div>";
    host.innerHTML = html;
  } catch (err) { host.textContent = "Costi non disponibili: " + err; }
  return false;
}
async function loadNewsContext() {
  const host = document.getElementById("news-context-host"); if (!host) return;
  try {
    const rep = (await getJson("/api/news-context")).body;
    if (!rep.available) { host.textContent = rep.reason || "..."; return; }
    let html = "<div class='muted'>" + esc(rep.label || "") + " Controllo: " + esc(rep.fetched_at || "") + " - titoli visti: " + esc(rep.total_seen) + "</div>";
    const errs = Object.keys(rep.errors || {});
    if (errs.length) html += "<div class='muted'>fonti non riuscite: " + errs.map(function (k) { return esc(k) + ": " + esc(rep.errors[k]); }).join("; ") + "</div>";
    html += (rep.rows || []).map(function (r) {
      const items = (r.items || []).map(function (it) {
        return "<li>" + esc(it.title) + " <span class='muted'>(" + esc(it.source) + ", " + esc(it.date) + ")</span></li>";
      }).join("");
      return "<div><strong>" + esc(r.asset) + "</strong>" + (items ? "<ul>" + items + "</ul>" : " <span class='muted'>" + esc(r.note) + "</span>") + "</div>";
    }).join("");
    host.innerHTML = html;
  } catch (err) { host.textContent = "Notizie non disponibili: " + err; }
}
async function loadTransparency() {
  const host = document.getElementById("transparency-host"); if (!host) return;
  try {
    const rep = (await getJson("/api/transparency")).body;
    if (!rep.available) { host.textContent = rep.reason || "..."; return; }
    let html = "<table><thead><tr><th>Cosa dichiariamo</th><th>Come lo dimostriamo (prova)</th></tr></thead><tbody>";
    html += (rep.rows || []).map(function (r) {
      return "<tr><td>" + esc(r.claim) + "</td><td><code>" + esc(r.proof) + "</code></td></tr>";
    }).join("");
    html += "</tbody></table>";
    host.innerHTML = html;
  } catch (err) { host.textContent = "Trasparenza non disponibile: " + err; }
}
async function refresh() {
  initChartPointer();
  loadStrategies2(); loadLab26(); loadEngine29(); loadScanner51(false); loadDataSources(); loadExchanges(); loadHealth(); loadExtUniverse(); loadWfRegister(); loadGuardians(); loadSysHealth(); loadPositions(); loadAgent(); loadDecisionLog(); loadCharts(); loadLimitsView(); loadCosts(); loadNewsContext(); loadTransparency(); loadChart();
  const price = await getJson("/api/price");
  const p = price.body;
  document.getElementById("price").textContent = p.available ? num(p.price) + " " + p.quote : NA;
  document.getElementById("price-meta").textContent =
    "fonte: " + p.source + " - coppia " + p.pair + " - " + p.ts +
    (p.note ? " - " + p.note : "") +
    (Object.keys(p.errors || {}).length ? " - errori: " + JSON.stringify(p.errors) : "");
  const feedHost = document.getElementById("live-feed");
  if (feedHost) {
    try {
      const feed = (await getJson("/api/live-feed")).body;
      const latency = feed.latency_ms == null ? "non disponibile" : feed.latency_ms + " ms";
      if (feed.available) {
        feedHost.innerHTML = "<div class='ok'>connesso - " + esc(feed.pair) + "</div>" +
          "<div class='muted'>ultimo tick " + esc(feed.received_at || NA) +
          " - exchange " + esc(feed.exchange_ts || NA) +
          " - latenza " + latency + " (" + esc(feed.latency_note) + ")</div>";
      } else {
        feedHost.innerHTML = "<div class='warn'>feed " + esc(feed.state || "?") +
          " - il prezzo sopra arriva da REST</div>" +
          "<div class='muted'>ultimo tick " + esc(feed.received_at || NA) +
          " - tentativi " + esc(feed.attempts) +
          " - prossimo tentativo tra " + esc(feed.next_delay_s) + " s" +
          (feed.last_error ? " - ultimo errore " + esc(feed.last_error) : "") + "</div>";
      }
    } catch (err) { feedHost.textContent = "non disponibile: " + err; }
  }

  const updated = document.getElementById("updated-at");
  if (updated) updated.textContent = new Date().toISOString();
  const risk = (await getJson("/api/risk")).body;
  drawBars(document.getElementById("risk-bars"), (await getJson("/api/risk-bars")).body);
  const halted = risk.halted
    ? '<div class="bad">HALTED: ' + esc(risk.halt_reason || "no reason stored") + "</div>"
    : (risk.paused
        ? '<div class="warn">entries blocked: the session is paused</div>'
        : '<div class="ok">ingressi permessi</div>');
  const staleNote = risk.state_stale
    ? '<div class="warn">state file from ' + esc(risk.state_day || "?") +
      ": these values may belong to another run</div>"
    : "";
  document.getElementById("risk").innerHTML =
    staleNote + "<table>" +
    "<tr><th>equity</th><td>" + (risk.available ? num(risk.equity) + " USD" : NA) + "</td></tr>" +
    "<tr><th>peak</th><td>" + (risk.peak_equity == null ? NA : num(risk.peak_equity)) + "</td></tr>" +
    "<tr><th>drawdown</th><td>" + pct(risk.drawdown_pct) + " / limit " + pct(risk.drawdown_limit_pct) + "</td></tr>" +
    "<tr><th>daily loss</th><td>" + pct(risk.daily_loss_pct) + " / limit " + pct(risk.daily_limit_pct) + "</td></tr>" +
    "<tr><th>paused</th><td>" + (risk.paused ? "yes" : "no") + "</td></tr>" +
    "</table>" + halted;

  const regime = (await getJson("/api/regime")).body;
  document.getElementById("regime").innerHTML = regime.available
    ? "<table>" +
      "<tr><th>state</th><td class='" + (regime.label === "calmo" ? "ok" : "warn") + "'>" + esc(regime.label) + "</td></tr>" +
      "<tr><th>regime</th><td>" + esc(regime.regime || NA) + "</td></tr>" +
      "<tr><th>reason</th><td>" + esc(regime.reason || NA) + "</td></tr>" +
      "<tr><th>vs MA50</th><td>" + pct(regime.ma50_pct) + "</td></tr>" +
      "<tr><th>vs MA200</th><td>" + pct(regime.ma200_pct) + "</td></tr>" +
      "<tr><th>volume ratio</th><td>" + num(regime.volume_ratio) + "</td></tr>" +
      "<tr><th>ATR</th><td>" + num(regime.atr_pct) + " %</td></tr>" +
      "<tr><th>candle width</th><td>" + num(regime.range_pct) + " %</td></tr>" +
      "<tr><th>ADX</th><td>" + num(regime.adx) + "</td></tr>" +
      "<tr><th>limits</th><td class='muted'>ATR " + num(regime.limits.atr_pct_max) +
      " / width " + num(regime.limits.range_pct_max) + " / ADX " + num(regime.limits.adx_max) + "</td></tr>" +
      "</table><div class='muted'>candle " + esc(regime.candle) + " - updated " + esc(regime.updated_at || NA) + "</div>"
    : NA + ": " + esc(regime.reason);

  const trends = (await getJson("/api/trends")).body;
  if (!trends.available) {
    document.getElementById("trends").innerHTML = NA + ": " + esc(trends.reason) +
      " (attempted " + esc(trends.ts || "n/a") + ")";
  } else {
    const v = trends.variations_pct;
    const rs = trends.relative_strength || {};
    const rc = trends.regime_changes_24h || {};
    document.getElementById("trends").innerHTML = "<table>" +
      "<tr><th>variation 1h</th><td>" + pct(v["1h"] && v["1h"].pct) + "</td></tr>" +
      "<tr><th>variation 24h</th><td>" + pct(v["24h"] && v["24h"].pct) + "</td></tr>" +
      "<tr><th>variation 7d</th><td>" + pct(v["7d"] && v["7d"].pct) + "</td></tr>" +
      "<tr><th>distance MA20</th><td>" + pct(trends.distance_ma20_pct.pct) + "</td></tr>" +
      "<tr><th>distance MA50</th><td>" + pct(trends.distance_ma50_pct.pct) + "</td></tr>" +
      "<tr><th>realised volatility 24h</th><td>" + pct(trends.realized_volatility_24h_pct.pct) + "</td></tr>" +
      "<tr><th>BTC vs ETH 24h (spread)</th><td>" + pct(rs.available ? rs.spread_pct : null) +
        (rs.available ? "" : " - " + esc(rs.reason || NA)) + "</td></tr>" +
      "<tr><th>regime changes 24h</th><td>" + (rc.available ? rc.count : NA) + "</td></tr>" +
      "</table><div class='muted'>as of " + esc(trends.as_of) + " - source " + esc(trends.source) + "</div>" +
      (rc.changes && rc.changes.length
        ? "<ul>" + rc.changes.map(c => "<li>" + esc(c.ts) + ": " + esc(c.from) + " -\\u003e " +
            esc(c.to) + "</li>").join("") + "</ul>"
        : "");
  }

  const ctx = (await getJson("/api/context")).body;
  const rows = (ctx.sources || []).map(s => {
    const v = s.value || {};
    let shown;
    if (s.name.indexOf("Fear") >= 0) {
      shown = s.available ? num(v.value, 0) + " (" + esc(v.classification) + ")" : NA;
    } else if (s.name.indexOf("Global") >= 0) {
      shown = s.available
        ? "BTC " + pct(v.btc_dominance_pct) + " - total " +
          (v.total_market_cap_usd == null ? NA : "$" + Number(v.total_market_cap_usd).toLocaleString("en-US", {maximumFractionDigits: 0}))
        : NA;
    } else {
      shown = s.available
        ? "funding " + (v.funding_rate == null ? NA : Number(v.funding_rate).toExponential(2)) +
          " - OI " + (v.open_interest_usd == null ? (v.open_interest_contracts == null ? NA : v.open_interest_contracts + " contracts")
            : "$" + Number(v.open_interest_usd).toLocaleString("en-US", {maximumFractionDigits: 0}))
        : NA;
    }
    return "<tr><th>" + esc(s.name) + "</th><td class='" + statusClass(s.status) + "'>" +
      esc(s.status) + "</td><td>" + shown + "</td>" +
      "<td class='muted'>" + esc(s.fetched_at) + " - " + num(s.latency_ms, 0) + " ms</td>" +
      (s.reason ? "<td class='bad'>" + esc(s.reason) + "</td>" : "<td></td>") + "</tr>";
  }).join("");
  document.getElementById("context").innerHTML = ctx.available
    ? "<table><tr><th>fonte</th><th>stato</th><th>valore</th><th>letto alle (UTC) - latenza</th><th></th></tr>" + rows + "</table>"
    : NA + " - " + esc(ctx.note || "");
  const note = (await getJson("/api/context-note")).body;
  document.getElementById("context-note").textContent = note.text || "";

  const sup = (await getJson("/api/supervisor")).body;
  document.getElementById("supervisor").innerHTML = "<table>" +
    "<tr><th>processo</th><td>" + (sup.running ? "in esecuzione (PID " + sup.pid + ")" : "non in esecuzione") + "</td></tr>" +
    "<tr><th>riavvii ultima ora</th><td>" + sup.restarts_last_hour + " / " + sup.max_restarts_per_hour + "</td></tr>" +
    "<tr><th>fermato del tutto</th><td>" + (sup.stopped_forever ? "si" : "no") +
    (sup.reason ? " - " + esc(sup.reason) : "") + "</td></tr>" +
    "</table>" + (sup.last_events && sup.last_events.length
      ? "<ul>" + sup.last_events.map(e => "<li>" + esc(e.ts) + " " + esc(e.event) +
          " - " + esc(e.reason || "") + "</li>").join("") + "</ul>"
      : "<div class='muted'>nessun evento del supervisore</div>");

  const session = (await getJson("/api/status")).body;
  document.getElementById("session").innerHTML =
    "<table>" +
    "<tr><th>processo</th><td>" + (session.running ? "in esecuzione (PID " + session.pid + ")" : "non in esecuzione") + "</td></tr>" +
    "<tr><th>in pausa</th><td>" + (session.paused ? "si" : "no") + "</td></tr>" +
    "<tr><th>motivo</th><td>" + esc(session.reason || NA) + "</td></tr>" +
    "</table>";

  const registry = (await getJson("/api/registry")).body;
  document.getElementById("events").innerHTML = registry.protection_events.length
    ? "<table><tr><th>ora</th><th>coppia</th><th>limite</th><th>motivo</th></tr>" +
      registry.protection_events.map(r => "<tr><td>" + esc(r.ts) + "</td><td>" + esc(r.pair) +
        "</td><td>" + esc(r.limit_name) + "</td><td>" + esc(r.reason) + "</td></tr>").join("") + "</table>"
    : NA + (registry.available ? " (nessun rifiuto registrato)" : ": " + esc(registry.reason));
  document.getElementById("decisions").innerHTML = registry.decisions.length
    ? "<table><tr><th>ora</th><th>coppia</th><th>segnale</th><th>prezzo</th><th>motivo</th></tr>" +
      registry.decisions.map(r => "<tr><td>" + esc(r.ts) + "</td><td>" + esc(r.pair) + "</td><td>" +
        esc(r.signal) + "</td><td>" + num(r.price) + "</td><td>" + esc(r.reason) + "</td></tr>").join("") + "</table>"
    : NA + (registry.available ? " (nessuna decisione per ora)" : ": " + esc(registry.reason) +
      ` <button onclick='alert("` + esc((registry.explain || "").replace(/'/g, "")) + `")'>Spiega</button>`);

  const news = (await getJson("/api/news")).body;
  document.getElementById("news").innerHTML = news.items.length
    ? "<ul>" + news.items.map(item => "<li><a href='" + esc(item.link) + "' target='_blank' rel='noreferrer'>" +
        esc(item.title) + "</a><div class='muted'>" + esc(item.source) + " - " + esc(item.date) + "</div></li>").join("") + "</ul>"
    : NA + (Object.keys(news.errors || {}).length ? " (" + JSON.stringify(news.errors) + ")" : "");
  document.getElementById("news-meta").textContent = "last update: " + esc(news.fetched_at || NA);

  const sentiment = (await getJson("/api/sentiment")).body;
  const sentNews = sentiment.news || {};
  document.getElementById("sentiment").innerHTML = sentiment.available
    ? "<table>" +
      "<tr><th>score</th><td>" + num(sentiment.score, 2) + " in [-1, +1]</td></tr>" +
      "<tr><th>explanation</th><td>" + esc(sentiment.explanation || NA) + "</td></tr>" +
      "<tr><th>Fear &amp; Greed</th><td>" + num(sentiment.fear_greed, 0) + "</td></tr>" +
      "<tr><th>very negative news 24h</th><td>" + (sentNews.negative_24h == null ? NA : sentNews.negative_24h + " / " + sentNews.items_24h) + "</td></tr>" +
      "<tr><th>rule</th><td class='muted'>" + esc(sentiment.rule || NA) + "</td></tr>" +
      "</table><div class='muted'>updated " + esc(sentiment.updated_at || NA) + " - news at " + esc(sentiment.news_fetched_at || NA) + " - Fear &amp; Greed at " + esc(sentiment.fear_greed_fetched_at || NA) + "</div>"
    : NA + " - " + esc(sentiment.explanation || "sentiment unavailable");

  const mEvents = (await getJson("/api/market-events")).body;
  document.getElementById("market-events").innerHTML = mEvents.available
    ? "<table><tr><th>event</th><th>date</th><th>type</th><th>max fall</th><th>days to trough</th><th>days to recovery</th><th>vol 30d before</th><th>vol 30d after</th><th>extreme</th></tr>" +
      mEvents.events.map(e => "<tr><td>" + esc(e.name) + "</td><td>" + esc(e.date) + "</td><td>" + esc(e.kind) +
        "</td><td>" + (typeof e.max_drawdown_pct === "number" ? pct(e.max_drawdown_pct) : esc(e.max_drawdown_pct)) +
        "</td><td>" + esc(e.days_to_trough) + "</td><td>" + esc(e.days_to_recovery) +
        "</td><td>" + esc(e.volatility_before_pct) + "</td><td>" + esc(e.volatility_after_pct) +
        "</td><td>" + (e.extreme ? "yes" : "no") + "</td></tr>").join("") +
      "</table><div class='muted'>" + esc(mEvents.extreme_rule || "") + " - updated " + esc(mEvents.updated_at || NA) + "</div>"
    : NA + " - no daily candles for the measurement";

  drawHistory();
}
async function act(name) {
  const out = document.getElementById("out");
  const token = document.getElementById("token").value.trim() || localStorage.getItem("nottra-token") || "";
  out.textContent = "running: nottra-quant " + name + " ...";
  const response = await fetch("/api/action", {
    method: "POST",
    headers: {"Content-Type": "application/json", "X-Nottra-Token": token},
    body: JSON.stringify({action: name})
  });
  const data = await response.json();
  out.textContent = "$ nottra-quant " + name + "\\nexit " + (data.code == null ? response.status : data.code) +
    "\\n" + (data.output || data.error || "");
  refresh();
}
document.getElementById("token").value = localStorage.getItem("nottra-token") || "";

async function loadExchanges() {
  const sel = document.getElementById("exch-select"); if (!sel) return;
  try {
    const body = (await getJson("/api/exchanges")).body;
    sel.innerHTML = (body.exchanges || []).map(function (n) {
      return "<option value='" + esc(n) + "'>" + esc(n) + "</option>";
    }).join("");
  } catch (err) { sel.innerHTML = "<option value=''>non disponibile</option>"; }
}
async function probeExchange(ev) {
  if (ev) ev.preventDefault();
  const out = document.getElementById("exch-out");
  const keyEl = document.getElementById("exch-key");
  const secretEl = document.getElementById("exch-secret");
  const body = {
    exchange: document.getElementById("exch-select").value,
    key: keyEl.value.trim(), secret: secretEl.value.trim()
  };
  keyEl.value = ""; secretEl.value = "";
  if (out) out.textContent = "provo il collegamento (solo lettura saldo, nessun ordine)...";
  try {
    const data = await postJson("/api/exchange-probe", body);
    if (out) out.innerHTML = (data.ok ? "<span class='okmsg'>" : "<span class='errmsg'>") + esc(data.message || "") + "</span>" +
      (data.balance ? " saldo: " + esc(JSON.stringify(data.balance)) : "");
  } catch (err) {
    if (out) out.innerHTML = "<span class='errmsg'>" + esc(err.message || String(err)) + "</span>";
  }
}
async function setMode(mode) {
  const out = document.getElementById("mode-out");
  const confirmEl = document.getElementById("mode-confirm");
  const body = {mode: mode, confirm_text: confirmEl ? confirmEl.value : ""};
  if (mode === "live" && !confirm(body.confirm_text)) {
    if (out) out.textContent = "live non attivato: conferma annullata";
    return;
  }
  try {
    const data = await postJson("/api/mode-switch", body);
    if (out) out.textContent = "modo: " + esc(data.mode || mode) + " — " + esc(data.reason || "");
    confirmEl.value = "";
    loadMode();
  } catch (err) {
    if (out) out.textContent = "non cambiato: " + esc(err.message || String(err));
  }
}
async function loadMode() {
  const host = document.getElementById("mode-banner"); if (!host) return;
  try {
    const m = (await getJson("/api/mode")).body;
    const live = m.mode === "live";
    host.className = live ? "mode-live" : "mode-paper";
    host.textContent = live
      ? "LIVE — soldi veri. Blocchi: " + ((m.blockers || []).join("; ") || "nessuno")
      : "PAPER — simulazione, nessun ordine reale";
  } catch (err) { host.textContent = "modalita: non leggibile — " + err; }
}

function statoCards(s, risk) {
  const host = document.getElementById("stato-cards"); if (!host) return;
  const live = s.mode === "live";
  const eq = s.equity == null ? "non misurato" : num(s.equity, 2);
  const dl = risk && risk.daily_loss_pct != null ? pct(risk.daily_loss_pct) : "non misurato";
  const lim = risk && risk.daily_limit_pct != null ? pct(risk.daily_limit_pct) : "non disponibile";
  const prot = risk && risk.halted ? "STOP attivo: " + esc(risk.halt_reason || "") : "attive";
  const card = function (label, value, sub, cls) {
    return "<div class='card'><div class='label'>" + esc(label) + "</div><div class='value " + (cls || "") + "'>" + value + "</div><div class='sub'>" + esc(sub || "") + "</div></div>";
  };
  host.innerHTML =
    card(live ? "Modalita" : "Modalita", live ? "LIVE — soldi veri" : "PAPER — simulazione", live ? "nessun ordine reale senza i blocchi superati" : "nessun ordine reale", live ? "bad" : "ok") +
    card("Patrimonio", esc(eq), "letto alle " + esc(s.equity_read_at || s.read_at || NA)) +
    card("Perdita di oggi", esc(dl), "limite " + esc(lim)) +
    card("Protezioni", prot, "possono solo fermare o ridurre, mai aprire");
}
async function loadStatoCards() {
  try {
    const s = (await getJson("/api/status-page")).body;
    let risk = null;
    try { risk = (await getJson("/api/risk")).body; } catch (e) { risk = null; }
    statoCards(s, risk);
  } catch (err) { const h = document.getElementById("stato-cards"); if (h) h.textContent = NA + ": " + err; }
}
async function loadStato() {
  const host = document.getElementById("stato"); if (!host) return;
  try {
    const s = (await getJson("/api/status-page")).body;
    const v = function (x) { return x && x.value_pct != null ? pct(x.value_pct) + " (base " + esc(x.base_ts || NA) + ")" : "non misurato"; };
    const price = s.price || {};
    const priceLine = price.available
      ? "BTC/USD " + num(price.price) + " - fonte " + esc(price.source || NA) + " - letto " + esc(price.ts || NA)
      : "prezzo: non disponibile - " + esc(price.reason || price.feed_note || NA);
    const posRows = (s.positions || []).map(function (x) {
      return "<tr><td>" + esc(x.pair) + "</td><td>" + num(x.entry_price) + "</td><td>" + num(x.current_price) +
        "</td><td>" + pct(x.pnl_pct) + "</td><td>" + pct(x.distance_stop_pct) + "</td><td>" + pct(x.distance_target_pct) +
        "</td><td>" + esc(x.read_at || "") + "</td></tr>";
    }).join("");
    host.innerHTML = "<table><thead><tr><th>voce</th><th>valore</th><th>letto alle</th></tr></thead><tbody>" +
      "<tr><td>patrimonio ora</td><td>" + (s.equity == null ? "non misurato" : num(s.equity, 2)) + "</td><td>" + esc(s.equity_read_at || s.read_at || NA) + "</td></tr>" +
      "<tr><td>variazione oggi</td><td>" + v(s.variation_today) + "</td><td>" + esc(s.read_at) + "</td></tr>" +
      "<tr><td>variazione settimana</td><td>" + v(s.variation_week) + "</td><td>" + esc(s.read_at) + "</td></tr>" +
      "<tr><td>variazione mese</td><td>" + v(s.variation_month) + "</td><td>" + esc(s.read_at) + "</td></tr>" +
      "<tr><td>prezzo</td><td colspan='2'>" + esc(priceLine) + "</td></tr></tbody></table>" +
      (s.positions_available === false ? "<div class='muted'>posizioni: " + esc(s.positions_reason || NA) + "</div>" :
        (posRows ? "<table><thead><tr><th>pair</th><th>entrata</th><th>ora</th><th>P/L</th><th>distanza stop</th><th>distanza target</th><th>letto alle</th></tr></thead><tbody>" + posRows + "</tbody></table>" : "<div>nessuna posizione aperta (misurato)</div>"));
  } catch (err) { host.textContent = NA + ": " + err; }
}
async function loadActivity() {
  const host = document.getElementById("activity"); if (!host) return;
  try {
    const a = (await getJson("/api/activity?limit=50")).body;
    if (!a.available) { host.textContent = esc(a.reason || NA); return; }
    host.innerHTML = "<table><thead><tr><th>ora</th><th>pair</th><th>segnale</th><th>motivo</th></tr></thead><tbody>" +
      (a.records || []).map(function (r) {
        return "<tr><td>" + esc(String(r.ts).slice(0, 19)) + "</td><td>" + esc(r.pair) + "</td><td>" + esc(r.signal) + "</td><td>" + esc(r.reason_it || r.reason || "") + "</td></tr>";
      }).join("") + "</tbody></table>";
  } catch (err) { host.textContent = NA + ": " + err; }
}
async function loadProtectionSwitches() {
  const host = document.getElementById("protection-switches"); if (!host) return;
  try {
    const p = (await getJson("/api/protection-switches")).body;
    host.innerHTML = "<div>protezioni: " + (p.switches || []).map(function (x) {
      return esc(x.name) + " " + (x.on ? "attiva" : "SPENTA") +
        " <button data-protection=\'" + esc(x.name) + "\' data-on=\'" + (!x.on) + "\'>" + (x.on ? "spegni" : "accendi") + "</button>";
    }).join(" - ") + "</div>";
  } catch (err) { host.textContent = NA + ": " + err; }
}
async function toggleProtection(name, on) {
  try { await postJson("/api/protection-switch", {name: name, on: on}); } catch (err) { /* shown below */ }
  loadProtectionSwitches();
}
async function toggleAntiLoss(name, on) {
  try { await postJson("/api/antiloss-switch", {name: name, on: on}); } catch (err) { /* shown below */ }
  loadAntiLoss();
}
function _alPct(value) {
  if (value == null) return "non misurato";
  return String(Number(value).toFixed(4)).replace(".", ",") + "%";
}
async function loadAntiLoss() {
  const host = document.getElementById("antiloss-host"); if (!host) return;
  try {
    const d = (await getJson("/api/antiloss")).body;
    if (!d.available) { host.textContent = NA + ": " + (d.reason || "config assente"); return; }
    const reg = d.regime || {};
    const st = d.state || {};
    const last = st.last_decision || {};
    const rep = d.report || {};
    const before = rep.before || null;
    const after = rep.after || null;
    const surv = rep.survival || {};
    const chosen = rep.chosen || null;
    const fees = rep.fees || null;
    const horizons = rep.horizons || [];
    const nonMeasured = rep.non_measured || [];
    const maxCost = rep.max_cost || null;
    const isB50 = rep.block === 50;
    const exits = rep.exits || d.exits || [];
    const marketsRows = rep.final_table || [];
    const sourceB50 = rep.source || null;
    const splitB50 = rep.split || null;
    const gridB50 = rep.grid || null;
    const portfolioB50 = rep.portfolio || null;
    const worstB50 = rep.worst_losing_streak || null;
    let html = "";
    if (rep.default_horizon || d.default_horizon) {
      html += "<div class='al-box ok'><strong>Orizzonte predefinito agente: " + esc(rep.default_horizon || d.default_horizon) + "</strong> - " + esc(rep.default_horizon_reason || d.default_horizon_reason || "non misurato") +
        (isB50 ? "<br><span class='muted'>Configurazione uscite e motivo: nel riquadro Block 50 qui sotto.</span>" : (chosen ? "<br><span class='muted'>Mercato fee: " + esc(chosen.market_label || "") + ", " + esc(num(chosen.fee_taker_pct, 2)) + "% taker per lato = " + esc(num(chosen.fee_roundtrip_pct, 2)) + "% andata/ritorno; ATR medio " + esc(num(chosen.atr_mean_pct, 4)) + "%, costo totale " + esc(num(chosen.total_cost_pct, 4)) + "%, soglia 3x " + esc(num(chosen.threshold_pct, 4)) + "%.</span>" : "")) + "</div>";
    }
    if (isB50 && chosen) {
      html += "<div class='al-box ok'><strong>Configurazione uscite scelta (Block 50): " + esc(chosen.label || "non misurato") + "</strong> - " + esc(chosen.reason || rep.exit_config_reason || "non misurato") + "</div>";
    }
    if (isB50 && sourceB50 && sourceB50.period) {
      html += "<div class='al-box'><strong>Dati reali:</strong> " + esc(sourceB50.exchange || "Coinbase Exchange") + " candele 1h, " + esc(sourceB50.period.rows_per_market) + " candele per mercato dal " + esc(sourceB50.period.first) + " al " + esc(sourceB50.period.last) + " (" + esc(sourceB50.period.days) + " giorni), 5 mercati." +
        (splitB50 ? " <br><span class='muted'>Primi 70%: " + esc(splitB50.train_rows) + " candele (" + esc((splitB50.train_period || {}).first || "") + " .. " + esc((splitB50.train_period || {}).last || "") + ") per scegliere i parametri; ultimo 30%: " + esc(splitB50.test_rows) + " candele (" + esc((splitB50.test_period || {}).first || "") + " .. " + esc((splitB50.test_period || {}).last || "") + ") solo per misurare." + (gridB50 ? " Griglia: " + esc(gridB50.combinations) + " combinazioni." : "") + "</span>" : "") + "</div>";
    }
    if (fees && fees.markets && fees.markets.length) {
      html += "<h3 style='margin:12px 0 4px;font-size:15px'>Fee ufficiali per mercato (Coinbase Advanced, livello base; lette " + esc(fees.read_at || "") + ")</h3>" +
        "<table><thead><tr><th>Mercato</th><th>Maker</th><th>Taker</th><th>Andata/ritorno taker</th><th>Fonte ufficiale</th></tr></thead><tbody>" +
        fees.markets.map(function (f) {
          return "<tr><td>" + esc(f.label) + "</td><td>" + esc(num(f.maker_pct, 2)) + "%</td><td>" + esc(num(f.taker_pct, 2)) + "%</td><td>" + esc(num(f.roundtrip_taker_pct, 2)) + "%</td><td><a target='_blank' rel='noopener' href='" + esc(f.source_url) + "'>fonte ufficiale Coinbase</a></td></tr>";
        }).join("") + "</tbody></table>" +
        "<p class='muted'>" + esc(fees.note || "") + "</p>";
    }
    html += "<div class='al-box " + (reg.blocked ? "bad" : "ok") + "'><strong>Regime ora: " + esc(reg.label || "non misurato") + "</strong> - " + esc(reg.decision || "non misurato") +
      "<br><span class='muted'>ADX " + num(reg.adx) + " (soglia " + num((reg.thresholds || {}).adx_min) + ") · range " + num(reg.range_pct, 4) + "% (soglia " + num((reg.thresholds || {}).range_min_pct, 4) + "%) · ATR " + num(reg.atr_pct, 4) + "%. Chi decide: " + esc(reg.decider || NA) + ". Candela " + esc(reg.candle || NA) + " · fonte " + esc(reg.source || NA) + "</span></div>";
    html += "<div class='al-box " + (last.allowed ? "ok" : "bad") + "'><strong>Ultima decisione: " + (last.allowed ? "INGRESSO PERMESSO" : "NON ENTRO") + "</strong><br>" + esc(last.reason || "nessuna decisione registrata") +
      "<br><span class='muted'>Regola che lo ha fermato: " + esc(last.rule_label || last.blocked_by || "nessuna") + " · ora " + esc(last.ts || NA) + "</span></div>";
    if (st.portfolio_stop_active) html += "<div class='al-box bad'><strong>" + esc(st.portfolio_stop_reason || "STOP DI PORTAFOGLIO ATTIVO") + "</strong></div>";
    if (st.streak_stop_active) html += "<div class='al-box bad'><strong>" + esc(st.streak_stop_reason || "BLOCCO PERDITE ATTIVO") + "</strong></div>";
    html += "<table><thead><tr><th>Regola</th><th>Interruttore</th><th>Valore attuale</th><th>Perche</th></tr></thead><tbody>" + (d.rules || []).map(function (r) {
      return "<tr><td>" + esc(r.label) + "</td><td>" + (r.on ? "attiva" : "<strong>SPENTA</strong>") + " <button data-antiloss='" + esc(r.name) + "' data-on='" + (!r.on) + "'>" + (r.on ? "spegni" : "accendi") + "</button></td><td>" + esc(r.value) + "</td><td class='muted'>" + esc(r.why) + "</td></tr>";
    }).join("") + "</tbody></table>";
    if (exits && exits.length) {
      html += "<h3 style='margin:12px 0 4px;font-size:15px'>Uscite: ognuna con il suo interruttore</h3>" +
        "<table><thead><tr><th>Uscita</th><th>Interruttore</th><th>Valore attuale</th><th>Perche</th></tr></thead><tbody>" +
        exits.map(function (r) {
          return "<tr><td>" + esc(r.label) + "</td><td>" + (r.on ? "attiva" : "<strong>SPENTA</strong>") + " <button data-antiloss='" + esc(r.name) + "' data-on='" + (!r.on) + "'>" + (r.on ? "spegni" : "accendi") + "</button></td><td>" + esc(r.value) + "</td><td class='muted'>" + esc(r.why) + "</td></tr>";
        }).join("") + "</tbody></table>";
    }
    if (isB50) {
      html += "<h3 style='margin:12px 0 4px;font-size:15px'>Tabella per mercato (fuori campione, ultimo 30%; dentro = rendimento primo 70%)</h3>" +
        "<table><thead><tr><th>Mercato</th><th>Operazioni</th><th>Vincenti</th><th>Guadagno medio</th><th>Perdita media</th><th>Profit factor</th><th>Guadagno medio USD/op</th><th>Calo massimo</th><th>Rendimento</th><th>Dentro 70%</th></tr></thead><tbody>" +
        marketsRows.map(function (r) {
          if (!r.measured) {
            return "<tr><td>" + esc(r.market) + "</td><td>0</td><td colspan='7'>non misurato (0 operazioni)</td><td>" + esc(_alPct(r.in_sample_return_pct)) + "</td></tr>";
          }
          return "<tr><td>" + esc(r.market) + "</td><td>" + esc(r.operations) + "</td><td>" + esc(r.win_rate_text || "non misurato") + "</td><td>" + esc(_alPct(r.avg_win_pct)) + "</td><td>" + esc(_alPct(r.avg_loss_pct)) + "</td><td>" + esc(r.profit_factor_text || "non misurato") + "</td><td>" + esc(num(r.avg_trade_usd, 4)) + " USD</td><td>" + esc(_alPct(r.max_drawdown_pct)) + "</td><td>" + esc(_alPct(r.return_pct)) + "</td><td>" + esc(_alPct(r.in_sample_return_pct)) + "</td></tr>";
        }).join("") + "</tbody></table>";
      if (nonMeasured.length) html += "<p class='muted'>Non misurato (0 operazioni fuori campione): " + nonMeasured.map(function (x) { return esc(x.market); }).join(", ") + ".</p>";
      const marketDetails = rep.markets || {};
      const diffParts = Object.keys(marketDetails).filter(function (k) { return marketDetails[k] && marketDetails[k].difference && marketDetails[k].difference.very_different; }).map(function (k) { return k + ": " + (marketDetails[k].difference.difference_note || ""); });
      if (diffParts.length) html += "<p class='muted'>Dentro/fuori per mercato, molto diversi: " + esc(diffParts.join("; ")) + ".</p>";
      if (chosen && chosen.difference) {
        const ci = chosen.in_sample || {};
        const co = chosen.out_of_sample || {};
        html += "<div class='al-box'><strong>Dentro / fuori campione (portafoglio):</strong> " + esc(chosen.difference.difference_note || "non misurato") +
          "<br><span class='muted'>Dentro: " + esc(ci.operations != null ? ci.operations : "non misurato") + " operazioni, rendimento " + esc(_alPct(ci.return_pct)) + ", calo " + esc(_alPct(ci.max_drawdown_pct)) + "; fuori: " + esc(co.operations != null ? co.operations : "non misurato") + " operazioni, rendimento " + esc(_alPct(co.return_pct)) + ", calo " + esc(_alPct(co.max_drawdown_pct)) + ".</span></div>";
      }
      if (portfolioB50) {
        const pm = portfolioB50.out_of_sample || {};
        const best = portfolioB50.best_single_market_out_of_sample || null;
        const bm = best ? (best.metrics || {}) : {};
        const val = function (m, key, kind) { if (!m) return "non misurato"; const v = m[key]; if (v == null) return "non misurato"; if (kind === "pct") return _alPct(v); if (kind === "usd") return num(v, 4) + " USD"; return String(v); };
        html += "<h3 style='margin:12px 0 4px;font-size:15px'>Portafoglio 5 mercati contro singolo mercato migliore (fuori campione)</h3>" +
          "<table><thead><tr><th>Misura</th><th>Portafoglio 5 mercati</th><th>Miglior singolo mercato</th></tr></thead><tbody>" +
          "<tr><td>Mercato</td><td>5 mercati insieme</td><td>" + esc(best ? best.market : "non misurato") + "</td></tr>" +
          "<tr><td>Operazioni</td><td>" + esc(pm.operations != null ? pm.operations : "non misurato") + "</td><td>" + esc(best && bm.operations != null ? bm.operations : "non misurato") + "</td></tr>" +
          "<tr><td>Vincenti</td><td>" + esc(pm.win_rate_text || "non misurato") + "</td><td>" + esc(best ? (bm.win_rate_text || "non misurato") : "non misurato") + "</td></tr>" +
          "<tr><td>Guadagno medio</td><td>" + esc(val(pm, "avg_win_pct", "pct")) + "</td><td>" + esc(best ? val(bm, "avg_win_pct", "pct") : "non misurato") + "</td></tr>" +
          "<tr><td>Perdita media</td><td>" + esc(val(pm, "avg_loss_pct", "pct")) + "</td><td>" + esc(best ? val(bm, "avg_loss_pct", "pct") : "non misurato") + "</td></tr>" +
          "<tr><td>Profit factor</td><td>" + esc(pm.profit_factor_text || "non misurato") + "</td><td>" + esc(best ? (bm.profit_factor_text || "non misurato") : "non misurato") + "</td></tr>" +
          "<tr><td>Guadagno medio USD/op</td><td>" + esc(val(pm, "avg_trade_usd", "usd")) + "</td><td>" + esc(best ? val(bm, "avg_trade_usd", "usd") : "non misurato") + "</td></tr>" +
          "<tr><td>Calo massimo</td><td>" + esc(val(pm, "max_drawdown_pct", "pct")) + "</td><td>" + esc(best ? val(bm, "max_drawdown_pct", "pct") : "non misurato") + "</td></tr>" +
          "<tr><td>Rendimento</td><td>" + esc(val(pm, "return_pct", "pct")) + "</td><td>" + esc(best ? val(bm, "return_pct", "pct") : "non misurato") + "</td></tr>" +
          "</tbody></table><p><strong>Risposta:</strong> " + esc(portfolioB50.note || "non misurato") + ".</p>";
        if (portfolioB50.vs_best_single_in_sample) {
          const vis = portfolioB50.vs_best_single_in_sample;
          html += "<p class='muted'>Dentro campione: " + esc(vis.note || "non misurato") + " (" + esc(vis.portfolio_return_pct != null ? _alPct(vis.portfolio_return_pct) : "non misurato") + " contro " + esc(vis.best_market || "non misurato") + " " + esc(vis.best_return_pct != null ? _alPct(vis.best_return_pct) : "non misurato") + ").</p>";
        }
      }
      if (before && after) {
        html += "<h3 style='margin:12px 0 4px;font-size:15px'>Prima / dopo (portafoglio 5 mercati, ultimo 30%, 1000 USD condivisi)</h3>" +
          "<table><thead><tr><th>Misura</th><th>Prima (nessuna regola, uscite vecchie)</th><th>Dopo (configurazione scelta)</th></tr></thead><tbody>" +
          "<tr><td>Operazioni</td><td>" + esc(before.operations) + "</td><td>" + esc(after.operations) + "</td></tr>" +
          "<tr><td>Vincenti</td><td>" + esc(before.win_rate_text || "non misurato") + "</td><td>" + esc(after.win_rate_text || "non misurato") + "</td></tr>" +
          "<tr><td>Guadagno medio</td><td>" + esc(_alPct(before.avg_win_pct)) + "</td><td>" + esc(_alPct(after.avg_win_pct)) + "</td></tr>" +
          "<tr><td>Perdita media</td><td>" + esc(_alPct(before.avg_loss_pct)) + "</td><td>" + esc(_alPct(after.avg_loss_pct)) + "</td></tr>" +
          "<tr><td>Profit factor</td><td>" + esc(before.profit_factor_text || "non misurato") + "</td><td>" + esc(after.profit_factor_text || "non misurato") + "</td></tr>" +
          "<tr><td>Guadagno medio USD/op</td><td>" + esc(num(before.avg_trade_usd, 4)) + " USD</td><td>" + esc(num(after.avg_trade_usd, 4)) + " USD</td></tr>" +
          "<tr><td>Calo massimo</td><td>" + esc(_alPct(before.max_drawdown_pct)) + "</td><td>" + esc(_alPct(after.max_drawdown_pct)) + "</td></tr>" +
          "<tr><td>Rendimento</td><td>" + esc(_alPct(before.return_pct)) + "</td><td>" + esc(_alPct(after.return_pct)) + "</td></tr>" +
          "<tr><td>Serie perdite peggiore</td><td>" + esc(before.worst_losing_streak != null ? before.worst_losing_streak : "non misurato") + "</td><td>" + esc(after.worst_losing_streak != null ? after.worst_losing_streak : "non misurato") + "</td></tr>" +
          "</tbody></table><p class='muted'>" + esc((rep.before_after || {}).scope || "") + "</p>";
      } else {
        html += "<p class='muted'>Prima/dopo: non misurato (report Block 50 assente)</p>";
      }
      if (worstB50) {
        html += "<div class='al-box'><strong>Serie di perdite peggiore (fuori campione):</strong> portafoglio " + esc(worstB50.portfolio_out_of_sample != null ? worstB50.portfolio_out_of_sample : "non misurato") + "; per mercato " + esc(Object.keys(worstB50.by_market_out_of_sample || {}).map(function (k) { const v = worstB50.by_market_out_of_sample[k]; return k + " " + (v != null ? v : "non misurato"); }).join(", ")) + ".</div>";
      }
    } else {
      if (horizons && horizons.length) {
        html += "<h3 style='margin:12px 0 4px;font-size:15px'>Motore per mercato e orizzonte (solo operazioni eseguite davvero, BTC/USD 365 giorni reali)</h3>" +
          "<table><thead><tr><th>Mercato</th><th>Orizzonte</th><th>ATR% medio</th><th>Costo totale</th><th>Passa filtro</th><th>Operazioni</th><th>Vincenti</th><th>Calo massimo</th><th>Rendimento</th></tr></thead><tbody>" +
          horizons.map(function (h) {
            return "<tr><td>" + esc(h.market) + "</td><td>" + esc(h.horizon_label || h.horizon) + "</td><td>" + esc(num(h.atr_mean_pct, 4)) + "%</td><td>" + esc(num(h.total_cost_pct, 4)) + "%</td><td>" + (h.passes_filter_mean ? "si" : "no") + "</td><td>" + esc(h.operations) + "</td><td>" + esc(h.win_rate_text || "non misurato") + "</td><td>" + esc(_alPct(h.max_drawdown_pct)) + "</td><td>" + esc(_alPct(h.return_pct)) + "</td></tr>";
          }).join("") + "</tbody></table>" +
          (nonMeasured.length ? "<p class='muted'>Non misurato (0 operazioni, niente numeri inventati): " + nonMeasured.map(function (x) { return esc(x.market + " " + (x.horizon_label || x.horizon)); }).join(", ") + ".</p>" : "");
      }
      if (maxCost) {
        html += "<div class='al-box'><strong>Costo massimo perche almeno un orizzonte passi il filtro:</strong> totale " + esc(num(maxCost.max_total_cost_pct, 4)) + "% (ATR medio " + esc(num(maxCost.best_atr_mean_pct, 4)) + "% / 3, orizzonte " + esc(maxCost.best_horizon || "") + "); commissione andata/ritorno massima " + esc(num(maxCost.max_commission_roundtrip_pct, 4)) + "%; per lato massimo " + esc(num(maxCost.max_fee_per_side_pct, 4)) + "%." +
          (maxCost.for_default_horizon ? "<br><span class='muted'>Per l'orizzonte scelto " + esc(maxCost.for_default_horizon.horizon) + ": costo totale massimo " + esc(num(maxCost.for_default_horizon.max_total_cost_pct, 4)) + "%, per lato massimo " + esc(num(maxCost.for_default_horizon.max_fee_per_side_pct, 4)) + "%.</span>" : "") + "</div>";
      }
      if (before && after) {
        html += "<h3 style='margin:12px 0 4px;font-size:15px'>Prima / dopo sull'orizzonte scelto (" + esc((chosen && chosen.horizon) || rep.default_horizon || "") + ", BTC/USD, stessi 1000 USD, stessi dati reali)</h3>" +
          "<table><thead><tr><th>Misura</th><th>Prima (nessuna regola)</th><th>Dopo (sei regole)</th></tr></thead><tbody>" +
          "<tr><td>Operazioni</td><td>" + esc(before.operations) + "</td><td>" + esc(after.operations) + "</td></tr>" +
          "<tr><td>Vincenti</td><td>" + esc(String(before.win_rate_text || "non misurato").replace(".", ",")) + "</td><td>" + esc(after.win_rate_text || "non misurato") + "</td></tr>" +
          "<tr><td>Calo massimo</td><td>" + esc(_alPct(before.max_drawdown_pct)) + "</td><td>" + esc(_alPct(after.max_drawdown_pct)) + "</td></tr>" +
          "<tr><td>Rendimento</td><td>" + esc(_alPct(before.return_pct)) + "</td><td>" + esc(_alPct(after.return_pct)) + "</td></tr>" +
          "</tbody></table>";
      } else {
        html += "<p class='muted'>Prima/dopo: non misurato (report Block 48/49 assente)</p>";
      }
    }
    if (surv && surv.measured && surv.enabled !== false) {
      html += "<div class='al-box'><strong>Simulazione di sopravvivenza (10.000 conti, stesse regole, orizzonte scelto):</strong> probabilita di finire sotto il limite " + esc(_alPct(surv.probability_below_limit_pct)) +
        "; serie di perdite peggiore " + esc(surv.worst_losing_streak) + "; conto finale peggiore " + esc(num(surv.worst_final_equity)) + " USD; mediano " + esc(num(surv.median_final_equity)) + " USD; ingressi eseguiti " + esc(surv.executed_trades_total) +
        "<br><span class='muted'>" + esc(surv.source || surv.note || "") + "</span></div>";
    } else {
      html += "<p class='muted'>Simulazione di sopravvivenza: " + esc((surv && (surv.reason || surv.status)) || "non misurato") + "</p>";
    }
    html += "<p class='muted'>Stato: massimo " + esc(num(st.peak_equity)) + " USD, ultimo " + esc(num(st.last_equity)) + " USD, calo " + esc(num(st.drawdown_pct)) + "%, perdite di fila " + esc(st.consecutive_losses) + ".</p>";
    host.innerHTML = html;
  } catch (err) { host.textContent = NA + ": " + err; }
}
document.addEventListener("click", function (event) {
  const bn = event.target && event.target.closest ? event.target.closest("[data-antiloss]") : null;
  if (bn) { toggleAntiLoss(bn.getAttribute("data-antiloss"), bn.getAttribute("data-on") === "true"); return; }
  const btn = event.target && event.target.closest ? event.target.closest("[data-protection]") : null;
  if (btn) toggleProtection(btn.getAttribute("data-protection"), btn.getAttribute("data-on") === "true");
});
async function loadAvvisi() {
  const host = document.getElementById("avvisi"); if (!host) return;
  try {
    const a = (await getJson("/api/notifications")).body;
    const rows = (a.notifications || []).map(function (n) {
      const esito = n.delivered ? "inviato" : "avviso non inviato";
      return "<tr><td>" + esc(String(n.ts || "").slice(0, 19)) + "</td><td>" + esc(n.kind || "") +
        "</td><td>" + esc(n.what || "") + "</td><td>" + esc(esito) + "</td><td>" +
        esc(n.price == null ? "prezzo non disponibile" : n.price) + "</td><td>" + esc(n.reason || "") + "</td></tr>";
    }).join("");
    host.innerHTML = (a.notifications && a.notifications.length)
      ? "<table><thead><tr><th>ora</th><th>tipo</th><th>cosa</th><th>esito</th><th>prezzo</th><th>motivo</th></tr></thead><tbody>" + rows + "</tbody></table>"
      : "<div>nessun avviso nel registro locale (prova: nottra-quant notify-test)</div>";
    host.innerHTML += "<div class='muted'>mezzo: ntfy.sh pubblico, argomento " + esc(a.topic || "") +
      " — se ntfy non risponde l'evento resta in " + esc(a.url ? "" : "") + "reports/notifications.jsonl con esito 'avviso non inviato'</div>";
  } catch (err) { host.textContent = NA + ": " + err; }
}
async function loadForward() {
  const host = document.getElementById("forward-status"); if (!host) return;
  try {
    const f = (await getJson("/api/forward")).body;
    const expl = f.explanation ? "<div class='muted'>" + esc(f.explanation) + "</div>" : "";
    host.innerHTML = (f.available
      ? "<div>ultimo punto forward: <strong>" + esc(f.last_date) + "</strong> (punti: " + esc(f.points) +
        ", età: " + esc(f.age_days) + " giorni)</div>" +
        (f.stale ? "<div class='bad'>" + esc(f.warning || "") + " — esegui: nottra-quant forward-paper</div>" : "<div class='ok'>punto recente</div>")
      : "<div class='bad'>" + esc(f.warning || "nessun punto forward") + " — esegui: nottra-quant forward-paper</div>") + expl;
  } catch (err) { host.textContent = NA + ": " + err; }
}
async function loadStatoChart() {
  const canvas = document.getElementById("stato-chart"); if (!canvas) return;
  const ctx = canvas.getContext("2d"); ctx.clearRect(0, 0, canvas.width, canvas.height);
  try {
    const hist = (await getJson("/api/equity-history?window=all")).body;
    const live = (await getJson("/api/live-ticks")).body;
    const eq = (hist.series || []).map(function (p) { return p.equity; }).filter(function (v) { return v != null; });
    const ticks = (live.ticks || []).map(function (t) { return t.price; }).filter(function (v) { return v != null; });
    function plot(values, color, y0) {
      if (!values.length) return;
      let lo = Math.min.apply(null, values), hi = Math.max.apply(null, values);
      if (hi === lo) { hi += 1; lo -= 1; }
      ctx.strokeStyle = color; ctx.lineWidth = 1.5; ctx.beginPath();
      values.forEach(function (v, i) {
        const x = values.length > 1 ? i * (canvas.width - 4) / (values.length - 1) + 2 : 2;
        const yy = canvas.height - 10 - (v - lo) / (hi - lo) * (canvas.height - 20);
        if (i === 0) ctx.moveTo(x, yy); else ctx.lineTo(x, yy);
      });
      ctx.stroke();
    }
    plot(eq, "#3fb950");
    plot(ticks, "#58a6ff");
    const meta = document.getElementById("stato-chart-meta");
    if (meta) meta.textContent = "verde: patrimonio (" + eq.length + " punti) - blu: prezzo BTC tick websocket (" + ticks.length + " tick)" +
      (live.stale_note ? " - " + live.stale_note : "") + (live.price && live.price.source ? " - fonte prezzo: " + live.price.source : "");
  } catch (err) { /* chart stays empty rather than inventing a curve */ }
}
window.NOTTRA_COMMANDS = {lastDelayMs: null, lastJobId: null, lastStatus: null};
let COMMANDS_PREV = null;
function cmdWhen(value) {
  if (!value) return "- ";
  const d = new Date(value);
  return isNaN(d.getTime()) ? esc(value) : esc(d.toLocaleString());
}
function cmdBadge(status) {
  const cls = status === "finito" ? "ok" : (status === "in corso" ? "warn" : "bad");
  return "<span class='badge " + cls + "'>" + esc(status || "?") + "</span>";
}
function cmdDuration(job) {
  if (!job) return "- ";
  if (job.duration_ms != null) return (Number(job.duration_ms) / 1000).toFixed(1) + " s";
  if (job.status === "in corso" && job.started_at) {
    const seconds = (Date.now() - Date.parse(job.started_at)) / 1000;
    return isNaN(seconds) ? "..." : Math.max(0, seconds).toFixed(1) + " s (in corso)";
  }
  return "- ";
}
function buildCommandButtons(commands) {
  const host = document.getElementById("comandi-buttons");
  if (!host || host.dataset.built === "1") return;
  host.innerHTML = (commands || []).map(function (c) {
    return "<button data-cmd='" + esc(c.name) + "'>" +
      esc(c.label) + "<small>" + esc(c.description) + "</small></button>";
  }).join("");
  host.dataset.built = "1";
  host.querySelectorAll("button").forEach(function (b) {
    b.dataset.base = b.innerHTML;
    b.addEventListener("click", function () { startCommand(b.dataset.cmd); });
  });
}
function renderCommandPanel(data) {
  const running = data.running ? data.current : null;
  document.querySelectorAll("#comandi-buttons button").forEach(function (b) {
    const mine = running && running.command === b.dataset.cmd;
    b.disabled = !!running;
    b.title = running && !mine ? "in corso: " + running.label : "";
    b.innerHTML = mine ? "in corso: " + esc(running.label) : (b.dataset.base || b.innerHTML);
  });
  const busy = document.getElementById("cmd-busy");
  if (busy) busy.textContent = running ? "in corso: " + running.label + " - gli altri pulsanti sono disattivati finche' finisce" : "nessun comando in corso";
  const panel = document.getElementById("comandi-panel");
  if (!panel) return;
  const job = data.current || data.last;
  if (!job) { panel.innerHTML = "<div>nessun comando lanciato in questa installazione</div>"; return; }
  let outcome = "";
  if (job.error) outcome = "<div class='errmsg'>esito: " + esc(job.error) + "</div>";
  else outcome = "<div class='okmsg'>esito: " + esc(job.status === "finito" ? "comando finito senza errori" : job.status) + "</div>";
  const lines = job.tail && job.tail.length ? job.tail.join("\\n") : "nessuna riga di output";
  panel.innerHTML =
    "<div class='cmd-head'>" + cmdBadge(job.status) + "<strong>" + esc(job.label) + "</strong>" +
    "<span class='cmd-meta'>inizio: " + cmdWhen(job.started_at) + "</span>" +
    "<span class='cmd-meta'>durata: " + cmdDuration(job) + "</span>" +
    (job.exit_code == null ? "" : "<span class='cmd-meta'>codice: " + esc(job.exit_code) + "</span>") +
    "<span class='cmd-meta'>chi: " + esc(job.actor || "") + "</span></div>" + outcome +
    "<pre class='cmd-log'>" + esc(lines) + "</pre>";
}
function renderCommandAudit(data) {
  const host = document.getElementById("cmd-audit");
  if (!host) return;
  const rows = data.history || [];
  if (!rows.length) {
    host.innerHTML = "<div class='muted'>registro vuoto con questi filtri</div>";
    return;
  }
  const body = rows.map(function (r) {
    return "<tr><td>" + cmdWhen(r.ts) + "</td><td>" + esc(r.label || r.command) +
      "</td><td>" + esc(r.actor || "") + "</td><td>" + cmdBadge(r.outcome) +
      "</td><td class='n'>" + cmdDuration(r) + "</td><td class='n'>" + esc(r.exit_code == null ? "- " : r.exit_code) +
      "</td><td>" + esc(r.error || "") + "</td></tr>";
  }).join("");
  host.innerHTML = "<table><thead><tr><th>quando</th><th>comando</th><th>chi</th><th>esito</th><th class='n'>durata</th><th class='n'>codice</th><th>errore vero</th></tr></thead><tbody>" + body + "</tbody></table>";
}
function fillCommandFilter(commands) {
  const select = document.getElementById("cmd-filter-command");
  if (!select || select.dataset.built === "1") return;
  (commands || []).forEach(function (c) {
    const option = document.createElement("option");
    option.value = c.name;
    option.textContent = c.label;
    select.appendChild(option);
  });
  select.dataset.built = "1";
}
function noteCommandLatency(data) {
  const job = data.current || data.last;
  const prev = COMMANDS_PREV;
  const prevJob = prev ? (prev.current || prev.last) : null;
  if (job && prevJob && job.id === prevJob.id && prevJob.status === "in corso" && job.status !== "in corso" && job.ended_at) {
    const delay = Math.max(0, Date.now() - Date.parse(job.ended_at));
    window.NOTTRA_COMMANDS.lastDelayMs = delay;
    window.NOTTRA_COMMANDS.lastJobId = job.id;
    window.NOTTRA_COMMANDS.lastStatus = job.status;
    const label = document.getElementById("cmd-sync");
    if (label) label.textContent = "schermo aggiornato " + delay + " ms dopo la fine del comando (" + job.status + ")";
    try { sessionStorage.setItem("nottra-cmd-delay", String(delay)); } catch (err) { /* private mode */ }
  }
  COMMANDS_PREV = data;
}
async function loadCommands() {
  const command = (document.getElementById("cmd-filter-command") || {}).value || "";
  const outcome = (document.getElementById("cmd-filter-outcome") || {}).value || "";
  const url = "/api/commands?command=" + encodeURIComponent(command) + "&outcome=" + encodeURIComponent(outcome);
  try {
    const data = (await getJson(url)).body;
    applyCommandSnapshot(data);
    renderCommandAudit(data);
  } catch (err) {
    const panel = document.getElementById("comandi-panel");
    if (panel) panel.textContent = "non disponibile: " + err;
  }
}
function applyCommandSnapshot(data) {
  buildCommandButtons(data.commands);
  fillCommandFilter(data.commands);
  renderCommandPanel(data);
  noteCommandLatency(data);
  window.NOTTRA_COMMANDS.running = data.running;
  window.NOTTRA_COMMANDS.status = (data.current || data.last || {}).status || "in attesa";
  window.NOTTRA_COMMANDS.polls = (window.NOTTRA_COMMANDS.polls || 0) + 1;
  window.NOTTRA_COMMANDS.lastPollAt = new Date().toISOString();
  window.NOTTRA_COMMANDS.visibility = document.visibilityState;
  const command = (document.getElementById("cmd-filter-command") || {}).value || "";
  const outcome = (document.getElementById("cmd-filter-outcome") || {}).value || "";
  if (!command && !outcome) renderCommandAudit(data);
}
function startCommandEvents() {
  const label = document.getElementById("cmd-sse");
  if (!window.EventSource) {
    if (label) label.textContent = "eventi del server non supportati: usa Aggiorna";
    return;
  }
  const source = new EventSource("/api/commands/events");
  window.NOTTRA_COMMAND_EVENTS = source;
  source.onopen = function () { if (label) label.textContent = "eventi del server collegati"; };
  source.onerror = function () { if (label) label.textContent = "eventi interrotti, riprovo..."; };
  source.onmessage = function (message) {
    try {
      const was = COMMANDS_PREV;
      const data = JSON.parse(message.data);
      applyCommandSnapshot(data);
      const before = was ? (was.current || was.last) : null;
      const now = data.current || data.last;
      if (before && now && before.id === now.id && before.status === "in corso" && now.status !== "in corso") {
        loadCommands();
      }
    } catch (err) { /* a broken event must not stop the next one */ }
  };
}
async function startCommand(name) {
  const error = document.getElementById("cmd-start-error");
  if (error) error.textContent = "";
  try {
    await postJson("/api/commands/start", {command: name});
  } catch (err) {
    if (error) error.textContent = "rifiutato: " + err.message;
  }
  await loadCommands();
}
try {
  const savedDelay = sessionStorage.getItem("nottra-cmd-delay");
  const delayLabel = document.getElementById("cmd-sync");
  if (savedDelay && delayLabel) delayLabel.textContent = "ultimo ritardo misurato: " + savedDelay + " ms (eventi del server)";
} catch (err) { /* private mode */ }
initChartPointer(); refresh(); loadMode(); loadStato(); loadStatoCards(); loadActivity(); loadStatoChart(); loadProtectionSwitches(); loadAntiLoss(); loadAvvisi(); loadForward(); loadCommands(); startCommandEvents(); loadScanner51(true);
setInterval(function () { refresh(); loadMode(); loadStato(); loadStatoCards(); loadActivity(); loadStatoChart(); loadAntiLoss(); loadAvvisi(); loadForward(); }, 5000);
setInterval(function () { if (!document.hidden) loadScanner51(true); }, 15000);
</script>
</body>
</html>
"""
COMMANDS_CSS = """
.cmd-grid{display:grid;gap:8px;grid-template-columns:repeat(auto-fit,minmax(min(170px,100%),1fr));margin:8px 0}
.cmd-grid button{margin:0;text-align:left;padding:10px 12px;min-height:48px;line-height:1.3}
.cmd-grid button small{display:block;color:var(--muted);font-weight:400;margin-top:3px;font-size:var(--t1)}
.cmd-grid button[disabled]{opacity:.55;cursor:not-allowed}
.cmd-panel{background:var(--inset);border:1px solid var(--line);border-radius:var(--r-sm);padding:10px 12px;margin:10px 0}
.cmd-head{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-bottom:6px}
.cmd-meta{color:var(--txt2);font-size:var(--t2)}
.cmd-log{max-height:260px;min-height:60px;margin:6px 0 0}
.cmd-filters{display:flex;gap:12px;flex-wrap:wrap;align-items:end;margin:8px 0}
.cmd-filters label{font-size:var(--t1);color:var(--muted);display:flex;flex-direction:column;gap:3px}
.cmd-filters input[type=checkbox]{width:auto;margin:0 4px 0 0}
.cmd-audit{overflow-x:auto;max-width:100%}
.cmd-audit table{min-width:980px;table-layout:auto}
.cmd-audit th,.cmd-audit td{white-space:nowrap}
.cmd-audit td:last-child{white-space:normal;min-width:260px;overflow-wrap:anywhere}
@media(max-width:560px){.cmd-audit table{min-width:640px;font-size:var(--t1)}.cmd-grid{grid-template-columns:minmax(0,1fr)}}
.al-box{background:var(--inset);border:1px solid var(--line);border-radius:var(--r-sm);padding:10px 12px;margin:8px 0;line-height:1.5}
.al-box.ok{border-color:var(--pos)}
.al-box.bad{border-color:var(--neg);background:rgba(248,81,73,.08)}
.robust-table{overflow-x:auto;-webkit-overflow-scrolling:touch}
.robust-table table{width:100%;min-width:860px;table-layout:auto;border-collapse:collapse}
.robust-table th,.robust-table td{white-space:nowrap;padding:6px 8px;text-align:left;border-bottom:1px solid var(--line);font-size:var(--t1)}
.robust-table th:last-child,.robust-table td:last-child{white-space:normal;min-width:260px}
@media(max-width:560px){.robust-table table{min-width:820px;font-size:var(--t1)}}
#antiloss-host table{width:100%;table-layout:auto}
#antiloss-host td,#antiloss-host th{white-space:normal;overflow-wrap:anywhere;vertical-align:top}
@media(max-width:560px){#antiloss-host table{font-size:var(--t1)}}
"""
PAGE = PAGE.replace("/*CSS34*/", SHARED_CSS + DASHBOARD_ONLY_CSS + COMMANDS_CSS)
PAGE = _build_v63(PAGE)




def _chart_levels() -> dict[str, Any]:
    """Saved draggable levels per symbol (Block 36), local paper file only."""
    from .chart import load_levels as _load_levels

    return _load_levels()

class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "NottraDashboard/0.1"

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - http.server API
        sys.stderr.write("dashboard " + self.address_string() + " - " + (format % args) + chr(10))

    def _send(self, code: int, body: str, content_type: str) -> None:
        payload = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def _json(self, code: int, payload: Any) -> None:
        self._send(code, json.dumps(payload, indent=2, default=str), "application/json")

    def _local(self) -> bool:
        return self.client_address[0] in ("127.0.0.1", "::1")

    def _provided_token(self, payload: dict[str, Any] | None = None) -> str:
        header = self.headers.get("X-Nottra-Token") or self.headers.get("X-Token") or ""
        if header:
            return header
        if payload:
            return str(payload.get("token", "") or "")
        return ""

    def _command_events(self) -> None:
        """Block 45: push command state on a dedicated connection.

        The page also refreshes many panels; with plain polling those requests
        queue behind the heavy ones. One server-sent event stream stays open
        and sends a new snapshot only when the job state changes.
        """
        runner = dashboard_command_runner(self.server)
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        last_signature: tuple[Any, ...] | None = None
        last_beat = time.monotonic()
        try:
            while True:
                snapshot = runner.snapshot()
                current = snapshot.get("current") or {}
                last = snapshot.get("last") or {}
                signature = (
                    current.get("id"), current.get("status"),
                    last.get("id"), last.get("status"),
                    len(snapshot.get("history") or []),
                )
                if signature != last_signature:
                    payload = json.dumps(snapshot, ensure_ascii=False, default=str)
                    self.wfile.write(f"data: {payload}\n\n".encode())
                    self.wfile.flush()
                    last_signature = signature
                    last_beat = time.monotonic()
                elif time.monotonic() - last_beat > 15.0:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    last_beat = time.monotonic()
                time.sleep(0.25)
        except (BrokenPipeError, ConnectionResetError, OSError):
            return

    def do_GET(self) -> None:  # noqa: N802 - http.server API
        if not self._local():
            self._json(403, {"error": "local access only"})
            return
        parsed = urlparse(self.path)
        path = parsed.path or "/"
        query = parse_qs(parsed.query)
        coinbase = getattr(self.server, "coinbase_url", COINBASE_URL)
        kraken = getattr(self.server, "kraken_url", KRAKEN_URL)
        if path == "/":
            self._send(200, PAGE, "text/html; charset=utf-8")
            return
        if path == "/grafico_intraday":
            chart_path = ROOT / "site" / "grafico_intraday.html"
            if chart_path.is_file():
                self._send(200, chart_path.read_text(encoding="utf-8"), "text/html; charset=utf-8")
            else:
                self._send(404, json.dumps({"error": "grafico_intraday.html non trovato"}), "application/json")
            return
        if path in ("/indicazioni", "/en/indicazioni"):
            page = ROOT / "site" / ("en/indicazioni.html" if path.startswith("/en/") else "indicazioni.html")
            if page.is_file():
                self._send(200, page.read_text(encoding="utf-8"), "text/html; charset=utf-8")
            else:
                self._send(404, json.dumps({"error": "indicazioni.html non trovato"}), "application/json")
            return
        if path in ("/footprint", "/en/footprint"):
            page = ROOT / "site" / ("en/footprint.html" if path.startswith("/en/") else "footprint.html")
            if page.is_file():
                self._send(200, page.read_text(encoding="utf-8"), "text/html; charset=utf-8")
            else:
                self._send(404, json.dumps({"error": "footprint.html non trovato"}), "application/json")
            return
        if path == "/robots.txt":
            # Block 65: the dashboard listens on 127.0.0.1 only; a real
            # robots.txt avoids a 404 without asking search engines to block it.
            self._send(200, "User-agent: *\nAllow: /\n", "text/plain; charset=utf-8")
            return
        if path in ("/favicon.ico", "/favicon.svg", "/apple-touch-icon.png"):
            # Block 65: real favicon files for the local dashboard (shared with site/).
            fpath = ROOT / "site" / path.lstrip("/")
            if fpath.is_file():
                import mimetypes
                ctype = mimetypes.guess_type(str(fpath))[0] or "application/octet-stream"
                data = fpath.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "public, max-age=86400")
                self.end_headers()
                self.wfile.write(data)
                return
            self._send(404, json.dumps({"error": "favicon non trovata"}), "application/json")
            return
        if path.startswith("/assets/"):
            rel = path[len("/assets/"):]
            # prevent traversal
            if ".." in rel.split("/") or rel.startswith("/"):
                self._send(404, json.dumps({"error": "not found"}), "application/json")
                return
            fpath = ROOT / "site" / "assets" / rel
            if fpath.is_file():
                import mimetypes
                ctype = mimetypes.guess_type(str(fpath))[0] or "application/octet-stream"
                data = fpath.read_bytes()
                # Block 62: Chromium media stalls on HTTP/1.0 responses.
                # Serve assets as HTTP/1.1 (Chromium accepts the full 200 body).
                self.protocol_version = "HTTP/1.1"
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "public, max-age=86400")
                self.end_headers()
                self.wfile.write(data)
                return
            self._send(404, json.dumps({"error": "asset non trovato"}), "application/json")
            return
        try:
            if path == "/api/price":
                feed = getattr(self.server, "live_feed", None)
                if feed is not None:
                    self._json(200, feed.price_payload())
                else:
                    self._json(200, live_price("BTC/USD", coinbase, kraken))
            elif path == "/api/live-feed":
                feed = getattr(self.server, "live_feed", None)
                if feed is None:
                    self._json(200, {"available": False, "state": "off",
                                     "reason": "live feed not started on this server"})
                else:
                    self._json(200, feed.status())
            elif path == "/api/risk":
                self._json(200, risk_state())
            elif path == "/api/registry":
                self._json(200, registry())
            elif path == "/api/regime":
                self._json(200, market_regime())
            elif path == "/api/trends":
                self._json(200, trends())
            elif path == "/api/block19":
                from .block19_measure import load_register as _wf_reg
                self._json(200, _wf_reg())
            elif path == "/api/exchanges":
                from .exchange_link import list_exchanges as _ex_list
                self._json(200, {"exchanges": _ex_list(), "read_at": now_iso()})
            elif path == "/api/data-sources":
                from .data_sources import sources_status as _ds_status
                self._json(200, _ds_status())
            elif path == "/api/lab":
                from .strategy_lab import load_lab as _load_lab
                self._json(200, _load_lab())
            elif path == "/api/block29":
                from .portfolio_engine import load_portfolio as _load_b29
                self._json(200, _load_b29())
            elif path == "/api/scanner":
                from .scanner import load_scan as _load_scan
                self._json(200, _load_scan())
            elif path == "/api/robustness":
                from .block52_measure import load_cached_report as _b52_cached
                self._json(200, _b52_cached())
            elif path == "/api/scanner51":
                from .scanner51 import ensure_fresh51, load_latest51
                _auto = (query.get("auto") or ["0"])[0] == "1"
                _force = (query.get("force") or ["0"])[0] == "1"
                if _auto or _force:
                    self._json(200, ensure_fresh51(auto=_auto, force=_force))
                else:
                    self._json(200, load_latest51())
            elif path == "/api/guardians":
                from .guardians import run_guardians as _run_g
                self._json(200, _run_g())
            elif path == "/api/extended-universe":
                from .extended_universe import instrument_status as _ext_status
                self._json(200, _ext_status())
            elif path == "/api/context":
                self._json(200, context())
            elif path == "/api/context-note":
                self._json(200, comparison_note())
            elif path == "/api/equity-history":
                window = (query.get("window") or ["all"])[0]
                if window not in equity_history.WINDOWS:
                    self._json(400, {"error": f"unknown window: {window}"})
                    return
                self._json(200, equity_history.load_history(window))
            elif path == "/api/strategies":
                self._json(200, strategies_with_state())
            elif path == "/api/paper-ops":
                self._json(200, paper_ops())
            elif path == "/api/autonomous":
                from .autonomous import status as _auto_status
                self._json(200, _auto_status())
            elif path == "/api/positions":
                self._json(200, cached_positions())
            elif path == "/api/risk-bars":
                self._json(200, risk_bars())
            elif path == "/api/decisions-log":
                strategy_filter = (query.get("strategy") or [None])[0]
                outcome_filter = (query.get("outcome") or [None])[0]
                limit_value = int((query.get("limit") or ["100"])[0])
                self._json(200, decision_records(limit=limit_value, strategy=strategy_filter, outcome=outcome_filter))
            elif path == "/api/charts":
                self._json(200, charts_payload())
            elif path == "/api/backtest":
                strategy = (query.get("strategy") or ["buy_hold"])[0]
                slippage = (query.get("slippage") or ["medium"])[0]
                self._json(200, run_backtest_api(strategy, slippage))
            elif path == "/api/agent":
                self._json(200, agent_proposals())
            elif path == "/api/agent-memory":
                self._json(200, agent_memory())
            elif path == "/api/limits":
                self._json(200, limit_values())
            elif path == "/api/antiloss":
                self._json(200, antiloss_payload())
            elif path == "/api/health":
                self._json(200, process_health())
            elif path == "/api/system-health":
                from .health import health_report as _hr
                feed = getattr(self.server, "live_feed", None)
                self._json(200, _hr(feed))
            elif path == "/api/chart":
                from .chart import chart_payload as _chart
                _sym = (query.get("symbol") or ["BTC/USD"])[0]
                _tf = (query.get("tf") or ["1h"])[0]
                _payload = _chart(_sym, _tf)
                _payload["levels"] = _chart_levels().get(_sym) or {}
                self._json(200, _payload)
            elif path == "/api/radar":
                from .chart import radar_payload as _radar
                self._json(200, _radar())
            elif path == "/api/replay":
                from .chart import replay_payload as _replay
                _sym = (query.get("symbol") or ["BTC/USD"])[0]
                _day = (query.get("day") or [None])[0]
                self._json(200, _replay(_sym, day=_day))
            elif path == "/api/results-register":
                from .chart import register_diagnosis as _diag
                from .chart import results_register as _reg
                payload_reg = dict(_reg())
                payload_reg["diagnosis"] = _diag()
                try:
                    import json as _json39

                    from .scaling_search import REPORT_JSON as _S39
                    if _S39.exists():
                        _raw39 = _json39.loads(_S39.read_text(encoding="utf-8"))
                        payload_reg["scaling_study"] = {
                            "available": True,
                            "per_symbol": _raw39.get("per_symbol"),
                            "objective_85_reached": _raw39.get("objective_85_reached"),
                            "verification_period": _raw39.get("verification_period"),
                            "selection_period": _raw39.get("selection_period"),
                        }
                    else:
                        payload_reg["scaling_study"] = {"available": False}
                except (OSError, ValueError):
                    payload_reg["scaling_study"] = {"available": False}
                try:
                    import json as _json40

                    from .walkforward40 import REPORT_JSON as _W40
                    if _W40.exists():
                        _raw40 = _json40.loads(_W40.read_text(encoding="utf-8"))
                        payload_reg["walkforward40"] = {
                            "available": True,
                            "per_symbol": _raw40.get("per_symbol"),
                            "objective_85_reached_big_sample": _raw40.get(
                                "objective_85_reached_big_sample"),
                        }
                    else:
                        payload_reg["walkforward40"] = {"available": False}
                except (OSError, ValueError):
                    payload_reg["walkforward40"] = {"available": False}
                try:
                    import json as _json41

                    from .portfolio41 import REPORT_JSON as _P41
                    if _P41.exists():
                        _raw41 = _json41.loads(_P41.read_text(encoding="utf-8"))
                        _bench41 = dict(_raw41.get("benchmark_5050") or {})
                        _bench41.pop("curve", None)
                        payload_reg["portfolio41"] = {
                            "available": bool(_raw41.get("portfolio")),
                            "symbols": _raw41.get("symbols"),
                            "rules": _raw41.get("rules"),
                            "correlation_full_period": _raw41.get("correlation_full_period"),
                            "correlation_grouped_pairs_full_period": _raw41.get("correlation_grouped_pairs_full_period"),
                            "candidates_pre_rules": _raw41.get("candidates_pre_rules"),
                            "portfolio": _raw41.get("portfolio"),
                            "accepted_by_symbol": _raw41.get("accepted_by_symbol"),
                            "rejected_counts": _raw41.get("rejected_counts"),
                            "benchmark_5050": _bench41,
                            "euro_100": _raw41.get("euro_100"),
                        }
                    else:
                        payload_reg["portfolio41"] = {"available": False}
                except (OSError, ValueError):
                    payload_reg["portfolio41"] = {"available": False}
                self._json(200, payload_reg)
            elif path == "/api/costs":
                from .transparency import portfolio_costs as _costs

                def _f(name, default):
                    try:
                        return float((query.get(name) or [default])[0])
                    except (TypeError, ValueError):
                        return float(default)

                self._json(200, _costs(fee_pct_per_side=_f("fee", 0.15), slippage_pct_per_side=_f("slip", 0.0), tax_pct=_f("tax", 26.0)))
            elif path == "/api/news-context":
                from .scanner import load_scan as _ls
                from .transparency import news_context as _nc

                _scan = _ls()
                _assets = sorted({str(r.get("asset")) for r in ((_scan.get("kept") or []) + (_scan.get("stale") or [])) if r.get("asset")})
                self._json(200, _nc(assets=_assets or None))
            elif path == "/api/transparency":
                from .transparency import transparency_rows as _trows

                self._json(200, {"available": True, "rows": _trows(), "label": "sinistra: cosa dichiariamo - destra: la prova che esiste"})
            elif path == "/api/export/decisions.csv":
                self._send(200, decisions_csv(), "text/csv; charset=utf-8")
            elif path == "/api/export/equity.csv":
                self._send(200, equity_csv(), "text/csv; charset=utf-8")
            elif path == "/api/supervisor":
                self._json(200, get_supervisor().state())
            elif path == "/api/news":
                self._json(200, news())
            elif path == "/api/sentiment":
                self._json(200, market_sentiment())
            elif path == "/api/market-events":
                self._json(200, market_events())
            elif path == "/api/status":
                self._json(200, session.status())
            elif path == "/api/mode":
                self._json(200, mode_mod.mode_state().to_dict())
            elif path == "/api/status-page":
                feed = getattr(self.server, "live_feed", None)
                current = None
                if feed is not None and feed.status().get("available"):
                    current = feed.status().get("price")
                self._json(200, status_page(price=current, feed=feed))
            elif path == "/api/commands/events":
                self._command_events()
                return
            elif path == "/api/commands":
                command_filter = (query.get("command") or [""])[0] or None
                outcome_filter = (query.get("outcome") or [""])[0] or None
                self._json(200, dashboard_command_runner(self.server).snapshot(command_filter, outcome_filter))
            elif path == "/api/activity":
                limit_value = int((query.get("limit") or ["50"])[0])
                self._json(200, activity_log(limit=max(1, min(50, limit_value))))
            elif path == "/api/live-ticks":
                feed = getattr(self.server, "live_feed", None)
                self._json(200, live_ticks(feed))
            elif path == "/api/notifications":
                from .notify import load_notifications as _ln
                self._json(200, _ln())
            elif path == "/api/forward":
                from .forward import forward_status as _fs
                self._json(200, _fs())
            elif path == "/api/protection-switches":
                guard = ProtectionGuard(load_limits(PROTECTION_CONFIG), PROTECTION_STATE)
                disabled = list(guard.state.disabled_limits or [])
                self._json(200, {"switches": [{"name": n, "on": n not in disabled} for n in PROTECTION_SWITCHES], "read_at": now_iso()})
            else:
                self._json(404, {"error": f"no route {path}"})
        except Exception as exc:  # noqa: BLE001 - the page must answer, not crash
            self._json(500, {"error": f"{exc.__class__.__name__}: {exc}"})

    def do_POST(self) -> None:  # noqa: N802 - http.server API
        if not self._local():
            self._json(403, {"error": "local access only"})
            return
        path = urlparse(self.path).path
        length = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            self._json(400, {"error": "body must be JSON"})
            return
        if path == "/api/action":
            action = str(payload.get("action", ""))
            if action not in ACTIONS:
                self._json(400, {"error": f"unknown action: {action}"})
                return
        expected = getattr(self.server, "token", "") or tokenstore.read_token()
        provided = self._provided_token(payload)
        if not tokenstore.token_ok(provided, expected):
            tokenstore.audit(
                "action_denied",
                f"route={path} from {self.client_address[0]} (token missing or wrong)",
            )
            self._json(401, {"error": "unauthorized: local token required for commands"})
            return
        tokenstore.audit("action_allowed", f"route={path} from {self.client_address[0]}")
        if path == "/api/commands/start":
            runner = dashboard_command_runner(self.server)
            actor = f"{getpass.getuser()}@{self.client_address[0]}"
            code, result = runner.start(
                str(payload.get("command", "")),
                actor=actor,
                confirm_text=str(payload.get("confirm_text", "")),
            )
            self._json(code, result)
            return
        if path == "/api/exchange-probe":
            from .exchange_link import probe_exchange as _probe_ex
            result = _probe_ex(
                str(payload.get("exchange", "")),
                str(payload.get("key", "")),
                str(payload.get("secret", "")),
            )
            tokenstore.audit(
                "exchange_probe",
                f"exchange={result.get('exchange')} ok={result.get('ok')}",
            )
            self._json(200 if result.get("ok") else 400, result)
            return
        if path == "/api/mode-switch":
            result = mode_mod.switch_mode(str(payload.get("mode", "")), str(payload.get("confirm_text", "")))
            self._json(200 if result.get("ok") else 400, result)
            return
        if path == "/api/action":
            action = str(payload.get("action", ""))
            if action not in ACTIONS:
                self._json(400, {"error": f"unknown action: {action}"})
                return
            self._json(200, run_action(action))
            return
        if path == "/api/strategy-switch":
            name = str(payload.get("name", ""))
            on = bool(payload.get("on"))
            result = agent_mod.set_switch(name, on, STRATEGY_SWITCHES)
            self._json(200 if result.get("ok") else 400, result)
            return
        if path == "/api/agent-decide":
            proposal_id = int(payload.get("id") or 0)
            approved = bool(payload.get("approved"))
            reason = str(payload.get("reason", ""))
            log = agent_mod.ProposalLog(PROPOSALS_DB)
            try:
                decided = log.decide(proposal_id, approved, reason)
            finally:
                log.close()
            if decided is None:
                self._json(404, {"error": f"proposal {proposal_id} not found"})
                return
            if approved and decided.status == "approved":
                executed = agent_mod.execute_approved(
                    proposal_id,
                    proposals_path=PROPOSALS_DB,
                    broker_state_path=AGENT_STATE_PATH,
                    mode_state=mode_mod.mode_state(),
                )
                self._json(200, {"ok": executed.get("ok"), "reason": executed.get("reason"), "proposal": (executed.get("proposal") or decided.as_dict())})
                return
            self._json(200, {"ok": True, "proposal": decided.as_dict()})
            return
        if path == "/api/protection-switch":
            name = str(payload.get("name", ""))
            on = bool(payload.get("on"))
            result = set_protection_switch(name, on)
            self._json(200 if result.get("ok") else 400, result)
            return
        if path == "/api/antiloss-switch":
            name = str(payload.get("name", ""))
            on = bool(payload.get("on"))
            result = set_antiloss_switch(name, on)
            self._json(200 if result.get("ok") else 400, result)
            return
        if path == "/api/chart-levels":
            from .chart import save_levels as _save_levels

            result = _save_levels(
                str(payload.get("symbol") or ""),
                _to_float(payload.get("entry")),
                _to_float(payload.get("stop")),
                _to_float(payload.get("target")),
            )
            self._json(200, result)
            return
        if path == "/api/autonomous-action":
            from .autonomous import act as _auto_act
            action = str(payload.get("action", ""))
            result = _auto_act(action)
            tokenstore.audit("autonomous_action", f"action={action} ok={result.get('ok')}")
            self._json(200 if result.get("ok") else 400, result)
            return
        if path == "/api/limits":
            result = update_limits(
                daily_pct=_to_float(payload.get("max_daily_loss_pct")),
                drawdown_pct=_to_float(payload.get("max_drawdown_pct")),
                stake_pct=_to_float(payload.get("max_stake_pct")),
                confirm=bool(payload.get("confirm")),
            )
            self._json(200 if result.get("ok") else 400, result)
            return
        self._json(404, {"error": f"no route {path}"})


class _DashboardServer(ThreadingHTTPServer):
    # the page fires ~25 requests in parallel: default backlog 5 drops some connects
    request_queue_size = 128
    daemon_threads = True


def make_server(
    host: str = "127.0.0.1",
    port: int = 8795,
    coinbase_url: str = COINBASE_URL,
    kraken_url: str = KRAKEN_URL,
    token: str | None = None,
    live_ws_url: str = COINBASE_WS_URL,
    start_live_feed: bool = True,
    command_runner: CommandRunner | None = None,
    start_autonomous: bool | None = None,
) -> ThreadingHTTPServer:
    if host not in ("127.0.0.1", "localhost"):
        raise ValueError("the dashboard binds 127.0.0.1 only")
    server = _DashboardServer((host, port), DashboardHandler)
    server.coinbase_url = coinbase_url  # type: ignore[attr-defined]
    server.kraken_url = kraken_url  # type: ignore[attr-defined]
    server.command_runner = command_runner  # type: ignore[attr-defined]
    server.token = token if token is not None else tokenstore.ensure_token()  # type: ignore[attr-defined]
    if start_live_feed:
        from .livefeed import LiveFeed, log_transition

        def rest_price() -> dict[str, Any]:
            return live_price("BTC/USD", coinbase_url, kraken_url)

        def on_transition(state: str) -> None:
            with contextlib.suppress(Exception):  # a log failure must not kill the feed
                log_transition(DECISIONS_DB, state)

        server.live_feed = LiveFeed(  # type: ignore[attr-defined]
            live_ws_url, rest_price=rest_price, on_transition=on_transition
        )
        server.live_feed.start()  # type: ignore[attr-defined]
    else:
        server.live_feed = None  # type: ignore[attr-defined]
    # Block 67: autonomous paper agent loop (does nothing while disabled or not paper).
    if start_autonomous is None:
        start_autonomous = bool(start_live_feed)
    if start_autonomous:
        from .autonomous import start_background_loop

        server.autonomous_stop = start_background_loop()  # type: ignore[attr-defined]
    else:
        server.autonomous_stop = None  # type: ignore[attr-defined]
    return server


def serve(
    host: str = "127.0.0.1",
    port: int = 8795,
    coinbase_url: str = COINBASE_URL,
    kraken_url: str = KRAKEN_URL,
    open_browser: bool = True,
    token: str | None = None,
    supervise: bool = True,
    live_ws_url: str = COINBASE_WS_URL,
    no_live_feed: bool = False,
) -> None:
    try:
        server = make_server(
            host,
            port,
            coinbase_url,
            kraken_url,
            token=token,
            live_ws_url=live_ws_url,
            start_live_feed=not no_live_feed,
        )
    except OSError:
        from .doctor import port_busy_note

        print(f"dashboard: {port_busy_note(port, host)}")
        print(f"dashboard: ferma quel processo, oppure usa: nottra-quant dashboard --port {port + 100}")
        raise SystemExit(1) from None
    url = f"http://{host}:{server.server_address[1]}/"
    supervisor = None
    if supervise:
        supervisor = get_supervisor()
        supervisor.start()
    print(f"nottra dashboard: {url}")
    print("local only; simulated trading; no key; commands need the paper/dashboard_token.txt token")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("dashboard stopped")
    finally:
        feed = getattr(server, "live_feed", None)
        if feed is not None:
            feed.stop(timeout=2.0)
        if supervisor is not None:
            supervisor.stop()
        server.server_close()
