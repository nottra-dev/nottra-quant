"""Block 54: real HTTP checks of the public pages, saved for /verifiche.

Run: ``python -m nottra_quant.verifiche --base https://site-jade-eight-50.vercel.app``

It fetches every public page (old and new, JSON and CSV included) with a real
HTTP request and writes ``reports/site_checks.json`` with the real status code
and the time of the check. The /verifiche page reads that file; if the file is
missing the page writes "non misurato" instead of showing made-up results.
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BASE = "https://site-jade-eight-50.vercel.app"
REPORT_PATH = ROOT / "reports" / "site_checks.json"

PUBLIC_PATHS: tuple[str, ...] = (
    "/",
    "/grafico",
    "/risultati",
    "/perche",
    "/trasparenza",
    "/come-funziona",
    "/limiti",
    "/qualita",
    "/confronto",
    "/robustezza",
    "/verifiche",
    "/en/",
    "/en/grafico",
    "/en/risultati",
    "/en/perche",
    "/en/trasparenza",
    "/en/come-funziona",
    "/en/limiti",
    "/en/qualita",
    "/en/confronto",
    "/en/robustezza",
    "/en/verifiche",
    "/scanner51.csv",
    "/scanner51.json",
    "/risultati.json",
)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        return None


def _default_fetch(url: str, timeout: float) -> tuple[int, int]:
    """Real GET request like curl -L; returns (status, bytes)."""
    req = urllib.request.Request(url, headers={"User-Agent": "nottra-quant-verifiche/54"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            return int(resp.status), len(resp.read())
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read()
        except OSError:
            body = b""
        return int(exc.code), len(body)


def run_site_checks(
    base_url: str = DEFAULT_BASE,
    *,
    paths: tuple[str, ...] | list[str] = PUBLIC_PATHS,
    timeout: float = 25.0,
    fetcher: Callable[[str, float], tuple[int, int]] | None = None,
    out_path: str | Path | None = None,
    command: str | None = None,
) -> dict[str, Any]:
    """Fetch each path once, keep real status codes, write the report file."""
    fetch = fetcher or _default_fetch
    base = base_url.rstrip("/")
    generated = datetime.now(UTC).isoformat()
    checks: list[dict[str, Any]] = []
    for path in paths:
        url = base + path
        started = time.perf_counter()
        try:
            status, size = fetch(url, timeout)
            error = ""
        except Exception as exc:  # noqa: BLE001 - the real error is written in the report
            status, size, error = 0, 0, f"{type(exc).__name__}: {exc}"
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 1)
        checks.append({
            "path": path,
            "url": url,
            "status": int(status),
            "ok": status == 200,
            "bytes": int(size),
            "elapsed_ms": elapsed_ms,
            "error": error,
        })
    payload = {
        "generated_at": generated,
        "base_url": base,
        "command": command or f"python -m nottra_quant.verifiche --base {base}",
        "rule": "dove un controllo manca è scritto non misurato",
        "total": len(checks),
        "ok": sum(1 for item in checks if item["ok"]),
        "failed": sum(1 for item in checks if not item["ok"]),
        "checks": checks,
    }
    target = Path(out_path) if out_path is not None else REPORT_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Controllo HTTP reale delle pagine pubbliche (Block 54)")
    parser.add_argument("--base", default=DEFAULT_BASE, help="URL di base del sito pubblicato")
    parser.add_argument("--timeout", type=float, default=25.0)
    args = parser.parse_args(argv)
    payload = run_site_checks(args.base, timeout=args.timeout)
    print(f"site-check: ok={payload['ok']}/{payload['total']} failed={payload['failed']} -> {REPORT_PATH}")
    for item in payload["checks"]:
        if not item["ok"]:
            print(f"  FAIL {item['status']} {item['url']} {item['error']}".rstrip())
    return 0 if payload["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
