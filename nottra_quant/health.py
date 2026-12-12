"""Block 16: system health panel — one status per part, with proof.

Each check returns a dict with:
- ``name``: what is checked
- ``status``: ``ok`` (green) | ``warn`` (yellow) | ``fail`` (red) | ``na`` (not measurable here)
- ``proof``: the measured value that proves the status
- ``fix``: one line that says what to do when the status is not ok

The same checks feed the dashboard panel and ``doctor --json``. Nothing
here invents a number: a part that cannot be read on this machine/OS is
``na`` with the reason, never a guessed green.
"""

from __future__ import annotations

import json
import platform
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FORWARD_LOG = ROOT / "reports" / "block11_forward.jsonl"
PROTECTION_STATE = ROOT / "paper" / "protection_state.json"
PROTECTION_CONFIG = ROOT / "configs" / "protection.json"
TASK_NAME = "NottraQuant-ForwardDaily"
REPO_URL = "https://api.github.com/repos/nottra-dev/nottra-quant"
FEED_FRESH_S = 120
FEED_STALE_S = 900

STATUS_LABEL = {"ok": "ok", "warn": "warn", "fail": "fail", "na": "n/d"}


def _row(name: str, status: str, proof: str, fix: str = "") -> dict[str, Any]:
    return {"name": name, "status": status, "proof": proof, "fix": fix if status != "ok" else ""}


