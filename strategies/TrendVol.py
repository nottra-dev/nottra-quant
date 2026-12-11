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
        params = self.signal_params()
        mask = trend_entry(dataframe, params)
        exit_mask = trend_exit(dataframe, params)
        dataframe.loc[mask, "enter_long"] = 1
        dataframe.loc[mask, "enter_tag"] = "trend_vol"
        if len(dataframe):
            self.record_decisions(
                dataframe,
                metadata["pair"],
                bool(mask.iloc[-1]),
                bool(exit_mask.iloc[-1]),
                entry_reason=(
                    f"EMA{params['ema_fast']} above EMA{params['ema_slow']}, price above slow "
                    f"EMA, ATR inside band, RSI below {params['rsi_max']}"
                ),
                exit_reason=(
                    f"EMA cross down or RSI above {params['rsi_exit']}"
                ),
            )
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        mask = trend_exit(dataframe, self.signal_params())
        dataframe.loc[mask, "exit_long"] = 1
        dataframe.loc[mask, "exit_tag"] = "trend_off"
        return dataframe
