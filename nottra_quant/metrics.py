"""Performance metrics for realized trades.

Every metric here is computed from closed trades and a starting balance.
No metric uses future data: the equity curve only moves when a trade closes.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

DAYS_PER_YEAR = 365.0
EPS = 1e-12


def parse_ts(value: str | datetime) -> datetime:
    """Parse an ISO timestamp and always return an aware UTC datetime."""
    if isinstance(value, datetime):
        dt = value
    else:
        text = value.replace("Z", "+00:00")
        dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


@dataclass(frozen=True)
class Trade:
    """One closed trade, normalized from a Freqtrade export."""

    pair: str
    open_date: datetime
    close_date: datetime
    open_rate: float
    close_rate: float
    amount: float
    stake: float
    fee_open: float
    fee_close: float
    profit_abs: float
    profit_ratio: float
    exit_reason: str
    enter_tag: str = ""
    leverage: float = 1.0
    feed_id: str = ""
    feed_label: str = ""

    @property
    def duration(self) -> timedelta:
        return self.close_date - self.open_date

    @classmethod
    def from_freqtrade(cls, raw: dict[str, Any]) -> Trade:
        stake = float(raw.get("stake_amount") or 0.0)
        amount = float(raw.get("amount") or 0.0)
        return cls(
            pair=str(raw["pair"]),
            open_date=parse_ts(raw["open_date"]),
            close_date=parse_ts(raw["close_date"]),
            open_rate=float(raw["open_rate"]),
            close_rate=float(raw["close_rate"]),
            amount=amount,
            stake=stake,
            fee_open=float(raw.get("fee_open") or 0.0),
            fee_close=float(raw.get("fee_close") or 0.0),
            profit_abs=float(raw.get("profit_abs") or 0.0),
            profit_ratio=float(raw.get("profit_ratio") or 0.0),
            exit_reason=str(raw.get("exit_reason") or ""),
            enter_tag=str(raw.get("enter_tag") or ""),
            leverage=float(raw.get("leverage") or 1.0),
            feed_id=str(raw.get("feed_id") or raw.get("entry_feed_id") or ""),
            feed_label=str(raw.get("feed_label") or raw.get("entry_feed_label") or ""),
        )


@dataclass
class Metrics:
    trades: int
    wins: int
    losses: int
    win_rate: float
    gross_profit: float
    gross_loss: float
    profit_factor: float | None
    expectancy_abs: float
    expectancy_pct: float
    total_return_pct: float
    final_balance: float
    max_drawdown_pct: float
    sharpe: float | None
    sortino: float | None
    exposure_pct: float
    avg_trade_duration_hours: float
    buy_hold_return_pct: float | None = None
    feed_id: str = ""
    feed_label: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "trades": self.trades,
            "wins": self.wins,
            "losses": self.losses,
            "win_rate": self.win_rate,
            "gross_profit": self.gross_profit,
            "gross_loss": self.gross_loss,
            "profit_factor": self.profit_factor,
            "expectancy_abs": self.expectancy_abs,
            "expectancy_pct": self.expectancy_pct,
            "total_return_pct": self.total_return_pct,
            "final_balance": self.final_balance,
            "max_drawdown_pct": self.max_drawdown_pct,
            "sharpe": self.sharpe,
            "sortino": self.sortino,
            "exposure_pct": self.exposure_pct,
            "avg_trade_duration_hours": self.avg_trade_duration_hours,
            "buy_hold_return_pct": self.buy_hold_return_pct,
            "feed_id": self.feed_id,
            "feed_label": self.feed_label,
        }


def equity_points(trades: Iterable[Trade], start_balance: float) -> list[tuple[datetime, float]]:
    """Return (timestamp, equity) after each closed trade, in close order."""
    ordered = sorted(trades, key=lambda t: t.close_date)
    balance = float(start_balance)
    points: list[tuple[datetime, float]] = []
    for trade in ordered:
        balance += trade.profit_abs
        points.append((trade.close_date, balance))
    return points


def max_drawdown(equity: Sequence[float]) -> float:
    """Peak-to-trough drawdown as a positive fraction (0.25 == -25%)."""
    if not equity:
        return 0.0
    peak = equity[0]
    worst = 0.0
    for value in equity:
        peak = max(peak, value)
        if peak > 0:
            worst = max(worst, (peak - value) / peak)
    return worst


def daily_returns(
    trades: Iterable[Trade], start_balance: float, start: datetime, end: datetime
) -> list[float]:
    """Daily equity returns from realized PnL, one value per full day."""
    start = parse_ts(start)
    end = parse_ts(end)
    if start_balance <= 0 or end <= start:
        return []
    points = equity_points(trades, start_balance)
    equity = start_balance
    prev = start_balance
    idx = 0
    returns: list[float] = []
    day = start
    while day + timedelta(days=1) <= end:
        day_end = day + timedelta(days=1)
        while idx < len(points) and points[idx][0] <= day_end:
            equity = points[idx][1]
            idx += 1
        if prev > 0:
            returns.append((equity - prev) / prev)
        prev = equity
        day = day_end
    return returns


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _stdev(values: Sequence[float]) -> float:
    if len(values) < 2:
        return 0.0
    mean = _mean(values)
    var = sum((v - mean) ** 2 for v in values) / (len(values) - 1)
    return math.sqrt(var)


def sharpe_ratio(returns: Sequence[float]) -> float | None:
    if len(returns) < 2:
        return None
    sd = _stdev(returns)
    if sd < EPS:
        return None
    return _mean(returns) / sd * math.sqrt(DAYS_PER_YEAR)


def sortino_ratio(returns: Sequence[float]) -> float | None:
    if len(returns) < 2:
        return None
    downside = [r for r in returns if r < 0]
    if not downside:
        return None
    downside_dev = math.sqrt(sum(r * r for r in downside) / len(returns))
    if downside_dev < EPS:
        return None
    return _mean(returns) / downside_dev * math.sqrt(DAYS_PER_YEAR)


def exposure(trades: Iterable[Trade], start: datetime, end: datetime) -> float:
    """Fraction of the period with at least one open position (0..1)."""
    start = parse_ts(start)
    end = parse_ts(end)
    total = (end - start).total_seconds()
    if total <= 0:
        return 0.0
    intervals = sorted(
        (max(t.open_date, start), min(t.close_date, end))
        for t in trades
        if t.close_date > start and t.open_date < end
    )
    covered = 0.0
    current_start: datetime | None = None
    current_end: datetime | None = None
    for left, right in intervals:
        if right <= left:
            continue
        if current_end is None or left > current_end:
            if current_start is not None and current_end is not None:
                covered += (current_end - current_start).total_seconds()
            current_start, current_end = left, right
        else:
            current_end = max(current_end, right)
    if current_start is not None and current_end is not None:
        covered += (current_end - current_start).total_seconds()
    return min(1.0, covered / total)


def compute_metrics(
    trades: Sequence[Trade],
    start_balance: float,
    start: datetime,
    end: datetime,
    buy_hold_return: float | None = None,
    feed_id: str = "",
    feed_label: str = "",
) -> Metrics:
    """Compute the full metric set for a closed-trade list."""
    ordered = sorted(trades, key=lambda t: t.close_date)
    profits = [t.profit_abs for t in ordered]
    wins = [p for p in profits if p > 0]
    losses = [p for p in profits if p < 0]
    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    profit_factor = (gross_profit / gross_loss) if gross_loss > EPS else None
    final_balance = start_balance + sum(profits)
    total_return = (final_balance / start_balance - 1.0) if start_balance > 0 else 0.0
    curve = [start_balance] + [p[1] for p in equity_points(ordered, start_balance)]
    rets = daily_returns(ordered, start_balance, start, end)
    avg_hours = (
        sum(t.duration.total_seconds() for t in ordered) / len(ordered) / 3600
        if ordered
        else 0.0
    )
    return Metrics(
        trades=len(ordered),
        wins=len(wins),
        losses=len(losses),
        win_rate=(len(wins) / len(ordered)) if ordered else 0.0,
        gross_profit=gross_profit,
        gross_loss=gross_loss,
        profit_factor=profit_factor,
        expectancy_abs=_mean(profits),
        expectancy_pct=_mean([t.profit_ratio for t in ordered]),
        total_return_pct=total_return * 100,
        final_balance=final_balance,
        max_drawdown_pct=max_drawdown(curve) * 100,
        sharpe=sharpe_ratio(rets),
        sortino=sortino_ratio(rets),
        exposure_pct=exposure(ordered, start, end) * 100,
        avg_trade_duration_hours=avg_hours,
        buy_hold_return_pct=buy_hold_return * 100.0 if buy_hold_return is not None else None,
        feed_id=feed_id,
        feed_label=feed_label,
    )


@dataclass
class RunResult:
    """Everything a report needs for one strategy run."""

    strategy: str
    timeframe: str
    pairs: list[str]
    start: datetime
    end: datetime
    start_balance: float
    trades: list[Trade] = field(default_factory=list)
    buy_hold_return_pct: float | None = None

    def metrics(self) -> Metrics:
        return compute_metrics(
            self.trades, self.start_balance, self.start, self.end, self.buy_hold_return_pct
        )
