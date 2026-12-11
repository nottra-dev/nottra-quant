"""Trend following that keeps trading in an unstable market, with half the stake.

Same entry rule as TrendVol. The regime is not a gate here: when volatility,
candle width or trend strength is above the limit, the position is opened with
the stake factor from ``configs/protection.json`` (default 0.5) instead of the
full stake. The exit is the plain trend exit.

The comparison answers one question with numbers: in a fragile market, is it
better to stay out (TrendRegime), to trade smaller (this file), or to ignore
the regime (TrendVol)?
"""

from __future__ import annotations

from pandas import DataFrame

from nottra_quant.regime import RegimeLimits, regime_indicators, unstable_mask
from nottra_quant.signals import TREND_DEFAULTS, trend_entry, trend_exit, trend_indicators
from nottra_quant.strategy_base import NottraStrategy


class TrendRegimeStake(NottraStrategy):
    DEFAULT_PARAMS = TREND_DEFAULTS
    startup_candle_count = 220
    regime_limits = RegimeLimits()

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe = trend_indicators(dataframe, self.signal_params())
        dataframe = regime_indicators(dataframe)
        dataframe["regime_unstable"] = unstable_mask(dataframe, self.regime_limits)
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        params = self.signal_params()
        mask = trend_entry(dataframe, params)
        dataframe.loc[mask, "enter_long"] = 1
        dataframe.loc[mask, "enter_tag"] = "trend_regime_stake"
        if len(dataframe):
            unstable = bool(dataframe["regime_unstable"].iloc[-1])
            factor = self.regime_limits.unstable_stake_factor
            self.record_decisions(
                dataframe,
                metadata["pair"],
                bool(mask.iloc[-1]),
                False,
                entry_reason=(
                    f"trend rule matched; unstable regime checked before sizing, "
                    f"stake x{factor} when ATR > {self.regime_limits.atr_pct_max}%, "
                    f"candle width > {self.regime_limits.range_pct_max}% or "
                    f"ADX > {self.regime_limits.adx_max}"
                    + (" (unstable now)" if unstable else " (calm now)")
                ),
            )
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        mask = trend_exit(dataframe, self.signal_params())
        dataframe.loc[mask, "exit_long"] = 1
        dataframe.loc[mask, "exit_tag"] = "trend_off"
        return dataframe
