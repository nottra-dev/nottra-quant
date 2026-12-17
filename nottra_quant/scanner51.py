"""Block 51: the wide scanner with real numbers, history and quality score.

Every market followed so far (17) plus free Yahoo stocks and indices (12) is
read as daily OHLCV candles. Crypto comes from Coinbase Exchange public
candles; stocks, indices, ETFs and commodities come from the Yahoo Finance
chart API (free, no key). Indicators, signals and historical outcomes use
only closed daily candles; the live quote and its time are shown separately.

Rules (never a bare "buy"):
- R1_TREND_UP: price > SMA50 > SMA200, RSI 50..70, volume >= 1.2x mean 20;
- R2_PULLBACK_UP: price > SMA200, SMA50 > SMA200, price <= SMA20,
  RSI 35..55, volume >= 0.8x mean 20;
- R3_TREND_DOWN: price < SMA50 < SMA200, RSI 30..50, volume >= 1.2x mean 20.

Historical outcome of the same rule: last 30, 60 and 100 signals across all
markets, entry at the signal close, target +2% (long) or -2% (short) touched
by high/low inside 20 candles, otherwise exit at the 20th close. No costs.
If fewer than N closed signals exist the answer is "non misurato".

Quality score 0..100:
punteggio = 25% forza del trend (ADX) + 20% volume + 20% volatilita
+ 20% regime + 15% costo. Each part is 0..100 and visible; if one part is
not measured the total is "non misurato".

Coherence with the anti-loss engine: every real signal is evaluated with the
same six-rule engine (cost, regime, portfolio stop, loss streak, sizing).
Only a signal that passes every rule is "ingresso valido"; otherwise it is
"scartato" and names the rule that stopped it.

The latest run and the run history are written to runtime files under
``paper/scanner51/`` so the last run stays visible after a restart.
"""
from __future__ import annotations

import json
import math
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import requests

from . import antiloss
from .data import coinbase_ohlc
from .files import atomic_write_json, atomic_write_text
from .indicators import adx_series, atr_series, rsi_series, sma_series

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "configs" / "scanner51.json"
CACHE_DIR = ROOT / "user_data" / "scanner51"
META_PATH = CACHE_DIR / "meta.json"
REPORT_JSON = ROOT / "reports" / "block51.json"
REPORT_MD = ROOT / "reports" / "block51.md"
RUNTIME_DIR = ROOT / "paper" / "scanner51"
LATEST_PATH = RUNTIME_DIR / "latest.json"
HISTORY_PATH = RUNTIME_DIR / "history.jsonl"
YAHOO_URL = (
    "https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
    "?period1={start}&period2={end}&interval=1d"
)
COINBASE_TICKER_URL = "https://api.exchange.coinbase.com/products/{product}/ticker"
COINBASE_CANDLES_URL = (
    "https://api.exchange.coinbase.com/products/{product}/candles?granularity=86400"
)
OHLCV_COLUMNS = ["open", "high", "low", "close", "volume"]

RULE_DEFS: tuple[dict[str, Any], ...] = (
    {
        "id": "R1_TREND_UP",
        "label": "R1 - trend rialzista con volume",
        "direction": "long",
        "direction_label": "rialzista",
        "description": (
            "prezzo sopra media 50, media 50 sopra media 200, RSI 14 tra 50 e 70, "
            "volume almeno 1,2 volte la media 20 precedenti"
        ),
    },
    {
        "id": "R2_PULLBACK_UP",
        "label": "R2 - ritorno sulla media 20 in trend rialzista",
        "direction": "long",
        "direction_label": "rialzista",
        "description": (
            "prezzo sopra media 200, media 50 sopra media 200, prezzo sotto o sulla "
            "media 20, RSI 14 tra 35 e 55, volume almeno 0,8 volte la media 20 precedenti"
        ),
    },
    {
        "id": "R3_TREND_DOWN",
        "label": "R3 - trend ribassista con volume",
        "direction": "short",
        "direction_label": "ribassista",
        "description": (
            "prezzo sotto media 50, media 50 sotto media 200, RSI 14 tra 30 e 50, "
            "volume almeno 1,2 volte la media 20 precedenti"
        ),
    },
)
RULE_IDS = tuple(rule["id"] for rule in RULE_DEFS)
RULE_BY_ID = {rule["id"]: rule for rule in RULE_DEFS}

DEFAULT_CONFIG: dict[str, Any] = {
    "cache_max_age_s": 300,
    "refresh_max_age_s": 300,
    "min_candles": 210,
    "stale_days_crypto": 3,
    "stale_days_other": 7,
    "target_pct": 2.0,
    "horizon_bars": 20,
    "history_windows": [30, 60, 100],
    "score_weights": {"trend": 25, "volume": 20, "volatility": 20, "regime": 20, "cost": 15},
    "score_formula": (
        "punteggio = 25% forza del trend + 20% volume + 20% volatilita + "
        "20% regime + 15% costo; ogni componente va da 0 a 100; se una "
        "componente non e' misurata il punteggio e' non misurato"
    ),
    "request_gap_s": 0.12,
    "instruments": [],
}

_REFRESH_LOCK = threading.Lock()


def _utc(value: datetime | str | None = None) -> datetime:
    if value is None:
        return datetime.now(UTC)
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    """Load the declared scanner configuration; bad JSON falls back to defaults."""
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    target = Path(path) if path is not None else CONFIG_PATH
    if target.exists():
        try:
            stored = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(stored, dict):
                for key, value in stored.items():
                    if key in cfg:
                        cfg[key] = value
        except (OSError, ValueError):
            pass
    weights = cfg.get("score_weights") or {}
    if not isinstance(weights, dict) or set(weights) != {"trend", "volume", "volatility", "regime", "cost"}:
        cfg["score_weights"] = dict(DEFAULT_CONFIG["score_weights"])
    elif abs(sum(float(v) for v in weights.values()) - 100.0) > 1e-6:
        raise ValueError("score_weights must sum to 100")
    return cfg


def _finite(value: Any) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _round(value: Any, digits: int = 4) -> float | None:
    number = _finite(value)
    return None if number is None else round(number, digits)


def _fmt_num(value: Any, digits: int = 2) -> str:
    number = _finite(value)
    if number is None:
        return "non misurato"
    return f"{number:.{digits}f}".replace(".", ",")


def _fmt_signed(value: Any, digits: int = 2) -> str:
    number = _finite(value)
    if number is None:
        return "non misurato"
    return f"{number:+.{digits}f}".replace(".", ",")


def clamp01(value: float) -> float:
    """Clamp a number into the closed 0..1 interval."""
    return max(0.0, min(1.0, float(value)))


