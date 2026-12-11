"""Local dashboard: the real state of the paper system, in one page.

It reads files and the SQLite logs, it asks two public price sources, and it
runs the same commands a person would type. It never invents a number: when a
value is missing the page prints "non disponibile".

- prices: Coinbase first, Kraken as a reserve, and the page says which one
  answered;
- risk: ``reports/risk_state.json`` plus the paper databases;
- registry: the last protection refusals and the last decisions, with reasons;
- regime: ATR, candle width and ADX from the cached candles;
- headlines: CoinDesk and Cointelegraph RSS, only for context, never for a
  decision.

No key, no paid service, no personal data, and the server binds 127.0.0.1 only.
"""

from __future__ import annotations

import json
import sqlite3
import sys
import threading
import time
import webbrowser
import xml.etree.ElementTree as ET
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from . import session
from .costs import TIMEFRAME
from .data import load_cached_ohlcv
from .protection import ProtectionGuard, load_limits
from .regime import RegimeLimits, regime_indicators, unstable_mask

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
RISK_STATE = REPORTS / "risk_state.json"
PAPER = ROOT / "paper"
PROTECTION_STATE = PAPER / "protection_state.json"
DECISIONS_DB = PAPER / "decisions.sqlite"
TRADES_DB = PAPER / "trades.sqlite"
PAPER_CONFIG = ROOT / "configs" / "paper.json"
PROTECTION_CONFIG = ROOT / "configs" / "protection.json"
DATA_DIR = ROOT / "user_data" / "data" / "coinbase"

COINBASE_URL = "https://api.exchange.coinbase.com/products/{pair}/ticker"
KRAKEN_URL = "https://api.kraken.com/0/public/Ticker?pair={pair}"
FEEDS = (
    ("CoinDesk", "https://www.coindesk.com/arc/outboundfeeds/rss/"),
    ("Cointelegraph", "https://cointelegraph.com/rss"),
)
FEEDS_TIMEOUT = 6.0
NEWS_TTL = 300.0
ACTIONS = ("pause", "stop", "restart", "risk-resume")

_news_cache: dict[str, Any] = {"at": 0.0, "payload": None}


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def unavailable(reason: str) -> dict[str, Any]:
    return {"available": False, "reason": reason}


def _http_text(url: str, timeout: float = FEEDS_TIMEOUT) -> str:
    request = Request(url, headers={"User-Agent": "nottra-quant-dashboard/0.1 (local)"})
    with urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed https urls
        return response.read().decode("utf-8", errors="replace")


def _http_json(url: str, timeout: float = FEEDS_TIMEOUT) -> dict[str, Any]:
    return json.loads(_http_text(url, timeout))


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
    try:
        price = coinbase_price(pair, coinbase_url)
        return {
            "available": True,
            "pair": pair,
            "source": "coinbase",
            "price": price,
            "quote": "USD",
            "ts": now_iso(),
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
        "errors": errors,
    }


def _local_name(tag: str) -> str:
    return tag.split("}")[-1]


def _feed_timestamp(raw: str) -> float:
    if not raw:
        return 0.0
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
        "note": "context only: these headlines are not used to decide anything",
    }
    _news_cache.update({"at": time.time(), "payload": payload})
    return payload


def market_regime(pair: str = "BTC/USDT", data_dir: Path | None = None) -> dict[str, Any]:
    base = Path(data_dir) if data_dir is not None else DATA_DIR
    path = base / f"{pair.replace('/', '_')}-{TIMEFRAME}.feather"
    if not path.exists():
        return unavailable(f"no cached candles at {path.name}")
    limits = RegimeLimits()
    dataframe = load_cached_ohlcv(path).tail(400)
    if len(dataframe) < 50:
        return unavailable("not enough candles for ATR and ADX")
    frame = regime_indicators(dataframe)
    blocked = unstable_mask(dataframe, limits)
    row = frame.iloc[-1]
    return {
        "available": True,
        "pair": pair,
        "candle": str(row["date"]),
        "atr_pct": round(float(row["atr_pct"]), 4),
        "range_pct": round(float(row["range_pct"]), 4),
        "adx": round(float(row["adx"]), 2),
        "label": "instabile" if bool(blocked.iloc[-1]) else "calmo",
        "limits": limits.as_dict(),
        "source": path.name,
    }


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
    if write:
        target = Path(out_path) if out_path is not None else RISK_STATE
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def write_risk_state(guard: ProtectionGuard | None = None) -> dict[str, Any]:
    """Refresh reports/risk_state.json. Called by the risk command and the page."""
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
    connection = sqlite3.connect(path)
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
        connection.close()
    return {
        "available": True,
        "db": str(path),
        "protection_events": events,
        "decisions": decisions,
    }


