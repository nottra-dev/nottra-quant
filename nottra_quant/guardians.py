"""Block 20: guardians — no silent failure.

Three scheduled tasks (see ``SCHEDULED_TASKS``): the daily forward task,
the weekly Sunday task, and (Block 21) the guardians task itself,
twice a day at 08:10 and 20:10 local.

Seven checks, one line each (``ok`` / ``attenzione`` / ``guasto``):

1. Windows task ``NottraQuant-ForwardDaily``: last run result and age
   (fault if result != 0 or last run more than 26 hours ago);
2. Windows task ``NottraQuant-WeeklySunday``: same, limit 8 days;
3. Forward register ``reports/block11_forward.jsonl``: today's point and
   holes since the first point, with the numbers;
4. Live price (Coinbase first, Kraken reserve): missing price or a source
   error is declared, never invented ("non disponibile");
5. Daily cached data (Block 18 instruments): missing or older than the
   already-declared 7-day stale threshold;
6. Disk space: free percent, fault under 1 GB free;
7. Clock (Block 23): PC clock vs an external HTTPS ``Date`` header,
   fault over the declared 120-second limit (a wrong clock moved every
   task on this PC by hours).

``nottra-quant guardians`` prints the lines and, when a fault is found,
sends one ntfy alert per fault per day (dedupe register in
``reports/guardian_alerts.json``). The dashboard reads with
``alert=False``: looking at the page never sends an alert. Block 21 adds
the Windows task ``NottraQuant-GuardiansDaily`` (08:10 and 20:10 local,
``scripts/register_guardians_task.ps1``), so the guardians also run by
themselves; its own health is checked by hand with
``Get-ScheduledTaskInfo -TaskName NottraQuant-GuardiansDaily`` (the
first five checks above stay the dashboard lines; Block 23 adds the
clock as a seventh line).
"""

from __future__ import annotations

import json
import platform
import re
import shutil
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from .files import atomic_write_json
from .notify import notify as _notify

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
FORWARD_LOG = REPORTS / "block11_forward.jsonl"
ALERT_REGISTRY = REPORTS / "guardian_alerts.json"

DAILY_TASK = "NottraQuant-ForwardDaily"
WEEKLY_TASK = "NottraQuant-WeeklySunday"
GUARDIANS_TASK = "NottraQuant-GuardiansDaily"
DAILY_LIMIT = timedelta(hours=26)
WEEKLY_LIMIT = timedelta(days=8)
GB = 1024**3
DISK_GUASTO_BYTES = 1 * GB
DISK_ATTENZIONE_BYTES = 2 * GB
DATA_STALE_DAYS = 7
NEVER_RUN_RESULTS = (267009, 267011)  # 0x41301 / 0x41303: task not yet run
CLOCK_LIMIT_S = 120.0

SCHEDULED_TASKS = (
    (DAILY_TASK, "ogni giorno alle 08:05 locali: "
     "scrive il punto giornaliero nel registro forward"),
    (WEEKLY_TASK, "domenica alle 20:00 locali: scrive il report settimanale"),
    (GUARDIANS_TASK, "ogni giorno alle 08:10 e 20:10 locali: "
     "esegue i sette controlli e manda l'avviso se trova un guasto"),
)


EXPLANATIONS = {
    DAILY_TASK: "Controlla che il compito giornaliero abbia girato e scritto il punto forward di oggi.",
    WEEKLY_TASK: "Controlla che il compito della domenica abbia scritto il report settimanale.",
    GUARDIANS_TASK: "Controlla che il compito dei guardiani stesso sia pianificato e attivo.",
    "forward": "Controlla che il registro forward abbia il punto di oggi e nessun buco nella serie.",
    "price": "Controlla che il prezzo live arrivi da Coinbase o Kraken e non sia inventato.",
    "data": "Controlla che i dati giornalieri di ETF e azioni siano presenti e non vecchi.",
    "disk": "Controlla lo spazio libero sul disco: sotto 1 GB i lavori si fermano.",
    "clock": "Confronta l'orologio del PC con l'ora esterna: oltre 120 secondi e' un guasto.",
}


def _row(cid: str, name: str, status: str, proof: str, code: str = "",
         fix: str = "") -> dict[str, Any]:
    return {"id": cid, "name": name, "status": status, "proof": proof,
            "code": code, "fix": fix if status != "ok" else "",
            "explanation": EXPLANATIONS.get(cid, "Controllo automatico del sistema.")}


