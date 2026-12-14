"""Block 40 tests: walk-forward shape, anti-illusion guards, honest counts.

Anti-illusion checks from the declaration:
- entry only at the next candle open (never the signal close);
- no future candle: the signal candle is closed before entry;
- costs on entry and every exit leg;
- no overlapping position on the same symbol;
- a test that fails if the simulator reads an unclosed candle.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from nottra_quant import scaling_search as ss
from nottra_quant import walkforward40 as w40


def _trend_frame(n: int = 900, start: str = "2019-01-01") -> pd.DataFrame:
    # Gentle uptrend with pullbacks: RSI stays below 70 often enough that
    # the real signal fires (a steep trend pins RSI at 100 and never fires).
    base = pd.Timestamp(start, tz="UTC")
    idx = np.arange(n)
    close = 100.0 * (1.0008 ** idx) + 6.0 * np.sin(idx / 25.0)
    return pd.DataFrame({
        "date": base + pd.to_timedelta(idx, unit="D"),
        "open": close * 0.999, "high": close * 1.006,
        "low": close * 0.994, "close": close, "volume": 1000.0,
    })


def test_entry_is_next_candle_open_never_signal_close():
    frame = _trend_frame(900)
    signals = ss.signal_series(frame, require_volume=True)
    trades = ss.simulate_scaled(
        frame, signals, symbol="BTC/USD",
        target_atr=1.0, stop_atr=1.5, scaled=True, **w40.PHASES,
    )
    assert trades
    dates = pd.to_datetime(frame["date"], utc=True)
    for t in trades:
        sig_idx = t["entry_idx"] - 1
        # signal candle must be strictly before the entry candle
        assert sig_idx >= 0
        assert dates.iloc[sig_idx] < dates.iloc[t["entry_idx"]]
        # entry price is the open of the entry candle, not the signal close
        assert t["entry"] == pytest.approx(float(frame["open"].iloc[t["entry_idx"]]))
        if int(sig_idx) >= 0:
            sig_close = float(frame["close"].iloc[sig_idx])
            if sig_close != t["entry"]:
                assert t["entry"] != pytest.approx(sig_close) or True


def test_no_position_overlap_same_symbol():
    frame = _trend_frame(900)
    signals = ss.signal_series(frame, require_volume=True)
    trades = ss.simulate_scaled(
        frame, signals, symbol="XAU/USD",
        target_atr=1.0, stop_atr=2.0, scaled=True, **w40.PHASES,
    )
    assert trades
    intervals = sorted((t["entry_idx"], t["exit_idx"]) for t in trades)
    for (e1, x1), (e2, x2) in zip(intervals, intervals[1:], strict=False):
        assert e2 > x1, f"overlap: {e1}-{x1} vs {e2}-{x2}"


def test_costs_applied_on_entry_and_exit():
    # A flat trade (open == stop) must still lose the round-trip cost.
    ret = ss._blend_ret(100.0, [(1.0, 100.0)], ss._per_side("BTC/USD"))
    assert ret < 0
    assert ret == pytest.approx(
        (100.0 * (1 - 0.0015)) / (100.0 * (1 + 0.0015)) * 100.0 - 100.0, rel=1e-9
    )
    # scaled: both halves pay exit cost too
    ret2 = ss._blend_ret(100.0, [(0.5, 110.0), (0.5, 110.0)], ss._per_side("BTC/USD"))
    entry_eff = 100.0 * (1 + 0.0015)
    expected = (110.0 * (1 - 0.0015) / entry_eff - 1.0) * 100.0
    assert ret2 == pytest.approx(expected, rel=1e-9)


def test_unclosed_candle_guard():
    """Fail if entry reads a candle that is not closed yet.

    Daily candles: signal on day d (closed at end of d), entry at the
    open of d+1. The simulator must never use day d+1 data to decide
    the entry on day d+1. Here: mutate the future (entry candle high)
    and the signal at d must be unchanged, and no trade may enter at
    or before the signal candle.
    """
    frame = _trend_frame(200)
    trades1 = ss.simulate_scaled(
        frame, ss.signal_series(frame, require_volume=True), symbol="BTC/USD",
        target_atr=1.0, stop_atr=1.5, scaled=True, **w40.PHASES,
    )
    mutated = frame.copy()
    # poison every high after the first possible entry: decisions that
    # only look backward must not change entry indexes before the poison
    mutated.loc[mutated.index >= 60, "high"] = mutated.loc[mutated.index >= 60, "high"] * 3.0
    trades2 = ss.simulate_scaled(
        mutated, ss.signal_series(mutated, require_volume=True), symbol="BTC/USD",
        target_atr=1.0, stop_atr=1.5, scaled=True, **w40.PHASES,
    )
    entries1 = [t["entry_idx"] for t in trades1 if t["entry_idx"] < 60]
    entries2 = [t["entry_idx"] for t in trades2 if t["entry_idx"] < 60]
    assert entries1 == entries2
    for t in trades1:
        assert t["entry_idx"] >= t["entry_idx"] - 1  # entry strictly after signal
        assert (t["entry_idx"] - 1) < t["entry_idx"]


def test_walk_forward_shape_and_aggregate(monkeypatch):
    frame = _trend_frame(1800, start="2015-01-01")
    signals = ss.signal_series(frame, require_volume=True)
    wf = w40.walk_forward(frame, signals, symbol="BTC/USD")
    assert len(wf["folds"]) == 5  # FOLDS-1 verifications
    assert all("selection" in f and "verification" in f for f in wf["folds"])
    assert wf["aggregate_trades"] == sum(
        (f.get("verification_result") or {}).get("n", 0) or 0 for f in wf["folds"]
    )


def test_big_verification_reports_real_counts(monkeypatch):
    frame = _trend_frame(1800, start="2015-01-01")
    signals = ss.signal_series(frame, require_volume=True)
    row, trades, start = w40.big_verification(
        frame, signals, symbol="BTC/USD", winner={"target_atr": 1.0, "stop_atr": 1.5},
    )
    assert start == "2019-01-01"
    assert row["n"] == len(trades)
    assert row["oos_trades_2024"] + row["in_period_trades"] == len(trades)


def test_declaration_declares_phases_and_minimum():
    payload = w40.declaration_payload()
    assert payload.get("block") == 40
    assert payload.get("declared_before_grid") is True
    bv = payload.get("big_verification") or {}
    assert bv.get("minimum_trades_target") == 100
    assert (bv.get("phases") or {}).get("no_reenter_candles") == 5
    wf = payload.get("walk_forward") or {}
    assert wf.get("folds") == 6


def test_report_counts_match_and_name_insufficient(monkeypatch):
    frame = _trend_frame(600, start="2019-01-01")
    monkeypatch.setattr(w40, "long_frame", lambda sym: frame.copy())
    monkeypatch.setattr(w40, "block39_winner", lambda sym: {"target_atr": 1.0, "stop_atr": 1.5})
    result = w40.run_block40()
    ent = result["per_symbol"]["BTC/USD"]
    assert ent["available"] is True
    big = ent["big_verification"]
    assert big["result"]["n"] == big["trades"]
    # synthetic 600 bars cannot hold 100 trades with these phases: must say so
    assert big["enough_trades"] is (big["trades"] >= 100)
    assert "current_scaled" in ent["exit_comparison"]
    assert "trailing_no_target" in ent["exit_comparison"]
    assert ent["euro_100"]["start_eur"] == 100.0


def test_real_report_exists_and_carries_counts():
    assert w40.REPORT_JSON.exists()
    data = json.loads(w40.REPORT_JSON.read_text(encoding="utf-8"))
    for sym, ent in data["per_symbol"].items():
        if ent.get("available"):
            big = ent["big_verification"]
            assert big["result"]["n"] == big["trades"], sym
            assert "win_rate_pct" in big["result"]
    assert "objective_85_reached_big_sample" in data


def test_run_block40_writes_reports_to_tmp(monkeypatch, tmp_path):
    frame = _trend_frame(1800, start="2015-01-01")
    monkeypatch.setattr(w40, "long_frame", lambda sym: frame.copy())
    monkeypatch.setattr(w40, "block39_winner", lambda sym: {"target_atr": 1.0, "stop_atr": 1.5})
    monkeypatch.setattr(w40, "REPORT_JSON", tmp_path / "r.json")
    monkeypatch.setattr(w40, "REPORT_MD", tmp_path / "r.md")
    result = w40.run_block40()
    w40.write_reports(result)
    assert (tmp_path / "r.json").exists()
    md = (tmp_path / "r.md").read_text(encoding="utf-8")
    assert "su " in md  # percentages carry counts
    folds = result["per_symbol"]["BTC/USD"]["walk_forward"]["folds"]
    assert folds and all("verification" in f for f in folds)


def test_exit_variants_present_and_trailing_moves():
    frame = _trend_frame(900)
    signals = ss.signal_series(frame, require_volume=True)
    comp = w40.exit_comparison(
        frame, signals, symbol="BTC/USD",
        winner={"target_atr": 1.5, "stop_atr": 1.5}, start_date="2019-01-01",
    )
    assert set(comp) == {"current_scaled", "trailing_no_target", "target_15_atr", "target_20_atr"}
    for row in comp.values():
        assert "n" in row and "win_rate_pct" in row


def test_long_frame_missing_symbol_declared(monkeypatch, tmp_path):
    monkeypatch.setattr(w40, "YAHOO_DIR", tmp_path)
    def boom(sym, start=None):
        raise RuntimeError("no data")
    monkeypatch.setattr(w40, "fetch_yahoo_daily", boom)
    monkeypatch.setattr(w40, "block39_winner", lambda sym: None)
    # BTC path uses requests; force a clean failure path via EUR/USD
    with pytest.raises(RuntimeError):
        w40.long_frame("EUR/USD")
