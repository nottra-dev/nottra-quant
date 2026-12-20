"""Blocco 60: backtest veloce + verita' dei risultati."""
from __future__ import annotations

from nottra_quant.backtest_fast import (
    SLIPPAGE_LEVELS,
    BacktestConfig,
    result_to_dict,
    run_backtest,
)


def _candles(prices):
    # build minimal candles: open=close=price, high=low=price
    out = []
    for _i, p in enumerate(prices):
        out.append({"open": p, "high": p, "low": p, "close": p})
    return out


def test_no_trades_zero_return():
    prices = [100.0] * 20
    def strat(hist):
        return 0
    r = run_backtest(_candles(prices), strat)
    assert r.num_trades == 0
    assert r.total_return_pct == 0.0
    assert r.max_drawdown_pct == 0.0


def test_buy_and_hold_matches_price():
    prices = [100.0, 100.0, 120.0, 115.0]
    # buy on first signal bar (bar 1), hold to end -> sell at end
    def strat(hist):
        if len(hist) == 1:
            return 1
        return 0
    cfg = BacktestConfig(fee_rate=0.0, slippage_level="low")
    r = run_backtest(_candles(prices), strat, cfg)
    # should have 1 trade, exit at end (last close 115)
    assert r.num_trades == 1
    assert r.trades[0].exit_reason == "end"
    # return approx (115/100 -1) = 15%
    assert abs(r.total_return_pct - 15.0) < 1e-6


def test_known_trade_hand_calculated():
    # buy at bar1 open=100, sell at bar3 open=120, no costs
    prices = [100.0, 100.0, 120.0, 120.0]
    def strat(hist):
        if len(hist) == 1:
            return 1
        if len(hist) == 3:
            return -1
        return 0
    cfg = BacktestConfig(fee_rate=0.0, slippage_level="low")
    r = run_backtest(_candles(prices), strat, cfg)
    assert r.num_trades == 1
    assert abs(r.trades[0].pnl_pct - 20.0) < 1e-6
    assert r.trades[0].exit_reason == "signal"


def test_constant_data_no_explosion():
    prices = [50.0] * 50
    def strat(hist):
        return 1 if len(hist) % 2 == 0 else -1
    cfg = BacktestConfig(fee_rate=0.001, slippage_level="high")
    r = run_backtest(_candles(prices), strat, cfg)
    assert r.num_trades >= 0
    # no nan/inf
    import math
    assert math.isfinite(r.total_return_pct)
    assert math.isfinite(r.max_drawdown_pct)


def test_division_by_zero_profit_factor():
    # losing trades only
    prices = [100.0, 100.0, 90.0, 90.0, 80.0, 80.0]
    def strat(hist):
        if len(hist) in (1, 3):
            return 1
        if len(hist) in (2, 4):
            return -1
        return 0
    cfg = BacktestConfig(fee_rate=0.0, slippage_level="low")
    r = run_backtest(_candles(prices), strat, cfg)
    # profit_factor: gross_loss>0, gross_profit=0 -> 0.0
    if r.profit_factor is not None:
        assert r.profit_factor == 0.0 or r.profit_factor is None


def test_no_lookahead_truncation():
    prices = [100 + i * 0.5 for i in range(60)]
    def strat(hist):
        if len(hist) < 5:
            return 0
        if hist[-1]["close"] > hist[0]["close"]:
            return 1 if len(hist) % 7 == 0 else 0
        return -1
    full = run_backtest(_candles(prices), strat, BacktestConfig(fee_rate=0.0, slippage_level="low"))
    trunc = run_backtest(_candles(prices[:-10]), strat, BacktestConfig(fee_rate=0.0, slippage_level="low"))
    # equity curve of the truncated run must equal the first len-10 points of the full run
    assert trunc.equity_curve == full.equity_curve[:len(prices) - 10]


def test_costs_reduce_return():
    prices = [100.0, 100.0, 120.0, 120.0]
    def strat(hist):
        if len(hist) == 1:
            return 1
        if len(hist) == 3:
            return -1
        return 0
    r0 = run_backtest(_candles(prices), strat, BacktestConfig(fee_rate=0.0, slippage_level="low"))
    r1 = run_backtest(_candles(prices), strat, BacktestConfig(fee_rate=0.001, slippage_level="high"))
    assert r1.total_return_pct < r0.total_return_pct


def test_performance_10k():
    prices = [100.0 + (i % 10) for i in range(10000)]
    def strat(hist):
        return 1 if len(hist) % 50 == 0 else (-1 if len(hist) % 50 == 25 else 0)
    r = run_backtest(_candles(prices), strat, BacktestConfig(fee_rate=0.0, slippage_level="low"))
    # record elapsed
    assert r.elapsed_ms >= 0
    print("ELAPSED_MS_10K=", r.elapsed_ms)


def test_slippage_levels_exist():
    assert set(SLIPPAGE_LEVELS.keys()) == {"low", "medium", "high"}


def test_result_to_dict():
    prices = [100.0, 100.0, 110.0]
    def strat(hist):
        return 1 if len(hist) == 1 else 0
    r = run_backtest(_candles(prices), strat, BacktestConfig(fee_rate=0.0, slippage_level="low"))
    d = result_to_dict(r)
    assert "total_return_pct" in d
    assert "trades" in d
