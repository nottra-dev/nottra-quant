"""Block 58 - test volume profile e TPO (nottra_quant/volume_profile.py)."""
from __future__ import annotations

from nottra_quant import volume_profile as vp


def _t(price, volume, ts):
    return {"price": price, "volume": volume, "time_utc": ts}


def test_volume_profile_known():
    # 10 unita' a 100, 4 a 101, 1 a 99 -> POC 100
    trades = [_t(100.0, 10.0, "2026-12-20T10:00:00+00:00")] * 1 + \
             [_t(100.0, 1.0, "2026-12-20T10:00:00+00:00") for _ in range(0)] + \
             [_t(101.0, 4.0, "2026-12-20T10:00:00+00:00"),
              _t(99.0, 1.0, "2026-12-20T10:00:00+00:00")]
    # volume: 100->10? adjust: make 100 have 10 total
    trades = ([_t(100.0, 10.0, "2026-12-20T10:00:00+00:00")] +
              [_t(101.0, 4.0, "2026-12-20T10:00:00+00:00")] +
              [_t(99.0, 1.0, "2026-12-20T10:00:00+00:00")])
    p = vp.volume_profile(trades, 1.0)
    assert p["poc"] == 100.0
    assert p["total_volume"] == 15.0
    assert p["vah"] >= 100.0
    assert p["val"] <= 100.0
    assert 99.0 in p["bins"]
    assert p["value_area_pct_reached"] >= 0.7 - 1e-9


def test_volume_profile_empty():
    p = vp.volume_profile([], 1.0)
    assert p["poc"] is None
    assert p["total_volume"] == 0.0


def test_volume_profile_bad_bin():
    trades = [_t(100.0, 1.0, "2026-12-20T10:00:00+00:00")]
    p = vp.volume_profile(trades, 0.0)
    assert p["poc"] is None


def test_tpo_known():
    trades = [
        _t(100.0, 1.0, "2026-12-20T10:00:00+00:00"),
        _t(100.0, 1.0, "2026-12-20T10:05:00+00:00"),
        _t(101.0, 1.0, "2026-12-20T10:35:00+00:00"),
    ]
    t = vp.tpo_profile(trades, 1.0, 30)
    assert t["letters"] == ["A", "B"]
    assert t["poc"] == 100.0
    assert 100.0 in t["tpo_bins"]
    assert set(t["tpo_bins"][100.0]) == {"A"}
    assert t["initial_balance_high"] is not None
    assert t["initial_balance_low"] is not None


def test_tpo_double_distribution():
    trades = [
        _t(100.0, 1.0, "2026-12-20T10:00:00+00:00"),
        _t(105.0, 1.0, "2026-12-20T10:00:00+00:00"),
    ]
    t = vp.tpo_profile(trades, 1.0, 30)
    assert t["double_distribution"] is True
    assert t["clusters"] == 2


def test_tpo_empty():
    t = vp.tpo_profile([], 1.0)
    assert t["poc"] is None
    assert t["letters"] == []


def test_split_sessions():
    trades = [
        _t(100.0, 1.0, "2026-12-20T10:00:00+00:00"),
        _t(100.0, 1.0, "2026-12-21T10:00:00+00:00"),
    ]
    s = vp.split_sessions(trades)
    assert len(s) == 2
