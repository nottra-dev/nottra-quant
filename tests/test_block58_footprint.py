"""Block 58 - test footprint (nottra_quant/footprint.py)."""
from __future__ import annotations

from nottra_quant import footprint


def _t(price, volume, side, ts):
    return {"price": price, "volume": volume, "side": side, "time_utc": ts}


def test_compute_candle_known():
    trades = [
        _t(100.0, 1.0, "buy", "2026-12-20T10:00:00+00:00"),
        _t(100.0, 1.0, "buy", "2026-12-20T10:00:10+00:00"),
        _t(100.0, 1.0, "sell", "2026-12-20T10:00:20+00:00"),
        _t(100.0, 2.0, "buy", "2026-12-20T10:00:30+00:00"),
    ]
    c = footprint.compute_candle(trades)
    assert c["trade_count"] == 4
    assert c["total_volume"] == 5.0
    assert c["buy_volume"] == 4.0
    assert c["sell_volume"] == 1.0
    assert c["delta"] == 3.0
    assert c["open"] == 100.0
    assert c["close"] == 100.0
    assert c["high"] == 100.0
    assert c["low"] == 100.0
    # buy/sell = 4 -> squilibrio buy
    assert any(i["side"] == "buy" and i["price"] == 100.0 for i in c["imbalances"])


def test_imbalance_ratio_threshold():
    # buy=2, sell=1 -> ratio 2 < 3, nessun squilibrio
    trades = [
        _t(100.0, 2.0, "buy", "2026-12-20T10:00:00+00:00"),
        _t(100.0, 1.0, "sell", "2026-12-20T10:00:10+00:00"),
    ]
    c = footprint.compute_candle(trades)
    assert c["imbalances"] == []


def test_stacked_imbalance():
    trades = [
        _t(100.0, 3.0, "buy", "2026-12-20T10:00:00+00:00"),
        _t(100.0, 0.5, "sell", "2026-12-20T10:00:01+00:00"),
        _t(101.0, 3.0, "buy", "2026-12-20T10:00:02+00:00"),
        _t(101.0, 0.5, "sell", "2026-12-20T10:00:03+00:00"),
    ]
    c = footprint.compute_candle(trades)
    assert len(c["stacked_imbalances"]) >= 1
    assert c["stacked_imbalances"][0]["side"] == "buy"


def test_absorption():
    # livello 100: volume alto, delta piccolo, prezzo al massimo (non passa)
    trades = [
        _t(100.0, 5.0, "buy", "2026-12-20T10:00:00+00:00"),
        _t(100.0, 4.5, "sell", "2026-12-20T10:00:01+00:00"),
        _t(99.0, 0.5, "sell", "2026-12-20T10:00:02+00:00"),
    ]
    c = footprint.compute_candle(trades)
    assert any(a["price"] == 100.0 for a in c["absorptions"])


def test_divergence():
    # prezzo sale (99->101) ma delta negativo
    trades = [
        _t(99.0, 5.0, "sell", "2026-12-20T10:00:00+00:00"),
        _t(101.0, 1.0, "buy", "2026-12-20T10:00:10+00:00"),
    ]
    c = footprint.compute_candle(trades)
    assert c["divergence"] is True


def test_empty_candle():
    c = footprint.compute_candle([])
    assert c["trade_count"] == 0
    assert c["total_volume"] == 0.0
    assert c["divergence"] is False


def test_compute_footprint_cumulative():
    trades = [
        _t(100.0, 1.0, "buy", "2026-12-20T10:00:00+00:00"),
        _t(100.0, 1.0, "sell", "2026-12-20T10:02:00+00:00"),
    ]
    out = footprint.compute_footprint(trades, 1)
    assert len(out) == 2
    assert out[0]["cumulative_delta"] == 1.0
    assert out[1]["cumulative_delta"] == 0.0
    assert out[1]["delta_at_close"] == 0.0


def test_group_trades_by_candle():
    trades = [
        _t(100.0, 1.0, "buy", "2026-12-20T10:00:00+00:00"),
        _t(100.0, 1.0, "sell", "2026-12-20T10:00:30+00:00"),
        _t(100.0, 1.0, "buy", "2026-12-20T10:01:30+00:00"),
    ]
    buckets = footprint.group_trades_by_candle(trades, 1)
    assert len(buckets) == 2
    assert len(buckets[0]) == 2
    assert len(buckets[1]) == 1
