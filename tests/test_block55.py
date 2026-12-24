"""Block 55: remaining four pages in English (chart, quality, compare, checks) and English links."""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

from nottra_quant import site_en, site_generator, verifiche

ROOT = Path(__file__).resolve().parents[1]
REMAINING = ("grafico", "qualita", "confronto", "verifiche")
ALL_EN = (
    "index", "grafico", "risultati", "perche", "trasparenza", "come-funziona",
    "limiti", "qualita", "confronto", "robustezza", "verifiche",
)


def _visible_text(markup: str) -> str:
    text = re.sub(r"<script.*?</script>|<style.*?</style>", "", markup, flags=re.S)
    return html.unescape(" ".join(re.findall(r">([^<>]+)<", text)))


def _numbers(markup: str) -> set[str]:
    return set(re.findall(r"[-+]?\d+(?:[.,]\d+)?%?", _visible_text(markup)))


def _build_tmp(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "nottra_quant.web_export._collect_symbol",
        lambda s, tfs, ref, limit, levels: {tf: {"available": False, "reason": "x", "candles": []} for tf in tfs},
    )
    return site_generator.build_site(out_dir=tmp_path)


def test_remaining_english_pages_same_numbers_and_links(monkeypatch, tmp_path):
    _build_tmp(monkeypatch, tmp_path)
    en_files = sorted(p.stem for p in (tmp_path / "en").glob("*.html"))
    assert en_files == sorted(ALL_EN)
    assert site_en.EN_PAGES == ALL_EN
    for name in REMAINING:
        it_html = (tmp_path / f"{name}.html").read_text(encoding="utf-8")
        en_html = (tmp_path / "en" / f"{name}.html").read_text(encoding="utf-8")
        assert f'href="en/{name}.html"' in it_html, name
        assert f'href="../{name}.html"' in en_html, name
        assert '<html lang="en">' in en_html
        assert "Italiano" in en_html and "English" in it_html
        assert "Fonte e data:" in it_html
        assert "Source and date:" in en_html
        assert "not measured" in en_html.lower()
        visible_en = _visible_text(en_html).lower()
        assert "non misurato" not in visible_en, name
        missing = _numbers(en_html) - _numbers(it_html)
        assert not missing, f"{name}: numbers missing in IT page: {sorted(missing)[:10]}"
        for href in re.findall(r'href="([^"#]+)"', en_html):
            if href.startswith(("http://", "https://", "mailto:")):
                continue
            if href.startswith("/"):
                # Block 65: favicon and icons are root-absolute links, served from the real site root.
                assert (ROOT / "site" / href.lstrip("/")).resolve().exists(), f"{name}: broken link {href}"
            else:
                assert (tmp_path / "en" / href).resolve().exists(), f"{name}: broken link {href}"


def test_english_chart_page_has_real_data_path_and_english_ui(monkeypatch, tmp_path):
    _build_tmp(monkeypatch, tmp_path)
    en_html = (tmp_path / "en" / "grafico.html").read_text(encoding="utf-8")
    for expected in (
        "<h1>Chart</h1>", "Instrument", "Timeframe", "Time zone", "Indicators",
        "Reset view", 'id="web-chart"', 'id="web-chart-legend"',
        'var DATA_URL = "../web-data.json";',
    ):
        assert expected in en_html, expected
    js = site_en._chart_js_en()
    assert 'var DATA_URL = "../web-data.json";' in js
    italian_ui = [
        "Caricamento", "Strumento", "Fuso orario", "Vista iniziale",
        "Nessuna candela", "Operazioni paper", "Mirino:", "Disegno:", "candele visibili",
        '"volume non disponibile"', '"non disponibile"', "operazione paper", "Londra", '"giallo"', '"blu"', '"viola"',
        "PERIODO NON DISPONIBILE", "DATO NON DISPONIBILE", "FILE DATI OLTRE", "FEED CAMBIATO",
    ]
    for word in italian_ui:
        assert word not in js, word
    assert "function enText" in js
    assert "enText(p.header)" in js and "enText(p.series_note)" in js
    assert 'feed exchange pubblico' in js  # translated at runtime by enText
    core = site_en._chart_core_js_en()
    assert '"London"' in core and 'label: "Rome"' in core and '"Londra"' not in core
    # The chart still loads the real parent bundle; no invented bundle for English.
    assert (tmp_path / "web-data.json").exists()


def test_english_chart_translates_dynamic_payload_text():
    js = site_en._chart_js_en()
    for it in (
        "feed exchange pubblico ",
        "exchange pubblico senza chiavi",
        " · mercato ",
        " = scarto ",
        "− mercato ",
        r" punti \(",
        " reali da ",
        "nessuna candela reale",
        "non disponibile",
    ):
        assert it in js, it
    assert "enText(p.header)" in js
    assert "enText(p.feed_label)" in js
    assert "enText(p.series_note)" in js
    # enText must cover the Italian wording used by the real payload.
    for it in ("feed exchange pubblico ", "exchange pubblico senza chiavi",
               " = scarto ", " reali da ", "non disponibile"):
        assert it in js, it


