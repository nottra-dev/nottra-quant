"""Block 47: every audited function at least 4/5 on A, B, C and D.

Real ugly cases for the six CLI commands without dedicated tests (reject,
audit, block8-compare, market-eval, sentiment, paper-cycle), full Italian
help, CSV and equity windows, token, guardian/forward explanations, site
links and phone layout, plus negative tests for the remaining CLI rows.
"""

from __future__ import annotations

import csv
import io
import json
import math
import stat
import threading
import urllib.request
from argparse import Namespace
from datetime import UTC, datetime, timedelta
from functools import partial
from html.parser import HTMLParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urljoin, urlparse

import pandas as pd
import pytest

from nottra_quant import (
    agent,
    block8_compare,
    block19_measure,
    cli,
    context_eval,
    dashboard,
    data_sources,
    design_css,
    doctor,
    equity_history,
    events,
    extended_universe,
    feeds,
    forward,
    guardians,
    learning,
    livefeed,
    market_eval,
    multiasset,
    multiasset_risk,
    notify,
    profiles,
    quality_audit,
    sentiment,
    session,
    site_generator,
    strategy_lab,
    tokenstore,
    trendh4_check,
)

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


def _corrupt_sqlite(path: Path) -> Path:
    path.write_bytes(b"SQLite format 3\x00" + b"\xff" * 4096)
    return path


def _pending_proposal(path: Path, pair: str = "BTC/USDT") -> int:
    log = agent.ProposalLog(path)
    try:
        return log.record(
            agent.Proposal(
                ts=datetime.now(UTC).isoformat(), action="open", pair=pair,
                strategy="TrendH4", size_pct=0.2, price=100.0, reason="test blocco 47",
                consensus=2, consensus_needed=2, status="pending",
            )
        )
    finally:
        log.close()


def _use_locks(monkeypatch, tmp_path) -> Path:
    folder = tmp_path / "locks"
    folder.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("NOTTRA_LOCK_DIR", str(folder))
    return folder


def _hold_lock(folder: Path, name: str) -> Path:
    path = folder / f"{name}.lock"
    path.write_text(json.dumps({"pid": 999999, "at": 0, "name": name}), encoding="utf-8")
    return path


class _Hrefs(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            for key, value in attrs:
                if key == "href" and value:
                    self.hrefs.append(value)


def test_audit_command_missing_corrupt_readonly_and_busy(monkeypatch, capsys, tmp_path):
    locks = _use_locks(monkeypatch, tmp_path)
    reports = tmp_path / "reports"
    monkeypatch.setattr(cli, "REPORTS", reports)

    missing_dir = tmp_path / "no_data"
    monkeypatch.setattr(cli, "DATA_DIR", missing_dir)
    with pytest.raises(SystemExit) as err:
        cli.main(["audit"])
    assert err.value.code == 1
    assert "FILE NON TROVATO" in capsys.readouterr().err

    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "BTC_USDT-1h.feather").write_bytes(b"not a feather file at all")
    monkeypatch.setattr(cli, "DATA_DIR", data_dir)
    with pytest.raises(SystemExit) as err:
        cli.main(["audit"])
    captured = capsys.readouterr()
    assert err.value.code == 1
    assert "problemi" in captured.err
    payload = json.loads((reports / "data_integrity.json").read_text(encoding="utf-8"))
    assert payload["ok"] is False
    assert payload["files"][0]["issues"][0]["kind"] == "unreadable"

    target = reports / "data_integrity.json"
    target.chmod(stat.S_IREAD)
    try:
        with pytest.raises(SystemExit) as err:
            cli.main(["audit"])
        assert err.value.code == 1
        assert "SOLA LETTURA" in capsys.readouterr().err
    finally:
        target.chmod(stat.S_IWRITE | stat.S_IREAD)

    _hold_lock(locks, "audit")
    with pytest.raises(SystemExit) as err:
        cli.main(["audit"])
    assert err.value.code == 1
    assert "in corso" in capsys.readouterr().err
    assert len(payload["files"]) == 1


def test_block8_compare_command_missing_corrupt_readonly_and_busy(monkeypatch, capsys, tmp_path):
    locks = _use_locks(monkeypatch, tmp_path)
    calls = {"n": 0}

    def missing():
        raise FileNotFoundError("candele mancanti nella cache")

    monkeypatch.setattr(block8_compare, "write_comparison", missing)
    with pytest.raises(SystemExit) as err:
        cli.main(["block8-compare"])
    assert err.value.code == 1
    assert "FILE NON TROVATO" in capsys.readouterr().err
    calls["n"] += 1

    def corrupt():
        raise ValueError("payload del confronto non valido")

    monkeypatch.setattr(block8_compare, "write_comparison", corrupt)
    with pytest.raises(SystemExit) as err:
        cli.main(["block8-compare"])
    assert err.value.code == 1
    assert "DATI NON VALIDI" in capsys.readouterr().err
    calls["n"] += 1

    def readonly():
        raise PermissionError("cartella in sola lettura")

    monkeypatch.setattr(block8_compare, "write_comparison", readonly)
    with pytest.raises(SystemExit) as err:
        cli.main(["block8-compare"])
    assert err.value.code == 1
    assert "SOLA LETTURA" in capsys.readouterr().err
    calls["n"] += 1

    _hold_lock(locks, "block8-compare")
    with pytest.raises(SystemExit) as err:
        cli.main(["block8-compare"])
    assert err.value.code == 1
    assert "in corso" in capsys.readouterr().err
    assert calls["n"] == 3


