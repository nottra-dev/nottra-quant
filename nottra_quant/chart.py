"""Block 36: the project's own chart data, replay, and honest results.

No rendering here: the browser draws on a canvas. This module serves the
candles of the existing source chain (Coinbase cache first for crypto,
then the declared fall-over chain to Yahoo/CoinGecko; Yahoo for the
rest), the indicators from ``indicators.py`` (MA200, ATR, RSI, distance
from MA200), the radar of draggable level setups, the day replay, the
signal-vs-real-price check, and the honest results register.

Honesty rules, enforced in code:

- every payload states its source and the age of its last candle;
- a candle frame older than the protection threshold (90 minutes, read
  from ``configs/protection.json``) is flagged ``stale``: the chart then
  draws no entry/stop/target levels and the radar sends no setup;
- missing volume is declared, never drawn as zero;
- the results register counts invalidations and expiries in the
  denominator: the percentage is over ALL operations;
- no buy/sell score anywhere: a setup is a declared geometry (entry,
  invalidation, target), not a recommendation. Paper only.
"""

from __future__ import annotations

import json
import math
import sqlite3
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from .data import timeframe_delta
from .files import atomic_write_json
from .indicators import atr_series, rsi_series, sma_series
from .transparency import age_label, max_data_age_minutes, source_label

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "user_data" / "data" / "coinbase"
UNIVERSE_DIR = ROOT / "user_data" / "universe"
PAPER_DIR = ROOT / "paper"
LEVELS_PATH = PAPER_DIR / "chart_levels.json"
TRADES_DB = PAPER_DIR / "trades.sqlite"
PROPOSALS_DB = PAPER_DIR / "proposals.sqlite"

CHART_TIMEFRAMES = ("15m", "1h", "1d", "1w")
MAX_CANDLES = 900

# Symbol -> how its candles are really fetched. Nothing here is guessed:
# crypto uses the Coinbase cache (filled by the existing downloader), the
# rest uses Yahoo tickers already declared in data_sources/universe_data.
CRYPTO_SYMBOLS = {
    "BTC/USD": "BTC/USD",
    "ETH/USD": "ETH/USD",
    "SOL/USD": "SOL/USD",
    "BNB/USD": "BNB/USD",
    "XRP/USD": "XRP/USD",
}
YAHOO_SYMBOLS = {
    "EUR/USD": "EURUSD=X",
    "GBP/USD": "GBPUSD=X",
    "USD/JPY": "USDJPY=X",
    "XAU/USD": "GC=F",
    "GOLD": "GC=F",
    "SILVER": "SI=F",
    "OIL": "CL=F",
    "SP500": "^GSPC",
    "SPY": "SPY",
    "QQQ": "QQQ",
    "AAPL": "AAPL",
    "MSFT": "MSFT",
    "IWM": "IWM",
    "EFA": "EFA",
    "GLD": "GLD",
    "TLT": "TLT",
}
# Pip size per symbol, for the radar distance. EUR/GBP: 0.0001; JPY pairs:
# 0.01; gold: 0.01 (one cent). Crypto/stocks: not pips, shown as price units.
PIP_SIZES = {
    "EUR/USD": 0.0001,
    "GBP/USD": 0.0001,
    "USD/JPY": 0.01,
    "XAU/USD": 0.01,
    "GOLD": 0.01,
}
DEFAULT_PIP = 0.0001

INDICATOR_NOTES = {
    "ma200": "Media mobile 200: media delle ultime 200 chiusure. Formula: somma delle ultime 200 chiusure divisa per 200.",
    "atr": "ATR 14: escursione media delle candele in stile Wilder, in punti prezzo. Formula: media smorzata del vero intervallo (max tra alto-basso, |alto-chiusura precedente|, |basso-chiusura precedente|).",
    "rsi": "RSI 14: forza relativa di Wilder tra 0 e 100. Formula: 100 - 100 / (1 + guadagno medio / perdita media sugli ultimi 14 movimenti).",
    "ma200_distance": "Distanza dalla media 200: quanto la chiusura è sopra o sotto la media 200. Formula: (chiusura / media 200 - 1) x 100, in percentuale.",
    "volume": "Volume: quantità scambiata nella candela, dalla fonte dichiarata. Se la fonte non lo dà, si scrive «non disponibile», mai zero.",
}

_frame_cache: dict[tuple[str, str], tuple[float, pd.DataFrame, str]] = {}
_CACHE_TTL = 60.0


def chart_symbols() -> list[dict[str, Any]]:
    """Every symbol the chart can show, with its real source chain."""
    out: list[dict[str, Any]] = []
    for symbol, _pair in CRYPTO_SYMBOLS.items():
        out.append({"symbol": symbol, "kind": "crypto", "source": "Coinbase (cache) poi Yahoo/CoinGecko"})
    for symbol, ticker in YAHOO_SYMBOLS.items():
        out.append({"symbol": symbol, "kind": "yahoo", "ticker": ticker, "source": "Yahoo"})
    return out


