"""Blocco 65: favicon vera, meta description IT/EN, dashboard mobile leggera."""
from __future__ import annotations

import re
import threading
import urllib.request
from pathlib import Path

import nottra_quant.dashboard as dashboard
from nottra_quant import site_en, site_generator

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
PAGES = [
    "index", "grafico", "risultati", "perche", "trasparenza", "come-funziona",
    "limiti", "qualita", "confronto", "robustezza", "verifiche",
]


def test_favicon_files_are_real():
    ico = (SITE / "favicon.ico").read_bytes()
    assert ico[:4] == b"\x00\x00\x01\x00"
    assert len(ico) > 500
    svg = (SITE / "favicon.svg").read_text(encoding="utf-8")
    assert svg.startswith("<svg") and 'viewBox="0 0 64 64"' in svg
    assert (SITE / "apple-touch-icon.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_each_site_page_has_description_and_favicon_links():
    seen_it: dict[str, str] = {}
    seen_en: dict[str, str] = {}
    for name in PAGES:
        for folder, seen in ((SITE, seen_it), (SITE / "en", seen_en)):
            html = (folder / f"{name}.html").read_text(encoding="utf-8")
            m = re.search(r'<meta name="description" content="([^"]+)">', html)
            assert m, name
            desc = m.group(1).strip()
            assert len(desc) >= 60, (name, desc)
            assert desc not in seen.values(), (name, "duplicate description")
            seen[name] = desc
            assert html.count('name="description"') == 1, name
            assert 'rel="icon" href="/favicon.ico"' in html, name
            assert 'rel="icon" href="/favicon.svg"' in html, name
    for name in PAGES:
        assert seen_it[name] != seen_en[name], name


def test_generators_emit_description_and_favicon():
    it = site_generator.render_limiti()
    en = site_en.render_en_limiti()
    for html in (it, en):
        assert html.count('name="description"') == 1
        assert 'rel="icon" href="/favicon.ico"' in html
        assert 'rel="icon" href="/favicon.svg"' in html
    assert "Limiti di nottra-quant" in it
    assert "Limits of nottra-quant" in en


def test_dashboard_page_is_light_at_start_and_keeps_features():
    page = dashboard.PAGE
    assert page.count('name="description"') == 1
    assert 'rel="icon" href="/favicon.ico"' in page
    assert 'rel="icon" href="/favicon.svg"' in page
    assert '<script type="text/plain" id="b65-legacy-src">' in page
    scripts = re.findall(r"<script([^>]*)>(.*?)</script>", page, flags=re.S)
    assert len(scripts) == 2
    active = [len(body) for attr, body in scripts if "text/plain" not in attr]
    inactive = [len(body) for attr, body in scripts if "text/plain" in attr]
    assert len(active) == 1 and len(inactive) == 1
    assert active[0] < 40_000, active[0]  # parsed inline JS is much smaller
    assert inactive[0] > 100_000
    assert "__b65LoadLegacy" in page
    # only the 8 top-level v63 sections trigger the legacy script, not nested open details
    assert 't.tagName === "DETAILS" && t.classList.contains("v63-sec") && t.open' in page
    assert 'v63WhenOpen("segnali-oggi"' in page
    assert 'v63WhenOpen("operazioni-paper"' in page
    for needle in (
        'id="oggi"', 'id="grafico-sec"', 'id="segnali-oggi"', 'id="operazioni-paper"',
        'id="strategie-provate"', 'id="avvisi-sec"', 'id="dettagli-tecnici"',
        'id="aiuto-sec"', 'id="v63-coin"', 'moneta-mobile.webm',
        'poster="/assets/3d/poster.webp"', "prefers-reduced-motion: reduce",
    ):
        assert needle in page, needle


def test_dashboard_server_serves_favicon():
    server = dashboard.make_server(port=0, token="t65", start_live_feed=False)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with urllib.request.urlopen(base + "/favicon.ico", timeout=10) as r:
            assert r.status == 200
            assert r.read()[:4] == b"\x00\x00\x01\x00"
        with urllib.request.urlopen(base + "/favicon.svg", timeout=10) as r:
            assert r.status == 200
            assert "<svg" in r.read().decode("utf-8")
        with urllib.request.urlopen(base + "/robots.txt", timeout=10) as r:
            assert r.status == 200
            assert "Allow: /" in r.read().decode("utf-8")
        with urllib.request.urlopen(base + "/", timeout=10) as r:
            body = r.read().decode("utf-8")
            assert 'name="description"' in body
            assert 'id="b65-legacy-src"' in body
    finally:
        server.shutdown()
        server.server_close()