def test_market_eval_command_missing_corrupt_readonly_and_busy(monkeypatch, capsys, tmp_path):
    locks = _use_locks(monkeypatch, tmp_path)
    cases = 0

    def missing(**_kwargs):
        raise FileNotFoundError("finestre walk-forward mancanti")

    monkeypatch.setattr(market_eval, "write_evaluation", missing)
    with pytest.raises(SystemExit) as err:
        cli.main(["market-eval"])
    assert err.value.code == 1
    assert "FILE NON TROVATO" in capsys.readouterr().err
    cases += 1

    def corrupt(**_kwargs):
        raise ValueError("dati del filtro non validi")

    monkeypatch.setattr(market_eval, "write_evaluation", corrupt)
    with pytest.raises(SystemExit) as err:
        cli.main(["market-eval"])
    assert err.value.code == 1
    assert "DATI NON VALIDI" in capsys.readouterr().err
    cases += 1

    def readonly(**_kwargs):
        raise PermissionError("cartella in sola lettura")

    monkeypatch.setattr(market_eval, "write_evaluation", readonly)
    with pytest.raises(SystemExit) as err:
        cli.main(["market-eval"])
    assert err.value.code == 1
    assert "SOLA LETTURA" in capsys.readouterr().err
    cases += 1

    _hold_lock(locks, "market-eval")
    with pytest.raises(SystemExit) as err:
        cli.main(["market-eval"])
    assert err.value.code == 1
    assert "in corso" in capsys.readouterr().err
    assert cases == 3


def test_sentiment_command_missing_corrupt_readonly_and_busy(monkeypatch, capsys, tmp_path):
    locks = _use_locks(monkeypatch, tmp_path)
    cases = 0

    def boom(exc_type):
        def inner(*_args, **_kwargs):
            raise exc_type("fonte non raggiungibile")
        return inner

    monkeypatch.setattr(sentiment, "current_sentiment", boom(FileNotFoundError))
    with pytest.raises(SystemExit) as err:
        cli.main(["sentiment"])
    assert err.value.code == 1
    assert "FILE NON TROVATO" in capsys.readouterr().err
    cases += 1

    monkeypatch.setattr(sentiment, "current_sentiment", boom(ValueError))
    with pytest.raises(SystemExit) as err:
        cli.main(["sentiment"])
    assert err.value.code == 1
    assert "DATI NON VALIDI" in capsys.readouterr().err
    cases += 1

    monkeypatch.setattr(sentiment, "current_sentiment", boom(PermissionError))
    with pytest.raises(SystemExit) as err:
        cli.main(["sentiment"])
    assert err.value.code == 1
    assert "SOLA LETTURA" in capsys.readouterr().err
    cases += 1

    _hold_lock(locks, "sentiment")
    with pytest.raises(SystemExit) as err:
        cli.main(["sentiment"])
    assert err.value.code == 1
    assert "in corso" in capsys.readouterr().err
    (locks / "sentiment.lock").unlink()

    monkeypatch.setattr(
        sentiment, "current_sentiment",
        lambda *_a, **_k: {"score": 0.0, "updated_at": "2026-12-15T12:00:00Z",
                           "explanation": "notizie neutre", "fear_greed": 50,
                           "news": {"available": True}, "items": [], "news_errors": {}},
    )
    cli.main(["sentiment"])
    out = capsys.readouterr().out
    assert "spiegazione: notizie neutre" in out
    assert "componente notizie:" in out
    assert cases == 3