def instrument_map(cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Declared instruments keyed by symbol."""
    return {str(item["symbol"]): item for item in cfg.get("instruments") or []}


def _http_json(
    http: Any, url: str, *, headers: dict[str, str] | None = None, timeout: float = 15.0
) -> Any:
    """One GET returning JSON; HTTP errors raise a clean exception without secrets."""
    response = http.get(url, headers=headers, timeout=timeout)
    status = getattr(response, "status_code", 200)
    if status is not None and int(status) >= 400:
        raise RuntimeError(f"HTTP {int(status)}")
    return response.json()


def fetch_yahoo_ohlcv(
    inst: dict[str, Any],
    session: Any = None,
    start: datetime | None = None,
    end: datetime | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Fetch daily OHLCV from the free Yahoo Finance chart API plus quote time."""
    http = session or requests
    now = _utc(end)
    begin = _utc(start) if start is not None else _utc("2016-01-01T00:00:00+00:00")
    url = YAHOO_URL.format(
        ticker=requests.utils.quote(str(inst["ticker"]), safe=""),
        start=int(begin.timestamp()),
        end=int(now.timestamp()),
    )
    payload = _http_json(
        http, url, headers={"User-Agent": "Mozilla/5.0 (nottra-quant research)"}
    )
    result = (payload.get("chart") or {}).get("result") or []
    if not result:
        raise RuntimeError(f"yahoo: empty response for {inst['symbol']}")
    block = result[0]
    stamps = block.get("timestamp") or []
    quote = (((block.get("indicators") or {}).get("quote") or [{}])[0]) or {}
    frame = pd.DataFrame(
        {
            "date": pd.to_datetime(stamps, unit="s", utc=True),
            "open": quote.get("open") or [],
            "high": quote.get("high") or [],
            "low": quote.get("low") or [],
            "close": quote.get("close") or [],
            "volume": quote.get("volume") or [],
        }
    )
    if len(frame) == 0:
        raise RuntimeError(f"yahoo: no candles for {inst['symbol']}")
    for column in OHLCV_COLUMNS:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame = frame.dropna(subset=["close"]).sort_values("date").reset_index(drop=True)
    if len(frame) == 0:
        raise RuntimeError(f"yahoo: no valid closes for {inst['symbol']}")
    meta = block.get("meta") or {}
    price = _finite(meta.get("regularMarketPrice"))
    quote_ts = meta.get("regularMarketTime")
    price_at = None
    if quote_ts is not None:
        try:
            price_at = pd.to_datetime(float(quote_ts), unit="s", utc=True).isoformat()
        except (TypeError, ValueError):
            price_at = None
    if price is None or price <= 0:
        price = float(frame["close"].iloc[-1])
    if price_at is None:
        price_at = pd.Timestamp(frame["date"].iloc[-1]).isoformat()
    info = {
        "price": round(float(price), 8),
        "price_at": str(price_at),
        "quote_source": "Yahoo Finance meta regularMarketPrice/regularMarketTime",
        "exchange": meta.get("exchangeName") or meta.get("fullExchangeName"),
    }
    return frame[["date", *OHLCV_COLUMNS]], info


def fetch_coinbase_ohlcv(
    inst: dict[str, Any],
    session: Any = None,
    start: datetime | None = None,
    end: datetime | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Fetch daily OHLCV from public Coinbase Exchange candles plus live ticker."""
    http = session or requests
    now = _utc(end)
    begin = _utc(start) if start is not None else _utc("2018-01-01T00:00:00+00:00")
    pair = str(inst["ticker"])
    frame = coinbase_ohlc(pair, "1d", begin, now, session=session, pause=0.05)
    if frame is None or len(frame) == 0:
        raise RuntimeError(f"coinbase: no candles for {inst['symbol']}")
    frame = frame.copy()
    frame["date"] = pd.to_datetime(frame["date"], utc=True)
    for column in OHLCV_COLUMNS:
        if column not in frame.columns:
            frame[column] = np.nan
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame = frame.dropna(subset=["close"]).sort_values("date").reset_index(drop=True)
    if len(frame) == 0:
        raise RuntimeError(f"coinbase: no valid closes for {inst['symbol']}")
    price: float | None = None
    price_at: str | None = None
    try:
        ticker_payload = _http_json(
            http,
            COINBASE_TICKER_URL.format(product=requests.utils.quote(pair, safe="")),
            timeout=10.0,
        )
        price = _finite(ticker_payload.get("price"))
        raw_time = ticker_payload.get("time")
        if raw_time:
            price_at = _utc(raw_time).isoformat()
    except Exception:  # noqa: BLE001 - ticker is optional; last candle stays declared
        price = None
        price_at = None
    if price is None or price <= 0:
        price = float(frame["close"].iloc[-1])
        price_at = pd.Timestamp(frame["date"].iloc[-1]).isoformat()
    info = {
        "price": round(float(price), 8),
        "price_at": str(price_at),
        "quote_source": "Coinbase Exchange ticker / ultima candela",
    }
    return frame[["date", *OHLCV_COLUMNS]], info


def fetch_instrument(
    inst: dict[str, Any],
    session: Any = None,
    start: datetime | None = None,
    end: datetime | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Fetch one declared market from its free provider."""
    if inst.get("provider") == "coinbase":
        return fetch_coinbase_ohlcv(inst, session=session, start=start, end=end)
    return fetch_yahoo_ohlcv(inst, session=session, start=start, end=end)


def _read_cache_csv(path: Path) -> pd.DataFrame | None:
    """Read one local OHLCV cache CSV; missing or corrupt file returns None."""
    if not path.exists():
        return None
    try:
        frame = pd.read_csv(path, parse_dates=["date"])
        if frame.empty or "date" not in frame.columns:
            return None
        frame["date"] = pd.to_datetime(frame["date"], utc=True)
        for column in OHLCV_COLUMNS:
            if column not in frame.columns:
                frame[column] = np.nan
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
        return frame[["date", *OHLCV_COLUMNS]].sort_values("date").drop_duplicates("date").reset_index(drop=True)
    except (OSError, ValueError, KeyError):
        return None


def _write_cache_csv(path: Path, frame: pd.DataFrame) -> None:
    out = frame[["date", *OHLCV_COLUMNS]].copy()
    out["date"] = pd.to_datetime(out["date"], utc=True).dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    text = out.to_csv(index=False).replace("\r\n", "\n")
    atomic_write_text(path, text)


def load_meta(path: str | Path | None = None) -> dict[str, Any]:
    """Read the fetch metadata file; absent or corrupt returns empty structure."""
    target = Path(path) if path is not None else META_PATH
    if not target.exists():
        return {"assets": {}, "sources": []}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"assets": {}, "sources": []}
    if not isinstance(data, dict):
        return {"assets": {}, "sources": []}
    data.setdefault("assets", {})
    data.setdefault("sources", [])
    return data


def _source_summary(assets_meta: dict[str, Any], instruments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[str, dict[str, Any]] = {}
    for inst in instruments:
        provider = str(inst.get("provider") or "yahoo")
        group = groups.setdefault(
            provider,
            {
                "provider": provider,
                "label": str(inst.get("source_label") or provider),
                "url_base": str(inst.get("source_url") or ""),
                "ok": 0,
                "failed": 0,
                "cache": 0,
                "last_ok_at": None,
                "last_error": None,
                "markets": [],
            },
        )
        group["markets"].append(str(inst["symbol"]))
        meta = assets_meta.get(str(inst["symbol"])) or {}
        if meta.get("ok"):
            group["ok"] += 1
            if meta.get("fetched_at"):
                group["last_ok_at"] = max(
                    [x for x in (group["last_ok_at"], meta["fetched_at"]) if x]
                )
        elif meta.get("error"):
            group["failed"] += 1
            group["last_error"] = str(meta.get("error"))
            if meta.get("fallback_cache"):
                group["cache"] += 1
    rows = []
    for group in groups.values():
        if group["ok"] > 0 and group["failed"] == 0:
            status = "ok"
        elif group["ok"] > 0:
            status = "degradata"
        elif group["cache"] > 0:
            status = "cache"
        else:
            status = "giu"
        rows.append({**group, "status": status})
    return rows


def refresh_data(
    cfg: dict[str, Any],
    cache_dir: str | Path | None = None,
    meta_path: str | Path | None = None,
    session: Any = None,
    instruments: list[dict[str, Any]] | None = None,
    now: datetime | str | None = None,
) -> dict[str, Any]:
    """Fetch each market from its free source, merge with cache, declare failures.

    A failed source with an existing cache falls back to the cache and says
    so in the row and in the source status. A failed source without cache is
    recorded with ok=False; the scanner then shows "non misurato".
    """
    stamp = _utc(now)
    base = Path(cache_dir) if cache_dir is not None else CACHE_DIR
    base.mkdir(parents=True, exist_ok=True)
    meta_file = Path(meta_path) if meta_path is not None else (base / "meta.json")
    meta = load_meta(meta_file)
    assets_meta: dict[str, Any] = dict(meta.get("assets") or {})
    wanted = instruments if instruments is not None else list(cfg.get("instruments") or [])
    gap = float(cfg.get("request_gap_s", 0.12))
    last_call = 0.0
    for inst in wanted:
        symbol = str(inst["symbol"])
        path = base / f"{symbol}.csv"
        old = _read_cache_csv(path)
        old_meta = dict(assets_meta.get(symbol) or {})
        start: datetime | None = None
        if old is not None and len(old):
            start = pd.Timestamp(old["date"].iloc[-1]).to_pydatetime() - timedelta(days=5)
        wait = gap - (time.monotonic() - last_call)
        if wait > 0 and last_call > 0:
            time.sleep(wait)
        try:
            fresh, quote = fetch_instrument(inst, session=session, start=start, end=stamp)
            merged = fresh
            if old is not None and len(old):
                merged = (
                    pd.concat([old, fresh], ignore_index=True)
                    .drop_duplicates(subset=["date"], keep="last")
                    .sort_values("date")
                    .reset_index(drop=True)
                )
            _write_cache_csv(path, merged)
            assets_meta[symbol] = {
                "ok": True,
                "fallback_cache": False,
                "error": None,
                "rows": int(len(merged)),
                "first": pd.Timestamp(merged["date"].iloc[0]).isoformat(),
                "last": pd.Timestamp(merged["date"].iloc[-1]).isoformat(),
                "price": quote.get("price"),
                "price_at": quote.get("price_at"),
                "quote_source": quote.get("quote_source"),
                "source": str(inst.get("source_label") or inst.get("provider")),
                "source_url": str(inst.get("source_url") or ""),
                "source_status": "ok",
                "fetched_at": stamp.isoformat(),
            }
        except Exception as exc:  # noqa: BLE001 - source down is declared, never hidden
            error = f"{exc.__class__.__name__}: {exc}"[:240]
            if old is not None and len(old):
                price = _finite(old_meta.get("price"))
                price_at = old_meta.get("price_at")
                if price is None or price <= 0:
                    price = float(old["close"].dropna().iloc[-1])
                    price_at = pd.Timestamp(old["date"].iloc[-1]).isoformat()
                assets_meta[symbol] = {
                    "ok": False,
                    "fallback_cache": True,
                    "error": error,
                    "rows": int(len(old)),
                    "first": pd.Timestamp(old["date"].iloc[0]).isoformat(),
                    "last": pd.Timestamp(old["date"].iloc[-1]).isoformat(),
                    "price": round(float(price), 8),
                    "price_at": price_at,
                    "quote_source": "cache locale: fonte non raggiungibile",
                    "source": str(inst.get("source_label") or inst.get("provider")),
                    "source_url": str(inst.get("source_url") or ""),
                    "source_status": "fonte giu: uso cache",
                    "fetched_at": old_meta.get("fetched_at"),
                }
            else:
                assets_meta[symbol] = {
                    "ok": False,
                    "fallback_cache": False,
                    "error": error,
                    "rows": 0,
                    "first": None,
                    "last": None,
                    "price": None,
                    "price_at": None,
                    "quote_source": None,
                    "source": str(inst.get("source_label") or inst.get("provider")),
                    "source_url": str(inst.get("source_url") or ""),
                    "source_status": "fonte giu",
                    "fetched_at": stamp.isoformat(),
                }
        last_call = time.monotonic()
    result = {
        "updated_at": stamp.isoformat(),
        "assets": assets_meta,
        "sources": _source_summary(assets_meta, wanted),
    }
    atomic_write_json(meta_file, result)
    return result


def load_frames(cfg: dict[str, Any], cache_dir: str | Path | None = None) -> dict[str, pd.DataFrame]:
    """Load all cached OHLCV frames declared in the config; bad files are skipped."""
    base = Path(cache_dir) if cache_dir is not None else CACHE_DIR
    frames: dict[str, pd.DataFrame] = {}
    for inst in cfg.get("instruments") or []:
        symbol = str(inst["symbol"])
        frame = _read_cache_csv(base / f"{symbol}.csv")
        if frame is not None and len(frame):
            frames[symbol] = frame
    return frames


def closed_frame(frame: pd.DataFrame, now: datetime | str | None = None) -> pd.DataFrame:
    """Return OHLCV sorted by date, dropping an in-progress daily candle.

    A bar dated today (UTC) or younger than 12 hours is not closed yet, so
    indicators and signals use the last closed daily session only.
    """
    if frame is None or len(frame) == 0:
        return pd.DataFrame(columns=["date", *OHLCV_COLUMNS])
    stamp = _utc(now)
    df = frame.copy()
    df["date"] = pd.to_datetime(df["date"], utc=True)
    df = df.sort_values("date").drop_duplicates(subset=["date"]).reset_index(drop=True)
    if len(df):
        last_date = pd.Timestamp(df["date"].iloc[-1])
        age_s = (pd.Timestamp(stamp) - last_date).total_seconds()
        if last_date.date() == pd.Timestamp(stamp).date() or age_s < 12 * 3600:
            df = df.iloc[:-1].reset_index(drop=True)
    return df


def has_ohlcv(frame: pd.DataFrame | None) -> bool:
    """True when the frame carries the columns needed by indicators and rules."""
    return frame is not None and len(frame) > 0 and all(c in frame.columns for c in OHLCV_COLUMNS)


def add_indicators(frame: pd.DataFrame) -> pd.DataFrame:
    """Trailing indicators per closed daily candle: SMA, RSI, ATR, ADX, volume."""
    df = frame.copy()
    close = pd.to_numeric(df["close"], errors="coerce")
    df["sma20"] = sma_series(close, 20)
    df["sma50"] = sma_series(close, 50)
    df["sma200"] = sma_series(close, 200)
    df["rsi"] = rsi_series(close, 14)
    df["atr"] = atr_series(df, 14)
    df["adx"] = adx_series(df, 14)
    with np.errstate(divide="ignore", invalid="ignore"):
        df["atr_pct"] = df["atr"] / close * 100.0
        df["ma20_pct"] = (close / df["sma20"] - 1.0) * 100.0
        df["ma50_pct"] = (close / df["sma50"] - 1.0) * 100.0
        df["ma200_pct"] = (close / df["sma200"] - 1.0) * 100.0
        df["range_pct"] = (df["high"] - df["low"]) / close * 100.0
        volume = pd.to_numeric(df["volume"], errors="coerce")
        df["vol_mean20"] = volume.shift(1).rolling(20, min_periods=20).mean()
        df["vol_ratio"] = volume / df["vol_mean20"].where(df["vol_mean20"] > 0)
        rets = close.pct_change()
        df["vol20_pct"] = (
            rets.rolling(20, min_periods=10).std(ddof=1) * math.sqrt(252) * 100.0
        )
    return df


def rule_conditions(df: pd.DataFrame) -> dict[str, pd.Series]:
    """Boolean series for every declared rule, trailing only, NaN -> False."""
    empty = pd.Series(False, index=df.index, dtype=bool)
    if len(df) == 0:
        return {rid: empty.copy() for rid in RULE_IDS}
    close = df["close"]
    conditions = {
        "R1_TREND_UP": (
            (close > df["sma50"])
            & (df["sma50"] > df["sma200"])
            & (df["rsi"] >= 50.0)
            & (df["rsi"] <= 70.0)
            & (df["vol_ratio"] >= 1.2)
        ),
        "R2_PULLBACK_UP": (
            (close > df["sma200"])
            & (df["sma50"] > df["sma200"])
            & (close <= df["sma20"])
            & (df["rsi"] >= 35.0)
            & (df["rsi"] <= 55.0)
            & (df["vol_ratio"] >= 0.8)
        ),
        "R3_TREND_DOWN": (
            (close < df["sma50"])
            & (df["sma50"] < df["sma200"])
            & (df["rsi"] >= 30.0)
            & (df["rsi"] <= 50.0)
            & (df["vol_ratio"] >= 1.2)
        ),
    }
    return {rule_id: cond.fillna(False) for rule_id, cond in conditions.items()}


def outcome_after(
    df: pd.DataFrame, idx: int, direction: str, target_pct: float, horizon_bars: int
) -> dict[str, Any] | None:
    """Forward outcome of a signal at bar idx: target touched or exit at horizon."""
    if idx < 0 or idx + horizon_bars >= len(df):
        return None
    entry = _finite(df["close"].iloc[idx])
    if entry is None or entry <= 0:
        return None
    forward = df.iloc[idx + 1 : idx + 1 + horizon_bars]
    if len(forward) < horizon_bars:
        return None
    if direction == "short":
        target = entry * (1.0 - target_pct / 100.0)
        lows = pd.to_numeric(forward["low"], errors="coerce").to_numpy(dtype=float)
        hits = [k for k, value in enumerate(lows) if math.isfinite(value) and value <= target]
        if hits:
            return {"hit": True, "gain_pct": round(target_pct, 4), "time_bars": hits[0] + 1}
        closes = pd.to_numeric(forward["close"], errors="coerce").dropna()
        if len(closes) == 0:
            return None
        exit_price = float(closes.iloc[-1])
        gain = (entry - exit_price) / entry * 100.0
    else:
        target = entry * (1.0 + target_pct / 100.0)
        highs = pd.to_numeric(forward["high"], errors="coerce").to_numpy(dtype=float)
        hits = [k for k, value in enumerate(highs) if math.isfinite(value) and value >= target]
        if hits:
            return {"hit": True, "gain_pct": round(target_pct, 4), "time_bars": hits[0] + 1}
        closes = pd.to_numeric(forward["close"], errors="coerce").dropna()
        if len(closes) == 0:
            return None
        exit_price = float(closes.iloc[-1])
        gain = (exit_price / entry - 1.0) * 100.0
    return {"hit": False, "gain_pct": round(gain, 4), "time_bars": horizon_bars}


def _window_stats(records: list[dict[str, Any]], window: int) -> dict[str, Any]:
    if len(records) < window:
        return {
            "window": window,
            "measured": False,
            "status": "non misurato",
            "evaluated": len(records),
            "target_hit_count": None,
            "target_hit_pct": None,
            "avg_gain_pct": None,
            "avg_time_bars": None,
            "reason": f"non misurato: {len(records)} segnali chiusi disponibili, servono {window}",
        }
    sample = records[-window:]
    hits = sum(1 for item in sample if item["hit"])
    gains = [float(item["gain_pct"]) for item in sample]
    times = [float(item["time_bars"]) for item in sample]
    return {
        "window": window,
        "measured": True,
        "status": "misurato",
        "evaluated": window,
        "target_hit_count": hits,
        "target_hit_pct": round(hits / window * 100.0, 2),
        "avg_gain_pct": round(sum(gains) / window, 4),
        "avg_time_bars": round(sum(times) / window, 2),
        "first_signal_at": sample[0]["date"],
        "last_signal_at": sample[-1]["date"],
        "reason": None,
    }


def evaluate_histories(
    frames: dict[str, pd.DataFrame],
    cfg: dict[str, Any],
    now: datetime | str | None = None,
) -> dict[str, Any]:
    """Last 30/60/100 closed signals of each rule and their target outcomes."""
    stamp = _utc(now)
    target = float(cfg.get("target_pct", 2.0))
    horizon = int(cfg.get("horizon_bars", 20))
    windows = [int(w) for w in (cfg.get("history_windows") or [30, 60, 100])]
    min_candles = int(cfg.get("min_candles", 210))
    records: dict[str, list[dict[str, Any]]] = {rid: [] for rid in RULE_IDS}
    for symbol, raw in sorted(frames.items()):
        if raw is None or len(raw) == 0 or not has_ohlcv(raw):
            continue
        df = closed_frame(raw, now=stamp)
        if len(df) < min_candles:
            continue
        ind = add_indicators(df)
        conds = rule_conditions(ind)
        for rid in RULE_IDS:
            direction = str(RULE_BY_ID[rid]["direction"])
            for idx in np.flatnonzero(conds[rid].to_numpy(dtype=bool)):
                outcome = outcome_after(df, int(idx), direction, target, horizon)
                if outcome is None:
                    continue
                records[rid].append(
                    {
                        "asset": symbol,
                        "date": pd.Timestamp(df["date"].iloc[int(idx)]).isoformat(),
                        "hit": bool(outcome["hit"]),
                        "gain_pct": outcome["gain_pct"],
                        "time_bars": outcome["time_bars"],
                    }
                )
    history: dict[str, Any] = {}
    for rid in RULE_IDS:
        rows = sorted(records[rid], key=lambda item: (item["date"], item["asset"]))
        rule = RULE_BY_ID[rid]
        history[rid] = {
            "rule": rid,
            "label": rule["label"],
            "direction": rule["direction"],
            "direction_label": rule["direction_label"],
            "target_pct": target,
            "horizon_bars": horizon,
            "total_closed": len(rows),
            "windows": {str(window): _window_stats(rows, window) for window in windows},
        }
    return history


def _component(
    key: str,
    label: str,
    weight: float,
    value: float | None,
    raw: Any,
    formula: str,
    detail: str,
) -> dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "weight": weight,
        "weight_pct": weight,
        "value": None if value is None else round(value, 1),
        "measured": value is not None,
        "raw": raw,
        "formula": formula,
        "detail": detail,
    }


def quality_components(
    *,
    adx: float | None,
    rel_volume: float | None,
    vol20_pct: float | None,
    regime: dict[str, Any],
    atr_pct: float | None,
    cost_threshold_pct: float | None,
    total_cost_pct: float | None,
    cost_multiple: float | None,
    weights: dict[str, Any],
) -> dict[str, Any]:
    """Compute the five visible 0..100 components and their weighted total."""
    adx_v = _finite(adx)
    trend = None if adx_v is None else clamp01((adx_v - 10.0) / 30.0) * 100.0
    rel_v = _finite(rel_volume)
    volume = None if rel_v is None else clamp01((rel_v - 0.5) / 1.5) * 100.0
    vol_v = _finite(vol20_pct)
    volatility = None if vol_v is None else clamp01((80.0 - vol_v) / 60.0) * 100.0
    regime_available = bool(regime.get("available"))
    if not regime_available:
        regime_score = None
        regime_detail = str(regime.get("reason") or "regime non misurato")
    else:
        if regime.get("flat"):
            regime_score = 0.0
        elif regime.get("unstable"):
            regime_score = 50.0
        else:
            regime_score = 100.0
        regime_detail = (
            f"regime {regime.get('label')}: ADX {_fmt_num(regime.get('adx'), 1)}, "
            f"range {_fmt_num(regime.get('range_pct'), 2)}%, ATR {_fmt_num(regime.get('atr_pct'), 2)}%"
        )
    atr_v = _finite(atr_pct)
    threshold = _finite(cost_threshold_pct)
    cost = None
    if atr_v is not None and threshold is not None and threshold > 0:
        cost = clamp01((atr_v / threshold - 1.0) / 2.0) * 100.0
    cost_detail = (
        f"movimento atteso (ATR) {_fmt_num(atr_v, 2)}% contro soglia costo "
        f"{_fmt_num(threshold, 4)}% ({_fmt_num(cost_multiple, 0)} x costo totale "
        f"{_fmt_num(total_cost_pct, 4)}%); a 1x soglia 0, a 3x soglia 100"
    )
    comps = {
        "trend": _component(
            "trend",
            "Forza del trend",
            float(weights.get("trend", 25)),
            trend,
            _round(adx_v, 2),
            "ADX 14: 10 o meno = 0, 40 o piu' = 100, lineare in mezzo",
            "ADX 14 " + _fmt_num(adx_v, 1) + (" (non misurato)" if adx_v is None else ""),
        ),
        "volume": _component(
            "volume",
            "Volume",
            float(weights.get("volume", 20)),
            volume,
            _round(rel_v, 3),
            "volume relativo (ultima seduta / media 20 precedenti): 0,5x = 0, 2,0x = 100, lineare in mezzo",
            "volume " + _fmt_num(rel_v, 2) + " volte la media 20",
        ),
        "volatility": _component(
            "volatility",
            "Volatilita'",
            float(weights.get("volatility", 20)),
            volatility,
            _round(vol_v, 2),
            "volatilita' annualizzata 20 sedute: 20% o meno = 100, 80% o piu' = 0, lineare in mezzo",
            "volatilita' 20 sedute " + _fmt_num(vol_v, 1) + "% annualizzata",
        ),
        "regime": _component(
            "regime",
            "Regime",
            float(weights.get("regime", 20)),
            regime_score,
            str(regime.get("label") or "non misurato"),
            "regime: in movimento = 100, instabile = 50, piatto = 0",
            regime_detail,
        ),
        "cost": _component(
            "cost",
            "Costo",
            float(weights.get("cost", 15)),
            cost,
            _round(atr_v, 4),
            "movimento atteso (ATR%) contro soglia costo (3 x costo totale): 1x soglia = 0, 3x soglia = 100",
            cost_detail,
        ),
    }
    missing = [key for key, comp in comps.items() if not comp["measured"]]
    total = None
    if not missing:
        weight_sum = sum(float(comp["weight"]) for comp in comps.values()) or 100.0
        total = round(
            sum(float(comp["weight"]) * float(comp["value"]) for comp in comps.values())
            / weight_sum,
            1,
        )
    return {
        "total": total,
        "measured": total is not None,
        "components": comps,
        "missing": missing,
        "formula": (
            "punteggio = 25% forza del trend (ADX) + 20% volume + 20% volatilita' + "
            "20% regime + 15% costo; ogni parte 0..100"
        ),
    }


def _rule_reason(rule_id: str, ind: pd.Series) -> str:
    rsi = _fmt_num(ind.get("rsi"), 1)
    ma50 = _fmt_signed(ind.get("ma50_pct"), 1)
    ma200 = _fmt_signed(ind.get("ma200_pct"), 1)
    ma20 = _fmt_signed(ind.get("ma20_pct"), 1)
    volume = _fmt_num(ind.get("vol_ratio"), 2)
    if rule_id == "R1_TREND_UP":
        return (
            f"RSI {rsi}; prezzo {ma50}% rispetto alla media 50; prezzo {ma200}% "
            f"rispetto alla media 200; media 50 sopra media 200; volume {volume} "
            "volte la media 20"
        )
    if rule_id == "R2_PULLBACK_UP":
        return (
            f"RSI {rsi}; prezzo {ma20}% rispetto alla media 20; prezzo {ma200}% "
            f"rispetto alla media 200; media 50 sopra media 200; volume {volume} "
            "volte la media 20"
        )
    return (
        f"RSI {rsi}; prezzo {ma50}% rispetto alla media 50; prezzo {ma200}% "
        f"rispetto alla media 200; media 50 sotto media 200; volume {volume} "
        "volte la media 20"
    )


def _no_signal_reason(ind: pd.Series) -> str:
    parts = [
        f"RSI {_fmt_num(ind.get('rsi'), 1)}",
        f"prezzo {_fmt_signed(ind.get('ma50_pct'), 1)}% rispetto alla media 50",
        f"prezzo {_fmt_signed(ind.get('ma200_pct'), 1)}% rispetto alla media 200",
    ]
    if _finite(ind.get("vol_ratio")) is None:
        parts.append("volume non misurato (media 20 non calcolabile)")
    else:
        parts.append(f"volume {_fmt_num(ind.get('vol_ratio'), 2)} volte la media 20")
    parts.append("nessuna regola soddisfatta")
    return "; ".join(parts)


def _blank_row(inst: dict[str, Any], status: str, reason: str) -> dict[str, Any]:
    source_label = str(inst.get("source_label") or inst.get("provider") or "fonte non dichiarata")
    return {
        "asset": str(inst["symbol"]),
        "name": str(inst.get("name") or inst["symbol"]),
        "kind": str(inst.get("kind") or "altro"),
        "currency": str(inst.get("currency") or "USD"),
        "provider": str(inst.get("provider") or ""),
        "ticker": str(inst.get("ticker") or ""),
        "source": source_label,
        "source_url": str(inst.get("source_url") or ""),
        "price": None,
        "price_at": None,
        "change_pct": None,
        "data_at": None,
        "data_status": status,
        "stale": False,
        "candles": 0,
        "signal": "non misurato",
        "direction": "nessuna",
        "rule": "nessuna",
        "rule_label": "Dato non misurato",
        "reason": reason,
        "reason_numbers": reason,
        "indicators": {},
        "score": None,
        "score_measured": False,
        "score_missing": ["tutte"],
        "score_formula": "",
        "components": {},
        "entry_status": "non misurato",
        "cost_ok": None,
        "cost_check": None,
        "blocked_by": None,
        "blocked_rule_label": None,
        "blocked_reason": None,
        "anti_loss": None,
        "spark": [],
    }


def scan_market(
    inst: dict[str, Any],
    frame: pd.DataFrame | None,
    asset_meta: dict[str, Any] | None,
    *,
    cfg: dict[str, Any],
    antiloss_cfg: antiloss.AntiLossConfig,
    antiloss_state: antiloss.AntiLossState,
    now: datetime | str | None = None,
) -> dict[str, Any]:
    """Build one market row: price, time, change, signal, score and engine status."""
    stamp = _utc(now)
    meta = dict(asset_meta or {})
    source_label = str(inst.get("source_label") or inst.get("provider") or "fonte non dichiarata")
    symbol = str(inst["symbol"])
    if frame is None or len(frame) == 0:
        error = meta.get("error")
        reason = (
            f"dati mancanti: fonte giu o cache assente ({error})"
            if error
            else "dati mancanti: nessuna candela in cache"
        )
        row = _blank_row(inst, "dati mancanti", reason)
        row["source_status"] = str(meta.get("source_status") or "fonte giu")
        return row
    if not has_ohlcv(frame):
        return _blank_row(inst, "dati incompleti", "dati incompleti: colonne OHLCV mancanti")
    closed = closed_frame(frame, now=stamp)
    min_candles = int(cfg.get("min_candles", 210))
    if len(closed) < min_candles:
        row = _blank_row(
            inst,
            "candele insufficienti",
            f"candele insufficienti: {len(closed)} chiuse, servono almeno {min_candles}",
        )
        row["candles"] = int(len(closed))
        source_status = str(meta.get("source_status") or "ok")
        row["source_status"] = source_status
        if len(closed):
            row["data_at"] = pd.Timestamp(closed["date"].iloc[-1]).isoformat()
            row["price"] = _round(closed["close"].iloc[-1], 8)
            row["price_at"] = row["data_at"]
        return row
    ind = add_indicators(closed)
    last = ind.iloc[-1]
    last_date = pd.Timestamp(closed["date"].iloc[-1])
    max_age_days = float(
        cfg.get("stale_days_crypto", 3)
        if inst.get("kind") == "crypto"
        else cfg.get("stale_days_other", 7)
    )
    age_days = (pd.Timestamp(stamp) - last_date).total_seconds() / 86400.0
    stale = age_days > max_age_days
    data_status = "dato fermo" if stale else "ok"
    # Live quote when present; change is measured against the last closed close.
    quote_price = _finite(meta.get("price"))
    live_quote = quote_price is not None and quote_price > 0 and meta.get("price_at")
    last_close = _finite(last.get("close"))
    if live_quote:
        price = float(quote_price)
        price_at = str(meta.get("price_at"))
        change_pct = (
            round((price / last_close - 1.0) * 100.0, 4)
            if last_close and last_close > 0
            else None
        )
    else:
        prev_close = _finite(closed["close"].iloc[-2]) if len(closed) >= 2 else None
        price = last_close
        price_at = last_date.isoformat()
        change_pct = (
            round((last_close / prev_close - 1.0) * 100.0, 4)
            if last_close and prev_close and prev_close > 0
            else None
        )
    conditions = rule_conditions(ind)
    triggered = next(
        (rid for rid in RULE_IDS if bool(conditions[rid].iloc[-1])), None
    )
    if triggered is not None:
        rule = RULE_BY_ID[triggered]
        direction = str(rule["direction"])
        signal = str(rule["direction_label"])
        rule_id = triggered
        rule_label = str(rule["label"])
        reason = _rule_reason(triggered, last)
    else:
        direction = "nessuna"
        signal = "nessun segnale"
        rule_id = "nessuna"
        rule_label = "Nessuna regola soddisfatta"
        reason = _no_signal_reason(last)
    adx_v = _finite(last.get("adx"))
    atr_v = _finite(last.get("atr_pct"))
    range_v = _finite(last.get("range_pct"))
    rel_v = _finite(last.get("vol_ratio"))
    vol20_pct = _finite(last.get("vol20_pct"))
    regime = antiloss.regime_decision(
        adx=adx_v,
        range_pct=range_v,
        atr_pct=atr_v,
        cfg=antiloss_cfg,
        source=source_label,
        candle=last_date.isoformat(),
    )
    costs = antiloss.total_cost_breakdown(antiloss_cfg)
    cost_check = antiloss.check_cost(atr_v, antiloss_cfg)
    quality = quality_components(
        adx=adx_v,
        rel_volume=rel_v,
        vol20_pct=vol20_pct,
        regime=regime,
        atr_pct=atr_v,
        cost_threshold_pct=costs.get("threshold_pct"),
        total_cost_pct=costs.get("total_cost_pct"),
        cost_multiple=costs.get("multiple"),
        weights=cfg.get("score_weights") or DEFAULT_CONFIG["score_weights"],
    )
    indicators = {
        "rsi14": _round(last.get("rsi"), 2),
        "sma20": _round(last.get("sma20"), 4),
        "sma50": _round(last.get("sma50"), 4),
        "sma200": _round(last.get("sma200"), 4),
        "ma20_pct": _round(last.get("ma20_pct"), 2),
        "ma50_pct": _round(last.get("ma50_pct"), 2),
        "ma200_pct": _round(last.get("ma200_pct"), 2),
        "adx14": _round(adx_v, 2),
        "atr_pct": _round(atr_v, 3),
        "range_pct": _round(range_v, 3),
        "volume_ratio": _round(rel_v, 3),
        "volume_mean20": _round(last.get("vol_mean20"), 2),
        "volatility_20d_pct": _round(vol20_pct, 2),
        "close": _round(last_close, 6),
    }
    anti_loss = None
    entry_status = "nessun segnale"
    blocked_by = None
    blocked_rule_label = None
    blocked_reason = None
    if triggered is not None:
        state_copy = antiloss.AntiLossState(**antiloss_state.as_dict())
        equity = float(antiloss_state.last_equity) if antiloss_state.last_equity > 0 else 1000.0
        evaluation = antiloss.evaluate_entry(
            equity=equity,
            entry=float(price or 0.0),
            atr_pct=atr_v,
            adx=adx_v,
            range_pct=range_v,
            now=stamp,
            state=state_copy,
            cfg=antiloss_cfg,
            expected_move_pct=atr_v,
            source=source_label,
        )
        anti_loss = {
            "allowed": bool(evaluation["allowed"]),
            "blocked_by": evaluation["blocked_by"],
            "rule_label": evaluation["rule_label"],
            "reason": evaluation["reason"],
            "checks": [
                {"rule": item["rule"], "label": item["label"], "ok": item["ok"], "reason": item["reason"]}
                for item in evaluation["checks"]
            ],
        }
        if stale:
            entry_status = "scartato"
            blocked_by = "stale_data"
            blocked_rule_label = "Dato fermo/non aggiornato"
            blocked_reason = (
                f"ultima candela chiusa di {_fmt_num(age_days, 1)} giorni fa, "
                f"limite {_fmt_num(max_age_days, 0)} giorni"
            )
        elif evaluation["allowed"]:
            entry_status = "ingresso valido"
        else:
            entry_status = "scartato"
            blocked_by = evaluation["blocked_by"]
            blocked_rule_label = evaluation["rule_label"]
            blocked_reason = evaluation["reason"]
    spark = [
        {"t": pd.Timestamp(row["date"]).isoformat(), "c": _round(row["close"], 6)}
        for _, row in closed.tail(60).iterrows()
    ]
    source_status = str(meta.get("source_status") or ("ok" if meta.get("ok") else "cache locale"))
    return {
        "asset": symbol,
        "name": str(inst.get("name") or symbol),
        "kind": str(inst.get("kind") or "altro"),
        "currency": str(inst.get("currency") or "USD"),
        "provider": str(inst.get("provider") or ""),
        "ticker": str(inst.get("ticker") or ""),
        "source": str(meta.get("source") or source_label),
        "source_url": str(meta.get("source_url") or inst.get("source_url") or ""),
        "source_status": source_status,
        "source_error": meta.get("error"),
        "fetched_at": meta.get("fetched_at"),
        "price": _round(price, 8),
        "price_at": price_at,
        "change_pct": change_pct,
        "data_at": last_date.isoformat(),
        "data_status": data_status,
        "stale": bool(stale),
        "candles": int(len(closed)),
        "signal": signal,
        "direction": direction,
        "rule": rule_id,
        "rule_label": rule_label,
        "reason": reason,
        "reason_numbers": reason,
        "indicators": indicators,
        "score": quality["total"],
        "score_measured": bool(quality["measured"]),
        "score_missing": quality["missing"],
        "score_formula": quality["formula"],
        "components": quality["components"],
        "entry_status": entry_status,
        "cost_ok": bool(cost_check.get("ok")),
        "cost_check": {
            "ok": bool(cost_check.get("ok")),
            "expected_move_pct": cost_check.get("expected_move_pct"),
            "cost_pct": cost_check.get("cost_pct"),
            "threshold_pct": cost_check.get("threshold_pct"),
            "reason": cost_check.get("reason"),
        },
        "blocked_by": blocked_by,
        "blocked_rule_label": blocked_rule_label,
        "blocked_reason": blocked_reason,
        "anti_loss": anti_loss,
        "regime": regime,
        "spark": spark,
    }


def _summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    measured_scores = [float(r["score"]) for r in rows if r.get("score") is not None]
    counts = {
        "mercati": len(rows),
        "punteggio_misurato": len(measured_scores),
        "ingressi_validi": sum(1 for r in rows if r.get("entry_status") == "ingresso valido"),
        "scartati": sum(1 for r in rows if r.get("entry_status") == "scartato"),
        "nessun_segnale": sum(1 for r in rows if r.get("entry_status") == "nessun segnale"),
        "non_misurato": sum(1 for r in rows if r.get("entry_status") == "non misurato"),
        "dato_fermo": sum(1 for r in rows if r.get("stale")),
    }
    return {
        **counts,
        "punteggio_medio": round(sum(measured_scores) / len(measured_scores), 1) if measured_scores else None,
        "copertura_punteggio_pct": round(len(measured_scores) / len(rows) * 100.0, 1) if rows else 0.0,
    }


def _fallback_sources(cfg: dict[str, Any], rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    assets_meta = {}
    for row in rows:
        assets_meta[row["asset"]] = {
            "ok": row.get("source_status") in ("ok", "cache locale"),
            "error": row.get("source_error") if row.get("data_status") == "dati mancanti" else None,
            "fetched_at": row.get("fetched_at"),
        }
    return _source_summary(assets_meta, list(cfg.get("instruments") or []))


def scan_universe(
    frames: dict[str, pd.DataFrame],
    meta: dict[str, Any] | None,
    cfg: dict[str, Any],
    antiloss_cfg: antiloss.AntiLossConfig,
    antiloss_state: antiloss.AntiLossState,
    *,
    now: datetime | str | None = None,
    data_mode: str = "cache",
) -> dict[str, Any]:
    """Pure scan over given frames; returns the full Block 51 report."""
    stamp = _utc(now)
    meta_payload = meta or {}
    meta_assets = meta_payload.get("assets") or {}
    histories = evaluate_histories(frames, cfg, now=stamp)
    rows = []
    for inst in cfg.get("instruments") or []:
        symbol = str(inst["symbol"])
        row = scan_market(
            inst,
            frames.get(symbol),
            meta_assets.get(symbol) or {},
            cfg=cfg,
            antiloss_cfg=antiloss_cfg,
            antiloss_state=antiloss_state,
            now=stamp,
        )
        if row.get("rule") in histories:
            row["rule_history"] = histories[row["rule"]]
        else:
            row["rule_history"] = None
        rows.append(row)
    rows.sort(
        key=lambda r: (
            0 if r.get("score") is not None else 1,
            -(float(r["score"]) if r.get("score") is not None else 0.0),
            str(r["asset"]),
        )
    )
    sources = meta_payload.get("sources") or _fallback_sources(cfg, rows)
    dates = []
    for frame in frames.values():
        if frame is not None and len(frame) and "date" in frame.columns:
            dates.extend([pd.Timestamp(frame["date"].min()), pd.Timestamp(frame["date"].max())])
    data_period = {
        "first": min(dates).isoformat() if dates else None,
        "last": max(dates).isoformat() if dates else None,
        "markets_with_data": int(sum(1 for r in rows if r.get("candles", 0) >= int(cfg.get("min_candles", 210)))),
    }
    summary = _summary(rows)
    rules = []
    for rule in RULE_DEFS:
        rid = rule["id"]
        rules.append(
            {
                **rule,
                "history": histories[rid],
                "signals_now": sum(1 for row in rows if row.get("rule") == rid),
            }
        )
    return {
        "block": 51,
        "available": True,
        "generated_at": stamp.isoformat(),
        "data_mode": data_mode,
        "config": {
            "min_candles": int(cfg.get("min_candles", 210)),
            "target_pct": float(cfg.get("target_pct", 2.0)),
            "horizon_bars": int(cfg.get("horizon_bars", 20)),
            "history_windows": list(cfg.get("history_windows") or [30, 60, 100]),
            "score_weights": cfg.get("score_weights") or DEFAULT_CONFIG["score_weights"],
            "score_formula": cfg.get("score_formula") or DEFAULT_CONFIG["score_formula"],
            "stale_days_crypto": cfg.get("stale_days_crypto", 3),
            "stale_days_other": cfg.get("stale_days_other", 7),
            "refresh_max_age_s": cfg.get("refresh_max_age_s", 300),
        },
        "data_period": data_period,
        "rules": rules,
        "history": histories,
        "sources": sources,
        "summary": summary,
        "rows": rows,
    }


def scan_from_cache(
    cfg: dict[str, Any] | None = None,
    cache_dir: str | Path | None = None,
    meta_path: str | Path | None = None,
    antiloss_cfg_path: str | Path | None = None,
    antiloss_state_path: str | Path | None = None,
    *,
    now: datetime | str | None = None,
) -> dict[str, Any]:
    """Scan local cached data without touching the network."""
    active_cfg = cfg or load_config()
    frames = load_frames(active_cfg, cache_dir=cache_dir)
    meta_file = Path(meta_path) if meta_path is not None else (
        (Path(cache_dir) / "meta.json") if cache_dir is not None else META_PATH
    )
    meta = load_meta(meta_file)
    anti_cfg = antiloss.load_config(antiloss_cfg_path)
    anti_state = antiloss.load_state(antiloss_state_path)
    return scan_universe(
        frames, meta, active_cfg, anti_cfg, anti_state, now=now, data_mode="cache"
    )


def _run_summary(report: dict[str, Any]) -> dict[str, Any]:
    summary = report.get("summary") or {}
    return {
        "generated_at": report.get("generated_at"),
        "data_mode": report.get("data_mode"),
        "markets": summary.get("mercati"),
        "valid_entries": summary.get("ingressi_validi"),
        "discarded": summary.get("scartati"),
        "no_signal": summary.get("nessun_segnale"),
        "not_measured": summary.get("non_misurato"),
        "avg_score": summary.get("punteggio_medio"),
    }


def append_history(entry: dict[str, Any], path: str | Path | None = None) -> Path:
    """Append one run summary line to the runtime JSONL history."""
    target = Path(path) if path is not None else HISTORY_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    if target.exists():
        try:
            lines = target.read_text(encoding="utf-8").splitlines()
        except OSError:
            lines = []
    lines.append(json.dumps(entry, ensure_ascii=False, default=str))
    lines = [line for line in lines if line.strip()][-200:]
    atomic_write_text(target, "\n".join(lines) + "\n")
    return target


def load_runtime_history(path: str | Path | None = None, limit: int = 20) -> list[dict[str, Any]]:
    """Read the last runtime run summaries; bad lines are skipped."""
    target = Path(path) if path is not None else HISTORY_PATH
    if not target.exists():
        return []
    out: list[dict[str, Any]] = []
    try:
        lines = target.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    for line in lines[-limit:]:
        try:
            item = json.loads(line)
            if isinstance(item, dict):
                out.append(item)
        except ValueError:
            continue
    return out


def render_markdown51(report: dict[str, Any]) -> str:
    """Italian markdown report for Block 51."""
    summary = report.get("summary") or {}
    lines = [
        "# Block 51 - Scanner largo: mercati, motivi, esito storico e punteggio",
        "",
        f"Generato: {report.get('generated_at')} (modo: {report.get('data_mode')}).",
        f"Mercati: {summary.get('mercati')}; ingressi validi: {summary.get('ingressi_validi')}; "
        f"scartati: {summary.get('scartati')}; nessun segnale: {summary.get('nessun_segnale')}; "
        f"non misurato: {summary.get('non_misurato')}; punteggio misurato per "
        f"{summary.get('punteggio_misurato')} mercati (medio {summary.get('punteggio_medio')}).",
        "",
        "Dati: Coinbase Exchange candele pubbliche 1g per le crypto; Yahoo Finance chart API "
        "(pubblica, senza chiave) candele 1g per indici, azioni, ETF e materie prime. "
        "Indicatori e regole usano l'ultima candela giornaliera chiusa; prezzo e ora sono "
        "l'ultima quotazione disponibile. Nessun segnale e' un consiglio: solo fatti.",
        "",
        "## Regole e motivi",
        "",
    ]
    for rule in report.get("rules") or []:
        lines.append(f"- **{rule['label']}** ({rule['id']}, {rule['direction_label']}): {rule['description']}.")
    lines += ["", "## Punteggio qualita'", "", str((report.get("config") or {}).get("score_formula") or "")]
    lines += ["", "## Esito storico per regola (ultimi 30, 60, 100 segnali, target +2% / -2%, 20 sedute)", ""]
    for item in (report.get("history") or {}).values():
        stats = item.get("windows") or {}
        parts = []
        for window in ("30", "60", "100"):
            stat = stats.get(window) or {}
            if stat.get("measured"):
                parts.append(
                    f"{window}: target {stat['target_hit_count']}/{stat['evaluated']} "
                    f"({stat['target_hit_pct']}%), guadagno medio {stat['avg_gain_pct']}%, "
                    f"tempo medio {stat['avg_time_bars']} sedute"
                )
            else:
                parts.append(f"{window}: non misurato")
        lines.append(f"- {item.get('label')}: " + "; ".join(parts) + ".")
    lines += ["", "## Mercati", "", "| Mercato | Prezzo e ora | Variazione | Segnale | Regola | Punteggio | Esito motore | Fonte |", "|---|---|---|---|---|---|---|---|"]
    for row in report.get("rows") or []:
        price_at = f"{row.get('price')} @ {row.get('price_at')}" if row.get("price") is not None else "non misurato"
        change = f"{row['change_pct']}%" if row.get("change_pct") is not None else "non misurato"
        score = row.get("score") if row.get("score") is not None else "non misurato"
        status = row.get("entry_status")
        if row.get("blocked_rule_label"):
            status = f"{status}: {row['blocked_rule_label']}"
        lines.append(
            f"| {row['asset']} | {price_at} | {change} | {row['signal']} | {row['rule']} | {score} | "
            f"{status} | {row.get('source')} |"
        )
    lines += ["", "## Motivi con numeri veri (tutti i mercati)", ""]
    for row in report.get("rows") or []:
        lines.append(f"- **{row['asset']}**: {row['reason']}")
    lines += ["", "## Come si calcola il punteggio", "", "```", str(report.get("config", {}).get("score_formula") or ""), "```", ""]
    for key, label, formula in (
        ("trend", "forza del trend", "ADX 14: 10 o meno = 0, 40 o piu' = 100, lineare in mezzo"),
        ("volume", "volume", "volume relativo: 0,5x = 0, 2,0x = 100, lineare in mezzo"),
        ("volatility", "volatilita'", "volatilita' annualizzata 20 sedute: 20% o meno = 100, 80% o piu' = 0"),
        ("regime", "regime", "in movimento = 100, instabile = 50, piatto = 0"),
        ("cost", "costo", "ATR% contro soglia costo: 1x soglia = 0, 3x soglia = 100"),
    ):
        lines.append(f"- {label} ({key}, peso {report.get('config', {}).get('score_weights', {}).get(key, '')}): {formula}.")
    return "\n".join(lines) + "\n"


def run_and_store51(
    *,
    cached_only: bool = False,
    refresh: bool = True,
    config_path: str | Path | None = None,
    cache_dir: str | Path | None = None,
    meta_path: str | Path | None = None,
    report_json: str | Path | None = None,
    report_md: str | Path | None = None,
    runtime_dir: str | Path | None = None,
    previous_json: str | Path | None = None,
    antiloss_cfg_path: str | Path | None = None,
    antiloss_state_path: str | Path | None = None,
    now: datetime | str | None = None,
    session: Any = None,
) -> dict[str, Any]:
    """Refresh (unless cached_only), scan, write report and runtime latest/history.

    Block 54: before overwriting, the old full scan (if it has rows and a
    different generated_at) is saved as reports/block51_previous.json and
    runtime previous.json, so the next build shows the real change.
    """
    started = time.monotonic()
    stamp = _utc(now)
    cfg = load_config(config_path)
    base = Path(cache_dir) if cache_dir is not None else CACHE_DIR
    meta_file = Path(meta_path) if meta_path is not None else base / "meta.json"
    do_refresh = bool(refresh and not cached_only)
    if do_refresh:
        refresh_data(cfg, cache_dir=base, meta_path=meta_file, session=session, now=stamp)
    frames = load_frames(cfg, cache_dir=base)
    meta = load_meta(meta_file)
    anti_cfg = antiloss.load_config(antiloss_cfg_path)
    anti_state = antiloss.load_state(antiloss_state_path)
    report = scan_universe(
        frames, meta, cfg, anti_cfg, anti_state, now=stamp,
        data_mode="rete" if do_refresh else "cache",
    )
    report["elapsed_s"] = round(time.monotonic() - started, 2)
    out_json = Path(report_json) if report_json is not None else REPORT_JSON
    out_md = Path(report_md) if report_md is not None else REPORT_MD
    runtime = Path(runtime_dir) if runtime_dir is not None else RUNTIME_DIR
    prev_file = Path(previous_json) if previous_json is not None else out_json.with_name("block51_previous.json")
    old_scan = _read_report_file(runtime / "latest.json") or _read_report_file(out_json)
    if (
        old_scan
        and old_scan.get("rows")
        and old_scan.get("generated_at") != report.get("generated_at")
    ):
        atomic_write_json(prev_file, old_scan)
        atomic_write_json(runtime / "previous.json", old_scan)
    atomic_write_json(out_json, report)
    atomic_write_text(out_md, render_markdown51(report))
    atomic_write_json(runtime / "latest.json", report)
    append_history(_run_summary(report), runtime / "history.jsonl")
    report["runtime_history_count"] = len(load_runtime_history(runtime / "history.jsonl"))
    return report


def _read_report_file(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def load_latest51(
    report_json: str | Path | None = None,
    runtime_latest: str | Path | None = None,
    history_path: str | Path | None = None,
) -> dict[str, Any]:
    """Dashboard payload: runtime latest first, then committed report."""
    latest_file = Path(runtime_latest) if runtime_latest is not None else LATEST_PATH
    report_file = Path(report_json) if report_json is not None else REPORT_JSON
    data = _read_report_file(latest_file)
    source_file = str(latest_file)
    if data is None:
        data = _read_report_file(report_file)
        source_file = str(report_file)
    if data is None:
        return {
            "available": False,
            "reason": "scanner Block 51 non ancora eseguito: lancia nottra-quant scan51",
        }
    hist_path = Path(history_path) if history_path is not None else HISTORY_PATH
    runtime_history = load_runtime_history(hist_path, limit=20)
    from .scanner_diff import NO_PREVIOUS_REASON, build_diff

    prev_file = report_file.with_name("block51_previous.json")
    prev_data = _read_report_file(prev_file)
    prev_source = "reports/block51_previous.json"
    if prev_data is None:
        rt_prev = latest_file.with_name("previous.json")
        prev_data = _read_report_file(rt_prev)
        prev_source = str(rt_prev).replace("\\", "/")
    if prev_data is None:
        diff = {
            "available": False,
            "reason": NO_PREVIOUS_REASON,
            "current_generated_at": data.get("generated_at") or "non misurato",
            "previous_generated_at": "non misurato",
            "source_current": str(report_file).replace("\\", "/"),
            "source_previous": prev_source,
            "counts": {},
            "added": [], "removed": [], "score_changes": [], "signal_changes": [], "entry_changes": [],
        }
    else:
        diff = build_diff(data, prev_data, current_source=str(source_file).replace("\\", "/"), previous_source=prev_source)
    return {
        **data,
        "available": True,
        "source_file": source_file,
        "runtime_history": runtime_history,
        "runtime_history_count": len(runtime_history),
        "diff": diff,
    }


def ensure_fresh51(
    *,
    auto: bool = False,
    force: bool = False,
    config_path: str | Path | None = None,
    cache_dir: str | Path | None = None,
    meta_path: str | Path | None = None,
    report_json: str | Path | None = None,
    report_md: str | Path | None = None,
    runtime_dir: str | Path | None = None,
    anti_loss_cfg_path: str | Path | None = None,
    anti_loss_state_path: str | Path | None = None,
    session: Any = None,
    now: datetime | str | None = None,
) -> dict[str, Any]:
    """Refresh automatically when the latest run is older than refresh_max_age_s."""
    cfg = load_config(config_path)
    latest = load_latest51(report_json, (Path(runtime_dir) / "latest.json") if runtime_dir is not None else LATEST_PATH,
                           (Path(runtime_dir) / "history.jsonl") if runtime_dir is not None else HISTORY_PATH)
    due = force
    if auto and not due:
        stamp = _utc(now)
        age_s: float | None = None
        if latest.get("generated_at"):
            try:
                age_s = (stamp - _utc(latest["generated_at"])).total_seconds()
            except (TypeError, ValueError):
                age_s = None
        if age_s is None or age_s >= float(cfg.get("refresh_max_age_s", 300)):
            due = True
    if not due:
        return latest
    lock_acquired = _REFRESH_LOCK.acquire(blocking=False)
    if not lock_acquired:
        return latest
    try:
        refreshed = run_and_store51(
            cached_only=False,
            refresh=True,
            config_path=config_path,
            cache_dir=cache_dir,
            meta_path=meta_path,
            report_json=report_json,
            report_md=report_md,
            runtime_dir=runtime_dir,
            antiloss_cfg_path=anti_loss_cfg_path,
            antiloss_state_path=anti_loss_state_path,
            now=now,
            session=session,
        )
        refreshed["runtime_history_count"] = len(
            load_runtime_history(
                (Path(runtime_dir) / "history.jsonl") if runtime_dir is not None else HISTORY_PATH
            )
        )
        from .scanner_diff import NO_PREVIOUS_REASON, build_diff

        out_json = Path(report_json) if report_json is not None else REPORT_JSON
        prev_file = out_json.with_name("block51_previous.json")
        rt_prev = (Path(runtime_dir) / "previous.json") if runtime_dir is not None else RUNTIME_DIR / "previous.json"
        prev_data = _read_report_file(prev_file) or _read_report_file(rt_prev)
        if prev_data is None:
            refreshed["diff"] = {
                "available": False,
                "reason": NO_PREVIOUS_REASON,
                "current_generated_at": refreshed.get("generated_at") or "non misurato",
                "previous_generated_at": "non misurato",
                "source_current": str(prev_file.with_name("block51.json")).replace("\\", "/"),
                "source_previous": str(prev_file).replace("\\", "/"),
                "counts": {},
                "added": [], "removed": [], "score_changes": [], "signal_changes": [], "entry_changes": [],
            }
        else:
            refreshed["diff"] = build_diff(
                refreshed, prev_data,
                current_source=str(out_json).replace("\\", "/"),
                previous_source=str(prev_file if prev_file.exists() else rt_prev).replace("\\", "/"),
            )
        return {**refreshed, "available": True}
    except Exception as exc:  # noqa: BLE001 - last good run stays visible
        return {**latest, "refresh_error": f"{exc.__class__.__name__}: {exc}"}
    finally:
        _REFRESH_LOCK.release()