def run_action(action: str) -> dict[str, Any]:
    """Run the real command, exactly as a person would type it."""
    if action not in ACTIONS:
        return {"code": 2, "output": f"unknown action: {action}", "action": action}
    import subprocess

    command = [sys.executable, "-m", "nottra_quant.cli", action]
    completed = subprocess.run(  # noqa: S603 - fixed command, no shell
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    output = (completed.stdout + completed.stderr).strip()
    return {"code": completed.returncode, "output": output, "action": action}


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Nottra Quant - local dashboard</title>
<style>
  :root { color-scheme: dark; }
  body { margin: 0; font: 15px/1.45 system-ui, sans-serif; background: #0d1117; color: #e6edf3; }
  header { padding: 18px 22px 10px; border-bottom: 1px solid #30363d; }
  h1 { margin: 0 0 6px; font-size: 20px; }
  .banner { background: #3d2b00; color: #ffd479; border: 1px solid #7a5c00; padding: 8px 12px;
            border-radius: 6px; font-weight: 600; display: inline-block; }
  main { padding: 18px 22px 40px; display: grid; gap: 16px; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); }
  section { background: #161b22; border: 1px solid #30363d; border-radius: 8px; padding: 14px 16px; }
  h2 { margin: 0 0 10px; font-size: 16px; color: #9ecbff; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td { text-align: left; padding: 4px 6px; border-bottom: 1px solid #21262d; vertical-align: top; }
  th { color: #8b949e; font-weight: 600; }
  .big { font-size: 26px; font-weight: 700; }
  .muted { color: #8b949e; font-size: 12px; }
  .bad { color: #ff7b72; }
  .ok { color: #3fb950; }
  .warn { color: #d29922; }
  button { background: #21262d; color: #e6edf3; border: 1px solid #30363d; border-radius: 6px;
           padding: 8px 12px; margin: 0 8px 8px 0; cursor: pointer; font-size: 14px; }
  button:hover { background: #30363d; }
  button.danger { border-color: #6e2320; color: #ffa198; }
  pre { background: #0b0f14; border: 1px solid #30363d; border-radius: 6px; padding: 10px;
        white-space: pre-wrap; font-size: 12px; max-height: 240px; overflow: auto; }
  ul { margin: 0; padding-left: 18px; }
  li { margin-bottom: 8px; }
  a { color: #9ecbff; }
</style>
</head>
<body>
<header>
  <h1>Nottra Quant - local dashboard</h1>
  <p class="banner">This system does not predict the future. All trading is simulated.</p>
  <p class="muted">127.0.0.1 only - no key - no paid service - no personal data</p>
</header>
<main>
  <section>
    <h2>Price</h2>
    <div id="price" class="big">...</div>
    <div id="price-meta" class="muted"></div>
  </section>
  <section>
    <h2>Risk</h2>
    <div id="risk">...</div>
  </section>
  <section>
    <h2>Market regime</h2>
    <div id="regime">...</div>
  </section>
  <section>
    <h2>Session</h2>
    <div id="session">...</div>
    <div style="margin-top:10px">
      <button onclick="act('pause')">Pausa</button>
      <button onclick="act('stop')" class="danger">Stop</button>
      <button onclick="act('restart')">Riavvio</button>
      <button onclick="act('risk-resume')">risk-resume</button>
    </div>
    <pre id="out">no command run yet</pre>
  </section>
  <section>
    <h2>Protection refusals</h2>
    <div id="events" class="muted">...</div>
  </section>
  <section>
    <h2>Last decisions</h2>
    <div id="decisions" class="muted">...</div>
  </section>
  <section>
    <h2>Headlines (context only)</h2>
    <div id="news" class="muted">...</div>
  </section>
</main>
<script>
const NA = "non disponibile";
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
async function getJson(url) {
  const response = await fetch(url, {cache: "no-store"});
  return {status: response.status, body: await response.json()};
}
async function refresh() {
  const price = await getJson("/api/price");
  const p = price.body;
  document.getElementById("price").textContent = p.available ? num(p.price) + " " + p.quote : NA;
  document.getElementById("price-meta").textContent =
    "source: " + p.source + " - pair " + p.pair + " - " + p.ts +
    (p.note ? " - " + p.note : "") +
    (Object.keys(p.errors || {}).length ? " - errors: " + JSON.stringify(p.errors) : "");

  const risk = (await getJson("/api/risk")).body;
  const halted = risk.halted
    ? '<div class="bad">HALTED: ' + esc(risk.halt_reason || "no reason stored") + "</div>"
    : (risk.paused
        ? '<div class="warn">entries blocked: the session is paused</div>'
        : '<div class="ok">entries allowed</div>');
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
      "<tr><th>ATR</th><td>" + num(regime.atr_pct) + " %</td></tr>" +
      "<tr><th>candle width</th><td>" + num(regime.range_pct) + " %</td></tr>" +
      "<tr><th>ADX</th><td>" + num(regime.adx) + "</td></tr>" +
      "<tr><th>limits</th><td class='muted'>ATR " + num(regime.limits.atr_pct_max) +
      " / width " + num(regime.limits.range_pct_max) + " / ADX " + num(regime.limits.adx_max) + "</td></tr>" +
      "</table><div class='muted'>candle " + esc(regime.candle) + "</div>"
    : NA + ": " + esc(regime.reason);

  const session = (await getJson("/api/status")).body;
  document.getElementById("session").innerHTML =
    "<table>" +
    "<tr><th>process</th><td>" + (session.running ? "running (pid " + session.pid + ")" : "not running") + "</td></tr>" +
    "<tr><th>paused</th><td>" + (session.paused ? "yes" : "no") + "</td></tr>" +
    "<tr><th>reason</th><td>" + esc(session.reason || NA) + "</td></tr>" +
    "</table>";

  const registry = (await getJson("/api/registry")).body;
  document.getElementById("events").innerHTML = registry.protection_events.length
    ? "<table><tr><th>time</th><th>pair</th><th>limit</th><th>reason</th></tr>" +
      registry.protection_events.map(r => "<tr><td>" + esc(r.ts) + "</td><td>" + esc(r.pair) +
        "</td><td>" + esc(r.limit_name) + "</td><td>" + esc(r.reason) + "</td></tr>").join("") + "</table>"
    : NA + (registry.available ? " (no refusal recorded)" : ": " + esc(registry.reason));
  document.getElementById("decisions").innerHTML = registry.decisions.length
    ? "<table><tr><th>time</th><th>pair</th><th>signal</th><th>price</th><th>reason</th></tr>" +
      registry.decisions.map(r => "<tr><td>" + esc(r.ts) + "</td><td>" + esc(r.pair) + "</td><td>" +
        esc(r.signal) + "</td><td>" + num(r.price) + "</td><td>" + esc(r.reason) + "</td></tr>").join("") + "</table>"
    : NA + (registry.available ? " (no decision yet)" : ": " + esc(registry.reason));

  const news = (await getJson("/api/news")).body;
  document.getElementById("news").innerHTML = news.items.length
    ? "<ul>" + news.items.map(item => "<li><a href='" + esc(item.link) + "' target='_blank' rel='noreferrer'>" +
        esc(item.title) + "</a><div class='muted'>" + esc(item.source) + " - " + esc(item.date) + "</div></li>").join("") + "</ul>"
    : NA + (Object.keys(news.errors || {}).length ? " (" + JSON.stringify(news.errors) + ")" : "");
}
async function act(name) {
  const out = document.getElementById("out");
  out.textContent = "running: nottra-quant " + name + " ...";
  const response = await fetch("/api/action", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({action: name})
  });
  const data = await response.json();
  out.textContent = "$ nottra-quant " + name + "\\nexit " + data.code + "\\n" + data.output;
  refresh();
}
refresh();
setInterval(refresh, 10000);
</script>
</body>
</html>
"""


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "NottraDashboard/0.1"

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

    def do_GET(self) -> None:  # noqa: N802 - http.server API
        if not self._local():
            self._json(403, {"error": "local access only"})
            return
        path = urlparse(self.path).path or "/"
        coinbase = getattr(self.server, "coinbase_url", COINBASE_URL)
        kraken = getattr(self.server, "kraken_url", KRAKEN_URL)
        if path == "/":
            self._send(200, PAGE, "text/html; charset=utf-8")
            return
        try:
            if path == "/api/price":
                self._json(200, live_price("BTC/USD", coinbase, kraken))
            elif path == "/api/risk":
                self._json(200, risk_state())
            elif path == "/api/registry":
                self._json(200, registry())
            elif path == "/api/regime":
                self._json(200, market_regime())
            elif path == "/api/news":
                self._json(200, news())
            elif path == "/api/status":
                self._json(200, session.status())
            else:
                self._json(404, {"error": f"no route {path}"})
        except Exception as exc:  # noqa: BLE001 - the page must answer, not crash
            self._json(500, {"error": f"{exc.__class__.__name__}: {exc}"})

    def do_POST(self) -> None:  # noqa: N802 - http.server API
        if not self._local():
            self._json(403, {"error": "local access only"})
            return
        path = urlparse(self.path).path
        if path != "/api/action":
            self._json(404, {"error": f"no route {path}"})
            return
        length = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            self._json(400, {"error": "body must be JSON"})
            return
        action = str(payload.get("action", ""))
        if action not in ACTIONS:
            self._json(400, {"error": f"unknown action: {action}"})
            return
        self._json(200, run_action(action))


def make_server(
    host: str = "127.0.0.1",
    port: int = 8787,
    coinbase_url: str = COINBASE_URL,
    kraken_url: str = KRAKEN_URL,
) -> ThreadingHTTPServer:
    if host not in ("127.0.0.1", "localhost"):
        raise ValueError("the dashboard binds 127.0.0.1 only")
    server = ThreadingHTTPServer((host, port), DashboardHandler)
    server.coinbase_url = coinbase_url  # type: ignore[attr-defined]
    server.kraken_url = kraken_url  # type: ignore[attr-defined]
    return server


def serve(
    host: str = "127.0.0.1",
    port: int = 8787,
    coinbase_url: str = COINBASE_URL,
    kraken_url: str = KRAKEN_URL,
    open_browser: bool = True,
) -> None:
    server = make_server(host, port, coinbase_url, kraken_url)
    url = f"http://{host}:{server.server_address[1]}/"
    print(f"nottra dashboard: {url}")
    print("local only; simulated trading; no key")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("dashboard stopped")
    finally:
        server.server_close()