def test_paper_cycle_command_ugly_cases_and_busy(monkeypatch, capsys, tmp_path):
    locks = _use_locks(monkeypatch, tmp_path)
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.setattr(cli, "DATA_DIR", data_dir)
    feather = data_dir / f"BTC_USDT-{cli.TIMEFRAME}.feather"

    with pytest.raises(SystemExit) as err:
        cli.main(["paper-cycle", "--last", "0"])
    assert err.value.code == 2
    assert "almeno 1" in capsys.readouterr().err

    with pytest.raises(SystemExit) as err:
        cli.main(["paper-cycle"])
    assert err.value.code == 1
    assert "FILE NON TROVATO" in capsys.readouterr().err

    feather.write_bytes(b"broken feather data")
    with pytest.raises(SystemExit) as err:
        cli.main(["paper-cycle"])
    assert err.value.code == 1
    assert "FILE DATI DANNEGGIATO" in capsys.readouterr().err

    monkeypatch.setenv("NOTTRA_LOCK_DIR", str(locks))
    _hold_lock(locks, "paper-cycle")
    with pytest.raises(SystemExit) as err:
        cli.main(["paper-cycle"])
    assert err.value.code == 1
    assert "in corso" in capsys.readouterr().err

    frame = pd.DataFrame({
        "date": pd.to_datetime(["2026-12-14T00:00:00Z", "2026-12-14T01:00:00Z"]),
        "open": [100.0, 101.0], "high": [101.0, 102.0],
        "low": [99.0, 100.0], "close": [100.0, 101.0], "volume": [10.0, 11.0],
    })
    monkeypatch.setattr(cli, "load_cached_ohlcv", lambda _path: frame)
    monkeypatch.setattr(cli, "trend_entry", lambda _df, _p: pd.Series([False, False]))
    monkeypatch.setattr(cli, "trend_exit", lambda _df, _p: pd.Series([False, False]))
    monkeypatch.setattr("nottra_quant.paper.record_point", lambda *_a, **_k: None)

    class ReadOnlyBroker:
        def __init__(self, *_args, **_kwargs):
            self.state = Namespace(trades=[])
            self.state_path = tmp_path / "ro" / "state.json"
            self.equity = 10000.0

        def on_candle(self, *_args, **_kwargs):
            return []

        def save(self):
            raise PermissionError("cartella in sola lettura")

    monkeypatch.setattr(cli, "PaperBroker", ReadOnlyBroker)
    # remove the busy lock before the read-only case
    (locks / "paper-cycle.lock").unlink()
    with pytest.raises(SystemExit) as err:
        cli.main(["paper-cycle", "--state", str(tmp_path / "ro" / "state.json")])
    assert err.value.code == 1
    assert "SOLA LETTURA" in capsys.readouterr().err

    class FakeBroker:
        def __init__(self, *_args, **_kwargs):
            self.state = Namespace(trades=[])
            self.state_path = tmp_path / "state.json"
            self.equity = 10000.0

        def on_candle(self, *_args, **_kwargs):
            return []

        def save(self):
            self.state_path.write_text("{}", encoding="utf-8")

    monkeypatch.setattr(cli, "PaperBroker", FakeBroker)
    cli.main(["paper-cycle", "--state", str(tmp_path / "state.json"), "--show", "2"])
    out = capsys.readouterr().out
    assert "candele: 2" in out
    assert "operazioni: 0" in out
    assert "patrimonio finale: 10000.00" in out


def test_reject_command_declares_source_and_handles_ugly_cases(monkeypatch, capsys, tmp_path):
    locks = _use_locks(monkeypatch, tmp_path)
    db = tmp_path / "proposals.sqlite"
    pid = _pending_proposal(db)
    cli.main(["reject", str(pid), "--reason", "prezzo troppo alto", "--db", str(db)])
    captured = capsys.readouterr()
    assert "Fonte:" in captured.out
    assert str(db) in captured.out
    assert "rejected" in captured.out
    assert "prezzo troppo alto" in captured.out
    log = agent.ProposalLog(db)
    try:
        decided = log.get(pid)
    finally:
        log.close()
    assert decided is not None and decided.status == "rejected"
    assert decided.reject_reason == "prezzo troppo alto"

    with pytest.raises(SystemExit) as err:
        cli.main(["reject", "1", "--db", str(tmp_path / "missing.sqlite")])
    captured = capsys.readouterr()
    assert err.value.code == 1
    assert "Fonte:" in captured.out
    assert "FILE PROPOSTE NON TROVATO" in captured.err

    bad = _corrupt_sqlite(tmp_path / "bad.sqlite")
    with pytest.raises(SystemExit) as err:
        cli.main(["reject", "1", "--db", str(bad)])
    assert err.value.code == 1
    assert "FILE SQLITE DANNEGGIATO" in capsys.readouterr().err

    with pytest.raises(SystemExit) as err:
        cli.main(["reject", "999", "--db", str(db)])
    assert err.value.code == 1
    assert "NON TROVATA" in capsys.readouterr().err

    ro_db = tmp_path / "ro_proposals.sqlite"
    ro_pid = _pending_proposal(ro_db)
    ro_db.chmod(stat.S_IREAD)
    try:
        with pytest.raises(SystemExit) as err:
            cli.main(["reject", str(ro_pid), "--db", str(ro_db)])
        assert err.value.code == 1
        assert "SOLA LETTURA" in capsys.readouterr().err
    finally:
        ro_db.chmod(stat.S_IWRITE | stat.S_IREAD)

    busy_db = tmp_path / "busy.sqlite"
    busy_pid = _pending_proposal(busy_db)
    _hold_lock(locks, "reject")
    with pytest.raises(SystemExit) as err:
        cli.main(["reject", str(busy_pid), "--db", str(busy_db)])
    assert err.value.code == 1
    assert "in corso" in capsys.readouterr().err
    log = agent.ProposalLog(busy_db)
    try:
        still = log.get(busy_pid)
    finally:
        log.close()
    assert still is not None and still.status == "pending"


