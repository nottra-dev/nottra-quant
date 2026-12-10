"""Mean reversion with a regime filter.

Enter long on a close below the lower Bollinger band with RSI below 30, but
only when price is above the 200 EMA (bull regime) and ADX is below 25 (no
strong trend). Exit at the middle band or RSI above 55. Stop loss 5%, take
profit 10%.
"""

from __future__ import annotations

from pandas import DataFrame

from nottra_quant.signals import (
    MEANREV_DEFAULTS,
    meanrev_entry,
    meanrev_exit,
    meanrev_indicators,
)
from nottra_quant.strategy_base import NottraStrategy


class MeanRevRegime(NottraStrategy):
    DEFAULT_PARAMS = MEANREV_DEFAULTS
    startup_candle_count = 220

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return meanrev_indicators(dataframe, self.signal_params())

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        mask = meanrev_entry(dataframe, self.signal_params())
        dataframe.loc[mask, "enter_long"] = 1
        dataframe.loc[mask, "enter_tag"] = "meanrev"
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        mask = meanrev_exit(dataframe, self.signal_params())
        dataframe.loc[mask, "exit_long"] = 1
        dataframe.loc[mask, "exit_tag"] = "meanrev_done"
        return dataframe
