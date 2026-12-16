import argparse
from pathlib import Path

from nottra_quant.cli import scan_auto_cmd


def test_scan_auto_runs_twice_without_errors():
    args = argparse.Namespace(auto=True, cached=True, no_refresh=True, config=None, json=False)
    scan_auto_cmd(args)
    scan_auto_cmd(args)
    log_path = Path("reports") / "scan_auto.log"
    assert log_path.exists()
    text = log_path.read_text(encoding="utf-8")
    assert text.count(" OK ") >= 2
    assert " FAIL " not in text.split(" OK ")[-1]  # last run ok
    assert Path("reports/block51.json").exists()
    assert Path("site/index.html").exists()