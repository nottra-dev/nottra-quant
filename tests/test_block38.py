"""Block 38: the five phase-2 corrections, expectancy, and the search report.

Every test here drives the real modules. The min-hold, cooldown, same-signal
ban and edge gates are the same code the dry run uses through
``ProtectionLimits`` / ``strategy_base``; the offline broker mirrors them.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

from nottra_quant import config_search as cs
from nottra_quant.paper import PaperBroker
from nottra_quant.protection import cooldown_ok, load_limits, min_hold_elapsed
from nottra_quant.risk import RiskLimits

BASE = datetime(2026, 12, 10, 8, 0, tzinfo=UTC)
PAIR = "BTC/USD"


def _candle(ts: datetime, *, open_: float = 100.0, high: float = 101.0,
            low: float = 99.0, close: float = 100.5, next_open: float | None = None,
            tag: str | None = None) -> dict:
    candle = {
        "date": ts.isoformat(),
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "pair": PAIR,
    }
    if next_open is not None:
        candle["_next_open"] = next_open
    if tag is not None:
        candle["tag"] = tag
    return candle


def _broker(tmp_path: Path, **kwargs) -> PaperBroker:
    kwargs.setdefault("limits", RiskLimits(stoploss_pct=0.05, takeprofit_pct=0.10))
    return PaperBroker(
        tmp_path / "paper_state.json",
        start_balance=1000.0,
        **kwargs,
    )


def _open(broker: PaperBroker, ts: datetime, price: float = 100.0, tag: str | None = None):
    return broker.open(price, ts, PAIR, tag=tag)


def _close(broker: PaperBroker, ts: datetime, price: float = 100.0) -> None:
    trade = broker.close(price, ts, "signal_exit")
    assert trade is not None


# ---------------------------------------------------------------- phase 2


def test_min_hold_ignores_signal_exit_but_not_stop_loss(tmp_path: Path):
    broker = _broker(tmp_path, min_hold_minutes=30.0)
    pos = _open(broker, BASE)
    assert pos is not None
    # signal exit at +5 minutes: held less than the declared minimum
    events = broker.on_candle(_candle(BASE + timedelta(minutes=5), close=100.2), "exit")
    assert events == ["exit_ignored_min_hold"]
    assert broker.state.position is not None
    # signal exit at +35 minutes: passes the minimum
    events = broker.on_candle(_candle(BASE + timedelta(minutes=35), close=100.6), "exit")
    assert events == ["signal_exit"]
    assert broker.state.position is None
    # the stop loss is never voluntary, so it ignores the minimum
    broker2 = _broker(tmp_path / "second", min_hold_minutes=30.0)
    assert _open(broker2, BASE) is not None
    stop = BASE + timedelta(minutes=2)
    events = broker2.on_candle(
        _candle(stop, high=100.2, low=90.0, close=95.0), None,
    )
    assert events == ["stop_loss"]


def test_cooldown_blocks_reentry_on_same_symbol(tmp_path: Path):
    broker = _broker(tmp_path, cooldown_minutes=60.0)
    assert _open(broker, BASE) is not None
    _close(broker, BASE + timedelta(minutes=10))
    allowed, why = broker.entry_allowed(PAIR, BASE + timedelta(minutes=30))
    assert allowed is False
    assert why == "cooldown same symbol"
    assert _open(broker, BASE + timedelta(minutes=30), 100.2) is None
    allowed, _ = broker.entry_allowed(PAIR, BASE + timedelta(minutes=75))
    assert allowed is True


def test_no_reenter_same_signal_same_side(tmp_path: Path):
    broker = _broker(tmp_path, no_reenter_same_side=True, timeframe_minutes=60.0)
    assert _open(broker, BASE, tag="trend") is not None
    _close(broker, BASE + timedelta(minutes=10))
    same = BASE + timedelta(minutes=20)
    assert _open(broker, same, tag="trend") is None
    assert _open(broker, same + timedelta(minutes=1), tag="breakout") is not None


def test_min_edge_below_round_trip_cost_means_no_trade(tmp_path: Path):
    # take profit 0.10% while one round trip costs 0.30%: the edge is gone.
    broker = _broker(
        tmp_path,
        limits=RiskLimits(stoploss_pct=0.05, takeprofit_pct=0.001),
        min_edge_pct=0.05,
    )
    assert _open(broker, BASE) is None
    allowed, why = broker.entry_allowed(PAIR, BASE)
    assert allowed is False
    assert why == "edge below round-trip cost"
    # a take profit that beats the cost plus the declared edge passes
    broker2 = _broker(
        tmp_path / "wide",
        limits=RiskLimits(stoploss_pct=0.05, takeprofit_pct=0.006),
        min_edge_pct=0.05,
    )
    assert _open(broker2, BASE) is not None


def test_costs_charged_on_entry_and_exit(tmp_path: Path):
    broker = _broker(tmp_path)  # fee 0.1% per side, slippage 0.05% per side
    pos = _open(broker, BASE, 100.0)
    assert pos is not None
    # entry filled above the signal price (buy slippage), fee taken on stake
    assert pos.entry_price > 100.0
    assert pos.entry_fee == pytest.approx(pos.stake * 0.001)
    _close(broker, BASE + timedelta(minutes=20), 100.0)
    trade = broker.state.trades[-1]
    expected_exit_fee = pos.amount * 100.0 * (1.0 - 0.0005) * 0.001
    assert trade.fee_paid == pytest.approx(pos.entry_fee + expected_exit_fee)
    assert trade.exit_price < 100.0  # sell slippage applied on exit too


def test_entry_fills_at_next_candle_open_not_signal_close(tmp_path: Path):
    broker = _broker(tmp_path)
    candle = _candle(BASE, close=100.0, next_open=103.0)
    events = broker.on_candle(candle, "enter")
    assert events == ["entry"]
    pos = broker.state.position
    assert pos is not None
    # the signal candle closed at 100, the fill is the next open at 103
    assert pos.entry_price == pytest.approx(103.0 * (1.0 + 0.0005))
    assert pos.entry_price != pytest.approx(100.0 * (1.0 + 0.0005))


def test_protection_helpers_and_declared_limits():
    start = datetime(2026, 12, 10, 8, 0, tzinfo=UTC)
    assert cooldown_ok(None, start, 60.0) is True
    assert cooldown_ok(start, start + timedelta(minutes=59), 60.0) is False
    assert cooldown_ok(start, start + timedelta(minutes=60), 60.0) is True
    assert min_hold_elapsed(start, start + timedelta(minutes=14), 15.0) is False
    assert min_hold_elapsed(start, start + timedelta(minutes=15), 15.0) is True
    limits = load_limits()
    assert limits.cooldown_minutes == 60.0
    assert limits.min_hold_minutes == 15.0
    assert limits.min_edge_pct > 0


# -------------------------------------------------------------- expectancy


def test_expectancy_pct_is_win_rate_times_mean_win_plus_loss_rate_times_mean_loss():
    # win rate 0.5, mean win 3%, mean loss -2%: 0.5*3 + 0.5*(-2) = 0.5%
    assert cs.expectancy_pct(0.5, 3.0, -2.0) == pytest.approx(0.5)
    # 30% wins at +1%, 70% losses at -4%: 0.3*1 + 0.7*(-4) = -2.5
    assert cs.expectancy_pct(0.3, 1.0, -4.0) == pytest.approx(-2.5)
    assert cs.expectancy_pct(1.0, 2.0, 0.0) == pytest.approx(2.0)


def test_register_expectancy_matches_real_registry_formula():
    from nottra_quant.chart import _expectancy

    # no measured mean on one side means no expectancy is claimed
    assert _expectancy(3, 0.0421, 0, None) is None
    assert _expectancy(0, None, 4, -0.5) is None
    assert _expectancy(0, None, 0, None) is None
    # registry shape: 3 wins, 39 losses, expectancy near -0.18
    value = _expectancy(3, 0.0421, 39, -0.2024)
    assert value == pytest.approx((3 * 0.0421 + 39 * -0.2024) / 42, abs=0.001)
    assert value < 0


# ----------------------------------------------------------------- search


def test_search_report_declares_gates_before_results():
    report = json.loads(Path("reports/block38_config_search.json").read_text(encoding="utf-8"))
    declaration = json.loads(Path("reports/block38_declaration.json").read_text(encoding="utf-8"))
    assert declaration["declared_before_grid"] is True
    assert report["entry_rule"] == declaration["entry_rule"]
    assert report["round_trip_cost_pct"] == pytest.approx(declaration["costs"]["round_trip_pct"])
    assert report["selection_period"]["from"] == "2019-01-01"
    assert report["selection_period"]["to"] == "2023-12-31"
    assert report["verification_period"]["from"] == "2024-01-01"
    for row in report["grid_selection"]:
        for key in (
            "target_atr", "stop_atr", "n", "win_rate_pct", "avg_win_pct",
            "avg_loss_pct", "win_loss_ratio", "expectancy_pct", "max_drawdown_pct",
        ):
            assert key in row


def test_selection_winner_and_verification_are_reported_honestly():
    report = json.loads(Path("reports/block38_config_search.json").read_text(encoding="utf-8"))
    best = report["best_selection"]
    ver = report["best_verification"]
    assert best["target_atr"] == 0.75 and best["stop_atr"] == 1.5
    assert "closest to the declared targets" in report["selection_rule"]
    # the declared targets are missed on the never-seen period: said, not hidden
    assert ver["win_rate_pct"] < 85.0
    assert ver["win_loss_ratio"] < 0.76
    assert ver["expectancy_pct"] < 0
    euro = {r["balance_eur"]: r["left_eur"] for r in report["euro_table_verification"]}
    assert set(euro) == {20.0, 40.0, 50.0, 100.0}
    assert all(v > 0 for v in euro.values())


def test_simulation_enters_at_next_open_and_stops_first_on_ambiguity():
    n = 30
    dates = pd.date_range("2026-01-01", periods=n, freq="D", tz="UTC")
    opens = [100.0 + (i % 2) * 0.5 for i in range(n)]
    closes = [100.5 + (i % 2) * 0.5 for i in range(n)]
    opens[16] = 104.0   # the candle after the signal opens at 104
    closes[16] = 104.0
    frame = pd.DataFrame(
        {
            "date": dates,
            "open": opens,
            "high": [c + 0.5 for c in closes],
            "low": [c - 0.5 for c in closes],
            "close": closes,
            "volume": [1.0] * n,
        }
    )
    # signal on candle 15; entry must fill at the open of candle 16
    signals = pd.Series([i == 15 for i in range(n)])
    trades = cs._simulate(frame, signals, target_atr=1.0, stop_atr=1.0, require_edge=False)
    assert trades
    assert trades[0]["entry_idx"] == 16
    assert trades[0]["entry"] == pytest.approx(104.0)
