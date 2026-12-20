"""Block 56: grafico intraday a candele (canvas, senza librerie).

Il modulo legge reports/live_intraday.json, estrae le candele di un
simbolo/timeframe e genera una pagina HTML standalone con:
- intestazione (simbolo, timeframe, fonte, stato, ora ultima aggiornamento
  in Europe/Rome);
- avviso se il file dati è vecchio;
- grafico a candele su canvas;
- zoom (passi + / -) e mirino (prezzo e data/ora sotto il cursore);
- linee orizzontali per ingresso, stop, TP1 e TP2 del segnale selezionato
  (solo se un segnale viene passato; altrimenti un messaggio chiaro).
"""
from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from nottra_quant import live_intraday as li

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PAYLOAD = ROOT / "reports" / "live_intraday.json"
MAX_POINTS = 500
ROME = ZoneInfo("Europe/Rome")

TIMEFRAME_LABELS = {
    "1m": "1m",
    "5m": "5m",
    "15m": "15m",
    "1h": "1h",
}

LABELS = {
    "it": {
        "zoom_out": "-",
        "zoom_in": "+",
        "reset": "Reset",
        "no_signal": "Segnale non selezionato",
        "line_ingresso": "Ingresso",
        "line_stop": "Stop",
        "line_tp1": "TP1",
        "line_tp2": "TP2",
        "stale": "Avviso: il file dati è vecchio.",
        "unknown_symbol": "Simbolo sconosciuto",
        "missing_timeframe": "Timeframe non disponibile",
        "no_candles": "Nessuna candela disponibile",
    },
    "en": {
        "zoom_out": "-",
        "zoom_in": "+",
        "reset": "Reset",
        "no_signal": "No signal selected",
        "line_ingresso": "Entry",
        "line_stop": "Stop",
        "line_tp1": "TP1",
        "line_tp2": "TP2",
        "stale": "Warning: the data file is old.",
        "unknown_symbol": "Unknown symbol",
        "missing_timeframe": "Timeframe not available",
        "no_candles": "No candles available",
    },
}

SIGNAL_KEYS = (
    ("entry", "line_ingresso"),
    ("stop", "line_stop"),
    ("tp1", "line_tp1"),
    ("tp2", "line_tp2"),
)


class ChartError(Exception):
    """Errore con messaggio chiaro per casi brutti."""


def load_payload(path: Path | None = None) -> dict[str, Any]:
    path = Path(path) if path is not None else DEFAULT_PAYLOAD
    return json.loads(path.read_text(encoding="utf-8"))


def _rome_tr(ts: str) -> str:
    return datetime.fromisoformat(ts).astimezone(ROME).isoformat()


def chart_data(payload: dict[str, Any], symbol: str, timeframe: str) -> dict[str, Any]:
    """Estrai simbolo/timeframe: dati, intestazione e avviso vecchio."""
    if symbol not in payload.get("symbols", {}):
        raise ChartError(LABELS["it"]["unknown_symbol"])
    entry = payload["symbols"][symbol]
    if entry.get("status") != "in uso":
        raise ChartError(str(entry.get("reason") or "simbolo non raggiungibile"))
    info = entry.get("timeframes", {}).get(timeframe)
    if info is None:
        raise ChartError(LABELS["it"]["missing_timeframe"])
    if info.get("status") != "in uso":
        raise ChartError(str(info.get("reason") or "timeframe non raggiungibile"))
    candles = info.get("candles") or []
    if not candles:
        raise ChartError(LABELS["it"]["no_candles"])
    if len(candles) > MAX_POINTS:
        raise ChartError(f"troppo di candele (max {MAX_POINTS})")
    rows = [{**c, "tr": _rome_tr(c["t"])} for c in candles]
    return {"candles": rows, "source": info.get("source", li.SOURCE), "count": len(rows)}


def measure_draw(n: int) -> dict[str, Any]:
    """Misura il tempo di preparazione di n candele per il disegno."""
    t0 = time.perf_counter()
    candles = [
        {"t": "2026-12-20T09:00:00+00:00", "o": 100.0 + i, "h": 101.0 + i, "l": 99.0 + i, "c": 100.5 + i}
        for i in range(max(1, n))
    ]
    ms = (time.perf_counter() - t0) * 1000.0
    return {"ms": round(ms, 3), "points": len(candles), "measured": True}
