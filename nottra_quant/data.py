"""Public market data: Coinbase Exchange candles, local cache, integrity checks.

No API keys are used. The Coinbase Exchange candles endpoint is public and
read-only. Kraken is not used for history: its public OHLC endpoint returns
only the last 720 candles for 1h, so a multi-year study is not possible without
downloading every trade. Coinbase returns ranges of 300 candles, which is
enough to page through several years.

Freqtrade reads the cached Feather files directly, so the downloader below
writes the same columns Freqtrade expects: date, open, high, low, close, volume.
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import requests

TIMEFRAME_MINUTES = {
    "1m": 1,
    "5m": 5,
    "15m": 15,
    "30m": 30,
    "1h": 60,
    "2h": 120,
    "4h": 240,
    "6h": 360,
    "12h": 720,
    "1d": 1440,
}

REQUIRED_COLUMNS = ["date", "open", "high", "low", "close", "volume"]
COINBASE_CANDLES = "https://api.exchange.coinbase.com/products/{product}/candles"
MAX_CANDLES_PER_REQUEST = 300
PRICE_EPS = 1e-9
REQUEST_PAUSE_SECONDS = 0.15


@dataclass
class IntegrityIssue:
    kind: str
    detail: str
    at: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class IntegrityReport:
    source: str
    pair: str
    timeframe: str
    candles: int
    first: str | None
    last: str | None
    expected_candles: int
    missing_candles: int
    ok: bool
    issues: list[IntegrityIssue] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "pair": self.pair,
            "timeframe": self.timeframe,
            "candles": self.candles,
            "first": self.first,
            "last": self.last,
            "expected_candles": self.expected_candles,
            "missing_candles": self.missing_candles,
            "ok": self.ok,
            "issues": [i.as_dict() for i in self.issues],
        }


def coinbase_product(pair: str) -> str:
    """Convert BTC/USDT to the Coinbase product id BTC-USDT."""
    return pair.upper().replace("/", "-")


def timeframe_delta(timeframe: str) -> pd.Timedelta:
    if timeframe not in TIMEFRAME_MINUTES:
        raise ValueError(f"unsupported timeframe: {timeframe}")
    return pd.Timedelta(minutes=TIMEFRAME_MINUTES[timeframe])


def normalize_candles(df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy with a UTC datetime date column and float OHLCV columns."""
    out = df.copy()
    for column in REQUIRED_COLUMNS:
        if column not in out.columns:
            raise ValueError(f"missing column: {column}")
    out["date"] = pd.to_datetime(out["date"], utc=True)
    for column in ["open", "high", "low", "close", "volume"]:
        out[column] = pd.to_numeric(out[column], errors="coerce").astype(float)
    return out[REQUIRED_COLUMNS]


def empty_frame() -> pd.DataFrame:
    return pd.DataFrame(columns=REQUIRED_COLUMNS)


def load_cached_ohlcv(path: Path) -> pd.DataFrame:
    """Load a Freqtrade OHLCV cache file (feather, json or json.gz)."""
    path = Path(path)
    if path.suffix == ".feather":
        df = pd.read_feather(path)
    elif path.suffix == ".json":
        df = pd.read_json(path)
    elif path.name.endswith(".json.gz"):
        df = pd.read_json(path, compression="gzip")
    else:
        raise ValueError(f"unsupported data file: {path.name}")
    return normalize_candles(df)


def check_integrity(
    df: pd.DataFrame, timeframe: str, source: str = "", pair: str = ""
) -> IntegrityReport:
    """Check duplicates, order, gaps and invalid values. Never repairs the data."""
    delta = timeframe_delta(timeframe)
    frame = normalize_candles(df)
    issues: list[IntegrityIssue] = []

    duplicated = int(frame["date"].duplicated().sum())
    if duplicated:
        issues.append(IntegrityIssue("duplicate", f"{duplicated} duplicated timestamps"))

    if not frame["date"].is_monotonic_increasing:
        issues.append(IntegrityIssue("order", "timestamps are not in ascending order"))

    if frame.empty:
        issues.append(IntegrityIssue("empty", "no candles"))
        return IntegrityReport(
            source=source,
            pair=pair,
            timeframe=timeframe,
            candles=0,
            first=None,
            last=None,
            expected_candles=0,
            missing_candles=0,
            ok=False,
            issues=issues,
        )

    for column in ["open", "high", "low", "close", "volume"]:
        invalid = frame[column].isna() | (frame[column] < 0)
        if column != "volume":
            invalid = frame[column].isna() | (frame[column] <= 0)
        count = int(invalid.sum())
        if count:
            issues.append(IntegrityIssue("invalid_value", f"{count} invalid {column} values"))

    broken_range = frame[(frame["high"] < frame["low"])]
    if len(broken_range):
        issues.append(
            IntegrityIssue(
                "invalid_range",
                f"{len(broken_range)} candles with high < low",
                str(broken_range["date"].iloc[0]),
            )
        )
    outside = frame[
        (frame["high"] + PRICE_EPS < frame[["open", "close"]].max(axis=1))
        | (frame["low"] - PRICE_EPS > frame[["open", "close"]].min(axis=1))
    ]
    if len(outside):
        issues.append(
            IntegrityIssue(
                "invalid_range",
                f"{len(outside)} candles where open/close is outside high/low",
                str(outside["date"].iloc[0]),
            )
        )

    unique = frame.drop_duplicates(subset="date").sort_values("date")
    expected = 0
    missing = 0
    if len(unique) > 1:
        span = unique["date"].iloc[-1] - unique["date"].iloc[0]
        expected = int(span / delta) + 1
        missing = max(0, expected - len(unique))
        gaps = unique["date"].diff().dropna()
        holes = gaps[gaps > delta]
        if missing:
            issues.append(
                IntegrityIssue(
                    "missing_candles",
                    f"{missing} missing candles in {len(unique)} rows",
                    str(holes.index[0]) if len(holes) else None,
                )
            )

    return IntegrityReport(
        source=source,
        pair=pair,
        timeframe=timeframe,
        candles=int(len(frame)),
        first=str(unique["date"].iloc[0]),
        last=str(unique["date"].iloc[-1]),
        expected_candles=expected,
        missing_candles=missing,
        ok=not issues,
        issues=issues,
    )


