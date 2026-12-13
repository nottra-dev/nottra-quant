"""Block 23: PC clock vs external clock.

The clock on this PC was 20618 s (about 5.7 hours) behind the real time,
which silently moved every scheduled task. These tests pin the clock
check in doctor and in the guardians with hand-built offset values:
under 120 s is ok, over 120 s is a fault, no external time is declared
instead of invented.
"""
from __future__ import annotations

from datetime import UTC, datetime

from nottra_quant import doctor as doctor_mod
from nottra_quant.doctor import check_clock, clock_offset_seconds, evaluate_clock
from nottra_quant.guardians import check_clock as guardian_clock
from nottra_quant.guardians import run_guardians

EPOCH = 1797145500.0  # 2026-12-13T07:05:00Z-ish anchor for hand-built values


def test_offset_is_local_minus_external():
    assert clock_offset_seconds(EPOCH, EPOCH + 30) == 30.0
    assert clock_offset_seconds(EPOCH, EPOCH - 20618) == -20618.0


def test_doctor_clock_ok_under_limit():
    row = evaluate_clock(45.0)
    assert row.status == "ok" and row.name == "Clock"
    assert "+45.0s" in row.detail


def test_doctor_clock_fault_over_limit():
    row = evaluate_clock(-20618.5)
    assert row.status == "fail"
    assert "20618" in row.detail or "20618.5" in row.detail
    assert "w32tm" in row.fix


def test_doctor_clock_unreadable_is_warn_not_fault():
    row = evaluate_clock(None)
    assert row.status == "warn"
    assert "non disponibile" in row.detail or "not readable" in row.detail or "not" in row.detail


def test_doctor_check_clock_with_hand_fetcher():
    row = check_clock(local_epoch=EPOCH + 10, fetcher=lambda: EPOCH)
    assert row.status == "ok"
    row = check_clock(local_epoch=EPOCH - 3600, fetcher=lambda: EPOCH)
    assert row.status == "fail"
    row = check_clock(local_epoch=EPOCH, fetcher=lambda: None)
    assert row.status == "warn"


def test_doctor_clock_in_run_checks():
    names = [c.name for c in doctor_mod.run_checks(port=0)]
    assert "Clock" in names


def test_guardian_clock_ok_fault_and_unreadable():
    ok = guardian_clock(12.0)
    assert ok["status"] == "ok" and ok["id"] == "clock"
    bad = guardian_clock(-20618.0)
    assert bad["status"] == "guasto" and bad["code"] == "clock_offset"
    assert "w32tm" in bad["fix"]
    none_row = guardian_clock(None, fetcher=lambda: None)
    assert none_row["status"] == "attenzione"
    assert none_row["code"] == "clock_unreadable"


def test_run_guardians_has_seventh_clock_row(tmp_path):
    forward = tmp_path / "block11_forward.jsonl"
    today = datetime.now(UTC).date().isoformat()
    forward.write_text(f'{{"date": "{today}", "equity": 10000.0}}\n', encoding="utf-8")
    payload = run_guardians(
        now=datetime.now(UTC), alert=False, task_reader=lambda: {},
        forward_path=forward,
        price_fetcher=lambda: {"available": True, "price": 1.0, "source": "coinbase",
                               "ts": "x", "errors": {}},
        data_provider=lambda _now: {"instruments": []},
        disk_usage=lambda _p: (200 * 1024**3, 100 * 1024**3, 100 * 1024**3),
        clock_fetcher=lambda: 999999.0,
        alert_registry=tmp_path / "guardian_alerts.json",
    )
    clock_rows = [r for r in payload["checks"] if r["id"] == "clock"]
    assert len(clock_rows) == 1
    assert clock_rows[0]["status"] == "guasto"
    assert len(payload["checks"]) == 7
