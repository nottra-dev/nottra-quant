"""Equity history: points are real, windows filter, absence is honest."""

from datetime import UTC, datetime, timedelta

import pytest

from nottra_quant import equity_history


def test_record_and_read_back(tmp_path):
    path = tmp_path / "equity_history.jsonl"
    equity_history.record_point(1000.0, 1000.0, path=path, min_interval_seconds=0)
    equity_history.record_point(980.0, 1000.0, path=path, min_interval_seconds=0)
    payload = equity_history.load_history("all", path=path)
    assert payload["available"] is True
    assert payload["points"] == 2
    assert payload["series"][1]["drawdown_pct"] == pytest.approx(2.0)
    assert payload["first_ts"] and payload["last_ts"]


def test_too_recent_points_are_not_duplicated(tmp_path):
    path = tmp_path / "equity_history.jsonl"
    now = datetime.now(UTC)
    equity_history.record_point(1000.0, 1000.0, path=path, when=now, min_interval_seconds=3600)
    assert equity_history.record_point(
        1001.0, 1000.0, path=path, when=now + timedelta(minutes=1),
        min_interval_seconds=3600,
    ) is None
    assert equity_history.load_history("all", path=path)["points"] == 1


def test_missing_history_says_nessuno_storico(tmp_path):
    payload = equity_history.load_history("7d", path=tmp_path / "missing.jsonl")
    assert payload["available"] is False
    assert payload["reason"] == "nessuno storico"
    assert payload["starts_from"]


def test_windows_filter_by_time(tmp_path):
    path = tmp_path / "equity_history.jsonl"
    old = datetime.now(UTC) - timedelta(days=10)
    recent = datetime.now(UTC)
    equity_history.record_point(900.0, 1000.0, path=path, when=old, min_interval_seconds=0)
    equity_history.record_point(990.0, 1000.0, path=path, when=recent, min_interval_seconds=0)
    assert equity_history.load_history("all", path=path)["points"] == 2
    assert equity_history.load_history("7d", path=path)["points"] == 1
    assert equity_history.load_history("24h", path=path)["points"] == 1


def test_unknown_window_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="unknown window"):
        equity_history.load_history("year", path=tmp_path / "h.jsonl")


def test_corrupt_lines_are_skipped(tmp_path):
    path = tmp_path / "equity_history.jsonl"
    path.write_text('{"ts": "2026-01-01T00:00:00+00:00", "equity": 1000.0, '
                    '"peak_equity": 1000.0, "drawdown_pct": 0.0}\nnot json\n', encoding="utf-8")
    payload = equity_history.load_history("all", path=path)
    assert payload["points"] == 1
