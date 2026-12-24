"""Block 54: compact JSON, change vs previous run, /verifiche page, English pages, no promises."""
from __future__ import annotations

import html
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from nottra_quant import cli, dashboard, scanner51, scanner_diff, site_en, site_generator, verifiche

ROOT = Path(__file__).resolve().parents[1]


def _row(asset: str, score: float | None, signal: str = "nessun segnale", entry: str = "nessun segnale") -> dict:
    return {
        "asset": asset,
        "name": asset + " name",
        "kind": "crypto",
        "price": 100.0,
        "currency": "USD",
        "price_at": "2026-12-17T10:00:00+00:00",
        "change_pct": 1.25,
        "signal": signal,
        "rule": "R1_TREND_UP" if signal == "rialzista" else "",
        "rule_label": "R1 - trend rialzista con volume" if signal == "rialzista" else "",
        "entry_status": entry,
        "blocked_rule_label": None,
        "score": score,
        "source": "Coinbase Exchange",
        "reason": "RSI 51,2; prezzo +1,0% rispetto alla media 20; volume 1,20 volte la media 20",
    }


def _report(generated_at: str, rows: list[dict]) -> dict:
    return {
        "available": True,
        "block": 51,
        "generated_at": generated_at,
        "data_mode": "rete",
        "data_period": {"first": "2026-01-01", "last": "2026-12-16"},
        "summary": {"mercati": len(rows), "ingressi_validi": 0, "scartati": 0, "nessun_segnale": len(rows)},
        "sources": [{"label": "Coinbase Exchange", "status": "ok", "ok": len(rows), "failed": 0, "cache": 0}],
        "rules": [{"id": "R1_TREND_UP", "label": "R1 - trend rialzista con volume", "direction": "long", "direction_label": "rialzista", "description": "x"}],
        "rows": rows,
    }


# 1) Compact JSON ---------------------------------------------------------

def test_scanner_json_compact_and_no_nulls(monkeypatch):
    sample = _report("2026-12-17T12:00:00+00:00", [_row("BTC", None), _row("ETH", 60.5, "rialzista", "ingresso valido")])
    sample["rows"][0]["price"] = None
    sample["rows"][0]["blocked_rule_label"] = None
    monkeypatch.setattr(site_generator, "_block51_report", lambda: sample)
    text = site_generator.render_scanner_json()
    assert "null" not in text
    assert '"generated_at":"2026-12-17T12:00:00+00:00"' in text
    assert '"source":"reports/block51.json"' in text
    assert "non misurato" in text
    payload = json.loads(text)
    assert payload["available"] is True
    assert len(payload["rows"]) == 2
    assert payload["rows"][0]["price"] == "non misurato"
    assert payload["rows"][0]["score"] == "non misurato"
    assert payload["rows"][1]["score"] == 60.5
    assert payload["rule"] == "dove un dato manca è scritto non misurato"


def test_scanner_json_with_real_report_is_light_and_complete():
    text = site_generator.render_scanner_json()
    payload = json.loads(text)
    assert "null" not in text
    assert payload["available"] is True
    assert len(payload["rows"]) == 29
    assert payload["generated_at"] and payload["source"] == "reports/block51.json"
    for field in ("asset", "price", "signal", "reason", "source", "score"):
        assert field in payload["rows"][0]
    assert len(text) < 40000


def test_risultati_json_compact_and_missing_values():
    web = {
        "generated_at": "2026-12-17T12:00:00+00:00",
        "results": {
            "available": True,
            "generated_at": "2026-12-17T12:00:00+00:00",
            "source": "paper/trades.sqlite",
            "total": 42,
            "win_pct_all": None,
            "net_pnl": -7.7654,
        },
    }
    text = site_generator.render_risultati_json(web)
    assert "null" not in text
    payload = json.loads(text)
    assert payload["available"] is True
    assert payload["results"]["total"] == 42
    assert payload["results"]["win_pct_all"] == "non misurato"
    assert payload["results"]["net_pnl"] == -7.7654
    assert payload["source"] == "paper/trades.sqlite"
    missing = json.loads(site_generator.render_risultati_json(None))
    assert missing["available"] is False
    assert all(v == "non misurato" for v in missing["results"].values())


