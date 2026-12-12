"""Block 13 B: phone alerts via public ntfy.sh (no account, no key).

Every event is written to a local JSONL register FIRST (or at least always),
then a POST is attempted. If ntfy is unreachable the event stays in the
register with ``delivered=False`` — never lost in silence.
"""
from __future__ import annotations

import contextlib
import json
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "reports" / "notifications.jsonl"
NTFY_BASE = "https://ntfy.sh"
# Public topic, chosen by the agent; anyone who knows it can subscribe.
TOPIC = "nottra-quant-ahsen-alerts-9f3k2"


def _ntfy_url() -> str:
    return f"{NTFY_BASE}/{TOPIC}"


def _post_ntfy(title: str, message: str, timeout: float = 10.0) -> tuple[bool, str]:
    """POST one alert; returns (ok, detail). No keys, public topic."""
    body = json.dumps({"topic": TOPIC, "title": title, "message": message,
                       "priority": 4, "tags": ["warning"]}).encode("utf-8")
    req = urllib.request.Request(_ntfy_url(), data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed public URL
            resp.read()
        return True, "ntfy.sh ha accettato il messaggio"
    except Exception as exc:  # noqa: BLE001 - declared, stored, never fatal
        return False, f"{exc.__class__.__name__}: {exc}"


def _append(record: dict[str, Any], log_path: Path | str = LOG) -> None:
    path = Path(log_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def notify(kind: str, what: str, *, price: float | None = None,
           reason: str = "", now: datetime | None = None,
           log_path: Path | str | None = None, sender=None) -> dict[str, Any]:
    """Record + attempt one alert. Returns the stored record.

    ``kind`` examples: open, close, reduce, protection, breaker, test.
    """
    if log_path is None:
        log_path = LOG  # resolved at runtime so tests can patch it
    stamp = now or datetime.now(UTC)
    price_text = f"prezzo {price:.2f}" if price is not None else "prezzo non disponibile"
    message = f"{what} — {price_text} — ora {stamp.isoformat()} — motivo: {reason or 'non specificato'}"
    title = f"Nottra Quant: {what}"
    send = sender or _post_ntfy
    try:
        delivered, detail = send(title, message)
    except Exception as exc:  # noqa: BLE001
        delivered, detail = False, f"{exc.__class__.__name__}: {exc}"
    record = {
        "ts": stamp.isoformat(), "kind": kind, "what": what,
        "price": price, "reason": reason, "message": message,
        "topic": TOPIC, "url": _ntfy_url(),
        "delivered": bool(delivered), "detail": detail,
        "sent_at": datetime.now(UTC).isoformat(),
    }
    _append(record, log_path)
    return record


def notify_quiet(kind: str, what: str, *, price: float | None = None,
                 reason: str = "", now: datetime | None = None) -> None:
    """Best-effort alert used by hooks; never raises, never blocks the caller."""
    with contextlib.suppress(Exception):  # an alert must never break protection/execution
        notify(kind, what, price=price, reason=reason, now=now, log_path=LOG,
               sender=_sender_override)


_sender_override = None  # test hook: sender callable injected by tests


def set_sender_override(sender) -> None:
    global _sender_override
    _sender_override = sender


def send_test(*, now: datetime | None = None, log_path: Path | str = LOG,
              sender=None, poll_url: str | None = None) -> dict[str, Any]:
    """Send a test alert and measure event->arrival time.

    Arrival is measured by polling the ntfy JSON stream (``?since=``) for a
    message with our marker; if polling fails we report the POST round-trip
    and say the arrival poll was not possible.
    """
    stamp = now or datetime.now(UTC)
    marker = f"notify-test {stamp.isoformat()}"
    t0 = datetime.now(UTC)
    record = notify("test", "Prova avviso (notify-test)",
                    price=None, reason=marker, now=stamp,
                    log_path=log_path, sender=sender)
    post_s = (datetime.now(UTC) - t0).total_seconds()
    arrival_s: float | None = None
    if record["delivered"]:
        # Poll our own topic stream briefly for the marker.
        url = poll_url or f"{_ntfy_url()}/json?since={int(t0.timestamp()) - 10}&poll=1"
        deadline = t0.timestamp() + 15.0
        while datetime.now(UTC).timestamp() < deadline:
            try:
                req = urllib.request.Request(url, headers={"Accept": "application/json"})
                with urllib.request.urlopen(req, timeout=5) as resp:  # noqa: S310
                    for raw in resp:
                        try:
                            item = json.loads(raw)
                        except ValueError:
                            continue
                        if marker in str(item.get("message", "")):
                            arrival_s = datetime.now(UTC).timestamp() - t0.timestamp()
                            break
                if arrival_s is not None:
                    break
            except Exception:  # noqa: BLE001 - polling is best-effort, declared
                break
    result = dict(record)
    result["post_seconds"] = round(post_s, 3)
    result["arrival_seconds"] = round(arrival_s, 3) if arrival_s is not None else None
    result["arrival_note"] = (
        "arrivo misurato leggendo il flusso pubblico ntfy" if arrival_s is not None
        else "arrivo non misurato via polling (tempo POST riportato); apri l'app ntfy per vedere il messaggio")
    # amend the stored record's timing by appending a timing line too
    _append({"ts": datetime.now(UTC).isoformat(), "kind": "test_timing",
             "what": marker, "delivered": record["delivered"],
             "post_seconds": result["post_seconds"],
             "arrival_seconds": result["arrival_seconds"]}, log_path)
    return result


def load_notifications(limit: int = 20, log_path: Path | str = LOG) -> dict[str, Any]:
    path = Path(log_path)
    rows: list[dict[str, Any]] = []
    if path.exists():
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines()[-400:]:
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    real = [r for r in rows if r.get("kind") != "test_timing"][-limit:]
    return {"available": path.exists(), "topic": TOPIC, "url": _ntfy_url(),
            "notifications": list(reversed(real)), "total": len(rows),
            "note": "ultimi avvisi: inviato = ntfy.sh ha risposto OK; non inviato = evento salvato qui, da controllare"}
