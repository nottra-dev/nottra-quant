"""Buy and hold baseline.

Buys on the first candle of the test window and never sells. Stop loss and
take profit are disabled on purpose: this row exists to show what the market
did, with the same 0.1% fee paid on entry. It is a reference, not a strategy
we claim to improve on.
"""

from __future__ import annotations

from pandas import DataFrame

from nottra_quant.signals import buyhold_entry, buyhold_exit
from nottra_quant.strategy_base import NottraStrategy


class BuyHold(NottraStrategy):
    startup_candle_count = 1
    stoploss = -0.99
    minimal_roi = {"0": 100.0}

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        mask = buyhold_entry(dataframe)
        dataframe.loc[mask, "enter_long"] = 1
        dataframe.loc[mask, "enter_tag"] = "buy_hold"
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[buyhold_exit(dataframe), "exit_long"] = 1
        return dataframe