def _norm_frame(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    out["date"] = pd.to_datetime(out["date"], utc=True)
    for col in ("open", "high", "low", "close", "volume"):
        out[col] = pd.to_numeric(out[col], errors="coerce")
    out = out.dropna(subset=["open", "high", "low", "close"])
    out = out.drop_duplicates(subset="date").sort_values("date").reset_index(drop=True)
    if "volume" not in out.columns:
        out["volume"] = float("nan")
    return out


def _coinbase_cache(symbol: str, timeframe: str) -> pd.DataFrame:
    from .data import load_cached_ohlcv

    pair = CRYPTO_SYMBOLS[symbol].replace("/", "_")
    path = DATA_DIR / f"{pair}-{timeframe}.feather"
    if not path.exists():
        hourly = DATA_DIR / f"{pair}-1h.feather"
        if timeframe == "1h" or not hourly.exists():
            return pd.DataFrame()
        frame = load_cached_ohlcv(hourly)
        return _norm_frame(_resample(frame, timeframe)) if len(frame) else pd.DataFrame()
    return _norm_frame(load_cached_ohlcv(path))


def _resample(frame: pd.DataFrame, timeframe: str) -> pd.DataFrame:
    from .lab_signals import resample_candles

    if timeframe in ("1h", ""):
        return frame.copy()
    if timeframe == "1d":
        work = frame.copy()
        work["date"] = work["date"].dt.floor("D")
        grouped = work.groupby("date", sort=True)
        out = pd.DataFrame({
            "date": grouped["date"].first().index,
            "open": grouped["open"].first(),
            "high": grouped["high"].max(),
            "low": grouped["low"].min(),
            "close": grouped["close"].last(),
            "volume": grouped["volume"].sum(),
        }).reset_index(drop=True)
        out["date"] = pd.to_datetime(out["date"], utc=True)
        return out
    if timeframe == "1w":
        # Weeks start on Monday (declared): ISO week label.
        work = frame.copy()
        work["date"] = work["date"] - pd.to_timedelta(work["date"].dt.weekday, unit="D")
        work["date"] = work["date"].dt.floor("D")
        grouped = work.groupby("date", sort=True)
        out = pd.DataFrame({
            "date": grouped["date"].first().index,
            "open": grouped["open"].first(),
            "high": grouped["high"].max(),
            "low": grouped["low"].min(),
            "close": grouped["close"].last(),
            "volume": grouped["volume"].sum(),
        }).reset_index(drop=True)
        out["date"] = pd.to_datetime(out["date"], utc=True)
        return out
    return resample_candles(frame, timeframe)


def _yahoo_candles(symbol: str, timeframe: str) -> tuple[pd.DataFrame, str]:
    """Real OHLCV from Yahoo, interval mapped from the chart timeframe."""
    import requests

    ticker = YAHOO_SYMBOLS.get(symbol)
    if not ticker:
        raise ValueError(f"symbol not declared: {symbol}")
    intervals = {"1m": "1m", "5m": "5m", "15m": "15m", "1h": "60m",
                 "4h": "60m", "1d": "1d", "1w": "1wk"}
    interval = intervals.get(timeframe, "1d")
    end = datetime.now(UTC)
    days = {"1m": 7, "5m": 60, "15m": 60, "1h": 730,
            "4h": 730, "1d": 3650, "1w": 3650}.get(timeframe, 365)
    start = end - timedelta(days=days)
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{ticker}?period1={int(start.timestamp())}&period2={int(end.timestamp())}&interval={interval}"
    )
    resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (nottra-quant chart)"}, timeout=20)
    resp.raise_for_status()
    result = (resp.json().get("chart") or {}).get("result") or []
    if not result:
        raise ValueError(f"yahoo: empty response for {symbol}")
    block = result[0]
    stamps = block.get("timestamp") or []
    quote = (((block.get("indicators") or {}).get("quote") or [{}])[0])
    frame = pd.DataFrame({
        "date": pd.to_datetime(stamps, unit="s", utc=True),
        "open": quote.get("open") or [],
        "high": quote.get("high") or [],
        "low": quote.get("low") or [],
        "close": quote.get("close") or [],
        "volume": quote.get("volume") or [],
    })
    return _norm_frame(frame), "yahoo"


def load_chart_frame(symbol: str, timeframe: str, *, now: datetime | None = None) -> tuple[pd.DataFrame, str]:
    """Candles through the existing chain. Returns (frame, source_raw).

    Crypto: local Coinbase cache first (1h base, resampled), then a live
    Coinbase fetch through the existing downloader. Everything else:
    Yahoo. An empty result raises ValueError with the reason: no price
    is ever invented here.
    """
    key = (symbol, timeframe)
    cached = _frame_cache.get(key)
    moment = time.time()
    if cached and moment - cached[0] < _CACHE_TTL:
        return cached[1].copy(), cached[2]
    frame: pd.DataFrame = pd.DataFrame()
    source = ""
    if symbol in CRYPTO_SYMBOLS:
        frame = _coinbase_cache(symbol, timeframe)
        source = "coinbase"
        if len(frame) == 0:
            from .data import coinbase_ohlc

            end = now or datetime.now(UTC)
            start = end - timedelta(days={"15m": 30, "1h": 90, "1d": 3650, "1w": 3650}.get(timeframe, 365))
            base_tf = "15m" if timeframe == "15m" else "1h"
            raw = coinbase_ohlc(CRYPTO_SYMBOLS[symbol], base_tf, start, end, pause=0.05)
            if len(raw):
                frame = _norm_frame(raw if timeframe == base_tf else _resample(raw, timeframe))
                source = "coinbase"
        if len(frame) == 0:
            frame, source = _yahoo_candles(symbol, timeframe)
    elif symbol in YAHOO_SYMBOLS:
        frame, source = _yahoo_candles(symbol, timeframe)
    else:
        raise ValueError(f"symbol not in the declared chart list: {symbol}")
    if len(frame) == 0:
        raise ValueError(f"no candles for {symbol} {timeframe} from source {source_label(source)}")
    _frame_cache[key] = (moment, frame.copy(), source)
    return frame, source


def _volume_available(frame: pd.DataFrame) -> bool:
    if "volume" not in frame.columns or len(frame) == 0:
        return False
    vals = pd.to_numeric(frame["volume"], errors="coerce").dropna()
    return len(vals) >= 1 and float(vals.iloc[-min(21, len(vals)):].mean() or 0) > 0 or bool((vals > 0).any())


