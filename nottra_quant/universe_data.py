"""Block 9 wider universe: daily closes from free public sources, no keys.

Crypto (BTC, ETH, SOL, BNB, XRP) comes from the public Coinbase candles API
already used by ``data.py``. Non-crypto assets (gold, silver, oil, S&P 500 futures/index) come from Yahoo
Finance's chart API (free, no key). Stooq was the first choice, but this
network answers 404 for every Stooq daily CSV URL (measured), so Yahoo is
the declared source and Stooq must not be named in the manifest. Every
download is saved locally as CSV with one row per
day, a UTC date, and a JSON manifest that states the source, the download
date and the row count. Nothing is invented: a failed download is reported
as failed in the manifest, never filled in.
"""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import requests

from .data import coinbase_ohlc, normalize_candles
from .files import atomic_write_json, atomic_write_text

ROOT = Path(__file__).resolve().parents[1]
UNIVERSE_DIR = ROOT / "user_data" / "universe"
MANIFEST_PATH = UNIVERSE_DIR / "manifest.json"

# Daily bars. Crypto uses the Coinbase product id; non-crypto uses Stooq tickers.
CRYPTO = {
    "BTC": "BTC/USD",
    "ETH": "ETH/USD",
    "SOL": "SOL/USD",
    "BNB": "BNB/USD",
    "XRP": "XRP/USD",
}
# Yahoo Finance chart API (free, no key). Tickers: gold futures (GC=F),
# silver futures (SI=F), crude oil futures (CL=F), S&P 500 index (^GSPC).
# Stooq was tried first in Block 9; this network answers 404 for every
# Stooq daily CSV URL, so Yahoo is the declared source instead.
STOOQ = {
    "GOLD": "GC=F",
    "SILVER": "SI=F",
    "OIL": "CL=F",
    "SP500": "^GSPC",
}
STOOQ_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?period1={start}&period2={end}&interval=1d"


def stooq_daily_close(ticker: str, session: Any = None, timeout: float = 30.0) -> pd.DataFrame:
    """One asset daily close from Yahoo Finance chart API. Returns date + close.

    The name is kept for call-site stability; the live source is Yahoo,
    declared in the manifest. Stooq daily CSV returns 404 from this
    network (measured in Block 9), so it must not be named as the source."""
    http = session or requests
    headers = {"User-Agent": "Mozilla/5.0 (nottra-quant research)"}
    end_ts = int(datetime.now(UTC).timestamp())
    start_ts = int(datetime(2016, 1, 1, tzinfo=UTC).timestamp())
    url = STOOQ_URL.format(ticker=ticker, start=start_ts, end=end_ts)
    response = http.get(url, timeout=timeout, headers=headers)
    response.raise_for_status()
    payload = response.json()
    result = payload.get("chart", {}).get("result") or []
    if not result:
        raise RuntimeError(f"empty Yahoo response for {ticker}: {payload.get('chart', {}).get('error')}")
    block = result[0]
    stamps = block.get("timestamp") or []
    closes = ((block.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
    frame = pd.DataFrame({"date": pd.to_datetime(stamps, unit="s", utc=True), "close": closes})
    frame["close"] = pd.to_numeric(frame["close"], errors="coerce")
    out = frame.dropna(subset=["close"]).sort_values("date").reset_index(drop=True)
    return out


def coinbase_daily_close(pair: str) -> pd.DataFrame:
    """One crypto daily close from Coinbase candles (granularity 1d), retried."""
    import time

    now = datetime.now(UTC)
    start = datetime(2018, 1, 1, tzinfo=UTC)
    last_exc: Exception | None = None
    for _attempt in range(3):
        try:
            frame = normalize_candles(coinbase_ohlc(pair, "1d", start, now, pause=0.05))
            if frame.empty:
                raise RuntimeError(f"no candles for {pair}")
            return frame[["date", "close"]].sort_values("date").reset_index(drop=True)
        except Exception as exc:  # noqa: BLE001 - retry a flaky network once or twice
            last_exc = exc
            time.sleep(2.0)
    raise RuntimeError(f"{pair}: {last_exc}")


def crypto_daily_close(symbol: str, pair: str) -> pd.DataFrame:
    """One crypto daily close from Coinbase candles (granularity 1d)."""
    return coinbase_daily_close(pair)


def _write_asset(name: str, frame: pd.DataFrame, universe_dir: Path | None = None) -> dict[str, Any]:
    base_dir = Path(universe_dir) if universe_dir is not None else UNIVERSE_DIR
    base_dir.mkdir(parents=True, exist_ok=True)
    path = base_dir / f"{name}.csv"
    rows = [
        {"date": pd.Timestamp(row["date"]).strftime("%Y-%m-%d"), "close": float(row["close"])}
        for _, row in frame.iterrows()
    ]
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=["date", "close"])
    writer.writeheader()
    writer.writerows(rows)
    atomic_write_text(path, buffer.getvalue())
    return {
        "file": path.name,
        "rows": len(rows),
        "first": rows[0]["date"] if rows else None,
        "last": rows[-1]["date"] if rows else None,
    }


def load_universe() -> dict[str, pd.DataFrame]:
    """All saved assets as {name: DataFrame[date, close]}. Missing files skipped."""
    out: dict[str, pd.DataFrame] = {}
    if not UNIVERSE_DIR.exists():
        return out
    for path in sorted(UNIVERSE_DIR.glob("*.csv")):
        frame = pd.read_csv(path, parse_dates=["date"])
        frame["date"] = pd.to_datetime(frame["date"], utc=True)
        out[path.stem] = frame.sort_values("date").reset_index(drop=True)
    return out


def download_universe(session: Any = None) -> dict[str, Any]:
    """Download every asset, save locally, write the manifest. Returns it."""
    downloaded_at = datetime.now(UTC).isoformat()
    manifest: dict[str, Any] = {"downloaded_at": downloaded_at, "assets": {}}
    for name, pair in CRYPTO.items():
        try:
            frame = crypto_daily_close(name, pair)
            info = _write_asset(name, frame)
            info.update({"source": "Coinbase Exchange candles API (public, no key)", "pair": pair, "ok": True})
        except Exception as exc:  # noqa: BLE001 - a failed asset is declared, not hidden
            info = {"source": "Coinbase Exchange candles API (public, no key)", "pair": pair,
                    "ok": False, "error": f"{exc.__class__.__name__}: {exc}"[:200]}
        manifest["assets"][name] = info
    for name, ticker in STOOQ.items():
        try:
            frame = stooq_daily_close(ticker, session=session)
            candidates = [ticker]
            if ticker.endswith(".us"):
                candidates.append(ticker[:-3])
            frame = None
            last_error = None
            for cand in candidates:
                try:
                    frame = stooq_daily_close(cand, session=session)
                    ticker_used = cand
                    break
                except Exception as exc:  # noqa: BLE001 - try the bare ticker too
                    last_error = exc
            if frame is None:
                raise RuntimeError(str(last_error)[:200])
            info = _write_asset(name, frame)
            info.update({    "source": "Yahoo Finance chart API (free, no key)", "ticker": ticker_used, "ok": True})
        except Exception as exc:  # noqa: BLE001
            info = {"source": "Yahoo Finance chart API (free, no key)", "ticker": ticker,
                    "ok": False, "error": f"{exc.__class__.__name__}: {exc}"[:200]}
        manifest["assets"][name] = info
    ok = sum(1 for a in manifest["assets"].values() if a.get("ok"))
    manifest["assets_ok"] = ok
    manifest["assets_total"] = len(manifest["assets"])
    atomic_write_json(MANIFEST_PATH, manifest)
    return manifest