def test_build_site_writes_json_and_links(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "nottra_quant.web_export._collect_symbol",
        lambda s, tfs, ref, limit, levels: {tf: {"available": False, "reason": "x", "candles": []} for tf in tfs},
    )
    result = site_generator.build_site(out_dir=tmp_path)
    files = {item["file"] for item in result["files"]}
    assert {"scanner51.json", "risultati.json", "scanner51.csv"} <= files
    scanner = json.loads((tmp_path / "scanner51.json").read_text(encoding="utf-8"))
    assert len(scanner["rows"]) == 29
    risultati = json.loads((tmp_path / "risultati.json").read_text(encoding="utf-8"))
    assert "results" in risultati
    index = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "scanner51.json" in index and "risultati.json" in index


# 2) Change vs previous run ----------------------------------------------

def test_build_diff_detects_real_changes():
    prev = _report("2026-12-16T12:00:00+00:00", [
        _row("BTC", 60.0), _row("ETH", 50.0), _row("OLD", 40.0),
    ])
    cur = _report("2026-12-17T12:00:00+00:00", [
        _row("BTC", 65.5, "rialzista", "ingresso valido"), _row("ETH", 45.0), _row("NEW", 30.0),
    ])
    diff = scanner_diff.build_diff(cur, prev)
    assert diff["available"] is True
    assert diff["current_generated_at"] == "2026-12-17T12:00:00+00:00"
    assert diff["previous_generated_at"] == "2026-12-16T12:00:00+00:00"
    counts = diff["counts"]
    assert counts["added"] == 1 and counts["removed"] == 1
    assert counts["score_up"] == 1 and counts["score_down"] == 1
    assert counts["signal_changed"] == 1 and counts["entry_changed"] == 1
    assert [x["asset"] for x in diff["added"]] == ["NEW"]
    assert [x["asset"] for x in diff["removed"]] == ["OLD"]
    assert {x["asset"]: x["delta"] for x in diff["score_changes"]} == {"BTC": 5.5, "ETH": -5.0}
    assert diff["signal_changes"][0]["asset"] == "BTC"
    assert diff["entry_changes"][0]["asset"] == "BTC"


def test_build_diff_without_previous_says_so_clearly():
    cur = _report("2026-12-17T12:00:00+00:00", [_row("BTC", 60.0)])
    diff = scanner_diff.build_diff(cur, None)
    assert diff["available"] is False
    assert "nessun giro precedente completo nel repo" in diff["reason"]
    assert diff["added"] == [] and diff["score_changes"] == []
    same = scanner_diff.build_diff(cur, json.loads(json.dumps(cur)))
    assert same["available"] is False
    assert "nessun giro precedente distinto" in same["reason"]


def test_load_scanner_diff_from_files_and_page_without_previous(monkeypatch, tmp_path):
    prev_file = tmp_path / "block51_previous.json"
    cur_file = tmp_path / "block51.json"
    prev_file.write_text(json.dumps(_report("2026-12-16T12:00:00+00:00", [_row("BTC", 50.0)])), encoding="utf-8")
    cur_file.write_text(json.dumps(_report("2026-12-17T12:00:00+00:00", [_row("BTC", 55.0), _row("NEW", 30.0)])), encoding="utf-8")
    diff = scanner_diff.load_scanner_diff(cur_file, prev_file, tmp_path / "missing.json")
    assert diff["available"] is True
    assert diff["counts"]["added"] == 1 and diff["counts"]["score_up"] == 1
    page = site_generator.render_diff_section(diff)
    assert "Variazione rispetto al giro precedente" in page
    assert "NEW" in page and "BTC" in page
    assert "2026-12-16T12:00:00+00:00" in page
    missing = scanner_diff.load_scanner_diff(cur_file, tmp_path / "none.json", tmp_path / "none2.json")
    page_missing = site_generator.render_diff_section(missing)
    assert "nessun giro precedente completo nel repo" in page_missing
    assert "non misurato" in page_missing


