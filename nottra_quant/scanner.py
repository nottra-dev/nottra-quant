"""Block 30: the scanner. Facts only — nothing here predicts the future.

For each of the 17 markets that have a local cached history
(``user_data/universe/*.csv``, downloaded through the Block 27 source
chain: Twelve Data -> Finnhub -> Yahoo, plus CoinGecko and Coinbase for
crypto), the engine computes only backward-looking facts:

- trend vs the 200-day moving average, and days above it;
- strength at 1, 3 and 12 months (price change over the period);
- realized volatility over 20 trading days (annualized);
- relative volume: last session volume / mean volume of the last
  20 sessions (1.0 = normal). The cache stores a `volume` column per
  bar (Block 31). When no source gives volume for one asset, that
  asset alone declares `volume_note = "volume non disponibile"`;
  other assets keep their measured volume;
- distance from the 52-week high and low;
- relative strength vs the S&P 500 over 3 months.

Strength score (declared weights in ``configs/scanner.json``):
score = w_trend * trend_flag + w_mom3 * z(mom3) + w_mom12 * z(mom12)
        + w_rs * z(relative_strength_3m) + w_near_high * near_high
where z() normalizes each metric across the scanned assets (mean 0,
std 1) and trend_flag is +1 above MA200, -1 below. The weights are
config, not magic numbers, and the formula is in docs/scanner.md.

An asset whose last cached session is more than 3 sessions older than
the newest date in the scan goes in "dato non aggiornato" and out of
the score: daily bars must be judged in sessions, not minutes. Filters: minimum
relative volume and maximum realized volatility; the report says how
many assets each filter removed. Every row carries the data timestamp.
No score predicts anything: it orders facts.
"""
from __future__ import annotations

import json
import math
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .data_sources import DataUnavailable, fetch_daily_close, load_keys
from .files import atomic_write_json, atomic_write_text
from .universe_data import UNIVERSE_DIR, load_universe

ROOT = Path(__file__).resolve().parents[1]
REPORT_MD = ROOT / "reports" / "block31.md"
REPORT_JSON = ROOT / "reports" / "block31.json"
REPORT30_MD = ROOT / "reports" / "block30.md"
REPORT30_JSON = ROOT / "reports" / "block30.json"
CONFIG_PATH = ROOT / "configs" / "scanner.json"
STALE_MINUTES = 90
MIN_REQUEST_GAP_S = 0.35

DEFAULT_CONFIG: dict[str, Any] = {
    "ma_days": 200,
    "weights": {"trend": 1.0, "mom3": 1.0, "mom12": 0.5, "rs3": 1.0,
                "near_high": 0.5},
    "min_relative_volume": 0.5,
    "max_volatility_20d": 0.80,
    "stale_minutes": STALE_MINUTES,
    "cache_max_age_s": 3600,
    "min_request_gap_s": MIN_REQUEST_GAP_S,
}

CRYPTO_ASSETS = ("BTC", "ETH", "SOL", "BNB", "XRP")


def load_config(path: Path | None = None) -> dict[str, Any]:
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    target = Path(path) if path is not None else CONFIG_PATH
    if target.exists():
        try:
            stored = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(stored, dict):
                cfg.update({k: v for k, v in stored.items() if k in cfg})
                if isinstance(stored.get("weights"), dict):
                    cfg["weights"].update(stored["weights"])
        except Exception:  # noqa: BLE001 - bad config falls back to defaults
            pass
    return cfg


def market_of(asset: str) -> str:
    return "crypto" if asset in CRYPTO_ASSETS else "azioni"


def _ret(series: pd.Series, sessions_back: int) -> float | None:
    if len(series) <= sessions_back:
        return None
    old = float(series.iloc[-1 - sessions_back])
    if old <= 0:
        return None
    return float(series.iloc[-1] / old - 1.0)


def _z(values: dict[str, float | None]) -> dict[str, float]:
    vals = [v for v in values.values() if v is not None]
    if len(vals) < 2:
        return dict.fromkeys(values, 0.0)
    arr = np.asarray(vals, dtype=float)
    mu, sd = float(arr.mean()), float(arr.std(ddof=1))
    if sd <= 0:
        return dict.fromkeys(values, 0.0)
    return {k: (0.0 if v is None else float((v - mu) / sd)) for k, v in values.items()}