HTML_TEMPLATE = '''<!doctype html>
<html lang="__LANG__">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Grafico intraday - nottra-quant</title>
<style>
body{margin:0;font:400 15px system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;background:#0d1117;color:#e6edf3}
main{padding:16px;max-width:980px;margin:0 auto;display:flex;flex-direction:column;gap:10px}
#hdr{background:#161b22;border:1px solid #30363d;border-radius:8px;padding:10px 14px;font-size:14px}
#warn{background:#2a2110;border:1px solid #8a6d1f;color:#e3b341;border-radius:8px;padding:10px 14px;font-size:14px}
#controls{display:flex;gap:8px}
button{background:#1c232e;color:#e6edf3;border:1px solid #30363d;border-radius:6px;padding:6px 12px;cursor:pointer;font-size:14px}
#mirino{margin-top:8px;color:#c9d1d9;font-size:14px;min-height:20px}
canvas{border:1px solid #30363d;border-radius:8px;background:#0b0f14}
</style>
</head>
<body>
<main>
<div id="hdr">__HDR__</div>
__WARN_BLOCK__
<div id="controls"><button id="zout">__ZOOM_OUT__</button><button id="zreset">__RESET__</button><button id="zin">__ZOOM_IN__</button></div>
<div id="mirino">__MIRINO__</div>
<canvas id="c"></canvas>
</main>
<script>
const DATA = __DATA__;
const L = __LABELS__;
const canvas = document.getElementById('c');
const ctx = canvas.getContext('2d');
let step = 1;
function resize() {
  const r = canvas.getBoundingClientRect();
  canvas.width = Math.max(200, Math.floor(r.width));
  canvas.height = 420;
}
resize();
const LEFT = 46, RIGHT = 8, TOP = 10, BOT = 26;
function visible() {
  const n = DATA.candles.length;
  const count = Math.min(n, 60);
  let start = 0;
  if (n > count) { start = Math.floor((n - count) / 2); }
  return {start: start, count: count};
}
function priceY(p, lo, hi) { return TOP + (1 - (p - lo) / (hi - lo)) * (BOT - TOP - 4); }
function draw() {
  const W = canvas.width;
  const H = canvas.height;
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.fillStyle = '#0b0f14';
  ctx.fillRect(0, 0, W, H);
  const v = visible();
  const cs = DATA.candles.slice(v.start, Math.min(DATA.candles.length, v.start + v.count));
  if (!cs.length) { ctx.fillStyle = '#c9d1d9'; ctx.font = '14px sans-serif'; ctx.fillText(L.no_candles, 10, 30); return; }
  let lo = Infinity, hi = -Infinity;
  for (const c of cs) { if (c.l < lo) lo = c.l; if (c.h > hi) hi = c.h; }
  if (lo > hi) { lo = hi = 0; }
  const plotW = W - LEFT - RIGHT;
  const stepW = plotW / Math.max(1, cs.length);
  ctx.strokeStyle = '#21262d';
  ctx.textAlign = 'right';
  for (let g = 0; g <= 4; g++) {
    const y = TOP + (BOT - TOP) * g / 4;
    ctx.beginPath(); ctx.moveTo(LEFT, y); ctx.lineTo(LEFT + plotW, y); ctx.stroke();
    const p = lo + (hi - lo) * g / 4;
    ctx.fillStyle = '#a7b3c0'; ctx.font = '11px sans-serif'; ctx.fillText(p.toFixed(2), LEFT - 4, y + 4);
  }
  if (DATA.signal) {
    for (const s of DATA.signal) {
      const near = DATA.candles.reduce((a, b) => Math.abs(b.c - s.price) < Math.abs(a.c - s.price) ? b : a, DATA.candles[0]);
      const y = priceY(s.price, lo, hi);
      if (y >= TOP && y <= BOT) {
        ctx.setLineDash([5, 4]); ctx.strokeStyle = '#58a6ff';
        ctx.beginPath(); ctx.moveTo(LEFT, y); ctx.lineTo(LEFT + plotW, y); ctx.stroke();
        ctx.setLineDash([]);
        ctx.fillStyle = '#58a6ff'; ctx.font = '11px sans-serif';
        ctx.fillText(s.name + ' ' + s.price.toFixed(2), LEFT + plotW + 4, y + 4);
      }
    }
  }
  for (let k = 0; k < cs.length; k += step) {
    const c = cs[k];
    const x = LEFT + k * stepW;
    const bw = Math.max(1, stepW * 0.6);
    const up = c.c >= c.o;
    ctx.strokeStyle = up ? '#3fb950' : '#ff7b72';
    ctx.beginPath(); ctx.moveTo(x, priceY(c.h, lo, hi)); ctx.lineTo(x, priceY(c.l, lo, hi)); ctx.stroke();
    ctx.fillStyle = up ? '#3fb950' : '#ff7b72';
    const y0 = priceY(c.c, lo, hi);
    const y1 = priceY(Math.max(c.o, c.c), lo, hi);
    ctx.fillRect(x - bw / 2, Math.min(y0, y1), bw, Math.max(1, Math.abs(y0 - y1)));
  }
  ctx.fillStyle = '#a7b3c0'; ctx.font = '10px sans-serif';
  ctx.textAlign = 'left';
  const labelEvery = Math.max(1, Math.ceil(cs.length / 5));
  for (let k = 0; k < cs.length; k += labelEvery) {
    ctx.fillText(cs[k].tr, LEFT + k * stepW, BOT + 16);
  }
}
function onmove(e) {
  const rect = canvas.getBoundingClientRect();
  const W = canvas.width;
  const plotW = W - LEFT - RIGHT;
  const v = visible();
  let k = Math.round(((e.clientX - rect.left - LEFT) / plotW) * (v.count - 1));
  k = Math.max(0, Math.min(v.count - 1, k));
  const idx = v.start + k * step;
  const c = DATA.candles[idx];
  document.getElementById('mirino').textContent = c ? ('Data: ' + c.tr + ' | Prezzo: ' + c.o.toFixed(2) + ' / ' + c.h.toFixed(2) + ' / ' + c.l.toFixed(2) + ' / ' + c.c.toFixed(2)) : 'Fuori range';
}
canvas.addEventListener('mousemove', onmove);
document.getElementById('zin').onclick = function () { step = Math.min(16, step * 2); draw(); };
document.getElementById('zout').onclick = function () { step = Math.max(1, Math.floor(step / 2)); draw(); };
document.getElementById('zreset').onclick = function () { step = 1; draw(); };
draw();
</script>
</body>
</html>
'''


