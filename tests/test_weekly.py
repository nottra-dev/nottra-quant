"""Weekly report: written from stored data, honest when data is missing."""

import json
from datetime import UTC, datetime

from nottra_quant.decisions import DecisionLog
from nottra_quant.weekly import build_weekly


def _seed(path, now: datetime) -> None:
    with DecisionLog(path) as log:
        log.record(
            now.replace(hour=1), "BTC/USDT", "enter", 100.0, {"rsi": 61.0}, "trend up"
        )
        log.record(now.replace(hour=5), "BTC/USDT", "exit", 96.0, {}, "trend off")
        log.record(now.replace(hour=7), "BTC/USDT", "enter", 100.0, {"rsi": 55.0}, "trend up")
        log.record(now.replace(hour=9), "BTC/USDT", "exit", 103.0, {}, "trend off")
        log.record(now.replace(hour=10), "BTC/USDT", "hold", 104.0, {}, "no rule matched")
        log.attach_outcomes()


def test_report_uses_the_stored_numbers(tmp_path):
    now = datetime(2026, 5, 10, 12, tzinfo=UTC)
    db = tmp_path / "decisions.sqlite"
    _seed(db, now)
    learning = {
        "method": "test method",
        "summary": {
            "fold_pair_combinations": 8,
            "with_test_events": 6,
            "brier_improved": 2,
            "test_events": 40,
            "kept_win_rate_pct": 52.0,
            "skipped_win_rate_pct": 44.0,
            "skipped_events": 12,
        },
    }
    walk = {"strategies": {"TrendVol": {"aggregate": {"trades": 156, "total_return_pct": -11.15, "max_drawdown_pct": 14.86}}}}
    learning_path = tmp_path / "learning.json"
    walk_path = tmp_path / "walkforward.json"
    learning_path.write_text(json.dumps(learning), encoding="utf-8")
    walk_path.write_text(json.dumps(walk), encoding="utf-8")

    out = build_weekly(
        db_path=db,
        learning_path=learning_path,
        walkforward_path=walk_path,
        out_path=tmp_path / "weekly.md",
        now=now,
    )
    text = out.read_text(encoding="utf-8")
    assert "Weekly paper review" in text
    assert "Paper trading only" in text
    assert "50.0%" in text  # one win of two closed entries
    assert "Where it was wrong" in text
    assert "What it would change" in text
    assert "-11.15%" in text
    assert "test method" in text


def test_report_is_honest_when_there_is_no_data(tmp_path):
    db = tmp_path / "empty.sqlite"
    DecisionLog(db).close()
    out = build_weekly(
        db_path=db,
        learning_path=tmp_path / "missing_learning.json",
        walkforward_path=tmp_path / "missing_walk.json",
        out_path=tmp_path / "weekly.md",
        now=datetime(2026, 5, 10, tzinfo=UTC),
    )
    text = out.read_text(encoding="utf-8")
    assert "No closed paper entry in this window" in text
    assert "No calibration file found" in text
    assert "No walk-forward results found" in text
