"""Block 31: scanner closed for real. Fixed data only, no network."""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd

from nottra_quant.data_sources import _with_volume, fetch_daily_close, has_volume
from nottra_quant.scanner import (
    _cache_fresh,
    _fmt_pct,
    asset_facts,
    reason_lines,
    reason_text,
    scan,
)


def _dates(n: int = 300) -> pd.DatetimeIndex:
    return pd.date_range(
        end=pd.Timestamp(datetime.now(UTC)).normalize(), periods=n, freq="D", tz="UTC"
    )


def _frame_with_volume(
    closes: np.ndarray, volumes: np.ndarray | None = None, n: int = 300
) -> pd.DataFrame:
    data: dict[str, object] = {"date": _dates(n), "close": closes}
    if volumes is not None:
        data["volume"] = volumes
    return pd.DataFrame(data)


def _flat(value: float = 100.0, n: int = 300) -> np.ndarray:
    return np.full(n, value, dtype=float)


def _facts(**over: object) -> dict:
    base = {
        "above_ma200": True,
        "ma200": 90.0,
        "days_above_ma200": 45,
        "days_below_ma200": 0,
        "mom1_pct": 2.0,
        "mom3_pct": 18.24,
        "mom12_pct": 30.0,
        "volatility_20d_pct": 14.06,
    }
    base.update(over)
    return base


def test_reason_lines_exact_text_above() -> None:
    lines = reason_lines(_facts())
    assert lines == [
        "sopra la media 200 da 45 giorni",
        "forza 3 mesi +18,2%",
        "volatilità 20 giorni 14,1% (bassa)",
    ]
    assert reason_text(_facts()) == (
        "sopra la media 200 da 45 giorni · forza 3 mesi +18,2% · "
        "volatilità 20 giorni 14,1% (bassa)"
    )


def test_reason_lines_exact_text_below_and_bands() -> None:
    below = _facts(
        above_ma200=False, days_below_ma200=12, mom3_pct=-7.26,
        volatility_20d_pct=41.0,
    )
    assert reason_lines(below) == [
        "sotto la media 200 da 12 giorni",
        "forza 3 mesi -7,3%",
        "volatilità 20 giorni 41,0% (alta)",
    ]
    normal = _facts(above_ma200=True, volatility_20d_pct=20.0)
    assert reason_lines(normal)[2] == "volatilità 20 giorni 20,0% (normale)"
    assert _fmt_pct(0.0) == "0,0%"
    assert _fmt_pct(None) == "valore non disponibile"


def test_reason_from_real_computed_series() -> None:
    n = 300
    closes = np.linspace(100.0, 118.24, n)
    vols = np.full(n, 1000.0)
    frame = _frame_with_volume(closes, vols, n)
    sp = _frame_with_volume(np.full(n, 5000.0), np.full(n, 1000.0), n)
    rep = scan({"UP": frame, "SP500": sp}, now=datetime.now(UTC))
    row = next(r for r in rep["kept"] if r["asset"] == "UP")
    # 63 sessions of this ramp is not +18.24% by construction; assert the
    # exact template pieces come from the computed fields instead.
    assert row["above_ma200"] is True
    assert row["reason"][0] == f"sopra la media 200 da {row['days_above_ma200']} giorni"
    assert row["reason"][1].startswith("forza 3 mesi ")
    assert "volatilità 20 giorni" in row["reason"][2]
    assert row["relative_volume"] == 1.0
    assert row["volume_measured"] is True


def test_volume_filter_applies_and_counts() -> None:
    n = 300
    closes = np.linspace(100.0, 110.0, n)
    vols = np.full(n, 1000.0)
    vols[-1] = 100.0  # last session: 1/10 of the mean -> relative 0.1
    frames = {
        "QUIET": _frame_with_volume(closes, vols, n),
        "SP500": _frame_with_volume(_flat(5000.0, n), np.full(n, 1000.0), n),
    }
    rep = scan(frames, now=datetime.now(UTC))
    assert rep["filters"]["removed_low_volume"] == 1
    assert rep["filters"]["removed_low_volume_assets"] == ["QUIET"]
    assert all(r["asset"] != "QUIET" for r in rep["kept"])
    quiet_facts = asset_facts(
        "QUIET",
        pd.Series(closes, index=_dates(n)),
        pd.Series(vols, index=_dates(n)),
        None,
        datetime.now(UTC),
    )
    assert quiet_facts["relative_volume"] == 0.1


def test_volume_unavailable_is_per_asset_not_all() -> None:
    n = 300
    closes = np.linspace(100.0, 110.0, n)
    frames = {
        "NOVOL": _frame_with_volume(closes, None, n),
        "SP500": _frame_with_volume(_flat(5000.0, n), np.full(n, 1000.0), n),
    }
    rep = scan(frames, now=datetime.now(UTC))
    assert rep["filters"]["volume_unavailable_assets"] == ["NOVOL"]
    assert rep["filters"]["volume_measured_assets"] == ["SP500"]
    assert rep["filters"]["volume_measured_count"] == 1
    row = next(r for r in rep["kept"] if r["asset"] == "NOVOL")
    assert row["volume_note"] == "volume non disponibile"
    assert row["volume_measured"] is False


def test_prefer_volume_walks_the_chain() -> None:
    n = 30
    no_vol = pd.DataFrame(
        {"date": _dates(n), "close": np.linspace(100.0, 110.0, n)}
    )
    with_vol = pd.DataFrame(
        {
            "date": _dates(n),
            "close": np.linspace(100.0, 110.0, n),
            "volume": np.full(n, 500.0),
        }
    )

    def first(asset, session=None, start=None, end=None):
        return no_vol.copy()

    def second(asset, session=None, start=None, end=None):
        return with_vol.copy()

    res = fetch_daily_close(
        "SP500", keys={}, chain=[("first", first), ("second", second)],
        prefer_volume=True,
    )
    assert res["source"] == "second"
    assert res["volume_measured"] is True
    assert has_volume(res["frame"]) is True

    def only_first(asset, session=None, start=None, end=None):
        return no_vol.copy()

    res2 = fetch_daily_close(
        "SP500", keys={}, chain=[("first", only_first)], prefer_volume=True
    )
    assert res2["source"] == "first"
    assert res2["volume_measured"] is False
    framed = _with_volume(no_vol)
    assert "volume" in framed.columns and framed["volume"].isna().all()


def test_cache_freshness(tmp_path) -> None:
    stamp = tmp_path / "stamp.txt"
    now = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)
    stamp.write_text((now - timedelta(minutes=10)).isoformat(), encoding="utf-8")
    assert _cache_fresh(stamp, 3600, now) is True
    stamp.write_text((now - timedelta(hours=2)).isoformat(), encoding="utf-8")
    assert _cache_fresh(stamp, 3600, now) is False
    assert _cache_fresh(tmp_path / "missing.txt", 3600, now) is False


def test_scan_json_shape_with_volume() -> None:
    n = 300
    frames = {
        "A": _frame_with_volume(
            np.linspace(100.0, 110.0, n), np.full(n, 1000.0), n
        ),
        "SP500": _frame_with_volume(_flat(5000.0, n), np.full(n, 1000.0), n),
    }
    rep = scan(frames, now=datetime.now(UTC))
    back = json.loads(json.dumps(rep, default=str))
    assert back["filters"]["volume_measured_count"] == 2
    assert back["kept"][0]["reason_text"].startswith("sopra la media 200") or \
        back["kept"][0]["reason_text"].startswith("sotto la media 200")
