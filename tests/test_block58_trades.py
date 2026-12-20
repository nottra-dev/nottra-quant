"""Block 58 - test per i trade reali (nottra_quant/trades.py)."""
from __future__ import annotations

import urllib.error

from nottra_quant import trades


def test_parse_trade_row_known():
    row = ["46884.00000", "0.00006000", 1797796381.2950945, "s", "l", "", 122658737]
    t = trades.parse_trade_row(row)
    assert t is not None
    assert t["price"] == 46884.0
    assert t["volume"] == 0.00006
    assert t["side"] == "sell"
    assert t["order_type"] == "limit"
    assert t["trade_id"] == 122658737
    assert t["time_utc"].startswith("2026-")


def test_parse_trade_row_buy_market():
    row = ["100.0", "2.0", 1700000000.0, "b", "m", "", 1]
    t = trades.parse_trade_row(row)
    assert t is not None
    assert t["side"] == "buy"
    assert t["order_type"] == "market"


def test_parse_trade_row_malformed():
    assert trades.parse_trade_row([]) is None
    assert trades.parse_trade_row(["x", "y", "z", "b"]) is None
    assert trades.parse_trade_row(["100", "2", "1700000000", "b", "m", "", 1]) is not None
    # volume zero
    assert trades.parse_trade_row(["100", "0", "1700000000", "b", "m", "", 2]) is None


def test_fetch_trades_page_source_down(monkeypatch):
    def boom(*a, **k):
        raise urllib.error.URLError("down")
    monkeypatch.setattr(urllib.request, "urlopen", boom)
    trades_list, nxt, err = trades.fetch_trades_page("XBTUSD")
    assert trades_list == []
    assert nxt is None
    assert err is not None
    assert "fonte non raggiungibile" in err


def test_fetch_trades_paginates(monkeypatch):
    page1 = [[str(100 + i), "1.0", 1700000000.0 + i, "b", "m", "", i] for i in range(3)]
    page2 = [[str(200 + i), "1.0", 1700000010.0 + i, "s", "l", "", 100 + i] for i in range(2)]

    calls = {"n": 0}

    def fake(pair, since=None):
        calls["n"] += 1
        if calls["n"] == 1:
            return [trades.parse_trade_row(r) for r in page1], "cursor1", None
        if calls["n"] == 2:
            return [trades.parse_trade_row(r) for r in page2], "cursor2", None
        return [], "cursor2", None

    monkeypatch.setattr(trades, "fetch_trades_page", fake)
    out, meta = trades.fetch_trades("XBTUSD", max_trades=10, max_pages=5)
    assert len(out) == 5
    assert meta["count"] == 5
    assert meta["error"] is None
    assert meta["pages"] == 3
    assert meta["coverage_from"] is not None
    assert meta["coverage_to"] is not None


def test_fetch_trades_stops_on_empty(monkeypatch):
    def fake(pair, since=None):
        return [], "c", None

    monkeypatch.setattr(trades, "fetch_trades_page", fake)
    out, meta = trades.fetch_trades("XBTUSD", max_trades=10, max_pages=5)
    assert out == []
    assert meta["count"] == 0
    assert meta["pages"] == 1


def test_fetch_trades_source_error(monkeypatch):
    def fake(pair, since=None):
        return [], None, "fonte non raggiungibile (URLError)"

    monkeypatch.setattr(trades, "fetch_trades_page", fake)
    out, meta = trades.fetch_trades("XBTUSD", max_trades=10, max_pages=5)
    assert out == []
    assert meta["error"] is not None
    assert "fonte non raggiungibile" in meta["error"]
