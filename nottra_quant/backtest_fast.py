"""Fast, honest backtest engine (Blocco 60).

Rules:
- signal at bar i uses only candles[:i] (no look-ahead);
- execution happens at the open of bar i;
- costs (fee + slippage) are applied on both entry and exit;
- every metric comes from closed trades and the equity curve.
"""
from __future__ import annotations

import math
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

SLIPPAGE_LEVELS: dict[str, float] = {
    "low": 0.0,
    "medium": 0.0005,
    "high": 0.002,
}


@dataclass
class BacktestConfig:
    initial_capital: float = 10_000.0
    fee_rate: float = 0.001
    slippage_level: str = "medium"
    slippage_pct: float | None = None
    stop_loss_pct: float | None = None
    take_profit_pct: float | None = None
    periods_per_year: float = 252.0 * 24.0

    def slippage(self) -> float:
        if self.slippage_pct is not None:
            return float(self.slippage_pct)
        return SLIPPAGE_LEVELS.get(self.slippage_level, SLIPPAGE_LEVELS["medium"])


@dataclass
class BacktestTrade:
    index: int
    entry_price: float
    exit_price: float
    qty: float
    pnl: float
    pnl_pct: float
    exit_reason: str


@dataclass
class BacktestResult:
    equity_curve: list[float]
    trades: list[BacktestTrade]
    total_return_pct: float
    max_drawdown_pct: float
    num_trades: int
    win_rate: float
    avg_profit_per_trade: float
    profit_factor: float | None
    sharpe: float | None
    exposure_pct: float
    elapsed_ms: float


def _get(candle: Any, key: str) -> float:
    if isinstance(candle, dict):
        return float(candle[key])
    return float(getattr(candle, key))