def test_english_verifiche_reads_same_real_reports_as_italian(monkeypatch, tmp_path):
    reports = tmp_path / "reports"
    reports.mkdir()
    (reports / "last_ci.json").write_text(json.dumps({
        "ok": True, "passed": 777, "skipped": 4, "failed": 0, "ruff_ok": True,
        "coverage_pct": 80.55, "checked_at": "2026-12-18T09:00:00+00:00", "command": "nottra-quant ci",
    }), encoding="utf-8")
    (reports / "site_checks.json").write_text(json.dumps({
        "generated_at": "2026-12-18T09:05:00+00:00", "base_url": "https://example.test",
        "command": "python -m nottra_quant.verifiche --base https://example.test",
        "total": 2, "ok": 1, "failed": 1,
        "checks": [
            {"path": "/", "url": "https://example.test/", "status": 200, "ok": True, "bytes": 100, "elapsed_ms": 12.5},
            {"path": "/en/verifiche", "url": "https://example.test/en/verifiche", "status": 404, "ok": False, "bytes": 10, "elapsed_ms": 8.1},
        ],
    }), encoding="utf-8")
    monkeypatch.setattr("nottra_quant.site_generator.ROOT", tmp_path)
    it_page = site_generator.render_verifiche()
    en_page = site_en.render_en_verifiche()
    for expected in (
        "Last full CI", "Tests passed", "Tests skipped", "Tests failed", "Coverage",
        "777", "80,55%", "2026-12-18T09:00:00+00:00", "nottra-quant ci",
        "200 ok", "different from 200", "reports/site_checks.json", "not measured",
    ):
        assert expected in en_page, expected
    assert "FALLITA" not in en_page and "non misurato" not in _visible_text(en_page).lower()
    assert not (_numbers(en_page) - _numbers(it_page))


def test_english_verifiche_without_files_says_not_measured(monkeypatch, tmp_path):
    (tmp_path / "reports").mkdir()
    monkeypatch.setattr("nottra_quant.site_generator.ROOT", tmp_path)
    page = site_en.render_en_verifiche()
    assert page.count("NOT MEASURED") == 2
    assert "reports/last_ci.json missing" in page
    assert "reports/site_checks.json missing" in page
    assert "non misurato" not in page.lower()


def test_english_verifiche_matches_italian_on_real_reports():
    it_page = site_generator.render_verifiche()
    en_page = site_en.render_en_verifiche()
    assert not (_numbers(en_page) - _numbers(it_page))
    last = json.loads((ROOT / "reports" / "last_ci.json").read_text(encoding="utf-8"))
    assert str(last["passed"]) in en_page
    if (ROOT / "reports" / "site_checks.json").exists():
        checks = json.loads((ROOT / "reports" / "site_checks.json").read_text(encoding="utf-8"))
        assert f"{checks['ok']}/{checks['total']}" in en_page


def test_home_and_footer_link_all_english_versions(monkeypatch, tmp_path):
    _build_tmp(monkeypatch, tmp_path)
    index = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "Read in English" in index
    for name in ALL_EN:
        assert f'href="en/{name}.html"' in index, name
        it_page = (tmp_path / f"{name}.html").read_text(encoding="utf-8")
        assert 'href="en/index.html"' in it_page, name
    en_index = (tmp_path / "en" / "index.html").read_text(encoding="utf-8")
    for name in ALL_EN:
        assert f'href="{name}.html"' in en_index, name
    assert "(IT)" not in _visible_text(en_index)
    sample_web = {"generated_at": "2026-12-17T13:00:00+00:00", "results": {"available": True, "total": 42}}
    en_res = site_en.render_en_risultati(sample_web)
    assert 'href="../risultati.html"' in en_res and "in Italian on" in en_res


def test_verifiche_paths_cover_every_english_page():
    for name in ALL_EN:
        expected = "/en/" if name == "index" else f"/en/{name}"
        assert expected in verifiche.PUBLIC_PATHS, expected
    assert len(verifiche.PUBLIC_PATHS) == 25


def test_english_compare_and_quality_translated_ui():
    confronto = site_en.render_en_confronto()
    for expected in ("Compare with popular scanners", "Explicit risk/reward", "What is really missing"):
        assert expected in confronto
    qualita = site_en.render_en_qualita()
    for expected in (
        "Quality of the project, function by function", "How to read the votes",
        "Full table", "Where a value is missing the page writes «not measured»",
    ):
        assert expected in qualita
    assert "non misurato" not in _visible_text(qualita).lower()
