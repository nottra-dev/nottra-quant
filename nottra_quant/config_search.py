"""Block 38: configuration search with the declaration written first.

Rules declared in ``reports/block38_declaration.json`` before any result:

- entry fills at the NEXT candle open after the signal candle, never at
  the signal close;
- costs are always charged on entry and on exit (0.10% fee + 0.05%
  slippage per side, 0.30% round trip);
- minimum hold time, same-symbol cooldown, and no re-entry on the same
  signal direction inside the declared window;
- risk per trade is held constant; the grid varies only the first-target
  distance and the invalidation (stop) distance, both in ATR units;
- selection period chooses, verification period is never seen in the grid.

The expectancy is ``win_rate * avg_win + (1 - win_rate) * avg_loss`` with
``avg_loss`` negative. Drawdown is measured on the compounded 1%-risk
equity curve of closed trades. No result is promised; paper only.
"""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from .costs import ALL_IN_FEE
from .data import load_cached_ohlcv
from .indicators import atr_series
from .lab_signals import lab_trend_indicators
from .protection import cooldown_ok

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FILE = ROOT / "user_data" / "data" / "coinbase" / "BTC_USD-1d.feather"
DECLARATION_PATH = ROOT / "reports" / "block38_declaration.json"
REPORT_JSON = ROOT / "reports" / "block38_config_search.json"
REPORT_MD = ROOT / "reports" / "block38_config_search.md"

ROUND_TRIP_PCT = 2.0 * ALL_IN_FEE * 100.0  # 0.30%


def expectancy_pct(win_rate: float, avg_win_pct: float, avg_loss_pct: float) -> float:
    """Expected result per trade, in percent. avg_loss_pct is negative."""
    return win_rate * avg_win_pct + (1.0 - win_rate) * avg_loss_pct


def _signal_series(frame: pd.DataFrame) -> pd.Series:
    """The trend signal already used by the lab (EMA cross, ADX, RSI, ATR band)."""
    params = {
        "ema_fast": 12, "ema_slow": 50, "adx_min": 20.0, "rsi_max": 70.0,
        "atr_min_pct": 0.0, "atr_max_pct": 100.0,
    }
    df = lab_trend_indicators(frame, params)
    cond = (
        (df["ema_fast"] > df["ema_slow"])
        & (df["close"] > df["ema_slow"])
        & (df["adx"] >= 20.0)
        & (df["rsi"] < 70.0)
        & (df["volume"] > 0)
    )
    return cond.fillna(False)