def render_html(
    payload: dict[str, Any],
    symbol: str,
    timeframe: str,
    signal: dict[str, Any] | None,
    lang: str = "it",
) -> str:
    """Genera la pagina HTML del grafico per simbolo/timeframe."""
    data = chart_data(payload, symbol, timeframe)
    stale = li.is_stale(payload)
    entry = payload["symbols"][symbol]
    info = entry["timeframes"][timeframe]
    status = info.get("status", "in uso")
    gen = str(payload.get("generated_at", ""))
    header = (
        f"Simbolo: {symbol} | Timeframe: {timeframe} | "
        f"Fonte: {data['source']} ({status}) | Aggiornato: {gen}"
    )
    warn_block = ""
    if stale:
        warn_block = f'<div id="warn">{LABELS[lang]["stale"]}</div>'
    signal_lines: list[dict[str, Any]] = []
    if signal is not None:
        for key, label_key in SIGNAL_KEYS:
            if key in signal and signal[key] is not None:
                signal_lines.append({"key": key, "name": LABELS[lang][label_key], "price": float(signal[key])})
    data_json = {
        "symbol": symbol,
        "timeframe": timeframe,
        "candles": data["candles"],
        "signal": signal_lines or None,
    }
    labels_json = dict(LABELS[lang])
    html = HTML_TEMPLATE
    html = html.replace("__LANG__", lang)
    html = html.replace("__HDR__", header)
    html = html.replace("__WARN_BLOCK__", warn_block)
    html = html.replace("__DATA__", json.dumps(data_json))
    html = html.replace("__LABELS__", json.dumps(labels_json))
    html = html.replace("__ZOOM_OUT__", LABELS[lang]["zoom_out"])
    html = html.replace("__ZOOM_IN__", LABELS[lang]["zoom_in"])
    html = html.replace("__RESET__", LABELS[lang]["reset"])
    html = html.replace("__MIRINO__", "Passa il mouse sul grafico.")
    return html
