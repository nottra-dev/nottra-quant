"""Block 42: mandatory feed label, gap, no silent mixing, no exchange = market."""

from __future__ import annotations

import pytest

from nottra_quant.feed_labels import (
    GAP_THRESHOLD_PCT,
    SimulatedBrokerFeed,
    check_no_silent_mix,
    compute_gap,
    connected_exchange,
    feed_label,
    feed_split,
    gap_text,
    market_label,
    price_header,
    run_block42,
)


def test_feed_label_never_empty():
    for raw, kind in [("yahoo", "market"), ("Broker X", "broker"), ("broker simulato", "simulated")]:
        lbl = feed_label(raw, kind=kind)
        assert lbl["feed_label"].strip()
        assert lbl["feed_id"].strip()
    assert feed_label("yahoo", kind="market")["feed_label"] == "prezzo di mercato · Yahoo"
    assert "feed broker" in feed_label("Broker X", kind="broker")["feed_label"]
    assert "simulato" in feed_label("broker simulato", kind="simulated")["feed_label"]


def test_unknown_source_defaults_to_broker_not_market():
    lbl = feed_label("broker-misterioso")
    assert lbl["feed_kind"] == "broker"
    assert "prezzo di mercato" not in lbl["feed_label"]


def test_gap_110_points_over_threshold():
    gap = compute_gap(2750.0, 2640.0, "XAU/USD", broker_source="broker simulato", market_source="mercato simulato")
    assert gap["available"] is True
    assert gap["gap_points"] == pytest.approx(110.0)
    assert gap["gap_pct_of_market"] == pytest.approx(4.1667, abs=0.001)
    assert gap["over_threshold"] is True
    assert gap["comparable"] is False
    assert gap["threshold_pct"] == GAP_THRESHOLD_PCT == 0.2
    txt = gap_text(gap)
    assert "2750" in txt and "2640" in txt and "110" in txt
    assert "oltre la soglia" in txt


def test_gap_inside_threshold_comparable():
    gap = compute_gap(2641.0, 2640.0, "XAU/USD")
    assert gap["over_threshold"] is False
    assert gap["comparable"] is True
    assert "dentro la soglia" in gap["state"]


def test_gap_missing_price_declared_not_invented():
    gap = compute_gap(None, 2640.0, "XAU/USD")
    assert gap["available"] is False
    assert gap["gap_points"] is None
    assert "non misurato" in gap["state"]


def test_price_header_exact_format_market():
    h = price_header("XAU/USD", feed_price=2640.0, feed_source="yahoo", feed_kind="market", quoted_at="2026-12-14T10:00:00+00:00", now=None)
    # now=None uses real now; header must still carry symbol, market label and age words.
    assert h["symbol"] == "XAU/USD"
    assert "prezzo di mercato" in h["feed_label"]
    assert "XAU/USD" in h["header"]


def test_price_header_broker_shows_gap():
    from datetime import UTC, datetime, timedelta

    now = datetime(2026, 12, 14, 10, 0, 4, tzinfo=UTC)
    h = price_header("XAU/USD", feed_price=2750.0, feed_source="broker simulato", feed_kind="simulated", market_price=2640.0, market_source="mercato simulato", quoted_at=now - timedelta(seconds=4), now=now)
    assert h["header"].startswith("XAU/USD · feed simulato:")
    assert "4 s" in h["header"] or "4 sec" in h["header"] or h["feed_age_s"] == 4.0
    assert h["gap"]["gap_points"] == pytest.approx(110.0)


def test_simulated_feed_declared():
    f = SimulatedBrokerFeed()
    t = f.ticker("XAU/USD")
    assert t["available"] is True
    assert t["price"] == 2750.0
    assert t["feed_kind"] == "simulated"
    assert "simulato" in t["feed_label"]
    assert t["age_s"] == 4.0


def test_no_exchange_connected_market(tmp_path):
    conn = connected_exchange(tmp_path / "missing.json")
    assert conn["connected"] is False
    assert "prezzi di mercato" in conn["note"]
    assert market_label("yahoo") == "prezzo di mercato · Yahoo"