def run_backtest(
    candles: Sequence[Any],
    strategy: Callable[[Sequence[Any]], int],
    config: BacktestConfig | None = None,
) -> BacktestResult:
    cfg = config or BacktestConfig()
    n = len(candles)
    equity = cfg.initial_capital
    cash = cfg.initial_capital
    qty = 0.0
    entry_price = 0.0
    trades: list[BacktestTrade] = []
    equity_curve: list[float] = []
    bars_in_market = 0
    returns: list[float] = []
    prev_equity = equity
    slip = cfg.slippage()
    fee = cfg.fee_rate
    stop_pct = cfg.stop_loss_pct
    tp_pct = cfg.take_profit_pct

    t0 = time.perf_counter()
    for i in range(n):
        # signal uses only candles[:i] (no look-ahead); at i=0 no history
        if i == 0:
            signal = 0
        else:
            try:
                signal = int(strategy(candles[:i]))
            except Exception:
                signal = 0
        o = _get(candles[i], "open")
        # check stop/target on open of this bar if in position
        if qty > 0:
            if stop_pct is not None and o <= entry_price * (1 - stop_pct):
                # sell at open (slippage against us)
                sell_price = o * (1 - slip)
                proceeds = qty * sell_price * (1 - fee)
                cash += proceeds
                pnl = proceeds - qty * entry_price
                trades.append(BacktestTrade(index=i, entry_price=entry_price,
                                           exit_price=sell_price, qty=qty,
                                           pnl=pnl, pnl_pct=(sell_price/entry_price-1)*100,
                                           exit_reason="stop"))
                qty = 0.0
            elif tp_pct is not None and o >= entry_price * (1 + tp_pct):
                sell_price = o * (1 - slip)
                proceeds = qty * sell_price * (1 - fee)
                cash += proceeds
                pnl = proceeds - qty * entry_price
                trades.append(BacktestTrade(index=i, entry_price=entry_price,
                                           exit_price=sell_price, qty=qty,
                                           pnl=pnl, pnl_pct=(sell_price/entry_price-1)*100,
                                           exit_reason="target"))
                qty = 0.0

        # entry/exit decision
        if qty == 0 and signal == 1:
            buy_price = o * (1 + slip)
            # invest all cash
            cost_per = buy_price * (1 + fee)
            if cost_per > 0:
                qty = cash / cost_per
                cash -= qty * buy_price * (1 + fee)
                entry_price = buy_price
        elif qty > 0 and signal == -1:
            sell_price = o * (1 - slip)
            proceeds = qty * sell_price * (1 - fee)
            cash += proceeds
            pnl = proceeds - (qty * entry_price)
            trades.append(BacktestTrade(index=i, entry_price=entry_price,
                                       exit_price=sell_price, qty=qty,
                                       pnl=pnl, pnl_pct=(sell_price/entry_price-1)*100,
                                       exit_reason="signal"))
            qty = 0.0

        # mark to market
        close = _get(candles[i], "close")
        mtm = cash + qty * close
        equity_curve.append(mtm)
        if qty > 0:
            bars_in_market += 1
        if prev_equity > 0:
            returns.append((mtm - prev_equity) / prev_equity)
        prev_equity = mtm

    # close open position at last close
    if qty > 0:
        last_close = _get(candles[-1], "close")
        sell_price = last_close * (1 - slip)
        proceeds = qty * sell_price * (1 - fee)
        cash += proceeds
        pnl = proceeds - (qty * entry_price)
        trades.append(BacktestTrade(index=n-1, entry_price=entry_price,
                                   exit_price=sell_price, qty=qty,
                                   pnl=pnl, pnl_pct=(sell_price/entry_price-1)*100,
                                   exit_reason="end"))
        qty = 0.0
        if equity_curve:
            equity_curve[-1] = cash

    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    final_equity = equity_curve[-1] if equity_curve else cfg.initial_capital
    total_return_pct = (final_equity / cfg.initial_capital - 1.0) * 100.0

    # max drawdown
    peak = cfg.initial_capital
    max_dd = 0.0
    for e in equity_curve:
        if e > peak:
            peak = e
        if peak > 0:
            dd = (peak - e) / peak * 100.0
            if dd > max_dd:
                max_dd = dd

    wins = sum(1 for t in trades if t.pnl > 0)
    num_trades = len(trades)
    win_rate = (wins / num_trades * 100.0) if num_trades else 0.0
    avg_profit = (sum(t.pnl for t in trades) / num_trades) if num_trades else 0.0
    gross_profit = sum(t.pnl for t in trades if t.pnl > 0)
    gross_loss = abs(sum(t.pnl for t in trades if t.pnl < 0))
    if gross_loss > 0:
        profit_factor = gross_profit / gross_loss
    else:
        profit_factor = None if gross_profit == 0 else float("inf")
    # sharpe
    if len(returns) > 1:
        mean_r = sum(returns) / len(returns)
        var = sum((r - mean_r) ** 2 for r in returns) / (len(returns) - 1)
        std = math.sqrt(var) if var > 0 else 0.0
        sharpe = (mean_r / std) * math.sqrt(cfg.periods_per_year) if std > 0 else None
    else:
        sharpe = None
    exposure_pct = (bars_in_market / n * 100.0) if n else 0.0

    return BacktestResult(
        equity_curve=equity_curve,
        trades=trades,
        total_return_pct=total_return_pct,
        max_drawdown_pct=max_dd,
        num_trades=num_trades,
        win_rate=win_rate,
        avg_profit_per_trade=avg_profit,
        profit_factor=profit_factor,
        sharpe=sharpe,
        exposure_pct=exposure_pct,
        elapsed_ms=elapsed_ms,
    )


def result_to_dict(r: BacktestResult) -> dict[str, Any]:
    return {
        "total_return_pct": r.total_return_pct,
        "max_drawdown_pct": r.max_drawdown_pct,
        "num_trades": r.num_trades,
        "win_rate": r.win_rate,
        "avg_profit_per_trade": r.avg_profit_per_trade,
        "profit_factor": r.profit_factor,
        "sharpe": r.sharpe,
        "exposure_pct": r.exposure_pct,
        "elapsed_ms": r.elapsed_ms,
        "trades": [
            {"index": t.index, "entry_price": t.entry_price,
             "exit_price": t.exit_price,
             "qty": t.qty, "pnl": t.pnl,
             "pnl_pct": t.pnl_pct, "exit_reason": t.exit_reason}
            for t in r.trades
        ],
    }