def test_run_and_store_saves_previous_full_scan(monkeypatch, tmp_path):
    out_dir = tmp_path / "reports"
    runtime = tmp_path / "runtime"
    out_dir.mkdir()
    runtime.mkdir()
    old = _report("2026-12-16T12:00:00+00:00", [_row("OLD", 40.0)])
    (runtime / "latest.json").write_text(json.dumps(old), encoding="utf-8")
    new = _report("2026-12-17T12:00:00+00:00", [_row("NEW", 45.0, "rialzista", "ingresso valido")])
    monkeypatch.setattr(scanner51, "load_frames", lambda cfg, cache_dir: {})
    monkeypatch.setattr(
        scanner51, "scan_universe",
        lambda frames, meta, cfg, anti_cfg, anti_state, now=None, data_mode="cache": json.loads(json.dumps(new)),
    )
    monkeypatch.setattr(scanner51.antiloss, "load_config", lambda path=None: {})
    monkeypatch.setattr(scanner51.antiloss, "load_state", lambda path=None: {})
    report = scanner51.run_and_store51(
        cached_only=True, refresh=False, cache_dir=tmp_path / "cache", meta_path=tmp_path / "meta.json",
        report_json=out_dir / "block51.json", report_md=out_dir / "block51.md", runtime_dir=runtime,
        antiloss_cfg_path=tmp_path / "a.json", antiloss_state_path=tmp_path / "s.json",
        now="2026-12-17T12:00:00+00:00",
    )
    assert report["generated_at"] == "2026-12-17T12:00:00+00:00"
    prev_saved = json.loads((out_dir / "block51_previous.json").read_text(encoding="utf-8"))
    assert prev_saved["generated_at"] == "2026-12-16T12:00:00+00:00"
    assert [r["asset"] for r in prev_saved["rows"]] == ["OLD"]
    assert (runtime / "previous.json").exists()


def test_latest_payload_includes_diff_and_dashboard_renders_it(monkeypatch, tmp_path):
    report_file = tmp_path / "block51.json"
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    report_file.write_text(json.dumps(_report("2026-12-17T12:00:00+00:00", [_row("NEW", 45.0)])), encoding="utf-8")
    (tmp_path / "block51_previous.json").write_text(
        json.dumps(_report("2026-12-16T12:00:00+00:00", [_row("OLD", 40.0)])), encoding="utf-8"
    )
    loaded = scanner51.load_latest51(report_file, runtime / "latest.json", runtime / "history.jsonl")
    assert loaded["diff"]["available"] is True
    assert loaded["diff"]["counts"]["added"] == 1 and loaded["diff"]["counts"]["removed"] == 1
    without_prev = tmp_path / "other" / "block51.json"
    without_prev.parent.mkdir()
    without_prev.write_text(json.dumps(_report("2026-12-17T12:00:00+00:00", [_row("NEW", 45.0)])), encoding="utf-8")
    loaded2 = scanner51.load_latest51(without_prev, runtime / "latest.json", runtime / "history.jsonl")
    assert loaded2["diff"]["available"] is False or loaded2["diff"]["current_generated_at"].startswith("2026-12-17")
    js = dashboard.render_dashboard_html() if hasattr(dashboard, "render_dashboard_html") else ""
    source = Path(dashboard.__file__).read_text(encoding="utf-8")
    assert "scan51-diff" in source
    assert "Variazione rispetto al giro precedente" in source
    assert "scan51RenderDiff" in source or "const d = rep.diff" in source
    _ = js


# 3) /verifiche page ------------------------------------------------------

def test_parse_pytest_output_reads_real_numbers():
    parsed = cli.parse_pytest_output(
        "740 passed, 3 skipped, 76 warnings in 437.85s (0:07:17)\n"
        "Required test coverage of 80% reached. Total coverage: 82.04%\n"
    )
    assert parsed == {"passed": 740, "skipped": 3, "failed": 0, "coverage_pct": 82.04}
    assert cli.parse_pytest_output("no summary here") == {}


def test_run_site_checks_with_fake_fetcher(tmp_path):
    def fake(url: str, timeout: float) -> tuple[int, int]:
        if url.endswith("/ok"):
            return 200, 1234
        return 404, 10

    out = tmp_path / "site_checks.json"
    payload = verifiche.run_site_checks(
        "https://example.test", paths=["/ok", "/missing"], fetcher=fake, out_path=out,
    )
    assert payload["total"] == 2 and payload["ok"] == 1 and payload["failed"] == 1
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["base_url"] == "https://example.test"
    assert saved["checks"][0]["status"] == 200 and saved["checks"][0]["ok"] is True
    assert saved["checks"][1]["status"] == 404 and saved["checks"][1]["ok"] is False
    assert saved["rule"] == "dove un controllo manca è scritto non misurato"
    assert "/verifiche" in verifiche.PUBLIC_PATHS and "/en/" in verifiche.PUBLIC_PATHS
    assert "/scanner51.json" in verifiche.PUBLIC_PATHS and "/risultati.json" in verifiche.PUBLIC_PATHS


