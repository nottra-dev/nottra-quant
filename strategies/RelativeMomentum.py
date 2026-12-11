"""Relative momentum: hold the stronger of BTC and ETH.

The pick is computed from closed candles only (see
``nottra_quant.lab_signals.momentum_series``). The holding switches only when
the gap between the two returns passes ``switch_gap_pct``, so small gaps do
not trade. Entry and exit signals are produced for the picked pair only;
the other pair gets none.
"""

from __future__ import annotations

from pandas import DataFrame

from nottra_quant.lab_config import lab_defaults
from nottra_quant.lab_signals import ema_series, momentum_frames
from nottra_quant.strategy_base import NottraStrategy

DEFAULTS = lab_defaults("RelativeMomentum")
PAIRS = ("BTC/USDT", "ETH/USDT")


class RelativeMomentum(NottraStrategy):
    timeframe = "1h"
    startup_candle_count = 720
    DEFAULT_PARAMS = DEFAULTS

    def _frames(self) -> dict[str, DataFrame]:
        params = self.signal_params()
        frames: dict[str, DataFrame] = {}
        for pair in PAIRS:
            frame, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
            frames[pair] = frame
        return momentum_frames(frames["BTC/USDT"], frames["ETH/USDT"], params)

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        params = self.signal_params()
        frames = self._frames()
        pick_frame = frames.get(metadata["pair"], dataframe)
        out = dataframe.copy()
        if "momentum_pick" in pick_frame.columns and len(pick_frame) == len(out):
            out["momentum_pick"] = pick_frame["momentum_pick"].values
        else:
            out["momentum_pick"] = "BTC/USDT"
        trend_period = int(params.get("ema_trend", 168) or 168)
        out["trend_ema"] = ema_series(out["close"], trend_period)
        return out

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        pick_ok = dataframe.get("momentum_pick", "") == metadata["pair"]
        trend_ok = dataframe["close"] > dataframe.get("trend_ema", dataframe["close"])
        mask = (pick_ok & trend_ok & (dataframe["volume"] > 0)).fillna(False)
        dataframe.loc[mask, "enter_long"] = 1
        dataframe.loc[mask, "enter_tag"] = "relative_momentum"
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        pick_ok = dataframe.get("momentum_pick", "") == metadata["pair"]
        mask = (~pick_ok).fillna(False)
        dataframe.loc[mask, "exit_long"] = 1
        dataframe.loc[mask, "exit_tag"] = "momentum_switch"
        return dataframe
