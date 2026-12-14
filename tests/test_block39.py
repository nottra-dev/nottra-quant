"""Block 39 tests: partial exit blends, trailing runner, held-loser check.

All fixtures are synthetic candles built here; no live data, no network.
The blend math is checked by hand: entry cost on entry, cost again on
each exit half, fractions summing to the whole position.
"""

from __future__ import annotations

import json

import pandas as pd
import pytest

from nottra_quant import scaling_search as ss
from nottra_quant.chart import _held_longer_check
from nottra_quant.config_search import expectancy_pct, summarize


def _frame(rows: list[tuple[str, float, float, float, float]]) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=["date", "open", "high", "low", "close"])
    df["date"] = pd.to_datetime(df["date"], utc=True)
    df["volume"] = 1.0
    return df


def _signals(n: int, true_at: set[int]) -> pd.Series:
    return pd.Series([i in true_at for i in range(n)])


# entry at 100 (next-open after signal on row 0). ATR at entry index is
# computed from the frame; use a wide target/stop by building a flat
# warmup then a controlled move. BTC per-side cost = 0.15%.
PER_SIDE_BTC = 0.0015


def test_blend_math_half_at_target_half_at_second():
    # entry 100, first half at 110, second half at 120, cost 0.15% a side
    ret = ss._blend_ret(100.0, [(0.5, 110.0), (0.5, 120.0)], PER_SIDE_BTC)
    entry_eff = 100.0 * (1 + PER_SIDE_BTC)
    expected = 100.0 * (
        0.5 * (110.0 * (1 - PER_SIDE_BTC) / entry_eff - 1.0)
        + 0.5 * (120.0 * (1 - PER_SIDE_BTC) / entry_eff - 1.0)
    )
    assert ret == pytest.approx(expected, rel=1e-9)
    # gross would be 15%; costs shave it a little, sign stays positive
    assert 14.0 < ret < 15.0


def test_blend_full_exit_matches_single():
    ret = ss._blend_ret(100.0, [(1.0, 110.0)], PER_SIDE_BTC)
    entry_eff = 100.0 * (1 + PER_SIDE_BTC)
    expected = (110.0 * (1 - PER_SIDE_BTC) / entry_eff - 1.0) * 100.0
    assert ret == pytest.approx(expected, rel=1e-9)


def test_expectancy_with_multiple_take_profits():
    # expectancy over blended trade returns: two wins, one loss.
    # expectancy_pct takes (win_rate, avg_win, avg_loss): 2/3 * 8 + 1/3 * -4 = 4
    rets = [10.0, -4.0, 6.0]
    assert expectancy_pct(2.0 / 3.0, 8.0, -4.0) == pytest.approx(4.0)
    row = summarize([{"ret_pct": r} for r in rets])
    assert row["n"] == 3
    assert row["win_rate_pct"] == pytest.approx(66.67, abs=0.01)
    assert row["avg_win_pct"] == pytest.approx(8.0)
    assert row["avg_loss_pct"] == pytest.approx(-4.0)
    assert row["win_loss_ratio"] == pytest.approx(2.0)
    assert row["expectancy_pct"] == pytest.approx(4.0)


