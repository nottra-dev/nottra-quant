"""Block 21: the manual ForwardDaily run, the real cause, the fix.

The old record_once dated the point with the last cached close day, so a
run on a later day was rejected as a duplicate and wrote nothing. These
tests pin the run-day date, the declared per-asset price date, and the
cash-day value rule (previous equity marked to market, exit cost charged,
never a silent reset to the start equity).
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

import nottra_quant.forward as fwd


def _up_prices(periods: int = 900) -> pd.DataFrame:
    idx = pd.bdate_range("2018-01-01", periods=periods)
    return pd.DataFrame(
        {"BTC": [100.0 + i for i in range(periods)],
         "ETH": [100.0 + i for i in range(periods)]}, index=idx)


def _down_prices(periods: int = 900) -> pd.DataFrame:
    idx = pd.bdate_range("2018-01-01", periods=periods)
    up = [100.0 + i for i in range(periods - 200)]
    down = [800.0 - 3.5 * i for i in range(200)]
    return pd.DataFrame({"BTC": up + down, "ETH": up + down}, index=idx)


def test_point_uses_run_day_not_cache_day(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(fwd, "load_prices", _up_prices)
    log, state = tmp_path / "f.jsonl", tmp_path / "s.json"
    row = fwd.record_once(log, state, today="2026-12-13")
    signal = str(_up_prices().index.max().date())
    assert row["date"] == "2026-12-13" and row["signal_date"] == signal
    assert row["signal_date"] != row["date"]
    again = fwd.record_once(log, state, today="2026-12-13")
    assert again.get("duplicate") is True
    nxt = fwd.record_once(log, state, today="2026-12-14")
    assert nxt["date"] == "2026-12-14" and not nxt.get("duplicate")
    lines = log.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2
    # Same prices, same weights: no turnover cost, equity unchanged.
    assert nxt["equity"] == row["equity"]


def test_missing_latest_close_stays_declared(tmp_path: Path, monkeypatch) -> None:
    prices = _up_prices()
    prices.iloc[-1] = float("nan")
    monkeypatch.setattr(fwd, "load_prices", lambda: prices)
    log, state = tmp_path / "f.jsonl", tmp_path / "s.json"
    row = fwd.record_once(log, state, today="2026-12-13")
    prev_day = str(prices.index[-2].date())
    assert row["asset_prices"]["BTC"] == 998.0
    assert row["price_as_of"]["BTC"] == prev_day


def test_cash_day_keeps_previous_value(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(fwd, "load_prices", _down_prices)
    log, state = tmp_path / "f.jsonl", tmp_path / "s.json"
    last = float(_down_prices().iloc[-1]["BTC"])
    prev = {"date": "2026-12-01", "weights": {"BTC": 0.6, "ETH": 0.4},
            "asset_prices": {"BTC": last, "ETH": last}, "equity": 12000.0}
    log.write_text(json.dumps(prev) + "\n", encoding="utf-8")
    (state).write_text(json.dumps({"value": 12000.0, "weights": prev["weights"]}),
                       encoding="utf-8")
    row = fwd.record_once(log, state, today="2026-12-13")
    assert row["weights"] == {} and row["cash_weight"] == 1.0
    # Prices unchanged since the previous point: only the exit turnover
    # cost (1.0 of weights x 0.15%/side) applies; no reset to 10000.
    assert row["equity"] == round(12000.0 * (1.0 - 0.0015), 8)
    assert abs(row["equity"] - 11982.0) < 0.01
    saved = json.loads(state.read_text(encoding="utf-8"))
    assert saved["value"] == row["equity"] and saved["weights"] == {}
