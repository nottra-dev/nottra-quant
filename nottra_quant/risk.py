"""Risk rules: fixed sizing, stop loss, take profit, daily and weekly loss stops.

The rules are plain functions and one small state machine so that they can be
tested without an exchange, without Freqtrade and without network access.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Any

from .metrics import parse_ts


@dataclass(frozen=True)
class RiskLimits:
    stake_pct: float = 0.20
    stoploss_pct: float = 0.05
    takeprofit_pct: float = 0.10
    max_daily_loss_pct: float = 0.03
    max_weekly_loss_pct: float = 0.07
    max_open_trades: int = 1
    leverage: float = 1.0

    def validate(self) -> None:
        if not 0 < self.stake_pct <= 1:
            raise ValueError("stake_pct must be in (0, 1]")
        if not 0 < self.stoploss_pct < 1:
            raise ValueError("stoploss_pct must be in (0, 1)")
        if not self.takeprofit_pct > 0:
            raise ValueError("takeprofit_pct must be positive")
        if not 0 < self.max_daily_loss_pct < 1:
            raise ValueError("max_daily_loss_pct must be in (0, 1)")
        if not 0 < self.max_weekly_loss_pct < 1:
            raise ValueError("max_weekly_loss_pct must be in (0, 1)")
        if self.max_open_trades < 1:
            raise ValueError("max_open_trades must be >= 1")
        if self.leverage != 1.0:
            raise ValueError("leverage must be exactly 1.0: this system never uses leverage")

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def position_size(equity: float, limits: RiskLimits) -> float:
    """Stake in quote currency. Never more than the equity."""
    if equity <= 0:
        return 0.0
    return equity * limits.stake_pct


def stop_price(entry_price: float, limits: RiskLimits) -> float:
    return entry_price * (1.0 - limits.stoploss_pct)


def take_profit_price(entry_price: float, limits: RiskLimits) -> float:
    return entry_price * (1.0 + limits.takeprofit_pct)


def start_of_day(ts: datetime) -> datetime:
    ts = parse_ts(ts)
    return ts.replace(hour=0, minute=0, second=0, microsecond=0)


def start_of_week(ts: datetime) -> datetime:
    day = start_of_day(ts)
    return day - timedelta(days=day.weekday())


class RiskGuard:
    """Tracks equity at the start of the UTC day and week, and blocks trading.

    A block lasts until the next day or week starts. The guard does not change
    positions that are already open; it stops new entries only.
    """

    def __init__(
        self,
        limits: RiskLimits,
        equity: float,
        now: datetime,
        day_start_equity: float | None = None,
        week_start_equity: float | None = None,
        day_anchor: datetime | None = None,
        week_anchor: datetime | None = None,
    ) -> None:
        limits.validate()
        self.limits = limits
        self.now = parse_ts(now)
        self.day_anchor = parse_ts(day_anchor) if day_anchor else start_of_day(self.now)
        self.week_anchor = parse_ts(week_anchor) if week_anchor else start_of_week(self.now)
        self.day_start_equity = day_start_equity if day_start_equity is not None else equity
        self.week_start_equity = week_start_equity if week_start_equity is not None else equity
        self.blocked_reason: str | None = None

    def _roll(self, now: datetime, equity: float) -> None:
        now = parse_ts(now)
        day = start_of_day(now)
        week = start_of_week(now)
        if day != self.day_anchor:
            self.day_anchor = day
            self.day_start_equity = equity
            self.blocked_reason = None
        if week != self.week_anchor:
            self.week_anchor = week
            self.week_start_equity = equity
            self.blocked_reason = None
        self.now = now

    def observe(self, equity: float, now: datetime) -> None:
        """Feed the current equity. Called on every new candle."""
        self._roll(now, equity)
        daily_loss = self.daily_loss_pct(equity)
        weekly_loss = self.weekly_loss_pct(equity)
        if daily_loss >= self.limits.max_daily_loss_pct:
            self.blocked_reason = (
                f"daily loss stop: {daily_loss:.2%} >= {self.limits.max_daily_loss_pct:.2%}"
            )
        elif weekly_loss >= self.limits.max_weekly_loss_pct:
            self.blocked_reason = (
                f"weekly loss stop: {weekly_loss:.2%} >= {self.limits.max_weekly_loss_pct:.2%}"
            )

    def can_open(self, now: datetime, equity: float, open_trades: int = 0) -> tuple[bool, str]:
        self.observe(equity, now)
        if open_trades >= self.limits.max_open_trades:
            return False, "max_open_trades reached"
        if self.blocked_reason:
            return False, self.blocked_reason
        return True, "ok"

    def daily_loss_pct(self, equity: float) -> float:
        if self.day_start_equity <= 0:
            return 0.0
        return max(0.0, 1.0 - equity / self.day_start_equity)

    def weekly_loss_pct(self, equity: float) -> float:
        if self.week_start_equity <= 0:
            return 0.0
        return max(0.0, 1.0 - equity / self.week_start_equity)
