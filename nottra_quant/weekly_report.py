"""Block 16: weekly report from the forward register and the decision log.

Writes ``reports/weekly-YYYY-WW.md`` for the last full ISO week:
start/end equity from the forward register, variation, week's max
drawdown, number of decisions, protections that fired and why, profile
state, and one honest line about what still cannot be said.

If the register holds fewer than 7 days in the week, the report says
"insufficient data: X of 7 days" instead of filling gaps with invented
numbers. Every number comes from the files named in the report.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from .decisions import DecisionLog
from .files import atomic_write_text
from .forward import LOG as FORWARD_LOG

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
PROFILES_JSON = REPORTS / "block12_profiles.json"
DEFAULT_DB = ROOT / "paper" / "decisions.sqlite"


def week_bounds(now: datetime | None = None) -> tuple[datetime, datetime, str]:
    """Last full ISO week (Mon 00:00 UTC .. Sun 24:00 UTC) and its label."""
    now = now or datetime.now(UTC)
    today = now.date()
    # Monday of the current week; the report covers the week before it.
    monday = today - timedelta(days=today.weekday())
    start_date = monday - timedelta(days=7)
    iso = start_date.isocalendar()
    label = f"weekly-{iso[0]}-W{iso[1]:02d}.md"
    start = datetime(start_date.year, start_date.month, start_date.day, tzinfo=UTC)
    end = start + timedelta(days=7) - timedelta(microseconds=1)
    return start, end, label


def load_forward_rows(log_path: Path = FORWARD_LOG) -> list[dict[str, Any]]:
    path = Path(log_path)
    rows: list[dict[str, Any]] = []
    if not path.exists():
        return rows
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if line.strip():
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    return [r for r in rows if r.get("date")]


def week_slice(rows: list[dict[str, Any]], start: datetime, end: datetime) -> list[dict[str, Any]]:
    out = []
    for r in rows:
        try:
            d = datetime.fromisoformat(str(r["date"])).date()
        except ValueError:
            continue
        if start.date() <= d <= end.date():
            out.append(r)
    return sorted(out, key=lambda r: str(r["date"]))


def equity_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Start/end equity, variation, max drawdown from the register rows."""
    values = []
    for r in rows:
        v = r.get("equity", r.get("portfolio_value"))
        if isinstance(v, (int, float)):
            values.append(float(v))
    if not values:
        return {"start": None, "end": None, "change_pct": None, "max_dd_pct": None, "points": 0}
    first, last = values[0], values[-1]
    peak = values[0]
    max_dd = 0.0
    for v in values:
        peak = max(peak, v)
        if peak > 0:
            max_dd = min(max_dd, v / peak - 1.0)
    return {
        "start": round(first, 2),
        "end": round(last, 2),
        "change_pct": round((last / first - 1.0) * 100.0, 2) if first else None,
        "max_dd_pct": round(max_dd * 100.0, 2),
        "points": len(values),
    }


def decisions_in_window(db_path: Path, start: datetime, end: datetime) -> dict[str, Any]:
    """Decision counts and protection events from the SQLite log."""
    out: dict[str, Any] = {"decisions": 0, "enter": 0, "exit": 0, "hold": 0,
                           "protections": [], "available": False}
    path = Path(db_path)
    if not path.exists():
        return out
    log = DecisionLog(path)
    try:
        start_s, end_s = start.isoformat(), end.isoformat()
        rows = [r for r in log.rows(limit=100_000) if start_s <= r.ts <= end_s]
        out["decisions"] = len(rows)
        out["enter"] = sum(1 for r in rows if r.signal == "enter")
        out["exit"] = sum(1 for r in rows if r.signal == "exit")
        out["hold"] = sum(1 for r in rows if r.signal == "hold")
        events = log.protection_events_since(start_s, end_s) if hasattr(log, "protection_events_since") else []
        out["protections"] = events
        out["available"] = True
    finally:
        log.close()
    return out