def test_six_cli_commands_show_complete_help_without_missing_parts(capsys):
    for name in ("reject", "audit", "block8-compare", "market-eval", "sentiment", "paper-cycle"):
        with pytest.raises(SystemExit) as err:
            cli.main([name, "--help"])
        assert err.value.code == 0
        out = capsys.readouterr().out
        assert f"nottra-quant {name}" in out
        for heading in ("Cosa fa", "Cosa serve", "Esempio copiabile", "Cosa non fa"):
            assert heading in out, (name, heading)
        assert len(out) > 200


def test_six_commands_refuse_wrong_input_with_exit_code_2(capsys):
    cases = [
        ["reject", "non-un-numero"],
        ["audit", "--opzione-sbagliata"],
        ["block8-compare", "--opzione-sbagliata"],
        ["market-eval", "--opzione-sbagliata"],
        ["sentiment", "--opzione-sbagliata"],
        ["paper-cycle", "--last", "zero"],
    ]
    for argv in cases:
        with pytest.raises(SystemExit) as err:
            cli.main(argv)
        assert err.value.code == 2
        assert "error" in capsys.readouterr().err.lower()


def test_csv_export_missing_empty_single_huge_values(tmp_path, monkeypatch):
    missing = tmp_path / "missing.sqlite"
    text = dashboard.decisions_csv(db_path=missing)
    rows = list(csv.reader(io.StringIO(text)))
    assert len(rows) == 1
    assert rows[0][0] == "ts"

    bad = _corrupt_sqlite(tmp_path / "corrupt.sqlite")
    text = dashboard.decisions_csv(db_path=bad)
    rows = list(csv.reader(io.StringIO(text)))
    assert len(rows) == 1
    assert rows[0][1] == "pair"

    monkeypatch.setattr(dashboard, "decision_records", lambda **_k: {
        "available": True,
        "records": [
            {"ts": "2026-12-15T00:00:00Z", "pair": "BTC/USDT", "strategy": "TrendH4",
             "signal": "enter", "price": 1e308, "reason": "test", "outcome": "win",
             "outcome_pct": float("inf"), "blocked_by_risk": False},
            {"ts": "2026-12-15T01:00:00Z", "pair": "ETH/USDT", "strategy": "TrendH4",
             "signal": "exit", "price": float("nan"), "reason": "test", "outcome": "loss",
             "outcome_pct": -1e308, "blocked_by_risk": True},
        ],
    })
    text = dashboard.decisions_csv()
    assert "1e+308" in text
    assert "nan" not in text.lower()
    assert "inf" not in text.lower()
    assert "1e+308" in text and "-1e+308" in text
    rows = list(csv.reader(io.StringIO(text)))
    assert len(rows) == 3

    empty = tmp_path / "equity_empty.jsonl"
    empty.write_text("", encoding="utf-8")
    monkeypatch.setattr(equity_history, "HISTORY_PATH", empty)
    text = dashboard.equity_csv("all")
    rows = list(csv.reader(io.StringIO(text)))
    assert len(rows) == 1
    assert rows[0] == ["ts", "equity", "drawdown_pct"]

    single = tmp_path / "equity_single.jsonl"
    single.write_text(
        "not json\n"
        + json.dumps({"ts": NOW.isoformat(), "equity": 1e308, "drawdown_pct": 0.0}) + "\n"
        + json.dumps({"ts": NOW.isoformat(), "equity": float("nan"), "drawdown_pct": 0.0}) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(equity_history, "HISTORY_PATH", single)
    text = dashboard.equity_csv("all")
    rows = list(csv.reader(io.StringIO(text)))
    assert len(rows) == 2
    assert rows[1][1] == "1e+308"
    assert math.isfinite(float(rows[1][1]))


def test_equity_windows_missing_empty_single_huge_values(tmp_path):
    missing = tmp_path / "missing.jsonl"
    payload = equity_history.load_history("7d", path=missing)
    assert payload["available"] is False
    assert payload["points"] == 0
    assert payload["reason"] == "nessuno storico"
    assert payload["window_label"] == "7 giorni"

    empty = tmp_path / "empty.jsonl"
    empty.write_text("", encoding="utf-8")
    assert equity_history.load_history("all", path=empty)["available"] is False
    assert equity_history.load_history("all", path=empty)["series"] == []

    broken = tmp_path / "broken.jsonl"
    broken.write_text(
        "non json\n"
        + json.dumps({"ts": "non-una-data", "equity": 10.0, "drawdown_pct": 0.0}) + "\n"
        + json.dumps({"ts": NOW.isoformat(), "equity": None, "drawdown_pct": 0.0}) + "\n"
        + json.dumps({"ts": NOW.isoformat(), "equity": float("nan"), "drawdown_pct": 0.0}) + "\n"
        + json.dumps({"ts": NOW.isoformat(), "equity": float("inf"), "drawdown_pct": 0.0}) + "\n",
        encoding="utf-8",
    )
    payload = equity_history.load_history("all", path=broken)
    assert payload["available"] is False
    assert payload["points"] == 0

    single = tmp_path / "single.jsonl"
    single.write_text(
        json.dumps({"ts": NOW.isoformat(), "equity": 1e308, "drawdown_pct": 0.0}) + "\n",
        encoding="utf-8",
    )
    for window, label in (("24h", "24 ore"), ("7d", "7 giorni"), ("all", "tutto")):
        payload = equity_history.load_history(window, path=single)
        assert payload["available"] is True
        assert payload["points"] == 1
        assert payload["window_label"] == label
        assert payload["first_ts"] == payload["last_ts"]
        assert math.isfinite(payload["series"][0]["equity"])
        assert payload["series"][0]["equity"] == 1e308

    mixed = tmp_path / "mixed.jsonl"
    mixed.write_text(
        json.dumps({"ts": (NOW - timedelta(days=10)).isoformat(), "equity": 900.0, "drawdown_pct": 1.0}) + "\n"
        + json.dumps({"ts": NOW.isoformat(), "equity": 990.0, "drawdown_pct": 0.0}) + "\n",
        encoding="utf-8",
    )
    payload = equity_history.load_history("24h", path=mixed)
    assert payload["available"] is True
    assert payload["points"] == 1
    assert payload["first_ts"] == NOW.isoformat()
    assert equity_history.load_history("all", path=mixed)["points"] == 2

    with pytest.raises(ValueError, match="unknown window"):
        equity_history.load_history("anno", path=single)


def test_token_save_is_idempotent_and_refuses_wrong_token(tmp_path):
    path = tmp_path / "dashboard_token.txt"
    first = tokenstore.ensure_token(path)
    second = tokenstore.ensure_token(path)
    assert first == second
    assert len(first) == 43
    assert path.read_text(encoding="utf-8").strip() == first
    assert tokenstore.token_ok(first, first) is True
    assert tokenstore.token_ok("sbagliato", first) is False
    assert tokenstore.token_ok("", first) is False
    assert "token salvato solo in questo browser" in dashboard.PAGE
    assert "token saved in this browser only" not in dashboard.PAGE


def _ok_tasks():
    now = datetime.now(UTC)
    return {
        guardians.DAILY_TASK: {"exists": True, "state": "Ready",
                                "last_run": now - timedelta(hours=1), "last_result": 0,
                                "next_run": now + timedelta(hours=23)},
        guardians.WEEKLY_TASK: {"exists": True, "state": "Ready",
                                "last_run": now - timedelta(days=1), "last_result": 0,
                                "next_run": now + timedelta(days=6)},
    }


def test_guardians_and_forward_explain_each_row_in_italian(tmp_path):
    today = datetime.now(UTC).date().isoformat()
    log = tmp_path / "forward.jsonl"
    log.write_text(json.dumps({"date": today, "equity": 10000.0}) + "\n", encoding="utf-8")
    payload = guardians.run_guardians(
        now=datetime.now(UTC),
        task_reader=_ok_tasks,
        forward_path=log,
        price_fetcher=lambda: {"available": True, "price": 50000.0, "source": "coinbase",
                               "ts": "2026-12-15T12:00:00Z", "errors": {}},
        data_provider=lambda _now: {"instruments": [
            {"symbol": "SPY", "available": True, "price": 500.0, "stale": False, "age_days": 1}
        ]},
        disk_usage=lambda _p: (100 * 1024**3, 50 * 1024**3, 50 * 1024**3),
        clock_fetcher=lambda: 0.0,
        alert=False,
    )
    checks = payload["checks"]
    assert len(checks) == 7
    for row in checks:
        assert row["explanation"].strip()
        assert len(row["explanation"]) >= 20
    text = guardians.render_guardians_text(payload)
    assert text.count("spiegazione:") == 7
    assert "c.explanation" in dashboard.PAGE

    missing = forward.forward_status(tmp_path / "missing.jsonl")
    assert missing["available"] is False
    assert missing["points"] == 0
    assert missing["explanation"] == forward.EXPLANATION
    assert len(missing["explanation"]) >= 20
    status = forward.forward_status(log)
    assert status["available"] is True
    assert status["explanation"].strip()
    assert "f.explanation" in dashboard.PAGE


def test_come_funziona_explains_ugly_cases_and_links():
    page = site_generator.render_come_funziona()
    assert "Cosa succede se un dato manca o e' vecchio" in page
    for needle in ("File mancante", "File corrotto", "Dato vecchio", "390 px", "DATO NON AGGIORNATO"):
        assert needle in page, needle
    assert page.count("<h2>") >= 9
    assert 'href="index.html"' in page
    assert 'href="limiti.html"' in page
    assert 'href="qualita.html"' in page


def test_all_internal_site_links_return_200_with_real_http_server():
    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *_args, **_kwargs):
            return

    handler = partial(Quiet, directory=str(SITE))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}/"
    checked: set[str] = set()
    try:
        pages = sorted(SITE.glob("*.html"))
        assert len(pages) >= 8
        for page in pages:
            parser = _Hrefs()
            parser.feed(page.read_text(encoding="utf-8"))
            for href in parser.hrefs:
                if href.startswith(("http://", "https://", "mailto:", "javascript:", "#")):
                    continue
                path = urlparse(href).path
                if not path:
                    continue
                url = urljoin(base + page.name, href)
                if url in checked:
                    continue
                with urllib.request.urlopen(url, timeout=5) as response:
                    assert response.status == 200, url
                checked.add(url)
        assert len(checked) >= 8
    finally:
        server.shutdown()
        server.server_close()


