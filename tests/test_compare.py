"""Comparison tables: same folds, real numbers, no invented values."""

import json

import pytest

from nottra_quant.compare import build_comparison, fold_returns, load, summary_rows


def _payload(returns: list[float]) -> dict:
    folds = [
        {
            "fold": index,
            "test_metrics": {"total_return_pct": value},
            "test_trades": [],
        }
        for index, value in enumerate(returns)
    ]
    aggregate = {
        "trades": 10,
        "total_return_pct": sum(returns),
        "profit_factor": 0.9,
        "sharpe": -0.5,
        "max_drawdown_pct": 12.0,
        "win_rate": 0.45,
        "expectancy_abs": -3.2,
    }
    return {"strategies": {"TrendVol": {"folds": folds, "aggregate": aggregate}}}


def test_build_comparison_writes_tables(tmp_path):
    first = tmp_path / "a.json"
    first.write_text(json.dumps(_payload([1.0, -2.0])), encoding="utf-8")
    out = build_comparison([first], tmp_path / "cmp.md")
    text = out.read_text(encoding="utf-8")
    assert "Out-of-sample summary" in text
    assert "Trend following, fixed rules" in text
    assert "-1.00%" in text


def test_regime_and_freqai_sections_appear(tmp_path):
    payload = _payload([1.0])
    payload["strategies"]["TrendRegime"] = payload["strategies"]["TrendVol"]
    payload["strategies"]["TrendFreqAI"] = payload["strategies"]["TrendVol"]
    path = tmp_path / "all.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    text = build_comparison([path], tmp_path / "cmp.md").read_text(encoding="utf-8")
    assert "Regime gate: with and without" in text
    assert "FreqAI against the fixed rules" in text


def test_missing_files_are_skipped_but_empty_input_fails(tmp_path):
    assert load([tmp_path / "missing.json"]) == {}
    with pytest.raises(ValueError, match="no results"):
        build_comparison([tmp_path / "missing.json"], tmp_path / "cmp.md")


def test_rows_and_folds_align():
    strategies = load_data = {
        "TrendVol": {"folds": [{"test_metrics": {"total_return_pct": 1.0}}], "aggregate": {
            "trades": 1, "total_return_pct": 1.0, "profit_factor": 1.0, "sharpe": 0.0,
            "max_drawdown_pct": 0.0, "win_rate": 1.0, "expectancy_abs": 1.0}},
    }
    rows = summary_rows(load_data)
    assert rows[0][2] == "1.00%"
    folds = fold_returns(strategies, ["TrendVol", "Missing"])
    assert folds == [["Fold 1", "1.00%", "n/a"]]
