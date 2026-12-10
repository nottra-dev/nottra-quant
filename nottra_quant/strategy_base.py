"""Shared Freqtrade strategy base.

Parameters arrive as JSON in the NOTTRA_PARAMS environment variable. The
walk-forward runner sets it for every backtest, so the strategy file itself
stays fixed and the selected parameters are always logged next to the result.

Costs: 0.1% fee plus 0.05% slippage per side, charged by the engine as a
0.15% fee (see ``costs.py``). Take profit and stop loss are explicit.
"""

from __future__ import annotations

import json
import os
from typing import Any

from freqtrade.strategy import IStrategy

from nottra_quant.costs import TIMEFRAME
from nottra_quant.risk import RiskLimits

LIMITS = RiskLimits()

# Freqtrade 2026.11 reads protections from the strategy, not from the config.
# 24 candles = one day on 1h, 168 candles = one week.
PROTECTIONS = [
    {
        "method": "MaxDrawdown",
        "lookback_period_candles": 24,
        "trade_limit": 1,
        "stop_duration_candles": 24,
        "max_allowed_drawdown": LIMITS.max_daily_loss_pct,
    },
    {
        "method": "MaxDrawdown",
        "lookback_period_candles": 168,
        "trade_limit": 1,
        "stop_duration_candles": 168,
        "max_allowed_drawdown": LIMITS.max_weekly_loss_pct,
    },
]


class NottraStrategy(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = TIMEFRAME
    can_short = False
    process_only_new_candles = True
    trailing_stop = False
    use_exit_signal = True
    exit_profit_only = False
    ignore_roi_if_entry_signal = False
    position_adjustment_enable = False

    # Market orders fill at the next candle open, never at the signal close.
    order_types = {
        "entry": "market",
        "exit": "market",
        "stoploss": "market",
        "stoploss_on_exchange": False,
    }

    # Every strategy states its own values; the base keeps them visible.
    stoploss = -LIMITS.stoploss_pct
    minimal_roi = {"0": LIMITS.takeprofit_pct}
    startup_candle_count = 220

    DEFAULT_PARAMS: dict[str, Any] = {}
    protections = PROTECTIONS

    def signal_params(self, defaults: dict[str, Any] | None = None) -> dict[str, Any]:
        base = dict(defaults if defaults is not None else self.DEFAULT_PARAMS)
        raw = os.environ.get("NOTTRA_PARAMS", "")
        if raw:
            overrides = json.loads(raw)
            unknown = set(overrides) - set(base)
            if unknown:
                raise ValueError(f"unknown strategy parameters: {sorted(unknown)}")
            base.update(overrides)
        return base

    def leverage(
        self,
        pair: str,
        current_time: Any,
        current_rate: float,
        proposed_leverage: float,
        max_leverage: float,
        entry_tag: str | None,
        side: str,
        **kwargs: Any,
    ) -> float:
        """Always 1.0. This system never uses leverage."""
        return 1.0