def profiles_state(profiles_path: Path = PROFILES_JSON) -> list[str]:
    path = Path(profiles_path)
    if not path.exists():
        return ["profili non misurati (file assente)"]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return ["profili non misurati (file illeggibile)"]
    lines = []
    for name, p in (data.get("profiles") or {}).items():
        ret, shp, dd = p.get("total_return_pct"), p.get("sharpe"), p.get("max_drawdown_pct")
        if ret is None:
            lines.append(f"- {name}: non misurato")
        else:
            lines.append(f"- {name}: ritorno {float(ret):+.2f}%, Sharpe {float(shp):.2f}, "
                         f"drawdown {float(dd):.2f}% (fuori campione, {data.get('window', {}).get('kind', 'dati committati')})")
    return lines or ["profili non misurati"]


def _num(value: Any, suffix: str = "") -> str:
    return "non misurato" if value is None else f"{value}{suffix}"


def build_report(now: datetime | None = None, *, forward_log: Path = FORWARD_LOG,
                 db_path: Path = DEFAULT_DB, profiles_path: Path = PROFILES_JSON,
                 out_path: Path | None = None) -> Path:
    start_dt, end_dt, label = week_bounds(now)
    rows = week_slice(load_forward_rows(Path(forward_log)), start_dt, end_dt)
    days_present = len({str(r["date"]) for r in rows})
    sufficient = days_present >= 7
    eq = equity_stats(rows)
    dec = decisions_in_window(Path(db_path), start_dt, end_dt)
    prots: Counter[str] = Counter()
    reasons: dict[str, str] = {}
    for e in dec["protections"]:
        name = str(e.get("limit_name") or e.get("limit") or "ignoto")
        prots[name] += 1
        reasons.setdefault(name, str(e.get("reason") or ""))
    lines = [
        "# Report settimanale — " + label.removeprefix("weekly-").removesuffix(".md"),
        "",
        f"Settimana: {start_dt.date()} → {end_dt.date()} (ultima settimana ISO completa).",
        "Solo paper. Nessun ordine reale, nessuna promessa di rendimento.",
        "",
        "## Patrimonio (registro forward)",
        "",
    ]
    if not rows:
        lines.append("- nessun punto nel registro per questa settimana")
    elif not sufficient:
        lines.append(f"- dati insufficienti: {days_present} giorni su 7 coperti dal registro")
        lines.append(f"- patrimonio inizio settimana: {_num(eq['start'])}")
        lines.append(f"- patrimonio fine settimana: {_num(eq['end'])}")
        lines.append("- variazione e drawdown non calcolati: servono 7 punti giornalieri")
    else:
        lines += [
            f"- patrimonio inizio settimana: {_num(eq['start'])} USD paper",
            f"- patrimonio fine settimana: {_num(eq['end'])} USD paper",
            f"- variazione: {_num(eq['change_pct'], '%')}",
            f"- drawdown massimo della settimana: {_num(eq['max_dd_pct'], '%')}",
            f"- punti giornalieri nel registro: {eq['points']}",
        ]
    lines += ["", "## Decisioni", ""]
    if dec["available"]:
        lines += [
            f"- decisioni totali: {dec['decisions']} "
            f"({dec['enter']} enter, {dec['exit']} exit, {dec['hold']} hold)",
        ]
    else:
        lines.append("- registro decisioni non disponibile (nessun file SQLite)")
    lines += ["", "## Protezioni scattate", ""]
    if not dec["available"]:
        lines.append("- non misurabile: registro decisioni assente")
    elif not prots:
        lines.append("- nessuna protezione scattata nella settimana")
    else:
        for name, n in prots.most_common():
            why = reasons.get(name) or "motivo nel registro decisioni"
            lines.append(f"- {name}: {n} volta/e — {why}")
    lines += ["", "## Stato dei profili (fuori campione committato)", ""]
    lines += profiles_state(Path(profiles_path))
    lines += [
        "",
        "## Cosa non si può ancora dire",
        "",
        "- Questo report descrive una settimana di paper trading. Non dice nulla "
        "sui rendimenti futuri e non misura l'invio di ordini reali (nessun "
        "conto finanziato qui; Freqtrade può cambiare API tra versioni).",
        "",
        "---",
        "",
        "Generato da dati misurati: " + str(Path(forward_log).name) +
        ", registro decisioni SQLite, " + str(Path(profiles_path).name) + ".",
        "",
    ]
    out = Path(out_path) if out_path is not None else (REPORTS / label)
    atomic_write_text(out, "\n".join(lines))
    return out