def test_site_pages_fit_390px_and_qualita_is_readable_on_phone():
    css = design_css.SITE_ONLY_CSS
    assert "@media(max-width:640px)" in css
    assert "table-layout:fixed" in css
    assert "overflow-wrap:anywhere" in css
    assert "word-break:break-word" in css
    assert ".audit-table th,.audit-table td{white-space:normal" in css
    page = site_generator.render_qualita()
    assert 'name="viewport"' in page
    assert "width=device-width" in page
    assert "table-wrap" in page
    assert page.count("<details>") == quality_audit.build_audit()["count"]
    assert page.count("<details>") >= 100
    assert "reports/audit-block46.md" in page
    assert "Cosa resta sotto 4" in page
    for path in sorted(SITE.glob("*.html")):
        html = path.read_text(encoding="utf-8")
        assert 'name="viewport"' in html, path.name
        if "<table" in html:
            assert "table-wrap" in html, path.name
    assert len(list(SITE.glob("*.html"))) >= 8


def test_agent_cycle_and_report_fail_with_readable_error(monkeypatch, capsys, tmp_path):
    def propose_fail(**_kwargs):
        raise ValueError("consenso 1 su 2")

    monkeypatch.setattr(agent, "propose", propose_fail)
    with pytest.raises(SystemExit) as err:
        cli.main(["agent"])
    assert err.value.code == 1
    assert "consenso 1 su 2" in capsys.readouterr().err

    def report_fail(*_args, **_kwargs):
        raise PermissionError("cartella in sola lettura")

    monkeypatch.setattr(agent, "write_agent_report", report_fail)
    with pytest.raises(SystemExit) as err:
        cli.main(["agent-report", "--out", str(tmp_path / "agent.md")])
    assert err.value.code == 1
    assert "SOLA LETTURA" in capsys.readouterr().err

    def propose_scanner_fail(**_kwargs):
        raise ValueError("top deve essere almeno 1")

    monkeypatch.setattr(agent, "propose_from_scanner", propose_scanner_fail)
    with pytest.raises(SystemExit) as err:
        cli.main(["agent", "propose", "--top", "0"])
    assert err.value.code == 1
    assert "almeno 1" in capsys.readouterr().err

    monkeypatch.setattr(agent, "log_export", lambda **_k: {"proposals": []})
    cli.main(["agent", "list"])
    out = capsys.readouterr().out
    assert "nessuna proposta nel registro" in out
    assert len(out.strip()) > 10


