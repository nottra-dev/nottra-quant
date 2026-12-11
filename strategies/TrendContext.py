"""Best trend rule with the context as an entry veto only.

The entry rule is the lab trend (fast above slow, price above the slow
average, ADX strong enough, RSI not stretched, volatility in band). The
context never creates a signal: it only blocks an entry when the daily Fear
& Greed value is at most ``fear_greed_min`` or the funding rate is above
``funding_max``. Both thresholds are parameters in ``configs/strategies.json``;
the veto reason is written with the decision log when it fires.

For the backtest, the history comes from the public sources (no key):
``NOTTRA_FG_HISTORY`` points to a JSON file with daily values, and
``NOTTRA_FUNDING_HISTORY`` to hourly funding values. When a file is absent
the corresponding input is missing and cannot veto by itself.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from pandas import DataFrame

from nottra_quant.context import fear_greed_history
from nottra_quant.lab_config import lab_defaults
from nottra_quant.lab_signals import (
    context_veto_series,
    lab_trend_entry,
    lab_trend_exit,
    lab_trend_indicators,
)
from nottra_quant.strategy_base import NottraStrategy

DEFAULTS = lab_defaults("TrendContext")


def _load_json_map(path_value: str | None) -> dict:
    if not path_value:
        return {}
    path = Path(path_value)
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _fear_greed_map() -> dict[str, int | None]:
    from_file = _load_json_map(os.environ.get("NOTTRA_FG_HISTORY"))
    if from_file:
        return {str(k): (int(v) if v is not None else None) for k, v in from_file.items()}
    try:
        history = fear_greed_history(limit=365)
    except Exception:
        return {}
    out: dict[str, int | None] = {}
    for row in history:
        if isinstance(row, dict) and row.get("date"):
            out[str(row["date"])[:10]] = (
                int(row["value"]) if row.get("value") is not None else None
            )
    return out


def _funding_map() -> dict[str, float | None]:
    from_file = _load_json_map(os.environ.get("NOTTRA_FUNDING_HISTORY"))
    return {str(k): (float(v) if v is not None else None) for k, v in from_file.items()}


class TrendContext(NottraStrategy):
    timeframe = "1h"
    startup_candle_count = 220
    DEFAULT_PARAMS = DEFAULTS

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return lab_trend_indicators(dataframe, self.signal_params())

    def _veto(self, dataframe: DataFrame) -> DataFrame:
        params = self.signal_params()
        veto = context_veto_series(
            dataframe["date"], _fear_greed_map(), _funding_map(), params
        )
        out = dataframe.copy()
        out["context_veto"] = veto.values
        return out

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        params = self.signal_params()
        framed = self._veto(dataframe)
        mask = lab_trend_entry(framed, params) & ~framed["context_veto"]
        dataframe.loc[mask, "enter_long"] = 1
        dataframe.loc[mask, "enter_tag"] = "trend_context"
        if len(dataframe):
            vetoed = bool(framed["context_veto"].iloc[-1])
            self.record_decisions(
                dataframe,
                metadata["pair"],
                bool(mask.iloc[-1]),
                False,
                entry_reason=(
                    f"trend rule matched, context allows (Fear & Greed > "
                    f"{params['fear_greed_min']}, funding below {params['funding_max']})"
                ),
                exit_reason="context veto is an entry veto only; no exit",
            )
            if vetoed:
                self.record_decisions(
                    dataframe,
                    metadata["pair"],
                    False,
                    False,
                    entry_reason=(
                        f"context veto: Fear & Greed <= {params['fear_greed_min']} "
                        f"or funding > {params['funding_max']}"
                    ),
                )
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        mask = lab_trend_exit(dataframe, self.signal_params())
        dataframe.loc[mask, "exit_long"] = 1
        dataframe.loc[mask, "exit_tag"] = "trend_off"
        return dataframe