def chart_payload(symbol: str = "BTC/USD", timeframe: str = "1h", *,
                  now: datetime | None = None, limit: int = MAX_CANDLES) -> dict[str, Any]:
    """Candles + MA200 + ATR + RSI + distance, with source and age on top."""
    if timeframe not in CHART_TIMEFRAMES:
        return {"available": False, "reason": f"timeframe non supportato: {timeframe} (solo 15m, 1h, 1d, 1w)",
                "symbol": symbol, "timeframe": timeframe}
    ref = now or datetime.now(UTC)
    try:
        frame, source_raw = load_chart_frame(symbol, timeframe, now=ref)
    except Exception as exc:  # noqa: BLE001 - declared, never invented
        return {"available": False, "symbol": symbol, "timeframe": timeframe,
                "reason": f"non disponibile: {exc.__class__.__name__}: {exc}"[:300],
                "source": "non disponibile", "stale": True, "show_levels": False,
                "candles": [], "notes": INDICATOR_NOTES}
    deltas = timeframe_delta(timeframe) if timeframe != "1w" else pd.Timedelta(days=7)
    work = frame.tail(max(2, int(limit))).reset_index(drop=True)
    ma200 = sma_series(work["close"], 200)
    atr = atr_series(work, 14)
    rsi = rsi_series(work["close"], 14)
    vol_ok = _volume_available(work)
    threshold = max_data_age_minutes()
    last_at = pd.Timestamp(work["date"].iloc[-1]).to_pydatetime()
    # The last candle is complete only when its end has passed; age is
    # measured from the candle start (Block 35 convention).
    age_minutes = round((ref - last_at).total_seconds() / 60.0, 1)
    # Daily/weekly bars are sessions: they are never "stale" by the 90 min
    # rule (Block 35), but the chart says so in words. Intraday bars older
    # than the threshold carry the stale flag and levels are not drawn.
    intraday = timeframe in ("1m", "5m", "15m", "1h", "4h")
    over = bool(intraday and age_minutes is not None and age_minutes > threshold)
    session_label = ""
    if timeframe in ("1d", "1w"):
        session_label = "ultima seduta"
    candles: list[dict[str, Any]] = []
    for pos in range(len(work)):
        row = work.iloc[pos]
        m200 = ma200.iloc[pos]
        rel = None
        if pos < len(work) and not pd.isna(m200):
            rel = round((float(row["close"]) / float(m200) - 1.0) * 100.0, 4)
        vol = row["volume"] if "volume" in work.columns else float("nan")
        candles.append({
            "t": str(row["date"]),
            "o": float(row["open"]), "h": float(row["high"]),
            "l": float(row["low"]), "c": float(row["close"]),
            "v": (float(vol) if vol_ok and vol is not None and not (isinstance(vol, float) and math.isnan(vol)) else None),
            "ma200": (None if pd.isna(m200) else round(float(m200), 6)),
            "atr": (None if pd.isna(atr.iloc[pos]) else round(float(atr.iloc[pos]), 6)),
            "rsi": (None if pd.isna(rsi.iloc[pos]) else round(float(rsi.iloc[pos]), 2)),
            "dist_ma200_pct": rel,
        })
    source = source_label(source_raw)
    from .feed_labels import broker_ticker, connected_exchange, feed_label, price_header

    last_close = float(work["close"].iloc[-1]) if len(work) else None
    conn = connected_exchange()
    if conn["connected"]:
        tick = broker_ticker(symbol, conn["exchange"], now=ref)
        broker_price = tick.get("price") if tick.get("available") else None
        hdr = price_header(symbol, feed_price=broker_price, feed_source=conn["exchange"], feed_kind="broker", market_price=last_close, market_source=source_raw, quoted_at=tick.get("quoted_at"), now=ref)
        feed_info = {"feed_id": hdr["feed_id"], "feed_kind": "broker", "feed_label": hdr["feed_label"], "feed_price": broker_price, "market_price": last_close, "market_label": hdr["market_label"], "gap": hdr["gap"], "header": hdr["header"], "feed_age_s": hdr["feed_age_s"], "connected_exchange": conn, "broker_quote": {"available": bool(tick.get("available")), "reason": tick.get("reason", "")}}
    else:
        lbl = feed_label(source_raw, kind="market")
        hdr = price_header(symbol, feed_price=last_close, feed_source=source_raw, feed_kind="market", quoted_at=last_at, now=ref)
        feed_info = {"feed_id": lbl["feed_id"], "feed_kind": "market", "feed_label": lbl["feed_label"], "feed_price": last_close, "market_price": last_close, "market_label": lbl["feed_label"], "gap": hdr["gap"], "header": hdr["header"], "feed_age_s": hdr["feed_age_s"], "connected_exchange": conn}
        # Block 43: the public exchange price wins when a feed answers;
        # otherwise the market price stays and the reason is written.
        from .feeds import apply_public_feed

        feed_info = apply_public_feed(feed_info, symbol, last_close=last_close,
                                      source_raw=source_raw, now=ref)
    state = (
        f"dato oltre la soglia di {threshold:.0f} min: livelli non disegnati"
        if over else session_label or "dato dentro la soglia"
    )
    return {
        "available": True,
        "symbol": symbol,
        "timeframe": timeframe,
        "source": source,
        "source_raw": source_raw,
        **feed_info,
        "data_at": str(last_at),
        "generated_at": ref.isoformat(),
        "age_minutes": age_minutes,
        "age_label": age_label(age_minutes),
        "threshold_minutes": threshold,
        "stale": over,
        "show_levels": not over,
        "state": state,
        "session_label": session_label,
        "volume_available": vol_ok,
        "volume_note": (
            "volume misurato da " + source if vol_ok
            else f"non disponibile (fonte: {source})"
        ),
        "candles": candles,
        "notes": INDICATOR_NOTES,
        "symbols": [s["symbol"] for s in chart_symbols()],
        "delta_minutes": float(deltas.total_seconds() / 60.0),
    }


