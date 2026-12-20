"""Block 58: footprint per candela da trade reali.

Regole (tutte in un solo posto, qui sotto):
- IMBALANCE_RATIO: rapporto buy/sell (o sell/buy) minimo per segnalare
  uno squilibrio su un livello di prezzo.
- STACKED_MIN: numero minimo di livelli consecutivi squilibrati nella
  stessa direzione per parlare di "stacked imbalance".
- ABSORPTION_VOLUME_MIN: volume minimo sul livello (frazione del volume
  totale della candela) per considerarlo "alto".
- ABSORPTION_DELTA_MAX: delta massimo in valore assoluto (frazione del
  volume del livello) per considerarlo "piccolo".
- Assorbimento si segnala solo se il livello e' al massimo o al minimo
  della candela (il prezzo non e' passato).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

IMBALANCE_RATIO = 3.0
STACKED_MIN = 2
ABSORPTION_VOLUME_MIN = 0.20
ABSORPTION_DELTA_MAX = 0.15


def _parse_ts(t: dict[str, Any]) -> datetime:
    ts = t.get("time_utc") or t.get("time")
    if isinstance(ts, datetime):
        return ts if ts.tzinfo else ts.replace(tzinfo=UTC)
    return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))


def group_trades_by_candle(trades: list[dict[str, Any]],
                           timeframe_minutes: int) -> list[list[dict[str, Any]]]:
    """Raggruppa i trade in candele di timeframe_minutes minuti."""
    if not trades:
        return []
    ordered = sorted(trades, key=_parse_ts)
    buckets: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    bucket_start: datetime | None = None
    delta = timedelta(minutes=timeframe_minutes)
    for t in ordered:
        ts = _parse_ts(t)
        if bucket_start is None or ts >= bucket_start + delta:
            if current:
                buckets.append(current)
            bucket_start = ts.replace(second=0, microsecond=0)
            # allinea all'inizio del bucket
            minute = (bucket_start.minute // timeframe_minutes) * timeframe_minutes
            bucket_start = bucket_start.replace(minute=minute)
            while ts >= bucket_start + delta:
                buckets.append([])
                bucket_start = bucket_start + delta
            current = [t]
        else:
            current.append(t)
    if current:
        buckets.append(current)
    # rimuovi bucket vuoti accidentali
    return [b for b in buckets if b]


def compute_candle(trades: list[dict[str, Any]]) -> dict[str, Any]:
    """Calcola il footprint di una singola candela dai suoi trade."""
    if not trades:
        return {
            "trade_count": 0, "total_volume": 0.0, "buy_volume": 0.0,
            "sell_volume": 0.0, "delta": 0.0, "open": None, "close": None,
            "high": None, "low": None, "levels": {}, "imbalances": [],
            "stacked_imbalances": [], "absorptions": [], "divergence": False,
            "max_delta_level": 0.0, "min_delta_level": 0.0,
        }
    ordered = sorted(trades, key=_parse_ts)
    levels: dict[float, dict[str, float]] = defaultdict(lambda: {"buy": 0.0, "sell": 0.0})
    total = 0.0
    buy = 0.0
    sell = 0.0
    for t in ordered:
        price = float(t["price"])
        vol = float(t["volume"])
        side = t.get("side", "unknown")
        levels[price]["buy" if side == "buy" else "sell"] += vol
        total += vol
        if side == "buy":
            buy += vol
        else:
            sell += vol
    level_delta = {p: v["buy"] - v["sell"] for p, v in levels.items()}
    max_ld = max(level_delta.values()) if level_delta else 0.0
    min_ld = min(level_delta.values()) if level_delta else 0.0

    # squilibri per livello
    imbalances: list[dict[str, Any]] = []
    for price, v in levels.items():
        b, s = v["buy"], v["sell"]
        if b > 0 and s > 0:
            if b / s >= IMBALANCE_RATIO:
                imbalances.append({"price": price, "side": "buy", "ratio": b / s})
            elif s / b >= IMBALANCE_RATIO:
                imbalances.append({"price": price, "side": "sell", "ratio": s / b})
        elif b > 0 and s == 0:
            imbalances.append({"price": price, "side": "buy", "ratio": float("inf")})
        elif s > 0 and b == 0:
            imbalances.append({"price": price, "side": "sell", "ratio": float("inf")})

    # stacked: livelli consecutivi (prezzo ordinato) con squilibrio stesso lato
    stacked: list[dict[str, Any]] = []
    prices_sorted = sorted(levels)
    run_side: str | None = None
    run_prices: list[float] = []
    for price in prices_sorted:
        imb = next((i for i in imbalances if i["price"] == price), None)
        side = imb["side"] if imb else None
        if side is not None and side == run_side:
            run_prices.append(price)
        else:
            if run_side is not None and len(run_prices) >= STACKED_MIN:
                stacked.append({"side": run_side, "prices": list(run_prices)})
            run_side = side if side is not None else None
            run_prices = [price] if side is not None else []
    if run_side is not None and len(run_prices) >= STACKED_MIN:
        stacked.append({"side": run_side, "prices": list(run_prices)})

    # assorbimento: volume alto, delta piccolo, livello al max/min della candela
    high = max(t["price"] for t in ordered)
    low = min(t["price"] for t in ordered)
    absorptions: list[dict[str, Any]] = []
    for price, v in levels.items():
        lvl_vol = v["buy"] + v["sell"]
        lvl_delta = v["buy"] - v["sell"]
        if lvl_vol <= 0:
            continue
        if lvl_vol < ABSORPTION_VOLUME_MIN * total:
            continue
        if abs(lvl_delta) > ABSORPTION_DELTA_MAX * lvl_vol:
            continue
        if price not in (high, low):
            continue
        absorptions.append({"price": price, "volume": lvl_vol, "delta": lvl_delta})

    delta = buy - sell
    divergence = False
    open_p = float(ordered[0]["price"])
    close_p = float(ordered[-1]["price"])
    if close_p > open_p and delta < 0:
        divergence = True
    if close_p < open_p and delta > 0:
        divergence = True

    return {
        "trade_count": len(ordered),
        "total_volume": total,
        "buy_volume": buy,
        "sell_volume": sell,
        "delta": delta,
        "open": open_p,
        "close": close_p,
        "high": high,
        "low": low,
        "levels": {p: {"buy": v["buy"], "sell": v["sell"]} for p, v in levels.items()},
        "imbalances": imbalances,
        "stacked_imbalances": stacked,
        "absorptions": absorptions,
        "divergence": divergence,
        "max_delta_level": max_ld,
        "min_delta_level": min_ld,
    }


def compute_footprint(trades: list[dict[str, Any]],
                     timeframe_minutes: int) -> list[dict[str, Any]]:
    """Footprint per candela, con delta cumulato e delta a chiusura."""
    buckets = group_trades_by_candle(trades, timeframe_minutes)
    out: list[dict[str, Any]] = []
    cum = 0.0
    for b in buckets:
        c = compute_candle(b)
        cum += c["delta"]
        c["cumulative_delta"] = cum
        c["delta_at_close"] = cum
        c["max_delta"] = c["max_delta_level"]
        c["min_delta"] = c["min_delta_level"]
        out.append(c)
    return out