_DATE_MS = re.compile(r"^/Date\((-?\d+)\)/$")


def _parse_when(value: Any) -> datetime | None:
    """PowerShell DateTime (``/Date(ms)/`` or ISO) -> aware UTC datetime."""
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, (int, float)):
        dt = datetime.fromtimestamp(float(value) / 1000.0, tz=UTC)
    else:
        text = str(value).strip()
        match = _DATE_MS.match(text)
        if match:
            return datetime.fromtimestamp(int(match.group(1)) / 1000.0, tz=UTC)
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def parse_ps_tasks(text: str) -> dict[str, dict[str, Any]]:
    """Parse ``Get-ScheduledTaskInfo ... | ConvertTo-Json`` for both tasks.

    Hand-built JSON works too (tests): fields may be ISO strings or
    PowerShell ``/Date(ms)/`` values. Unreadable text declares both tasks
    as not readable instead of guessing.
    """
    out: dict[str, dict[str, Any]] = {}
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        data = None
    items = data if isinstance(data, list) else ([data] if isinstance(data, dict) else [])
    for item in items:
        if not isinstance(item, dict):
            continue
        name = str(item.get("TaskName") or "")
        if name not in (DAILY_TASK, WEEKLY_TASK):
            continue
        state = item.get("State")
        if isinstance(state, int):
            state = {1: "Disabled", 2: "Queued", 3: "Ready", 4: "Running"}.get(state, str(state))
        result = item.get("LastTaskResult")
        out[name] = {
            "exists": True,
            "state": str(state or ""),
            "last_run": _parse_when(item.get("LastRunTime")),
            "last_result": int(result) if isinstance(result, (int, float)) else None,
            "next_run": _parse_when(item.get("NextRunTime")),
        }
    for name in (DAILY_TASK, WEEKLY_TASK):
        out.setdefault(name, {"exists": None,
                              "note": "non disponibile: lettura del task fallita"})
    return out


TASK_CACHE_TTL_S = 120.0
_task_cache: dict[str, Any] = {"at": 0.0, "value": None}


def read_tasks_ps(command: str = "powershell") -> dict[str, dict[str, Any]]:
    """Both Windows tasks in one PowerShell call, cached 120 s.

    PowerShell startup can take half a minute on this PC; without the cache
    the dashboard request times out and the browser aborts it. The cache
    stores the parsed result only: values are never invented, and a failed
    read is not cached.
    """
    import time as _time

    cached = _task_cache.get("value")
    if cached is not None and _time.time() - float(_task_cache.get("at") or 0) < TASK_CACHE_TTL_S:
        return cached
    result = _read_tasks_ps(command)
    if any(v.get("exists") for v in result.values()):
        _task_cache.update({"at": _time.time(), "value": result})
    return result


