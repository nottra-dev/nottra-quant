"""Genera site/footprint.json da reports/block58_trades.json."""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from nottra_quant.footprint import compute_footprint
from nottra_quant.volume_profile import tpo_profile, volume_profile

ROOT = Path(__file__).resolve().parents[1]
TRADES = ROOT / "reports" / "block58_trades.json"
OUT = ROOT / "site" / "footprint.json"

BIN_SIZE = 2.0
TF_MINUTES = 1
STALE_AFTER = 300
REFRESH = 60


def main() -> None:
    raw = json.loads(TRADES.read_text(encoding="utf-8"))
    trades = raw["trades"]
    # bina i prezzi per il profilo
    binned = []
    for t in trades:
        binned.append({
            "price": round(float(t["price"]) / BIN_SIZE) * BIN_SIZE,
            "volume": t["volume"],
            "side": t["side"],
            "time_utc": t["time_utc"],
        })
    candles = compute_footprint(binned, TF_MINUTES)
    # serializza levels come dict price-> {buy,sell}; converti float keys a str
    ser_candles = []
    for c in candles:
        levels = {str(p): v for p, v in c["levels"].items()}
        ser_candles.append({
            "open_time": c.get("open_time"),
            "trade_count": c["trade_count"],
            "open": c["open"],
            "high": c["high"],
            "low": c["low"],
            "close": c["close"],
            "total_volume": c["total_volume"],
            "buy_volume": c["buy_volume"],
            "sell_volume": c["sell_volume"],
            "delta": c["delta"],
            "cumulative_delta": c["cumulative_delta"],
            "delta_at_close": c["delta_at_close"],
            "max_delta": c["max_delta"],
            "min_delta": c["min_delta"],
            "levels": levels,
            "imbalances": c["imbalances"],
            "stacked_imbalances": c["stacked_imbalances"],
            "absorptions": c["absorptions"],
            "divergence": c["divergence"],
        })
    # open_time non e' nel candle: ricava dal primo trade del bucket? compute_candle non lo salva.
    # ricostruisci open_time dai trade: raggruppa come footprint.group_trades_by_candle
    from nottra_quant.footprint import group_trades_by_candle
    buckets = group_trades_by_candle(binned, TF_MINUTES)
    for i, b in enumerate(buckets):
        if i < len(ser_candles):
            ser_candles[i]["open_time"] = b[0]["time_utc"]
            ser_candles[i]["close_time"] = b[-1]["time_utc"]

    profile = volume_profile(binned, BIN_SIZE)
    # converti bins keys
    profile["bins"] = {str(p): v for p, v in profile["bins"].items()}
    profile["hvn"] = [float(x) for x in profile["hvn"]]
    profile["lvn"] = [float(x) for x in profile["lvn"]]
    profile["poc"] = float(profile["poc"]) if profile["poc"] is not None else None
    profile["vah"] = float(profile["vah"]) if profile["vah"] is not None else None
    profile["val"] = float(profile["val"]) if profile["val"] is not None else None

    tpo = tpo_profile(binned, BIN_SIZE, 30)
    tpo["tpo_bins"] = {str(p): v for p, v in tpo["tpo_bins"].items()}
    if tpo["poc"] is not None:
        tpo["poc"] = float(tpo["poc"])
    if tpo["initial_balance_high"] is not None:
        tpo["initial_balance_high"] = float(tpo["initial_balance_high"])
    if tpo["initial_balance_low"] is not None:
        tpo["initial_balance_low"] = float(tpo["initial_balance_low"])
    tpo["extensions"] = [float(x) for x in tpo["extensions"]]

    now = datetime.now(UTC)
    doc = {
        "schema": "footprint/v1",
        "source": "Kraken pubblico (Trades)",
        "symbol": "XBTUSD",
        "trade_count": len(trades),
        "coverage_from": raw.get("meta", {}).get("coverage_from"),
        "coverage_to": raw.get("meta", {}).get("coverage_to"),
        "generated_at_utc": now.isoformat(),
        "generated_at_rome": now.astimezone(ZoneInfo("Europe/Rome")).isoformat(),
        "stale_after_seconds": STALE_AFTER,
        "refresh_interval_seconds": REFRESH,
        "timeframe_minutes": TF_MINUTES,
        "bin_size": BIN_SIZE,
        "candles": ser_candles,
        "profile": profile,
        "tpo": tpo,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {OUT} candles={len(ser_candles)} trades={len(trades)}")


if __name__ == "__main__":
    main()