def test_research_commands_refuse_missing_or_broken_inputs(monkeypatch, capsys, tmp_path):
    def boom(exc_type, message):
        def inner(*_args, **_kwargs):
            raise exc_type(message)
        return inner

    monkeypatch.setattr(learning, "run_learning", boom(FileNotFoundError, "candele mancanti"))
    with pytest.raises(SystemExit) as err:
        cli.main(["learn"])
    assert err.value.code == 1
    assert "FILE NON TROVATO" in capsys.readouterr().err

    with pytest.raises(SystemExit) as err:
        cli.main(["compare", "--results", str(tmp_path / "missing.json"),
                  "--out", str(tmp_path / "comparison.md")])
    assert err.value.code == 1
    assert "DATI NON VALIDI" in capsys.readouterr().err

    monkeypatch.setattr(context_eval, "write_comparison", boom(PermissionError, "sola lettura"))
    with pytest.raises(SystemExit) as err:
        cli.main(["compare-context", "--out", str(tmp_path / "ctx.md")])
    assert err.value.code == 1
    assert "SOLA LETTURA" in capsys.readouterr().err

    monkeypatch.setattr(strategy_lab, "run_lab", boom(ValueError, "catalogo non valido"))
    with pytest.raises(SystemExit) as err:
        cli.main(["lab"])
    assert err.value.code == 1
    assert "DATI NON VALIDI" in capsys.readouterr().err

    monkeypatch.setattr(events, "write_events", boom(ValueError, "candele corrotte"))
    with pytest.raises(SystemExit) as err:
        cli.main(["market-events"])
    assert err.value.code == 1
    assert "DATI NON VALIDI" in capsys.readouterr().err

    monkeypatch.setattr(trendh4_check, "write_check", boom(FileNotFoundError, "file mancante"))
    with pytest.raises(SystemExit) as err:
        cli.main(["trendh4-check"])
    assert err.value.code == 1
    assert "FILE NON TROVATO" in capsys.readouterr().err

    monkeypatch.setattr(multiasset, "write_multiasset", boom(PermissionError, "sola lettura"))
    with pytest.raises(SystemExit) as err:
        cli.main(["multiasset"])
    assert err.value.code == 1
    assert "SOLA LETTURA" in capsys.readouterr().err

    monkeypatch.setattr(multiasset_risk, "write_risk", boom(ValueError, "dati non validi"))
    with pytest.raises(SystemExit) as err:
        cli.main(["multiasset-risk"])
    assert err.value.code == 1
    assert "DATI NON VALIDI" in capsys.readouterr().err

    monkeypatch.setattr(profiles, "write_profiles", boom(FileNotFoundError, "cache mancante"))
    with pytest.raises(SystemExit) as err:
        cli.main(["profiles"])
    assert err.value.code == 1
    assert "FILE NON TROVATO" in capsys.readouterr().err

    monkeypatch.setattr(extended_universe, "download_extended",
                        boom(FileNotFoundError, "dati mancanti"))
    with pytest.raises(SystemExit) as err:
        cli.main(["extended-universe"])
    assert err.value.code == 1
    assert "FILE NON TROVATO" in capsys.readouterr().err

    monkeypatch.setattr(block19_measure, "write_block19", boom(FileNotFoundError, "registro mancante"))
    with pytest.raises(SystemExit) as err:
        cli.main(["walkforward19"])
    assert err.value.code == 1
    assert "FILE NON TROVATO" in capsys.readouterr().err


