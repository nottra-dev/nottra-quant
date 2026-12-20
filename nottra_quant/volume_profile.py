"""Block 58: volume profile e TPO (Market Profile) da trade reali.

Parametri in un solo posto (costanti qui sotto):
- VALUE_AREA_PCT: percentuale del volume totale nella value area.
- TPO_MINUTES: minuti per lettera TPO.
- HVN_THRESHOLD: frazione del volume del POC per considerare un livello HVN.
- LVN_THRESHOLD: frazione del volume del POC per considerare un livello LVN.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

VALUE_AREA_PCT = 0.70
TPO_MINUTES = 30
HVN_THRESHOLD = 0.5
LVN_THRESHOLD = 0.1


def _parse_ts(t: dict[str, Any]) -> datetime:
    ts = t.get("time_utc") or t.get("time")
    if isinstance(ts, datetime):
        return ts if ts.tzinfo else ts.replace(tzinfo=UTC)
    return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))


def _bin(price: float, bin_size: float) -> float:
    return round(price / bin_size) * bin_size


def volume_profile(trades: list[dict[str, Any]], bin_size: float) -> dict[str, Any]:
    """Volume profile: POC, VAH, VAL, HVN, LVN, value area."""
    if not trades or bin_size <= 0:
        return {
            "bin_size": bin_size, "total_volume": 0.0, "bins": {},
            "poc": None, "vah": None, "val": None,
            "hvn": [], "lvn": [], "value_area_volume": 0.0,
            "value_area_pct_reached": 0.0,
        }
    bins: dict[float, float] = defaultdict(float)
    for t in trades:
        bins[_bin(float(t["price"]), bin_size)] += float(t["volume"])
    total = sum(bins.values())
    if total <= 0:
        return {
            "bin_size": bin_size, "total_volume": 0.0, "bins": {},
            "poc": None, "vah": None, "val": None,
            "hvn": [], "lvn": [], "value_area_volume": 0.0,
            "value_area_pct_reached": 0.0,
        }
    poc = max(bins, key=lambda p: bins[p])
    target = total * VALUE_AREA_PCT
    included: set[float] = {poc}
    current = bins[poc]
    lower = poc - bin_size
    upper = poc + bin_size
    # espandi scegliendo il lato con volume maggiore
    guard = 0
    while current < target and guard < 10_000:
        guard += 1
        vl = bins.get(lower, 0.0)
        vu = bins.get(upper, 0.0)
        if vl == 0 and vu == 0:
            break
        if vl >= vu and lower in bins:
            included.add(lower)
            current += vl
            lower -= bin_size
        elif upper in bins:
            included.add(upper)
            current += vu
            upper += bin_size
        else:
            break
    vah = max(included)
    val = min(included)
    poc_vol = bins[poc]
    hvn = sorted(p for p, v in bins.items() if v >= HVN_THRESHOLD * poc_vol)
    lvn = sorted(p for p, v in bins.items() if v <= LVN_THRESHOLD * poc_vol)
    return {
        "bin_size": bin_size,
        "total_volume": total,
        "bins": {p: bins[p] for p in sorted(bins)},
        "poc": poc,
        "vah": vah,
        "val": val,
        "hvn": hvn,
        "lvn": lvn,
        "value_area_volume": current,
        "value_area_pct_reached": current / total if total else 0.0,
    }


def split_sessions(trades: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Raggruppa i trade per giorno in Europe/Rome (weekend crypto incluso)."""
    out: dict[str, list[dict[str, Any]]] = {}
    for t in trades:
        ts = _parse_ts(t)
        day = ts.astimezone(ZoneInfo("Europe/Rome")).date().isoformat()
        out.setdefault(day, []).append(t)
    return out


def tpo_profile(trades: list[dict[str, Any]], bin_size: float,
                minutes_per_letter: int = TPO_MINUTES) -> dict[str, Any]:
    """TPO a lettere: POC, initial balance, estensione, doppia distribuzione."""
    if not trades or bin_size <= 0:
        return {
            "bin_size": bin_size, "minutes_per_letter": minutes_per_letter,
            "letters": [], "tpo_bins": {}, "poc": None,
            "initial_balance_high": None, "initial_balance_low": None,
            "extensions": [], "double_distribution": False,
        }
    ordered = sorted(trades, key=_parse_ts)
    # bucket temporali
    buckets: dict[datetime, int] = {}
    for t in ordered:
        ts = _parse_ts(t)
        bucket = ts.replace(minute=(ts.minute // minutes_per_letter) * minutes_per_letter,
                            second=0, microsecond=0)
        if bucket not in buckets:
            buckets[bucket] = len(buckets)
    sorted_buckets = sorted(buckets)
    letter_of = {b: chr(ord("A") + i) for i, b in enumerate(sorted_buckets)}
    # bins prezzo -> set di lettere
    tpo_bins: dict[float, set[str]] = defaultdict(set)
    for t in ordered:
        ts = _parse_ts(t)
        bucket = ts.replace(minute=(ts.minute // minutes_per_letter) * minutes_per_letter,
                            second=0, microsecond=0)
        # se il bucket non era stato creato (allineamento), trova il piu' vicino <= ts
        if bucket not in letter_of:
            # fallback: bucket precedente
            cands = [b for b in sorted_buckets if b <= ts]
            bucket = cands[-1] if cands else sorted_buckets[0]
        letter = letter_of[bucket]
        tpo_bins[_bin(float(t["price"]), bin_size)].add(letter)
    poc = max(tpo_bins, key=lambda p: len(tpo_bins[p])) if tpo_bins else None
    # initial balance: prime due lettere (prima ora)
    first_letters = set(list(letter_of.values())[:2])
    ib_prices = [p for p, ls in tpo_bins.items() if ls & first_letters]
    ib_high = max(ib_prices) if ib_prices else None
    ib_low = min(ib_prices) if ib_prices else None
    extensions = []
    if ib_high is not None and ib_low is not None:
        extensions = sorted(p for p in tpo_bins if p > ib_high or p < ib_low)
    # doppia distribuzione: cluster di bin non vuoti separati da almeno un bin vuoto
    prices = sorted(tpo_bins)
    clusters = 0
    prev = None
    for p in prices:
        if prev is None or p - prev > bin_size * 1.5:
            clusters += 1
        prev = p
    double = clusters >= 2
    return {
        "bin_size": bin_size,
        "minutes_per_letter": minutes_per_letter,
        "letters": list(letter_of.values()),
        "tpo_bins": {p: sorted(tpo_bins[p]) for p in sorted(tpo_bins)},
        "poc": poc,
        "initial_balance_high": ib_high,
        "initial_balance_low": ib_low,
        "extensions": extensions,
        "double_distribution": double,
        "clusters": clusters,
    }
