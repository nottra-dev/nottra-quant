"""Misura prestazioni del catalogo di indicatori su 500 candele reali."""
import json
import time
import tracemalloc
from pathlib import Path

from nottra_quant.indicator_catalog import CATALOG
from nottra_quant.indicators import series_from_candles

ROOT = Path(__file__).resolve().parents[1]


def load_series():
    data = json.loads((ROOT / "reports" / "live_intraday.json").read_text(encoding="utf-8"))
    entry = data["symbols"]["BTC"]["timeframes"]["1h"]
    return series_from_candles(entry["candles"])


def main():
    s = load_series()
    per = {}
    total = 0.0
    for r in CATALOG:
        if r["func"] is None:
            continue
        t0 = time.perf_counter()
        r["func"](s, **r["params"])
        dt = (time.perf_counter() - t0) * 1000.0
        per[r["name"]] = dt
        total += dt
    t0 = time.perf_counter()
    for r in CATALOG:
        if r["func"] is not None:
            r["func"](s, **r["params"])
    full_ms = (time.perf_counter() - t0) * 1000.0
    tracemalloc.start()
    for r in CATALOG:
        if r["func"] is not None:
            r["func"](s, **r["params"])
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    result = {
        "candles": len(s.c),
        "indicators": len(per),
        "total_ms": round(total, 3),
        "full_catalog_ms": round(full_ms, 3),
        "per_indicator_ms": {k: round(v, 4) for k, v in per.items()},
        "peak_memory_bytes": peak,
    }
    (ROOT / "reports" / "block57_perf.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps(result, indent=1)[:1500])


if __name__ == "__main__":
    main()
