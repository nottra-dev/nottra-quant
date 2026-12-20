"""Blocco 61: agente score + paper account 100k."""
from __future__ import annotations

import tempfile
from pathlib import Path

from nottra_quant.agent_score import score_candidate
from nottra_quant.paper_account import STARTING_CAPITAL, PaperAccount


def test_score_full_data_high_confidence():
    d = {"rsi": 60, "macd": 0.5, "atr": 1.0, "delta": 5, "volume": 100,
         "avg_volume": 80, "stop": 95, "target": 110, "price": 100}
    r = score_candidate(d)
    assert 0 <= r["score"] <= 100
    assert r["confidence"] == "alta"
    assert r["missing_count"] == 0
    assert len(r["numbers"]) >= 3
    assert r["direction"] in ("long", "short", "hold")


def test_score_missing_lowers_confidence():
    d = {"rsi": 60}
    r = score_candidate(d)
    assert r["confidence"] in ("media", "bassa")
    assert r["missing_count"] > 0
    assert "Mancano" in r["reason"]


def test_score_strong_trend_long():
    d = {"rsi": 70, "macd": 1.0, "delta": 10, "volume": 200, "avg_volume": 80,
         "atr": 1, "stop": 95, "target": 110, "price": 100}
    r = score_candidate(d)
    assert r["direction"] == "long"
    assert r["score"] > 60


def test_score_range_hold():
    d = {"rsi": 50, "macd": 0.0, "delta": 0, "volume": 80, "avg_volume": 80,
         "atr": 1, "stop": 99, "target": 101, "price": 100}
    r = score_candidate(d)
    assert r["direction"] == "hold"


def test_paper_account_open_close():
    with tempfile.TemporaryDirectory() as td:
        pa = PaperAccount(Path(td) / "acct.json")
        assert pa.state.cash == STARTING_CAPITAL
        ok = pa.open_position("BTC", 100.0, "2026-01-01T00:00:00", stop_price=95.0, take_price=110.0)
        assert ok is True
        assert len(pa.state.positions) == 1
        t = pa.close_position("BTC", 110.0, "2026-01-02T00:00:00", "target")
        assert t is not None
        assert len(pa.state.positions) == 0
        assert len(pa.state.trades) == 1
        assert pa.state.trades[0].pnl > 0


def test_paper_account_persist_no_duplicate():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "acct.json"
        pa = PaperAccount(p)
        pa.open_position("BTC", 100.0, "2026-01-01T00:00:00", stop_price=95.0)
        # reload
        pa2 = PaperAccount(p)
        assert len(pa2.state.positions) == 1
        assert pa2.state.cash == pa.state.cash


def test_paper_account_pause_stop_restart():
    with tempfile.TemporaryDirectory() as td:
        pa = PaperAccount(Path(td) / "acct.json")
        pa.pause()
        assert pa.open_position("BTC", 100.0, "t") is False
        pa.resume()
        assert pa.open_position("BTC", 100.0, "t", stop_price=95.0) is True
        pa.stop()
        assert pa.open_position("ETH", 100.0, "t2") is False
        pa.restart()
        assert pa.open_position("ETH", 100.0, "t2", stop_price=95.0) is True


def test_paper_account_max_positions():
    with tempfile.TemporaryDirectory() as td:
        pa = PaperAccount(Path(td) / "acct.json")
        pa.state.max_positions = 2
        pa.save()
        pa2 = PaperAccount(Path(td) / "acct.json")
        pa2.open_position("A", 100.0, "t", stop_price=95.0)
        pa2.open_position("B", 100.0, "t", stop_price=95.0)
        assert pa2.open_position("C", 100.0, "t", stop_price=95.0) is False


def test_paper_account_save_public():
    with tempfile.TemporaryDirectory() as td:
        pa = PaperAccount(Path(td) / "acct.json")
        pa.open_position("BTC", 100.0, "t", stop_price=95.0)
        out = Path(td) / "paper_account.json"
        pa.save_public(out, {"BTC": 105.0})
        import json
        d = json.loads(out.read_text(encoding="utf-8"))
        assert d["paper_only"] is True
        assert d["version"] == "paper_account/v1"
        assert d["account"]["equity"] > 0
