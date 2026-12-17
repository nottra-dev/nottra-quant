"""Block 53: final review fixes (block52 placeholders, cache, disk full, CSV, ports)."""

from __future__ import annotations

import json
from argparse import Namespace
from pathlib import Path

import pytest

from nottra_quant import block52_measure, cli, doctor, site_generator

ROOT = Path(__file__).resolve().parents[1]


def _sample_report() -> dict:
    return {
        "block": 52,
        "measured": True,
        "generated_at": "2026-12-17T11:00:46.506197+00:00",
        "verdict": "scartato / non promosso (vedi numeri)",
        "out_of_sample": {"operations": None, "return_pct": None, "max_drawdown_pct": None},
        "cost_scenarios": {"fee_sole": {"operations": 0, "return_pct": None, "max_drawdown_pct": None}},
        "walk_forward_folds": [
            {"fold": 1, "operations": 0, "return_pct": None, "max_drawdown_pct": None}
        ],
        "bootstrap": {"ci90_low": None, "ci90_high": None, "prob_negative_pct": None},
        "candidate_strategies": {
            "x": {
                "name": "Prova",
                "verdict": "SCARTARE",
                "operations": 0,
                "return_pct": None,
                "max_drawdown_pct": None,
                "slippage_return_pct": None,
                "buyhold_return_pct": -45.3493,
                "reason": "calo massimo non misurato; operazioni 0 < 100",
            }
        },
    }


def test_block52_markdown_has_no_placeholders_and_uses_generated_date():
    md = block52_measure.render_markdown(_sample_report())
    assert "non misurato%" not in md
    assert "None" not in md
    assert "Parte L" not in md
    assert "Strategie candidate (Block 52)" in md
    assert "17/12/2026" in md
    assert "16/12/2026" not in md
    assert "Fonte: Coinbase Advanced 1h" in md
    assert "calo massimo: non misurato" in md


def test_saved_report_and_robustezza_page_have_no_none_or_double_percent():
    report = block52_measure.load_cached_report()
    assert report.get("measured") is True
    for item in (report.get("candidate_strategies") or {}).values():
        if isinstance(item, dict):
            assert "None" not in str(item.get("reason"))
    md = block52_measure.render_markdown(report)
    page = site_generator.render_robustezza()
    for text in (md, page):
        assert "non misurato%" not in text
        assert "None" not in text
        assert "Fonte" in text
        assert str(report.get("generated_at")) in text


def test_robustezza_page_renders_null_fields_as_non_misurato(monkeypatch):
    sample = _sample_report()
    monkeypatch.setattr(
        "nottra_quant.site_generator.ROOT", ROOT
    )
    original = Path.read_text

    def fake_read(self, *args, **kwargs):
        if self.name == "block52.json":
            return json.dumps(sample)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", fake_read)
    page = site_generator.render_robustezza()
    assert "non misurato%" not in page
    assert "None" not in page
    assert "operazioni: non misurato" in page
    assert "Fonte: Coinbase Exchange" in page


def test_dashboard_robustness_uses_cached_report(monkeypatch, tmp_path):
    def boom(*args, **kwargs):
        raise AssertionError("build_report non deve essere richiamato con il file valido")

    monkeypatch.setattr(block52_measure, "build_report", boom)
    report = block52_measure.load_cached_report()
    assert report["measured"] is True
    assert report["source_file"] == "reports/block52.json"

    monkeypatch.setattr(
        block52_measure, "build_report",
        lambda **kwargs: {"measured": False, "error": "file mancante"},
    )
    fallback = block52_measure.load_cached_report(tmp_path / "missing.json")
    assert fallback["measured"] is False
    assert fallback["error"] == "file mancante"


def test_dashboard_api_robustness_is_fast_and_has_source():
    import time

    started = time.perf_counter()
    report = block52_measure.load_cached_report()
    elapsed = time.perf_counter() - started
    assert elapsed < 2.0
    assert report.get("measured") is True
    assert report.get("source_file") == "reports/block52.json"