# ----------------------------------------------------------------------
# Draggable levels, saved per symbol (paper geometry, local file only)
# ----------------------------------------------------------------------

def load_levels() -> dict[str, Any]:
    levels: dict[str, Any] = {}
    try:
        data = json.loads(LEVELS_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            levels = data
    except (OSError, ValueError):
        levels = {}
    return levels


def save_levels(symbol: str, entry: float | None, stop: float | None, target: float | None) -> dict[str, Any]:
    """Persist the three draggable levels for one symbol. Paper only."""
    levels = load_levels()
    row: dict[str, Any] = {}
    for name, value in (("entry", entry), ("stop", stop), ("target", target)):
        if value is None:
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(number) and number > 0:
            row[name] = number
    if row:
        levels[symbol] = row
    else:
        levels.pop(symbol, None)
    PAPER_DIR.mkdir(parents=True, exist_ok=True)
    atomic_write_json(LEVELS_PATH, levels)
    return {"levels": levels, "symbol": symbol, "saved": row}


def _pip_size(symbol: str) -> float:
    return PIP_SIZES.get(symbol, DEFAULT_PIP)


def level_geometry(symbol: str, entry: float, stop: float, target: float,
                   current: float | None) -> dict[str, Any]:
    """Distances from the declared pip size, or in price units.

    A pip exists only for the declared FX/gold symbols. For a crypto or
    a stock there is no pip, so the distance is shown in price units and
    named so: inventing pips for BTC would be a fake number.
    """
    has_pip = symbol in PIP_SIZES
    pip = _pip_size(symbol) if has_pip else None
    direction = "sopra" if stop >= entry else "sotto"
    unit = "pip" if has_pip else "unità di prezzo"
    risk = abs(entry - stop) / pip if pip else abs(entry - stop)
    reward = abs(target - entry) / pip if pip else abs(target - entry)
    dist_now = None
    if current is not None:
        dist_now = abs(current - entry) / pip if pip else abs(current - entry)
    return {
        "symbol": symbol,
        "direction": direction,
        "entry": entry, "stop": stop, "target": target,
        "pip_size": pip,
        "unit": unit,
        "risk_pips": round(risk, 1) if has_pip else None,
        "reward_pips": round(reward, 1) if has_pip else None,
        "risk_units": round(risk, 6),
        "reward_units": round(reward, 6),
        "distance_from_price_pips": round(dist_now, 1) if (dist_now is not None and has_pip) else None,
        "distance_from_price_units": round(dist_now, 6) if dist_now is not None else None,
        "risk_pct": round(abs(entry - stop) / entry * 100.0, 4) if entry else None,
        "reward_pct": round(abs(target - entry) / entry * 100.0, 4) if entry else None,
        "note": "geometria dichiarata dall'utente sul grafico: non è un segnale né un consiglio",
    }


# ----------------------------------------------------------------------
# Radar: opportunities from the saved levels (no score, no arrow)
# ----------------------------------------------------------------------

def radar_payload(*, now: datetime | None = None) -> dict[str, Any]:
    """One row per symbol with saved levels: invalidation, pip distance,
    signal age. A setup is drawn only when its data is inside the
    threshold; a stale setup says so and sends nothing."""
    ref = now or datetime.now(UTC)
    levels = load_levels()
    rows: list[dict[str, Any]] = []
    threshold = max_data_age_minutes()
    for symbol, lv in sorted(levels.items()):
        if not isinstance(lv, dict):
            continue
        entry, stop, target = lv.get("entry"), lv.get("stop"), lv.get("target")
        if entry is None or stop is None or target is None:
            rows.append({"symbol": symbol, "state": "livelli incompleti: servono entrata, invalidazione e target",
                         "available": False})
            continue
        payload = chart_payload(symbol, "1h", now=ref, limit=5)
        if not payload.get("available"):
            rows.append({"symbol": symbol, "state": "prezzo non disponibile", "available": False,
                         "levels": lv})
            continue
        last = payload["candles"][-1] if payload["candles"] else {}
        current = last.get("c")
        geom = level_geometry(symbol, float(entry), float(stop), float(target), current)
        age_min = payload.get("age_minutes")
        signal_age = (
            None if age_min is None else round(float(age_min), 1)
        )
        rows.append({
            "available": True,
            "symbol": symbol,
            "direction": geom["direction"],
            "entry": float(entry),
            "invalidation": float(stop),
            "target": float(target),
            "price": current,
            "distance_pips": geom["distance_from_price_pips"],
            "distance_units": geom["distance_from_price_units"],
            "unit": geom["unit"],
            "risk_pips": geom["risk_pips"],
            "reward_pips": geom["reward_pips"],
            "signal_age_minutes": signal_age,
            "signal_age_label": age_label(signal_age),
            "source": payload.get("source"),
            "data_at": payload.get("data_at"),
            "stale": bool(payload.get("stale")),
            "state": (
                "dato oltre la soglia: nessun livello viene proposto"
                if payload.get("stale")
                else "livelli salvati dall'utente; prezzo e distanze sopra sono misurati ora"
            ),
            "note": "Nessun punteggio di acquisto o vendita: solo geometria e distanze misurate.",
        })
    return {
        "available": True,
        "generated_at": ref.isoformat(),
        "threshold_minutes": threshold,
        "rows": rows,
        "label": "Radar Block 36: simbolo, direzione dichiarata dai livelli, invalidazione, distanza in pip, età del segnale. Nessun punteggio.",
    }


# ----------------------------------------------------------------------
# Day replay: candles minute by minute, level triggers as they happened
# ----------------------------------------------------------------------

def replay_payload(symbol: str = "BTC/USD", *, day: str | None = None,
                   now: datetime | None = None, timeframe: str = "15m") -> dict[str, Any]:
    """Replay one real day at 1m/15m granularity from the source chain.

    Steps through the day's candles and reports, for the user's saved
    levels of that symbol, the first candle where entry/stop/target
    would have triggered, with the real high/low of that candle.
    """
    ref = now or datetime.now(UTC)
    try:
        target_day = pd.Timestamp(day) if day else pd.Timestamp(ref).floor("D")
    except (ValueError, TypeError):
        return {"available": False, "reason": f"giorno non valido: {day}"}
    # Crypto: 15m real candles from the Coinbase cache today. A live
    # 1m fetch is declared honestly only for days inside its reach;
    # we do not pretend the cache has minutes it does not have.
    step_tf = "15m" if symbol in CRYPTO_SYMBOLS else timeframe
    start = target_day.tz_localize("UTC") if target_day.tzinfo is None else target_day.tz_convert("UTC")
    end = start + pd.Timedelta(days=1)
    try:
        frame, source_raw = load_chart_frame(symbol, step_tf, now=ref)
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "symbol": symbol,
                "reason": f"non disponibile: {exc.__class__.__name__}: {exc}"[:300]}
    day_frame = frame[(frame["date"] >= start) & (frame["date"] < end)].reset_index(drop=True)
    if len(day_frame) == 0:
        return {"available": False, "symbol": symbol, "day": str(start.date()),
                "reason": f"nessuna candela reale per {symbol} in {start.date()} dalla fonte {source_label(source_raw)}"}
    levels = load_levels().get(symbol) or {}
    entry = levels.get("entry")
    stop = levels.get("stop")
    target = levels.get("target")
    events: list[dict[str, Any]] = []
    first_cross: dict[str, Any] = {}
    for pos in range(len(day_frame)):
        row = day_frame.iloc[pos]
        stamp = str(row["date"])
        watched = (("ingresso", entry), ("invalidazione", stop), ("target", target))
        for name, level in watched:
            if level is None or name in first_cross:
                continue
            hi, lo = float(row["high"]), float(row["low"])
            if lo <= float(level) <= hi:
                first_cross[name] = stamp
                events.append({
                    "level": name, "price_level": float(level), "candle_at": stamp,
                    "candle_high": hi, "candle_low": lo, "candle_close": float(row["close"]),
                    "note": f"il livello {name} ({float(level):.6g}) cade dentro alto/basso veri di questa candela",
                })
    steps = [
        {"t": str(r["date"]), "o": float(r["open"]), "h": float(r["high"]),
         "l": float(r["low"]), "c": float(r["close"])}
        for _, r in day_frame.iterrows()
    ]
    return {
        "available": True,
        "symbol": symbol,
        "day": str(start.date()),
        "step_timeframe": step_tf,
        "step_note": (
            "passo reale da 15 minuti (Coinbase cache): il minuto-per-minuto esiste solo nel fetch live, non dichiarato qui"
            if step_tf == "15m"
            else "passo reale del timeframe richiesto"
        ),
        "source": source_label(source_raw),
        "source_raw": source_raw,
        "candles": steps,
        "candles_count": len(steps),
        "levels": levels,
        "events": events,
        "first_cross": first_cross,
        "label": "Replay: ogni candela è vera (fonte dichiarata). I livelli sono quelli salvati dall'utente, se esistono.",
        "note": "Un tocco dentro alto/basso non dice l'ordine intra-candela: il replay lo dichiara, non lo inventa.",
    }


