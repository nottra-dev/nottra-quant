"""Block 57: test degli indicatori (valori noti per categoria + struttura del catalogo)."""
import json
import math
from pathlib import Path

from nottra_quant.indicator_catalog import CATALOG
from nottra_quant.indicators import (
    Series,
    atr,
    mean,
    median,
    obv,
    rsi,
    sma,
    std,
    sum_,
)

ROOT = Path(__file__).resolve().parents[1]

SCALAR_NAMES = {"mean", "median", "std", "var", "sum_", "min_", "max_", "range_", "count", "skew", "kurtosis", "RV"}
PATTERN_NAMES = {"doji", "hammer", "shooting_star"}


def _series(c, h=None, low=None, v=None):
    n = len(c)
    if h is None:
        h = [x + 0.5 for x in c]
    if low is None:
        low = [x - 0.5 for x in c]
    if v is None:
        v = [1.0] * n
    return Series(list(c), list(h), list(low), list(c), list(v))


def _real_series():
    data = json.loads((ROOT / "reports" / "live_intraday.json").read_text(encoding="utf-8"))
    entry = data["symbols"]["BTC"]["timeframes"]["1h"]
    from nottra_quant.indicators import series_from_candles

    return series_from_candles(entry["candles"])


def test_sma_known_value():
    s = _series([1, 2, 3, 4, 5])
    out = [round(x, 6) for x in sma(s, 3)]
    assert out == [1.0, 1.5, 2.0, 3.0, 4.0]


def test_rsi_known_value():
    s = _series([10, 12, 11, 13, 12, 14])
    out = rsi(s, 2)
    for i in range(6):
        assert 0.0 <= out[i] <= 100.0
    assert round(out[2], 2) == 66.67
    assert round(out[3], 2) == 66.67


def test_atr_known_value():
    s = _series([10, 12, 11, 13, 12, 14])
    out = [round(x, 4) for x in atr(s, 2)]
    assert out == [1.0, 1.75, 2.0, 2.0, 2.0, 2.0]


def test_obv_known_value():
    s = _series([10, 12, 11, 13, 12, 14])
    out = [round(x, 4) for x in obv(s)]
    assert out == [20.0, 32.0, 43.0, 56.0, 68.0, 82.0]


def test_statistics_known_values():
    s = _series([1, 2, 3])
    assert round(mean(s), 6) == 2.0
    assert round(median(s), 6) == 2.0
    assert round(std(s), 6) == round((2 / 3) ** 0.5, 6)
    assert round(sum_(s), 6) == 6.0


def test_catalog_total_and_categories():
    counted = [r for r in CATALOG if r["func"] is not None]
    orderflow = [r for r in CATALOG if r["func"] is None]
    assert len(CATALOG) >= 800
    assert len(counted) >= 800
    assert len(orderflow) == 3
    cats = {r["category"] for r in counted}
    assert {"trend", "momentum", "volatilità", "volume", "statistiche"} <= cats


def test_catalog_structure_on_real_series():
    s = _real_series()
    n = len(s.c)
    for r in CATALOG:
        if r["func"] is None:
            continue
        out = r["func"](s, **r["params"])
        name = r["name"]
        if name in SCALAR_NAMES:
            assert isinstance(out, (int, float)), (name, type(out))
            assert math.isfinite(out), (name, out)
        elif name in PATTERN_NAMES:
            expected_len = n if name == "doji" else n - 2
            assert len(out) == expected_len, (name, len(out), expected_len)
        else:
            assert len(out) == n, (name, len(out), n)
            for x in out:
                assert math.isfinite(x), (name, x)
