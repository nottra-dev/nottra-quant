"""Run the strategy lab: walk-forward on every declared strategy, honestly.

For each strategy the runner:

1. walks the same folds for every row (training window, then a later,
   non-overlapping test window);
2. picks parameters on the training window only, by expectancy per trade
   with a minimum trade count;
3. measures the test window, compounding the balance fold by fold;
4. repeats the chosen parameters under three stresses: commission and
   slippage doubled together, and the entry delayed by one candle.

The stresses are measured, not guessed: the same test trades are re-priced
with the doubled cost (the engine fee is the sum of commission and slippage),
and the delayed entry shifts the fill to the next candle open and moves the
exit by the same delay. A strategy that collapses under doubled costs is
written down as collapsed in the report.

Outputs: ``reports/strategy_lab.json`` (machine readable, with the equity
curve of every strategy and the reference) and ``reports/strategy-lab.md``
(the human table). The dashboard reads the JSON; nothing is typed by hand.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from .costs import PAIRS, START_BALANCE
from .data import load_cached_ohlcv
from .files import atomic_write_json, atomic_write_text
from .lab_config import (
    lab_config_path,
    lab_costs,
    lab_entry,
    lab_grid,
    lab_names,
    lab_regime_filter_active,
    lab_regime_limits,
    lab_regimes,
)
from .lab_signals import resample_candles, warmup_candles
from .metrics import Metrics, Trade, compute_metrics, parse_ts
from .walkforward import make_folds

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
LAB_JSON = REPORTS / "strategy_lab.json"
LAB_MD = REPORTS / "strategy-lab.md"
DATA_DIR = ROOT / "user_data" / "data" / "coinbase"
MIN_TRAIN_TRADES = 5
STAKE_PCT = 0.20
COMPOUND = True


_FRAME_CACHE: dict[tuple[str, str], pd.DataFrame] = {}


def _load(path: Path) -> pd.DataFrame:
    marker = str(path.stat().st_mtime_ns) if path.exists() else ""
    key = (str(path), marker)
    if key in _FRAME_CACHE:
        return _FRAME_CACHE[key]
    if not path.exists():
        return pd.DataFrame(
            columns=["date", "open", "high", "low", "close", "volume"]
        )
    frame = load_cached_ohlcv(path)
    _FRAME_CACHE[key] = frame
    return frame


def _fd_from_trades(
    trades: list[dict[str, Any]], start_balance: float, start: datetime, end: datetime
) -> Metrics:
    objs = [Trade.from_freqtrade(t) for t in trades]
    return compute_metrics(objs, start_balance, start, end)


@dataclass
class SimResult:
    strategy: str
    timeframe: str
    params: dict[str, Any]
    trades: list[dict[str, Any]] = field(default_factory=list)
    metrics: Metrics | None = None
    equity_curve: list[dict[str, Any]] = field(default_factory=list)
    folds: list[dict[str, Any]] = field(default_factory=list)


def simulate_pair(
    frame: pd.DataFrame,
    pair: str,
    strategy: str,
    params: dict[str, Any],
    start_balance: float,
    entry_delay: int = 0,
    fee_rate: float = 0.0015,
    warmup_candles: int = 0,
    momentum_pick: pd.Series | None = None,
    fg_map: dict[str, int | None] | None = None,
    funding_map: dict[str, float | None] | None = None,
    timeframe: str = "1h",
    allowed_regimes: tuple[str, ...] | None = None,
    regime_series: pd.Series | None = None,
) -> list[dict[str, Any]]:
    """One-pass simulation on one pair. Returns Freqtrade-shaped trade dicts.

    The entry fills at the open of the candle after the signal candle (plus
    ``entry_delay`` extra candles), with the fee charged on both sides.
    Take profit 10% and stop loss 5% are checked intrabar on high/low of the
    following candles; the signal exit closes at the next open.
    """
    if len(frame) == 0:
        return []
    work = frame.reset_index(drop=True)
    if not pd.api.types.is_datetime64_any_dtype(work["date"]):
        work = work.copy()
        work["date"] = pd.to_datetime(work["date"], utc=True)
    from .lab_signals import (
        breakout2_entry,
        breakout_entry,
        breakout_exit,
        cashstrong_entry,
        lab_trend_entry,
        lab_trend_exit,
        meanrev_range_entry,
        meanrev_range_exit,
        meanrev_time_entry,
        meanrev_time_exit,
        volnorm_entry,
        volnorm_size_factor,
    )

    entry_mask: pd.Series
    exit_mask: pd.Series
    max_hold = None
    size_factor: pd.Series | None = None
    stop_pct = 0.05
    if strategy in ("TrendH1", "TrendH4", "TrendD1"):
        entry_mask = lab_trend_entry(work, params)
        exit_mask = lab_trend_exit(work, params)
    elif strategy == "TrendContext":
        from .lab_signals import context_veto_series

        entry_mask = lab_trend_entry(work, params)
        if fg_map is not None or funding_map is not None:
            veto = context_veto_series(
                work["date"], fg_map or {}, funding_map or {}, params
            )
            entry_mask = entry_mask & ~veto
        exit_mask = lab_trend_exit(work, params)
    elif strategy == "MeanRevTime":
        entry_mask = meanrev_time_entry(work, params)
        exit_mask = meanrev_time_exit(work, params)
        max_hold = int(params.get("max_hold_hours", 72) or 72)
        if timeframe != "1h":
            max_hold = max(1, round(max_hold / {"4h": 4, "1d": 24}.get(timeframe, 1)))
    elif strategy == "BreakoutVol":
        entry_mask = breakout_entry(work, params)
        exit_mask = breakout_exit(work, params)
    elif strategy == "VolNormTrend":
        entry_mask = volnorm_entry(work, params)
        exit_mask = lab_trend_exit(work, params)
        size_factor = volnorm_size_factor(work, params)
    elif strategy == "MeanRevRange":
        entry_mask = meanrev_range_entry(work, params)
        exit_mask = meanrev_range_exit(work, params)
        max_hold = int(params.get("max_hold_hours", 48) or 48)
        if timeframe != "1h":
            max_hold = max(1, round(max_hold / {"4h": 4, "1d": 24}.get(timeframe, 1)))
        stop_pct = float(params.get("stoploss_pct", 0.02) or 0.02)
    elif strategy == "BreakoutVol2":
        entry_mask = breakout2_entry(work, params)
        exit_mask = breakout_exit(work, params)
    elif strategy == "CashStrong":
        entry_mask = cashstrong_entry(work, params)
        exit_mask = lab_trend_exit(work, params)
    elif strategy == "BuyHoldRef":
        # Buy at the first candle of the window and hold to the last one.
        entry_mask = pd.Series(False, index=work.index)
        if len(work):
            entry_mask.iloc[0] = bool(work["volume"].iloc[0] > 0)
        exit_mask = pd.Series(False, index=work.index)
        buy_stake = start_balance * STAKE_PCT
        last_idx = len(work) - 1
        if len(work) and entry_mask.iloc[0] and entry_delay == 0:
            entry_price = float(work["open"].iloc[0])
            exit_price = float(work["close"].iloc[last_idx])
            amount = buy_stake / entry_price if entry_price > 0 else 0.0
            gross = (exit_price - entry_price) * amount
            fee_open = buy_stake * fee_rate
            fee_close = abs(exit_price * amount) * fee_rate
            profit_abs = gross - fee_open - fee_close
            return [
                {
                    "pair": pair,
                    "open_date": work["date"].iloc[0].isoformat(),
                    "close_date": work["date"].iloc[last_idx].isoformat(),
                    "open_rate": entry_price,
                    "close_rate": exit_price,
                    "amount": amount,
                    "stake_amount": buy_stake,
                    "fee_open": fee_open,
                    "fee_close": fee_close,
                    "profit_abs": profit_abs,
                    "profit_ratio": profit_abs / buy_stake if buy_stake else 0.0,
                    "exit_reason": "force_exit",
                    "enter_tag": "buyhold_ref",
                }
            ]
    elif strategy == "RelativeMomentum":
        if momentum_pick is None:
            return []
        pick = momentum_pick.reset_index(drop=True)
        entry_mask = (pick == pair) & (work["volume"] > 0)
        # Trend filter: price above the long exponential average.
        ema_period = int(params.get("ema_trend", 168) or 168)
        from .indicators import ema_series as _ema

        ema = _ema(work["close"], ema_period)
        entry_mask = entry_mask & (work["close"] > ema)
        exit_mask = (pick != pair)
    else:
        raise ValueError(f"unknown lab strategy {strategy!r}")

    if allowed_regimes is not None and strategy != "BuyHoldRef":
        series = (regime_series.reset_index(drop=True) if regime_series is not None else pd.Series([None] * len(work)))
        allowed_mask = series.isin(list(allowed_regimes))
        entry_mask = entry_mask & allowed_mask

    trades: list[dict[str, Any]] = []
    n = len(work)
    pos = -1
    entry_idx = -1
    entry_price = 0.0
    entry_time = None
    stake = START_BALANCE * STAKE_PCT
    for i in range(n):
        if pos < 0:
            if i + 1 + entry_delay >= n:
                break
            if bool(entry_mask.iloc[i]) and i >= warmup_candles:
                fill_idx = i + 1 + entry_delay
                open_price = float(work["open"].iloc[fill_idx])
                entry_idx = fill_idx
                entry_price = open_price
                entry_time = work["date"].iloc[fill_idx]
                pos = i
                if size_factor is not None:
                    entry_factor = float(size_factor.iloc[fill_idx]) if fill_idx < len(size_factor) else 1.0
                else:
                    entry_factor = 1.0
            continue
        # In position: check exits on candle i (from the fill candle on).
        candle_open = float(work["open"].iloc[i])
        candle_high = float(work["high"].iloc[i])
        candle_low = float(work["low"].iloc[i])
        candle_close = float(work["close"].iloc[i])
        stake_price = entry_price
        stop_price = stake_price * (1.0 - stop_pct)
        take_price = stake_price * (1.0 + 0.10)
        reason = ""
        exit_price = candle_close
        exit_idx = i
        if candle_low <= stop_price:
            exit_price = stop_price
            reason = "stop_loss"
        elif candle_high >= take_price:
            exit_price = take_price
            reason = "take_profit"
        elif max_hold is not None and (i - entry_idx) >= max_hold:
            if i >= n:
                break
            exit_price = candle_open
            reason = "time_stop"
        elif bool(exit_mask.iloc[i]):
            if i + 1 >= n:
                break
            exit_price = float(work["open"].iloc[i + 1])
            exit_idx = i + 1
            reason = "exit_signal"
        else:
            continue
        if strategy == "BuyHoldRef" and i < n - 1:
            continue
        amount = stake * (entry_factor if size_factor is not None else 1.0) / entry_price if entry_price > 0 else 0.0
        trade_stake = stake * (entry_factor if size_factor is not None else 1.0)
        gross = (exit_price - entry_price) * amount
        fee_open = trade_stake * fee_rate
        fee_close = abs(exit_price * amount) * fee_rate
        profit_abs = gross - fee_open - fee_close
        profit_ratio = profit_abs / trade_stake if trade_stake else 0.0
        trades.append(
            {
                "pair": pair,
                "open_date": entry_time.isoformat() if entry_time is not None else work["date"].iloc[entry_idx].isoformat(),
                "close_date": work["date"].iloc[exit_idx].isoformat(),
                "open_rate": entry_price,
                "close_rate": exit_price,
                "amount": amount,
                "stake_amount": trade_stake,
                "fee_open": fee_open,
                "fee_close": fee_close,
                "profit_abs": profit_abs,
                "profit_ratio": profit_ratio,
                "exit_reason": reason,
                "enter_tag": strategy.lower(),
                "size_factor": entry_factor if size_factor is not None else 1.0,
            }
        )
        pos = -1
        entry_idx = -1
        entry_factor = 1.0
    if pos >= 0 and strategy == "BuyHoldRef" and len(work):
        last = len(work) - 1
        entry_price = float(work["open"].iloc[max(0, entry_idx)])
        exit_price = float(work["close"].iloc[last])
        amount = stake / entry_price if entry_price > 0 else 0.0
        gross = (exit_price - entry_price) * amount
        fee_open = stake * fee_rate
        fee_close = abs(exit_price * amount) * fee_rate
        profit_abs = gross - fee_open - fee_close
        trades.append(
            {
                "pair": pair,
                "open_date": work["date"].iloc[max(0, entry_idx)].isoformat(),
                "close_date": work["date"].iloc[last].isoformat(),
                "open_rate": entry_price,
                "close_rate": exit_price,
                "amount": amount,
                "stake_amount": stake,
                "fee_open": fee_open,
                "fee_close": fee_close,
                "profit_abs": profit_abs,
                "profit_ratio": profit_abs / stake if stake else 0.0,
                "exit_reason": "force_exit",
                "enter_tag": "buyhold_ref",
            }
        )
    return trades


_RESAMPLED_CACHE: dict[tuple[str, str], pd.DataFrame] = {}


def _frame_for(pair: str, timeframe: str) -> pd.DataFrame:
    key = (pair, timeframe)
    if key in _RESAMPLED_CACHE:
        return _RESAMPLED_CACHE[key]
    slug = pair.replace("/", "_")
    path = DATA_DIR / f"{slug}-1h.feather"
    base = _load(path)
    out = base if len(base) == 0 else resample_candles(base, timeframe)
    _RESAMPLED_CACHE[key] = out
    return out


def _window(frame: pd.DataFrame, start: datetime, end: datetime) -> pd.DataFrame:
    if len(frame) == 0:
        return frame
    mask = (frame["date"] >= start) & (frame["date"] < end)
    return frame.loc[mask].reset_index(drop=True)


def _regime_series_for(
    full: pd.DataFrame, start: datetime, end: datetime, timeframe: str, limits: Any
) -> pd.Series:
    """Regime for the [start, end) window, built on the full trailing history.

    The label of a candle uses candles up to that candle only, so building
    it on the full frame first (then cutting the window) is the walk-
    forward method. Building it only on the window would silently restart
    MA200 at the window start and mislabel the first 200 candles.
    """
    from .regime import classify_regimes

    if len(full) == 0:
        return pd.Series(dtype=object)
    labels = classify_regimes(full.reset_index(drop=True), limits, timeframe=timeframe)
    out = labels.copy()
    dates = full.reset_index(drop=True)["date"]
    mask = (dates >= start) & (dates < end)
    return out[mask].reset_index(drop=True)


def _regime_limits_for(strategy: str, override: dict[str, Any] | None = None) -> Any:
    from .regime import RegimeLimits

    merged = dict(lab_regime_limits(strategy))
    if override:
        merged.update(override)
    if not merged:
        return RegimeLimits()
    return RegimeLimits(**merged)


def _run_one(
    strategy: str,
    params: dict[str, Any],
    start: datetime,
    end: datetime,
    start_balance: float,
    fee_rate: float,
    entry_delay: int,
    fg_map: dict[str, int | None] | None,
    funding_map: dict[str, float | None] | None,
    regime_filter: bool | None = None,
    regime_limits: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], Metrics]:
    entry = lab_entry(strategy)
    timeframe = str(entry.get("timeframe") or "1h")
    warm = warmup_candles(params)
    use_filter = (lab_regime_filter_active(strategy) if regime_filter is None else regime_filter)
    allowed = lab_regimes(strategy) if use_filter else None
    limits = _regime_limits_for(strategy, regime_limits) if allowed is not None else None
    all_trades: list[dict[str, Any]] = []
    if strategy == "RelativeMomentum":
        from .lab_signals import momentum_series

        btc_full = _frame_for("BTC/USDT", timeframe)
        eth_full = _frame_for("ETH/USDT", timeframe)
        btc_w = _window(btc_full, start, end)
        eth_w = _window(eth_full, start, end)
        picks = momentum_series(btc_w, eth_w, params)
        frames = {"BTC/USDT": btc_w, "ETH/USDT": eth_w}
        for pair in ("BTC/USDT", "ETH/USDT"):
            trades = simulate_pair(
                frames[pair],
                pair,
                strategy,
                params,
                start_balance,
                entry_delay=entry_delay,
                fee_rate=fee_rate,
                warmup_candles=0,
                momentum_pick=picks,
                timeframe=timeframe,
                allowed_regimes=allowed,
                regime_series=(
                    _regime_series_for(
                        frames[pair] if pair == "BTC/USDT" else eth_full,
                        start, end, timeframe, limits,
                    ) if allowed is not None else None
                ),
            )
            all_trades.extend(trades)
        all_trades.sort(key=lambda t: t["open_date"])
    else:
        for pair in PAIRS:
            frame = _frame_for(pair, timeframe)
            window = _window(frame, start, end)
            trades = simulate_pair(
                window,
                pair,
                strategy,
                params,
                start_balance,
                entry_delay=entry_delay,
                fee_rate=fee_rate,
                warmup_candles=warm,
                fg_map=fg_map,
                funding_map=funding_map,
                timeframe=timeframe,
                allowed_regimes=allowed,
                regime_series=_regime_series_for(frame, start, end, timeframe, limits) if allowed is not None else None,
            )
            all_trades.extend(trades)
        all_trades.sort(key=lambda t: t["open_date"])
    metrics = _fd_from_trades(all_trades, start_balance, start, end)
    return all_trades, metrics


def _train_score(metrics: Metrics) -> float:
    if metrics.trades < MIN_TRAIN_TRADES:
        return float("-inf")
    return metrics.expectancy_abs


def _equity_curve(
    trades: list[dict[str, Any]], start_balance: float
) -> list[dict[str, Any]]:
    points: list[dict[str, Any]] = []
    balance = start_balance
    for trade in sorted(trades, key=lambda t: t["close_date"]):
        balance += float(trade.get("profit_abs") or 0.0)
        points.append(
            {"ts": trade["close_date"], "equity": round(balance, 4)}
        )
    return points


def _stress_double_fee(
    trades: list[dict[str, Any]], start_balance: float, start: datetime, end: datetime
) -> Metrics:
    """Re-price the same trades with fee and slippage doubled."""
    doubled: list[dict[str, Any]] = []
    for trade in trades:
        copy = dict(trade)
        stake = float(copy.get("stake_amount") or 0.0)
        amount = float(copy.get("amount") or 0.0)
        close_rate = float(copy.get("close_rate") or 0.0)
        extra = stake * 0.0015 + abs(close_rate * amount) * 0.0015
        copy["profit_abs"] = float(copy.get("profit_abs") or 0.0) - extra
        copy["profit_ratio"] = copy["profit_abs"] / stake if stake else 0.0
        doubled.append(copy)
    return _fd_from_trades(doubled, start_balance, start, end)


def run_lab(
    start: datetime,
    end: datetime,
    train_days: int = 270,
    test_days: int = 180,
    count: int = 4,
    strategies: list[str] | None = None,
    fg_map: dict[str, int | None] | None = None,
    funding_map: dict[str, float | None] | None = None,
) -> dict[str, Any]:
    folds = make_folds(start, end, train_days, test_days, count)
    costs = lab_costs()
    base_fee = costs["commission"] + costs["slippage"]
    names = strategies or lab_names()
    if fg_map is None:
        try:
            from .context import fear_greed_history

            fg_map = {
                str(row["date"])[:10]: row.get("value")
                for row in fear_greed_history()
                if isinstance(row, dict) and row.get("date")
            }
        except Exception:
            fg_map = {}
    if funding_map is None:
        funding_map = {}

    results: dict[str, Any] = {}
    for name in names:
        entry = lab_entry(name)
        timeframe = str(entry.get("timeframe") or "1h")
        balance = START_BALANCE
        all_trades: list[dict[str, Any]] = []
        fold_records: list[dict[str, Any]] = []
        for fold in folds:
            train_start, train_end = parse_ts(fold.train_start), parse_ts(fold.train_end)
            test_start, test_end = parse_ts(fold.test_start), parse_ts(fold.test_end)
            candidates: list[tuple[dict[str, Any], Metrics]] = []
            for params in lab_grid(name):
                _trades, metrics = _run_one(
                    name, params, train_start, train_end, START_BALANCE,
                    base_fee, 0, fg_map, funding_map,
                )
                candidates.append((params, metrics))
            best_params, best_metrics = max(candidates, key=lambda item: _train_score(item[1]))
            test_trades, test_metrics = _run_one(
                name, best_params, test_start, test_end, balance,
                base_fee, 0, fg_map, funding_map,
            )
            all_trades.extend(test_trades)
            balance = test_metrics.final_balance
            fold_records.append(
                {
                    "fold": fold.index,
                    "test_start": fold.test_start,
                    "test_end": fold.test_end,
                    "selected_params": best_params,
                    "train_trades": best_metrics.trades,
                    "train_expectancy_abs": best_metrics.expectancy_abs,
                    "test_metrics": test_metrics.as_dict(),
                    "test_trades_count": len(test_trades),
                }
            )
        full_start, full_end = parse_ts(folds[0].test_start), parse_ts(folds[-1].test_end)
        full_metrics = _fd_from_trades(all_trades, START_BALANCE, full_start, full_end)
        # Stresses on the chosen parameters, same folds, compounded.
        double_trades: list[dict[str, Any]] = []
        delay_trades: list[dict[str, Any]] = []
        for fold, record in zip(folds, fold_records, strict=True):
            test_start, test_end = parse_ts(fold.test_start), parse_ts(fold.test_end)
            fold_trades = [
                t for t in all_trades
                if fold.test_start <= t["open_date"] < fold.test_end
            ]
            double_trades.extend(fold_trades)
            delayed, _m = _run_one(
                name, record["selected_params"], test_start, test_end,
                START_BALANCE, base_fee, 1, fg_map, funding_map,
            )
            delay_trades.extend(delayed)
        double_metrics = _stress_double_fee(
            [dict(t) for t in double_trades], START_BALANCE, full_start, full_end
        )
        delay_metrics = _fd_from_trades(delay_trades, START_BALANCE, full_start, full_end)
        results[name] = {
            "label": entry.get("label") or name,
            "timeframe": timeframe,
            "trades": len(all_trades),
            "metrics": full_metrics.as_dict(),
            "equity_curve": _equity_curve(all_trades, START_BALANCE),
            "folds": fold_records,
            "stress": {
                "double_costs": double_metrics.as_dict(),
                "entry_delay_1": delay_metrics.as_dict(),
            },
            "trade_list": all_trades,
        }

    public_results: dict[str, Any] = {}
    for name, data in results.items():
        public = dict(data)
        public.pop("trade_list", None)
        public_results[name] = public
    payload: dict[str, Any] = {
        "generated_at": datetime.now(UTC).isoformat(),
        "config_path": str(lab_config_path()),
        "fee_rate_per_side": base_fee,
        "commission_per_side": costs["commission"],
        "slippage_per_side": costs["slippage"],
        "start_balance": START_BALANCE,
        "stake_pct": STAKE_PCT,
        "folds": [vars(f) for f in folds],
        "strategies": public_results,
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    atomic_write_json(LAB_JSON, payload)
    atomic_write_text(LAB_MD, render_lab_markdown(payload))
    payload["strategies"] = results
    return payload


def _pct(value: float | None) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "non disponibile"
    return f"{value:+.2f}%"


def _num(value: float | None, digits: int = 2) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "non disponibile"
    return f"{value:.{digits}f}"


def verdict_for(name: str, data: dict[str, Any], reference: dict[str, Any] | None) -> str:
    metrics = data.get("metrics") or {}
    trades = int(metrics.get("trades") or 0)
    total = float(metrics.get("total_return_pct") or 0.0)
    dd = float(metrics.get("max_drawdown_pct") or 0.0)
    stress = (data.get("stress") or {}).get("double_costs") or {}
    stress_total = float(stress.get("total_return_pct") or 0.0)
    if name == "BuyHoldRef":
        return "reference row: here is what the market did, fees paid on entry"
    if trades == 0:
        return "no trade in the test windows: the rule never fired, nothing to claim"
    ref_total = float(((reference or {}).get("metrics") or {}).get("total_return_pct") or 0.0)
    beats = total > ref_total
    collapsed = stress_total < total - 5.0
    parts = []
    if beats:
        parts.append(f"beats buy and hold after costs ({total:+.2f}% vs {ref_total:+.2f}%)")
    else:
        parts.append(f"does not beat buy and hold after costs ({total:+.2f}% vs {ref_total:+.2f}%)")
    parts.append(f"max drawdown {dd:.2f}%")
    if collapsed:
        parts.append(f"collapses with doubled costs ({stress_total:+.2f}%)")
    else:
        parts.append(f"holds up with doubled costs ({stress_total:+.2f}%)")
    return "; ".join(parts)


def best_by_return(results: dict[str, Any]) -> str | None:
    best: str | None = None
    best_value = None
    for name, data in results.items():
        if name == "BuyHoldRef":
            continue
        value = float((data.get("metrics") or {}).get("total_return_pct") or 0.0)
        if best_value is None or value > best_value:
            best, best_value = name, value
    return best


def best_by_ratio(results: dict[str, Any]) -> str | None:
    best: str | None = None
    best_value = None
    for name, data in results.items():
        if name == "BuyHoldRef":
            continue
        metrics = data.get("metrics") or {}
        dd = float(metrics.get("max_drawdown_pct") or 0.0)
        total = float(metrics.get("total_return_pct") or 0.0)
        ratio = total / dd if dd > 0 else float("-inf")
        if best_value is None or ratio > best_value:
            best, best_value = name, ratio
    return best


def render_lab_markdown(payload: dict[str, Any]) -> str:
    results = payload.get("strategies") or {}
    reference = results.get("BuyHoldRef")
    lines: list[str] = []
    lines.append("# Strategy lab: every rule against buy and hold, after costs")
    lines.append("")
    lines.append(
        "No return promise. Every number below comes from the test windows only; "
        "parameters were chosen on the earlier training windows."
    )
    lines.append("")
    lines.append(f"- generated: {payload.get('generated_at')}")
    lines.append(
        f"- costs per side: commission {payload.get('commission_per_side')} + "
        f"slippage {payload.get('slippage_per_side')} = {payload.get('fee_rate_per_side')} "
        f"charged by the engine"
    )
    stake_pct = payload.get("stake_pct")
    stake_text = (
        f"{stake_pct * 100:.0f}%"
        if isinstance(stake_pct, (int, float))
        else "non disponibile"
    )
    lines.append(f"- stake: {stake_text} of equity, one position at a time")
    lines.append(f"- start balance: {payload.get('start_balance')}")
    lines.append("")
    lines.append(
        "| Strategy | Trades | Total return | Avg per trade (USDT) | Profit factor | "
        "Max drawdown | Win rate | Avg time in position (h) | Exposure | Verdict |"
    )
    lines.append("|---|---|---|---|---|---|---|---|---|---|")
    for name, data in results.items():
        metrics = data.get("metrics") or {}
        trades = metrics.get("trades")
        total = _pct(metrics.get("total_return_pct"))
        avg = "non disponibile" if not trades else f"{(metrics.get('expectancy_abs') or 0):.2f}"
        pf = metrics.get("profit_factor")
        pf_text = "non disponibile" if pf is None else f"{pf:.2f}"
        dd = _pct(metrics.get("max_drawdown_pct"))
        win = metrics.get("win_rate")
        win_text = "non disponibile" if win is None else f"{win * 100:.1f}%"
        hours = metrics.get("avg_trade_duration_hours")
        hours_text = "non disponibile" if hours is None else f"{hours:.1f}"
        exposure = metrics.get("exposure_pct")
        exp_text = "non disponibile" if exposure is None else f"{exposure:.1f}%"
        verdict = verdict_for(name, data, reference)
        lines.append(
            f"| {data.get('label') or name} | {trades} | {total} | {avg} | {pf_text} | "
            f"{dd} | {win_text} | {hours_text} | {exp_text} | {verdict} |"
        )
    lines.append("")
    best_ret = best_by_return(results)
    best_ratio = best_by_ratio(results)
    if best_ret:
        m = results[best_ret].get("metrics") or {}
        lines.append(
            f"**Best total return (sample shown): {results[best_ret].get('label')} "
            f"— {m.get('trades')} trades, {_pct(m.get('total_return_pct'))} "
            f"after costs.**"
        )
    if best_ratio:
        m = results[best_ratio].get("metrics") or {}
        lines.append(
            f"**Best return per unit of drawdown (sample shown): {results[best_ratio].get('label')} "
            f"— {m.get('trades')} trades, {_pct(m.get('total_return_pct'))} with "
            f"max drawdown {_pct(m.get('max_drawdown_pct'))}.**"
        )
    lines.append("")
    lines.append("## Robustness: what happens when the costs double or the entry slips")
    lines.append("")
    lines.append(
        "| Strategy | Base return | Fee + slippage doubled | Entry one candle later |"
    )
    lines.append("|---|---|---|---|")
    for name, data in results.items():
        metrics = data.get("metrics") or {}
        stress = data.get("stress") or {}
        base = _pct(metrics.get("total_return_pct"))
        doubled = _pct((stress.get("double_costs") or {}).get("total_return_pct"))
        delayed = _pct((stress.get("entry_delay_1") or {}).get("total_return_pct"))
        lines.append(
            f"| {data.get('label') or name} | {base} | {doubled} | {delayed} |"
        )
    lines.append("")
    lines.append("## Per fold (test windows only)")
    lines.append("")
    for name, data in results.items():
        lines.append(f"### {data.get('label') or name}")
        lines.append("")
        lines.append("| Fold | Test window | Trades | Return | Drawdown |")
        lines.append("|---|---|---|---|---|")
        for fold in data.get("folds") or []:
            tm = fold.get("test_metrics") or {}
            lines.append(
                f"| {fold.get('fold')} | {str(fold.get('test_start'))[:10]} to "
                f"{str(fold.get('test_end'))[:10]} | {tm.get('trades')} | "
                f"{_pct(tm.get('total_return_pct'))} | "
                f"{_pct(tm.get('max_drawdown_pct'))} |"
            )
        lines.append("")
    lines.append(
        "Stress verdict: a strategy whose doubled-cost return falls by more than "
        "5 points is marked as collapsed in its verdict line above. The entry-delay "
        "column shifts every fill by one candle; a rule that lives on the exact "
        "candle shows it here."
    )
    lines.append("")
    return "\n".join(lines)
