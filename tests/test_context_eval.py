"""Context evaluation: the gate keeps exactly the surviving trades, honestly."""

import json

import pytest

from nottra_quant import context_eval


def make_results(tmp_path):
    folds = []
    for index, base_profit in enumerate((-100.0, 300.0)):
        trades = [
            {"open_date": "2025-01-05T00:00:00+00:00", "profit_abs": base_profit},
            {"open_date": "2025-01-06T00:00:00+00:00", "profit_abs": -50.0},
        ]
        folds.append(
            {
                "fold": index,
                "test_start": "2025-01-01T00:00:00+00:00",
                "test_end": "2025-03-01T00:00:00+00:00",
                "test_trades": trades,
            }
        )
    path = tmp_path / "walkforward.json"
    path.write_text(
        json.dumps({"strategies": {"TrendVol": {"folds": folds}}}), encoding="utf-8"
    )
    return path


def history(block_day_value: int = 5):
    return [
        {"date": "2025-01-05T00:00:00+00:00", "value": 80, "classification": "Greed"},
        {"date": "2025-01-06T00:00:00+00:00", "value": block_day_value,
         "classification": "Extreme Fear"},
    ]


def test_gate_keeps_only_the_surviving_trades(tmp_path):
    result = context_eval.evaluate(paths=[make_results(tmp_path)], history=history())
    assert result["kept_trades"] == 2
    assert result["skipped_trades"] == 2
    fold = result["folds"][0]
    assert fold["base_trades"] == 2
    assert fold["context_trades"] == 1
    # Without context the -50 loss was there; with context only the first trade.
    assert fold["context_return_pct"] > fold["base_return_pct"]
    assert result["context_helps"] is True


def test_gate_that_blocks_winners_is_reported_as_not_helping(tmp_path):
    # Block day is a winning day: the gate hurts.
    rows = [
        {"date": "2025-01-05T00:00:00+00:00", "value": 5, "classification": "Extreme Fear"},
        {"date": "2025-01-06T00:00:00+00:00", "value": 90, "classification": "Greed"},
    ]
    result = context_eval.evaluate(paths=[make_results(tmp_path)], history=rows)
    assert result["context_helps"] is False
    assert "did not improve" in result["verdict"]
    assert "informative only" in result["verdict"]


def test_missing_day_is_blocked_not_guessed(tmp_path):
    assert context_eval.context_allows(None) is False
    assert context_eval.context_allows(20) is False
    assert context_eval.context_allows(21) is True


def test_markdown_table_and_verdict(tmp_path):
    result = context_eval.evaluate(paths=[make_results(tmp_path)], history=history())
    text = context_eval.render_markdown(result)
    assert "| Fold |" in text
    assert "**Verdict:" in text
    assert "80" not in text  # no invented numbers, only the measured ones


def test_write_comparison_round_trip(tmp_path):
    out = tmp_path / "comparison.md"
    path = context_eval.write_comparison(out_path=out, paths=[make_results(tmp_path)],
                                         history=history())
    assert path.exists()
    assert "Does the context help" in path.read_text(encoding="utf-8")


def test_no_strategy_results_raises(tmp_path):
    with pytest.raises(ValueError, match="TrendVol"):
        context_eval.evaluate(paths=[tmp_path / "missing.json"], history=[])