def test_feed_split_single_and_mixed():
    rows = [
        {"feed_id": "market:yahoo", "feed_label": "prezzo di mercato · Yahoo", "pnl_abs": 10.0, "is_open": 0},
        {"feed_id": "market:yahoo", "feed_label": "prezzo di mercato · Yahoo", "pnl_abs": -4.0, "is_open": 0},
    ]
    s = feed_split(rows)
    assert s["mixed"] is False
    assert len(s["feeds"]) == 1 and s["feeds"][0]["wins"] == 1 and s["feeds"][0]["losses"] == 1
    assert check_no_silent_mix(rows)["ok"] is True

    mixed_rows = rows + [{"feed_id": "simulated:broker simulato", "feed_label": "feed simulato", "pnl_abs": 5.0, "is_open": 0}]
    s2 = feed_split(mixed_rows)
    assert s2["mixed"] is True
    assert s2["combined"] is not None and s2["combined"]["declared_mixed"] is True
    assert "market:yahoo" in s2["combined"]["composition"]
    assert "simulated:broker simulato" in s2["combined"]["composition"]
    assert check_no_silent_mix(mixed_rows)["ok"] is True
    assert check_no_silent_mix(mixed_rows)["mixed"] is True


def test_old_rows_stay_undeclared():
    s = feed_split([{"pnl_abs": 1.0}])
    assert s["feeds"][0]["feed_id"] == "non dichiarata"


def test_run_block42_declares_no_real_exchange():
    r = run_block42()
    assert r["real_exchange_measured"] is False
    assert "non misurato con exchange reale" in r["real_exchange_note"]
    assert r["gap"]["gap_points"] == pytest.approx(110.0)
    assert r["gap"]["over_threshold"] is True
    assert "110" in r["gap_line"]
    assert r["connected_exchange"]["connected"] is False


def test_paper_trade_stores_feed(tmp_path):
    from nottra_quant.paper import PaperBroker

    b = PaperBroker(tmp_path / "s.json")
    pos = b.open(2640.0, "2026-01-01T00:00:00+00:00", "XAU/USD", feed_id="simulated:broker simulato", feed_label="feed simulato: broker simulato")
    assert pos is not None and pos.feed_id == "simulated:broker simulato"
    trade = b.close(2700.0, "2026-01-02T00:00:00+00:00", "test")
    assert trade is not None
    assert trade.feed_id == "simulated:broker simulato"
    assert trade.entry_feed_id == "simulated:broker simulato"
    assert trade.feed_label == "feed simulato: broker simulato"


def test_chart_payload_has_feed_label(tmp_path, monkeypatch):
    import pandas as pd

    from nottra_quant import chart as chart_mod

    dates = pd.date_range("2026-01-01", periods=250, freq="h", tz="UTC")
    close = [100.0 + i * 0.01 for i in range(len(dates))]
    frame = pd.DataFrame({"date": dates, "open": close, "high": [c + 0.5 for c in close], "low": [c - 0.5 for c in close], "close": close, "volume": [10.0] * len(close)})
    monkeypatch.setattr(chart_mod, "load_chart_frame", lambda s, tf, now=None: (frame, "yahoo"))
    p = chart_mod.chart_payload("BTC/USD", "1h")
    assert p["available"] is True
    assert p["feed_label"].strip() and p["feed_id"].strip()
    assert p["feed_kind"] == "market"
    assert "prezzo di        mercato" not in p["feed_label"]
    assert "prezzo di mercato" in p["feed_label"]
    assert "header" in p and "BTC/USD" in p["header"]


def test_site_limiti_has_feed_section():
    from nottra_quant.site_generator import render_limiti

    html = render_limiti()
    assert "Perché il feed conta" in html
    assert "110 punti" in html
    assert "valido su quel conto e non sul mercato" in html
    assert "prezzo di mercato" in html
    assert "0,2%" in html or "0.2%" in html or "0,2" in html


def test_web_unavailable_has_feed_label():
    from nottra_quant.web_export import _declared_unavailable

    u = _declared_unavailable("XAU/USD", "1h", "test")
    assert u["feed_label"].strip()
    assert u["feed_kind"] == "market"
    assert u["gap"]["available"] is False
