"""Paper account 100.000$ virtuale, multi-posizione (Blocco 61)."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .backtest_fast import SLIPPAGE_LEVELS
from .files import atomic_write_json

STARTING_CAPITAL = 100_000.0


@dataclass
class Position:
    pair: str
    entry_ts: str
    entry_price: float
    amount: float
    stake: float
    stop_price: float | None = None
    take_price: float | None = None
    tag: str = ""


@dataclass
class ClosedTrade:
    pair: str
    entry_ts: str
    exit_ts: str
    entry_price: float
    exit_price: float
    amount: float
    stake: float
    pnl: float
    pnl_pct: float
    exit_reason: str


@dataclass
class PaperAccountState:
    cash: float = STARTING_CAPITAL
    positions: list[Position] = field(default_factory=list)
    trades: list[ClosedTrade] = field(default_factory=list)
    last_ts: str | None = None
    paused: bool = False
    stopped: bool = False
    daily_start_equity: float | None = None
    daily_anchor: str | None = None
    max_positions: int = 5
    risk_per_trade: float = 0.005
    fee_rate: float = 0.001
    slippage_level: str = "medium"


class PaperAccount:
    def __init__(self, state_path: Path | str):
        self.state_path = Path(state_path)
        self.state = self._load()

    def _load(self) -> PaperAccountState:
        if self.state_path.exists():
            try:
                data = json.loads(self.state_path.read_text(encoding="utf-8"))
            except Exception:
                data = {}
            st = PaperAccountState()
            st.cash = float(data.get("cash", STARTING_CAPITAL))
            st.positions = [Position(**p) for p in (data.get("positions") or [])]
            st.trades = [ClosedTrade(**t) for t in (data.get("trades") or [])]
            st.last_ts = data.get("last_ts")
            st.paused = bool(data.get("paused", False))
            st.stopped = bool(data.get("stopped", False))
            st.daily_start_equity = data.get("daily_start_equity")
            st.daily_anchor = data.get("daily_anchor")
            st.max_positions = int(data.get("max_positions", 5))
            st.risk_per_trade = float(data.get("risk_per_trade", 0.005))
            st.fee_rate = float(data.get("fee_rate", 0.001))
            st.slippage_level = str(data.get("slippage_level", "medium"))
            return st
        return PaperAccountState()

    def save(self) -> None:
        data = asdict(self.state)
        atomic_write_json(self.state_path, data)

    def equity(self, prices: dict[str, float] | None = None) -> float:
        prices = prices or {}
        total = self.state.cash
        for p in self.state.positions:
            px = prices.get(p.pair, p.entry_price)
            total += p.amount * px
        return total

    def _slippage(self) -> float:
        return SLIPPAGE_LEVELS.get(self.state.slippage_level, SLIPPAGE_LEVELS["medium"])

    def open_position(self, pair: str, price: float, ts: str,
                      stop_price: float | None = None,
                      take_price: float | None = None, tag: str = "") -> bool:
        if self.state.paused or self.state.stopped:
            return False
        if len(self.state.positions) >= self.state.max_positions:
            return False
        # risk per trade
        equity = self.equity({pair: price})
        risk_amount = equity * self.state.risk_per_trade
        slip = self._slippage()
        buy_price = price * (1 + slip)
        stop = stop_price if stop_price is not None else price * 0.98
        risk_per_unit = max(buy_price - stop, 1e-9)
        amount = risk_amount / risk_per_unit
        stake = amount * buy_price
        fee = stake * self.state.fee_rate
        if stake + fee > self.state.cash:
            # scale down
            amount = (self.state.cash * 0.99) / (buy_price * (1 + self.state.fee_rate))
            stake = amount * buy_price
            fee = stake * self.state.fee_rate
        if amount <= 0:
            return False
        self.state.cash -= stake + fee
        self.state.positions.append(Position(
            pair=pair, entry_ts=ts, entry_price=buy_price, amount=amount,
            stake=stake, stop_price=stop, take_price=take_price, tag=tag))
        self.state.last_ts = ts
        self.save()
        return True

    def close_position(self, pair: str, price: float, ts: str, reason: str = "signal") -> ClosedTrade | None:
        pos = None
        for p in self.state.positions:
            if p.pair == pair:
                pos = p
                break
        if pos is None:
            return None
        slip = self._slippage()
        sell_price = price * (1 - slip)
        proceeds = pos.amount * sell_price * (1 - self.state.fee_rate)
        pnl = proceeds - (pos.amount * pos.entry_price + pos.amount * pos.entry_price * self.state.fee_rate)
        # simpler: pnl = proceeds - stake - entry_fee
        entry_cost = pos.stake + pos.stake * self.state.fee_rate
        pnl = proceeds - entry_cost
        trade = ClosedTrade(
            pair=pair, entry_ts=pos.entry_ts, exit_ts=ts,
            entry_price=pos.entry_price, exit_price=sell_price,
            amount=pos.amount, stake=pos.stake, pnl=pnl,
            pnl_pct=(sell_price / pos.entry_price - 1) * 100,
            exit_reason=reason)
        self.state.positions = [p for p in self.state.positions if p is not pos]
        self.state.cash += proceeds
        self.state.trades.append(trade)
        self.state.last_ts = ts
        self.save()
        return trade

    def check_stops(self, prices: dict[str, float], ts: str) -> list[ClosedTrade]:
        closed = []
        for pos in list(self.state.positions):
            px = prices.get(pos.pair)
            if px is None:
                continue
            if pos.stop_price is not None and px <= pos.stop_price:
                t = self.close_position(pos.pair, px, ts, "stop")
                if t:
                    closed.append(t)
            elif pos.take_price is not None and px >= pos.take_price:
                t = self.close_position(pos.pair, px, ts, "target")
                if t:
                    closed.append(t)
        return closed

    def pause(self) -> None:
        self.state.paused = True
        self.save()

    def resume(self) -> None:
        self.state.paused = False
        self.save()

    def stop(self) -> None:
        self.state.stopped = True
        self.save()

    def restart(self) -> None:
        self.state.stopped = False
        self.state.paused = False
        self.save()

    def to_dict(self, prices: dict[str, float] | None = None) -> dict[str, Any]:
        prices = prices or {}
        return {
            "cash": self.state.cash,
            "equity": self.equity(prices),
            "positions": [asdict(p) for p in self.state.positions],
            "trades": [asdict(t) for t in self.state.trades],
            "last_ts": self.state.last_ts,
            "paused": self.state.paused,
            "stopped": self.state.stopped,
            "max_positions": self.state.max_positions,
            "risk_per_trade": self.state.risk_per_trade,
        }

    def save_public(self, path: Path | str, prices: dict[str, float] | None = None) -> None:
        atomic_write_json(Path(path), {
            "version": "paper_account/v1",
            "generated_at": datetime.now(UTC).isoformat(),
            "paper_only": True,
            "account": self.to_dict(prices),
        })