def test_network_and_local_commands_fail_cleanly(monkeypatch, capsys, tmp_path):
    def boom(exc_type, message):
        def inner(*_args, **_kwargs):
            raise exc_type(message)
        return inner

    monkeypatch.setattr(data_sources, "probe_sources", boom(OSError, "rete giu"))
    with pytest.raises(SystemExit) as err:
        cli.main(["data-sources"])
    assert err.value.code == 1
    assert "ERRORE" in capsys.readouterr().err

    monkeypatch.setattr(feeds, "run_feeds", boom(OSError, "exchange giu"))
    with pytest.raises(SystemExit) as err:
        cli.main(["feeds"])
    assert err.value.code == 1
    assert "ERRORE" in capsys.readouterr().err

    monkeypatch.setattr(notify, "send_test", boom(OSError, "ntfy giu"))
    with pytest.raises(SystemExit) as err:
        cli.main(["notify-test"])
    assert err.value.code == 1
    assert "ERRORE" in capsys.readouterr().err

    monkeypatch.setattr(site_generator, "build_site", boom(FileNotFoundError, "scanner mancante"))
    with pytest.raises(SystemExit) as err:
        cli.main(["site-build"])
    assert err.value.code == 1
    assert "FILE NON TROVATO" in capsys.readouterr().err

    class BrokenFeed:
        def __init__(self, *_args, **_kwargs):
            pass

        def start(self):
            raise ConnectionError("rete giu")

    monkeypatch.setattr(livefeed, "LiveFeed", BrokenFeed)
    with pytest.raises(SystemExit) as err:
        cli.main(["live-feed", "--seconds", "0.1"])
    assert err.value.code == 1
    assert "ERRORE" in capsys.readouterr().err
    with pytest.raises(SystemExit) as err:
        cli.main(["live-measure", "--ticks", "1", "--seconds", "0.1"])
    assert err.value.code == 1
    assert "ERRORE" in capsys.readouterr().err

    monkeypatch.setattr(
        guardians, "run_guardians",
        lambda **_k: {"checked_at": NOW.isoformat(), "overall": "guasto",
                      "counts": {"ok": 0, "attenzione": 0, "guasto": 1},
                      "checks": [], "alerts": []},
    )
    with pytest.raises(SystemExit) as err:
        cli.main(["guardians"])
    assert err.value.code == 1
    assert "Esito finale" in capsys.readouterr().out

    monkeypatch.setattr(doctor, "doctor", boom(OSError, "disco illeggibile"))
    with pytest.raises(SystemExit) as err:
        cli.main(["doctor"])
    assert err.value.code == 1
    assert "ERRORE" in capsys.readouterr().err

    with pytest.raises(SystemExit) as err:
        cli.main(["equity-history", "--window", "anno"])
    assert err.value.code == 2
    assert "invalid" in capsys.readouterr().err.lower()

    with pytest.raises(SystemExit) as err:
        cli.main(["paper-trades", "--db", str(tmp_path / "missing.sqlite")])
    assert "FILE NON TROVATO" in str(err.value)
    assert len(str(err.value)) > 20

    monkeypatch.setattr(session, "set_paused", boom(PermissionError, "sola lettura"))
    with pytest.raises(SystemExit) as err:
        cli.main(["resume", "--reason", "test"])
    assert err.value.code == 1
    assert "SOLA LETTURA" in capsys.readouterr().err

    calls = {"n": 0}

    def fake_run(command, **_kwargs):
        calls["n"] += 1
        return Namespace(returncode=1, stdout="1 failed, 0 passed\n", stderr="")

    monkeypatch.setattr("subprocess.run", fake_run)
    monkeypatch.setattr(cli, "REPORTS", tmp_path)
    with pytest.raises(SystemExit) as err:
        cli.main(["ci"])
    out = capsys.readouterr().out
    assert err.value.code == 1
    assert "FAILED" in out
    assert calls["n"] == 2


