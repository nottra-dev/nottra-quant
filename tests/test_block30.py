"""Block 30 scanner: fixed synthetic data only, no network anywhere."""
from __future__ import annotations

import json
from datetime import UTC, datetime

import numpy as np
import pandas as pd

from nottra_quant.scanner import (
    asset_facts,
    load_config,
    reason_lines,
    scan,
)

NOW = datetime.now(UTC)


def _series(start: float, drift: float, n: int = 300, vol: float = 0.002) -> pd.Series:
    idx = pd.date_range(end=pd.Timestamp(datetime.now(UTC)).normalize(), periods=n, freq="D", tz="UTC")
    rng = np.random.default_rng(3)
    vals = start * np.cumprod(1.0 + drift + rng.normal(0, vol, n))
    return pd.Series(vals, index=idx, name="close")


def _frame(s: pd.Series) -> pd.DataFrame:
    return pd.DataFrame({"date": s.index, "close": s.values})


def test_facts_and_score_order() -> None:
    up = _series(100.0, 0.002)
    down = _series(100.0, -0.002)
    sp = _series(5000.0, 0.0)
    frames = {"UP": _frame(up), "DOWN": _frame(down), "SP500": _frame(sp)}
    rep = scan(frames, now=NOW)
    kept = rep["kept"]
    assert kept[0]["asset"] == "UP"
    assert kept[0]["score"] > kept[-1]["score"]
    assert kept[0]["above_ma200"] is True
    assert kept[0]["mom3_pct"] is not None and kept[0]["mom3_pct"] > 0
    lines = reason_lines(kept[0])
    assert len(lines) == 3
    assert "media 200" in lines[0] or "media" in lines[0]


def test_missing_and_stale_asset() -> None:
    fresh = _series(100.0, 0.001)
    old_idx = pd.date_range(end=pd.Timestamp(datetime.now(UTC)).normalize(), periods=300, freq="D", tz="UTC")
    stale = pd.Series(np.full(300, 50.0), index=old_idx)
    frames = {"A": _frame(fresh), "OLD": _frame(stale), "SP500": _frame(_series(5000.0, 0.0))}
    frames["OLD"] = pd.DataFrame({"date": old_idx - pd.Timedelta(days=30),
                                  "close": stale.values})
    rep = scan(frames, now=NOW)
    assert rep["assets_seen"] == 3
    # OLD ended 30 days before the others -> dato non aggiornato
    assert any(r["asset"] == "OLD" for r in rep["stale"])
    assert all(r["asset"] != "OLD" for r in rep["kept"])


def test_filters_remove_and_count() -> None:
    s = _series(100.0, 0.001, vol=0.03)  # very volatile
    frames = {"HOT": _frame(s), "SP500": _frame(_series(5000.0, 0.0))}
    cfg = load_config()
    cfg["max_volatility_20d"] = 0.10
    rep = scan(frames, now=NOW, cfg=cfg)
    assert rep["filters"]["removed_high_volatility"] >= 1
    assert all(r["asset"] != "HOT" for r in rep["kept"])


def test_volume_filter_with_measured_volume() -> None:
    s = _series(100.0, 0.001)
    idx = s.index
    vols = pd.Series(np.full(len(s), 1000.0), index=idx)
    vols.iloc[-1] = 100.0  # last session 10x below the 20-session mean
    frames = {"QUIET": _frame(s), "SP500": _frame(_series(5000.0, 0.0))}
    rep = scan(frames, volumes={"QUIET": vols}, now=NOW)
    assert rep["filters"]["removed_low_volume"] == 1
    assert all(r["asset"] != "QUIET" for r in rep["kept"])


def test_asset_facts_short_history() -> None:
    s = _series(100.0, 0.001, n=10)
    f = asset_facts("X", s, None, None, NOW)
    assert f["ma200"] is None
    assert f["mom12_pct"] is None
    assert "non" in reason_lines(f)[0] or "non calcolabile" in reason_lines(f)[0]


def test_json_shape(tmp_path) -> None:
    frames = {"A": _frame(_series(100.0, 0.001)),
              "SP500": _frame(_series(5000.0, 0.0))}
    rep = scan(frames, now=NOW)
    out = tmp_path / "scan.json"
    out.write_text(json.dumps(rep, default=str), encoding="utf-8")
    back = json.loads(out.read_text(encoding="utf-8"))
    assert back["assets_seen"] == 2
    assert "kept" in back and "filters" in back

    cfg = load_config()
    assert cfg["weights"]["trend"] == 1.0
    assert cfg["min_relative_volume"] == 0.5