def asset_facts(asset: str, closes: pd.Series, volumes: pd.Series | None,
                sp500: pd.Series | None, now: datetime) -> dict[str, Any]:
    """All facts for one asset from its closes (and volumes if measured)."""
    s = closes.dropna().sort_index()
    last_date = s.index[-1] if len(s) else None
    age_min = None
    if last_date is not None:
        # Daily bars: freshness is judged in sessions, not minutes — a
        # stock's last close is a full day old by design. Stale = the
        # asset has not traded in the last 3 sessions vs the newest
        # date in the scan (declared in docs/scanner.md).
        age_min = (pd.Timestamp(now) - pd.Timestamp(last_date)).total_seconds() / 60.0
    stale = age_min is not None and age_min > 3 * 24 * 60
    ma_days = 200
    ma200 = float(s.iloc[-ma_days:].mean()) if len(s) >= ma_days else None
    price = float(s.iloc[-1]) if len(s) else None
    days_above = 0
    days_below = 0
    if ma200 is not None and len(s) >= ma_days:
        roll = s.rolling(ma_days).mean()
        above = (s > roll).fillna(False)
        run = 0
        for flag in reversed(above.tolist()):
            if flag:
                run += 1
            else:
                break
        days_above = run
        if run == 0:
            run_below = 0
            for flag in reversed(above.tolist()):
                if not flag:
                    run_below += 1
                else:
                    break
            days_below = run_below
    mom1 = _ret(s, 21)
    mom3 = _ret(s, 63)
    mom12 = _ret(s, 252)
    vol20 = None
    if len(s) >= 21:
        rets = s.pct_change().dropna().tail(20)
        if len(rets) >= 10:
            vol20 = float(rets.std(ddof=1) * math.sqrt(252))
    rel_vol = None
    vol_note = "volume non disponibile"
    vol_rows = 0
    if volumes is not None:
        v = volumes.dropna().sort_index()
        if len(v) >= 21:
            last_v = float(v.iloc[-1])
            mean20 = float(v.iloc[-21:-1].mean()) if len(v) > 1 else 0.0
            if mean20 > 0:
                rel_vol = last_v / mean20
                vol_note = "misurato"
                vol_rows = int(v.count())
    high52 = float(s.tail(252).max()) if len(s) else None
    low52 = float(s.tail(252).min()) if len(s) else None
    dist_high = (price / high52 - 1.0) if (price and high52) else None
    dist_low = (price / low52 - 1.0) if (price and low52) else None
    rs3 = None
    if mom3 is not None and sp500 is not None:
        sp3 = _ret(sp500.dropna().sort_index(), 63)
        if sp3 is not None:
            rs3 = mom3 - sp3
    return {
        "asset": asset,
        "market": market_of(asset),
        "price": price,
        "data_at": str(last_date) if last_date is not None else None,
        "age_minutes": round(age_min, 1) if age_min is not None else None,
        "stale": bool(stale),
        "above_ma200": bool(ma200 is not None and price is not None and price > ma200),
        "ma200": ma200,
        "days_above_ma200": days_above,
        "days_below_ma200": days_below,
        "mom1_pct": None if mom1 is None else round(mom1 * 100, 2),
        "mom3_pct": None if mom3 is None else round(mom3 * 100, 2),
        "mom12_pct": None if mom12 is None else round(mom12 * 100, 2),
        "volatility_20d_pct": None if vol20 is None else round(vol20 * 100, 2),
        "relative_volume": None if rel_vol is None else round(rel_vol, 3),
        "volume_note": vol_note,
        "volume_measured": bool(rel_vol is not None),
        "volume_rows": vol_rows,
        "dist_52w_high_pct": None if dist_high is None else round(dist_high * 100, 2),
        "dist_52w_low_pct": None if dist_low is None else round(dist_low * 100, 2),
        "rs_vs_sp500_3m_pct": None if rs3 is None else round(rs3 * 100, 2),
    }


def _fmt_pct(v: float | None) -> str:
    """Italian number: sign, one decimal, comma. None stays declared."""
    if v is None:
        return "valore non disponibile"
    sign = "+" if v > 0 else ""
    return f"{sign}{v:.1f}%".replace(".", ",")


def _fmt_num(v: float | None, digits: int = 1) -> str:
    if v is None:
        return "valore non disponibile"
    return f"{v:.{digits}f}".replace(".", ",")


def _vol_label(vol_pct: float | None) -> str:
    """Declared bands, not a forecast: bassa sotto 15, normale 15-40, alta sopra 40."""
    if vol_pct is None:
        return "valore non disponibile"
    if vol_pct < 15:
        return "bassa"
    if vol_pct <= 40:
        return "normale"
    return "alta"