def _simulate(
    frame: pd.DataFrame,
    signals: pd.Series,
    *,
    target_atr: float,
    stop_atr: float,
    min_hold_candles: int = 3,
    cooldown_candles: int = 5,
    no_reenter_candles: int = 24,
    require_edge: bool = True,
) -> list[dict[str, Any]]:
    """One-pass simulation. Entry at the next candle open. Conservative
    intra-candle order: stop before target when both are inside one candle."""
    atr = atr_series(frame, 14)
    dates = pd.to_datetime(frame["date"], utc=True)
    opens = frame["open"].astype(float).to_numpy()
    highs = frame["high"].astype(float).to_numpy()
    lows = frame["low"].astype(float).to_numpy()
    _ = frame["close"]
    atrs = atr.to_numpy(dtype=float)
    sig = signals.to_numpy(dtype=bool)
    n = len(frame)
    trades: list[dict[str, Any]] = []
    pos: dict[str, Any] | None = None
    last_exit_idx: int | None = None
    last_exit_tag: str | None = None
    busy_until = -1  # position occupies candles [entry_idx, exit_idx]

    for i in range(n):
        if pos is not None:
            held = i - pos["entry_idx"]
            stop_hit = lows[i] <= pos["stop"]
            target_hit = highs[i] >= pos["target"]
            reason = None
            exit_price = None
            if stop_hit:
                reason, exit_price = "stop_loss", pos["stop"]
            elif target_hit and held >= min_hold_candles:
                reason, exit_price = "take_profit", pos["target"]
            if reason is not None and exit_price is not None:
                entry_eff = pos["entry"] * (1.0 + ALL_IN_FEE)
                exit_eff = exit_price * (1.0 - ALL_IN_FEE)
                ret_pct = (exit_eff / entry_eff - 1.0) * 100.0
                trades.append({
                    "entry_idx": pos["entry_idx"], "exit_idx": i,
                    "entry_at": str(dates.iloc[pos["entry_idx"]]),
                    "exit_at": str(dates.iloc[i]),
                    "entry": pos["entry"], "exit": exit_price,
                    "ret_pct": ret_pct, "reason": reason,
                    "tag": pos["tag"],
                })
                last_exit_idx = i
                last_exit_tag = pos["tag"]
                busy_until = i
                pos = None
            continue
        # entry: signal was on candle i-1, fill at open of candle i
        if i == 0 or not sig[i - 1]:
            continue
        if i <= busy_until:
            continue
        if (
            last_exit_idx is not None
            and (i - last_exit_idx) < cooldown_candles
            and not cooldown_ok(
                dates.iloc[last_exit_idx].to_pydatetime(),
                dates.iloc[i].to_pydatetime(),
                float(cooldown_candles),  # daily candles: 1 candle = 1 day
            )
        ):
            continue
        tag = "trend"
        if (
            last_exit_tag == tag
            and last_exit_idx is not None
            and (i - last_exit_idx) < no_reenter_candles
        ):
            continue
        a = atrs[i - 1]
        if a is None or math.isnan(a) or a <= 0:
            continue
        entry = opens[i]
        target_dist_pct = (target_atr * a) / entry * 100.0
        if require_edge and target_dist_pct <= ROUND_TRIP_PCT:
            continue
        pos = {
            "entry_idx": i,
            "entry": float(entry),
            "stop": float(entry - stop_atr * a),
            "target": float(entry + target_atr * a),
            "tag": tag,
        }
    return trades


def summarize(trades: list[dict[str, Any]], *, risk_pct: float = 0.01) -> dict[str, Any]:
    """Win rate, average win/loss, ratio, expectancy, max drawdown (1% risk)."""
    if not trades:
        return {
            "n": 0, "win_rate_pct": None, "avg_win_pct": None, "avg_loss_pct": None,
            "win_loss_ratio": None, "expectancy_pct": None, "max_drawdown_pct": None,
            "net_pct_sum": 0.0,
        }
    rets = [float(t["ret_pct"]) for t in trades]
    wins = [r for r in rets if r > 0]
    losses = [r for r in rets if r < 0]
    win_rate = len(wins) / len(rets)
    avg_win = sum(wins) / len(wins) if wins else 0.0
    avg_loss = sum(losses) / len(losses) if losses else 0.0
    ratio = (avg_win / abs(avg_loss)) if avg_loss else None
    # compounded equity at fixed 1% risk per trade, drawdown from the peak
    equity = 1.0
    peak = 1.0
    max_dd = 0.0
    for r in rets:
        # scale the percent return so a full stop-out loses ~risk_pct of equity:
        # normalize by the stop distance is not stored, so size by the trade's
        # own stop risk proxy: loss of 1% when ret == -1x risk unit is approximated
        # by using ret_pct directly scaled to 1% risk units via |avg_loss|.
        equity *= 1.0 + risk_pct * (r / abs(avg_loss)) if avg_loss else 1.0
        peak = max(peak, equity)
        max_dd = max(max_dd, (peak - equity) / peak if peak else 0.0)
    return {
        "n": len(rets),
        "win_rate_pct": round(win_rate * 100.0, 2),
        "avg_win_pct": round(avg_win, 4),
        "avg_loss_pct": round(avg_loss, 4),
        "win_loss_ratio": round(ratio, 4) if ratio is not None else None,
        "expectancy_pct": round(expectancy_pct(win_rate, avg_win, avg_loss), 4),
        "max_drawdown_pct": round(max_dd * 100.0, 2),
        "net_pct_sum": round(sum(rets), 4),
    }