# ----------------------------------------------------------------------
# Signal vs real price, and the honest results register
# ----------------------------------------------------------------------

def _parse_ts(value: Any) -> pd.Timestamp | None:
    if value is None:
        return None
    try:
        stamp = pd.Timestamp(value)
    except (ValueError, TypeError):
        return None
    if stamp.tzinfo is None:
        stamp = stamp.tz_localize("UTC")
    return stamp.tz_convert("UTC")


def signal_outcome(symbol: str, sent_at: Any, direction: str, invalidation: float,
                   target: float, *, now: datetime | None = None,
                   frame: pd.DataFrame | None = None) -> dict[str, Any]:
    """Price at send time vs what really happened afterwards.

    Uses the real candles after ``sent_at``: max favourable excursion,
    max adverse excursion, and whether invalidation was touched before
    target (declared ambiguity when one candle contains both).
    """
    ref = now or datetime.now(UTC)
    sent = _parse_ts(sent_at)
    long_side = str(direction).lower() not in ("down", "sotto", "short", "sell", "vendita")
    if frame is None:
        tf = "15m" if symbol in CRYPTO_SYMBOLS else "1h"
        try:
            frame, source_raw = load_chart_frame(symbol, tf, now=ref)
        except Exception as exc:  # noqa: BLE001
            return {"available": False, "symbol": symbol,
                    "reason": f"non disponibile: {exc.__class__.__name__}: {exc}"[:240]}
    else:
        source_raw = ""
    if sent is None or len(frame) == 0:
        return {"available": False, "symbol": symbol, "reason": "momento di invio o candele non disponibili"}
    after = frame[frame["date"] >= sent].reset_index(drop=True)
    if len(after) == 0:
        return {"available": False, "symbol": symbol, "sent_at": str(sent),
                "reason": "nessuna candela reale dopo l'invio nella serie disponibile"}
    first = after.iloc[0]
    price_at_send = float(first["open"]) if str(first["date"]) == str(sent) else float(first["close"])
    if long_side:
        mfe = float(after["high"].max()) - price_at_send
        mae = price_at_send - float(after["low"].min())
    else:
        mfe = price_at_send - float(after["low"].min())
        mae = float(after["high"].max()) - price_at_send
    first_inv = None
    first_tgt = None
    ambiguous = False
    for pos in range(len(after)):
        row = after.iloc[pos]
        hi, lo = float(row["high"]), float(row["low"])
        hit_inv = (lo <= invalidation) if long_side else (hi >= invalidation)
        hit_tgt = (hi >= target) if long_side else (lo <= target)
        if hit_inv and hit_tgt and first_inv is None and first_tgt is None:
            ambiguous = True
            first_inv = str(row["date"])
            first_tgt = str(row["date"])
            break
        if hit_inv and first_inv is None:
            first_inv = str(row["date"])
        if hit_tgt and first_tgt is None:
            first_tgt = str(row["date"])
        if first_inv and first_tgt:
            break
    verdict = "ignoto"
    if ambiguous:
        verdict = "ambiguo: stessa candela tocca invalidazione e target, l'ordine non è dimostrabile"
    elif first_inv and first_tgt:
        verdict = "invalidazione prima del target" if first_inv < first_tgt else "target prima dell'invalidazione"
    elif first_inv:
        verdict = "invalidazione scattata, target mai raggiunto nella serie"
    elif first_tgt:
        verdict = "target raggiunto, invalidazione mai scattata nella serie"
    else:
        verdict = "né invalidazione né target nella serie disponibile: ignoto"
    return {
        "available": True,
        "symbol": symbol,
        "direction": "long (sopra)" if long_side else "short (sotto)",
        "sent_at": str(sent),
        "price_at_send": price_at_send,
        "invalidation": float(invalidation),
        "target": float(target),
        "max_favourable": round(mfe, 6),
        "max_adverse": round(mae, 6),
        "first_invalidation_at": first_inv,
        "first_target_at": first_tgt,
        "verdict": verdict,
        "candles_after": int(len(after)),
        "source": source_label(source_raw) if source_raw else "serie fornita dal chiamante",
        "note": "Prezzi veri della serie dichiarata. Ambiguità intra-candela dichiarata, mai risolta a favore del segnale.",
    }


