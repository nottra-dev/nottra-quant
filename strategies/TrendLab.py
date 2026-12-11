"""Strategy lab: trend following on three timeframes, one class each.

The class is shared; only the timeframe and the default parameter set
change. Parameters come from ``configs/strategies.json`` (through
``NOTTRA_PARAMS`` during the walk-forward, or the defaults below when the
file is used directly). No magic number lives in this file.
"""

from __future__ import annotations

from pandas import DataFrame

from nottra_quant.lab_config import lab_defaults
from nottra_quant.lab_signals import lab_trend_entry, lab_trend_exit, lab_trend_indicators
from nottra_quant.strategy_base import NottraStrategy


def _trend_class(name: str, timeframe: str, tag: str) -> type[NottraStrategy]:
    defaults = lab_defaults(name) or {}

    class _TrendLab(NottraStrategy):
        timeframe = timeframe
        startup_candle_count = 220

        def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
            return lab_trend_indicators(dataframe, self.signal_params(defaults))

        def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
            params = self.signal_params(defaults)
            mask = lab_trend_entry(dataframe, params)
            dataframe.loc[mask, "enter_long"] = 1
            dataframe.loc[mask, "enter_tag"] = tag
            return dataframe

        def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
            mask = lab_trend_exit(dataframe, self.signal_params(defaults))
            dataframe.loc[mask, "exit_long"] = 1
            dataframe.loc[mask, "exit_tag"] = "trend_off"
            return dataframe

    _TrendLab.__name__ = name
    _TrendLab.__qualname__ = name
    return _TrendLab


# One class per horizon. The lab runs these through the walk-forward with
# the timeframe given in configs/strategies.json.
TrendH1 = _trend_class("TrendH1", "1h", "trend_h1")
TrendH4 = _trend_class("TrendH4", "4h", "trend_h4")
TrendD1 = _trend_class("TrendD1", "1d", "trend_d1")
