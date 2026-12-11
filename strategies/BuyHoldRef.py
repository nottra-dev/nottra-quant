"""Buy and hold reference for the lab, at the same 20% stake as every row.

Buys on the first candle of the window and never sells. No stop loss and no
take profit: this row shows what the market did, with the same commission
paid on entry. It is the reference every other row must beat after costs.
"""

from __future__ import annotations

from pandas import DataFrame

from nottra_quant.signals import buyhold_entry, buyhold_exit
from nottra_quant.strategy_base import NottraStrategy


class BuyHoldRef(NottraStrategy):
    timeframe = "1h"
    startup_candle_count = 1
    stoploss = -0.99
    minimal_roi = {"0": 100.0}

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        mask = buyhold_entry(dataframe)
        dataframe.loc[mask, "enter_long"] = 1
        dataframe.loc[mask, "enter_tag"] = "buyhold_ref"
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[buyhold_exit(dataframe), "exit_long"] = 1
        return dataframe
