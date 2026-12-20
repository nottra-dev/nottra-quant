"""Block 56: grafico intraday (intraday_chart) con casi brutti."""
from __future__ import annotations

import pytest

from nottra_quant.intraday_chart import ChartError, chart_data, measure_draw, render_html


def make_payload(symbol="BTC", timeframe="1h", n=5, gen="2026-12-20T10:00:00+01:00"):
    candles = [
        {"t": f"2026-12-20T09:0{i}:00+00:00", "o": 100.0 + i, "h": 101.0 + i, "l": 99.0 + i, "c": 100.5 + i}
        for i in range(n)
    ]
    payload = {
        "generated_at": gen,
        "source": "Kraken pubblico",
        "symbols": {
            symbol: {
                "source": "Kraken pubblico",
                "status": "in uso",
                "reason": "",
                "timeframes": {
                    timeframe: {
                        "source": "Kraken pubblico",
                        "status": "in uso",
                        "reason": "",
                        "candles": candles,
                        "count": n,
                    }
                },
            }
        },
    }
    return payload


def test_chart_data_unknown_symbol():
    payload = make_payload()
    with pytest.raises(ChartError, match="Simbolo sconosciuto"):
        chart_data(payload, "XXX", "1h")


def test_chart_data_missing_timeframe():
    payload = make_payload()
    with pytest.raises(ChartError, match="Timeframe non disponibile"):
        chart_data(payload, "BTC", "5m")


def test_chart_data_adds_rome_time():
    payload = make_payload(n=3)
    data = chart_data(payload, "BTC", "1h")
    assert data["count"] == 3
    assert "tr" in data["candles"][0]
    assert data["candles"][0]["tr"].endswith("+01:00")


def test_render_html_ok():
    payload = make_payload(n=3)
    html = render_html(payload, "BTC", "1h", None, "it")
    assert "Simbolo: BTC" in html
    assert "Timeframe: 1h" in html
    assert "Fonte: Kraken pubblico (in uso)" in html
    assert "Passa il mouse sul grafico." in html
    assert "const DATA = " in html
    assert "no_candles" in html


def test_render_html_stale_warns():
    payload = make_payload(gen="2020-01-01T00:00:00+01:00")
    html = render_html(payload, "BTC", "1h", None, "it")
    assert "vecchio" in html
    assert 'id="warn"' in html


def test_render_html_signal_lines():
    payload = make_payload(n=5)
    signal = {"entry": 100.5, "stop": 95.0, "tp1": 110.0, "tp2": 120.0}
    html = render_html(payload, "BTC", "1h", signal, "it")
    assert "Ingresso" in html
    assert "Stop" in html
    assert "TP1" in html
    assert "TP2" in html
    assert "100.5" in html


def test_render_html_no_signal_message():
    payload = make_payload(n=2)
    html = render_html(payload, "BTC", "1h", None, "it")
    assert "Segnale non selezionato" in html


def test_render_html_unknown_symbol_message():
    payload = make_payload()
    with pytest.raises(ChartError, match="Simbolo sconosciuto"):
        render_html(payload, "XXX", "1h", None, "it")


def test_measure_draw():
    res = measure_draw(50)
    assert res["measured"] is True
    assert res["points"] == 50
    assert res["ms"] >= 0


def test_chart_data_too_many_candles():
    payload = make_payload(n=501)
    with pytest.raises(ChartError, match="max 500"):
        chart_data(payload, "BTC", "1h")


def test_chart_html_label_layout_fixed():
    payload = make_payload(n=10)
    html = render_html(payload, "BTC", "1h", None, "it")
    assert "LEFT - 4" in html
    assert "ctx.textAlign = 'right';" in html
    assert "Math.ceil(cs.length / 5)" in html
    assert "fillText(p.toFixed(2), 4, y + 4)" not in html
