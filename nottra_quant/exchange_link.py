"""Block 28: guided exchange link wizard — read-only balance probe.

The wizard saves the keys ONLY to ``configs/live.local.json``
(git-ignored, already covered by the Block 14 mode gate: paper stays
the default, live still needs the handwritten confirmation sentence
and a completed dry-run). No key ever appears in a log, a response, a
report or the dashboard: error texts are scrubbed of the key/secret
values and say only the Italian reason.

"No connection to a real exchange in this block" (declared): the probe
function takes a ``client_factory`` — production builds a real ccxt
client, tests pass a fake one. A real exchange connection has NOT
been measured in Block 28; the fake-probe paths are the ones tested.

The probe sends NO order. It only reads the balance.
"""
from __future__ import annotations

import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
KEYS_PATH = ROOT / "configs" / "live.local.json"
LOG = logging.getLogger("nottra_quant.exchange_link")

# Canonical list (the wizard select is generated from this code list).
EXCHANGES: tuple[str, ...] = (
    "Binance", "Coinbase", "Kraken", "Bybit", "OKX",
    "KuCoin", "Bitstamp", "Gate.io", "Bitget", "MEXC",
)
# Ids real ccxt uses (lowercase, spaces removed). Mapping only.
CCXT_IDS = {
    "Binance": "binance", "Coinbase": "coinbase", "Kraken": "kraken",
    "Bybit": "bybit", "OKX": "okx", "KuCoin": "kucoin",
    "Bitstamp": "bitstamp", "Gate.io": "gate", "Bitget": "bitget",
    "MEXC": "mexc",
}

MSG_OK = "collegato, saldo letto"
MSG_MISSING_KEY = "chiave assente: incolla chiave e segreto"
MSG_WRONG_KEY = "chiave sbagliata"
MSG_NO_PERMISSION = "permessi insufficienti"
MSG_UNREACHABLE = "exchange non raggiungibile"
MSG_RATE_LIMIT = "limite di richieste"
MSG_UNKNOWN_EXCHANGE = "exchange non in elenco"

_FIELDS = ("key", "secret")


def list_exchanges() -> list[str]:
    return list(EXCHANGES)


def _scrub(text: str, *secrets: str) -> str:
    out = str(text)
    for s in secrets:
        if s:
            out = out.replace(s, "***")
    return out


def save_live_keys(exchange: str, key: str, secret: str,
                   path: Path | None = None) -> dict[str, Any]:
    """Write key+secret to the git-ignored local file only.

    Returns a payload WITHOUT the key values (safe for response/logs).
    """
    target = Path(path) if path is not None else KEYS_PATH
    if exchange not in EXCHANGES:
        return {"ok": False, "message": MSG_UNKNOWN_EXCHANGE, "exchange": exchange}
    key = (key or "").strip()
    secret = (secret or "").strip()
    if not key or not secret:
        return {"ok": False, "message": MSG_MISSING_KEY, "exchange": exchange}
    from .files import atomic_write_json

    payload = {"exchange": {"name": exchange.lower(), "key": key, "secret": secret}}
    target.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(target, payload)
    LOG.info("exchange keys saved locally for %s (values not logged)", exchange)
    return {"ok": True, "exchange": exchange, "keys_file": str(target),
            "note": "chiavi solo nel file locale; paper resta il default"}


def _load_keys(path: Path | None = None) -> dict[str, Any]:
    target = Path(path) if path is not None else KEYS_PATH
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - missing/bad file = no keys
        return {}
    ex = raw.get("exchange") if isinstance(raw.get("exchange"), dict) else raw
    return {"key": str(ex.get("key") or "").strip(),
            "secret": str(ex.get("secret") or "").strip(),
            "exchange": str(ex.get("name") or "")}


def _classify(exc: Exception) -> str:
    """Map ccxt/network errors to the plain Italian reason (no values)."""
    name = exc.__class__.__name__.lower()
    text = str(exc).lower()
    if "ratelimit" in name or "429" in text or "too many" in text or "rate limit" in text:
        return MSG_RATE_LIMIT
    if ("permission" in name or "forbidden" in name or "403" in text
            or "insufficient" in text or "permission" in text):
        return MSG_NO_PERMISSION
    if ("authentication" in name or "unauthorized" in name
            or "401" in text or "invalid api" in text or "api key" in text
            or "signature" in text or "auth" in name):
        return MSG_WRONG_KEY
    if ("timeout" in name or "network" in name or "connect" in name
            or "503" in text or "502" in text or "exchange" in name):
        return MSG_UNREACHABLE
    return f"{MSG_UNREACHABLE}: {exc.__class__.__name__}"


def default_client_factory(exchange: str, key: str, secret: str) -> Any:
    """Real ccxt client. Only used when the user presses 'Prova collegamento'."""
    import ccxt

    cls = getattr(ccxt, CCXT_IDS[exchange])
    return cls({"apiKey": key, "secret": secret, "timeout": 15000, "enableRateLimit": True})


def probe_exchange(exchange: str, key: str = "", secret: str = "",
                   *, keys_path: Path | None = None,
                   client_factory: Callable[[str, str, str], Any] = default_client_factory,
                   save: bool = True) -> dict[str, Any]:
    """Save the pasted keys (unless save=False) and read the balance only.

    Never sends an order. Returns the Italian outcome; key values are
    scrubbed from every message and never returned.
    """
    name = exchange.strip()
    if name not in EXCHANGES:
        return {"ok": False, "message": MSG_UNKNOWN_EXCHANGE, "exchange": name,
                "real_connection": False}
    stored = _load_keys(keys_path)
    k = (key or stored.get("key") or "").strip()
    s = (secret or stored.get("secret") or "").strip()
    if not k or not s:
        return {"ok": False, "message": MSG_MISSING_KEY, "exchange": name,
                "real_connection": False}
    secrets = (k, s)
    if save:
        saved = save_live_keys(name, k, s, path=keys_path)
        if not saved.get("ok"):
            return {"ok": False, "message": saved.get("message", MSG_MISSING_KEY),
                    "exchange": name, "real_connection": False}
    try:
        client = client_factory(name, k, s)
        balance = client.fetch_balance()
    except Exception as exc:  # noqa: BLE001 - any failure is explained plainly
        msg = _scrub(_classify(exc), *secrets)
        LOG.warning("exchange probe failed for %s: %s", name, msg)
        return {"ok": False, "message": msg, "exchange": name,
                "real_connection": False}
    total = (balance or {}).get("total") or {}
    shown = {str(c): float(v) for c, v in total.items()
             if isinstance(v, (int, float)) and v}
    return {"ok": True, "message": MSG_OK, "exchange": name,
            "balance": shown, "real_connection": False,
            "note": "saldo letto in sola lettura; nessun ordine inviato"}
