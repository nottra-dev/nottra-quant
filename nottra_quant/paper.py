"""Deterministic paper broker: signal, simulated order, fill, position, exit.

This is the offline harness used by the tests. It applies the same 0.1% fee
per side and the same slippage as the backtests. State is saved to JSON so a
restart continues from the last candle. It never sends a real order.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .equity_history import record_point
from .files import atomic_write_json
from .metrics import parse_ts
from .risk import RiskGuard, RiskLimits, position_size, stop_price, take_profit_price


@dataclass
class PaperPosition:
    pair: str
    entry_ts: str
    entry_price: float
    amount: float
    stake: float
    entry_fee: float
    stop_price: float
    take_price: float
    tag: str | None = None
    feed_id: str = ""
    feed_label: str = ""


@dataclass
class PaperTrade:
    pair: str
    entry_ts: str
    exit_ts: str
    entry_price: float
    exit_price: float
    amount: float
    stake: float
    exit_reason: str
    fee_paid: float
    pnl_abs: float
    pnl_pct: float
    feed_id: str = ""
    feed_label: str = ""
    entry_feed_id: str = ""
    entry_feed_label: str = ""


@dataclass
class PaperState:
    cash: float
    position: PaperPosition | None = None
    trades: list[PaperTrade] = field(default_factory=list)
    last_ts: str | None = None
    last_price: float | None = None
    day_anchor: str | None = None
    day_start_equity: float | None = None
    week_anchor: str | None = None
    week_start_equity: float | None = None
    blocked_reason: str | None = None
    events: list[dict[str, Any]] = field(default_factory=list)
    last_exit_ts: dict[str, str] = field(default_factory=dict)
    last_exit_info: dict[str, dict[str, Any]] = field(default_factory=dict)


class PaperBroker:
    """Single-position paper broker with fees, slippage and risk stops."""

    def __init__(
        self,
        state_path: Path | str,
        limits: RiskLimits | None = None,
        start_balance: float = 10_000.0,
        fee_rate: float = 0.001,
        slippage_pct: float = 0.0005,
        min_hold_minutes: float = 0.0,
        cooldown_minutes: float = 0.0,
        min_edge_pct: float = 0.0,
        no_reenter_same_side: bool = False,
        timeframe_minutes: float = 60.0,
    ) -> None:
        self.state_path = Path(state_path)
        self.limits = limits or RiskLimits()
        self.limits.validate()
        self.fee_rate = fee_rate
        self.slippage_pct = slippage_pct
        self.min_hold_minutes = float(min_hold_minutes)
        self.cooldown_minutes = float(cooldown_minutes)
        self.min_edge_pct = float(min_edge_pct)
        self.no_reenter_same_side = bool(no_reenter_same_side)
        self.timeframe_minutes = float(timeframe_minutes)
        if self.state_path.exists():
            self.state = self._load()
        else:
            self.state = PaperState(cash=start_balance)

    def _load(self) -> PaperState:
        raw = json.loads(self.state_path.read_text(encoding="utf-8"))
        position = raw.get("position")
        if position is not None:
            position = PaperPosition(**position)
        trades = [PaperTrade(**t) for t in raw.get("trades", [])]
        return PaperState(
            cash=float(raw["cash"]),
            position=position,
            trades=trades,
            last_ts=raw.get("last_ts"),
            last_price=raw.get("last_price"),
            day_anchor=raw.get("day_anchor"),
            day_start_equity=raw.get("day_start_equity"),
            week_anchor=raw.get("week_anchor"),
            week_start_equity=raw.get("week_start_equity"),
            blocked_reason=raw.get("blocked_reason"),
            events=raw.get("events", []),
            last_exit_ts=dict(raw.get("last_exit_ts") or {}),
            last_exit_info=dict(raw.get("last_exit_info") or {}),
        )

    def save(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_json(self.state_path, asdict(self.state))
        # One measured point per saved cycle, for the dashboard chart. The
        # peak is the equity of the best closed-trade point, never estimated.
        record_point(self.equity, min_interval_seconds=0)

    @property
    def equity(self) -> float:
        pos = self.state.position
        if pos is None:
            return self.state.cash
        mark = self.state.last_price if self.state.last_price is not None else pos.entry_price
        return self.state.cash + pos.amount * mark

    def _buy_fill(self, price: float) -> float:
        return price * (1.0 + self.slippage_pct)

    def _sell_fill(self, price: float) -> float:
        return price * (1.0 - self.slippage_pct)

    def _guard(self, now: datetime) -> RiskGuard:
        guard = RiskGuard(
            self.limits,
            equity=self.equity,
            now=now,
            day_start_equity=self.state.day_start_equity,
            week_start_equity=self.state.week_start_equity,
            day_anchor=parse_ts(self.state.day_anchor) if self.state.day_anchor else None,
            week_anchor=parse_ts(self.state.week_anchor) if self.state.week_anchor else None,
        )
        guard.blocked_reason = self.state.blocked_reason
        return guard

    def _sync_guard(self, guard: RiskGuard) -> None:
        self.state.day_anchor = guard.day_anchor.isoformat()
        self.state.day_start_equity = guard.day_start_equity
        self.state.week_anchor = guard.week_anchor.isoformat()
        self.state.week_start_equity = guard.week_start_equity
        self.state.blocked_reason = guard.blocked_reason

    def _roundtrip_cost_pct(self) -> float:
        """Entry + exit fee and slippage, in percent of the entry price."""
        return (self.fee_rate + self.slippage_pct) * 2.0 * 100.0

    def _cooldown_ok(self, pair: str, now: datetime) -> bool:
        if self.cooldown_minutes <= 0:
            return True
        last = self.state.last_exit_ts.get(pair)
        if not last:
            return True
        gap = (now - parse_ts(last)).total_seconds() / 60.0
        return gap >= self.cooldown_minutes

    def entry_allowed(self, pair: str, now: datetime, tag: str | None = None) -> tuple[bool, str]:
        """Phase-2 entry gate: cooldown, same-signal re-entry ban, edge."""
        if not self._cooldown_ok(pair, now):
            return False, "cooldown same symbol"
        if self.no_reenter_same_side and tag:
            info = self.state.last_exit_info.get(pair) or {}
            if info.get("tag") == tag and (now - parse_ts(info["exit_ts"])).total_seconds() / 60.0 < self.timeframe_minutes * 24.0:
                return False, "same signal re-entry"
        if self.min_edge_pct > 0:
            # take-1 (expected move proxy) must beat the round trip cost.
            take_pct = self.limits.takeprofit_pct * 100.0
            if take_pct < self._roundtrip_cost_pct() + self.min_edge_pct:
                return False, "edge below round-trip cost"
        return True, "ok"

    def close(self, price: float, ts: datetime | str, reason: str) -> PaperTrade | None:
        pos = self.state.position
        if pos is None:
            return None
        ts = parse_ts(ts)
        fill = self._sell_fill(price)
        gross = pos.amount * fill
        exit_fee = gross * self.fee_rate
        proceeds = gross - exit_fee
        pnl = proceeds - pos.stake
        trade = PaperTrade(
            pair=pos.pair,
            entry_ts=pos.entry_ts,
            exit_ts=ts.isoformat(),
            entry_price=pos.entry_price,
            exit_price=fill,
            amount=pos.amount,
            stake=pos.stake,
            exit_reason=reason,
            fee_paid=pos.entry_fee + exit_fee,
            pnl_abs=pnl,
            pnl_pct=pnl / pos.stake if pos.stake else 0.0,
            feed_id=pos.feed_id,
            feed_label=pos.feed_label,
            entry_feed_id=pos.feed_id,
            entry_feed_label=pos.feed_label,
        )
        self.state.cash += proceeds
        self.state.trades.append(trade)
        self.state.last_exit_ts[pos.pair] = ts.isoformat()
        self.state.last_exit_info[pos.pair] = {
            "tag": pos.tag, "exit_ts": ts.isoformat(), "reason": reason,
        }
        self.state.position = None
        self.state.last_price = price
        self.state.last_ts = ts.isoformat()
        return trade

    def open(self, price: float, ts: datetime | str, pair: str,
             tag: str | None = None, feed_id: str = "", feed_label: str = "",
             stake_amount: float | None = None, stop_pct: float | None = None) -> PaperPosition | None:
        ts = parse_ts(ts)
        if self.state.position is not None:
            return None
        allowed, _why = self.entry_allowed(pair, ts, tag)
        if not allowed:
            return None
        guard = self._guard(ts)
        allowed, _reason = guard.can_open(ts, self.equity, open_trades=0)
        self._sync_guard(guard)
        if not allowed:
            return None
        if stake_amount is not None and stake_amount > 0:
            stake = min(float(stake_amount), self.state.cash)
        else:
            stake = min(position_size(self.equity, self.limits), self.state.cash)
        if stake <= 0:
            return None
        fill = self._buy_fill(price)
        entry_fee = stake * self.fee_rate
        amount = (stake - entry_fee) / fill
        pos = PaperPosition(
            pair=pair,
            entry_ts=ts.isoformat(),
            entry_price=fill,
            amount=amount,
            stake=stake,
            entry_fee=entry_fee,
            stop_price=(
                fill * (1.0 - float(stop_pct) / 100.0)
                if stop_pct is not None and 0 < float(stop_pct) < 100
                else stop_price(fill, self.limits)
            ),
            take_price=take_profit_price(fill, self.limits),
            tag=tag,
            feed_id=feed_id,
            feed_label=feed_label,
        )
        self.state.cash -= stake
        self.state.position = pos
        self.state.last_price = price
        self.state.last_ts = ts.isoformat()
        return pos

    def on_candle(self, candle: dict[str, Any], signal: str | None = None) -> list[str]:
        """Process one OHLC candle. Returns the events that happened.

        Order of checks: stop loss, then take profit, then a signal exit, then
        a signal entry. If stop and take are both inside one candle, the stop
        is assumed to fill first. This is the conservative choice.
        """
        ts = parse_ts(candle["date"])
        high = float(candle["high"])
        low = float(candle["low"])
        close = float(candle["close"])
        self.state.last_price = close
        events: list[str] = []
        pos = self.state.position
        if pos is not None:
            if low <= pos.stop_price:
                self.close(pos.stop_price, ts, "stop_loss")
                events.append("stop_loss")
            elif high >= pos.take_price:
                self.close(pos.take_price, ts, "take_profit")
                events.append("take_profit")
            elif signal == "exit":
                held = (ts - parse_ts(pos.entry_ts)).total_seconds() / 60.0
                if held >= self.min_hold_minutes:
                    self.close(close, ts, "signal_exit")
                    events.append("signal_exit")
                else:
                    events.append("exit_ignored_min_hold")
            guard = self._guard(ts)
            guard.observe(self.equity, ts)
            self._sync_guard(guard)
        if self.state.position is None and signal == "enter":
            # Entry fills at the NEXT candle open, never the signal close.
            nxt = candle.get("_next_open")
            fill_price = float(nxt) if nxt is not None else close
            if self.open(fill_price, ts, str(candle.get("pair", "UNKNOWN")),
                         tag=str(candle.get("tag") or "") or None,
                         feed_id=str(candle.get("feed_id") or ""),
                         feed_label=str(candle.get("feed_label") or "")) is not None:
                events.append("entry")
            else:
                events.append("entry_blocked")
        self.state.last_ts = ts.isoformat()
        if events:
            self.state.events.append({"ts": ts.isoformat(), "events": events})
        return events

    def to_dict(self) -> dict[str, Any]:
        return asdict(self.state)

    @classmethod
    def reset_state(cls, state_path: Path | str, start_balance: float = 10_000.0) -> None:
        path = Path(state_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_json(path, asdict(PaperState(cash=start_balance)))
