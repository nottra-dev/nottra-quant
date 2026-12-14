"""Trend following where a FreqAI model decides, not fixed thresholds.

FreqAI trains a small local model on past candles and predicts the return of
the next ``label_period_candles`` candles for each pair. The strategy enters
when the prediction is above the round-trip cost and the market is not in an
unstable regime. Stops, take profit, fees and walk-forward folds are the same
as the rule-based strategies, so the comparison is fair.

No paid API, no key, no remote training: the model trains on this machine.
"""

from __future__ import annotations

from pandas import DataFrame

from nottra_quant.costs import ALL_IN_FEE
from nottra_quant.regime import RegimeLimits, unstable_mask
from nottra_quant.signals import TREND_DEFAULTS
from nottra_quant.strategy_base import NottraStrategy


class TrendFreqAI(NottraStrategy):
    startup_candle_count = 240

    regime_limits = RegimeLimits()
    # Two sides at 0.15% each is the minimum edge the model must predict.
    min_prediction = ALL_IN_FEE * 2
    ema_period = TREND_DEFAULTS["ema_slow"]

    def feature_engineering_expand_all(
        self, dataframe: DataFrame, period: int, metadata: dict, **kwargs
    ) -> DataFrame:
        from nottra_quant.indicators import atr_series, ema_series, rsi_series

        dataframe[f"%-rsi_{period}"] = rsi_series(dataframe["close"], period)
        dataframe[f"%-atr_{period}"] = atr_series(dataframe, period) / dataframe["close"]
        dataframe[f"%-ema_{period}"] = ema_series(dataframe["close"], period) / dataframe["close"]
        return dataframe

    def feature_engineering_expand_basic(
        self, dataframe: DataFrame, metadata: dict, **kwargs
    ) -> DataFrame:
        dataframe["%-pct-change"] = dataframe["close"].pct_change()
        dataframe["%-raw_volume"] = dataframe["volume"]
        return dataframe

    def feature_engineering_standard(
        self, dataframe: DataFrame, metadata: dict, **kwargs
    ) -> DataFrame:
        dataframe["%-day_of_week"] = dataframe["date"].dt.dayofweek
        dataframe["%-hour_of_day"] = dataframe["date"].dt.hour
        return dataframe

    def set_freqai_targets(self, dataframe: DataFrame, metadata: dict, **kwargs) -> DataFrame:
        label_period = int(self.freqai_info["feature_parameters"]["label_period_candles"])
        dataframe["&-s_close"] = (
            dataframe["close"].shift(-label_period) / dataframe["close"] - 1.0
        )
        return dataframe

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        from nottra_quant.indicators import ema_series

        dataframe["ema_slow"] = ema_series(dataframe["close"], int(self.ema_period))
        dataframe = self.freqai.start(dataframe, metadata, self)
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        blocked = unstable_mask(dataframe, self.regime_limits)
        condition = (
            (dataframe["do_predict"] == 1)
            & (dataframe["&-s_close"] > self.min_prediction)
            & (dataframe["close"] > dataframe["ema_slow"])
            & ~blocked
            & (dataframe["volume"] > 0)
        ).fillna(False)
        dataframe.loc[condition, "enter_long"] = 1
        dataframe.loc[condition, "enter_tag"] = "freqai_trend"
        if len(dataframe):
            prediction = dataframe["&-s_close"].iloc[-1]
            self.record_decisions(
                dataframe,
                metadata["pair"],
                bool(condition.iloc[-1]),
                False,
                entry_reason=(
                    f"FreqAI predicted {prediction:.4f} over the label period, "
                    f"above the {self.min_prediction:.4f} cost floor, regime calm"
                ),
            )
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        condition = (
            (dataframe["do_predict"] == 0)
            | (dataframe["&-s_close"] < 0)
            | (dataframe["close"] < dataframe["ema_slow"])
        ).fillna(False)
        dataframe.loc[condition, "exit_long"] = 1
        dataframe.loc[condition, "exit_tag"] = "freqai_off"
        return dataframe