def test_run_site_checks_real_http(tmp_path):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            code = 200 if self.path == "/ok" else 404
            body = b"hello" if code == 200 else b"no"
            self.send_response(code)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):  # noqa: D401
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        payload = verifiche.run_site_checks(
            f"http://127.0.0.1:{port}", paths=["/ok", "/missing"], timeout=5, out_path=tmp_path / "checks.json",
        )
    finally:
        server.shutdown()
        server.server_close()
    assert payload["checks"][0]["status"] == 200 and payload["checks"][0]["bytes"] == 5
    assert payload["checks"][1]["status"] == 404 and payload["checks"][1]["ok"] is False


def test_verifiche_page_reads_real_ci_and_checks(monkeypatch, tmp_path):
    reports = tmp_path / "reports"
    reports.mkdir()
    (reports / "last_ci.json").write_text(json.dumps({
        "ok": True, "passed": 751, "skipped": 3, "failed": 0, "ruff_ok": True,
        "coverage_pct": 82.04, "checked_at": "2026-12-17T15:00:00+00:00", "command": "nottra-quant ci",
    }), encoding="utf-8")
    (reports / "site_checks.json").write_text(json.dumps({
        "generated_at": "2026-12-17T15:05:00+00:00", "base_url": "https://example.test",
        "command": "python -m nottra_quant.verifiche --base https://example.test",
        "total": 1, "ok": 1, "failed": 0,
        "checks": [{"path": "/", "url": "https://example.test/", "status": 200, "ok": True, "bytes": 100, "elapsed_ms": 12.5}],
    }), encoding="utf-8")
    monkeypatch.setattr("nottra_quant.site_generator.ROOT", tmp_path)
    page = site_generator.render_verifiche()
    for expected in ("751", "82,04%", "2026-12-17T15:00:00+00:00", "nottra-quant ci", "200 ok",
                     "https://example.test/", "non misurato", "reports/last_ci.json", "reports/site_checks.json"):
        assert expected in page, expected
    assert "FALLITA" not in page


def test_verifiche_page_without_files_says_non_misurato(monkeypatch, tmp_path):
    (tmp_path / "reports").mkdir()
    monkeypatch.setattr("nottra_quant.site_generator.ROOT", tmp_path)
    page = site_generator.render_verifiche()
    assert page.count("NON MISURATO") == 2
    assert "reports/last_ci.json assente" in page
    assert "reports/site_checks.json assente" in page
    assert "0 passed" not in page


def test_verifiche_page_real_repo_matches_last_ci_file():
    last = json.loads((ROOT / "reports" / "last_ci.json").read_text(encoding="utf-8"))
    page = site_generator.render_verifiche()
    assert str(last["passed"]) in page
    assert "nottra-quant ci" in page
    assert "82," in page or "non misurato" in page


# 4) English pages --------------------------------------------------------

def _visible_text(markup: str) -> str:
    text = re.sub(r"<script.*?</script>|<style.*?</style>", "", markup, flags=re.S)
    return html.unescape(" ".join(re.findall(r">([^<>]+)<", text)))


def _numbers(markup: str) -> set[str]:
    text = _visible_text(markup)
    return set(re.findall(r"[-+]?\d+(?:[.,]\d+)?%?", text))


def test_english_pages_exist_have_switch_and_same_numbers(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "nottra_quant.web_export._collect_symbol",
        lambda s, tfs, ref, limit, levels: {tf: {"available": False, "reason": "x", "candles": []} for tf in tfs},
    )
    site_generator.build_site(out_dir=tmp_path)
    pairs = {
        "index": "index", "come-funziona": "come-funziona", "risultati": "risultati",
        "trasparenza": "trasparenza", "limiti": "limiti", "robustezza": "robustezza", "perche": "perche",
    }
    for it_name, en_name in pairs.items():
        it_html = (tmp_path / f"{it_name}.html").read_text(encoding="utf-8")
        en_html = (tmp_path / "en" / f"{en_name}.html").read_text(encoding="utf-8")
        assert f'href="en/{en_name}.html"' in it_html, it_name
        assert f'href="../{it_name}.html"' in en_html, en_name
        assert '<html lang="en">' in en_html
        assert "Italiano" in en_html and "English" in it_html
        assert "Fonte e data:" in it_html
        assert "Source and date:" in en_html
        assert "not measured" in en_html.lower()
        assert "non misurato" not in en_html.split("</head>")[1].lower()
        # every number in the English page is present in the Italian page (same format)
        missing = _numbers(en_html) - _numbers(it_html)
        assert not missing, f"{en_name}: numbers missing in IT page: {sorted(missing)[:10]}"
        # every local link points to a real built file
        for href in re.findall(r'href="([^"#]+)"', en_html):
            if href.startswith(("http://", "https://", "mailto:")):
                continue
            if href.startswith("/"):
                # Block 65: favicon and icons are root-absolute links, served from the real site root.
                assert (ROOT / "site" / href.lstrip("/")).resolve().exists(), f"{en_name}: broken link {href}"
                continue
            else:
                target = (tmp_path / "en" / href).resolve()
            assert target.exists(), f"{en_name}: broken link {href}"


