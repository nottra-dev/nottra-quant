"""Block 14: one code path, paper by default, live only behind hard gates.

The switch is ``mode: paper | live`` in the Freqtrade config. Missing field
means paper. Live refuses to start unless ALL of these hold:

1. a handwritten confirmation file exists (``paper/LIVE_CONFIRMATION.txt``)
   with the exact sentence ``I understand this uses real money`` — written by
   the person, never by this code, never created by the dashboard;
2. API keys exist and are non-empty, read only from the git-ignored local
   file ``configs/live.local.json`` (see ``configs/config.example.json``);
3. a dry-run was completed first (``paper/dryrun_done.json`` stamped).

The same ProtectionGuard, limits and decision log apply in both modes. This
module never sends an order: it only decides whether a live start or order
is allowed, and raises :class:`LiveBlocked` with a plain reason otherwise.
The paper broker remains the execution engine used here; a real exchange
adapter (Freqtrade in live mode) must pass the same gate via
:func:`assert_live_allowed` before any order path runs.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
PAPER = ROOT / "paper"
CONFIGS = ROOT / "configs"
DEFAULT_CONFIG = CONFIGS / "paper.json"
LIVE_KEYS_FILE = CONFIGS / "live.local.json"
CONFIRMATION_FILE = PAPER / "LIVE_CONFIRMATION.txt"
DRYRUN_FILE = PAPER / "dryrun_done.json"
CONFIRMATION_TEXT = "I understand this uses real money"


class LiveBlocked(RuntimeError):
    """Live refused to start. The message is the plain reason."""


@dataclass(frozen=True)
class ModeState:
    mode: str = "paper"
    dry_run: bool = True
    exchange: str = ""
    pair_whitelist: tuple[str, ...] = ()
    keys_loaded: bool = False
    keys_source: str = ""
    confirmation_ok: bool = False
    confirmation_ts: str | None = None
    confirmation_text_ok: bool = False
    dryrun_done: bool = False
    dryrun_ts: str | None = None

    @property
    def is_live(self) -> bool:
        return self.mode == "live"

    def blockers(self) -> list[str]:
        if not self.is_live:
            return []
        out: list[str] = []
        if self.dry_run:
            out.append("dry_run e vero in modalita live: metti dry_run false solo dopo la prova")
        if not self.keys_loaded:
            out.append(f"chiavi API mancanti o vuote: crea {LIVE_KEYS_FILE.name} (vedi config.example.json)")
        if not self.confirmation_ok:
            out.append("conferma scritta mancante: crea paper/LIVE_CONFIRMATION.txt con la frase esatta")
        if not self.dryrun_done:
            out.append("dry-run non fatto: completa prima una sessione paper e salva paper/dryrun_done.json")
        return out

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "is_live": self.is_live,
            "dry_run": self.dry_run,
            "exchange": self.exchange,
            "pair_whitelist": list(self.pair_whitelist),
            "keys_loaded": self.keys_loaded,
            "keys_source": self.keys_source,
            "confirmation_ok": self.confirmation_ok,
            "confirmation_ts": self.confirmation_ts,
            "dryrun_done": self.dryrun_done,
            "dryrun_ts": self.dryrun_ts,
            "blockers": self.blockers(),
            "can_go_live": not self.blockers(),
            "note": ("paper di default; live richiede conferma scritta, chiavi solo nel "
                     "file locale non versionato e dry-run completato prima"),
        }


def _load_json(path: Path) -> dict[str, Any]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def read_mode(config_path: Path | str | None = None) -> str:
    """Mode from config; missing or unreadable field means paper."""
    path = Path(config_path) if config_path is not None else DEFAULT_CONFIG
    raw = _load_json(path)
    value = str(raw.get("mode") or "paper").strip().lower()
    return value if value in ("paper", "live") else "paper"


def _read_confirmation(path: Path) -> tuple[bool, str | None, bool]:
    if not path.exists():
        return False, None, False
    try:
        text = path.read_text(encoding="utf-8", errors="ignore").strip()
    except OSError:
        return False, None, False
    text_ok = text == CONFIRMATION_TEXT
    try:
        stamp = datetime.fromtimestamp(path.stat().st_mtime, tz=UTC).isoformat()
    except OSError:
        stamp = None
    return text_ok, stamp, text_ok


def _read_dryrun(path: Path) -> tuple[bool, str | None]:
    if not path.exists():
        return False, None
    raw = _load_json(path)
    done = bool(raw.get("done"))
    stamp = str(raw.get("ts")) if raw.get("ts") else None
    if stamp is None:
        try:
            stamp = datetime.fromtimestamp(path.stat().st_mtime, tz=UTC).isoformat()
        except OSError:
            stamp = None
    return done, stamp


def load_live_keys(path: Path | str | None = None) -> dict[str, str]:
    """Keys from the local unversioned file only. Empty when missing/blank."""
    target = Path(path) if path is not None else LIVE_KEYS_FILE
    raw = _load_json(target)
    key = str(raw.get("key") or "").strip()
    secret = str(raw.get("secret") or "").strip()
    return {"key": key, "secret": secret} if key and secret else {"key": "", "secret": ""}


def mode_state(
    config_path: Path | str | None = None,
    *,
    keys_path: Path | str | None = None,
    confirmation_path: Path | str | None = None,
    dryrun_path: Path | str | None = None,
) -> ModeState:
    cfg_path = Path(config_path) if config_path is not None else DEFAULT_CONFIG
    raw = _load_json(cfg_path)
    mode = str(raw.get("mode") or "paper").strip().lower()
    if mode not in ("paper", "live"):
        mode = "paper"
    exchange = raw.get("exchange") if isinstance(raw.get("exchange"), dict) else {}
    dry_run = bool(raw.get("dry_run", True))
    pairs = exchange.get("pair_whitelist") or ()
    keys = load_live_keys(keys_path)
    ok, c_ts, text_ok = _read_confirmation(
        Path(confirmation_path) if confirmation_path is not None else CONFIRMATION_FILE)
    done, d_ts = _read_dryrun(Path(dryrun_path) if dryrun_path is not None else DRYRUN_FILE)
    return ModeState(
        mode=mode,
        dry_run=dry_run,
        exchange=str(exchange.get("name") or ""),
        pair_whitelist=tuple(str(p) for p in pairs),
        keys_loaded=bool(keys["key"] and keys["secret"]),
        keys_source=str(Path(keys_path) if keys_path is not None else LIVE_KEYS_FILE),
        confirmation_ok=ok,
        confirmation_ts=c_ts,
        confirmation_text_ok=text_ok,
        dryrun_done=done,
        dryrun_ts=d_ts,
    )


def assert_live_allowed(state: ModeState | None = None, **kwargs: Any) -> ModeState:
    """Raise LiveBlocked unless every live gate passes. Paper always passes."""
    current = state or mode_state(**kwargs)
    blockers = current.blockers()
    if blockers:
        raise LiveBlocked("LIVE BLOCCATO: " + "; ".join(blockers))
    return current


def mark_dryrun_done(path: Path | str | None = None) -> dict[str, Any]:
    """Record that a dry-run session finished. The only way to satisfy gate 3."""
    from .files import atomic_write_json

    target = Path(path) if path is not None else DRYRUN_FILE
    payload = {"done": True, "ts": datetime.now(UTC).isoformat()}
    atomic_write_json(target, payload)
    return payload


def requested_switch_ok(requested: str, typed: str) -> tuple[bool, str]:
    """Dashboard switch gate: live needs token (handled by caller) + typed text."""
    if requested not in ("paper", "live"):
        return False, "mode must be paper or live"
    if requested == "paper":
        return True, "paper selected"
    if (typed or "").strip() == CONFIRMATION_TEXT:
        return True, "live confirmation typed"
    return False, "live refused: type the exact confirmation sentence"


def switch_mode(
    requested: str,
    typed: str = "",
    *,
    config_path: Path | str | None = None,
) -> dict[str, Any]:
    """Write mode into the config. Live here only records intent; the start
    gate (assert_live_allowed) still refuses without keys/confirmation/dry-run."""
    ok, reason = requested_switch_ok(requested, typed)
    if not ok:
        return {"ok": False, "reason": reason, "mode": read_mode(config_path)}
    from .files import atomic_write_json

    target = Path(config_path) if config_path is not None else DEFAULT_CONFIG
    raw = _load_json(target)
    raw["mode"] = requested
    if requested == "live":
        raw.setdefault("dry_run", False)
    else:
        raw["dry_run"] = True
    atomic_write_json(target, raw)
    state = mode_state(target)
    return {"ok": True, "reason": reason, "mode": requested,
            "state": state.to_dict(),
            "note": "live parte solo se chiavi, conferma scritta e dry-run sono presenti"}
