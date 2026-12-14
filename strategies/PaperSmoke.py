"""Engine smoke strategy for the dry-run check. Not a research strategy.

It trades 1 minute candles so a full cycle (signal, order, fill, exit) can be
seen in a few minutes. It uses no leverage and a tiny take profit. Its results
are not part of the walk-forward study and say nothing about edge.
"""

from __future__ import annotations

from pandas import DataFrame

from nottra_quant.indicators import ema_series
from nottra_quant.strategy_base import PROTECTIONS, NottraStrategy


class PaperSmoke(NottraStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1m"
    can_short = False
    process_only_new_candles = True
    trailing_stop = False
    startup_candle_count = 10
    stoploss = -0.01
    minimal_roi = {"0": 0.001}
    use_exit_signal = True
    protections = PROTECTIONS
    # Market orders so the simulated cycle always fills in a thin book.
    order_types = {
        "entry": "market",
        "exit": "market",
        "stoploss": "market",
        "stoploss_on_exchange": False,
    }

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_fast"] = ema_series(dataframe["close"], 3)
        dataframe["ema_slow"] = ema_series(dataframe["close"], 10)
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        condition = ((dataframe["close"] > dataframe["ema_fast"]) & (dataframe["volume"] > 0)).fillna(
            False
        )
        exit_condition = (dataframe["close"] < dataframe["ema_fast"]).fillna(False)
        dataframe.loc[condition, "enter_long"] = 1
        dataframe.loc[condition, "enter_tag"] = "smoke"
        if len(dataframe):
            self.record_decisions(
                dataframe,
                metadata["pair"],
                bool(condition.iloc[-1]),
                bool(exit_condition.iloc[-1]),
                entry_reason="close above EMA3 on a 1m candle",
                exit_reason="close below EMA3 on a 1m candle",
            )
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        condition = (dataframe["close"] < dataframe["ema_fast"]).fillna(False)
        dataframe.loc[condition, "exit_long"] = 1
        return dataframe

    def leverage(
        self,
        pair: str,
        current_time,
        current_rate: float,
        proposed_leverage: float,
        max_leverage: float,
        entry_tag: str | None,
        side: str,
        **kwargs,
    ) -> float:
        return 1.0
