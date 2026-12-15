"""Block 50: longer real data, four switchable exits and 70/30 out-of-sample test.

All numbers come from real Coinbase Exchange 1h candles for the five crypto
markets already followed by the project (BTC/USD, ETH/USD, SOL/USD, BNB/USD,
XRP/USD). Parameters are chosen only on the first 70% of the candles; the
last 30% is used only for measurement. If a number is missing, the report
says "non misurato" and never fills it.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from . import antiloss, block49_measure
from .files import atomic_write_json, atomic_write_text

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = antiloss.DATA_DIR
REPORT_JSON = ROOT / "reports" / "block50.json"
REPORT_MD = ROOT / "reports" / "block50.md"

MARKET_ORDER = ("BTC/USD", "ETH/USD", "SOL/USD", "BNB/USD", "XRP/USD")
CANDLE_URL = "https://api.exchange.coinbase.com/products/{product}/candles?granularity=3600"
TRAIN_FRACTION = 0.70
WARMUP_BARS = 200
INITIAL_BALANCE = 1000.0
MIN_IS_OPERATIONS = 20
LARGE_DIFF_PCT = 5.0
LEGACY_MAX_HOLD = 20
LEGACY_STAKE_PCT = 20.0
LEGACY_STOP_PCT = 5.0
GRID_TRAILING = (None, 1.5, 2.0)
GRID_PARTIAL = (None, 1.0, 1.5)
GRID_TIME = (None, 20, 40)
GRID_BREAKEVEN = (False, True)
EXIT_FIELDS = (
    "exit_trailing_enabled",
    "trailing_atr_mult",
    "exit_partial_enabled",
    "partial_tp_r",
    "partial_tp_pct",
    "exit_time_enabled",
    "max_hold_bars",
    "exit_breakeven_enabled",
    "breakeven_at_r",
)


def _fmt(value: float | None, digits: int = 4) -> str:
    if value is None:
        return "non misurato"
    return f"{value:.{digits}f}".replace(".", ",")


def _pct(value: float | None, digits: int = 4, signed: bool = False) -> str:
    if value is None:
        return "non misurato"
    sign = "+" if signed and float(value) > 0 else ""
    return f"{sign}{float(value):.{digits}f}%".replace(".", ",")


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def file_for(symbol: str) -> str:
    return symbol.replace("/", "_") + "-1h.feather"


def product_for(symbol: str) -> str:
    return symbol.replace("/", "-")


def load_market_frames(
    data_dir: str | Path | None = None,
) -> tuple[dict[str, pd.DataFrame], dict[str, Any]]:
    """Read the five real Coinbase 1h candle files and check aligned dates."""
    base = Path(data_dir) if data_dir is not None else DATA_DIR
    frames: dict[str, pd.DataFrame] = {}
    sources: dict[str, Any] = {}
    for symbol in MARKET_ORDER:
        path = base / file_for(symbol)
        if not path.exists():
            raise FileNotFoundError(f"non misurato: candele {path.name} assenti in {base}")
        frame = pd.read_feather(path)
        needed = {"date", "open", "high", "low", "close", "volume"}
        if not needed.issubset(set(frame.columns)) or len(frame) < WARMUP_BARS + 120:
            raise ValueError(
                f"non misurato: candele {path.name} non valide "
                f"(servono almeno {WARMUP_BARS + 120} righe e colonne OHLCV)"
            )
        frame = frame.sort_values("date").reset_index(drop=True)
        frames[symbol] = frame
        sources[symbol] = {
            "symbol": symbol,
            "product": product_for(symbol),
            "file": str(path),
            "rows": int(len(frame)),
            "first": str(frame["date"].iloc[0]),
            "last": str(frame["date"].iloc[-1]),
            "url": CANDLE_URL.format(product=product_for(symbol)),
        }
    ref_dates = frames[MARKET_ORDER[0]]["date"]
    for symbol in MARKET_ORDER[1:]:
        other = frames[symbol]["date"]
        if len(other) != len(ref_dates) or not other.reset_index(drop=True).equals(
            ref_dates.reset_index(drop=True)
        ):
            raise ValueError(f"non misurato: date di {symbol} non allineate agli altri mercati")
    return frames, sources


def prepare_markets(frames: dict[str, pd.DataFrame]) -> dict[str, dict[str, Any]]:
    """Compute causal indicators once and store plain lists for a fast replay."""
    prepared: dict[str, dict[str, Any]] = {}
    for symbol, frame in frames.items():
        data = block49_measure.prepare_frame(frame)
        dates = [value.to_pydatetime() if hasattr(value, "to_pydatetime") else value
                 for value in data["date"].tolist()]
        prepared[symbol] = {
            "dates": dates,
            "open": [float(value) for value in data["open"].tolist()],
            "high": [float(value) for value in data["high"].tolist()],
            "low": [float(value) for value in data["low"].tolist()],
            "close": [float(value) for value in data["close"].tolist()],
            "atr": [float(value) for value in data["atr_pct"].tolist()],
            "adx": [float(value) for value in data["adx"].tolist()],
            "range": [float(value) for value in data["range_pct"].tolist()],
            "signal": [bool(value) for value in data["entry_signal"].fillna(False).tolist()],
        }
    return prepared


def split_points(n_rows: int) -> dict[str, Any]:
    split_idx = int(n_rows * TRAIN_FRACTION)
    return {
        "n_rows": n_rows,
        "split_idx": split_idx,
        "train_rows": split_idx,
        "test_rows": n_rows - split_idx,
        "train_start_index": WARMUP_BARS,
        "train_end_index": split_idx - 1,
        "test_start_index": split_idx + 1,
        "test_end_index": n_rows - 1,
        "train_fraction": TRAIN_FRACTION,
        "test_fraction": round(1.0 - TRAIN_FRACTION, 4),
        "warmup_bars": WARMUP_BARS,
    }


def _config_label(changes: dict[str, Any]) -> str:
    if changes["exit_trailing_enabled"]:
        trail = f"stop mobile {_fmt(changes['trailing_atr_mult'], 1)} x ATR"
    else:
        trail = "stop mobile spento"
    if changes["exit_partial_enabled"]:
        partial = (
            f"prendita {_fmt(changes['partial_tp_pct'], 0)}% a "
            f"{_fmt(changes['partial_tp_r'], 1)}R"
        )
    else:
        partial = "prendita spenta"
    if changes["exit_time_enabled"]:
        hold = f"tempo massimo {changes['max_hold_bars']} candele"
    else:
        hold = "tempo massimo spento"
    if changes["exit_breakeven_enabled"]:
        breakeven = f"stop a pari a {_fmt(changes['breakeven_at_r'], 1)}R"
    else:
        breakeven = "stop a pari spento"
    return f"{trail}; {partial}; {hold}; {breakeven}"


def grid_configs() -> list[dict[str, Any]]:
    """Full declared grid: 3 x 3 x 3 x 2 = 54 exit combinations."""
    out: list[dict[str, Any]] = []
    for trailing in GRID_TRAILING:
        for partial in GRID_PARTIAL:
            for hold in GRID_TIME:
                for breakeven in GRID_BREAKEVEN:
                    changes: dict[str, Any] = {
                        "exit_trailing_enabled": trailing is not None,
                        "trailing_atr_mult": 1.5 if trailing is None else float(trailing),
                        "exit_partial_enabled": partial is not None,
                        "partial_tp_r": 1.0 if partial is None else float(partial),
                        "partial_tp_pct": 50.0,
                        "exit_time_enabled": hold is not None,
                        "max_hold_bars": 20 if hold is None else int(hold),
                        "exit_breakeven_enabled": bool(breakeven),
                        "breakeven_at_r": 1.0,
                    }
                    label = _config_label(changes)
                    out.append({
                        "label": label,
                        "key": f"t{trailing}_p{partial}_h{hold}_b{int(breakeven)}",
                        "config": changes,
                    })
    return out


def make_cfg(changes: dict[str, Any]) -> antiloss.AntiLossConfig:
    cfg = antiloss.AntiLossConfig(
        commission_roundtrip_pct=0.20,
        default_horizon="1h",
        **{field: changes[field] for field in EXIT_FIELDS},
    )
    cfg.validate()
    return cfg


def _empty_metrics(start_balance: float) -> dict[str, Any]:
    return {
        "operations": 0,
        "wins": 0,
        "losses": 0,
        "win_rate_pct": None,
        "win_rate_text": "non misurato (0 operazioni)",
        "avg_win_pct": None,
        "avg_loss_pct": None,
        "avg_win_usd": None,
        "avg_loss_usd": None,
        "avg_trade_usd": None,
        "profit_factor": None,
        "profit_factor_text": "non misurato",
        "max_drawdown_pct": None,
        "return_pct": None,
        "final_equity": None,
        "start_balance": start_balance,
        "measured": False,
        "worst_losing_streak": None,
        "exit_counts": {},
    }


def summarize(
    trades: list[dict[str, Any]],
    final_equity: float,
    max_drawdown_pct: float,
    start_balance: float = INITIAL_BALANCE,
) -> dict[str, Any]:
    """All requested per-market numbers from real executed trades."""
    if not trades:
        return _empty_metrics(start_balance)
    wins = [trade for trade in trades if float(trade["pnl"]) > 0]
    losses = [trade for trade in trades if float(trade["pnl"]) < 0]
    total_pnl = sum(float(trade["pnl"]) for trade in trades)
    gross_profit = sum(float(trade["pnl"]) for trade in wins)
    gross_loss = sum(float(trade["pnl"]) for trade in losses)
    avg_win_pct = _mean([float(trade["net_pct"]) for trade in wins])
    avg_loss_pct = _mean([float(trade["net_pct"]) for trade in losses])
    avg_win_usd = _mean([float(trade["pnl"]) for trade in wins])
    avg_loss_usd = _mean([float(trade["pnl"]) for trade in losses])
    profit_factor = gross_profit / abs(gross_loss) if gross_loss < 0 else None
    streak = 0
    worst_streak = 0
    for trade in trades:
        if float(trade["pnl"]) <= 0:
            streak += 1
            worst_streak = max(worst_streak, streak)
        else:
            streak = 0
    exit_counts: dict[str, int] = {}
    for trade in trades:
        for item in trade.get("slices") or []:
            outcome = str(item.get("outcome") or "unknown")
            exit_counts[outcome] = exit_counts.get(outcome, 0) + 1
    operations = len(trades)
    wins_n = len(wins)
    return {
        "operations": operations,
        "wins": wins_n,
        "losses": len(losses),
        "win_rate_pct": round(wins_n / operations * 100.0, 2),
        "win_rate_text": f"{wins_n / operations * 100.0:.2f}%".replace(".", ","),
        "avg_win_pct": round(avg_win_pct, 4) if avg_win_pct is not None else None,
        "avg_loss_pct": round(avg_loss_pct, 4) if avg_loss_pct is not None else None,
        "avg_win_usd": round(avg_win_usd, 4) if avg_win_usd is not None else None,
        "avg_loss_usd": round(avg_loss_usd, 4) if avg_loss_usd is not None else None,
        "avg_trade_usd": round(total_pnl / operations, 4),
        "profit_factor": round(profit_factor, 4) if profit_factor is not None else None,
        "profit_factor_text": (
            f"{profit_factor:.4f}".replace(".", ",") if profit_factor is not None
            else "non misurato"
        ),
        "max_drawdown_pct": round(max_drawdown_pct, 4),
        "return_pct": round((final_equity - start_balance) / start_balance * 100.0, 4),
        "final_equity": round(final_equity, 4),
        "start_balance": start_balance,
        "measured": True,
        "worst_losing_streak": worst_streak,
        "exit_counts": dict(sorted(exit_counts.items())),
    }


def simulate_markets(
    prepared: dict[str, dict[str, Any]],
    symbols: tuple[str, ...] | list[str],
    cfg: antiloss.AntiLossConfig,
    start_index: int,
    end_index: int,
    *,
    legacy_before: bool = False,
    ignore_rules: bool = False,
    collect_candidates: bool = False,
    start_balance: float = INITIAL_BALANCE,
) -> dict[str, Any]:
    """Replay real candles market by market on one shared account of 1000 USD.

    At the same hour exits run first, then entries, in MARKET_ORDER order.
    A market can hold one position at a time. Entry rules come from the six
    anti-loss rules; exits are the four switchable Block 50 exits.
    """
    symbols = list(symbols)
    if end_index <= start_index:
        return {
            "metrics": _empty_metrics(start_balance),
            "trades": [],
            "candidates": [],
            "signals_evaluated": 0,
            "blocked_by_rule": {},
            "failed_by_rule": {},
        }
    cost_pct = antiloss.total_cost_breakdown(cfg)["total_cost_pct"]
    equity = float(start_balance)
    peak = float(start_balance)
    max_drawdown = 0.0
    state = antiloss.AntiLossState(peak_equity=start_balance, last_equity=start_balance)
    positions: dict[str, dict[str, Any] | None] = dict.fromkeys(symbols)
    trades: list[dict[str, Any]] = []
    candidates: list[dict[str, Any]] = []
    blocked: dict[str, int] = {}
    failed: dict[str, int] = {}
    evaluated = 0

    def realize(pos: dict[str, Any], price: float, fraction: float, outcome: str) -> None:
        nonlocal equity, peak, max_drawdown
        if fraction <= 0:
            return
        gross = (price - pos["entry"]) / pos["entry"] * 100.0
        net = gross - cost_pct
        part_stake = pos["stake"] * fraction
        pnl = part_stake * net / 100.0
        pos["remaining"] = max(0.0, pos["remaining"] - fraction)
        pos["realized_pnl"] += pnl
        pos["realized_net_weighted"] += net * fraction
        pos["realized_gross_weighted"] += gross * fraction
        pos["last_exit_price"] = price
        pos["slices"].append({
            "price": round(price, 8),
            "fraction": round(fraction, 6),
            "outcome": outcome,
            "net_pct": round(net, 6),
        })
        equity += pnl
        peak = max(peak, equity)
        if peak > 0:
            max_drawdown = max(max_drawdown, (peak - equity) / peak * 100.0)
        state.last_equity = equity
        state.peak_equity = peak

    def make_position(
        symbol: str,
        entry: float,
        stop_pct: float,
        stake: float,
        index: int,
        candidate: dict[str, Any] | None,
    ) -> dict[str, Any]:
        stop_price = entry * (1.0 - stop_pct / 100.0)
        pos: dict[str, Any] = {
            "market": symbol,
            "entry": entry,
            "stop_pct": stop_pct,
            "stake": stake,
            "stop": stop_price,
            "initial_stop": stop_price,
            "target": entry * (1.0 + 2.0 * stop_pct / 100.0),
            "partial_price": entry * (1.0 + cfg.partial_tp_r * stop_pct / 100.0),
            "breakeven_price": entry * (1.0 + cfg.breakeven_at_r * stop_pct / 100.0),
            "bar": index,
            "entry_ts": str(prepared[symbol]["dates"][index]),
            "remaining": 1.0,
            "realized_pnl": 0.0,
            "realized_net_weighted": 0.0,
            "realized_gross_weighted": 0.0,
            "partial_done": False,
            "breakeven_armed": False,
            "highest_close": entry,
            "last_exit_price": entry,
            "slices": [],
            "candidate": candidate,
        }
        return pos

    def finalize(symbol: str, pos: dict[str, Any], index: int, outcome: str) -> None:
        market = prepared[symbol]
        trade = {
            "market": symbol,
            "entry_ts": pos["entry_ts"],
            "exit_ts": str(market["dates"][index]),
            "entry": round(pos["entry"], 8),
            "exit": round(float(pos["last_exit_price"]), 8),
            "stake": round(pos["stake"], 4),
            "stop_pct": round(pos["stop_pct"], 4),
            "gross_pct": round(pos["realized_gross_weighted"], 6),
            "net_pct": round(pos["realized_net_weighted"], 6),
            "pnl": round(pos["realized_pnl"], 6),
            "outcome": outcome,
            "partial": bool(pos["partial_done"]),
            "slices": pos["slices"],
        }
        trades.append(trade)
        if pos["candidate"] is not None:
            candidate = pos["candidate"]
            candidate["return_pct"] = round(pos["realized_net_weighted"], 6)
            candidates.append(candidate)
        antiloss.record_trade_result(
            state, pos["realized_pnl"], market["dates"][index], cfg
        )

    for i in range(start_index, end_index + 1):
        open_at_start = {symbol: positions[symbol] is not None for symbol in symbols}
        # 1) exits on the current candle for positions opened on an earlier bar
        for symbol in symbols:
            pos = positions[symbol]
            if pos is None or pos["bar"] >= i:
                continue
            market = prepared[symbol]
            high = market["high"][i]
            low = market["low"][i]
            close = market["close"][i]
            closed = False
            final_outcome = ""
            if low <= pos["stop"]:
                if abs(pos["stop"] - pos["initial_stop"]) <= 1e-9:
                    final_outcome = "stop"
                elif abs(pos["stop"] - pos["entry"]) <= max(1e-9, pos["entry"] * 1e-9):
                    final_outcome = "stop_pari"
                else:
                    final_outcome = "stop_mobile"
                realize(pos, pos["stop"], pos["remaining"], final_outcome)
                closed = True
            elif legacy_before:
                if high >= pos["target"]:
                    realize(pos, pos["target"], pos["remaining"], "target")
                    final_outcome = "target"
                    closed = True
                elif i - pos["bar"] >= LEGACY_MAX_HOLD:
                    realize(pos, close, pos["remaining"], "time")
                    final_outcome = "time"
                    closed = True
            else:
                if (
                    cfg.exit_partial_enabled
                    and not pos["partial_done"]
                    and high >= pos["partial_price"]
                ):
                    fraction = min(cfg.partial_tp_pct / 100.0, pos["remaining"])
                    realize(pos, pos["partial_price"], fraction, "partial")
                    pos["partial_done"] = True
                    if pos["remaining"] <= 1e-9:
                        closed = True
                        final_outcome = "partial"
                if not closed:
                    if high >= pos["target"]:
                        realize(pos, pos["target"], pos["remaining"], "target")
                        final_outcome = "target"
                        closed = True
                    else:
                        if (
                            cfg.exit_breakeven_enabled
                            and not pos["breakeven_armed"]
                            and high >= pos["breakeven_price"]
                        ):
                            pos["breakeven_armed"] = True
                            if pos["entry"] > pos["stop"]:
                                pos["stop"] = pos["entry"]
                        if cfg.exit_trailing_enabled:
                            if close > pos["highest_close"]:
                                pos["highest_close"] = close
                            atr_now = market["atr"][i]
                            if _finite(atr_now):
                                candidate_stop = pos["highest_close"] * (
                                    1.0 - cfg.trailing_atr_mult * float(atr_now) / 100.0
                                )
                                if candidate_stop > pos["stop"]:
                                    pos["stop"] = candidate_stop
                        if (
                            cfg.exit_time_enabled
                            and i - pos["bar"] >= cfg.max_hold_bars
                        ):
                            realize(pos, close, pos["remaining"], "time")
                            final_outcome = "time"
                            closed = True
            if closed:
                finalize(symbol, pos, i, final_outcome)
                positions[symbol] = None

        # 2) entries at this candle's open, only for markets without a position
        if i >= end_index:
            continue
        for symbol in symbols:
            if open_at_start[symbol] or positions[symbol] is not None:
                continue
            market = prepared[symbol]
            prev = i - 1
            if prev < 0 or not market["signal"][prev]:
                continue
            atr_prev = market["atr"][prev]
            adx_prev = market["adx"][prev]
            range_prev = market["range"][prev]
            if not (_finite(atr_prev) and _finite(adx_prev) and _finite(range_prev)):
                continue
            entry = market["open"][i]
            if not _finite(entry) or entry <= 0:
                continue
            if legacy_before:
                positions[symbol] = make_position(
                    symbol,
                    entry,
                    LEGACY_STOP_PCT,
                    equity * LEGACY_STAKE_PCT / 100.0,
                    i,
                    None,
                )
                continue
            candidate: dict[str, Any] | None = None
            if collect_candidates:
                candidate = {
                    "market": symbol,
                    "entry": entry,
                    "atr_pct": round(float(atr_prev), 6),
                    "adx": round(float(adx_prev), 4),
                    "range_pct": round(float(range_prev), 6),
                    "return_pct": 0.0,
                }
            if ignore_rules:
                plan = antiloss.position_plan(
                    equity=equity, entry=entry, atr_pct=float(atr_prev), cfg=cfg
                )
                positions[symbol] = make_position(
                    symbol, entry, float(plan["stop_pct"]), float(plan["stake"]), i, candidate
                )
                continue
            evaluated += 1
            result = antiloss.evaluate_entry(
                equity=equity,
                entry=entry,
                atr_pct=float(atr_prev),
                adx=float(adx_prev),
                range_pct=float(range_prev),
                now=market["dates"][i],
                state=state,
                cfg=cfg,
                expected_move_pct=float(atr_prev),
                source=f"{symbol} 1h",
            )
            for check in result["checks"]:
                if not check["ok"]:
                    rule = str(check["rule"])
                    failed[rule] = int(failed.get(rule, 0)) + 1
            if result["allowed"]:
                plan = result["sizing"]
                positions[symbol] = make_position(
                    symbol,
                    entry,
                    float(plan["stop_pct"]),
                    float(plan["stake"]),
                    i,
                    candidate,
                )
            else:
                key = str(result["blocked_by"])
                blocked[key] = int(blocked.get(key, 0)) + 1

    # force close positions still open at the segment end at the last close
    for symbol in symbols:
        pos = positions[symbol]
        if pos is None:
            continue
        market = prepared[symbol]
        if pos["bar"] < end_index:
            realize(pos, market["close"][end_index], pos["remaining"], "end_of_segment")
            finalize(symbol, pos, end_index, "end_of_segment")
        positions[symbol] = None

    metrics = summarize(trades, equity, max_drawdown, start_balance)
    return {
        "metrics": metrics,
        "trades": trades,
        "candidates": candidates,
        "signals_evaluated": evaluated,
        "blocked_by_rule": dict(sorted(blocked.items())),
        "failed_by_rule": dict(sorted(failed.items())),
    }


def _difference_note(in_sample: dict[str, Any], out_sample: dict[str, Any]) -> dict[str, Any]:
    inside = in_sample.get("return_pct")
    outside = out_sample.get("return_pct")
    if inside is None or outside is None:
        return {
            "comparable": False,
            "very_different": None,
            "difference_note": "non misurato: dentro o fuori campione senza operazioni",
            "difference_pct": None,
        }
    diff = float(outside) - float(inside)
    sign_flip = (float(inside) > 0) != (float(outside) > 0)
    relative = abs(diff) / max(abs(float(inside)), 1e-9)
    very_different = sign_flip or abs(diff) >= LARGE_DIFF_PCT or relative >= 0.50
    if very_different:
        note = (
            f"molto diversi: dentro {_pct(inside, 4, True)}, fuori {_pct(outside, 4, True)} "
            f"(differenza {diff:+.4f} punti percentuali)"
        )
    else:
        note = (
            f"vicini: dentro {_pct(inside, 4, True)}, fuori {_pct(outside, 4, True)} "
            f"(differenza {diff:+.4f} punti percentuali)"
        )
    return {
        "comparable": True,
        "very_different": bool(very_different),
        "difference_note": note,
        "difference_pct": round(diff, 4),
    }


def select_config(
    prepared: dict[str, dict[str, Any]],
    split: dict[str, Any],
) -> dict[str, Any]:
    """Choose exits only on the first 70%, never looking at the last 30%."""
    candidates: list[dict[str, Any]] = []
    for item in grid_configs():
        changes = item["config"]
        cfg = make_cfg(changes)
        run = simulate_markets(
            prepared,
            MARKET_ORDER,
            cfg,
            int(split["train_start_index"]),
            int(split["train_end_index"]),
        )
        metrics = run["metrics"]
        candidates.append({
            "key": item["key"],
            "label": item["label"],
            "config": changes,
            "operations": metrics["operations"],
            "win_rate_pct": metrics["win_rate_pct"],
            "profit_factor": metrics["profit_factor"],
            "max_drawdown_pct": metrics["max_drawdown_pct"],
            "return_pct": metrics["return_pct"],
            "final_equity": metrics["final_equity"],
            "measured": metrics["measured"],
        })
    eligible = [
        item for item in candidates
        if item["measured"] and item["operations"] >= MIN_IS_OPERATIONS
    ]
    pool = eligible or [item for item in candidates if item["measured"]] or candidates
    chosen = sorted(
        pool,
        key=lambda item: (
            -(float(item["return_pct"]) if item["return_pct"] is not None else -1e9),
            float(item["max_drawdown_pct"]) if item["max_drawdown_pct"] is not None else 1e9,
            -(int(item["operations"] or 0)),
        ),
    )[0]
    if chosen.get("measured"):
        reason = (
            f"scelta solo sul primo 70%: rendimento netto del portafoglio "
            f"{_pct(chosen['return_pct'], 4, True)} su {chosen['operations']} operazioni "
            f"e calo massimo {_fmt(chosen['max_drawdown_pct'])}% tra {len(candidates)} "
            f"combinazioni (almeno {MIN_IS_OPERATIONS} operazioni); uscite scelte: "
            f"{chosen['label']}"
        )
    else:
        reason = (
            f"non misurato: nessuna combinazione ha operazioni eseguite nel primo 70% "
            f"({len(candidates)} combinazioni provate); configurazione dichiarata: "
            f"{chosen['label']}"
        )
    return {
        "chosen": chosen,
        "reason": reason,
        "candidates_evaluated": len(candidates),
        "candidates": candidates,
        "min_operations": MIN_IS_OPERATIONS,
        "criterion": (
            "massimo rendimento netto del portafoglio a 5 mercati nel primo 70% "
            f"con almeno {MIN_IS_OPERATIONS} operazioni eseguite; a parita' calo massimo "
            "piu' basso e piu' operazioni"
        ),
    }


def _fees_block() -> dict[str, Any]:
    return {
        "read_at": block49_measure.FEE_READ_AT,
        "note": block49_measure.FEE_NOTE,
        "source_blog_url": block49_measure.FEE_SOURCE_BLOG,
        "source_help_url": block49_measure.FEE_SOURCE_HELP,
        "source_rules_url": block49_measure.FEE_SOURCE_RULES,
        "markets": block49_measure.official_fee_table(),
        "chosen_market": block49_measure.CHOSEN_MARKET,
        "chosen_market_label": block49_measure.FEE_MARKETS[block49_measure.CHOSEN_MARKET]["label"],
        "chosen_fee_taker_pct": block49_measure.FEE_MARKETS[block49_measure.CHOSEN_MARKET]["taker_pct"],
        "chosen_fee_roundtrip_pct": block49_measure.FEE_MARKETS[block49_measure.CHOSEN_MARKET]["roundtrip_taker_pct"],
    }


def _market_row(symbol: str, item: dict[str, Any]) -> dict[str, Any]:
    oos = item["out_of_sample"]
    ins = item["in_sample"]
    return {
        "market": symbol,
        "in_sample": ins,
        "out_of_sample": oos,
        "operations": oos["operations"],
        "win_rate_pct": oos["win_rate_pct"],
        "win_rate_text": oos["win_rate_text"],
        "avg_win_pct": oos["avg_win_pct"],
        "avg_loss_pct": oos["avg_loss_pct"],
        "profit_factor": oos["profit_factor"],
        "profit_factor_text": oos["profit_factor_text"],
        "avg_trade_usd": oos["avg_trade_usd"],
        "max_drawdown_pct": oos["max_drawdown_pct"],
        "return_pct": oos["return_pct"],
        "in_sample_return_pct": ins["return_pct"],
        "measured": oos["measured"],
        "note": "" if oos["measured"] else "non misurato: 0 operazioni fuori campione",
    }


def build_report(
    *,
    data_dir: str | Path | None = None,
    write: bool = True,
    run_simulation: bool = True,
    n_accounts: int | None = None,
) -> dict[str, Any]:
    now = datetime.now(UTC).isoformat()
    fees = _fees_block()
    try:
        frames, sources = load_market_frames(data_dir)
    except (FileNotFoundError, ValueError, OSError) as exc:
        report: dict[str, Any] = {
            "block": 50,
            "generated_at": now,
            "measured": False,
            "reason": str(exc) if "non misurato" in str(exc) else f"non misurato: {exc}",
            "fees": fees,
            "source": {},
            "split": {},
            "grid": {},
            "selection": {},
            "markets": {},
            "final_table": [],
            "non_measured": [],
            "portfolio": {},
            "before_after": {},
            "worst_losing_streak": {},
            "survival": {"measured": False, "status": "non misurato", "reason": str(exc)},
            "rules": [],
            "exits": [],
            "default_horizon": "1h",
            "default_horizon_reason": "non misurato",
        }
        if write:
            atomic_write_json(REPORT_JSON, report)
            atomic_write_text(REPORT_MD, render_markdown(report))
        return report

    prepared = prepare_markets(frames)
    n_rows = len(frames[MARKET_ORDER[0]])
    split = split_points(n_rows)
    dates = prepared[MARKET_ORDER[0]]["dates"]
    split["train_period"] = {
        "first": str(dates[0]),
        "last": str(dates[int(split["split_idx"]) - 1]),
    }
    split["test_period"] = {
        "first": str(dates[int(split["split_idx"])]),
        "last": str(dates[-1]),
    }
    split["note"] = (
        "primi 70% solo per scegliere i parametri; ultimo 30% solo per misurare; "
        "nessuna posizione a cavallo del taglio; 200 candele di riscaldamento indicatori"
    )
    selection = select_config(prepared, split)
    chosen = selection["chosen"]
    chosen_changes = chosen["config"]
    cfg = make_cfg(chosen_changes)
    cfg = antiloss.AntiLossConfig(
        **{**cfg.as_dict(), "exit_config_reason": selection["reason"]}
    )

    markets: dict[str, dict[str, Any]] = {}
    final_table: list[dict[str, Any]] = []
    non_measured: list[dict[str, Any]] = []
    for symbol in MARKET_ORDER:
        in_run = simulate_markets(
            prepared, [symbol], cfg,
            int(split["train_start_index"]), int(split["train_end_index"]),
        )
        out_run = simulate_markets(
            prepared, [symbol], cfg,
            int(split["test_start_index"]), int(split["test_end_index"]),
        )
        before_run = simulate_markets(
            prepared, [symbol], cfg,
            int(split["test_start_index"]), int(split["test_end_index"]),
            legacy_before=True,
        )
        diff = _difference_note(in_run["metrics"], out_run["metrics"])
        item = {
            "symbol": symbol,
            "in_sample": in_run["metrics"],
            "out_of_sample": out_run["metrics"],
            "before_out_of_sample": before_run["metrics"],
            "difference": diff,
        }
        markets[symbol] = item
        row = _market_row(symbol, item)
        final_table.append(row)
        if not out_run["metrics"]["measured"]:
            non_measured.append({
                "market": symbol,
                "phase": "fuori campione",
                "note": row["note"],
            })

    portfolio_in = simulate_markets(
        prepared, MARKET_ORDER, cfg,
        int(split["train_start_index"]), int(split["train_end_index"]),
    )
    portfolio_out = simulate_markets(
        prepared, MARKET_ORDER, cfg,
        int(split["test_start_index"]), int(split["test_end_index"]),
    )
    before_portfolio = simulate_markets(
        prepared, MARKET_ORDER, cfg,
        int(split["test_start_index"]), int(split["test_end_index"]),
        legacy_before=True,
    )
    measured_single = [
        (symbol, income)
        for symbol, income in (
            (sym, markets[sym]["out_of_sample"]) for sym in MARKET_ORDER
        )
        if income["measured"]
    ]
    best_single: dict[str, Any] | None = None
    if measured_single:
        best_symbol, best_metrics = sorted(
            measured_single,
            key=lambda pair: (
                -float(pair[1]["return_pct"]),
                float(pair[1]["max_drawdown_pct"]),
            ),
        )[0]
        best_single = {"market": best_symbol, "metrics": best_metrics}
    portfolio_metrics = portfolio_out["metrics"]
    beats_best_single: bool | None = None
    if portfolio_metrics["measured"] and best_single is not None:
        beats_best_single = bool(
            float(portfolio_metrics["return_pct"])
            > float(best_single["metrics"]["return_pct"])
        )
    portfolio_diff = _difference_note(
        portfolio_in["metrics"], portfolio_out["metrics"]
    )
    portfolio_note = ""
    if beats_best_single is None:
        portfolio_note = "non misurato: portafoglio o singolo mercato senza operazioni"
    elif beats_best_single:
        portfolio_note = (
            "si: il portafoglio a 5 mercati batte il singolo mercato migliore "
            "per rendimento netto fuori campione"
        )
    else:
        portfolio_note = (
            "no: il singolo mercato migliore batte il portafoglio a 5 mercati "
            "per rendimento netto fuori campione"
        )

    worst_by_market = {
        symbol: markets[symbol]["out_of_sample"]["worst_losing_streak"]
        for symbol in MARKET_ORDER
    }
    worst_losing_streak = {
        "portfolio_out_of_sample": portfolio_metrics["worst_losing_streak"],
        "by_market_out_of_sample": worst_by_market,
        "note": (
            "serie di perdite piu' lunga (operazioni chiuse con profitto <= 0) "
            "nella sequenza reale fuori campione; non misurato se non ci sono operazioni"
        ),
    }

    survival: dict[str, Any] = {
        "measured": False,
        "status": "non misurato",
        "reason": "non misurato: simulazione non eseguita",
    }
    if run_simulation:
        candidates: list[dict[str, Any]] = []
        for symbol in MARKET_ORDER:
            run = simulate_markets(
                prepared, [symbol], cfg,
                int(split["test_start_index"]), int(split["test_end_index"]),
                ignore_rules=True, collect_candidates=True,
            )
            candidates.extend(run["candidates"])
        survival = antiloss.survival_simulation(candidates, cfg, n_accounts=n_accounts)
        survival["candidates_count"] = len(candidates)
        survival["source"] = (
            f"bootstrap sui {len(candidates)} candidati reali fuori campione "
            f"(ultimo 30%, 5 mercati) con uscite della configurazione scelta e sei regole; "
            f"periodo {split['test_period']['first']} .. {split['test_period']['last']}; "
            f"fee {fees['chosen_market_label']}"
        )

    status = antiloss.status_payload(cfg, antiloss.AntiLossState())
    source_block = {
        "exchange": "Coinbase Exchange",
        "endpoint": CANDLE_URL,
        "granularity_seconds": 3600,
        "note": (
            "candele pubbliche 1h reali Coinbase Exchange, lette il "
            f"{block49_measure.FEE_READ_AT}; una candela parziale finale esclusa; "
            "nessun dato sintetico o inventato"
        ),
        "period": {
            "first": str(dates[0]),
            "last": str(dates[-1]),
            "rows_per_market": n_rows,
            "days": round((dates[-1] - dates[0]).total_seconds() / 86400.0, 2),
        },
        "markets": sources,
        "slippage_measured_pct": block49_measure.SLIPPAGE_MEASURED_PCT,
        "spread_measured_pct": block49_measure.SPREAD_MEASURED_PCT,
        "spread_source": block49_measure.SPREAD_SOURCE,
    }
    before_after = {
        "scope": (
            "portafoglio 5 mercati, ultimo 30% (solo misura), 1000 USD condivisi; "
            "prima = strategia senza regole anti-perdita ne' nuove uscite "
            "(stake fisso 20%, stop 5%, target 10%, chiusura a 20 candele); "
            "dopo = configurazione scelta con sei regole e quattro uscite"
        ),
        "before": before_portfolio["metrics"],
        "after": portfolio_metrics,
        "by_market": {
            symbol: {
                "before": markets[symbol]["before_out_of_sample"],
                "after": markets[symbol]["out_of_sample"],
            }
            for symbol in MARKET_ORDER
        },
    }
    grid_info = {
        "trailing_options": ["spento", 1.5, 2.0],
        "partial_options": ["spenta", "1.0R con 50%", "1.5R con 50%"],
        "time_options": ["spento", 20, 40],
        "breakeven_options": ["spento", "1.0R"],
        "combinations": selection["candidates_evaluated"],
        "min_operations_in_sample": MIN_IS_OPERATIONS,
        "criterion": selection["criterion"],
        "note": (
            "54 combinazioni provate solo sul primo 70%; la griglia e' stata fissata "
            "prima di misurare l'ultimo 30%"
        ),
    }
    report = {
        "block": 50,
        "generated_at": now,
        "measured": True,
        "fees": fees,
        "source": source_block,
        "split": split,
        "grid": grid_info,
        "selection": selection,
        "chosen": {
            "label": chosen["label"],
            "key": chosen["key"],
            "config": chosen_changes,
            "exit_config": {
                "exit_trailing_enabled": cfg.exit_trailing_enabled,
                "trailing_atr_mult": cfg.trailing_atr_mult,
                "exit_partial_enabled": cfg.exit_partial_enabled,
                "partial_tp_r": cfg.partial_tp_r,
                "partial_tp_pct": cfg.partial_tp_pct,
                "exit_time_enabled": cfg.exit_time_enabled,
                "max_hold_bars": cfg.max_hold_bars,
                "exit_breakeven_enabled": cfg.exit_breakeven_enabled,
                "breakeven_at_r": cfg.breakeven_at_r,
            },
            "reason": selection["reason"],
            "in_sample": portfolio_in["metrics"],
            "out_of_sample": portfolio_out["metrics"],
            "difference": portfolio_diff,
        },
        "markets": markets,
        "final_table": final_table,
        "non_measured": non_measured,
        "portfolio": {
            "symbols": list(MARKET_ORDER),
            "in_sample": portfolio_in["metrics"],
            "out_of_sample": portfolio_metrics,
            "difference": portfolio_diff,
            "best_single_market_out_of_sample": best_single,
            "beats_best_single": beats_best_single,
            "note": portfolio_note,
            "scope": (
                "portafoglio unico con 1000 USD condivisi, rischio 1% per operazione, "
                "piu' posizioni insieme al massimo una per mercato; stessa ora: prima "
                "le uscite, poi gli ingressi nell'ordine BTC, ETH, SOL, BNB, XRP"
            ),
            "vs_best_single_in_sample": _beats_single_note(
                portfolio_in["metrics"],
                markets,
                "in_sample",
            ),
        },
        "before_after": before_after,
        "worst_losing_streak": worst_losing_streak,
        "survival": survival,
        "rules": status["rules"],
        "exits": status["exits"],
        "exit_config_reason": selection["reason"],
        "default_horizon": cfg.default_horizon,
        "default_horizon_reason": cfg.default_horizon_reason or "orizzonte 1h scelto nel Block 49",
        "chosen_market": fees["chosen_market"],
        "chosen_market_label": fees["chosen_market_label"],
    }
    if write:
        atomic_write_json(REPORT_JSON, report)
        atomic_write_text(REPORT_MD, render_markdown(report))
    return report


def _beats_single_note(
    portfolio_metrics: dict[str, Any],
    markets: dict[str, dict[str, Any]],
    phase: str,
) -> dict[str, Any]:
    single = [
        (symbol, markets[symbol][phase])
        for symbol in MARKET_ORDER
        if markets[symbol][phase]["measured"]
    ]
    if not portfolio_metrics["measured"] or not single:
        return {"beats": None, "best_market": None, "best_return_pct": None, "note": "non misurato"}
    best_symbol, best = sorted(
        single,
        key=lambda pair: (-float(pair[1]["return_pct"]), float(pair[1]["max_drawdown_pct"])),
    )[0]
    beats = float(portfolio_metrics["return_pct"]) > float(best["return_pct"])
    return {
        "beats": bool(beats),
        "best_market": best_symbol,
        "best_return_pct": best["return_pct"],
        "portfolio_return_pct": portfolio_metrics["return_pct"],
        "note": "si" if beats else "no",
    }


def _row_table(rows: list[str]) -> str:
    return "\n".join(rows)


def render_markdown(report: dict[str, Any]) -> str:
    if not report.get("measured"):
        return (
            "# Block 50 - Uscite, dati lunghi e verifica dentro/fuori campione\n\n"
            f"Stato: **non misurato** - {report.get('reason', '')}\n"
        )
    source = report["source"]
    period = source["period"]
    split = report["split"]
    chosen = report["chosen"]
    lines: list[str] = [
        "# Block 50 - Uscite, dati lunghi e verifica dentro/fuori campione",
        "",
        "Solo dati reali Coinbase; se un numero manca e' scritto non misurato.",
        "",
        "## Fonte e periodo dei dati",
        "",
        f"Fonte: Coinbase Exchange, candele pubbliche 1h, endpoint "
        f"{source['endpoint']} (granularita' {source['granularity_seconds']} secondi). "
        f"Ogni mercato: {period['rows_per_market']} candele dal {period['first']} al "
        f"{period['last']} UTC ({period['days']} giorni). {source['note']}.",
        "",
        "| Mercato | Coppia Coinbase | Candele | Primo | Ultimo | URL |",
        "|---|---|---|---|---|---|",
    ]
    for symbol in MARKET_ORDER:
        item = source["markets"][symbol]
        lines.append(
            f"| {symbol} | {item['product']} | {item['rows']} | {item['first']} | "
            f"{item['last']} | {item['url']} |"
        )
    lines += [
        "",
        "## Divisione dei dati: primi 70% per scegliere, ultimo 30% solo per misurare",
        "",
        f"Primo 70% (scelta parametri): {split['train_rows']} candele, "
        f"{split['train_period']['first']} .. {split['train_period']['last']} UTC. "
        f"Ultimo 30% (solo misura): {split['test_rows']} candele, "
        f"{split['test_period']['first']} .. {split['test_period']['last']} UTC. "
        f"{split['note']}.",
        "",
        "## Scelta della configurazione (solo primo 70%)",
        "",
        f"Griglia: {report['grid']['combinations']} combinazioni; "
        f"{report['grid']['criterion']}.",
        f"Configurazione scelta: **{chosen['label']}**.",
        f"Motivo: {chosen['reason']}.",
        f"Dentro campione (portafoglio, primo 70%): "
        f"rendimento {_pct(chosen['in_sample']['return_pct'], 4, True)}, "
        f"operazioni {chosen['in_sample']['operations']}, "
        f"calo massimo {_pct(chosen['in_sample']['max_drawdown_pct'])}.",
        f"Fuori campione (portafoglio, ultimo 30%): "
        f"rendimento {_pct(chosen['out_of_sample']['return_pct'], 4, True)}, "
        f"operazioni {chosen['out_of_sample']['operations']}, "
        f"calo massimo {_pct(chosen['out_of_sample']['max_drawdown_pct'])}.",
        f"Confronto dentro/fuori: {chosen['difference']['difference_note']}.",
        "",
        "## Tabella per mercato (fuori campione, ultimo 30%)",
        "",
        "| Mercato | Operazioni | Vincenti | Guadagno medio | Perdita media | Profit factor | "
        "Guadagno medio USD/op | Calo massimo | Rendimento | Rendimento dentro |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in report["final_table"]:
        if not row["measured"]:
            lines.append(
                f"| {row['market']} | 0 | non misurato | non misurato | non misurato | "
                "non misurato | non misurato | non misurato | non misurato | "
                f"{_pct(row['in_sample_return_pct'], 4, True)} |"
            )
            continue
        lines.append(
            f"| {row['market']} | {row['operations']} | {row['win_rate_text']} | "
            f"{_pct(row['avg_win_pct'])} | {_pct(row['avg_loss_pct'])} | "
            f"{row['profit_factor_text']} | {_fmt(row['avg_trade_usd'], 4)} USD | "
            f"{_pct(row['max_drawdown_pct'])} | {_pct(row['return_pct'], 4, True)} | "
            f"{_pct(row['in_sample_return_pct'], 4, True)} |"
        )
    if report["non_measured"]:
        lines.append("")
        lines.append(
            "Non misurato (0 operazioni fuori campione): "
            + ", ".join(item["market"] for item in report["non_measured"]) + "."
        )
    diff_parts = [
        f"{symbol}: {report['markets'][symbol]['difference']['difference_note']}"
        for symbol in MARKET_ORDER
        if report["markets"].get(symbol, {}).get("difference", {}).get("very_different")
    ]
    if diff_parts:
        lines.append("")
        lines.append("Dentro/fuori per mercato, molto diversi: " + "; ".join(diff_parts) + ".")
    lines += [
        "",
        "## Versione portafoglio contro singolo mercato (fuori campione)",
        "",
        "| Misura | Portafoglio 5 mercati | Miglior singolo mercato |",
        "|---|---|---|",
    ]
    portfolio = report["portfolio"]
    best = portfolio["best_single_market_out_of_sample"]
    if best:
        pm = portfolio["out_of_sample"]
        bm = best["metrics"]
        rows = [
            ("Mercato", "5 mercati insieme", best["market"]),
            ("Operazioni", str(pm["operations"]), str(bm["operations"])),
            ("Vincenti", pm["win_rate_text"], bm["win_rate_text"]),
            ("Guadagno medio", _pct(pm["avg_win_pct"]), _pct(bm["avg_win_pct"])),
            ("Perdita media", _pct(pm["avg_loss_pct"]), _pct(bm["avg_loss_pct"])),
            ("Profit factor", pm["profit_factor_text"], bm["profit_factor_text"]),
            ("Guadagno medio USD/op", _fmt(pm["avg_trade_usd"], 4), _fmt(bm["avg_trade_usd"], 4)),
            ("Calo massimo", _pct(pm["max_drawdown_pct"]), _pct(bm["max_drawdown_pct"])),
            ("Rendimento", _pct(pm["return_pct"], 4, True), _pct(bm["return_pct"], 4, True)),
        ]
        for label, a, b in rows:
            lines.append(f"| {label} | {a} | {b} |")
        lines.append("")
        lines.append(f"Risposta: {portfolio['note']}.")
    else:
        lines.append("| Tutte le misure | non misurato | non misurato |")
        lines.append("")
        lines.append(f"Risposta: {portfolio['note']}.")
    lines += [
        "",
        "## Prima / dopo (portafoglio, ultimo 30%, 1000 USD condivisi)",
        "",
        "| Misura | Prima (nessuna regola, uscite vecchie) | Dopo (configurazione scelta) |",
        "|---|---|---|",
    ]
    before = report["before_after"]["before"]
    after = report["before_after"]["after"]
    ba_rows = [
        ("Operazioni", str(before["operations"]), str(after["operations"])),
        ("Vincenti", before["win_rate_text"], after["win_rate_text"]),
        ("Guadagno medio", _pct(before["avg_win_pct"]), _pct(after["avg_win_pct"])),
        ("Perdita media", _pct(before["avg_loss_pct"]), _pct(after["avg_loss_pct"])),
        ("Profit factor", before["profit_factor_text"], after["profit_factor_text"]),
        ("Guadagno medio USD/op", _fmt(before["avg_trade_usd"], 4), _fmt(after["avg_trade_usd"], 4)),
        ("Calo massimo", _pct(before["max_drawdown_pct"]), _pct(after["max_drawdown_pct"])),
        ("Rendimento", _pct(before["return_pct"], 4, True), _pct(after["return_pct"], 4, True)),
        ("Serie perdite peggiore", str(before["worst_losing_streak"]), str(after["worst_losing_streak"])),
    ]
    for label, a, b in ba_rows:
        lines.append(f"| {label} | {a} | {b} |")
    lines += [
        "",
        f"Ambito: {report['before_after']['scope']}.",
        "",
        "## Uscite: interruttori e valori scelti",
        "",
    ]
    for item in report.get("exits", []):
        lines.append(
            f"- {item['label']}: {'attiva' if item['on'] else 'SPENTA'} - {item['value']}"
        )
    lines += [
        "",
        "## Serie di perdite peggiore",
        "",
        f"Portafoglio fuori campione: {report['worst_losing_streak']['portfolio_out_of_sample']}; "
        "per mercato: "
        + ", ".join(
            f"{symbol} {report['worst_losing_streak']['by_market_out_of_sample'][symbol]}"
            for symbol in MARKET_ORDER
        )
        + ".",
        "",
        "## Simulazione di sopravvivenza",
        "",
    ]
    surv = report["survival"]
    if surv.get("measured") and surv.get("enabled") is not False:
        lines.append(
            f"Conti: {surv['accounts']}; probabilita' di finire sotto il limite "
            f"{_fmt(surv['probability_below_limit_pct'], 4)}%; serie di perdite peggiore "
            f"{surv['worst_losing_streak']}; conto finale peggiore {_fmt(surv['worst_final_equity'], 2)} USD; "
            f"mediano {_fmt(surv['median_final_equity'], 2)} USD; migliore "
            f"{_fmt(surv['best_final_equity'], 2)} USD; ingressi eseguiti "
            f"{surv['executed_trades_total']} su {surv['evaluations_total']} valutazioni."
        )
        lines.append("")
        lines.append(surv.get("source") or surv.get("note") or "")
    else:
        lines.append("non misurato: " + str(surv.get("reason") or surv.get("status") or ""))
    lines += [
        "",
        "## Le sei regole anti-perdita",
        "",
    ]
    for rule in report.get("rules", []):
        lines.append(
            f"- {rule['label']}: {'attiva' if rule['on'] else 'SPENTA'} - {rule['value']}"
        )
    return _row_table(lines) + "\n"


def main() -> None:  # pragma: no cover - command line entry
    report = build_report()
    print(f"block50: {report.get('measured')} chosen={report.get('chosen', {}).get('label')}")
    print(report.get("chosen", {}).get("reason", report.get("reason", "")))
    for row in report.get("final_table", []):
        print(
            row["market"],
            row["operations"],
            row["win_rate_text"],
            row["profit_factor_text"],
            row["avg_trade_usd"],
            row["max_drawdown_pct"],
            row["return_pct"],
            "dentro",
            row["in_sample_return_pct"],
        )
    portfolio = report.get("portfolio", {})
    print("portfolio", portfolio.get("out_of_sample", {}))
    print("best single", portfolio.get("best_single_market_out_of_sample"))
    print("beats", portfolio.get("beats_best_single"), portfolio.get("note"))
    print("before", report.get("before_after", {}).get("before"))
    print("after", report.get("before_after", {}).get("after"))
    print("survival", report.get("survival"))


if __name__ == "__main__":  # pragma: no cover
    main()
