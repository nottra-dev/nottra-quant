"""Trend following with a volatility filter.

Enter long when the 50 EMA is above the 200 EMA, price is above the 200 EMA,
ATR is between 0.5% and 6% of price, and RSI is below 70. Exit when the EMAs
cross down or RSI passes 75. Stop loss 5%, take profit 10%.
"""

from __future__ import annotations

from pandas import DataFrame

from nottra_quant.signals import TREND_DEFAULTS, trend_entry, trend_exit, trend_indicators
from nottra_quant.strategy_base import NottraStrategy


class TrendVol(NottraStrategy):
    DEFAULT_PARAMS = TREND_DEFAULTS
    startup_candle_count = 220

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return trend_indicators(dataframe, self.signal_params())

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        mask = trend_entry(dataframe, self.signal_params())
        dataframe.loc[mask, "enter_long"] = 1
        dataframe.loc[mask, "enter_tag"] = "trend_vol"
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        mask = trend_exit(dataframe, self.signal_params())
        dataframe.loc[mask, "exit_long"] = 1
        dataframe.loc[mask, "exit_tag"] = "trend_off"
        return dataframe
