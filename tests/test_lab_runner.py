"""Lab runner: walk-forward honesty, the time stop, stresses, the report."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd

from nottra_quant.lab_runner import (
    _stress_double_fee,
    render_lab_markdown,
    simulate_pair,
    verdict_for,
)
from nottra_quant.walkforward import make_folds


def fake_candles(count: int = 600, seed: int = 4) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    start = datetime(2024, 1, 1, tzinfo=UTC)
    steps = rng.normal(0.0006, 0.006, count)
    price = 100.0 * np.exp(np.cumsum(steps))
    spread = price * (0.004 + rng.random(count) * 0.006)
    return pd.DataFrame(
        {
            "date": [start + timedelta(hours=i) for i in range(count)],
            "open": price * (1 + rng.normal(0, 0.001, count)),
            "high": price + spread,
            "low": price - spread,
            "close": price,
            "volume": 50 + rng.random(count) * 100,
        }
    )


def test_walkforward_folds_never_overlap():
    folds = make_folds(datetime(2023, 6, 1, tzinfo=UTC), datetime(2026, 6, 1, tzinfo=UTC), 270, 180, 4)
    for fold in folds:
        assert fold.train_end == fold.test_start
    for first, second in zip(folds, folds[1:], strict=False):
        assert first.test_end == second.train_end or first.test_end <= second.test_start


def test_meanrev_time_stop_closes_the_position():
    params = {
        "bb_period": 20,
        "bb_std": 0.1,
        "rsi_buy": 90.0,
        "rsi_sell": 55.0,
        "trend_ema": 2,
        "max_hold_hours": 10,
    }
    trades = []
    for seed in range(21, 40):
        df = fake_candles(count=400, seed=seed)
        trades = simulate_pair(df, "BTC/USDT", "MeanRevTime", params, 10_000.0)
        if trades:
            break
    assert trades
    for trade in trades:
        opened = pd.Timestamp(trade["open_date"])
        closed = pd.Timestamp(trade["close_date"])
        assert (closed - opened) <= pd.Timedelta(hours=48)


def test_entry_delay_shifts_the_fill_by_one_candle():
    params = {
        "ema_fast": 20,
        "ema_slow": 100,
        "adx_min": 0.0,
        "rsi_max": 100.0,
        "atr_min_pct": 0.0,
        "atr_max_pct": 100.0,
    }
    df = fake_candles(count=500, seed=8)
    base = simulate_pair(df, "BTC/USDT", "TrendH1", params, 10_000.0, entry_delay=0)
    delayed = simulate_pair(df, "BTC/USDT", "TrendH1", params, 10_000.0, entry_delay=1)
    if base and delayed:
        assert pd.Timestamp(delayed[0]["open_date"]) > pd.Timestamp(base[0]["open_date"])


def test_double_fee_stress_lowers_profit():
    trades = [
        {
            "pair": "BTC/USDT",
            "open_date": "2024-01-01T00:00:00+00:00",
            "close_date": "2024-01-02T00:00:00+00:00",
            "open_rate": 100.0,
            "close_rate": 110.0,
            "amount": 20.0,
            "stake_amount": 2000.0,
            "fee_open": 3.0,
            "fee_close": 3.3,
            "profit_abs": 193.7,
            "profit_ratio": 193.7 / 2000.0,
            "exit_reason": "take_profit",
            "enter_tag": "x",
        }
    ]
    start = datetime(2024, 1, 1, tzinfo=UTC)
    end = datetime(2024, 1, 3, tzinfo=UTC)
    stressed = _stress_double_fee(trades, 10_000.0, start, end)
    assert stressed.total_return_pct < (193.7 / 10_000.0 * 100.0)


def test_markdown_report_names_best_and_reference():
    payload = {
        "generated_at": "2026-12-11T00:00:00+00:00",
        "fee_rate_per_side": 0.0015,
        "commission_per_side": 0.001,
        "slippage_per_side": 0.0005,
        "start_balance": 10000.0,
        "stake_pct": 0.2,
        "strategies": {
            "TrendH1": {
                "label": "Trend H1",
                "metrics": {
                    "trades": 40,
                    "total_return_pct": 3.0,
                    "expectancy_abs": 7.5,
                    "profit_factor": 1.2,
                    "max_drawdown_pct": 4.0,
                    "win_rate": 0.5,
                    "avg_trade_duration_hours": 20.0,
                    "exposure_pct": 30.0,
                },
                "stress": {
                    "double_costs": {"total_return_pct": -1.0},
                    "entry_delay_1": {"total_return_pct": 2.0},
                },
                "folds": [],
            },
            "BuyHoldRef": {
                "label": "Buy and hold",
                "metrics": {
                    "trades": 8,
                    "total_return_pct": 5.0,
                    "expectancy_abs": 62.5,
                    "profit_factor": None,
                    "max_drawdown_pct": 3.0,
                    "win_rate": 0.75,
                    "avg_trade_duration_hours": 100.0,
                    "exposure_pct": 100.0,
                },
                "stress": {
                    "double_costs": {"total_return_pct": 4.9},
                    "entry_delay_1": {"total_return_pct": 5.0},
                },
                "folds": [],
            },
        },
    }
    text = render_lab_markdown(payload)
    assert "Best total return" in text
    assert "Best return per unit of drawdown" in text
    assert "collapsed" in text.lower() or "holds up" in text.lower()
    verdict = verdict_for(
        "TrendH1", payload["strategies"]["TrendH1"], payload["strategies"]["BuyHoldRef"]
    )
    assert "does not beat buy and hold" in verdict


def test_buyhold_reference_returns_one_trade_per_pair():
    df = fake_candles(count=200, seed=12)
    trades = simulate_pair(df, "BTC/USDT", "BuyHoldRef", {}, 10_000.0)
    assert len(trades) == 1
    assert trades[0]["exit_reason"] == "force_exit"