def _read_tasks_ps(command: str = "powershell") -> dict[str, dict[str, Any]]:
    """Uncached task read (see read_tasks_ps)."""
    if platform.system() != "Windows":
        note = f"non disponibile: task di Windows, questo sistema è {platform.system()}"
        return {name: {"exists": None, "note": note}
                for name in (DAILY_TASK, WEEKLY_TASK)}
    script = (
        "$names = 'NottraQuant-ForwardDaily','NottraQuant-WeeklySunday'; "
        "@($names | ForEach-Object { "
        "$t = Get-ScheduledTask -TaskName $_ -ErrorAction SilentlyContinue; "
        "if ($t) { $i = Get-ScheduledTaskInfo -TaskName $_; "
        "[pscustomobject]@{ TaskName = $_; State = [int]$t.State; "
        "LastRunTime = $i.LastRunTime; LastTaskResult = $i.LastTaskResult; "
        "NextRunTime = $i.NextRunTime } } }) | ConvertTo-Json -Depth 3"
    )
    try:
        proc = subprocess.run([command, "-NoProfile", "-Command", script],
                              capture_output=True, text=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        note = f"non disponibile: lettura fallita ({exc.__class__.__name__})"
        return {name: {"exists": None, "note": note}
                for name in (DAILY_TASK, WEEKLY_TASK)}
    if proc.returncode != 0 or not (proc.stdout or "").strip():
        note = "non disponibile: PowerShell non ha risposto"
        return {name: {"exists": None, "note": note}
                for name in (DAILY_TASK, WEEKLY_TASK)}
    parsed = parse_ps_tasks(proc.stdout)
    for name in (DAILY_TASK, WEEKLY_TASK):
        if parsed[name]["exists"] is None and name not in text_names(proc.stdout):
            parsed[name] = {"exists": False}
    return parsed


def text_names(text: str) -> set[str]:
    return {name for name in (DAILY_TASK, WEEKLY_TASK) if name in text}


def check_task(cid: str, display: str, info: dict[str, Any], *,
               limit: timedelta, limit_label: str,
               now: datetime) -> dict[str, Any]:
    """One scheduled-task guardian row. ``info`` comes from a task reader."""
    if info.get("exists") is None:
        return _row(cid, display, "attenzione",
                    str(info.get("note") or "non disponibile: task non leggibile"),
                    "task_unreadable",
                    "su Windows: Get-ScheduledTaskInfo -TaskName " + cid)
    if not info.get("exists"):
        return _row(cid, display, "guasto", f"task {cid} assente", "task_missing",
                    "crea il task: scripts/register_forward_task.ps1 oppure "
                    "scripts/register_weekly_task.ps1")
    last_run = info.get("last_run")
    result = info.get("last_result")
    next_run = info.get("next_run")
    state = str(info.get("state") or "")
    proof_tail = (f"esito ultima esecuzione: {result}, "
                  f"prossima esecuzione: {next_run.isoformat() if next_run else 'non disponibile'}, "
                  f"stato: {state or 'non disponibile'}")
    never = (last_run is None or last_run.year < 2000
             or (result in NEVER_RUN_RESULTS and (last_run is None or last_run.year < 2000)))
    if never:
        return _row(cid, display, "guasto",
                    f"mai eseguito (ultima esecuzione: "
                    f"{last_run.isoformat() if last_run else 'non disponibile'}); {proof_tail}",
                    "task_never_run",
                    "esegui il task una volta a mano o controlla Utilità di pianificazione")
    if result not in (None, 0):
        return _row(cid, display, "guasto",
                    f"ultima esecuzione {last_run.isoformat()} con esito {result} (diverso da 0); {proof_tail}",
                    "task_result",
                    "apri il task in Utilità di pianificazione e leggi l'errore dell'ultimo avvio")
    age = now - last_run
    if age > limit:
        return _row(cid, display, "guasto",
                    f"ultima esecuzione {last_run.isoformat()} fa "
                    f"{age.total_seconds() / 3600:.1f} ore (limite {limit_label}); {proof_tail}",
                    "task_overdue",
                    "il task è fermo: avvialo a mano e controlla Utilità di pianificazione")
    if state.lower() == "disabled":
        return _row(cid, display, "guasto",
                    f"task disabilitato; {proof_tail}", "task_disabled",
                    "riabilita il task in Utilità di pianificazione")
    if next_run is None:
        return _row(cid, display, "attenzione",
                    f"prossima esecuzione non dichiarata; {proof_tail}",
                    "task_no_next", "controlla il trigger del task")
    if state and state.lower() not in ("ready", "running"):
        return _row(cid, display, "attenzione",
                    f"stato {state} (atteso Ready); {proof_tail}", "task_state",
                    "il task non è Ready: abilitalo in Utilità di pianificazione")
    return _row(cid, display, "ok",
                f"ultima esecuzione {last_run.isoformat()} (esito 0), "
                f"prossima {next_run.isoformat()}, stato {state or 'Ready'}")


def check_forward_register(log_path: Path = FORWARD_LOG, *,
                           now: datetime | None = None) -> dict[str, Any]:
    """Forward register guardian: today's point present, no holes, numbers."""
    stamp = now or datetime.now(UTC)
    today = stamp.date()
    path = Path(log_path)
    dates: list[Any] = []
    bad_lines = 0
    if path.exists():
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            if not line.strip():
                continue
            try:
                dates.append(json.loads(line).get("date"))
            except ValueError:
                bad_lines += 1
    parsed: list[Any] = []
    for raw in dates:
        try:
            parsed.append(datetime.fromisoformat(str(raw)).date())
        except (ValueError, TypeError):
            bad_lines += 1
    unique = sorted(set(parsed))
    if not unique:
        return _row("forward", "Registro forward", "guasto",
                    "nessun punto nel registro forward (file assente o vuoto)",
                    "forward_empty",
                    "lancia `nottra-quant forward-paper` o controlla il task giornaliero")
    first, last = unique[0], unique[-1]
    expected = (today - first).days + 1
    holes = max(0, expected - len(unique))
    proof = (f"{len(unique)} punti dal {first} al {last}; giorni dall'inizio: "
             f"{expected}; punti mancanti nella serie: {holes}"
             + (f"; righe illeggibili: {bad_lines}" if bad_lines else ""))
    if last < today:
        age = (today - last).days
        if age == 1 and holes <= 1:
            return _row("forward", "Registro forward", "attenzione",
                        proof + f"; manca il punto di oggi ({today})",
                        "forward_missing_today",
                        "controlla il task NottraQuant-ForwardDaily (esecuzione delle 08:05)")
        return _row("forward", "Registro forward", "guasto",
                    proof + f"; ultimo punto {last}, mancano {age} giorni",
                    "forward_stale",
                    "controlla il task NottraQuant-ForwardDaily: i punti sono fermi")
    if last > today:
        return _row("forward", "Registro forward", "attenzione",
                    proof + f"; ultimo punto nel futuro ({last})",
                    "forward_future", "controlla l'orologio del PC e il task giornaliero")
    if holes == 1:
        return _row("forward", "Registro forward", "attenzione", proof,
                    "forward_hole",
                    "un giorno manca nella serie: controlla il task giornaliero")
    if holes >= 2:
        return _row("forward", "Registro forward", "guasto", proof,
                    "forward_holes",
                    "più giorni mancano nella serie: controlla il task giornaliero")
    return _row("forward", "Registro forward", "ok", proof)


def _default_price() -> dict[str, Any]:
    from .dashboard import live_price

    return live_price()


def check_price(fetcher: Any = None) -> dict[str, Any]:
    """Live price guardian: Coinbase first, Kraken reserve, errors declared."""
    fetch = fetcher or _default_price
    try:
        payload = fetch()
    except Exception as exc:  # noqa: BLE001 - declared, never invented
        return _row("price", "Prezzo live", "guasto",
                    f"prezzo non disponibile: lettura fallita ({exc.__class__.__name__})",
                    "price_error", "controlla la rete; le fonti sono Coinbase e Kraken")
    if not isinstance(payload, dict) or not payload.get("available") \
            or payload.get("price") is None:
        errors = payload.get("errors") if isinstance(payload, dict) else None
        detail = "; ".join(f"{k}: {v}" for k, v in (errors or {}).items()) \
            or "nessuna fonte ha risposto"
        return _row("price", "Prezzo live", "guasto",
                    f"prezzo non disponibile ({detail})", "price_unavailable",
                    "controlla la rete; le fonti sono Coinbase e Kraken")
    source = str(payload.get("source") or "non disponibile")
    when = str(payload.get("ts") or payload.get("attempted_at") or "non disponibile")
    errors = payload.get("errors") or {}
    proof = f"prezzo {payload.get('price')} USD da {source} alle {when}"
    if errors:
        failed = ", ".join(str(k) for k in errors)
        return _row("price", "Prezzo live", "attenzione",
                    proof + f"; fonte in errore: {failed} (riserva attiva)",
                    "price_fallback",
                    "la fonte principale non risponde: controlla la rete")
    return _row("price", "Prezzo live", "ok", proof)


def _default_data_status(now: datetime) -> dict[str, Any]:
    from .extended_universe import instrument_status

    return instrument_status(now=now)


def check_data(provider: Any = None, *, now: datetime | None = None,
               stale_days: int = DATA_STALE_DAYS) -> dict[str, Any]:
    """Daily-data guardian: missing or stale beyond the declared threshold."""
    stamp = now or datetime.now(UTC)
    fetch = provider or _default_data_status
    try:
        payload = fetch(stamp)
    except Exception as exc:  # noqa: BLE001
        return _row("data", "Dati giornalieri", "guasto",
                    f"dati non disponibili: lettura fallita ({exc.__class__.__name__})",
                    "data_error", "controlla la cache in user_data/universe/")
    rows = list((payload or {}).get("instruments") or [])
    if not rows:
        return _row("data", "Dati giornalieri", "guasto",
                    "dati non disponibili: nessuno strumento dichiarato",
                    "data_empty", "controlla configs/extended_universe.json")
    missing = [str(r.get("symbol")) for r in rows
               if not r.get("available") or r.get("price") is None]
    if missing:
        return _row("data", "Dati giornalieri", "guasto",
                    "prezzo non disponibile per: " + ", ".join(missing),
                    "data_missing",
                    "lancia `nottra-quant extended-universe` per riscaricare i dati mancanti")
    stale = [r for r in rows if r.get("stale")
             or (isinstance(r.get("age_days"), int) and r["age_days"] > stale_days)]
    if stale:
        names = ", ".join(
            f"{r.get('symbol')} (ultimo dato {r.get('last_date')}, "
            f"{r.get('age_days')} giorni fa)" for r in stale)
        return _row("data", "Dati giornalieri", "guasto",
                    f"dato vecchio oltre {stale_days} giorni: {names}",
                    "data_stale",
                    "lancia `nottra-quant extended-universe` per aggiornare i dati")
    ages = [int(r["age_days"]) for r in rows if isinstance(r.get("age_days"), int)]
    oldest = max(ages) if ages else None
    return _row("data", "Dati giornalieri", "ok",
                f"{len(rows)}/{len(rows)} strumenti disponibili; "
                f"dato più vecchio: {oldest} giorni fa (soglia {stale_days})")


def check_disk(path: Path | None = None, *, usage: Any = shutil.disk_usage) -> dict[str, Any]:
    """Disk guardian: free percent shown, fault under 1 GB free."""
    target = Path(path) if path is not None else ROOT
    try:
        total, _used, free = usage(target if target.exists() else ROOT)
    except OSError as exc:
        return _row("disk", "Spazio disco", "attenzione",
                    f"non disponibile: uso disco non leggibile ({exc.__class__.__name__})",
                    "disk_unreadable", "controlla che la cartella del progetto esista")
    pct = (free / total * 100.0) if total else 0.0
    proof = (f"{free / GB:.2f} GB liberi ({pct:.1f}%) di {total / GB:.1f} GB")
    if free < DISK_GUASTO_BYTES:
        return _row("disk", "Spazio disco", "guasto",
                    proof + " — sotto 1 GB: un download può fermarsi",
                    "disk_low", "libera spazio ora: sotto 1 GB i lavori si fermano")
    if free < DISK_ATTENZIONE_BYTES:
        return _row("disk", "Spazio disco", "attenzione",
                    proof + " — meno di 2 GB liberi", "disk_warn",
                    "libera spazio presto: la cache delle candele cresce")
    return _row("disk", "Spazio disco", "ok", proof)


def _default_clock_offset() -> float | None:
    """Offset seconds (local minus external), or None if unreadable.

    Reads the ``Date`` header of an HTTPS HEAD request, never a value
    invented on this machine: a wrong local clock cannot hide itself.
    """
    from .doctor import _http_date_epoch

    external = _http_date_epoch()
    if external is None:
        return None
    return datetime.now(UTC).timestamp() - external


def check_clock(offset: float | None = None, *,
                fetcher: Any = None) -> dict[str, Any]:
    """Clock guardian: fault over 120 s, unreadable external time noted."""
    value = offset
    if value is None and fetcher is not None:
        value = fetcher()
    if value is None and fetcher is None:
        value = _default_clock_offset()
    if value is None:
        return _row("clock", "Orologio", "attenzione",
                    "ora esterna non disponibile (nessun header Date)",
                    "clock_unreadable",
                    "controlla la rete; Windows: w32tm /resync /force")
    proof = f"scarto {value:+.1f}s rispetto all'ora esterna (limite {CLOCK_LIMIT_S:.0f}s)"
    if abs(float(value)) > CLOCK_LIMIT_S:
        return _row("clock", "Orologio", "guasto", proof, "clock_offset",
                    "Windows: w32tm /resync /force (servizio w32time, "
                    "server time.windows.com)")
    return _row("clock", "Orologio", "ok", proof)


def _load_alerts(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"alerts": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"alerts": {}, "unreadable": True}
    if not isinstance(data, dict) or not isinstance(data.get("alerts"), dict):
        return {"alerts": {}, "unreadable": True}
    return data


def notify_faults(rows: list[dict[str, Any]], *, now: datetime | None = None,
                  registry_path: Path = ALERT_REGISTRY,
                  sender: Any = None, log_path: Path | None = None) -> list[dict[str, Any]]:
    """One ntfy alert per fault per day. Same fault again today: skipped.

    The attempt is recorded even if ntfy does not answer, so a broken
    network cannot spam the phone; the event stays in the notifications
    register either way (``notify`` writes it before returning).
    """
    stamp = now or datetime.now(UTC)
    today = stamp.date().isoformat()
    state = _load_alerts(Path(registry_path))
    sent_map: dict[str, Any] = state.get("alerts") or {}
    results: list[dict[str, Any]] = []
    changed = False
    for row in rows:
        if row.get("status") != "guasto":
            continue
        key = f"{row.get('id')}:{row.get('code') or row.get('name')}"
        previous = sent_map.get(key) or {}
        if previous.get("date") == today:
            results.append({"control": row.get("id"), "key": key,
                            "sent": False, "deduped": True,
                            "delivered": previous.get("delivered")})
            continue
        record = _notify("guardian", f"Guasto: {row.get('name')}",
                         reason=f"{row.get('proof')} — {row.get('fix') or 'controlla'}",
                         now=stamp, log_path=log_path, sender=sender)
        sent_map[key] = {"date": today, "sent_at": stamp.isoformat(),
                         "delivered": bool(record.get("delivered")),
                         "proof": row.get("proof")}
        changed = True
        results.append({"control": row.get("id"), "key": key, "sent": True,
                        "deduped": False,
                        "delivered": bool(record.get("delivered"))})
    if changed:
        Path(registry_path).parent.mkdir(parents=True, exist_ok=True)
        atomic_write_json(Path(registry_path), {"alerts": sent_map})
    return results


def run_guardians(*, now: datetime | None = None, alert: bool = False,
                  task_reader: Any = None, forward_path: Path = FORWARD_LOG,
                  price_fetcher: Any = None, data_provider: Any = None,
                  disk_usage: Any = shutil.disk_usage, disk_path: Path | None = None,
                  sender: Any = None, alert_registry: Path = ALERT_REGISTRY,
                  notifications_log: Path | None = None,
                  clock_fetcher: Any = None) -> dict[str, Any]:
    """Run all seven guardians. Pure read unless ``alert=True``."""
    stamp = now or datetime.now(UTC)
    reader = task_reader or read_tasks_ps
    try:
        tasks = reader()
    except Exception as exc:  # noqa: BLE001 - declared, not hidden
        note = f"non disponibile: lettura task fallita ({exc.__class__.__name__})"
        tasks = {name: {"exists": None, "note": note}
                 for name in (DAILY_TASK, WEEKLY_TASK)}
    rows = [
        check_task(DAILY_TASK, "Task giornaliero", tasks.get(DAILY_TASK) or {},
                   limit=DAILY_LIMIT, limit_label="26 ore", now=stamp),
        check_task(WEEKLY_TASK, "Task settimanale", tasks.get(WEEKLY_TASK) or {},
                   limit=WEEKLY_LIMIT, limit_label="8 giorni", now=stamp),
        check_forward_register(Path(forward_path), now=stamp),
        check_price(price_fetcher),
        check_data(data_provider, now=stamp),
        check_disk(disk_path, usage=disk_usage),
        check_clock(fetcher=clock_fetcher),
    ]
    counts = {"ok": 0, "attenzione": 0, "guasto": 0}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    overall = "guasto" if counts["guasto"] else ("attenzione" if counts["attenzione"] else "ok")
    alerts: list[dict[str, Any]] = []
    if alert:
        alerts = notify_faults(rows, now=stamp, registry_path=Path(alert_registry),
                               sender=sender, log_path=notifications_log)
    return {"checked_at": stamp.isoformat(), "overall": overall,
            "counts": counts, "checks": rows, "alerts": alerts,
            "scheduled_tasks": [
                {"name": name, "schedule": label}
                for name, label in SCHEDULED_TASKS]}


_LABEL = {"ok": "OK", "attenzione": "ATTENZIONE", "guasto": "GUASTO"}


def render_guardians_text(payload: dict[str, Any]) -> str:
    lines = [f"Guardiani — lettura alle {payload.get('checked_at')}"]
    for row in payload.get("checks") or []:
        lines.append(f"[{_LABEL.get(row['status'], row['status'])}] "
                     f"{row['name']}: {row['proof']}")
        if row.get("explanation"):
            lines.append(f"       spiegazione: {row['explanation']}")
        if row.get("fix"):
            lines.append(f"       -> da fare: {row['fix']}")
    for sent in payload.get("alerts") or []:
        if sent.get("sent"):
            lines.append(f"       avviso telefono: inviato={sent.get('delivered')} "
                         f"({sent.get('key')})")
        elif sent.get("deduped"):
            lines.append(f"       avviso telefono: già mandato oggi, non ripetuto "
                         f"({sent.get('key')})")
    c = payload.get("counts") or {}
    lines.append(f"Esito finale: {payload.get('overall')} "
                 f"({c.get('ok', 0)} ok, {c.get('attenzione', 0)} attenzione, "
                 f"{c.get('guasto', 0)} guasto)")
    return "\n".join(lines)
