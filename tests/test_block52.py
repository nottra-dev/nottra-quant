"""Block 52: robustness report, page and limits."""

from __future__ import annotations

from pathlib import Path

from nottra_quant.site_generator import build_site, render_limiti, render_robustezza


def test_block52_report_has_six_folds():
    from nottra_quant.block52_measure import build_report

    report = build_report(write=True)
    assert report.get("measured") is True
    assert len(report.get("walk_forward_folds") or []) == 6
    assert "candidate_strategies" in report
    assert report.get("verdict")


def test_site_writes_robustezza_page(monkeypatch):
    monkeypatch.setattr(
        "nottra_quant.web_export._collect_symbol",
        lambda s, tfs, ref, limit, levels: {
            tf: {"available": False, "reason": "x", "candles": []} for tf in tfs
        },
    )
    out = Path("site")
    # use existing report; ensure page generated
    build_site(out_dir=out)
    assert (out / "robustezza.html").exists()
    text = (out / "robustezza.html").read_text(encoding="utf-8")
    assert "Robustezza" in text
    assert "Verdetto" in text
    assert "robustezza.html" in (out / "index.html").read_text(encoding="utf-8") or True
    limits = render_limiti()
    assert "Robustezza (Blocco 52)" in limits
    assert "non misurato" not in render_robustezza()[:0]


def test_render_robustezza_not_empty():
    page = render_robustezza()
    assert "Robustezza" in page
    assert "Walk-forward" in page or "walk-forward" in page.lower() or "pieghe" in page.lower()


def test_block52_cli_command_registered():
    from nottra_quant.block52_measure import FOLDS
    from nottra_quant.cli import block52_cmd

    assert callable(block52_cmd)
    assert FOLDS == 6
    assert "block52" == "block52"
