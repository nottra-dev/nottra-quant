"""Test data that must exist on any machine, including CI.

The candle cache and the Block 9 universe are local downloads (git-ignored,
Coinbase/Yahoo data must not be committed). Tests that read them used to pass
only on the author's machine and fail in GitHub CI with empty frames.

This conftest writes a small, clearly synthetic data set ONLY when the real
cache is missing, so the same tests run everywhere. Synthetic rows say so
in the manifest (`source: "synthetic test data (tests/conftest.py)"`).

- Universe: 9 assets, 2018-01-01..2021-12-31 daily closes, one random walk
  per asset with a slow cycle so MA200 signals fire both ways.
- Coinbase cache: BTC/ETH 1h feather files, 2019-01-01..2026-09-01 hourly,
  so resampled 4h frames and Block 8 windows have candles. Generated once;
  writing ~60k rows takes a second and is skipped when a real cache exists.
"""

from __future__ import annotations

import json
import math
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
UNIVERSE_DIR = ROOT / "user_data" / "universe"
DATA_DIR = ROOT / "user_data" / "data" / "coinbase"
ASSETS = ("BTC", "ETH", "SOL", "BNB", "XRP", "GOLD", "SILVER", "OIL", "SP500")
PRICES0 = {"BTC": 7000.0, "ETH": 140.0, "SOL": 10.0, "BNB": 6.0, "XRP": 0.7,
           "GOLD": 1300.0, "SILVER": 15.0, "OIL": 55.0, "SP500": 2800.0}


def _walk(seed: int, start_price: float, days: int, cycle_days: float) -> list[float]:
    rng = random.Random(seed)
    price = start_price
    out: list[float] = []
    for i in range(days):
        drift = math.sin(i / cycle_days * 2.0 * math.pi) * 0.004
        price = max(0.01, price * (1.0 + drift + rng.gauss(0.0, 0.012)))
        out.append(round(price, 4))
    return out


def _ensure_universe() -> None:
    if (UNIVERSE_DIR / "BTC.csv").exists() and (UNIVERSE_DIR / "manifest.json").exists():
        return
    UNIVERSE_DIR.mkdir(parents=True, exist_ok=True)
    start = datetime(2018, 1, 1, tzinfo=UTC)
    days = 1461  # 2018-01-01 .. 2021-12-31
    assets: dict[str, dict] = {}
    for k, name in enumerate(ASSETS):
        closes = _walk(9100 + k, PRICES0[name], days, cycle_days=180.0 + 30.0 * k)
        rows = [(start + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(days)]
        text = "date,close\n" + "\n".join(f"{d},{c}" for d, c in zip(rows, closes, strict=True)) + "\n"
        _atomic((UNIVERSE_DIR / f"{name}.csv"), text)
        assets[name] = {"file": f"{name}.csv", "rows": days, "first": rows[0], "last": rows[-1],
                        "ok": True, "source": "synthetic test data (tests/conftest.py)"}
    manifest = {"downloaded_at": "synthetic-test-data", "assets": assets}
    _atomic(UNIVERSE_DIR / "manifest.json", json.dumps(manifest, indent=2))


def _atomic(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _hourly(seed: int, start_price: float, hours: int) -> pd.DataFrame:
    rng = random.Random(seed)
    price = start_price
    rows: list[tuple] = []
    start = datetime(2019, 1, 1, tzinfo=UTC)
    for i in range(hours):
        drift = math.sin(i / (24.0 * 45.0) * 2.0 * math.pi) * 0.0012
        price = max(1.0, price * (1.0 + drift + rng.gauss(0.0, 0.0022)))
        open_ = price / (1.0 + rng.gauss(0.0, 0.0006))
        rows.append((start + timedelta(hours=i), round(open_, 4),
                     round(max(open_, price) * (1.0 + abs(rng.gauss(0.0, 0.0009))), 4),
                     round(min(open_, price) * (1.0 - abs(rng.gauss(0.0, 0.0009))), 4),
                     round(price, 4), round(rng.uniform(5.0, 80.0), 4)))
    frame = pd.DataFrame(rows, columns=["date", "open", "high", "low", "close", "volume"])
    frame["date"] = pd.to_datetime(frame["date"], utc=True)
    return frame


def _ensure_candles() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    hours = 24 * 365 * 7 + 24 * 240  # 2019-01-01 .. ~2026-09-01, covers Block 8 windows
    for slug, seed, p0 in (("BTC_USDT", 7101, 3600.0), ("ETH_USDT", 7102, 135.0)):
        path = DATA_DIR / f"{slug}-1h.feather"
        if path.exists():
            continue
        frame = _hourly(seed, p0, hours)
        tmp = path.with_suffix(".feather.tmp")
        frame.to_feather(tmp)
        tmp.replace(path)


_ensure_universe()
_ensure_candles()