def test_approve_commands_handle_missing_corrupt_readonly_and_busy(monkeypatch, capsys, tmp_path):
    locks = _use_locks(monkeypatch, tmp_path)
    db = tmp_path / "proposals.sqlite"
    pid = _pending_proposal(db)
    monkeypatch.setattr(
        agent, "execute_approved",
        lambda proposal_id, **_k: {"proposal": {"status": "executed", "id": proposal_id},
                                   "reason": "eseguita nel test"},
    )
    cli.main(["agent-approve", str(pid), "--db", str(db)])
    out = capsys.readouterr().out
    assert "Fonte:" in out
    assert "executed" in out

    pid2 = _pending_proposal(db, pair="ETH/USDT")
    cli.main(["agent", "approve", str(pid2), "--db", str(db)])
    out = capsys.readouterr().out
    assert "executed" in out
    assert "Fonte:" in out

    with pytest.raises(SystemExit) as err:
        cli.main(["agent-approve", "1", "--db", str(tmp_path / "missing.sqlite")])
    assert err.value.code == 1
    assert "FILE PROPOSTE NON TROVATO" in capsys.readouterr().err

    bad = _corrupt_sqlite(tmp_path / "bad.sqlite")
    with pytest.raises(SystemExit) as err:
        cli.main(["agent-approve", "1", "--db", str(bad)])
    assert err.value.code == 1
    assert "FILE SQLITE DANNEGGIATO" in capsys.readouterr().err

    with pytest.raises(SystemExit) as err:
        cli.main(["agent-approve", str(pid), "--db", str(db)])
    assert err.value.code == 1
    assert "NON IN ATTESA" in capsys.readouterr().err

    busy_pid = _pending_proposal(db, pair="SOL/USDT")
    _hold_lock(locks, "approve")
    with pytest.raises(SystemExit) as err:
        cli.main(["agent-approve", str(busy_pid), "--db", str(db)])
    assert err.value.code == 1
    assert "in corso" in capsys.readouterr().err
    (locks / "approve.lock").unlink()

    ro_db = tmp_path / "ro_proposals.sqlite"
    ro_pid = _pending_proposal(ro_db)
    ro_db.chmod(stat.S_IREAD)
    try:
        with pytest.raises(SystemExit) as err:
            cli.main(["agent-approve", str(ro_pid), "--db", str(ro_db)])
        assert err.value.code == 1
        assert "SOLA LETTURA" in capsys.readouterr().err
    finally:
        ro_db.chmod(stat.S_IWRITE | stat.S_IREAD)

    reject_pid = _pending_proposal(db, pair="XRP/USDT")
    cli.main(["agent", "reject", str(reject_pid), "--db", str(db)])
    out = capsys.readouterr().out
    assert "rejected" in out
    with pytest.raises(SystemExit) as err:
        cli.main(["agent-reject", "1", "--db", str(tmp_path / "missing.sqlite")])
    assert err.value.code == 1
    assert "FILE PROPOSTE NON TROVATO" in capsys.readouterr().err


def test_forward_paper_cli_explains_output_and_fails_on_missing_cache(monkeypatch, capsys):
    def no_cache(*_args, **_kwargs):
        raise ValueError("no cached daily prices available")

    monkeypatch.setattr(forward, "record_once", no_cache)
    with pytest.raises(SystemExit) as err:
        cli.main(["forward-paper"])
    assert err.value.code == 1
    assert "DATI NON VALIDI" in capsys.readouterr().err

    row = {"date": "2026-12-15", "portfolio_value": 10000.0, "equity": 10000.0,
           "duplicate": True, "rebalance": False, "weights": {"SPY": 1.0},
           "asset_prices": {"SPY": 500.0}}
    monkeypatch.setattr(forward, "record_once", lambda *_a, **_k: row)
    cli.main(["forward-paper"])
    captured = capsys.readouterr()
    assert "spiegazione:" in captured.out
    assert forward.EXPLANATION in captured.out
    assert "Fonte:" in captured.err
    assert len(captured.out.splitlines()) >= 3


def test_audit_and_quality_pages_have_no_votes_below_four_after_block47():
    audit = quality_audit.build_audit()
    assert audit["mean_total"] > 16.13
    assert audit["count"] == 104
    below = [row for row in audit["items"] if min(row["scores"].values()) < 4]
    assert len(below) == 0
    assert len(audit["below_four"]) == 0
    report = quality_audit.render_markdown(audit)
    assert "Voci sotto 4 su almeno un criterio: **0**" in report
    assert "Nessuna funzione resta sotto 4" in report
    page = site_generator.render_qualita()
    assert "Nessuna funzione resta sotto 4" in page
    assert "Voci sotto 4 su almeno un criterio" in page
    assert len(audit["items"]) == 104
