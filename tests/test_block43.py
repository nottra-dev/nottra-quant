"""Block 43: public feeds parsed offline, timeout, HTTP error, market fallback.

No test here touches the network: the six saved fixtures are real answers
captured once on this PC; the timeout and HTTP-error sessions are fakes.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from nottra_quant import feed_binance, feed_coinbase, feed_kraken
from nottra_quant import feeds as feeds_mod

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 14, 17, 0, 0, tzinfo=UTC)


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_binance_fixtures_parse_real_bodies():
    btc = feed_binance.parse_binance(_load("binance_btcusdt.json"), "BTC/USD")
    xrp = feed_binance.parse_binance(_load("binance_xrpusdt.json"), "XRP/USD")
    assert btc > 1000
    assert xrp > 0
    assert feed_binance.venue_symbol("BTC/USD") == "BTCUSDT"


def test_coinbase_fixtures_parse_real_bodies():
    btc = feed_coinbase.parse_coinbase(_load("coinbase_btc-usd_ticker.json"), "BTC/USD")
    xrp = feed_coinbase.parse_coinbase(_load("coinbase_xrp-usd_ticker.json"), "XRP/USD")
    assert btc > 1000
    assert xrp > 0
    assert feed_coinbase.venue_symbol("BTC/USD") == "BTC-USD"


def test_kraken_fixtures_parse_real_bodies():
    btc = feed_kraken.parse_kraken(_load("kraken_xbtusd.json"), "BTC/USD")
    xrp = feed_kraken.parse_kraken(_load("kraken_xrpusd.json"), "XRP/USD")
    assert btc > 1000
    assert xrp > 0
    assert feed_kraken.venue_symbol("BTC/USD") == "XBTUSD"


@pytest.mark.parametrize("parse", [feed_binance.parse_binance,
                                   feed_coinbase.parse_coinbase,
                                   feed_kraken.parse_kraken])
def test_parse_rejects_body_without_price(parse):
    with pytest.raises(ValueError):
        parse({"nope": 1}, "BTC/USD")


class _Resp:
    def __init__(self, status: int, body: dict | None = None) -> None:
        self.status_code = status
        self._body = body or {}

    def json(self) -> dict:
        return self._body


class _FakeHttp:
    def __init__(self, *, status: int | None = None, exc: Exception | None = None) -> None:
        self.status = status
        self.exc = exc
        self.calls = 0

    def get(self, *args, **kwargs):
        self.calls += 1
        if self.exc is not None:
            raise self.exc
        return _Resp(int(self.status or 200))


class _Feed:
    def __init__(self, name: str, price: float | None, *, status: int = 200) -> None:
        self.NAME = name
        self.price = price
        self.status = status

    def fetch_price(self, symbol: str, *, session=None, timeout=10.0, now=None):
        moment = now or NOW
        ok = self.price is not None
        return {
            "exchange": self.NAME, "symbol": symbol, "price": self.price,
            "available": ok, "feed_id": f"public:{self.NAME.lower()}",
            "feed_kind": "broker",
            "feed_label": f"feed exchange pubblico {self.NAME}",
            "source": self.NAME, "quoted_at": moment.isoformat() if ok else None,
            "age_s": 0.0 if ok else None, "response_ms": 12,
            "http_status": self.status,
            "reason": "" if ok else f"HTTP {self.status}",
            "read_at": moment.isoformat(),
        }


@pytest.mark.parametrize("mod", [feed_binance, feed_coinbase, feed_kraken])
def test_timeout_one_retry_then_declared_failure(mod):
    http = _FakeHttp(exc=TimeoutError("finto timeout"))
    result = mod.fetch_price("BTC/USD", session=http, now=NOW)
    assert result["available"] is False
    assert result["price"] is None
    assert "timeout" in result["reason"]
    assert http.calls == mod.MAX_ATTEMPTS == 2
    assert result["read_at"] == NOW.isoformat()


@pytest.mark.parametrize("mod", [feed_binance, feed_coinbase, feed_kraken])
def test_http_error_keeps_real_code(mod):
    http = _FakeHttp(status=429)
    result = mod.fetch_price("BTC/USD", session=http, now=NOW)
    assert result["available"] is False
    assert result["http_status"] == 429
    assert "HTTP 429" in result["reason"]
    assert http.calls == mod.MAX_ATTEMPTS == 2


@pytest.mark.parametrize("mod", [feed_binance, feed_coinbase, feed_kraken])
def test_http_500_keeps_real_code(mod):
    result = mod.fetch_price("XRP/USD", session=_FakeHttp(status=500), now=NOW)
    assert result["available"] is False
    assert result["http_status"] == 500


def test_run_feeds_measures_gap_and_time_per_row():
    fake_market = {
        "price": 100.0, "source": "CoinGecko", "source_raw": "coingecko",
        "at": "2026-12-14T16:59:00+00:00", "available": True,
    }
    result = feeds_mod.run_feeds(
        ("BTC/USD", "XRP/USD"), now=NOW,
        connectors_list=[_Feed("Binance", 101.0), _Feed("Coinbase", None, status=500)],
        market_fn=lambda sym: dict(fake_market),
    )
    assert result["real_exchange_measured"] is True
    assert len(result["rows"]) == 4
    first = result["rows"][0]
    assert first["available"] is True
    assert first["gap"]["gap_points"] == pytest.approx(1.0)
    assert first["gap"]["gap_pct_of_market"] == pytest.approx(1.0)
    assert first["read_at"] == NOW.isoformat()
    assert result["chosen"]["BTC/USD"]["exchange"] == "Binance"
    text = feeds_mod.feeds_table_text(result)
    for token in ("Binance", "Coinbase", "BTC/USD", "XRP/USD", "sì", "no",
                  "+1.000000 pt", "100 (CoinGecko)", NOW.isoformat()):
        assert token in text


def test_all_feeds_down_falls_back_to_market_with_reason(monkeypatch):
    down = [_Feed("Binance", None, status=500), _Feed("Coinbase", None, status=429)]
    report = {"available": False, "rows": [], "exchanges": []}
    quote = feeds_mod.chosen_public_quote(
        "BTC/USD", now=NOW, report=report, connectors_list=down, allow_live=True,
    )
    assert quote["available"] is False
    assert "HTTP 500" in quote["reason"]
    assert len(quote["attempts"]) == 2
    monkeypatch.setattr(feeds_mod, "chosen_public_quote", lambda *a, **k: quote)
    market_info = {"feed_id": "market:yahoo", "feed_kind": "market",
                   "feed_label": "prezzo di mercato · Yahoo",
                   "feed_price": 100.0, "header": "BTC/USD · prezzo di mercato · Yahoo"}
    info = feeds_mod.apply_public_feed(market_info, "BTC/USD", last_close=100.0,
                                       source_raw="yahoo", now=NOW)
    assert info["feed_kind"] == "market"
    assert info["public_feed"]["available"] is False
    assert info["public_feed"]["fell_back_to"] == "prezzo di mercato"
    assert "HTTP 500" in info["public_feed"]["reason"]


def test_quote_from_report_uses_only_fresh_rows():
    def report(read_at: str) -> dict:
        return {
            "available": True, "generated_at": read_at, "exchange_order": ["Binance"],
            "rows": [{"symbol": "BTC/USD", "exchange": "Binance", "price": 101.0,
                      "available": True, "read_at": read_at,
                      "feed_id": "public:binance",
                      "feed_label": "feed exchange pubblico Binance"}],
        }

    fresh = feeds_mod.quote_from_report(
        "BTC/USD", now=NOW, report=report((NOW - timedelta(minutes=5)).isoformat()))
    assert fresh is not None and fresh["price"] == 101.0
    stale = feeds_mod.quote_from_report(
        "BTC/USD", now=NOW, report=report((NOW - timedelta(hours=30)).isoformat()))
    assert stale is None
    assert feeds_mod.quote_from_report(
        "XRP/USD", now=NOW, report=report(NOW.isoformat())) is None


def test_chart_uses_public_exchange_price_when_available(monkeypatch):
    import pandas as pd

    from nottra_quant import chart as chart_mod

    dates = pd.date_range("2026-12-01", periods=250, freq="h", tz="UTC")
    close = [100.0 + i * 0.01 for i in range(len(dates))]
    frame = pd.DataFrame({"date": dates, "open": close,
                          "high": [c + 0.5 for c in close],
                          "low": [c - 0.5 for c in close],
                          "close": close, "volume": [10.0] * len(close)})
    monkeypatch.setattr(chart_mod, "load_chart_frame",
                        lambda s, tf, now=None: (frame, "yahoo"))
    quote = {"available": True, "price": 105.0, "exchange": "Binance",
             "symbol": "BTC/USD", "feed_id": "public:binance", "feed_kind": "broker",
             "feed_label": "feed exchange pubblico Binance",
             "read_at": NOW.isoformat(), "quoted_at": NOW.isoformat(),
             "age_hours": 0.0, "gap": None, "source": "live", "attempts": []}
    monkeypatch.setattr(feeds_mod, "chosen_public_quote", lambda *a, **k: quote)
    payload = chart_mod.chart_payload("BTC/USD", "1h", now=NOW)
    assert payload["available"] is True
    assert payload["feed_kind"] == "broker"
    assert payload["feed_price"] == pytest.approx(105.0)
    assert "exchange pubblico" in payload["feed_label"]
    assert "exchange pubblico senza chiavi" in payload["header"]
    assert payload["gap"]["gap_points"] is not None
    assert payload["public_feed"]["available"] is True


def test_limiti_shows_real_table_not_unmeasured_line(monkeypatch):
    from nottra_quant.site_generator import render_limiti

    report = {
        "available": True, "generated_at": NOW.isoformat(),
        "threshold_pct": 0.2, "exchange_order": ["Binance", "Coinbase", "Kraken"],
        "exchanges": [
            {"exchange": "Binance", "reachable": True, "response_ms": 693, "http_status": 200},
            {"exchange": "Coinbase", "reachable": True, "response_ms": 410, "http_status": 200},
            {"exchange": "Kraken", "reachable": True, "response_ms": 473, "http_status": 200},
        ],
        "rows": [{
            "exchange": "Binance", "symbol": "BTC/USD", "available": True,
            "response_ms": 693, "price": 46847.47, "market_price": 46800.02,
            "market_source": "CoinGecko", "read_at": NOW.isoformat(),
            "gap": {"available": True, "gap_points": 47.45,
                    "gap_pct_of_market": 0.1014},
        }],
        "chosen_note": "BTC/USD da Binance a 46847.47",
    }
    monkeypatch.setattr(feeds_mod, "load_report", lambda *a, **k: report)
    html = render_limiti()
    assert "Binance" in html
    assert "46847.47" in html
    assert NOW.isoformat() in html
    assert "693 ms" in html
    assert "Non misurato con exchange reale" not in html
    assert "110 punti" in html


def test_public_feed_is_disabled_under_pytest():
    assert feeds_mod.public_feed_enabled() is False
    quote = feeds_mod.chosen_public_quote("BTC/USD", now=NOW, allow_live=False)
    assert quote["available"] is False
    assert "pytest" in quote["reason"]