def _coinbase_request(
    product: str,
    timeframe: str,
    start: datetime,
    end: datetime,
    session: Any,
) -> pd.DataFrame:
    interval_seconds = TIMEFRAME_MINUTES[timeframe] * 60
    params = {
        "granularity": interval_seconds,
        "start": start.isoformat(),
        "end": end.isoformat(),
    }
    response = session.get(COINBASE_CANDLES.format(product=product), params=params, timeout=30)
    response.raise_for_status()
    rows = response.json()
    if not rows:
        return empty_frame()
    frame = pd.DataFrame(rows, columns=["time", "low", "high", "open", "close", "volume"])
    frame["date"] = pd.to_datetime(frame["time"], unit="s", utc=True)
    return normalize_candles(frame)


def coinbase_ohlc(
    pair: str = "BTC/USDT",
    timeframe: str = "1h",
    start: datetime | None = None,
    end: datetime | None = None,
    session: Any | None = None,
    pause: float = REQUEST_PAUSE_SECONDS,
) -> pd.DataFrame:
    """Fetch public candles in pages of 300 and return them oldest first."""
    if timeframe not in TIMEFRAME_MINUTES:
        raise ValueError(f"unsupported timeframe: {timeframe}")
    if start is None or end is None:
        raise ValueError("start and end are required")
    if start >= end:
        return empty_frame()
    http = session or requests
    product = coinbase_product(pair)
    step = timedelta(minutes=TIMEFRAME_MINUTES[timeframe] * MAX_CANDLES_PER_REQUEST)
    frames: list[pd.DataFrame] = []
    cursor = end
    while cursor > start:
        window_start = max(start, cursor - step)
        frames.append(_coinbase_request(product, timeframe, window_start, cursor, http))
        cursor = window_start
        if pause:
            time.sleep(pause)
    frames = [f for f in frames if not f.empty]
    if not frames:
        return empty_frame()
    merged = pd.concat(frames, ignore_index=True)
    merged = merged.drop_duplicates(subset="date").sort_values("date").reset_index(drop=True)
    return normalize_candles(merged)


def cache_path(data_dir: Path, pair: str, timeframe: str) -> Path:
    return Path(data_dir) / f"{pair.replace('/', '_')}-{timeframe}.feather"


def update_cache(
    pair: str,
    timeframe: str,
    start: datetime,
    end: datetime,
    data_dir: Path,
    session: Any | None = None,
) -> Path:
    """Download, merge with the existing cache and write a Freqtrade Feather file."""
    path = cache_path(data_dir, pair, timeframe)
    new = coinbase_ohlc(pair, timeframe, start, end, session=session)
    if path.exists():
        old = load_cached_ohlcv(path)
        merged = pd.concat([old, new], ignore_index=True)
    else:
        merged = new
    if merged.empty:
        raise RuntimeError(f"no candles returned for {pair} {timeframe}")
    merged = normalize_candles(merged)
    merged = merged.drop_duplicates(subset="date").sort_values("date").reset_index(drop=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    merged.to_feather(path, compression="lz4")
    return path


def buy_and_hold_return(df: pd.DataFrame, fee_rate: float = 0.001) -> float:
    """Return of one buy at the first open and one sell at the last close, net of fees."""
    if df.empty:
        return 0.0
    first = float(df["open"].iloc[0])
    last = float(df["close"].iloc[-1])
    entry = first * (1 + fee_rate)
    exit_price = last * (1 - fee_rate)
    return exit_price / entry - 1.0
