"""Block 18: declared extended universe (liquid ETF/stocks), daily data.

The instrument list lives in ``configs/extended_universe.json`` (readable,
one market and one currency per instrument). Prices are daily closes from
the free Yahoo Finance chart API (no key, no paid service), saved in the
existing Block 9 universe cache (``user_data/universe/<SYMBOL>.csv``) with
the download date in the manifest. A failed download is declared in the
manifest and in this module's status; no price is ever invented. Stock
data are daily, not intraday, and follow the US market timezone/close.
"""

from __future__ import annotations

import csv
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from .files import atomic_write_json
from .universe_data import _write_asset, stooq_daily_close

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "configs" / "extended_universe.json"
UNIVERSE_DIR = ROOT / "user_data" / "universe"
MANIFEST_PATH = UNIVERSE_DIR / "manifest.json"
STALE_DAYS = 7


def load_instruments(path: Path | None = None) -> list[dict[str, Any]]:
    """Declared instruments from the JSON config (never code-only)."""
    target = Path(path) if path is not None else CONFIG_PATH
    payload = json.loads(target.read_text(encoding="utf-8"))
    return list(payload.get("instruments") or [])


def extended_symbols(path: Path | None = None) -> tuple[str, ...]:
    return tuple(str(i["symbol"]) for i in load_instruments(path))


def _load_manifest() -> dict[str, Any]:
    if not MANIFEST_PATH.exists():
        return {"assets": {}}
    try:
        data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"assets": {}}
    if not isinstance(data, dict):
        return {"assets": {}}
    data.setdefault("assets", {})
    return data


def download_extended(session: Any = None, *, symbols: tuple[str, ...] | None = None) -> dict[str, Any]:
    """Download each missing/failed symbol; keep failures declared.

    Existing good CSV files are kept (same files Block 9 uses). Returns the
    summary dict also written into the manifest under each symbol.
    """
    wanted = symbols or extended_symbols()
    manifest = _load_manifest()
    assets: dict[str, Any] = dict(manifest.get("assets") or {})
    now_iso = datetime.now(UTC).isoformat()
    for symbol in wanted:
        csv_path = UNIVERSE_DIR / f"{symbol}.csv"
        existing = assets.get(symbol) or {}
        keep_existing = False
        if csv_path.exists() and existing.get("ok") and existing.get("rows"):
            try:
                with csv_path.open(newline="", encoding="utf-8") as fh:
                    row_count = sum(1 for _ in csv.reader(fh)) - 1
                keep_existing = row_count >= int(existing.get("rows") or 0)
            except (OSError, ValueError, TypeError):
                keep_existing = False
        if keep_existing:
            continue
        try:
            frame = stooq_daily_close(symbol, session=session)
            if frame.empty:
                raise RuntimeError(f"empty daily history for {symbol}")
            frame = frame.copy()
            frame["date"] = pd.to_datetime(frame["date"], utc=True).dt.normalize()
            info = _write_asset(symbol, frame, UNIVERSE_DIR)
            info.update({
                "source": "Yahoo Finance chart API (public, no key), daily closes",
                "downloaded_at": now_iso,
                "ok": True,
            })
        except Exception as exc:  # noqa: BLE001 - declared, never invented
            info = {
                "file": f"{symbol}.csv",
                "rows": 0,
                "first": None,
                "last": None,
                "source": "Yahoo Finance chart API (public, no key), daily closes",
                "downloaded_at": now_iso,
                "ok": False,
                "error": f"{type(exc).__name__}: {exc}",
            }
        assets[symbol] = info
    manifest["assets"] = assets
    if not manifest.get("downloaded_at") or manifest.get("downloaded_at") == "synthetic-test-data":
        manifest["downloaded_at"] = now_iso
    UNIVERSE_DIR.mkdir(parents=True, exist_ok=True)
    atomic_write_json(MANIFEST_PATH, manifest)
    return {"downloaded_at": now_iso, "assets": {s: assets.get(s) for s in wanted}}


def instrument_status(*, now: datetime | None = None, stale_days: int = STALE_DAYS) -> dict[str, Any]:
    """Last real close per instrument, its age and a stale flag. No invention."""
    stamp = now or datetime.now(UTC)
    manifest = _load_manifest()
    assets = manifest.get("assets") or {}
    rows: list[dict[str, Any]] = []
    for inst in load_instruments():
        symbol = str(inst["symbol"])
        meta = assets.get(symbol) or {}
        last_date = meta.get("last")
        price: float | None = None
        csv_path = UNIVERSE_DIR / f"{symbol}.csv"
        if csv_path.exists():
            try:
                frame = pd.read_csv(csv_path, parse_dates=["date"])
                if not frame.empty:
                    frame["date"] = pd.to_datetime(frame["date"], utc=True)
                    last_row = frame.sort_values("date").iloc[-1]
                    price = float(last_row["close"])
                    last_date = pd.Timestamp(last_row["date"]).strftime("%Y-%m-%d")
            except (OSError, ValueError, KeyError) as exc:
                meta = {**meta, "error": f"{type(exc).__name__}: {exc}"}
        age_days: int | None = None
        if last_date:
            try:
                last_dt = datetime.fromisoformat(str(last_date)).replace(tzinfo=UTC)
                age_days = (stamp.date() - last_dt.date()).days
            except ValueError:
                age_days = None
        stale = bool(meta.get("ok") and age_days is not None and age_days > stale_days)
        missing = not bool(meta.get("ok")) or price is None
        rows.append({
            "symbol": symbol,
            "name": inst.get("name"),
            "market": inst.get("market"),
            "currency": inst.get("currency"),
            "price": price,
            "last_date": last_date,
            "age_days": age_days,
            "stale": stale,
            "available": not missing,
            "note": (
                "simbolo non scaricato (vedi manifest)" if missing
                else ("dato vecchio: oltre " + str(stale_days) + " giorni" if stale
                      else "dato giornaliero aggiornato")
            ),
            "source": meta.get("source"),
            "downloaded_at": meta.get("downloaded_at"),
        })
    return {
        "read_at": stamp.isoformat(),
        "source": "Yahoo Finance chart API (public, no key), daily closes",
        "note": "Dati azionari giornalieri, non intraday. Attenzione a fuso e chiusura mercati USA.",
        "instruments": rows,
    }