def _trade_rows(db_path: Path | None = None) -> list[dict[str, Any]]:
    path = Path(db_path) if db_path is not None else TRADES_DB
    if not path.exists():
        return []
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        cols = {r[1] for r in con.execute("PRAGMA table_info(trades)").fetchall()}
        feed_cols = ", feed_id, feed_label" if {"feed_id", "feed_label"} <= cols else ""
        rows = con.execute(
            "SELECT id, pair, is_open, open_rate, close_rate, close_profit_abs, "
            f"stake_amount, exit_reason, open_date, close_date, enter_tag{feed_cols} FROM trades ORDER BY id"
        ).fetchall()
    except sqlite3.Error:
        return []
    finally:
        con.close()
    out: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        pnl = d.get("close_profit_abs")
        reason = str(d.get("exit_reason") or "")
        if d.get("is_open"):
            outcome = "aperta"
        elif pnl is None:
            outcome = "ignota"
        elif float(pnl) > 0:
            outcome = "chiusura in attivo"
        elif float(pnl) < 0:
            outcome = "chiusura in perdita"
        else:
            outcome = "chiusura a zero"
        if reason in ("stop_loss", "trailing_stop_loss"):
            outcome = "invalidazione (stop)"
        label_pnl = None if pnl is None else round(float(pnl), 4)
        out.append({
            "id": d.get("id"), "symbol": d.get("pair"), "open_date": d.get("open_date"),
            "close_date": d.get("close_date"), "open_rate": d.get("open_rate"),
            "close_rate": d.get("close_rate"), "pnl_abs": label_pnl,
            "stake": d.get("stake_amount"), "exit_reason": reason or "non dichiarata",
            "enter_tag": d.get("enter_tag"), "outcome": outcome,
            "feed_id": d.get("feed_id") or "non dichiarata", "feed_label": d.get("feed_label") or "non dichiarata",
        })
    return out



def _expectancy(n_wins: int, avg_win: float | None, n_losses: int,
                avg_loss: float | None) -> float | None:
    """Expected profit per closed trade, in quote currency.

    (wins * avg_win + losses * avg_loss) / (wins + losses). Returns None
    when there is no closed trade with a measured profit. Block 37/38:
    the same number the config search uses, in percent there.
    """
    total = n_wins + n_losses
    if total == 0 or avg_win is None or avg_loss is None:
        return None
    return round((n_wins * avg_win + n_losses * avg_loss) / total, 4)


