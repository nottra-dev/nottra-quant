"""Block 37: web version read-only, honest freshness, no secrets published."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from nottra_quant.site_generator import (
    build_site,
    render_grafico,
    render_limiti,
    render_risultati,
    render_trasparenza,
)
from nottra_quant.web_export import (
    WEB_READONLY_TEXT,
    collect_web_payloads,
    scan_for_secrets,
    strip_secrets,
    web_json_stale,
)

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)

PAYLOAD = {
    "generated_at": "2026-12-14T11:46:30+00:00",
    "kept": [], "stale": [], "filters": {},
}


def _web(generated_at: str, *, stale: bool = False) -> dict:
    return {
        "generated_at": generated_at,
        "readonly": True,
        "stale_after_hours": 24.0,
        "stale": stale,
        "notice": WEB_READONLY_TEXT,
        "charts": {
            "BTC/USD": {
                "1h": {
                    "available": True, "symbol": "BTC/USD", "timeframe": "1h",
                    "source": "Coinbase", "data_at": "2026-12-14 11:00:00+00:00",
                    "age_label": "60 min", "volume_note": "volume misurato da Coinbase",
                    "show_levels": not stale, "stale": stale,
                    "candles": [
                        {"t": "2026-12-14 11:00:00+00:00", "o": 100.0, "h": 101.0,
                         "l": 99.0, "c": 100.5, "v": 5.0, "ma200": None,
                         "atr": 1.2, "rsi": 55.0, "dist_ma200_pct": None}
                    ],
                    "levels": {"entry": 100.0, "stop": 95.0, "target": 110.0},
                    "notes": {
                        "ma200": "Media mobile 200: media delle ultime 200 chiusure.",
                        "atr": "ATR 14: escursione media Wilder.",
                        "rsi": "RSI 14: forza relativa di Wilder.",
                        "ma200_distance": "Distanza dalla media 200.",
                        "volume": "Volume: quantità scambiata.",
                    },
                }
            }
        },
        "results": {
            "available": True, "total": 2, "closed": 2, "wins": 1, "losses": 1,
            "invalidations": 0, "unknown": 0, "win_pct_all": 50.0,
            "loss_pct_all": 50.0, "avg_gain": 1.0, "avg_loss": -2.0,
            "gain_loss_ratio": 0.5, "net_pnl": -1.0,
            "label": "Registro onesto", "source": "paper/trades.sqlite",
            "note": "Paper trading.",
            "rows": [
                {"id": 1, "symbol": "BTC/USD", "outcome": "chiusura in attivo",
                 "pnl_abs": 1.0, "exit_reason": "exit_signal",
                 "close_date": "2026-12-14"},
                {"id": 2, "symbol": "BTC/USD", "outcome": "chiusura in perdita",
                 "pnl_abs": -2.0, "exit_reason": "exit_signal",
                 "close_date": "2026-12-14"},
            ],
        },
        "transparency": [
            {"claim": "la suite esegue", "proof": "nottra-quant ci"},
        ],
    }


def _write(tmp_path, payload):
    path = tmp_path / "scan.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


# ---- JSON schema ----

def test_web_json_schema_has_expected_keys(monkeypatch):
    monkeypatch.setattr(
        "nottra_quant.web_export._collect_symbol",
        lambda s, tfs, ref, limit, levels: {
            tf: {"available": False, "reason": "x", "candles": []} for tf in tfs
        },
    )
    web = collect_web_payloads(now=NOW, symbols=("BTC/USD",))
    assert web["readonly"] is True
    assert web["generated_at"] == NOW.isoformat()
    assert web["stale_after_hours"] == 24.0
    assert "SOLA LETTURA" in web["notice"]
    assert set(web["charts"]) == {"BTC/USD"}
    # Block 44: the chart offers six periods, declared in web_export.
    assert set(web["charts"]["BTC/USD"]) == {"1m", "5m", "15m", "1h", "4h", "1d"}
    assert "results" in web and "total" in web["results"]
    assert "transparency" in web


def test_build_site_writes_web_data_and_pages(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "nottra_quant.web_export._collect_symbol",
        lambda s, tfs, ref, limit, levels: {
            tf: {"available": False, "reason": "x", "candles": []} for tf in tfs
        },
    )
    out = tmp_path / "site"
    result = build_site(scan_path=_write(tmp_path, PAYLOAD), out_dir=out, now=NOW)
    for name in ("web-data.json", "grafico.html", "risultati.html",
                 "trasparenza.html", "index.html", "limiti.html",
                 "come-funziona.html"):
        assert (out / name).exists(), name
    bundle = json.loads((out / "web-data.json").read_text(encoding="utf-8"))
    assert bundle["readonly"] is True
    assert result["web_bytes"] > 0
    grafico = (out / "grafico.html").read_text(encoding="utf-8")
    assert 'id="web-chart"' in grafico
    assert "web-data.json" in grafico
    assert "SOLA LETTURA" in grafico
    assert result["files"]


# ---- stale bundle: declared, levels hidden ----

def test_web_json_stale_after_24_hours():
    assert web_json_stale(NOW.isoformat(), now=NOW) is False
    assert web_json_stale((NOW - timedelta(hours=23)).isoformat(), now=NOW) is False
    assert web_json_stale((NOW - timedelta(hours=25)).isoformat(), now=NOW) is True
    assert web_json_stale("not-a-date", now=NOW) is True
    assert web_json_stale(None, now=NOW) is True


def test_stale_page_declares_age_and_hides_levels():
    old = _web((NOW - timedelta(hours=30)).isoformat(), stale=True)
    page = render_grafico(old, now=NOW)
    assert "oltre 24 ore" in page
    assert "non mostra" in page or "non vengono mostrati" in page
    assert "DATO TROPPO VECCHIO" in page
    # Fresh bundle: the page loads the data and can draw the level labels.
    fresh = render_grafico(_web(NOW.isoformat()), now=NOW)
    assert "web-data.json" in fresh
    assert "ENTRATA" in fresh
    assert "DATO TROPPO VECCHIO" not in fresh


def test_results_and_transparency_pages_declare_generation():
    web = _web(NOW.isoformat())
    res = render_risultati(web, now=NOW)
    assert "Generato il" in res
    assert "50,00%" in res
    assert 'aria-label="Ordina per' in res
    tra = render_trasparenza(web, now=NOW)
    assert "Generato il" in tra
    assert "la suite esegue" in tra
    old = render_trasparenza(_web((NOW - timedelta(days=2)).isoformat(), stale=True), now=NOW)
    assert "oltre 24 ore" in old


# ---- read-only: no write endpoints, no forms ----

def test_web_pages_have_no_write_surface():
    web = _web(NOW.isoformat())
    pages = [
        render_grafico(web, now=NOW),
        render_risultati(web, now=NOW),
        render_trasparenza(web, now=NOW),
        render_limiti(),
    ]
    for page in pages:
        low = page.lower()
        assert "<form" not in low
        assert 'method="post"' not in low
        assert "fetch(" not in low.replace("window.fetch", "") or 'method: "post"' not in low
        assert 'method: "POST"' not in page
        assert "/api/" not in page
        assert "SOLA LETTURA" in page
    assert "tunnel privato" in render_limiti()


def test_grafico_js_only_reads_the_json_file():
    page = render_grafico(_web(NOW.isoformat()), now=NOW)
    assert "web-data.json" in page
    assert "method" not in page.lower().split("web-data.json")[0][-200:]


# ---- secrets: stripped, scanned, refused ----

def test_strip_secrets_drops_secret_keys():
    dirty = {"api_key": "abc123secret", "nested": {"token": "xyz", "ok": 1},
             "rows": [{"password": "p", "id": 2}]}
    clean = strip_secrets(dirty)
    assert "api_key" not in clean
    assert clean["nested"] == {"ok": 1}
    assert clean["rows"] == [{"id": 2}]


def test_scan_for_secrets_finds_keys_and_ignores_empty():
    assert scan_for_secrets('{"api_key": "abc123xy"}')
    assert scan_for_secrets("Authorization: Bearer abcdef0123456789")
    assert scan_for_secrets('{"api_key": ""}') == []
    assert scan_for_secrets("nessuna chiave qui") == []
    assert scan_for_secrets("valore abc123xy in chiaro", extra_secrets=("abc123xy",))


def test_build_refuses_a_secret_in_the_bundle(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "nottra_quant.web_export._collect_symbol",
        lambda s, tfs, ref, limit, levels: {
            tf: {"available": False,
                 "reason": 'api_key: "abc123xy-secret"',
                 "candles": []} for tf in tfs
        },
    )
    with pytest.raises(ValueError, match="refused build"):
        build_site(scan_path=_write(tmp_path, PAYLOAD),
                   out_dir=tmp_path / "site", now=NOW)


def test_published_files_carry_no_local_config_values(tmp_path, monkeypatch):
    fake_secret = "FAKELOCALSECRET98765"
    monkeypatch.setattr(
        "nottra_quant.web_export._collect_symbol",
        lambda s, tfs, ref, limit, levels: {
            tf: {"available": True, "candles": [], "api_key": fake_secret,
                 "note": "ok"} for tf in tfs
        },
    )
    out = tmp_path / "site"
    build_site(scan_path=_write(tmp_path, PAYLOAD), out_dir=out, now=NOW)
    for path in out.rglob("*"):
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        assert fake_secret not in text, path.name
        assert scan_for_secrets(text) == [], path.name


def test_readme_states_the_web_rule():
    root = Path(__file__).resolve().parents[1]
    readme = (root / "README.it.md").read_text(encoding="utf-8")
    assert "sola lettura" in readme.lower()
    assert "tunnel privato" in readme
    assert "chiavi nel cloud" in readme
