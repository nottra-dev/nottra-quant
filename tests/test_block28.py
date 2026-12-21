"""Block 28: dashboard layout, contrast, exchange wizard (fake only).

No real exchange connection in this block: every probe uses a fake
client declared as fake. Real connection is NOT measured.
"""
from __future__ import annotations

import json
import threading
import urllib.request
from pathlib import Path

import pytest

from nottra_quant import dashboard
from nottra_quant.exchange_link import (
    EXCHANGES,
    probe_exchange,
)

ROOT = Path(__file__).resolve().parents[1]
PAGE = dashboard.PAGE


def _rel_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    rgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast(fg: str, bg: str) -> float:
    l1, l2 = _rel_luminance(fg), _rel_luminance(bg)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def test_seven_sections_in_order_with_leads() -> None:
    # Block 63: 8 fixed sections in order; old sections live under Dettagli tecnici.
    order = ['id="oggi"', 'id="grafico-sec"', 'id="segnali-oggi"',
             'id="operazioni-paper"', 'id="strategie-provate"', 'id="avvisi-sec"',
             'id="dettagli-tecnici"', 'id="aiuto-sec"']
    positions = [PAGE.index(i) for i in order]
    assert positions == sorted(positions), order
    for title in ("Stato adesso", "Fonti dati", "Decisioni e posizioni",
                  "Laboratorio strategie", "Avvisi", "Collegamento exchange", "Aiuto"):
        assert title in PAGE
    for kept in ('id="stato-adesso"', 'id="fonti-dati"', 'id="decisioni-evidenza"',
                 'id="laboratorio"', 'id="avvisi-work"', 'id="collegamento-exchange"'):
        assert kept in PAGE, kept
    assert PAGE.count('class="lead"') >= 7
    assert 'class="cards"' in PAGE or 'id="stato-cards"' in PAGE


def test_responsive_css_and_viewport() -> None:
    assert 'name="viewport"' in PAGE
    assert "@media(max-width:500px)" in PAGE  # Block 34 shared CSS (no space)
    assert "minmax(320px" in PAGE or "1fr" in PAGE
    assert "overflow-wrap: anywhere" in PAGE


def test_real_contrast_values() -> None:
    # body text #e6edf3 on #0d1117; muted #c9d1d9 on card #161b22 section bg
    assert _contrast("#e6edf3", "#0d1117") >= 7.0
    assert _contrast("#c9d1d9", "#161b22") >= 4.5
    assert _contrast("#3fb950", "#0d1117") >= 4.5
    assert _contrast("#ff7b72", "#0d1117") >= 4.5


class FakeClient:
    def fetch_balance(self):
        return {"total": {"USDT": 125.5, "BTC": 0.0}}


def test_exchange_list_from_code() -> None:
    assert EXCHANGES == ("Binance", "Coinbase", "Kraken", "Bybit", "OKX",
                         "KuCoin", "Bitstamp", "Gate.io", "Bitget", "MEXC")


def test_wizard_missing_key() -> None:
    r = probe_exchange("Binance", "", "", save=False)
    assert r["ok"] is False
    assert "chiave assente" in r["message"]
    assert r["real_connection"] is False


def test_wizard_wrong_key_simulated() -> None:
    def bad(exchange, key, secret):
        raise RuntimeError("401 invalid api key FAKEKEY")

    r = probe_exchange("Binance", "FAKEKEY", "FAKESECRET",
                       client_factory=bad, save=False)
    assert r["ok"] is False
    assert r["message"] == "chiave sbagliata"
    assert "FAKEKEY" not in json.dumps(r)


def test_wizard_unreachable_simulated() -> None:
    def down(exchange, key, secret):
        raise TimeoutError("timed out FAKESECRET")

    r = probe_exchange("Binance", "FAKEKEY", "FAKESECRET",
                       client_factory=down, save=False)
    assert r["ok"] is False
    assert "non raggiungibile" in r["message"]
    assert "FAKESECRET" not in json.dumps(r)


def test_wizard_success_fake_declared_fake() -> None:
    r = probe_exchange("Kraken", "FAKEKEY", "FAKESECRET",
                       client_factory=lambda e, k, s: FakeClient(), save=False)
    assert r["ok"] is True
    assert r["message"] == "collegato, saldo letto"
    assert r["balance"] == {"USDT": 125.5}
    assert r["real_connection"] is False


def test_wizard_saves_only_to_local_file(tmp_path) -> None:
    target = tmp_path / "live.local.json"
    r = probe_exchange("Binance", "FAKEKEY", "FAKESECRET",
                       keys_path=target,
                       client_factory=lambda e, k, s: FakeClient(), save=True)
    assert r["ok"] is True
    saved = json.loads(target.read_text(encoding="utf-8"))
    assert saved["exchange"]["key"] == "FAKEKEY"
    assert "FAKEKEY" not in json.dumps(r)
    assert "FAKESECRET" not in json.dumps(r)


@pytest.fixture()
def server():
    instance = dashboard.make_server(port=0, token="test-token", start_live_feed=False)
    thread = threading.Thread(target=instance.serve_forever, daemon=True)
    thread.start()
    yield instance
    instance.shutdown()
    instance.server_close()


def test_dashboard_endpoints(server) -> None:
    base = f"http://127.0.0.1:{server.server_address[1]}"
    with urllib.request.urlopen(base + "/api/exchanges", timeout=10) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    assert body["exchanges"][0] == "Binance"
    assert len(body["exchanges"]) == 10
    req = urllib.request.Request(
        base + "/api/exchange-probe",
        data=json.dumps({"exchange": "Binance", "key": "", "secret": ""}).encode(),
        headers={"Content-Type": "application/json", "X-Nottra-Token": "test-token"},
        method="POST",
    )
    with pytest.raises(urllib.error.HTTPError) as err:
        urllib.request.urlopen(req, timeout=10)
    assert err.value.code == 400
    payload = json.loads(err.value.read().decode("utf-8"))
    assert "chiave assente" in payload["message"]
