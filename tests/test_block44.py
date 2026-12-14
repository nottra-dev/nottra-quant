"""Block 44: the chart. Six periods, declared feed and time zone, paper trades.

The pure drawing math is tested in Node (tests/chart_core.test.mjs): pixel
conversion, crosshair, time zones, null values, extreme zoom. Here the
Python side is checked: data limits, unavailable periods, open paper
position with the euro at risk, and the page controls.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import pytest

from nottra_quant import web_export

ROOT = Path(__file__).parents[1]
NODE = shutil.which("node")


def test_six_timeframes_are_declared():
    assert web_export.WEB_TIMEFRAMES == ("1m", "5m", "15m", "1h", "4h", "1d")
    script = (ROOT / "nottra_quant" / "chart_web.js").read_text(encoding="utf-8")
    for tf in ("1m", "5m", "15m", "1h", "4h", "1d"):
        assert '"' + tf + '"' in script


def test_limits_keep_5000_candles_for_btc_1m():
    assert web_export._limit_for("BTC/USD", "1m", 1200) == 5000
    assert web_export._limit_for("TLT", "1m", 1200) <= 400


def _frame(rows: int, step_minutes: int = 1) -> pd.DataFrame:
    dates = pd.date_range("2026-12-01", periods=rows, freq=f"{step_minutes}min", tz="UTC")
    close = [100.0 + i * 0.01 for i in range(rows)]
    return pd.DataFrame({"date": dates, "open": close, "high": [c + 0.2 for c in close],
                         "low": [c - 0.2 for c in close], "close": close,
                         "volume": [5.0] * rows})


def test_crypto_frames_aggregate_upward_only(monkeypatch):
    from nottra_quant import chart as chart_mod

    def fake_ohlc(pair, timeframe, start, end, session=None, pause=0.0):
        return {"1m": _frame(60), "15m": _frame(20, 15),
                "1h": _frame(24, 60), "1d": _frame(10, 1440)}[timeframe]

    monkeypatch.setattr("nottra_quant.data.coinbase_ohlc", fake_ohlc)
    frames = web_export._crypto_frames("BTC/USD", web_export.WEB_TIMEFRAMES,
                                       datetime(2026, 12, 14, tzinfo=UTC))
    assert set(frames) == set(web_export.WEB_TIMEFRAMES)
    assert len(frames["1m"][0]) == 60
    assert len(frames["5m"][0]) == 12  # real rows, aggregated
    assert len(frames["4h"][0]) == len(chart_mod._resample(frames["1h"][0], "4h"))
    assert "aggregati" in frames["5m"][1]


def test_yahoo_frames_declare_failures_and_aggregate_4h(monkeypatch):
    from nottra_quant import chart as chart_mod

    def fake_yahoo(symbol, tf):
        if tf == "15m":
            raise RuntimeError("rate limit")
        return _frame(24, 60 if tf == "1h" else (1 if tf == "1m" else 5)), "yahoo"

    monkeypatch.setattr(chart_mod, "_yahoo_candles", fake_yahoo)
    frames = web_export._yahoo_frames("TLT", web_export.WEB_TIMEFRAMES)
    assert isinstance(frames["15m"], str) and "non disponibile" in frames["15m"]
    assert isinstance(frames["5m"], str) or frames["5m"][0] is not None
    assert frames["4h"][0] is not None and len(frames["4h"][0]) > 0


def test_collect_symbol_builds_six_periods_offline(monkeypatch):
    def fake_ohlc(pair, timeframe, start, end, session=None, pause=0.0):
        return _frame(300 if timeframe == "1m" else 120,
                      1 if timeframe == "1m" else 15 if timeframe == "15m" else 60 if timeframe == "1h" else 1440)

    monkeypatch.setattr("nottra_quant.data.coinbase_ohlc", fake_ohlc)
    out = web_export._collect_symbol("BTC/USD", web_export.WEB_TIMEFRAMES,
                                     datetime(2026, 12, 14, tzinfo=UTC),
                                     limit=400, levels={})
    assert set(out) == set(web_export.WEB_TIMEFRAMES)
    for tf in ("1m", "5m", "15m", "1h", "4h", "1d"):
        assert out[tf]["available"] is True
        assert out[tf]["candles"]
    assert out["1m"]["series_note"]


def test_collect_symbol_declares_unavailable_timeframe(monkeypatch):
    def fake_ohlc(pair, timeframe, start, end, session=None, pause=0.0):
        if timeframe == "15m":
            return pd.DataFrame()
        return _frame(24, 60)

    monkeypatch.setattr("nottra_quant.data.coinbase_ohlc", fake_ohlc)
    out = web_export._collect_symbol("BTC/USD", ("15m",),
                                     datetime(2026, 12, 14, tzinfo=UTC),
                                     limit=100, levels={})
    assert out["15m"]["available"] is False
    assert "nessuna candela reale" in out["15m"]["reason"]


def test_unavailable_timeframe_is_declared_not_empty():
    payload = web_export._declared_unavailable("XAU/USD", "4h", "Yahoo non disponibile ora")
    assert payload["available"] is False
    assert payload["candles"] == []
    assert "Yahoo non disponibile ora" in payload["reason"]
    assert payload["feed_label"].strip()
    assert payload["feed_kind"] == "market"


def test_open_paper_position_carries_stop_target_and_euro_risk(tmp_path, monkeypatch):
    state = {
        "cash": 8000.0,
        "position": {
            "pair": "TLT", "entry_ts": "2026-12-13T12:09:46+00:00",
            "entry_price": 81.82088877868652, "amount": 24.419,
            "stake": 2000.0, "entry_fee": 2.0,
            "stop_price": 77.72984433975219, "take_price": 90.00297765655519,
        },
        "trades": [],
    }
    path = tmp_path / "agent_state.json"
    path.write_text(json.dumps(state), encoding="utf-8")
    monkeypatch.setattr("nottra_quant.agent.AGENT_STATE", path)

    rows = web_export._open_positions_payload()
    assert len(rows) == 1
    pos = rows[0]
    assert pos["symbol"] == "TLT"
    assert pos["stop"] == pytest.approx(77.72984433975219)
    assert pos["target"] == pytest.approx(90.00297765655519)
    assert pos["euro_risk"] == pytest.approx(2000 * (81.82088877868652 - 77.72984433975219) / 81.82088877868652, abs=0.01)
    assert pos["euro_reward"] > 0
    assert "nessun ordine reale" in pos["source"]


def test_no_open_position_is_an_empty_list(tmp_path, monkeypatch):
    path = tmp_path / "agent_state.json"
    path.write_text(json.dumps({"cash": 10000.0, "position": None}), encoding="utf-8")
    monkeypatch.setattr("nottra_quant.agent.AGENT_STATE", path)
    assert web_export._open_positions_payload() == []


def test_missing_open_position_file_is_declared(tmp_path, monkeypatch):
    monkeypatch.setattr("nottra_quant.agent.AGENT_STATE", tmp_path / "missing.json")
    assert web_export._open_positions_payload() == []


def test_chart_page_has_timezone_indicators_and_mobile_css():
    from nottra_quant.site_generator import render_grafico

    html = render_grafico(None)
    for token in ('id="web-tz"', 'id="web-sma20"', 'id="web-sma50" checked',
                  'id="web-sma200"', 'id="web-rsi"', 'id="web-reset"',
                  'id="web-chart"', 'id="web-chart-tip"',
                  "max-width:420px", "touch-action:none", "Europe/Rome"):
        assert token in html
    assert "cdn." not in html
    assert "jsdelivr" not in html


def test_page_states_the_timezone_in_clear_words():
    from nottra_quant.site_generator import render_grafico

    html = render_grafico(None)
    assert "Fuso orario" in html
    assert "UTC" in html
    assert "New York" in html
    assert "Roma" in html


def test_core_js_is_inlined_with_the_page():
    from nottra_quant.site_generator import CHART_CORE_JS, CHART_WEB_SCRIPT, render_grafico

    html = render_grafico(None)
    assert "NottraChartCore" in CHART_CORE_JS
    assert "chart-core" not in html  # no external file request
    assert "priceBounds" in html
    assert "NOTTRA_CHART" in CHART_WEB_SCRIPT


@pytest.mark.skipif(NODE is None, reason="node non installato: test del nucleo grafico saltato")
def test_chart_core_node_suite_passes():
    result = subprocess.run(
        [NODE, str(ROOT / "tests" / "chart_core.test.mjs")],
        cwd=str(ROOT), capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert "0 failed" in result.stdout
    assert "41 passed" in result.stdout