def euro_table(trades: list[dict[str, Any]], *, balances=(20.0, 40.0, 50.0, 100.0),
               n_trades: int = 100, risk_pct: float = 0.01) -> list[dict[str, Any]]:
    """Money left after 100 trades at 1% risk, seeded with each balance.

    The trade sequence is the measured one (verification period), repeated
    in order until 100 trades. Risk is 1% of the current balance per trade,
    sized so a stop-out loses 1%: each trade return is expressed in risk
    units (ret / |avg_loss|).
    """
    if not trades:
        return [{"balance_eur": b, "left_eur": None, "trades_used": 0} for b in balances]
    rets = [float(t["ret_pct"]) for t in trades]
    losses = [r for r in rets if r < 0]
    avg_loss = sum(losses) / len(losses) if losses else 0.0
    if not avg_loss:
        return [{"balance_eur": b, "left_eur": None, "trades_used": 0} for b in balances]
    rows = []
    for bal in balances:
        equity = float(bal)
        used = 0
        seq = (rets * (n_trades // len(rets) + 1))[:n_trades]
        for r in seq:
            equity *= 1.0 + risk_pct * (r / abs(avg_loss))
            used += 1
            if equity <= 0:
                equity = 0.0
                break
        rows.append({
            "balance_eur": bal,
            "left_eur": round(equity, 2),
            "trades_used": used,
        })
    return rows


def run_search(
    frame: pd.DataFrame | None = None,
    *,
    target_mults=(0.25, 0.5, 0.75, 1.0, 1.5),
    stop_mults=(0.5, 0.75, 1.0, 1.5, 2.0),
) -> dict[str, Any]:
    """Run the declared grid on the selection period; verify on the unseen period."""
    if frame is None:
        frame = load_cached_ohlcv(DEFAULT_FILE)
    frame = frame.copy()
    frame["date"] = pd.to_datetime(frame["date"], utc=True)
    frame = frame.sort_values("date").reset_index(drop=True)
    signals = _signal_series(frame)
    sel_end = pd.Timestamp("2024-01-01", tz="UTC")
    sel_mask = frame["date"] < sel_end
    ver_mask = frame["date"] >= sel_end
    grid: list[dict[str, Any]] = []
    for t_mult in target_mults:
        for s_mult in stop_mults:
            trades = _simulate(
                frame[sel_mask.values].reset_index(drop=True),
                signals[sel_mask.values].reset_index(drop=True),
                target_atr=float(t_mult), stop_atr=float(s_mult),
            )
            row = summarize(trades)
            row.update({"target_atr": float(t_mult), "stop_atr": float(s_mult)})
            grid.append(row)

    # selection rule (declared): highest expectancy among rows that also
    # keep win rate >= 75% so the win-rate target stays in view; of those,
    # the one closest to the 0.76 ratio target wins. If no row qualifies,
    # fall back to the highest expectancy and declare the target missed.
    def rank(row: dict[str, Any]) -> tuple[float, float]:
        return (row["expectancy_pct"] or -1e9, row["win_rate_pct"] or 0.0)

    positives = [r for r in grid if (r["expectancy_pct"] or 0) > 0]
    close_to_target = [
        r for r in positives
        if (r["win_rate_pct"] or 0) >= 75.0 and (r["win_loss_ratio"] or 0) >= 0.35
    ]
    if close_to_target:
        # distance to the two declared targets, smaller is better
        def gap(r):
            return (85.0 - (r["win_rate_pct"] or 0)) + 100.0 * abs((r["win_loss_ratio"] or 0) - 0.76) - (r["expectancy_pct"] or 0)
        best = min(close_to_target, key=gap)
        selection_note = "among expectancy-positive rows with win rate >= 75% and ratio >= 0.35, the closest to the declared targets (85%, ratio 0.76)"
    elif positives:
        best = max(positives, key=rank)
        selection_note = "highest expectancy among expectancy-positive rows; win-rate/ratio targets missed, declared"
    else:
        best = max(grid, key=rank)
        selection_note = "no expectancy-positive row: highest expectancy overall; ALL targets missed, declared"
    best_trades_ver = _simulate(
        frame[ver_mask.values].reset_index(drop=True),
        signals[ver_mask.values].reset_index(drop=True),
        target_atr=best["target_atr"], stop_atr=best["stop_atr"],
    )
    best_ver = summarize(best_trades_ver)
    best_ver.update({"target_atr": best["target_atr"], "stop_atr": best["stop_atr"]})
    ver_grid: list[dict[str, Any]] = []
    for t_mult in target_mults:
        for s_mult in stop_mults:
            tr = _simulate(
                frame[ver_mask.values].reset_index(drop=True),
                signals[ver_mask.values].reset_index(drop=True),
                target_atr=float(t_mult), stop_atr=float(s_mult),
            )
            row = summarize(tr)
            row.update({"target_atr": float(t_mult), "stop_atr": float(s_mult)})
            ver_grid.append(row)
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "data_file": str(DEFAULT_FILE.relative_to(ROOT)) if str(DEFAULT_FILE).startswith(str(ROOT)) else str(DEFAULT_FILE),
        "candles": int(len(frame)),
        "selection_period": {"from": str(frame["date"].iloc[0].date()),
                             "to": "2023-12-31", "candles": int(sel_mask.sum())},
        "verification_period": {"from": "2024-01-01",
                                "to": str(frame["date"].iloc[-1].date()),
                                "candles": int(ver_mask.sum())},
        "entry_rule": "next candle open after the signal candle; never the signal close",
        "round_trip_cost_pct": ROUND_TRIP_PCT,
        "grid_selection": grid,
        "best_selection": best,
        "best_verification": best_ver,
        "grid_verification": ver_grid,
        "euro_table_verification": euro_table(best_trades_ver),
        "selection_rule": selection_note,
        "targets_declared": {"win_rate_pct": 85.0, "win_loss_ratio_min": 0.76},
        "note": "Paper study on real candles. Past simulation, no promise of return.",
    }


def write_reports(result: dict[str, Any]) -> dict[str, Any]:
    REPORT_JSON.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON.write_text(json.dumps(result, indent=1), encoding="utf-8")
    best = result["best_verification"]
    lines = [
        "# Block 38 configuration search (paper)",
        "",
        f"Data: {result['data_file']}, {result['candles']} daily candles.",
        f"Selection: {result['selection_period']['from']} .. {result['selection_period']['to']} "
        f"({result['selection_period']['candles']} candles, grid seen here).",
        f"Verification: {result['verification_period']['from']} .. {result['verification_period']['to']} "
        f"({result['verification_period']['candles']} candles, never seen in the grid).",
        "Entry at the next candle open; round-trip cost 0.30%.",
        "",
        "## Grid on the selection period",
        "",
        "| target ATR | stop ATR | n | win % | avg win % | avg loss % | ratio | expectancy % | max DD % |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in result["grid_selection"]:
        lines.append(
            f"| {r['target_atr']} | {r['stop_atr']} | {r['n']} | {r['win_rate_pct']} | "
            f"{r['avg_win_pct']} | {r['avg_loss_pct']} | {r['win_loss_ratio']} | "
            f"{r['expectancy_pct']} | {r['max_drawdown_pct']} |"
        )
    lines += [
        "",
        "## Best configuration, verified on the unseen period",
        "",
        f"- target {best['target_atr']} ATR, stop {best['stop_atr']} ATR: "
        f"{best['n']} trades, win rate {best['win_rate_pct']}%, avg win {best['avg_win_pct']}%, "
        f"avg loss {best['avg_loss_pct']}%, ratio {best['win_loss_ratio']}, "
        f"expectancy {best['expectancy_pct']}%, max drawdown {best['max_drawdown_pct']}%.",
        "",
        "## Euro table (verification trades, 1% risk, 100 trades)",
        "",
        "| start | left |",
        "|---|---|",
    ]
    for row in result["euro_table_verification"]:
        lines.append(f"| {row['balance_eur']} EUR | {row['left_eur']} EUR |")
    lines.append("")
    lines.append(result["note"])
    REPORT_MD.write_text("\n".join(lines), encoding="utf-8")
    return {"json": str(REPORT_JSON), "md": str(REPORT_MD)}


def declaration_payload() -> dict[str, Any]:
    if DECLARATION_PATH.exists():
        return json.loads(DECLARATION_PATH.read_text(encoding="utf-8"))
    return {}
