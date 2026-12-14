"""Shared Freqtrade strategy base.

Parameters arrive as JSON in the NOTTRA_PARAMS environment variable. The
walk-forward runner sets it for every backtest, so the strategy file itself
stays fixed and the selected parameters are always logged next to the result.

Costs: 0.1% fee plus 0.05% slippage per side, charged by the engine as a
0.15% fee (see ``costs.py``). Take profit and stop loss are explicit.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from freqtrade.strategy import IStrategy

from nottra_quant.costs import TIMEFRAME
from nottra_quant.decisions import DecisionLog
from nottra_quant.protection import (
    Block,
    ProtectionGuard,
    apply_regime_stake,
    cooldown_ok,
    data_health,
    load_limits,
    min_hold_elapsed,
)
from nottra_quant.risk import RiskLimits

LIMITS = RiskLimits()

# Freqtrade 2026.11 reads protections from the strategy, not from the config.
# 24 candles = one day on 1h, 168 candles = one week.
PROTECTIONS = [
    {
        "method": "MaxDrawdown",
        "lookback_period_candles": 24,
        "trade_limit": 1,
        "stop_duration_candles": 24,
        "max_allowed_drawdown": LIMITS.max_daily_loss_pct,
    },
    {
        "method": "MaxDrawdown",
        "lookback_period_candles": 168,
        "trade_limit": 1,
        "stop_duration_candles": 168,
        "max_allowed_drawdown": LIMITS.max_weekly_loss_pct,
    },
]


class NottraStrategy(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = TIMEFRAME
    can_short = False
    process_only_new_candles = True
    trailing_stop = False
    use_exit_signal = True
    exit_profit_only = False
    ignore_roi_if_entry_signal = False
    position_adjustment_enable = False

    # Market orders fill at the next candle open, never at the signal close.
    order_types = {
        "entry": "market",
        "exit": "market",
        "stoploss": "market",
        "stoploss_on_exchange": False,
    }

    # Every strategy states its own values; the base keeps them visible.
    stoploss = -LIMITS.stoploss_pct
    minimal_roi = {"0": LIMITS.takeprofit_pct}
    startup_candle_count = 220

    DEFAULT_PARAMS: dict[str, Any] = {}
    protections = PROTECTIONS

    def _decision_log(self) -> DecisionLog:
        log = getattr(self, "_dlog", None)
        if log is None:
            log = DecisionLog(os.environ.get("NOTTRA_DECISIONS_DB", "paper/decisions.sqlite"))
            self._dlog = log
        return log

    def record_decisions(
        self,
        dataframe: Any,
        pair: str,
        enter: bool,
        exit_signal: bool,
        entry_reason: str = "entry rule matched",
        exit_reason: str = "exit rule matched",
    ) -> None:
        """Write one row for the last closed candle when logging is enabled.

        Set ``NOTTRA_LOG_DECISIONS=1`` to turn the log on. Backtests stay quiet
        by default; the dry run and the paper loop turn it on.
        """
        if not os.environ.get("NOTTRA_LOG_DECISIONS") or len(dataframe) == 0:
            return
        row = dataframe.iloc[-1]
        signal = "enter" if enter else ("exit" if exit_signal else "hold")
        reason = entry_reason if enter else (exit_reason if exit_signal else "no rule matched")
        indicators = {
            name: round(float(row[name]), 6)
            for name in ("close", "rsi", "atr_pct", "adx", "ema_fast", "ema_slow", "volume")
            if name in dataframe.columns and row[name] == row[name]
        }
        self._decision_log().record(
            ts=row["date"],
            pair=pair,
            signal=signal,
            price=float(row["close"]),
            indicators=indicators,
            reason=reason,
        )

    def protection(self):
        """The guard, or None when NOTTRA_PROTECTION=0 (walk-forward sets that)."""
        cached = getattr(self, "_guard", "unset")
        if cached != "unset":
            return cached
        if os.environ.get("NOTTRA_PROTECTION", "1") == "0":
            self._guard = None
            return None
        state = os.environ.get("NOTTRA_PROTECTION_STATE", "paper/protection_state.json")
        config = os.environ.get("NOTTRA_PROTECTION_CONFIG", "configs/protection.json")
        log = self._decision_log() if os.environ.get("NOTTRA_LOG_DECISIONS") else None
        self._guard = ProtectionGuard(load_limits(config), Path(state), log)
        return self._guard

    def protection_limits(self):
        """The configured limits, also when the stateful guard is off."""
        cached = getattr(self, "_plimits", None)
        if cached is None:
            config = os.environ.get(
                "NOTTRA_PROTECTION_CONFIG", "configs/protection.json"
            )
            cached = load_limits(config)
            self._plimits = cached
        return cached

    def _equity(self, fallback):
        try:
            total = float(self.wallets.get_total_stake_amount())
        except Exception:
            return fallback
        return total if total > 0 else fallback

    def _open_positions(self):
        try:
            from freqtrade.persistence import Trade

            return int(Trade.get_open_trade_count())
        except Exception:
            return 0

    def _session_paused(self):
        from nottra_quant.session import is_paused

        try:
            return is_paused()
        except Exception:
            return False

    def _analyzed(self, pair):
        try:
            frame, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
            return frame
        except Exception:
            return None

    def _regime_unstable(self, pair):
        frame = self._analyzed(pair)
        try:
            return bool(frame["regime_unstable"].iloc[-1])
        except Exception:
            return False

    def custom_stake_amount(
        self,
        pair,
        current_time,
        current_rate,
        proposed_stake,
        min_stake,
        max_stake,
        leverage,
        entry_tag,
        side,
        **kwargs,
    ):
        """Cap the stake, then cut it in an unstable regime. Checked before every entry."""
        limits = self.protection_limits()
        stake = proposed_stake
        guard = self.protection()
        if guard is not None:
            stake, _cap_note = guard.allowed_stake(self._equity(proposed_stake), stake)
        stake, _note = apply_regime_stake(stake, self._regime_unstable(pair), limits)
        if stake <= 0:
            return 0.0
        if min_stake and stake < float(min_stake):
            return 0.0
        return stake

    def confirm_trade_exit(
        self, pair, trade, order_type, amount, rate, time_in_force,
        exit_reason, current_time, **kwargs,
    ) -> bool:
        """Block a voluntary exit before the minimum hold time.

        Stop loss exits are not voluntary: they pass. Freqtrade calls this
        for signal exits and ROI exits.
        """
        allowed = True
        if exit_reason not in ("stop_loss", "trailing_stop_loss", "liquidation"):
            try:
                opened = trade.open_date_utc if hasattr(trade, "open_date_utc") else trade.open_date
                if not min_hold_elapsed(opened, current_time, self.protection_limits().min_hold_minutes):
                    allowed = False
            except Exception:
                allowed = True
        if allowed:
            # Any confirmed exit starts the same-symbol wait at once.
            self._record_exit(pair, current_time)
        return allowed

    def _last_exit_at(self, pair: str):
        """Last exit time for this pair from the state file, or None."""
        try:
            import json as _json
            from pathlib import Path as _Path
            state_path = _Path(os.environ.get("NOTTRA_PROTECTION_STATE", "paper/protection_state.json"))
            data = _json.loads(state_path.read_text(encoding="utf-8"))
            stamp = (data.get("last_exit") or {}).get(pair)
            return stamp
        except Exception:
            return None

    def _record_exit(self, pair: str, when) -> None:
        try:
            import json as _json
            from pathlib import Path as _Path
            state_path = _Path(os.environ.get("NOTTRA_PROTECTION_STATE", "paper/protection_state.json"))
            try:
                data = _json.loads(state_path.read_text(encoding="utf-8"))
            except Exception:
                data = {}
            data.setdefault("last_exit", {})[pair] = str(when)
            state_path.parent.mkdir(parents=True, exist_ok=True)
            state_path.write_text(_json.dumps(data, indent=1), encoding="utf-8")
        except Exception:
            pass

    def confirm_trade_entry(
        self,
        pair,
        order_type,
        amount,
        rate,
        time_in_force,
        current_time,
        entry_tag,
        side,
        **kwargs,
    ):
        """Last gate before an order. A refusal is written to the log with its reason."""
        guard = self.protection()
        if guard is None:
            return True
        last_exit = self._last_exit_at(pair)
        if last_exit is not None and not cooldown_ok(
            last_exit, current_time, self.protection_limits().cooldown_minutes
        ):
            guard.record_block(
                Block("cooldown", f"re-entry wait after exit on {pair}"),
                pair, current_time, rate,
            )
            return False
        equity = self._equity(float(rate) * float(amount))
        frame = self._analyzed(pair)
        data_ok, data_reason = (
            data_health(frame, current_time, guard.limits) if frame is not None else (True, "")
        )
        block = guard.gate(
            equity,
            current_time,
            open_positions=self._open_positions(),
            data_ok=data_ok,
            data_reason=data_reason,
            paused=self._session_paused(),
        )
        if (
            block is None
            and self.protection_limits().unstable_stake_factor == 0.0
            and self._regime_unstable(pair)
        ):
            block = Block("regime_stake", "unstable regime: no entry")
        if block is not None:
            guard.record_block(block, pair, current_time, rate)
            return False
        return True

    def signal_params(self, defaults: dict[str, Any] | None = None) -> dict[str, Any]:
        base = dict(defaults if defaults is not None else self.DEFAULT_PARAMS)
        raw = os.environ.get("NOTTRA_PARAMS", "")
        if raw:
            overrides = json.loads(raw)
            unknown = set(overrides) - set(base)
            if unknown:
                raise ValueError(f"unknown strategy parameters: {sorted(unknown)}")
            base.update(overrides)
        return base

    def leverage(
        self,
        pair: str,
        current_time: Any,
        current_rate: float,
        proposed_leverage: float,
        max_leverage: float,
        entry_tag: str | None,
        side: str,
        **kwargs: Any,
    ) -> float:
        """Always 1.0. This system never uses leverage."""
        return 1.0
