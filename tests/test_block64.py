"""Block 64: design polish and light scroll reveal (no external library)."""
from __future__ import annotations

from pathlib import Path

import nottra_quant.dashboard as dashboard
from nottra_quant import design_css, site_en, site_generator

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
PAGES = [
    "index", "grafico", "risultati", "perche", "trasparenza", "come-funziona",
    "limiti", "qualita", "confronto", "robustezza", "verifiche",
]


def test_reveal_css_only_opacity_and_transform_and_reduced_motion():
    css = design_css.BLOCK64_REVEAL_CSS
    assert "@media(prefers-reduced-motion:reduce)" in css
    assert "opacity:1!important" in css
    assert "transform:none!important" in css
    assert "transition:none!important" in css
    assert "translate3d(0,14px,0)" in css
    for bad in ("width:", "height:", "top:", "left:", "margin:", "padding:",
                "background:", "animation:", "linear-gradient", "http"):
        assert bad not in css, bad


def test_reveal_js_uses_intersection_observer_and_honors_reduced_motion():
    js = design_css.BLOCK64_REVEAL_JS
    assert "IntersectionObserver" in js
    assert "prefers-reduced-motion: reduce" in js
    assert 'matchMedia("(prefers-reduced-motion: reduce)").matches) return' in js
    assert 'classList.add("b64-reveal")' in js
    assert "fetch(" not in js and "http://" not in js and "https://" not in js
    # the reduced-motion guard runs before the reveal class is added
    assert js.index("prefers-reduced-motion") < js.index('classList.add("b64-reveal")')


def test_site_pages_include_block64_and_keep_content():
    for name in PAGES:
        for folder in (SITE, SITE / "en"):
            html = (folder / f"{name}.html").read_text(encoding="utf-8")
            assert 'id="b64-style"' in html, name
            assert 'id="b64-reveal"' in html, name
            assert "IntersectionObserver" in html and "prefers-reduced-motion" in html
            assert html.count('id="b64-style"') == 1, name
            assert html.count('id="b64-reveal"') == 1, name
            assert "--gold:#d4a017" in html, name
            assert 'name="viewport"' in html, name


def test_site_generators_add_reveal_without_external_assets():
    it = site_generator.render_limiti()
    en = site_en.render_en_index()
    for html in (it, en):
        assert "IntersectionObserver" in html
        assert "prefers-reduced-motion" in html
        assert "--gold:#d4a017" in html
        assert "http://" not in html and "https://" not in html
        assert "<script src=" not in html and '<link rel="stylesheet"' not in html


def test_dashboard_keeps_v63_and_video_and_adds_reveal():
    page = dashboard.PAGE
    for needle in (
        'id="oggi"', 'id="grafico-sec"', 'id="segnali-oggi"', 'id="operazioni-paper"',
        'id="strategie-provate"', 'id="avvisi-sec"', 'id="dettagli-tecnici"',
        'id="aiuto-sec"', 'id="v63-coin"', 'moneta-mobile.webm',
        'poster="/assets/3d/poster.webp"', "IntersectionObserver",
        "prefers-reduced-motion: reduce", "b64-reveal", "--gold:#d4a017", "v63Start",
    ):
        assert needle in page, needle
    assert page.count('id="oggi"') == 1


def test_block64_inject_is_idempotent():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    again = design_css.inject_block64(html, design_css.BLOCK64_SITE_CSS)
    assert again.count('id="b64-style"') == 1
    assert again.count('id="b64-reveal"') == 1
