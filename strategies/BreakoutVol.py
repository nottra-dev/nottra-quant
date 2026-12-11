"""Volatility breakout on 1h candles.

Enter long on a close above the highest high of the previous N candles, when
realised volatility sits inside the declared band and price is above the
long average. Exit when the close falls below the lowest low of the last
candles. N, the band and the averages are parameters from
``configs/strategies.json``.
"""

from __future__ import annotations

from pandas import DataFrame

from nottra_quant.lab_config import lab_defaults
from nottra_quant.lab_signals import breakout_entry, breakout_exit, breakout_indicators
from nottra_quant.strategy_base import NottraStrategy

DEFAULTS = lab_defaults("BreakoutVol")


class BreakoutVol(NottraStrategy):
    timeframe = "1h"
    startup_candle_count = 220
    DEFAULT_PARAMS = DEFAULTS

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return breakout_indicators(dataframe, self.signal_params())

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        mask = breakout_entry(dataframe, self.signal_params())
        dataframe.loc[mask, "enter_long"] = 1
        dataframe.loc[mask, "enter_tag"] = "breakout_vol"
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        mask = breakout_exit(dataframe, self.signal_params())
        dataframe.loc[mask, "exit_long"] = 1
        dataframe.loc[mask, "exit_tag"] = "breakout_off"
        return dataframe
