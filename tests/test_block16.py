"""Block 16 hand-built cases: health rows ok / stale feed / missing task / full disk,
and the weekly report with enough and not-enough forward days."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from nottra_quant import health, weekly_report
from nottra_quant.decisions import DecisionLog

NOW = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)  # a Monday


def _forward(tmp_path: Path, days: list[str], equity0: float = 10000.0) -> Path:
    path = tmp_path / "forward.jsonl"
    lines = []
    for i, d in enumerate(days):
        lines.append(json.dumps({"date": d, "equity": equity0 + i * 100.0,
                                 "portfolio_value": equity0 + i * 100.0}))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _protection_state(tmp_path: Path, disabled: list[str]) -> Path:
    path = tmp_path / "protection_state.json"
    path.write_text(json.dumps({"disabled_limits": disabled}), encoding="utf-8")
    return path


# --- health: all ok -------------------------------------------------------

def test_health_all_ok(tmp_path: Path) -> None:
    log = _forward(tmp_path, ["2026-12-13", "2026-12-14"])
    state = _protection_state(tmp_path, [])
    report = health.health_report(
        now=NOW,
        task_runner=lambda: {"exists": True, "state": "Ready", "next_run": "2026-12-15T08:05:00",
                             "task_name": "NottraQuant-ForwardDaily"},
        ci_fetch=lambda u: {"workflow_runs": [{"conclusion": "success",
                                                "updated_at": "2026-12-14T09:00:00Z",
                                                "html_url": "https://github.com/x/run/1"}]},
        forward_log=log, protection_state=state,
        disk_usage=lambda p: (100_000_000_000, 0, 50_000_000_000),
    )
    # feed has no ticks in this fake run -> declared fail honestly, rest ok/na-free
    by_name = {c["name"]: c for c in report["checks"]}
    assert by_name["Registro forward"]["status"] == "ok"
    assert by_name["Protezioni"]["status"] == "ok"
    assert by_name["Task pianificato"]["status"] == "ok"
    assert by_name["Ultimo CI"]["status"] == "ok"
    assert by_name["Spazio disco"]["status"] == "ok"
    assert by_name["Feed prezzi"]["status"] == "fail"  # no feed attached: honest red
    assert "feed mai partito" in by_name["Feed prezzi"]["fix"]


def test_health_feed_fresh_and_stale() -> None:
    fresh = health.check_feed(stats={"ticks": 3, "last_received_at": (NOW - timedelta(seconds=30)).isoformat()},
                              now=NOW)
    assert fresh["status"] == "ok" and "websocket" in fresh["proof"]
    stale = health.check_feed(stats={"ticks": 3, "last_received_at": (NOW - timedelta(minutes=13)).isoformat()},
                              now=NOW)
    assert stale["status"] == "warn" and "13 minuti" in stale["fix"]
    dead = health.check_feed(stats={"ticks": 3, "last_received_at": (NOW - timedelta(minutes=42)).isoformat()},
                             now=NOW)
    assert dead["status"] == "fail" and "42 minuti" in dead["fix"]
    rest = health.check_feed(stats={"ticks": 3, "last_received_at": (NOW - timedelta(seconds=10)).isoformat()},
                             status={"rest_note": "REST fallback attiva"}, now=NOW)
    assert rest["status"] == "ok" and "REST fallback" in rest["proof"]


def test_health_forward_stale_and_empty(tmp_path: Path) -> None:
    old = _forward(tmp_path, ["2026-12-01"])
    row = health.check_forward(old, now=NOW)
    assert row["status"] == "fail" and "13" in row["proof"]
    missing = health.check_forward(tmp_path / "nope.jsonl", now=NOW)
    assert missing["status"] == "fail" and "nessun punto" in missing["proof"]


def test_health_task_missing_and_not_ready() -> None:
    missing = health.check_task(task={"exists": False})
    assert missing["status"] == "fail" and "register_forward_task.ps1" in missing["fix"]
    disabled = health.check_task(task={"exists": True, "state": "Disabled", "next_run": "2026-12-15T08:05:00"})
    assert disabled["status"] == "warn"
    ready = health.check_task(task={"exists": True, "state": "Ready", "next_run": "2026-12-15T08:05:00"})
    assert ready["status"] == "ok" and "2026-12-15" in ready["proof"]
    parsed = health.parse_task_text(json.dumps(
        {"TaskName": "NottraQuant-ForwardDaily", "State": "Ready",
         "Triggers": [{"StartBoundary": "2026-12-15T08:05:00"}]}))
    assert parsed["exists"] and parsed["state"] == "Ready" and parsed["next_run"] == "2026-12-15T08:05:00"
    assert health.parse_task_text("")["exists"] is False


def test_health_disk_almost_full(tmp_path: Path) -> None:
    warn = health.check_disk(tmp_path, usage=lambda p: (100_000_000_000, 0, 1_000_000_000))
    assert warn["status"] == "warn" and "libera spazio" in warn["fix"]
    fail = health.check_disk(tmp_path, usage=lambda p: (100_000_000_000, 0, 100_000_000))
    assert fail["status"] == "fail" and "0.5 GB" in fail["proof"]
    ok = health.check_disk(tmp_path, usage=lambda p: (100_000_000_000, 0, 20_000_000_000))
    assert ok["status"] == "ok"


def test_health_protection_off_warns(tmp_path: Path) -> None:
    state = _protection_state(tmp_path, ["leverage"])
    row = health.check_protections(state)
    assert row["status"] == "warn" and "leverage" in row["proof"] and "riaccendila" in row["fix"]
    none_state = tmp_path / "nope.json"
    row2 = health.check_protections(none_state)
    assert row2["status"] == "fail"


def test_health_ci_red_fix_line() -> None:
    row = health.check_ci(fetch=lambda u: {"workflow_runs": [{"conclusion": "failure",
                                                              "updated_at": "2026-12-14T09:00:00Z",
                                                              "html_url": "https://github.com/x/run/2"}]})
    assert row["status"] == "fail" and "run dal link" in row["fix"]


# --- weekly report --------------------------------------------------------

def _decisions_db(tmp_path: Path) -> Path:
    db = tmp_path / "decisions.sqlite"
    log = DecisionLog(db)
    try:
        log.record("2026-12-08T10:00:00+00:00", "BTC/USDT", "enter", 100.0, {})
        log.record("2026-12-09T10:00:00+00:00", "BTC/USDT", "exit", 101.0, {})
        log.record_protection("2026-12-10T10:00:00+00:00", "ETH/USDT", "daily_loss",
                              "perdita giornaliera oltre il limite")
    finally:
        log.close()
    return db


WEEK_DAYS = [f"2026-12-{d:02d}" for d in range(7, 14)]  # Mon 7 .. Sun 13 Dec 2026


def test_weekly_report_full_week(tmp_path: Path) -> None:
    log_path = _forward(tmp_path, WEEK_DAYS)
    db = _decisions_db(tmp_path)
    out = weekly_report.build_report(now=NOW, forward_log=log_path, db_path=db,
                                     profiles_path=tmp_path / "no_profiles.json",
                                     out_path=tmp_path / "weekly-2026-W50.md")
    text = out.read_text(encoding="utf-8")
    assert "patrimonio inizio settimana: 10000.0" in text
    assert "patrimonio fine settimana: 10600.0" in text
    assert "variazione: 6.0%" in text
    assert "drawdown massimo della settimana: 0.0%" in text
    assert "decisioni totali: 2 (1 enter, 1 exit, 0 hold)" in text
    assert "daily_loss: 1 volta" in text and "perdita giornaliera" in text
    assert "Cosa non si può ancora dire" in text
    assert out.name == "weekly-2026-W50.md"


def test_weekly_report_insufficient_days(tmp_path: Path) -> None:
    log_path = _forward(tmp_path, WEEK_DAYS[:3])  # only 3 of 7 days
    db = _decisions_db(tmp_path)
    out = weekly_report.build_report(now=NOW, forward_log=log_path, db_path=db,
                                     profiles_path=tmp_path / "no_profiles.json",
                                     out_path=tmp_path / "weekly-2026-W50.md")
    text = out.read_text(encoding="utf-8")
    assert "dati insufficienti: 3 giorni su 7" in text
    assert "variazione e drawdown non calcolati" in text
    assert "variazione: " not in text.replace("variazione e drawdown", "")


def test_weekly_report_no_register(tmp_path: Path) -> None:
    out = weekly_report.build_report(now=NOW, forward_log=tmp_path / "absent.jsonl",
                                     db_path=tmp_path / "absent.sqlite",
                                     profiles_path=tmp_path / "absent.json",
                                     out_path=tmp_path / "weekly-2026-W50.md")
    text = out.read_text(encoding="utf-8")
    assert "nessun punto nel registro" in text
    assert "registro decisioni non disponibile" in text
    assert "profili non misurati" in text


def test_week_bounds_label() -> None:
    start, end, label = weekly_report.week_bounds(NOW)  # Monday 14 Dec 2026
    assert start.date().isoformat() == "2026-12-07"
    assert end.date().isoformat() == "2026-12-13"
    assert label == "weekly-2026-W50.md"