def test_scaled_exit_closes_half_then_runner():
    # Warmup bars give a stable ATR. Entry (open of bar 16) = 100.
    rows: list[tuple[str, float, float, float, float]] = []
    base = pd.Timestamp("2024-01-01", tz="UTC")
    for i in range(16):
        d = (base + pd.Timedelta(days=i)).strftime("%Y-%m-%d")
        rows.append((d, 100.0, 101.0, 99.0, 100.0))
    # entry bar: open 100, drifts up
    rows.append(((base + pd.Timedelta(days=16)).strftime("%Y-%m-%d"), 100.0, 103.0, 99.5, 102.0))
    # big up bar touches first target (and second, but first must book first)
    rows.append(((base + pd.Timedelta(days=17)).strftime("%Y-%m-%d"), 102.0, 112.0, 101.0, 111.0))
    # runner continues up to the second target
    rows.append(((base + pd.Timedelta(days=18)).strftime("%Y-%m-%d"), 111.0, 120.0, 110.0, 119.0))
    # a couple of quiet bars so indexes line up
    rows.append(((base + pd.Timedelta(days=19)).strftime("%Y-%m-%d"), 119.0, 120.0, 118.0, 119.0))
    frame = _frame(rows)
    signals = _signals(len(frame), {15})
    trades = ss.simulate_scaled(
        frame, signals, symbol="BTC/USD",
        target_atr=1.0, stop_atr=2.0, scaled=True,
        min_hold_candles=0, require_edge=False,
    )
    assert trades, "expected a scaled trade"
    t = trades[0]
    assert t["scaled"] is True
    assert t["reason"] == "second_target"
    assert t["runner_fraction"] == pytest.approx(0.5)
    # blended return must sit between the first-half and second-half returns
    first_ret = ss._blend_ret(t["entry"], [(1.0, t["first_price"])], PER_SIDE_BTC)
    second_ret = ss._blend_ret(t["entry"], [(1.0, t["runner_price"])], PER_SIDE_BTC)
    assert first_ret < t["ret_pct"] < second_ret or t["ret_pct"] == pytest.approx(
        0.5 * first_ret + 0.5 * second_ret, rel=1e-6
    )


def test_unscaled_exit_closes_all_at_first_target():
    rows: list[tuple[str, float, float, float, float]] = []
    base = pd.Timestamp("2024-01-01", tz="UTC")
    for i in range(16):
        d = (base + pd.Timedelta(days=i)).strftime("%Y-%m-%d")
        rows.append((d, 100.0, 101.0, 99.0, 100.0))
    rows.append(((base + pd.Timedelta(days=16)).strftime("%Y-%m-%d"), 100.0, 103.0, 99.5, 102.0))
    rows.append(((base + pd.Timedelta(days=17)).strftime("%Y-%m-%d"), 102.0, 112.0, 101.0, 111.0))
    rows.append(((base + pd.Timedelta(days=18)).strftime("%Y-%m-%d"), 111.0, 120.0, 110.0, 119.0))
    frame = _frame(rows)
    signals = _signals(len(frame), {15})
    trades = ss.simulate_scaled(
        frame, signals, symbol="BTC/USD",
        target_atr=1.0, stop_atr=2.0, scaled=False,
        min_hold_candles=0, require_edge=False,
    )
    assert trades
    assert trades[0]["scaled"] is False
    assert trades[0]["reason"] == "take_profit"


def test_runner_stop_never_below_breakeven():
    # After the first target, a pullback must not close the runner below
    # break-even (entry grossed up by the round-trip cost).
    rows: list[tuple[str, float, float, float, float]] = []
    base = pd.Timestamp("2024-01-01", tz="UTC")
    for i in range(16):
        d = (base + pd.Timedelta(days=i)).strftime("%Y-%m-%d")
        rows.append((d, 100.0, 101.0, 99.0, 100.0))
    rows.append(((base + pd.Timedelta(days=16)).strftime("%Y-%m-%d"), 100.0, 103.0, 99.5, 102.0))
    rows.append(((base + pd.Timedelta(days=17)).strftime("%Y-%m-%d"), 102.0, 112.0, 101.0, 111.0))
    # pullback bar: low dives, but stays above break-even 100*1.003=100.3
    rows.append(((base + pd.Timedelta(days=18)).strftime("%Y-%m-%d"), 111.0, 111.5, 100.5, 105.0))
    rows.append(((base + pd.Timedelta(days=19)).strftime("%Y-%m-%d"), 105.0, 106.0, 104.0, 105.0))
    frame = _frame(rows)
    signals = _signals(len(frame), {15})
    trades = ss.simulate_scaled(
        frame, signals, symbol="BTC/USD",
        target_atr=1.0, stop_atr=2.0, scaled=True,
        min_hold_candles=0, require_edge=False,
    )
    assert trades
    t = trades[0]
    breakeven = 100.0 * 1.003
    # the runner leg price (trailing stop or breakeven) is never below breakeven
    assert t.get("runner_price", breakeven) >= breakeven - 1e-9
    # blended result still positive thanks to the first half
    assert t["ret_pct"] > 0