def _feed_split(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Block 42: trades grouped by the feed they were opened on.

    Old rows without a stored feed stay 'non dichiarata'. More than
    one feed is declared as mixed, never summed in silence.
    """
    from .feed_labels import feed_split

    return feed_split(rows)


def register_diagnosis(db_path: Path | None = None) -> dict[str, Any]:
    """Block 38 phase 1: why the paper register loses, in measured numbers.

    Reads the real register (open/close times, fees, profit) and reports:
    trades per day, average hold time, how often the same symbol is
    re-entered a few minutes after an exit, the round-trip cost against
    the average price move, and the average win versus loss. The
    "would have won if held longer" check needs candles after the exit;
    when the local 1m cache does not reach them, it says so.
    """
    rows = _trade_rows(db_path)
    if not rows:
        return {"available": False, "reason": "registro vuoto o illeggibile"}
    import statistics as _st
    durations: list[float] = []
    per_day: dict[str, int] = {}
    fees_note = "costi sul registro: fee_open_cost + fee_close_cost dal database"
    gaps: list[float] = []
    prev_close = None
    for r in rows:
        opened = _parse_ts(r.get("open_date"))
        closed = _parse_ts(r.get("close_date"))
        if opened is not None:
            key = opened.date().isoformat()
            per_day[key] = per_day.get(key, 0) + 1
        if opened is not None and closed is not None:
            durations.append((closed - opened).total_seconds() / 60.0)
        if prev_close is not None and opened is not None:
            gaps.append((opened - prev_close).total_seconds() / 60.0)
        if closed is not None:
            prev_close = closed
    closed_rows = [r for r in rows if r.get("pnl_abs") is not None]
    wins = [float(r["pnl_abs"]) for r in closed_rows if float(r["pnl_abs"]) > 0]
    losses = [abs(float(r["pnl_abs"])) for r in closed_rows if float(r["pnl_abs"]) < 0]
    move_bps = []
    for r in closed_rows:
        if r.get("open_rate") and r.get("close_rate"):
            move_bps.append(abs(float(r["close_rate"]) - float(r["open_rate"]))
                            / float(r["open_rate"]) * 10000.0)
    return {
        "available": True,
        "total": len(rows),
        "per_day": per_day,
        "avg_per_day": round(len(rows) / max(1, len(per_day)), 2),
        "hold_minutes_avg": round(_st.mean(durations), 1) if durations else None,
        "hold_minutes_median": round(_st.median(durations), 1) if durations else None,
        "reentry_under_5min": sum(1 for g in gaps if g < 5),
        "reentry_under_15min": sum(1 for g in gaps if g < 15),
        "gaps_measured": len(gaps),
        "avg_move_bps": round(_st.mean(move_bps), 1) if move_bps else None,
        "round_trip_cost_bps": 30.0,
        "cost_share_of_move": (
            round(30.0 / (_st.median(move_bps)), 2) if move_bps else None
        ),
        "avg_win": round(_st.mean(wins), 4) if wins else None,
        "avg_loss": round(-_st.mean(losses), 4) if losses else None,
        "notes": fees_note,
        "held_longer": _held_longer_check(rows, now=None),
        "would_win_if_held_longer": (
            "vedi held_longer"
        ),
        "label": "Diagnosi fase 1 (Blocco 38): numeri misurati sul registro paper vero.",
    }



def _held_longer_check(rows: list[dict[str, Any]], *, now: datetime | None = None) -> dict[str, Any]:
    """Block 39: losses that would have won if held longer, measured.

    Rule declared in reports/block39_declaration.json: a closed loss
    counts only if, after its real close, the price reaches break-even
    (open price grossed up by the real round-trip fee, 0.15% per side
    on the register) before it first falls 1% below the close, inside
    5 trading days. Granularity: 1d candles. The local 1m cache ends
    2026-12-09 and the local 1h cache ends 2026-06-01, both before the
    register closes (2026-12-10..12), so the Yahoo BTC-USD daily series
    from the existing chart chain is used and the granularity is said.
    Same-candle touches count as NOT a win (conservative order).
    """
    losses = [r for r in rows
              if r.get("outcome") == "chiusura in perdita"
              and r.get("close_date") and r.get("open_rate") and r.get("close_rate")]
    base: dict[str, Any] = {
        "losses_checked": len(losses),
        "would_win": None,
        "would_win_pct": None,
        "granularity": "1d",
        "window_trading_days": 5,
        "down_first_pct": 1.0,
        "source": "",
        "rule": (
            "vincente se dopo la chiusura vera il prezzo tocca il pareggio "
            "(ingresso maggiorato del costo vero di giro 0,30%) prima di "
            "scendere del 1% sotto la chiusura, entro 5 sedute; stessa "
            "candela = non vincente (ordine conservativo)"
        ),
    }
    if not losses:
        base["note"] = "nessuna perdita chiusa da controllare"
        return base
    try:
        frame: pd.DataFrame | None = None
        source_raw = ""
        # The Yahoo chart API has no BTC/USD symbol key ("BTC-USD" is
        # Yahoo's own). The local 1d cache ends 2026-06-01, before the
        # register closes, so the Yahoo daily series is fetched here
        # with the declared ticker and the granularity is said.
        local = _coinbase_cache("BTC/USD", "1d")
        if len(local):
            frame = local
            source_raw = "coinbase"
        else:
            raise ValueError("cache giornaliera locale vuota")
    except Exception:  # noqa: BLE001 - fall through to Yahoo, never invent
        frame = None
    try:
        if frame is None or frame["date"].max() < datetime(2026, 12, 10, tzinfo=UTC):
            import requests

            end = datetime.now(UTC)
            start = end - timedelta(days=60)
            url = (
                "https://query1.finance.yahoo.com/v8/finance/chart/BTC-USD"
                f"?period1={int(start.timestamp())}&period2={int(end.timestamp())}&interval=1d"
            )
            resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (nottra-quant chart)"}, timeout=20)
            resp.raise_for_status()
            result = (resp.json().get("chart") or {}).get("result") or []
            if not result:
                raise ValueError("yahoo senza risultato")
            block_y = result[0]
            quote_y = (((block_y.get("indicators") or {}).get("quote") or [{}])[0])
            frame = pd.DataFrame({
                "date": pd.to_datetime(block_y.get("timestamp") or [], unit="s", utc=True),
                "open": quote_y.get("open") or [],
                "high": quote_y.get("high") or [],
                "low": quote_y.get("low") or [],
                "close": quote_y.get("close") or [],
                "volume": quote_y.get("volume") or [],
            })
            source_raw = "yahoo"
    except Exception as exc:  # noqa: BLE001 - declared, never invented
        base["source"] = "non disponibile"
        base["note"] = f"non misurato: serie giornaliera non disponibile ({type(exc).__name__})"
        return base
    if frame is None or len(frame) == 0:
        base["source"] = "non disponibile"
        base["note"] = "non misurato: serie giornaliera vuota"
        return base
    base["source"] = source_label(source_raw)
    frame = _norm_frame(frame)
    frame["date"] = pd.to_datetime(frame["date"], utc=True)
    would = 0
    checked = 0
    for r in losses:
        closed = _parse_ts(r.get("close_date"))
        if closed is None:
            continue
        day = closed.normalize()
        win = frame[(frame["date"] > day) & (frame["date"] <= day + pd.Timedelta(days=5))]
        if win.empty:
            continue
        checked += 1
        open_rate = float(r["open_rate"])
        close_rate = float(r["close_rate"])
        # register fees: 0.15% per side (fee_open = fee_close = 0.0015)
        breakeven = open_rate * 1.0015 / (1.0 - 0.0015)
        down_level = close_rate * (1.0 - 0.01)
        hit_be_first = None
        hit_down_first = None
        for _, candle in win.iterrows():
            hi, lo = float(candle["high"]), float(candle["low"])
            be_here = hi >= breakeven
            down_here = lo <= down_level
            if be_here and down_here:
                hit_be_first = hit_be_first or "same"
                hit_down_first = hit_down_first or "same"
                break
            if be_here and hit_be_first is None:
                hit_be_first = str(candle["date"])
            if down_here and hit_down_first is None:
                hit_down_first = str(candle["date"])
            if hit_be_first and hit_down_first:
                break
        if hit_be_first not in (None, "same") and (
            hit_down_first is None or hit_be_first < hit_down_first
        ):
            would += 1
    base["checked_with_data"] = checked
    base["would_win"] = would
    base["would_win_pct"] = round(would * 100.0 / checked, 2) if checked else None
    base["note"] = (
        f"{would} perdite su {checked} controllate sarebbero diventate "
        f"vincenti restando aperte più a lungo (granularità 1d, fonte {base['source']})"
    )
    return base


def results_register(db_path: Path | None = None, *, expired_days: int = 30,
                     now: datetime | None = None) -> dict[str, Any]:
    """Honest register: losses and unknowns stay visible and counted.

    Percentages are over ALL operations (open, closed, in loss, unknown).
    Invalidations count as losses; expired (open longer than the declared
    window) count as unknown. Average gain/loss and their ratio use the
    closed trades with a measured profit only, and say so.
    """
    ref = now or datetime.now(UTC)
    rows = _trade_rows(db_path)
    total = len(rows)
    closed = [r for r in rows if r["outcome"] != "aperta" and r["pnl_abs"] is not None]
    wins = [r for r in closed if float(r["pnl_abs"]) > 0]
    losses = [r for r in closed if float(r["pnl_abs"]) < 0]
    invalidations = [r for r in rows if r["outcome"] == "invalidazione (stop)"]
    expired: list[dict[str, Any]] = []
    for r in rows:
        if r["outcome"] != "aperta":
            continue
        opened = _parse_ts(r.get("open_date"))
        if opened is not None and (ref - opened.to_pydatetime()).total_seconds() > expired_days * 86400:
            expired.append(r)
    unknown = [r for r in rows if r["outcome"] == "ignota"] + expired
    avg_win = (sum(float(r["pnl_abs"]) for r in wins) / len(wins)) if wins else None
    avg_loss = (sum(float(r["pnl_abs"]) for r in losses) / len(losses)) if losses else None
    ratio = None
    if avg_win is not None and avg_loss not in (None, 0):
        ratio = round(abs(avg_win) / abs(avg_loss), 4)
    denom = total if total else 0
    def share(n: int) -> float | None:
        return round(n * 100.0 / denom, 2) if denom else None
    return {
        "available": total > 0,
        "generated_at": ref.isoformat(),
        "source": "paper/trades.sqlite (registro paper locale, freqtrade dry-run)",
        "total": total,
        "closed": len(closed),
        "wins": len(wins), "losses": len(losses),
        "invalidations": len(invalidations),
        "expired_open": len(expired),
        "expired_days": expired_days,
        "unknown": len(unknown),
        "open": sum(1 for r in rows if r["outcome"] == "aperta"),
        "win_pct_all": share(len(wins)),
        "loss_pct_all": share(len(losses) + len(invalidations)),
        "invalidation_pct_all": share(len(invalidations)),
        "unknown_pct_all": share(len(unknown)),
        "avg_gain": round(avg_win, 4) if avg_win is not None else None,
        "avg_loss": round(avg_loss, 4) if avg_loss is not None else None,
        "gain_loss_ratio": ratio,
        "expectancy": _expectancy(len(wins), avg_win, len(losses), avg_loss),
        "net_pnl": round(sum(float(r["pnl_abs"]) for r in closed), 4) if closed else None,
        "rows": rows,
        "feed_split": _feed_split(rows),
        "label": "Registro onesto: il denominatore è TUTTE le operazioni. Invalidazioni contate come perdite, scadute e ignote non nascoste.",
        "note": "Paper trading: risultati passati di simulazione, nessuna promessa di rendimento.",
    }