def test_site_build_on_disk_full_exits_with_plain_message(monkeypatch, capsys):
    def disk_full(*args, **kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(site_generator, "build_site", disk_full)
    args = Namespace(scan=None, out=None, json=False)
    with pytest.raises(SystemExit) as error:
        cli.site_build_cmd(args)
    assert error.value.code == 1
    out = capsys.readouterr().out
    assert "site-build: FAIL" in out
    assert "disco pieno" in out


def test_all_pages_have_source_date_and_csv(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "nottra_quant.web_export._collect_symbol",
        lambda s, tfs, ref, limit, levels: {
            tf: {"available": False, "reason": "x", "candles": []} for tf in tfs
        },
    )
    result = site_generator.build_site(out_dir=tmp_path)
    pages = [
        "index", "robustezza", "confronto", "grafico", "risultati",
        "trasparenza", "limiti", "come-funziona", "perche", "qualita",
    ]
    for name in pages:
        text = (tmp_path / f"{name}.html").read_text(encoding="utf-8")
        assert "Fonte e data:" in text, name
        assert "non misurato" in text.lower(), name
        assert "reports/block51.json" in text, name
    assert any(item["file"] == "scanner51.csv" for item in result["files"])
    csv_text = (tmp_path / "scanner51.csv").read_text(encoding="utf-8")
    lines = [line for line in csv_text.splitlines() if line]
    assert "generated_at" in lines[0]
    assert "source" in lines[0]
    assert "reason" in lines[0]
    report = site_generator._block51_report()
    expected = len((report or {}).get("rows") or [])
    assert len(lines) - 1 == expected
    assert expected == 29
    assert "Coinbase" in csv_text or "Yahoo" in csv_text
    index = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "scanner51.csv" in index
    assert "Scarica i 29 mercati in CSV" in index


def test_scanner_csv_without_report_says_non_misurato(monkeypatch):
    monkeypatch.setattr(site_generator, "_block51_report", lambda: None)
    csv_text = site_generator.render_scanner_csv()
    lines = [line for line in csv_text.splitlines() if line]
    assert len(lines) == 2
    assert "non misurato" in lines[1]
    assert "generated_at" in lines[0]


def test_block19_register_has_no_none_placeholders():
    from nottra_quant import block19_measure

    payload = json.loads(block19_measure.BLOCK19_JSON.read_text(encoding="utf-8"))
    text = block19_measure.render_register(payload)
    assert "None" not in text
    assert "DD non misurato" in text
    saved = block19_measure.REGISTER_MD.read_text(encoding="utf-8")
    assert "None" not in saved
    assert "non misurato" in saved


def test_site_pages_do_not_use_n_d_for_missing_values():
    source = (ROOT / "nottra_quant" / "site_generator.py").read_text(encoding="utf-8")
    assert '"n/d"' not in source
    assert site_generator._fmt_pct(None) == "non misurato"
    assert site_generator._num(None) == "non misurato"


def test_mobile_css_keeps_wide_table_scrollable_and_wraps_code():
    from nottra_quant.design_css import SHARED_CSS, SITE_ONLY_CSS

    css = SHARED_CSS + SITE_ONLY_CSS
    assert ".table-wrap.table-wide{overflow-x:auto}" in css
    assert "main code{overflow-wrap:anywhere;word-break:break-word}" in css
    assert "th button{min-height:28px;min-width:28px;padding:4px 6px}" in css
    assert "header a{display:inline-block;padding:3px 0;min-height:24px}" in css


def test_limiti_has_no_contradiction_about_live_prices():
    page = site_generator.render_limiti()
    assert "Non usa prezzi in tempo reale" not in page
    assert "tick per tick" in page
    assert "ultima quotazione disponibile con data e ora" in page


def test_docs_and_launchers_use_the_same_dashboard_port():
    files = [
        "AVVIA-DASHBOARD.cmd", "README.md", "README.it.md", "docs/index.md",
        "examples/dashboard-only.json", "examples/paper-agent.json",
    ]
    for name in files:
        text = (ROOT / name).read_text(encoding="utf-8", errors="replace")
        if name == "docs/index.md":
            # The review text may name the old port to explain the conflict.
            assert "127.0.0.1:8787" not in text, name
        else:
            assert "8787" not in text, name
        assert "8795" in text, name
    assert doctor.PORT_DEFAULT == 8795
    parser = cli._build_parser()
    assert parser.parse_args(["dashboard"]).port == 8795
    assert parser.parse_args(["dashboard", "--port", "8787"]).port == 8787
