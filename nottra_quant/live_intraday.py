"""Block 56: candele intraday reali da Kraken (OHLC, intervalli 1/5/15/60 min).

Il payload (live.json) contiene per simbolo e timeframe le ultime candele,
la fonte, lo stato e l'ora di generazione in Europe/Rome. Se la fonte non
risponde o non copre un simbolo, lo stato dice "non raggiungibile": nessun
dato viene inventato.
"""
from __future__ import annotations

import json
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
ROME = ZoneInfo("Europe/Rome")
SOURCE = "Kraken pubblico"
MAX_CANDLES = 500

TIMEFRAME_MINUTES = {"1m": 1, "5m": 5, "15m": 15, "1h": 60}
PAIR_MAP = {
    "BTC": "XBTUSD",
    "ETH": "ETHUSD",
    "BNB": "BNBUSD",
    "SOL": "SOLUSD",
    "XRP": "XRPUSD",
    "SILVER": "SLVUSD",
    "GOLD": "XAUTUSD",
    "GLD": "GLDUSD",
}


def universe_symbols() -> list[str]:
    """Simboli dello scanner51 (da reports/block51.json, fallback fisso)."""
    path = ROOT / "reports" / "block51.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        rows = data.get("rows") or []
        syms = sorted({str(r.get("asset")) for r in rows if r.get("asset")})
        if syms:
            return syms
    except Exception:
        pass
    return sorted(PAIR_MAP)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def rome_now() -> datetime:
    return _utc_now().astimezone(ROME)


def iso_utc(ts: int) -> str:
    return datetime.fromtimestamp(int(ts), tz=UTC).isoformat()


def fetch_ohlc(pair: str, interval: int) -> list[list] | None:
    """Fetch recent OHLC candles from the Kraken public API."""
    url = f"https://api.kraken.com/0/public/OHLC?pair={pair}&interval={interval}"
    try:
        with urllib.request.urlopen(url, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None
    result = (data or {}).get("result") or {}
    for key in result:
        candles = result[key]
        if isinstance(candles, list) and candles:
            return candles
    return None


def candles_to_frames(candles: list[list]) -> list[dict[str, Any]]:
    """Convert raw Kraken candles into dicts with t/o/h/l/c."""
    out: list[dict[str, Any]] = []
    for c in candles[-MAX_CANDLES:]:
        try:
            ts, o, h, low, c = c[0], float(c[1]), float(c[2]), float(c[3]), float(c[4])
        except (IndexError, TypeError, ValueError):
            continue
        out.append({"t": iso_utc(ts), "o": o, "h": h, "l": low, "c": c})
    return out


def symbol_entry(symbol: str) -> dict[str, Any]:
    """Entry for one symbol: available timeframes or a clear 'not available'."""
    if symbol not in PAIR_MAP:
        return {
            "source": SOURCE,
            "status": "non raggiungibile",
            "reason": "coppia non disponibile su Kraken",
            "timeframes": {},
        }
    entry: dict[str, Any] = {"source": SOURCE, "status": "in uso", "reason": "", "timeframes": {}}
    for tf, minutes in TIMEFRAME_MINUTES.items():
        candles = fetch_ohlc(PAIR_MAP[symbol], minutes)
        if candles is None:
            entry["timeframes"][tf] = {
                "source": SOURCE,
                "status": "non raggiungibile",
                "reason": "Kraken non ha risposto per questo timeframe",
                "candles": [],
            }
            continue
        rows = candles_to_frames(candles)
        if not rows:
            entry["timeframes"][tf] = {
                "source": SOURCE,
                "status": "non raggiungibile",
                "reason": "nessuna candela valida",
                "candles": [],
            }
            continue
        entry["timeframes"][tf] = {
            "source": SOURCE,
            "status": "in uso",
            "reason": "",
            "candles": rows,
            "count": len(rows),
        }
    if not any(v.get("status") == "in uso" for v in entry["timeframes"].values()):
        return {
            "source": SOURCE,
            "status": "non raggiungibile",
            "reason": "nessuna coppia disponibile su Kraken",
            "timeframes": {},
        }
    return entry


def build_payload() -> dict[str, Any]:
    """Build the live payload (IT/EN data) from real Kraken data."""
    symbols: dict[str, Any] = {}
    for sym in universe_symbols():
        symbols[sym] = symbol_entry(sym)
    return {
        "generated_at": rome_now().isoformat(),
        "source": SOURCE,
        "symbols": symbols,
    }


def is_stale(payload: dict[str, Any], max_age_hours: float = 6.0) -> bool:
    """True when the payload is older than max_age_hours."""
    try:
        gen = datetime.fromisoformat(str(payload.get("generated_at")))
    except Exception:
        return True
    age = (_utc_now() - gen).total_seconds() / 3600.0
    return age > max_age_hours


def write_live_json(path: Path) -> Path:
    """Build the payload and write it as JSON."""
    payload = build_payload()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8")
    return path
