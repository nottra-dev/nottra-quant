"""Block 20: guardians — expired tasks, missing forward point, full disk,
stale data and errored source each give the right fault or warning."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from nottra_quant.guardians import (
    DAILY_TASK,
    WEEKLY_TASK,
    check_data,
    check_disk,
    check_forward_register,
    check_price,
    check_task,
    notify_faults,
    parse_ps_tasks,
    render_guardians_text,
    run_guardians,
)

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
GB = 1024**3


def _task(last_run, result=0, next_run=None, state="Ready"):
    return {"exists": True, "state": state, "last_run": last_run,
            "last_result": result,
            "next_run": next_run or (NOW + timedelta(hours=8))}


def _daily(info):
    return check_task(DAILY_TASK, "Task giornaliero", info,
                      limit=timedelta(hours=26), limit_label="26 ore", now=NOW)


def _weekly(info):
    return check_task(WEEKLY_TASK, "Task settimanale", info,
                     limit=timedelta(days=8), limit_label="8 giorni", now=NOW)


def test_daily_task_overdue_is_fault():
    row = _daily(_task(NOW - timedelta(hours=27)))
    assert row["status"] == "guasto"
    assert row["code"] == "task_overdue"
    assert "26 ore" in row["proof"]


def test_daily_task_result_is_fault():
    row = _daily(_task(NOW - timedelta(hours=2), result=1))
    assert row["status"] == "guasto"
    assert row["code"] == "task_result"
    assert "esito 1" in row["proof"]


def test_daily_task_never_run_is_fault():
    row = _daily({"exists": True, "state": "Ready",
                  "last_run": datetime(1999, 11, 29, tzinfo=UTC),
                  "last_result": 267011, "next_run": NOW + timedelta(hours=20)})
    assert row["status"] == "guasto"
    assert row["code"] == "task_never_run"
    assert "mai eseguito" in row["proof"]


def test_weekly_task_overdue_is_fault_and_recent_is_ok():
    stale = _weekly(_task(NOW - timedelta(days=9)))
    assert stale["status"] == "guasto" and stale["code"] == "task_overdue"
    fine = _weekly(_task(NOW - timedelta(days=7)))
    assert fine["status"] == "ok"
    assert "esito 0" in fine["proof"]


def test_task_missing_and_unreadable():
    assert _daily({"exists": False})["status"] == "guasto"
    row = _daily({"exists": None, "note": "non disponibile: sistema diverso"})
    assert row["status"] == "attenzione"
    assert row["code"] == "task_unreadable"


def test_parse_ps_tasks_date_ms():
    text = json.dumps([
        {"TaskName": DAILY_TASK, "State": 3,
         "LastRunTime": "/Date(1797095888000)/", "LastTaskResult": 267011,
         "NextRunTime": "/Date(1797145500000)/"},
        {"TaskName": WEEKLY_TASK, "State": 3,
         "LastRunTime": "2026-12-12T19:00:00+00:00", "LastTaskResult": 0,
         "NextRunTime": "2026-12-13T20:00:00+00:00"},
    ])
    parsed = parse_ps_tasks(text)
    daily = parsed[DAILY_TASK]
    assert daily["last_result"] == 267011
    assert daily["last_run"].year == 2026
    assert parsed[WEEKLY_TASK]["last_result"] == 0
    assert parse_ps_tasks("non-json")[DAILY_TASK]["exists"] is None


def _write_forward(tmp_path, dates):
    path = tmp_path / "block11_forward.jsonl"
    path.write_text(
        "".join(json.dumps({"date": d, "equity": 10000.0}) + "\n" for d in dates),
        encoding="utf-8",
    )
    return path


def test_forward_missing_today_is_warning(tmp_path):
    path = _write_forward(tmp_path, ["2026-12-10", "2026-12-11"])
    row = check_forward_register(path, now=NOW)
    assert row["status"] == "attenzione"
    assert row["code"] == "forward_missing_today"
    assert "manca il punto di oggi" in row["proof"]


def test_forward_holes_are_fault_with_numbers(tmp_path):
    path = _write_forward(tmp_path, ["2026-12-01", "2026-12-02", "2026-12-05"])
    row = check_forward_register(path, now=NOW)
    assert row["status"] == "guasto"
    assert row["code"] == "forward_stale"
    assert "3 punti" in row["proof"]
    assert "punti mancanti nella serie: 9" in row["proof"]


def test_forward_ok_with_today(tmp_path):
    dates = [(NOW.date() - timedelta(days=i)).isoformat() for i in (2, 1, 0)]
    row = check_forward_register(_write_forward(tmp_path, dates), now=NOW)
    assert row["status"] == "ok"
    assert "3 punti" in row["proof"]
    assert "punti mancanti nella serie: 0" in row["proof"]


def test_forward_missing_file_is_fault(tmp_path):
    row = check_forward_register(tmp_path / "absent.jsonl", now=NOW)
    assert row["status"] == "guasto" and row["code"] == "forward_empty"


def test_disk_under_1gb_is_fault():
    row = check_disk(usage=lambda _p: (100 * GB, 100 * GB - 500 * 1024**2, 500 * 1024**2))
    assert row["status"] == "guasto"
    assert row["code"] == "disk_low"
    assert "sotto 1 GB" in row["proof"]


def test_disk_between_1_and_2gb_is_warning():
    row = check_disk(usage=lambda _p: (100 * GB, 100 * GB - int(1.5 * GB), int(1.5 * GB)))
    assert row["status"] == "attenzione" and row["code"] == "disk_warn"


def test_disk_ok_shows_percent():
    row = check_disk(usage=lambda _p: (200 * GB, 180 * GB, 20 * GB))
    assert row["status"] == "ok"
    assert "10.0%" in row["proof"]


def _instruments(**overrides):
    row = {"symbol": "SPY", "price": 700.0, "last_date": "2026-12-12",
           "age_days": 0, "stale": False, "available": True}
    row.update(overrides)
    return {"instruments": [row]}


def test_stale_data_is_fault():
    payload = _instruments(stale=True, age_days=9, last_date="2026-12-03")
    row = check_data(lambda _now: payload, now=NOW)
    assert row["status"] == "guasto" and row["code"] == "data_stale"
    assert "SPY" in row["proof"] and "9 giorni" in row["proof"]


def test_missing_price_is_fault_not_invented():
    payload = _instruments(price=None, available=False)
    row = check_data(lambda _now: payload, now=NOW)
    assert row["status"] == "guasto" and row["code"] == "data_missing"
    assert "non disponibile" in row["proof"]


def test_data_provider_error_is_fault():
    def boom(_now):
        raise RuntimeError("cache rotta")

    row = check_data(boom, now=NOW)
    assert row["status"] == "guasto" and row["code"] == "data_error"


def test_price_source_error_is_fault_and_fallback_is_warning():
    both_dead = {"available": False, "price": None, "source": "non disponibile",
                 "errors": {"coinbase": "HTTPError: 500", "kraken": "URLError: giù"}}
    row = check_price(lambda: both_dead)
    assert row["status"] == "guasto" and row["code"] == "price_unavailable"
    assert "non disponibile" in row["proof"]
    reserve = {"available": True, "price": 123.4, "source": "kraken",
               "ts": NOW.isoformat(), "errors": {"coinbase": "HTTPError: 500"}}
    row = check_price(lambda: reserve)
    assert row["status"] == "attenzione" and row["code"] == "price_fallback"
    fine = {"available": True, "price": 123.4, "source": "coinbase",
            "ts": NOW.isoformat(), "errors": {}}
    assert check_price(lambda: fine)["status"] == "ok"


def test_alert_sent_once_per_day(tmp_path):
    calls: list[tuple[str, str]] = []

    def sender(title, message):
        calls.append((title, message))
        return True, "ok"

    registry = tmp_path / "guardian_alerts.json"
    log = tmp_path / "notifications.jsonl"
    faults = [{"id": "disk", "name": "Spazio disco", "status": "guasto",
               "code": "disk_low", "proof": "0.5 GB liberi", "fix": "libera spazio"}]
    first = notify_faults(faults, now=NOW, registry_path=registry, sender=sender, log_path=log)
    second = notify_faults(faults, now=NOW + timedelta(hours=1), registry_path=registry,
                           sender=sender, log_path=log)
    assert len(calls) == 1
    assert first[0]["sent"] is True and first[0]["delivered"] is True
    assert second[0]["sent"] is False and second[0]["deduped"] is True
    # Next day the same fault alerts again.
    third = notify_faults(faults, now=NOW + timedelta(days=1), registry_path=registry,
                          sender=sender, log_path=log)
    assert third[0]["sent"] is True
    assert len(calls) == 2
    saved = json.loads(registry.read_text(encoding="utf-8"))
    assert saved["alerts"]["disk:disk_low"]["date"] == "2026-12-13"


def test_alert_failure_still_dedupes_and_logs(tmp_path):
    calls: list[int] = []

    def dead_sender(title, message):
        calls.append(1)
        return False, "URLError: giù"

    registry = tmp_path / "guardian_alerts.json"
    log = tmp_path / "notifications.jsonl"
    faults = [{"id": "forward", "name": "Registro forward", "status": "guasto",
               "code": "forward_stale", "proof": "fermo", "fix": "controlla"}]
    notify_faults(faults, now=NOW, registry_path=registry, sender=dead_sender, log_path=log)
    again = notify_faults(faults, now=NOW, registry_path=registry, sender=dead_sender, log_path=log)
    assert len(calls) == 1
    assert again[0]["deduped"] is True
    assert log.exists()  # event stays in the register even if ntfy is down


def test_run_guardians_six_rows_no_alert_by_default(tmp_path):
    forward = _write_forward(
        tmp_path, [(NOW.date() - timedelta(days=i)).isoformat() for i in (1, 0)])
    payload = run_guardians(
        now=NOW, alert=False,
        task_reader=lambda: {DAILY_TASK: _task(NOW - timedelta(hours=1)),
                             WEEKLY_TASK: _task(NOW - timedelta(days=1))},
        forward_path=forward,
        price_fetcher=lambda: {"available": True, "price": 10.0, "source": "coinbase",
                               "ts": NOW.isoformat(), "errors": {}},
        data_provider=lambda _now: _instruments(),
        disk_usage=lambda _p: (200 * GB, 100 * GB, 100 * GB),
        clock_fetcher=lambda: 0.0,
        alert_registry=tmp_path / "guardian_alerts.json",
    )
    assert len(payload["checks"]) == 7
    assert payload["overall"] == "ok"
    assert payload["alerts"] == []
    assert not (tmp_path / "guardian_alerts.json").exists()
    text = render_guardians_text(payload)
    assert "Esito finale: ok (7 ok, 0 attenzione, 0 guasto)" in text


def test_run_guardians_alert_sends_ntfy_once(tmp_path):
    sent: list[str] = []

    def sender(title, message):
        sent.append(title)
        return True, "ok"

    forward = _write_forward(tmp_path, [NOW.date().isoformat()])
    registry = tmp_path / "guardian_alerts.json"
    payload = run_guardians(
        now=NOW, alert=True,
        task_reader=lambda: {DAILY_TASK: _task(NOW - timedelta(hours=30)),
                             WEEKLY_TASK: _task(NOW - timedelta(days=1))},
        forward_path=forward,
        price_fetcher=lambda: {"available": True, "price": 10.0, "source": "coinbase",
                               "ts": NOW.isoformat(), "errors": {}},
        data_provider=lambda _now: _instruments(),
        disk_usage=lambda _p: (200 * GB, 100 * GB, 100 * GB),
        clock_fetcher=lambda: 0.0,
        alert_registry=registry,
        notifications_log=tmp_path / "notifications.jsonl",
        sender=sender,
    )
    assert payload["overall"] == "guasto"
    assert payload["alerts"][0]["sent"] is True
    assert len(sent) == 1
    assert "Task giornaliero" in sent[0]


@pytest.mark.skipif(True, reason="covered by test_run_guardians_alert_sends_ntfy_once")
def test_placeholder():
    pass
