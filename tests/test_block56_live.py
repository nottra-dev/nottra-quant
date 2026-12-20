"""Block 56: live intraday payload (Kraken OHLC) con fetch finto."""
from __future__ import annotations

import nottra_quant.live_intraday as li


def _fake_candles(n: int = 30) -> list[list]:
    return [
        [1700000000 + i * 60, 100.0 + i, 101.0 + i, 99.0 + i, 100.5 + i, 10.0, 100.5, 10.0]
        for i in range(n)
    ]


def test_candles_to_frames_keeps_last_max(monkeypatch):
    monkeypatch.setattr(li, "MAX_CANDLES", 5)
    rows = li.candles_to_frames(_fake_candles(20))
    assert len(rows) == 5
    assert rows[0]["o"] == 115.0
    assert rows[-1]["c"] == 100.5 + 19


def test_symbol_entry_reports_unreachable_when_fetch_fails(monkeypatch):
    monkeypatch.setattr(li, "fetch_ohlc", lambda pair, interval: None)
    entry = li.symbol_entry("BTC")
    assert entry["status"] == "non raggiungibile"
    assert entry["reason"] == "nessuna coppia disponibile su Kraken"
    assert entry["timeframes"] == {}
    entry2 = li.symbol_entry("AAPL")
    assert entry2["status"] == "non raggiungibile"
    assert entry2["timeframes"] == {}


def test_symbol_entry_with_fake_candles(monkeypatch):
    monkeypatch.setattr(li, "fetch_ohlc", lambda pair, interval: _fake_candles())
    entry = li.symbol_entry("BTC")
    for tf in li.TIMEFRAME_MINUTES:
        info = entry["timeframes"][tf]
        assert info["status"] == "in uso"
        assert info["count"] == len(_fake_candles())
        assert info["candles"][0]["o"] == 100.0


def test_build_payload_with_fake_candles(monkeypatch):
    monkeypatch.setattr(li, "fetch_ohlc", lambda pair, interval: _fake_candles())
    payload = li.build_payload()
    assert "generated_at" in payload
    assert payload["source"] == li.SOURCE
    assert "BTC" in payload["symbols"]
    assert "AAPL" in payload["symbols"]
    assert payload["symbols"]["AAPL"]["status"] == "non raggiungibile"


def test_is_stale_with_old_payload():
    payload = {"generated_at": "2026-01-01T00:00:00+01:00"}
    assert li.is_stale(payload) is True


def test_is_stale_with_recent_payload():
    payload = {"generated_at": li.rome_now().isoformat()}
    assert li.is_stale(payload, max_age_hours=6.0) is False