def test_declaration_declares_periods_and_costs():
    payload = ss.declaration_payload()
    assert payload.get("block") == 39
    assert payload.get("declared_before_grid") is True
    periods = payload.get("periods") or {}
    assert periods.get("selection") == "2019-01-01..2023-12-31"
    assert periods.get("verification") == "2024-01-01..2026-06-01 (never seen in the grid)"
    costs = payload.get("costs_declared") or {}
    for sym in ("BTC/USD", "EUR/USD", "GBP/USD", "USD/JPY", "XAU/USD", "SPY", "QQQ", "GLD"):
        assert sym in costs, sym
        assert costs[sym].get("round_trip_pct") is not None
        assert costs[sym].get("source")
    rule = payload.get("scaling_rule") or {}
    assert rule.get("first_fraction") == 0.5
    assert "second" in str(rule).lower()


def test_best_selection_never_picks_negative_expectancy():
    rows = [
        {"target_atr": 0.25, "stop_atr": 0.5, "n": 50, "win_rate_pct": 95.0,
         "avg_win_pct": 0.1, "avg_loss_pct": -1.0, "win_loss_ratio": 0.1,
         "expectancy_pct": -0.4},
        {"target_atr": 1.0, "stop_atr": 1.5, "n": 40, "win_rate_pct": 60.0,
         "avg_win_pct": 2.0, "avg_loss_pct": -1.0, "win_loss_ratio": 2.0,
         "expectancy_pct": 0.4},
    ]
    best = ss._best_on_selection(rows)
    assert best is not None
    assert best["target_atr"] == 1.0  # positive expectancy beats high win rate


def test_held_longer_counts_only_clear_wins(monkeypatch):
    # Two synthetic losses. Yahoo fetch is monkeypatched via the local
    # cache path: simplest is to monkeypatch _yahoo_candles successor by
    # patching _coinbase_cache to the Yahoo-like frame is fragile, so we
    # patch requests inside chart._held_longer_check through the module.
    import nottra_quant.chart as chart_mod

    fake = _frame([
        ("2026-12-10", 100.0, 101.0, 99.0, 100.0),
        ("2026-12-11", 100.0, 105.0, 99.5, 104.0),   # reaches breakeven first
        ("2026-12-12", 104.0, 105.0, 104.0, 104.5),
        ("2026-12-13", 104.0, 105.0, 90.0, 95.0),    # dives -1% later
    ])

    def fake_coinbase(symbol, timeframe):  # type: ignore[no-untyped-def]
        return fake.copy()

    monkeypatch.setattr(chart_mod, "_coinbase_cache", fake_coinbase)
    rows = [
        {"outcome": "chiusura in perdita", "close_date": "2026-12-10T10:00:00+00:00",
         "open_rate": 100.0, "close_rate": 100.0},
        {"outcome": "chiusura in perdita", "close_date": "2026-12-12T10:00:00+00:00",
         "open_rate": 100.0, "close_rate": 100.0},
    ]
    out = chart_mod._held_longer_check(rows, now=None)
    # second loss: window after 12-12 has the dive on 12-13 before any
    # later breakeven re-touch on a NEW candle -> counts only if BE first.
    # 12-13 high 105 >= breakeven 100.3 AND low 90 <= down 99 in the SAME
    # candle -> conservative: not a win.
    assert out["checked_with_data"] == 2
    assert out["would_win"] == 1
    assert out["granularity"] == "1d"


def test_held_longer_no_losses():
    out = _held_longer_check([], now=None)
    assert out["would_win"] is None
    assert out["losses_checked"] == 0


