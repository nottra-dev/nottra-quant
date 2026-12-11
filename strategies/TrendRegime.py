"""Trend following plus a market regime gate.

The entry rule is the same as TrendVol. The difference is the regime check: on
a candle where volatility (ATR), candle width or trend strength is above the
limit, the strategy does not enter, and it leaves an open position. This is the
defence against a fragile market. The comparison with TrendVol, on the same
folds and the same costs, shows whether the gate helps or hurts.
"""

from __future__ import annotations

from pandas import DataFrame

from nottra_quant.regime import RegimeLimits, regime_indicators, unstable_mask
from nottra_quant.signals import TREND_DEFAULTS, trend_entry, trend_exit, trend_indicators
from nottra_quant.strategy_base import NottraStrategy


class TrendRegime(NottraStrategy):
    DEFAULT_PARAMS = TREND_DEFAULTS
    startup_candle_count = 220
    regime_limits = RegimeLimits()

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe = trend_indicators(dataframe, self.signal_params())
        return regime_indicators(dataframe)

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        params = self.signal_params()
        blocked = unstable_mask(dataframe, self.regime_limits)
        raw_entry = trend_entry(dataframe, params)
        exit_mask = trend_exit(dataframe, params)
        mask = raw_entry & ~blocked
        dataframe.loc[mask, "enter_long"] = 1
        dataframe.loc[mask, "enter_tag"] = "trend_regime"
        if len(dataframe):
            unstable = bool(blocked.iloc[-1])
            self.record_decisions(
                dataframe,
                metadata["pair"],
                bool(mask.iloc[-1]),
                bool(exit_mask.iloc[-1]) or unstable,
                entry_reason=(
                    f"trend rule matched and the market is calm "
                    f"(ATR <= {self.regime_limits.atr_pct_max}%, "
                    f"candle width <= {self.regime_limits.range_pct_max}%, "
                    f"ADX <= {self.regime_limits.adx_max})"
                ),
                exit_reason="trend flipped or the market became unstable",
            )
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        blocked = unstable_mask(dataframe, self.regime_limits)
        mask = trend_exit(dataframe, self.signal_params()) | blocked
        dataframe.loc[mask, "exit_long"] = 1
        dataframe.loc[mask, "exit_tag"] = "trend_off_or_unstable"
        return dataframe