def check_feed(feed: Any = None, *, now: datetime | None = None,
               stats: dict[str, Any] | None = None, status: dict[str, Any] | None = None) -> dict[str, Any]:
    """Price feed: last tick age and source (websocket or REST fallback)."""
    if stats is None and feed is not None and hasattr(feed, "tick_stats"):
        stats = feed.tick_stats()
    if status is None and feed is not None and hasattr(feed, "status"):
        status = feed.status()
    stats = stats or {}
    status = status or {}
    ticks = int(stats.get("ticks") or 0)
    last = stats.get("last_received_at") or status.get("last_received_at")
    rest_note = status.get("rest_note") or status.get("source_note") or ""
    source = "REST fallback" if rest_note else ("websocket" if ticks else "nessuna fonte")
    if last is None:
        return _row("Feed prezzi", "fail",
                    f"nessun tick ricevuto (tick={ticks}, fonte: {source})",
                    "feed mai partito: avvia la dashboard con il feed live e controlla la rete")
    try:
        last_dt = last if isinstance(last, datetime) else datetime.fromisoformat(str(last))
    except ValueError:
        return _row("Feed prezzi", "na", f"ultimo tick illeggibile: {last!r}",
                    "controlla il registro del feed live")
    if last_dt.tzinfo is None:
        last_dt = last_dt.replace(tzinfo=UTC)
    now = now or datetime.now(UTC)
    age_s = max(0.0, (now - last_dt).total_seconds())
    mins = int(age_s // 60)
    proof = f"ultimo tick {last_dt.isoformat()} (età {age_s:.0f} s, fonte {source}, tick={ticks})"
    if age_s <= FEED_FRESH_S:
        return _row("Feed prezzi", "ok", proof)
    if age_s <= FEED_STALE_S:
        return _row("Feed prezzi", "warn", proof,
                    f"feed fermo da {mins} minuti: controlla la connessione, la REST di riserva scatta da sola")
    return _row("Feed prezzi", "fail", proof,
                f"feed fermo da {mins} minuti: controlla la connessione e riavvia il feed live")


def check_forward(log_path: Path = FORWARD_LOG, *, now: datetime | None = None) -> dict[str, Any]:
    """Forward register: last point date and days of delay."""
    path = Path(log_path)
    dates: list[str] = []
    if path.exists():
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.strip():
                try:
                    dates.append(str(json.loads(line).get("date")))
                except ValueError:
                    continue
    if not dates:
        return _row("Registro forward", "fail", "nessun punto registrato",
                    "lancia `nottra-quant forward-paper` o controlla il task pianificato giornaliero")
    last = sorted(dates)[-1]
    try:
        age = ((now or datetime.now(UTC)).date() - datetime.fromisoformat(last).date()).days
    except ValueError:
        return _row("Registro forward", "na", f"ultimo punto illeggibile: {last!r}",
                    "controlla reports/block11_forward.jsonl")
    proof = f"ultimo punto {last}, ritardo {age} giorni ({len(set(dates))} punti)"
    if age <= 1:
        return _row("Registro forward", "ok", proof)
    if age <= 2:
        return _row("Registro forward", "warn", proof,
                    "punto di ieri mancante: controlla il task NottraQuant-ForwardDaily")
    return _row("Registro forward", "fail", proof,
                "punti fermi da più di 2 giorni: controlla il task NottraQuant-ForwardDaily")


# Protection limits and their dashboard switch names. The dashboard
# switch list (dashboard.PROTECTION_SWITCHES) has 8 names; these 9 limits
# are the health view: daily_loss and drawdown are two limits, the
# kill_switch breaker states come from the same state file.
LIMIT_NAMES = ("daily_loss", "drawdown", "data", "single_asset", "total_exposure",
               "leverage", "kill_switch", "breaker_reduce", "breaker_stop")


def active_protections(state_path: Path = PROTECTION_STATE,
                       config_path: Path = PROTECTION_CONFIG) -> tuple[list[str], list[str], str]:
    """Return (accese, spente, prova). Missing files are declared, not guessed."""
    disabled: list[str] = []
    if Path(state_path).exists():
        try:
            state = json.loads(Path(state_path).read_text(encoding="utf-8"))
            disabled = [str(x) for x in (state.get("disabled_limits") or [])]
        except (ValueError, OSError):
            return [], list(LIMIT_NAMES), "stato protezioni illeggibile"
    else:
        return [], list(LIMIT_NAMES), "nessuno stato protezioni salvato (mai avviato?)"
    on = [n for n in LIMIT_NAMES if n not in disabled]
    off = [n for n in LIMIT_NAMES if n in disabled]
    proof = f"accese: {', '.join(on) or 'nessuna'}" + (f"; spente: {', '.join(off)}" if off else "; tutte accese")
    return on, off, proof


def check_protections(state_path: Path = PROTECTION_STATE,
                      config_path: Path = PROTECTION_CONFIG) -> dict[str, Any]:
    on, off, proof = active_protections(Path(state_path), Path(config_path))
    if not on:
        return _row("Protezioni", "fail", proof,
                    "tutte le protezioni sono spente: riaccendile dalla dashboard prima di usare il paper")
    if off:
        return _row("Protezioni", "warn", proof,
                    f"protezione spenta ({', '.join(off)}): riaccendila dalla dashboard se non sai perché è spenta")
    return _row("Protezioni", "ok", proof)


def parse_task_text(text: str) -> dict[str, Any]:
    """Parse `Get-ScheduledTask ... | ConvertTo-Json` output (hand-built in tests)."""
    if not text or not text.strip():
        return {"exists": False}
    try:
        data = json.loads(text)
    except ValueError:
        return {"exists": False, "raw": text[:200]}
    if isinstance(data, list):
        data = data[0] if data else {}
    if not isinstance(data, dict) or not data:
        return {"exists": False}
    info = data.get("Info") if isinstance(data.get("Info"), dict) else data
    state = info.get("State") or data.get("State") or ""
    if isinstance(state, int):
        # Get-ScheduledTask State enum: 3 = Ready, 4 = Running, 1 = Disabled.
        state = {1: "Disabled", 3: "Ready", 4: "Running"}.get(state, str(state))
    triggers = data.get("Triggers") or info.get("Triggers") or []
    next_run = data.get("NextRun") or info.get("NextRun")
    if isinstance(next_run, dict):
        next_run = next_run.get("DateTime") or next_run.get("value")
    if not next_run and isinstance(triggers, list) and triggers:
        first = triggers[0] if isinstance(triggers[0], dict) else {}
        next_run = first.get("StartBoundary") or first.get("NextRunTime")
    return {
        "exists": True,
        "state": str(state),
        "next_run": str(next_run) if next_run else None,
        "task_name": str(info.get("TaskName") or data.get("TaskName") or TASK_NAME),
    }


def scheduled_task(command: str = "powershell") -> dict[str, Any]:
    """Windows task via PowerShell; on other systems declared not measurable."""
    if platform.system() != "Windows":
        return {"exists": None, "note": f"task di Windows: non leggibile su {platform.system()}"}
    script = (
        f"Get-ScheduledTask -TaskName {TASK_NAME} -ErrorAction SilentlyContinue | "
        "Select-Object TaskName, State, @{n='Triggers';e={$_.Triggers | ForEach-Object { $_.StartBoundary }}}, "
        "@{n='NextRun';e={($_ | Get-ScheduledTaskInfo).NextRunTime}} | "
        "ConvertTo-Json -Depth 4"
    )
    try:
        proc = subprocess.run([command, "-NoProfile", "-Command", script],
                              capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"exists": None, "note": f"non leggibile ({exc.__class__.__name__})"}
    if proc.returncode != 0 or not (proc.stdout or "").strip():
        return {"exists": False}
    return parse_task_text(proc.stdout)


def check_task(task: dict[str, Any] | None = None, *, runner: Any = None) -> dict[str, Any]:
    if task is None:
        task = (runner() if runner is not None else scheduled_task())
    if task.get("exists") is None:
        return _row("Task pianificato", "na", str(task.get("note") or "non leggibile su questo sistema"),
                    "su Windows: Get-ScheduledTask -TaskName NottraQuant-ForwardDaily")
    if not task.get("exists"):
        return _row("Task pianificato", "fail",
                    f"task {TASK_NAME} assente",
                    "crea il task giornaliero: powershell -File scripts\\register_forward_task.ps1")
    state = task.get("state") or "?"
    nxt = task.get("next_run") or "non dichiarata"
    proof = f"task {task.get('task_name') or TASK_NAME} esiste, stato {state}, prossima esecuzione {nxt}"
    if state.lower() == "ready":
        return _row("Task pianificato", "ok", proof)
    return _row("Task pianificato", "warn", proof,
                f"il task non è Ready (stato {state}): abilitalo da Utilità di pianificazione")


def check_ci(fetch: Any = None, *, url: str = REPO_URL) -> dict[str, Any]:
    """Last GitHub CI run, read without a token when the API allows it."""
    if fetch is None:
        def fetch(u: str = url) -> dict[str, Any]:
            import urllib.request
            req = urllib.request.Request(u + "/actions/runs?per_page=1",
                                         headers={"User-Agent": "nottra-quant-health", "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310 - public read-only API URL fixed above
                return json.loads(resp.read().decode("utf-8"))
    try:
        data = fetch(url)
    except Exception as exc:  # noqa: BLE001 - any read problem is declared, not hidden
        return _row("Ultimo CI", "na", f"non leggibile senza token ({exc.__class__.__name__})",
                    "vedi il badge CI nel README oppure imposta un token di sola lettura")
    runs = data.get("workflow_runs") or []
    if not runs:
        return _row("Ultimo CI", "na", "nessuna esecuzione trovata",
                    "vedi il badge CI nel README")
    run = runs[0]
    conclusion = str(run.get("conclusion") or run.get("status") or "?")
    when = str(run.get("updated_at") or run.get("created_at") or "?")
    proof = f"CI {conclusion} il {when} ({run.get('html_url') or ''})".strip()
    if conclusion == "success":
        return _row("Ultimo CI", "ok", proof)
    if conclusion in ("in_progress", "queued", "pending"):
        return _row("Ultimo CI", "warn", proof, "CI in corso: ricontrolla tra qualche minuto")
    return _row("Ultimo CI", "fail", proof,
                "l'ultima CI è rossa: apri il run dal link nella prova e leggi il primo errore")


def check_disk(path: Path | None = None, *, usage: Any = shutil.disk_usage,
               warn_bytes: int = 2 * 1024**3, fail_bytes: int = 500 * 1024**2) -> dict[str, Any]:
    target = Path(path) if path is not None else ROOT
    try:
        total, _used, free = usage(target if target.exists() else ROOT)
    except OSError:
        return _row("Spazio disco", "na", "uso disco non leggibile",
                    "controlla che la cartella del progetto esista")
    proof = f"{free / 1e9:.1f} GB liberi di {total / 1e9:.1f} GB in {target}"
    if free >= warn_bytes:
        return _row("Spazio disco", "ok", proof)
    if free >= fail_bytes:
        return _row("Spazio disco", "warn", proof + " — meno di 2 GB liberi",
                    "libera spazio: le cache delle candele crescono nel tempo")
    return _row("Spazio disco", "fail", proof + " — meno di 0.5 GB liberi",
                "libera spazio ora: sotto 0.5 GB gli scarichi si fermano")


def project_version() -> tuple[str, str]:
    """(version, git commit) — commit is 'non disponibile' outside a clone."""
    version = "0.1.0"
    try:
        import tomllib
        data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        version = str(data.get("project", {}).get("version") or version)
    except Exception:  # noqa: BLE001 - version is declared, not required
        pass
    commit = "non disponibile (fuori clone git)"
    git = shutil.which("git")
    if git:
        try:
            proc = subprocess.run([git, "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
                                  capture_output=True, text=True, timeout=10, check=False)
            if proc.returncode == 0 and (proc.stdout or "").strip():
                commit = proc.stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            pass
    return version, commit


def check_version() -> dict[str, Any]:
    version, commit = project_version()
    return _row("Versione e commit", "ok", f"versione {version}, commit {commit}, Python {sys.version.split()[0]}")


def health_report(feed: Any = None, *, now: datetime | None = None,
                  task_runner: Any = None, ci_fetch: Any = None,
                  forward_log: Path = FORWARD_LOG,
                  protection_state: Path = PROTECTION_STATE,
                  disk_path: Path | None = None, disk_usage: Any = shutil.disk_usage) -> dict[str, Any]:
    """All health rows, in panel order. Pure read: writes nothing."""
    rows = [
        check_feed(feed, now=now),
        check_forward(Path(forward_log), now=now),
        check_protections(Path(protection_state)),
        check_task(runner=task_runner),
        check_ci(fetch=ci_fetch),
        check_disk(Path(disk_path) if disk_path is not None else None, usage=disk_usage),
        check_version(),
    ]
    counts = {"ok": 0, "warn": 0, "fail": 0, "na": 0}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    worst = "fail" if counts["fail"] else ("warn" if counts["warn"] else ("na" if counts["na"] and not counts["ok"] else "ok"))
    return {
        "checked_at": (now or datetime.now(UTC)).isoformat(),
        "status": worst,
        "counts": counts,
        "checks": rows,
    }


def render_health_text(report: dict[str, Any]) -> str:
    marks = {"ok": "OK  ", "warn": "WARN", "fail": "FAIL", "na": "N/D "}
    lines = [f"Salute sistema — {report['checked_at']} — esito: {report['status'].upper()}"]
    for r in report["checks"]:
        lines.append(f"[{marks.get(r['status'], r['status'])}] {r['name']}: {r['proof']}")
        if r.get("fix"):
            lines.append(f"       -> {r['fix']}")
    c = report["counts"]
    lines.append(f"{c['ok']} ok, {c['warn']} gialli, {c['fail']} rossi, {c['na']} non misurabili")
    return "\n".join(lines)
