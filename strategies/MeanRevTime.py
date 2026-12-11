"""Mean reversion on 1h candles with a hard time stop.

Enter on a close below the lower Bollinger band with oversold RSI while price
is above the long average. Exit at the middle band, when RSI recovers, or
when ``max_hold_hours`` is reached — whichever comes first. The band, the
thresholds and the time stop are parameters from ``configs/strategies.json``.
"""

from __future__ import annotations

from datetime import timedelta

from pandas import DataFrame

from nottra_quant.lab_config import lab_defaults
from nottra_quant.lab_signals import (
    meanrev_time_entry,
    meanrev_time_exit,
    meanrev_time_indicators,
)
from nottra_quant.strategy_base import NottraStrategy

DEFAULTS = lab_defaults("MeanRevTime")


class MeanRevTime(NottraStrategy):
    timeframe = "1h"
    startup_candle_count = 220
    DEFAULT_PARAMS = DEFAULTS

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return meanrev_time_indicators(dataframe, self.signal_params())

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        mask = meanrev_time_entry(dataframe, self.signal_params())
        dataframe.loc[mask, "enter_long"] = 1
        dataframe.loc[mask, "enter_tag"] = "meanrev_time"
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        mask = meanrev_time_exit(dataframe, self.signal_params())
        dataframe.loc[mask, "exit_long"] = 1
        dataframe.loc[mask, "exit_tag"] = "meanrev_done"
        return dataframe

    def custom_exit(
        self, pair: str, trade, current_time, current_rate, **kwargs
    ) -> str | bool:
        """Time stop: close after max_hold_hours, whatever the price does."""
        params = self.signal_params()
        limit = timedelta(hours=int(params["max_hold_hours"]))
        if current_time >= trade.open_date_utc + limit:
            return "time_stop"
        return False