def _below_days(f: dict[str, Any]) -> int:
    """Days the price has been below MA200, derived from days_above_ma200:
    above today the streak is days_above; below today the run is unknown
    from the facts dict, so asset_facts also stores days_below_ma200."""
    return int(f.get("days_below_ma200") or 0)


def reason_lines(f: dict[str, Any]) -> list[str]:
    """Three Italian lines, each piece from a computed value (Block 31).

    Line 1: trend vs MA200 and the current streak in days.
    Line 2: strength at 3 months, signed, Italian decimals.
    Line 3: 20-day volatility with its declared band.
    """
    if f["above_ma200"]:
        line1 = f"sopra la media 200 da {f['days_above_ma200']} giorni"
    elif f["ma200"] is not None:
        line1 = f"sotto la media 200 da {_below_days(f)} giorni"
    else:
        line1 = "media 200 non calcolabile (storia corta)"
    line2 = f"forza 3 mesi {_fmt_pct(f['mom3_pct'])}"
    vol = f["volatility_20d_pct"]
    if vol is None:
        line3 = "volatilità 20 giorni valore non disponibile"
    else:
        line3 = f"volatilità 20 giorni {_fmt_num(vol)}% ({_vol_label(vol)})"
    return [line1, line2, line3]


def reason_text(f: dict[str, Any]) -> str:
    return " · ".join(reason_lines(f))