def test_report_declares_unavailable_symbol_honestly(tmp_path, monkeypatch):
    # A symbol whose candles cannot load must be declared, not filled in.
    monkeypatch.setattr(
        ss, "load_symbol_frame",
        lambda sym: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    result = ss.run_block39()
    assert result["per_symbol"]["BTC/USD"]["available"] is False
    assert "boom" in result["per_symbol"]["BTC/USD"]["reason"]


def test_scaling_report_files_exist_and_parse():
    assert ss.REPORT_JSON.exists()
    data = json.loads(ss.REPORT_JSON.read_text(encoding="utf-8"))
    assert data["per_symbol"]["BTC/USD"]["available"] is True
    assert "objective_85_reached" in data
    assert ss.REPORT_MD.exists()


def _trend_frame(n: int = 620, start: str = "2022-01-01") -> pd.DataFrame:
    """Synthetic uptrend with volume: signals fire, grid produces trades."""
    import numpy as np

    base = pd.Timestamp(start, tz="UTC")
    idx = np.arange(n)
    close = 100.0 * (1.0015 ** idx) + 2.0 * np.sin(idx / 9.0)
    open_ = close * 0.999
    high = close * 1.004
    low = close * 0.996
    df = pd.DataFrame({
        "date": base + pd.to_timedelta(idx, unit="D"),
        "open": open_, "high": high, "low": low, "close": close,
        "volume": 1000.0,
    })
    return df


def test_run_block39_on_synthetic_frames(monkeypatch, tmp_path):
    frame = _trend_frame()
    monkeypatch.setattr(ss, "load_symbol_frame", lambda sym: frame.copy())
    result = ss.run_block39()
    assert result["per_symbol"]["BTC/USD"]["available"] is True
    assert result["selection_period"]["from"] == "2019-01-01"
    assert result["verification_period"]["from"] == "2024-01-01"
    for _sym, ent in result["per_symbol"].items():
        if ent.get("available"):
            assert "before" in ent and "after" in ent
            assert ent["round_trip_pct"] is not None
    # write_reports to temp files
    monkeypatch.setattr(ss, "REPORT_JSON", tmp_path / "r.json")
    monkeypatch.setattr(ss, "REPORT_MD", tmp_path / "r.md")
    ss.write_reports(result)
    assert (tmp_path / "r.json").exists()
    assert (tmp_path / "r.md").exists()


def test_fetch_yahoo_daily_parses_real_shape(monkeypatch):
    class FakeResp:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {"chart": {"result": [{
                "timestamp": [1704067200, 1704153600],
                "indicators": {"quote": [{
                    "open": [1.0, 1.1], "high": [1.2, 1.3],
                    "low": [0.9, 1.0], "close": [1.05, 1.15],
                    "volume": [0, 0],
                }]},
            }]}}

    import requests

    monkeypatch.setattr(requests, "get", lambda *a, **k: FakeResp())
    with pytest.raises(ValueError):
        ss.fetch_yahoo_daily("EUR/USD")  # only 2 candles -> declared too few


def test_signal_series_volume_gate():
    frame = _trend_frame()
    with_vol = ss.signal_series(frame, require_volume=True)
    without = ss.signal_series(frame, require_volume=False)
    assert int(without.sum()) >= int(with_vol.sum())
    assert ss.requires_volume("EUR/USD") is False
    assert ss.requires_volume("BTC/USD") is True


def test_on_period_split():
    frame = _trend_frame(800)
    signals = ss.signal_series(frame, require_volume=True)
    row, trades = ss._on_period(
        frame, signals, symbol="BTC/USD",
        target_atr=1.0, stop_atr=1.5, scaled=True, verification=False,
    )
    assert row["target_atr"] == 1.0
    assert isinstance(trades, list)
    row2, _ = ss._on_period(
        frame, signals, symbol="BTC/USD",
        target_atr=1.0, stop_atr=1.5, scaled=False, verification=True,
    )
    assert row2["stop_atr"] == 1.5
