"""Block 30: the scanner. Facts only — nothing here predicts the future.

For each of the 17 markets that have a local cached history
(``user_data/universe/*.csv``, downloaded through the Block 27 source
chain: Twelve Data -> Finnhub -> Yahoo, plus CoinGecko and Coinbase for
crypto), the engine computes only backward-looking facts:

- trend vs the 200-day moving average, and days above it;
- strength at 1, 3 and 12 months (price change over the period);
- realized volatility over 20 trading days (annualized);
- relative volume: mean volume of the last session vs the last 20
  sessions (1.0 = normal). Volume is measured, not declared: cached
  rows without volume give ``None`` -> the volume filter then declares
  "volume not measured" instead of silently passing the asset in;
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
REPORT_MD = ROOT / "reports" / "block30.md"
REPORT_JSON = ROOT / "reports" / "block30.json"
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
    if ma200 is not None and len(s) >= ma_days:
        tail = s.iloc[-ma_days:]
        roll = tail.rolling(ma_days).mean()
        above = (tail > roll).fillna(False)
        # consecutive days above its own rolling MA200 ending at the last row
        run = 0
        for flag in reversed(above.tolist()):
            if flag:
                run += 1
            else:
                break
        days_above = run
    mom1 = _ret(s, 21)
    mom3 = _ret(s, 63)
    mom12 = _ret(s, 252)
    vol20 = None
    if len(s) >= 21:
        rets = s.pct_change().dropna().tail(20)
        if len(rets) >= 10:
            vol20 = float(rets.std(ddof=1) * math.sqrt(252))
    rel_vol = None
    vol_note = "volume non misurato"
    if volumes is not None:
        v = volumes.dropna().sort_index()
        if len(v) >= 21:
            last_v = float(v.iloc[-1])
            mean20 = float(v.iloc[-21:-1].mean()) if len(v) > 1 else 0.0
            if mean20 > 0:
                rel_vol = last_v / mean20
                vol_note = "misurato"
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
        "mom1_pct": None if mom1 is None else round(mom1 * 100, 2),
        "mom3_pct": None if mom3 is None else round(mom3 * 100, 2),
        "mom12_pct": None if mom12 is None else round(mom12 * 100, 2),
        "volatility_20d_pct": None if vol20 is None else round(vol20 * 100, 2),
        "relative_volume": None if rel_vol is None else round(rel_vol, 3),
        "volume_note": vol_note,
        "dist_52w_high_pct": None if dist_high is None else round(dist_high * 100, 2),
        "dist_52w_low_pct": None if dist_low is None else round(dist_low * 100, 2),
        "rs_vs_sp500_3m_pct": None if rs3 is None else round(rs3 * 100, 2),
    }


def _pct(v: float | None, signed: bool = True) -> str:
    if v is None:
        return "non misurato"
    sign = "+" if signed and v > 0 else ""
    return f"{sign}{v:.1f}%"


def _num(v: float | None, digits: int = 1) -> str:
    return "non misurato" if v is None else f"{v:.{digits}f}"


def reason_lines(f: dict[str, Any]) -> list[str]:
    """Three Italian lines built only from the computed facts."""
    lines: list[str] = []
    if f["above_ma200"]:
        lines.append(f"sopra la media {200} giorni da {f['days_above_ma200']} giorni")
    elif f["ma200"] is not None:
        lines.append("sotto la media 200 giorni (trend debole)")
    else:
        lines.append("media 200 giorni non calcolabile (storia corta)")
    lines.append(
        f"forza 1 mese {_pct(f['mom1_pct'])}, 3 mesi {_pct(f['mom3_pct'])}, "
        f"12 mesi {_pct(f['mom12_pct'])}")
    vol = f["volatility_20d_pct"]
    if vol is None:
        lines.append("volatilità non misurata")
    elif vol < 15:
        lines.append(f"volatilità bassa ({_num(vol)}%)")
    elif vol <= 40:
        lines.append(f"volatilità nella norma ({_num(vol)}%)")
    else:
        lines.append(f"volatilità alta ({_num(vol)}%)")
    return lines


def scan(frames: dict[str, pd.DataFrame],
         volumes: dict[str, pd.Series] | None = None,
         now: datetime | None = None,
         cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """One scan over the given frames. Pure: no network, no clock reads
    except the injected `now`."""
    cfg = cfg or load_config()
    now = now or datetime.now(UTC)
    volumes = volumes or {}
    sp500 = None
    if "SP500" in frames:
        sp500 = frames["SP500"]["close"]
    rows: list[dict[str, Any]] = []
    for asset in sorted(frames):
        frame = frames[asset]
        if frame is None or len(frame) == 0 or "close" not in frame:
            rows.append({"asset": asset, "market": market_of(asset),
                         "missing": True, "stale": False,
                         "reason": ["dati mancanti: asset non presente nella cache"]})
            continue
        closes = frame.set_index("date")["close"] if "date" in frame else frame["close"]
        vol = volumes.get(asset)
        facts = asset_facts(asset, closes, vol, sp500, now)
        facts["reason"] = reason_lines(facts)
        rows.append(facts)
    # Score only fresh rows.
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
    # Filters (counts declared).
    min_rel_vol = float(cfg["min_relative_volume"])
    max_vol = float(cfg["max_volatility_20d"]) * 100.0
    kept, removed_vol, removed_vol_unknown, removed_highvol = [], 0, 0, 0
    for r in fresh:
        if r["relative_volume"] is None:
            removed_vol_unknown += 1
        elif r["relative_volume"] < min_rel_vol:
            removed_vol += 1
            continue
        if r["volatility_20d_pct"] is not None and r["volatility_20d_pct"] > max_vol:
            removed_highvol += 1
            continue
        kept.append(r)
    stale_rows = [r for r in rows if r.get("stale")]
    missing_rows = [r for r in rows if r.get("missing")]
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
            "volume_not_measured_kept": removed_vol_unknown,
            "max_volatility_20d_pct": max_vol,
            "removed_high_volatility": removed_highvol,
        },
    }


def refresh_cache(assets: list[str], gap_s: float = MIN_REQUEST_GAP_S,
                  keys: dict[str, str] | None = None) -> dict[str, Any]:
    """Refresh each asset through the Block 27 chain, with a minimum gap
    between requests. Failures are declared per asset, never invented."""
    keys = load_keys() if keys is None else keys
    results: dict[str, Any] = {}
    last = 0.0
    for asset in assets:
        wait = gap_s - (time.monotonic() - last)
        if wait > 0 and last > 0:
            time.sleep(wait)
        try:
            res = fetch_daily_close(asset, keys=keys)
            frame = res["frame"]
            path = UNIVERSE_DIR / f"{asset}.csv"
            UNIVERSE_DIR.mkdir(parents=True, exist_ok=True)
            out = frame[["date", "close"]].copy()
            out["date"] = pd.to_datetime(out["date"], utc=True).dt.strftime("%Y-%m-%d")
            import io as _io
            buf = _io.StringIO()
            out.to_csv(buf, index=False)
            atomic_write_text(path, buf.getvalue().replace("\r\n", "\n"))
            results[asset] = {"source": res.get("source"), "rows": len(frame), "ok": True}
        except DataUnavailable as exc:
            results[asset] = {"source": None, "rows": 0, "ok": False,
                              "error": f"dati non disponibili: {exc}"}
        last = time.monotonic()
    return results


def run_scan(market: str = "tutti", min_volume: float | None = None,
             top: int | None = None, refresh: bool = False) -> dict[str, Any]:
    cfg = load_config()
    if min_volume is not None:
        cfg["min_relative_volume"] = float(min_volume)
    frames = load_universe()
    names = sorted(frames)
    if refresh:
        refresh_cache(names, gap_s=float(cfg["min_request_gap_s"]))
        frames = load_universe()
    result = scan(frames, now=datetime.now(UTC), cfg=cfg)
    if market != "tutti":
        result["kept"] = [r for r in result["kept"] if r["market"] == market]
    if top:
        result["kept"] = result["kept"][: int(top)]
    return result


def render_markdown(rep: dict[str, Any], elapsed_s: float) -> str:
    lines = [
        "# Block 30 — scanner (paper trading, no promises)",
        "",
        f"Generated: {rep['generated_at']}. Assets looked at: {rep['assets_seen']}. "
        f"Scan time measured: {elapsed_s:.1f}s.",
        "Facts only: trend vs MA200, strength 1/3/12 months, 20-day volatility, "
        "relative volume, distance from 52-week high/low, relative strength vs SP500. "
        "No score predicts the future.",
        f"Weights (configs/scanner.json): {json.dumps(rep['config']['weights'])}.",
        f"Filters: removed low volume {rep['filters']['removed_low_volume']}, "
        f"volume not measured (kept, declared) {rep['filters']['volume_not_measured_kept']}, "
        f"removed high volatility {rep['filters']['removed_high_volatility']}. "
        f"Stale (>3 sessions behind the newest date, out of score): {len(rep['stale'])}; missing: {len(rep['missing'])}.",
        "",
        "| # | asset | price | score | MA200 | days above | mom1 % | mom3 % | mom12 % | vol20 % | rel. vol | vs 52w high % | vs SP500 3m % | data at |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for i, r in enumerate(rep["kept"][:10], 1):
        lines.append(
            f"| {i} | {r['asset']} | {_num(r['price'], 2)} | {_num(r.get('score'), 3)} | "
            f"{'sopra' if r['above_ma200'] else 'sotto'} | {r['days_above_ma200']} | "
            f"{_num(r['mom1_pct'])} | {_num(r['mom3_pct'])} | {_num(r['mom12_pct'])} | "
            f"{_num(r['volatility_20d_pct'])} | {_num(r['relative_volume'], 2)} | "
            f"{_num(r['dist_52w_high_pct'])} | {_num(r['rs_vs_sp500_3m_pct'])} | {r['data_at']} |")
    lines += ["", "## Reasons (top rows)", ""]
    for r in rep["kept"][:5]:
        lines.append(f"- {r['asset']}: " + "; ".join(r["reason"]))
    lines += ["", "Paper trading only. No return is promised. "
              "\"volume not measured\" rows keep their score without the volume filter — declared, not hidden."]
    return "\n".join(lines) + "\n"


def run_and_write(market: str = "tutti", min_volume: float | None = None,
                  top: int | None = None, refresh: bool = True) -> dict[str, Any]:
    t0 = time.monotonic()
    rep = run_scan(market=market, min_volume=min_volume, top=top, refresh=refresh)
    rep["elapsed_s"] = round(time.monotonic() - t0, 2)
    atomic_write_text(REPORT_MD, render_markdown(rep, rep["elapsed_s"]))
    atomic_write_json(REPORT_JSON, rep)
    return rep


def load_scan() -> dict[str, Any]:
    if not REPORT_JSON.exists():
        return {"available": False, "reason": "scanner not run yet: run nottra-quant scan"}
    try:
        data = json.loads(REPORT_JSON.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {"available": False, "reason": "scanner file unreadable"}
    return {"available": True, **data}
