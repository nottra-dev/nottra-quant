import json
from pathlib import Path

import pandas as pd

import nottra_quant.forward as fwd


def _prices() -> pd.DataFrame:
    idx = pd.bdate_range("2018-01-01", periods=900)
    return pd.DataFrame(
        {"BTC": list(range(100, 1000)), "ETH": list(range(100, 1000))}, index=idx
    )


def test_forward_writes_jsonl_with_weights_and_value(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(fwd, "load_prices", _prices)
    log = tmp_path / "reg.jsonl"
    state = tmp_path / "state.json"
    row = fwd.record_once(log, state)
    lines = log.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    parsed = json.loads(lines[0])
    for key in ("date", "weights", "portfolio_value", "equity"):
        assert key in parsed
    assert row["weights"]
    assert sum(row["weights"].values()) <= 1.0001
    assert state.exists()
