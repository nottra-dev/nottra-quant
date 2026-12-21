"""Blocco 63: dashboard semplice e ordinata (8 sezioni)."""
from __future__ import annotations

import re
import threading
import urllib.request

import nottra_quant.dashboard as dashboard


def _visible_headings(page: str) -> list[str]:
    out = []
    for tag in ("h2", "h3", "summary"):
        for m in re.finditer(rf"<{tag}[^>]*>(.*?)</{tag}>", page, flags=re.S | re.I):
            txt = re.sub(r"<[^>]+>", "", m.group(1)).strip()
            out.append(txt)
    return out


def test_page_loads_and_has_no_traceback():
    page = dashboard.PAGE
    assert "<!doctype html>" in page.lower()
    assert "Traceback (most recent call last)" not in page
    assert "Questo è un simulatore. Nessun soldo vero." in page
    assert "Solo paper trading. Nessun consiglio finanziario." in page


def test_eight_sections_in_order():
    page = dashboard.PAGE
    order = ['id="oggi"', 'id="grafico-sec"', 'id="segnali-oggi"',
             'id="operazioni-paper"', 'id="strategie-provate"', 'id="avvisi-sec"',
             'id="dettagli-tecnici"', 'id="aiuto-sec"']
    pos = [page.index(i) for i in order]
    assert pos == sorted(pos)


def test_no_visible_title_contains_block():
    page = dashboard.PAGE
    for heading in _visible_headings(page):
        assert "Block" not in heading, heading


def test_core_sections_closed_by_default():
    page = dashboard.PAGE
    for sid in ('id="grafico-sec"', 'id="segnali-oggi"', 'id="operazioni-paper"',
                'id="strategie-provate"', 'id="avvisi-sec"', 'id="dettagli-tecnici"',
                'id="aiuto-sec"'):
        tag = page[page.index(sid):page.index(sid) + 60]
        assert "<details" in page[max(0, page.index(sid) - 60):page.index(sid)]
        assert " open" not in tag


def test_oggi_has_four_cards_and_two_buttons():
    page = dashboard.PAGE
    for needle in ("Prezzo BTC adesso", "Patrimonio paper", "Ultima decisione", "Stato",
                   ">Avvia</button>", ">Ferma</button>",
                   "paper/dashboard_token.txt", "Salva token"):
        assert needle in page, needle


def test_guides_and_video_placeholder():
    page = dashboard.PAGE
    assert "Guida in 3 passi" in page
    assert "prefers-reduced-motion" in page
    assert "poster=" in page
    assert "<video" in page


def test_paper_ops_function_returns_structure():
    payload = dashboard.paper_ops()
    assert "available" in payload
    assert "summary" in payload
    for key in ("gains", "losses", "total", "count"):
        assert key in payload["summary"]


def test_server_serves_page_with_paper_ops():
    server = dashboard.make_server(port=0, token="t63", start_live_feed=False)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with urllib.request.urlopen(base + "/", timeout=10) as r:
            assert r.status == 200
            body = r.read().decode("utf-8")
            assert 'id="oggi"' in body
        with urllib.request.urlopen(base + "/api/paper-ops", timeout=10) as r:
            assert r.status == 200
    finally:
        server.shutdown()
        server.server_close()
