"""Block 46: audit coverage, /qualita page, corrupt SQLite, busy port."""

from __future__ import annotations

import ast
import os
import socket
import sqlite3
from argparse import Namespace
from pathlib import Path

import pytest

from nottra_quant import cli, doctor, quality_audit, site_generator
from nottra_quant.sqlite_health import check_sqlite, corrupt_message

ROOT = Path(__file__).resolve().parents[1]


def _cli_names() -> list[str]:
    tree = ast.parse((ROOT / "nottra_quant" / "cli.py").read_text(encoding="utf-8"))
    names = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "add_parser" and node.args
                and isinstance(node.args[0], ast.Constant)):
            names.append(str(node.args[0].value))
    return list(dict.fromkeys(names))


def _corrupt_sqlite(path: Path) -> Path:
    path.write_bytes(b"SQLite format 3\x00" + b"\xff" * 4096)
    return path


def test_audit_covers_every_cli_command_and_page():
    audit = quality_audit.build_audit()
    names = {row["name"] for row in audit["items"]}
    for command in _cli_names():
        assert f"nottra-quant {command}" in names, command
    for page in ("Scanner", "Grafico", "Risultati", "Perché non l'85%", "Trasparenza",
                 "Come funziona", "Limiti", "Qualità"):
        assert any(page in name for name in names), page
    assert audit["count"] >= 100


def test_every_row_has_four_scores_and_four_proofs():
    audit = quality_audit.build_audit()
    for row in audit["items"]:
        assert set(row["scores"]) == {"A", "B", "C", "D"}
        assert all(1 <= value <= 5 for value in row["scores"].values())
        for key in ("A", "B", "C", "D"):
            assert row["proofs"][key].strip(), (row["name"], key)


def test_report_matches_the_generator():
    report = ROOT / "reports" / "audit-block46.md"
    assert report.exists()
    assert report.read_text(encoding="utf-8") == quality_audit.render_markdown()


def test_quality_page_has_every_row_and_proof():
    audit = quality_audit.build_audit()
    page = site_generator.render_qualita()
    assert "Qualità del progetto, funzione per funzione" in page
    assert str(audit["count"]) in page
    assert page.count("<details>") == audit["count"]
    assert "reports/audit-block46.md" in page
    assert 'href="qualita.html"' in site_generator.render_limiti()


def test_check_sqlite_reads_a_valid_file_and_finds_a_corrupt_one(tmp_path):
    good = tmp_path / "good.sqlite"
    connection = sqlite3.connect(good)
    connection.execute("create table t (x integer)")
    connection.commit()
    connection.close()
    assert check_sqlite(good)["ok"] is True
    bad = _corrupt_sqlite(tmp_path / "bad.sqlite")
    result = check_sqlite(bad)
    assert result["ok"] is False
    assert "bad.sqlite" in result["path"]
    message = corrupt_message(bad, result["reason"])
    assert "FILE SQLITE DANNEGGIATO" in message
    assert "NON e' stato modificato" in message
    assert "backup" in message


def test_weekly_refuses_a_corrupt_database(tmp_path):
    bad = _corrupt_sqlite(tmp_path / "decisions.sqlite")
    args = Namespace(
        auto=False, db=str(bad), learning=str(tmp_path / "learning.json"),
        walkforward=str(tmp_path / "walkforward.json"),
        out=str(tmp_path / "weekly.md"), days=7,
    )
    with pytest.raises(SystemExit) as error:
        cli.weekly(args)
    assert "FILE SQLITE DANNEGGIATO" in str(error.value)


def test_paper_trades_refuses_a_corrupt_or_missing_database(tmp_path):
    with pytest.raises(SystemExit) as missing:
        cli.paper_trades(str(tmp_path / "nope.sqlite"))
    assert "FILE NON TROVATO" in str(missing.value)
    bad = _corrupt_sqlite(tmp_path / "trades.sqlite")
    with pytest.raises(SystemExit) as corrupt:
        cli.paper_trades(str(bad))
    assert "FILE SQLITE DANNEGGIATO" in str(corrupt.value)


def test_doctor_reports_a_corrupt_database_with_a_fix(tmp_path):
    check = doctor.check_database("Test DB", tmp_path / "missing.sqlite")
    assert check.status == "ok"
    bad = _corrupt_sqlite(tmp_path / "broken.sqlite")
    check = doctor.check_database("Test DB", bad)
    assert check.status == "fail"
    assert "danneggiato" in check.detail
    assert "backup" in check.fix


def test_port_owner_names_the_process_with_a_real_listener():
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]
    try:
        owner = doctor.port_owner(port)
        note = doctor.port_busy_note(port)
    finally:
        listener.close()
    assert owner["port"] == port
    assert str(port) in note
    if os.name == "nt":
        assert owner["pid"] == os.getpid()
        assert owner["process"]
        assert str(owner["pid"]) in note
    else:
        assert owner["pid"] is None or owner["pid"] == os.getpid()


def test_dashboard_port_message_uses_the_real_number():
    note = doctor.port_busy_note(8787)
    assert "8787" in note
    assert "occupata" in note