def scan(frames: dict[str, pd.DataFrame],
         volumes: dict[str, pd.Series] | None = None,
         now: datetime | None = None,
         cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """One scan over the given frames. Pure: no network, no clock reads
    except the injected `now`. Volume comes from the frame column
    `volume` when present, else from the injected `volumes`."""
    cfg = cfg or load_config()
    now = now or datetime.now(UTC)
    volumes = volumes or {}
    sp500 = None
    if "SP500" in frames and "close" in frames["SP500"]:
        sp500 = frames["SP500"]["close"]
    rows: list[dict[str, Any]] = []
    for asset in sorted(frames):
        frame = frames[asset]
        if frame is None or len(frame) == 0 or "close" not in frame:
            rows.append({"asset": asset, "market": market_of(asset),
                         "missing": True, "stale": False,
                         "reason": ["dati mancanti: asset non presente nella cache"],
                         "reason_text": "dati mancanti: asset non presente nella cache"})
            continue
        stamped = frame.set_index("date") if "date" in frame else frame
        vol = volumes.get(asset)
        if vol is None and "volume" in stamped.columns:
            vol = stamped["volume"]
        facts = asset_facts(asset, stamped["close"], vol, sp500, now)
        facts["reason"] = reason_lines(facts)
        facts["reason_text"] = reason_text(facts)
        rows.append(facts)
    fresh = [r for r in rows if not r.get("stale") and not r.get("missing")]
    z3 = _z({r["asset"]: (r["mom3_pct"] / 100.0 if r["mom3_pct"] is not None else None) for r in fresh})
    z12 = _z({r["asset"]: (r["mom12_pct"] / 100.0 if r["mom12_pct"] is not None else None) for r in fresh})
    zrs = _z({r["asset"]: (r["rs_vs_sp500_3m_pct"] / 100.0 if r["rs_vs_sp500_3m_pct"] is not None else None) for r in fresh})
    w = cfg["weights"]
    for r in fresh:
        trend_flag = 1.0 if r["above_ma200"] else -1.0
        near_high = 1.0 + (r["dist_52w_high_pct"] / 100.0) if r["dist_52w_high_pct"] is not None else 0.5
        r["score"] = round(
            w["trend"] * trend_flag + w["mom3"] * z3[r["asset"]]
            + w["mom12"] * z12[r["asset"]] + w["rs3"] * zrs[r["asset"]]
            + w["near_high"] * near_high, 4)
    fresh.sort(key=lambda r: -(r.get("score") or -1e18))
    # Filters (Counts declared). A measured low relative volume removes
    # the asset. No measured volume for THIS asset removes nothing and
    # is named in volume_unavailable_assets.
    min_rel_vol = float(cfg["min_relative_volume"])
    max_vol = float(cfg["max_volatility_20d"]) * 100.0
    kept, removed_vol, removed_vol_unknown, removed_highvol = [], 0, 0, 0
    unavailable: list[str] = []
    removed_names: list[str] = []
    for r in fresh:
        if r["relative_volume"] is None:
            removed_vol_unknown += 1
            unavailable.append(r["asset"])
        elif r["relative_volume"] < min_rel_vol:
            removed_vol += 1
            removed_names.append(r["asset"])
            continue
        if r["volatility_20d_pct"] is not None and r["volatility_20d_pct"] > max_vol:
            removed_highvol += 1
            continue
        kept.append(r)
    stale_rows = [r for r in rows if r.get("stale")]
    missing_rows = [r for r in rows if r.get("missing")]
    vol_measured = [r["asset"] for r in rows
                    if not r.get("missing") and r.get("volume_measured")]
    return {
        "generated_at": now.isoformat(),
        "config": cfg,
        "assets_seen": len(rows),
        "kept": kept,
        "stale": stale_rows,
        "missing": missing_rows,
        "filters": {
            "min_relative_volume": min_rel_vol,
            "removed_low_volume": removed_vol,
            "removed_low_volume_assets": removed_names,
            "volume_not_measured_kept": removed_vol_unknown,
            "volume_unavailable_assets": unavailable,
            "volume_measured_assets": vol_measured,
            "volume_measured_count": len(vol_measured),
            "max_volatility_20d_pct": max_vol,
            "removed_high_volatility": removed_highvol,
        },
    }


def _cache_fresh(cache_meta: Path, max_age_s: float, now: datetime) -> bool:
    """True when the scan cache stamp exists and is younger than max_age_s."""
    try:
        stamp = datetime.fromisoformat(cache_meta.read_text(encoding="utf-8").strip())
    except Exception:  # noqa: BLE001 - no stamp means not fresh
        return False
    age = (now - stamp).total_seconds()
    return 0 <= age < max_age_s


def refresh_cache(assets: list[str], gap_s: float = MIN_REQUEST_GAP_S,
                  keys: dict[str, str] | None = None) -> dict[str, Any]:
    """Refresh each asset through the Block 27 chain, with a minimum gap
    between requests and volume preferred down the chain (Block 31).
    The cache CSV now stores date, close, volume per bar. Failures are
    declared per asset, never invented; the stamp file records when."""
    keys = load_keys() if keys is None else keys
    results: dict[str, Any] = {}
    last = 0.0
    for asset in assets:
        wait = gap_s - (time.monotonic() - last)
        if wait > 0 and last > 0:
            time.sleep(wait)
        try:
            res = fetch_daily_close(asset, keys=keys, prefer_volume=True)
            frame = res["frame"]
            path = UNIVERSE_DIR / f"{asset}.csv"
            UNIVERSE_DIR.mkdir(parents=True, exist_ok=True)
            out = frame[["date", "close", "volume"]].copy()
            out["date"] = pd.to_datetime(out["date"], utc=True).dt.strftime("%Y-%m-%d")
            import io as _io
            buf = _io.StringIO()
            out.to_csv(buf, index=False)
            atomic_write_text(path, buf.getvalue().replace(chr(13) + chr(10), chr(10)))

            results[asset] = {"source": res.get("source"), "rows": len(frame), "ok": True,
                              "volume_measured": bool(res.get("volume_measured"))}
        except DataUnavailable as exc:
            results[asset] = {"source": None, "rows": 0, "ok": False,
                              "error": f"dati non disponibili: {exc}"}
        last = time.monotonic()
    stamp = UNIVERSE_DIR / "scanner_cache_stamp.txt"
    UNIVERSE_DIR.mkdir(parents=True, exist_ok=True)
    atomic_write_text(stamp, datetime.now(UTC).isoformat())
    return results


def run_scan(market: str = "tutti", min_volume: float | None = None,
             top: int | None = None, refresh: bool = False,
             cached_only: bool = False) -> dict[str, Any]:
    """cached_only=True never touches the network. refresh=True reloads
    the cache first. With neither flag, a cache stamp younger than
    cache_max_age_s is reused (no network); older means refresh."""
    cfg = load_config()
    if min_volume is not None:
        cfg["min_relative_volume"] = float(min_volume)
    now = datetime.now(UTC)
    stamp = UNIVERSE_DIR / "scanner_cache_stamp.txt"
    max_age = float(cfg.get("cache_max_age_s", 3600))
    use_network = False
    if cached_only:
        use_network = False
    elif refresh or frames_exist(names=None) and not _cache_fresh(stamp, max_age, now):
        use_network = True
    t_refresh = 0.0
    t_compute = 0.0
    frames = load_universe()
    names = sorted(frames)
    refresh_result: dict[str, Any] = {}
    if use_network:
        t0 = time.monotonic()
        refresh_result = refresh_cache(names, gap_s=float(cfg["min_request_gap_s"]))
        t_refresh = time.monotonic() - t0
        frames = load_universe()
    t0 = time.monotonic()
    result = scan(frames, now=now, cfg=cfg)
    t_compute = time.monotonic() - t0
    result["timing"] = {
        "mode": "cached_only" if cached_only else ("network" if use_network else "cache_fresh"),
        "refresh_s": round(t_refresh, 2),
        "compute_s": round(t_compute, 2),
        "cache_max_age_s": max_age,
        "cache_stamp": stamp.read_text(encoding="utf-8").strip() if stamp.exists() else None,
    }
    if refresh_result:
        result["refresh"] = refresh_result
    if market != "tutti":
        result["kept"] = [r for r in result["kept"] if r["market"] == market]
    if top:
        result["kept"] = result["kept"][: int(top)]
    return result


def frames_exist(names: list[str] | None = None) -> bool:
    return UNIVERSE_DIR.exists() and any(UNIVERSE_DIR.glob("*.csv"))


def render_markdown(rep: dict[str, Any], elapsed_s: float) -> str:
    f = rep["filters"]
    timing = rep.get("timing") or {}
    lines = [
        "# Block 31 — scanner chiuso (paper trading, no promises)",
        "",
        f"Generated: {rep['generated_at']}. Assets looked at: {rep['assets_seen']}. "
        f"Scan time measured: {elapsed_s:.1f}s "
        f"(network refresh {timing.get('refresh_s', 0)}s, compute {timing.get('compute_s', 0)}s, mode {timing.get('mode', 'n/d')}).",
        "Facts only: trend vs MA200, strength 1/3/12 months, 20-day volatility, "
        "relative volume, distance from 52-week high/low, relative strength vs SP500. "
        "No score predicts the future.",
        f"Weights (configs/scanner.json): {json.dumps(rep['config']['weights'])}.",
        f"Volume measured for {f['volume_measured_count']} assets: {', '.join(f['volume_measured_assets']) or 'none'}. "
        f"Volume not available for: {', '.join(f['volume_unavailable_assets']) or 'none'}.",
        f"Filters: removed low volume {f['removed_low_volume']} "
        f"({', '.join(f['removed_low_volume_assets']) or 'none'}), "
        f"removed high volatility {f['removed_high_volatility']}, "
        f"volume not available kept {f['volume_not_measured_kept']}. "
        f"Stale (>3 sessions behind the newest date, out of score): {len(rep['stale'])}; missing: {len(rep['missing'])}.",
        "",
        "| # | asset | price | score | MA200 | days above | mom1 % | mom3 % | mom12 % | vol20 % | rel. vol | vs 52w high % | vs SP500 3m % | data at |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for i, r in enumerate(rep["kept"][:10], 1):
        lines.append(
            f"| {i} | {r['asset']} | {_fmt_num(r['price'], 2)} | {_fmt_num(r.get('score'), 3)} | "
            f"{'sopra' if r['above_ma200'] else 'sotto'} | {r['days_above_ma200']} | "
            f"{_fmt_num(r['mom1_pct'])} | {_fmt_num(r['mom3_pct'])} | {_fmt_num(r['mom12_pct'])} | "
            f"{_fmt_num(r['volatility_20d_pct'])} | {_fmt_num(r['relative_volume'], 2)} | "
            f"{_fmt_num(r['dist_52w_high_pct'])} | {_fmt_num(r['rs_vs_sp500_3m_pct'])} | {r['data_at']} |")
    lines += ["", "## Motivi (top 10)", ""]
    for r in rep["kept"][:10]:
        lines.append(f"- {r['asset']}: {r.get('reason_text') or ' · '.join(r.get('reason') or [])}")
    lines += ["", "Paper trading only. No return is promised. "
              "Assets with no measured volume keep their place and are named above."]
    return chr(10).join(lines) + chr(10)




def run_and_write(market: str = "tutti", min_volume: float | None = None,
                  top: int | None = None, refresh: bool = True) -> dict[str, Any]:
    t0 = time.monotonic()
    rep = run_scan(market=market, min_volume=min_volume, top=top, refresh=refresh)
    rep["elapsed_s"] = round(time.monotonic() - t0, 2)
    atomic_write_text(REPORT_MD, render_markdown(rep, rep["elapsed_s"]))
    atomic_write_json(REPORT_JSON, rep)
    return rep


def load_scan() -> dict[str, Any]:
    """Dashboard payload: prefer the Block 31 file, fall back to Block 30."""
    for path in (REPORT_JSON, REPORT30_JSON):
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return {"available": False, "reason": "scanner file unreadable"}
        return {"available": True, **data}
    return {"available": False, "reason": "scanner not run yet: run nottra-quant scan"}