def test_english_pages_no_forecast_or_promises(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "nottra_quant.web_export._collect_symbol",
        lambda s, tfs, ref, limit, levels: {tf: {"available": False, "reason": "x", "candles": []} for tf in tfs},
    )
    site_generator.build_site(out_dir=tmp_path)
    forbidden = re.compile(
        r"(guaranteed (profit|return)|guadagno garantito|rendimento garantito|profitto garantito|"
        r"previsione garantita|promette (un )?rendimento)",
        re.I,
    )
    for path in list(tmp_path.glob("*.html")) + list((tmp_path / "en").glob("*.html")):
        text = _visible_text(path.read_text(encoding="utf-8"))
        assert not forbidden.search(text), path.name
    for path in (tmp_path / "en").glob("*.html"):
        low = _visible_text(path.read_text(encoding="utf-8")).lower()
        assert (
            "does not predict the future" in low or "cannot predict the future" in low
            or "not promise" in low or "no return is promised" in low
        ), path.name


def test_en_claim_keeps_numbers_and_translates():
    assert site_en.en_claim("740 test passano (ultimo `ci` locale misurato)") == "740 tests pass"
    assert site_en.en_claim("ogni prezzo pubblicato dichiara fonte ed età; fonti della scansione: coinbase, yahoo") == (
        "every published price declares source and age; scan sources: coinbase, yahoo"
    )
    for claim in (
        "i dati vecchi oltre 90 minuti bloccano le decisioni",
        "il registro forward ha 2 punti veri, uno al giorno, senza guardare il futuro",
        "limite vero, nessun trucco: il software non prevede il futuro e non dà consigli di investimento",
    ):
        out = site_en.en_claim(claim)
        assert out != claim
        assert set(re.findall(r"\d+", out)) == set(re.findall(r"\d+", claim))


def test_en_reason_and_rule_keep_all_numbers():
    raw = "RSI 51,2; prezzo +1,0% rispetto alla media 20; prezzo -3,4% rispetto alla media 200; media 50 sopra media 200; volume 1,20 volte la media 20; nessuna regola soddisfatta"
    out = site_en.en_reason(raw)
    assert "prezzo" not in out and "rispetto" not in out and "nessuna regola" not in out
    assert set(re.findall(r"\d+(?:,\d+)?", raw)) == set(re.findall(r"\d+(?:,\d+)?", out))
    assert site_en.en_rule_label({"rule": "R1_TREND_UP"}) == "R1 - bullish trend with volume"
    assert site_en.en_rule_label({"rule": "R2_PULLBACK_UP"}) == "R2 - pullback to the 20 average in bullish trend"
    assert site_en.en_blocked("Regola 4 - filtro di regime") == "Rule 4 - regime filter"


def test_english_index_without_report_shows_data_not_updated(monkeypatch):
    monkeypatch.setattr(site_generator, "_block51_report", lambda: None)
    page = site_en.render_en_index()
    assert "DATA NOT UPDATED" in page
    body_text = _visible_text(page.split("</head>", 1)[1])
    assert "29 markets" not in body_text
    assert "non misurato" not in page


# 5) No forecasts / promised returns --------------------------------------

def test_roadmap_excludes_forecasts_and_return_promises():
    roadmap = (ROOT / "docs" / "roadmap.md").read_text(encoding="utf-8")
    low = roadmap.lower()
    assert "nessuna proposta di previsione" in low
    assert "scartate" in low
    assert "nessuna promessa di rendimento" in low
    assert "scartate per ora: previsioni" in low or "scartate: previsioni" in low
    for banned in ("guadagno garantito", "rendimento garantito", "profitto garantito"):
        assert banned not in low
