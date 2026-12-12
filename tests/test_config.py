"""Configuration tests: paper only, no keys, 0.1% fees, no leverage."""

import json
from pathlib import Path

import pytest

strategy_base = pytest.importorskip(
    "nottra_quant.strategy_base",
    reason="freqtrade not importable on this platform (DLL blocked)")
NottraStrategy = strategy_base.NottraStrategy

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("name", ["backtest.json", "paper.json"])
def test_config_is_dry_run_and_has_no_keys(name):
    config = json.loads((ROOT / "configs" / name).read_text(encoding="utf-8"))
    assert config["dry_run"] is True
    assert config["exchange"]["key"] == ""
    assert config["exchange"]["secret"] == ""
    assert config["trading_mode"] == "spot"
    assert config["max_open_trades"] == 1


def test_backtest_costs_and_sizing():
    config = json.loads((ROOT / "configs" / "backtest.json").read_text(encoding="utf-8"))
    assert config["fee"] == pytest.approx(0.0015)  # 0.1% fee + 0.05% slippage
    assert config["tradable_balance_ratio"] == pytest.approx(0.2)
    assert config["stake_amount"] == "unlimited"


def test_strategies_have_daily_and_weekly_loss_stops():
    from nottra_quant.strategy_base import NottraStrategy

    protections = NottraStrategy.protections
    lookbacks = {p["lookback_period_candles"] for p in protections}
    assert 24 in lookbacks
    assert 168 in lookbacks
    assert all(p["method"] == "MaxDrawdown" for p in protections)


def test_strategy_base_has_explicit_stops_and_no_leverage():
    from nottra_quant.risk import RiskLimits
    from nottra_quant.strategy_base import NottraStrategy

    limits = RiskLimits()
    assert NottraStrategy.stoploss == pytest.approx(-limits.stoploss_pct)
    assert NottraStrategy.minimal_roi == {"0": limits.takeprofit_pct}
    class Concrete(NottraStrategy):
        def populate_indicators(self, dataframe, metadata):
            return dataframe

        def populate_entry_trend(self, dataframe, metadata):
            return dataframe

        def populate_exit_trend(self, dataframe, metadata):
            return dataframe

    instance = object.__new__(Concrete)
    assert instance.leverage("BTC/USDT", None, 100.0, 1.0, 5.0, None, "long") == 1.0
