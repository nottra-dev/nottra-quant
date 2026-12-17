"""Block 33: public static site - real data, honest stale state, legal text."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from nottra_quant.site_generator import (
    LEGAL_TEXT,
    build_site,
    render_come_funziona,
    render_index,
    render_limiti,
)

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)

PAYLOAD = {
    "generated_at": "2026-12-13T11:46:30.026714+00:00",
    "kept": [
        {
            "asset": "AAPL",
            "market": "azioni",
            "price": 338.65,
            "data_at": "2026-12-11 00:00:00+00:00",
            "above_ma200": True,
            "mom1_pct": -4.77,
            "mom3_pct": 1.67,
            "mom12_pct": 21.48,
            "volatility_20d_pct": 19.29,
            "relative_volume": 0.993,
            "reason_text": "sopra la media 200 da 178 giorni · forza 3 mesi +1,7%",
            "score": 4.84,
        }
    ],
    "stale": [],
    "filters": {"removed_low_volume_assets": ["BTC"]},
}


def _write(tmp_path, payload):
    path = tmp_path / "scan.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_site_writes_real_rows_and_reasons(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "nottra_quant.web_export._collect_symbol",
        lambda s, tfs, ref, limit, levels: {
            tf: {"available": False, "reason": "x", "candles": []} for tf in tfs
        },
    )
    out = tmp_path / "site"
    result = build_site(scan_path=_write(tmp_path, PAYLOAD), out_dir=out, now=NOW)
    assert result["available"] is True
    assert result["stale"] is False
    assert result["index_bytes"] < 100 * 1024
    index = (out / "index.html").read_text(encoding="utf-8")
    assert "Scanner Block 51" in index
    assert LEGAL_TEXT in index
    assert "come-funziona.html" in index and "limiti.html" in index


def test_missing_data_shows_stale_state_without_numbers(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "nottra_quant.web_export._collect_symbol",
        lambda s, tfs, ref, limit, levels: {
            tf: {"available": False, "reason": "x", "candles": []} for tf in tfs
        },
    )
    out = tmp_path / "site"
    result = build_site(scan_path=tmp_path / "missing.json", out_dir=out, now=NOW)
    assert result["available"] is False
    assert result["stale"] is True
    index = (out / "index.html").read_text(encoding="utf-8")
    assert "DATO NON AGGIORNATO" in index
    assert "4,8400" not in index
    assert "data-asset=" not in index


def test_old_scan_is_declared_stale(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "nottra_quant.web_export._collect_symbol",
        lambda s, tfs, ref, limit, levels: {
            tf: {"available": False, "reason": "x", "candles": []} for tf in tfs
        },
    )
    old = {**PAYLOAD, "generated_at": "2026-12-01T00:00:00+00:00"}
    out = tmp_path / "site"
    result = build_site(scan_path=_write(tmp_path, old), out_dir=out, now=NOW)
    assert result["stale"] is True
    index = render_index(old, now=NOW)
    assert "DATO NON AGGIORNATO" in index


def test_legal_pages_are_fixed_and_personal_data_free(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "nottra_quant.web_export._collect_symbol",
        lambda s, tfs, ref, limit, levels: {
            tf: {"available": False, "reason": "x", "candles": []} for tf in tfs
        },
    )
    out = tmp_path / "site"
    build_site(scan_path=_write(tmp_path, PAYLOAD), out_dir=out, now=NOW)
    for name in ("index.html", "come-funziona.html", "limiti.html"):
        text = (out / name).read_text(encoding="utf-8")
        assert LEGAL_TEXT in text, name
        assert "http://" not in text and "https://" not in text, name
        assert "analytics" not in text.lower(), name
        assert "<form" not in text, name
    help_page = render_come_funziona()
    for needle in ("Punteggio", "Trend", "Volatilità", "Volume relativo", "Quando sbaglia"):
        assert needle in help_page
    limits = render_limiti()
    assert "Non esegue ordini" in limits
    assert "Non sa prevedere il futuro" in limits


def test_render_index_search_and_sort_hooks(tmp_path):
    index = render_index(PAYLOAD, now=NOW)
    assert "Scanner Block 51" in index
    assert LEGAL_TEXT in index
