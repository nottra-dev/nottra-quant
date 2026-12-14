"""Block 39: partial exit (scaling out) measured before/after, per symbol.

The exit rule declared in ``reports/block39_declaration.json`` before the
grid:

- half of the position closes at the first target;
- the runner keeps going. Its stop moves to break-even (entry grossed up
  by the round-trip cost) the moment the first target is touched, and
  then trails the highest high with the same distance as the initial
  stop, never below break-even;
- if the runner reaches twice the first-target distance, it closes there.

A trade counts as a win when the blended result of both halves, after
costs on entry and on each exit, is above zero. The win rate therefore
counts a touched first target as a win only when the whole trade is one.

The same signal, entry (next candle open), phases and periods as Block 38.
Costs differ per symbol and are declared in the declaration file; a
symbol without enough real candles is reported, never filled in.
"""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from typing import Any

import pandas as pd

from .config_search import (
    ROOT,
    euro_table,
    summarize,
)
from .data import load_cached_ohlcv
from .indicators import atr_series
from .lab_signals import lab_trend_indicators
from .protection import cooldown_ok

DECLARATION_PATH = ROOT / "reports" / "block39_declaration.json"
REPORT_JSON = ROOT / "reports" / "block39_scaling_search.json"
REPORT_MD = ROOT / "reports" / "block39_scaling_search.md"
BTC_FILE = ROOT / "user_data" / "data" / "coinbase" / "BTC_USD-1d.feather"
YAHOO_DIR = ROOT / "user_data" / "yahoo_block39"

SYMBOLS_COSTS: dict[str, dict[str, Any]] = {
    "BTC/USD": {"round_trip_pct": 0.30, "fee_pct_per_side": 0.10,
                "slippage_pct_per_side": 0.05,
                "source": "Block 38 costs.ALL_IN_FEE (Coinbase paper assumption)",
                "data": "user_data/data/coinbase/BTC_USD-1d.feather (Coinbase cache in house)"},
    "EUR/USD": {"round_trip_pct": 0.02, "fee_pct_per_side": 0.008,
                "slippage_pct_per_side": 0.002,
                "source": "declared assumption for a retail FX spot account; assumption, not a measurement",
                "data": "Yahoo Finance chart API EURUSD=X daily OHLCV (no key)", "ticker": "EURUSD=X"},
    "GBP/USD": {"round_trip_pct": 0.03, "fee_pct_per_side": 0.012,
                "slippage_pct_per_side": 0.003,
                "source": "declared assumption for a retail FX spot account; assumption, not a measurement",
                "data": "Yahoo Finance chart API GBPUSD=X daily OHLCV (no key)", "ticker": "GBPUSD=X"},
    "USD/JPY": {"round_trip_pct": 0.02, "fee_pct_per_side": 0.008,
                "slippage_pct_per_side": 0.002,
                "source": "declared assumption for a retail FX spot account; assumption, not a measurement",
                "data": "Yahoo Finance chart API USDJPY=X daily OHLCV (no key)", "ticker": "USDJPY=X"},
    "XAU/USD": {"round_trip_pct": 0.04, "fee_pct_per_side": 0.015,
                "slippage_pct_per_side": 0.005,
                "source": "declared assumption for a retail gold CFD/spot account; assumption, not a measurement",
                "data": "Yahoo Finance chart API GC=F daily OHLCV (no key)", "ticker": "GC=F"},
    "SPY": {"round_trip_pct": 0.03, "fee_pct_per_side": 0.01,
            "slippage_pct_per_side": 0.005,
            "source": "declared assumption for a US ETF account; assumption, not a measurement",
            "data": "Yahoo Finance chart API SPY daily OHLCV (no key)", "ticker": "SPY"},
    "QQQ": {"round_trip_pct": 0.03, "fee_pct_per_side": 0.01,
            "slippage_pct_per_side": 0.005,
            "source": "declared assumption for a US ETF account; assumption, not a measurement",
            "data": "Yahoo Finance chart API QQQ daily OHLCV (no key)", "ticker": "QQQ"},
    "GLD": {"round_trip_pct": 0.03, "fee_pct_per_side": 0.01,
            "slippage_pct_per_side": 0.005,
            "source": "declared assumption for a US ETF account; assumption, not a measurement",
            "data": "Yahoo Finance chart API GLD daily OHLCV (no key)", "ticker": "GLD"},
}

TARGET_MULTS = (0.25, 0.5, 0.75, 1.0, 1.5)
STOP_MULTS = (0.5, 0.75, 1.0, 1.5, 2.0)
SEL_END = pd.Timestamp("2024-01-01", tz="UTC")


def _round_trip(symbol: str) -> float:
    return float(SYMBOLS_COSTS[symbol]["round_trip_pct"]) / 100.0


def _per_side(symbol: str) -> float:
    """Per-side cost as a fraction (fee + slippage)."""
    info = SYMBOLS_COSTS[symbol]
    return (float(info["fee_pct_per_side"]) + float(info["slippage_pct_per_side"])) / 100.0


def signal_series(frame: pd.DataFrame, *, require_volume: bool = True) -> pd.Series:
    """Same lab trend signal as Block 38.

    Yahoo returns volume 0 for the three currency pairs (no exchange
    volume exists for spot FX). For those symbols the volume condition
    is dropped and the drop is declared in the report; every other
    condition stays identical.
    """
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
    )
    if require_volume:
        cond = cond & (df["volume"] > 0)
    return cond.fillna(False)


def requires_volume(symbol: str) -> bool:
    return symbol not in ("EUR/USD", "GBP/USD", "USD/JPY")


def fetch_yahoo_daily(symbol: str, *, start: str = "2019-01-01") -> pd.DataFrame:
    """Real daily OHLCV from the Yahoo chart API. Raises on any failure."""
    import requests

    ticker = SYMBOLS_COSTS[symbol]["ticker"]
    begin = pd.Timestamp(start, tz="UTC")
    end = datetime.now(UTC)
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{ticker}?period1={int(begin.timestamp())}"
        f"&period2={int(end.timestamp())}&interval=1d"
    )
    resp = requests.get(
        url, headers={"User-Agent": "Mozilla/5.0 (nottra-quant research)"}, timeout=30,
    )
    resp.raise_for_status()
    result = (resp.json().get("chart") or {}).get("result") or []
    if not result:
        raise ValueError(f"yahoo: empty response for {symbol}")
    block = result[0]
    quote = (((block.get("indicators") or {}).get("quote") or [{}])[0])
    frame = pd.DataFrame(
        {
            "date": pd.to_datetime(block.get("timestamp") or [], unit="s", utc=True),
            "open": quote.get("open") or [],
            "high": quote.get("high") or [],
            "low": quote.get("low") or [],
            "close": quote.get("close") or [],
            "volume": quote.get("volume") or [],
        }
    )
    frame = frame.dropna(subset=["open", "high", "low", "close"])
    frame = frame.drop_duplicates(subset="date").sort_values("date").reset_index(drop=True)
    if len(frame) < 300:
        raise ValueError(f"yahoo: only {len(frame)} candles for {symbol}")
    return frame


def load_symbol_frame(symbol: str) -> pd.DataFrame:
    """BTC from the house cache; the rest from the saved Yahoo download."""
    if symbol == "BTC/USD":
        frame = load_cached_ohlcv(BTC_FILE)
    else:
        cached = YAHOO_DIR / f"{symbol.replace('/', '_')}.csv"
        if cached.exists():
            frame = pd.read_csv(cached, parse_dates=["date"])
            frame["date"] = pd.to_datetime(frame["date"], utc=True)
        else:
            frame = fetch_yahoo_daily(symbol)
            YAHOO_DIR.mkdir(parents=True, exist_ok=True)
            frame.to_csv(cached, index=False)
    frame = frame.copy()
    frame["date"] = pd.to_datetime(frame["date"], utc=True)
    frame = frame.sort_values("date").reset_index(drop=True)
    return frame


def _blend_ret(entry: float, exits: list[tuple[float, float]], per_side: float) -> float:
    """Blended return pct of a split exit. exits = (fraction, price)."""
    entry_eff = entry * (1.0 + per_side)
    total = 0.0
    for frac, price in exits:
        exit_eff = price * (1.0 - per_side)
        total += frac * (exit_eff / entry_eff - 1.0)
    return total * 100.0


def simulate_scaled(
    frame: pd.DataFrame,
    signals: pd.Series,
    *,
    symbol: str,
    target_atr: float,
    stop_atr: float,
    first_fraction: float = 0.5,
    second_multiple: float = 2.0,
    min_hold_candles: int = 3,
    cooldown_candles: int = 5,
    no_reenter_candles: int = 24,
    require_edge: bool = True,
    scaled: bool = True,
    exit_mode: str = "",
) -> list[dict[str, Any]]:
    """One-pass simulation with an optional partial exit.

    scaled=False reproduces the Block 38 full exit at the first target.
    exit_mode="trailing" (Block 40): no fixed target at all; the single
    position stop trails the highest high with the initial stop distance
    from the entry candle on. Costs and entry rule are unchanged.
    """
    per_side = _per_side(symbol)
    round_trip = _round_trip(symbol)
    atr = atr_series(frame, 14)
    dates = pd.to_datetime(frame["date"], utc=True)
    opens = frame["open"].astype(float).to_numpy()
    highs = frame["high"].astype(float).to_numpy()
    lows = frame["low"].astype(float).to_numpy()
    atrs = atr.to_numpy(dtype=float)
    sig = signals.to_numpy(dtype=bool)
    n = len(frame)
    trades: list[dict[str, Any]] = []
    pos: dict[str, Any] | None = None
    last_exit_idx: int | None = None
    last_exit_tag: str | None = None
    busy_until = -1

    for i in range(n):
        if pos is not None:
            held = i - pos["entry_idx"]
            pos["highest"] = max(pos["highest"], float(highs[i]))
            exit_row: dict[str, Any] | None = None
            if not pos["first_done"]:
                stop_hit = lows[i] <= pos["stop"]
                target_hit = highs[i] >= pos["target1"] and held >= min_hold_candles
                if stop_hit:
                    exit_row = {
                        "entry_idx": pos["entry_idx"], "exit_idx": i,
                        "entry_at": str(dates.iloc[pos["entry_idx"]]),
                        "exit_at": str(dates.iloc[i]),
                        "entry": pos["entry"], "exit": pos["stop"],
                        "ret_pct": _blend_ret(pos["entry"], [(1.0, pos["stop"])], per_side),
                        "reason": "stop_loss", "tag": pos["tag"],
                        "scaled": False,
                    }
                elif exit_mode == "trailing":
                    # no fixed target: trail from the entry high onward
                    trail_stop = pos["trail_high"] - pos["stop_dist"]
                    if trail_stop > pos["stop"]:
                        pos["stop"] = trail_stop
                    if lows[i] <= pos["stop"] and held >= min_hold_candles:
                        exit_row = {
                            "entry_idx": pos["entry_idx"], "exit_idx": i,
                            "entry_at": str(dates.iloc[pos["entry_idx"]]),
                            "exit_at": str(dates.iloc[i]),
                            "entry": pos["entry"], "exit": pos["stop"],
                            "ret_pct": _blend_ret(pos["entry"], [(1.0, pos["stop"])], per_side),
                            "reason": "trailing_stop", "tag": pos["tag"],
                            "scaled": False,
                        }
                    pos["trail_high"] = max(pos["trail_high"], float(highs[i]))
                elif target_hit:
                    if not scaled:
                        exit_row = {
                            "entry_idx": pos["entry_idx"], "exit_idx": i,
                            "entry_at": str(dates.iloc[pos["entry_idx"]]),
                            "exit_at": str(dates.iloc[i]),
                            "entry": pos["entry"], "exit": pos["target1"],
                            "ret_pct": _blend_ret(
                                pos["entry"], [(1.0, pos["target1"])], per_side,
                            ),
                            "reason": "take_profit", "tag": pos["tag"],
                            "scaled": False,
                        }
                    else:
                        pos["first_done"] = True
                        pos["exits"] = [(first_fraction, pos["target1"])]
                        # runner stop: break-even after costs, then trail
                        pos["stop"] = max(pos["stop"], pos["breakeven"])
                        pos["trail_high"] = pos["highest"]
            else:
                # runner: trailing stop (never below break-even) or second target
                trail_stop = pos["trail_high"] - pos["stop_dist"]
                if trail_stop > pos["stop"]:
                    pos["stop"] = max(trail_stop, pos["breakeven"])
                stop_hit = lows[i] <= pos["stop"]
                second_hit = highs[i] >= pos["target2"]
                if stop_hit:
                    reason, price = "trailing_stop", pos["stop"]
                elif second_hit:
                    reason, price = "second_target", pos["target2"]
                else:
                    reason, price = "", 0.0
                if reason:
                    exits = pos["exits"] + [(1.0 - first_fraction, price)]
                    exit_row = {
                        "entry_idx": pos["entry_idx"], "exit_idx": i,
                        "entry_at": str(dates.iloc[pos["entry_idx"]]),
                        "exit_at": str(dates.iloc[i]),
                        "entry": pos["entry"], "exit": price,
                        "ret_pct": _blend_ret(pos["entry"], exits, per_side),
                        "reason": reason, "tag": pos["tag"],
                        "scaled": True,
                        "first_price": pos["target1"],
                        "runner_price": price,
                        "runner_fraction": 1.0 - first_fraction,
                    }
                pos["trail_high"] = max(pos["trail_high"], float(highs[i]))
            if exit_row is not None:
                trades.append(exit_row)
                last_exit_idx = i
                last_exit_tag = pos["tag"]
                busy_until = i
                pos = None
            continue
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
                float(cooldown_candles),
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
        entry = float(opens[i])
        target_dist_pct = (target_atr * a) / entry * 100.0
        if require_edge and target_dist_pct <= round_trip * 100.0:
            continue
        stop_dist = stop_atr * a
        pos = {
            "entry_idx": i,
            "entry": entry,
            "stop": float(entry - stop_dist),
            "stop_dist": float(stop_dist),
            "target1": float(entry + target_atr * a),
            "target2": float(entry + second_multiple * target_atr * a),
            "breakeven": float(entry * (1.0 + round_trip)),
            "tag": tag,
            "first_done": False,
            "exits": [],
            "highest": float(highs[i]),
            "trail_high": float(highs[i]),
        }
    return trades


def _best_on_selection(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Winner on selection: positive expectancy, closest to the targets.

    Same spirit as Block 38, now per symbol. Win rate alone never wins:
    a row must have a positive expectancy to qualify at all.
    """
    positives = [r for r in rows if (r.get("expectancy_pct") or 0) > 0]

    def gap(r: dict[str, Any]) -> float:
        return (
            (85.0 - (r.get("win_rate_pct") or 0))
            + 100.0 * abs((r.get("win_loss_ratio") or 0) - 0.76)
            - (r.get("expectancy_pct") or 0)
        )

    if positives:
        return min(positives, key=gap)
    return None


def _grid(
    frame: pd.DataFrame,
    signals: pd.Series,
    *,
    symbol: str,
    scaled: bool,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for t_mult in TARGET_MULTS:
        for s_mult in STOP_MULTS:
            trades = simulate_scaled(
                frame, signals, symbol=symbol,
                target_atr=float(t_mult), stop_atr=float(s_mult),
                scaled=scaled,
            )
            row = summarize(trades)
            row.update({"target_atr": float(t_mult), "stop_atr": float(s_mult)})
            rows.append(row)
    return rows


def _on_period(
    frame: pd.DataFrame,
    signals: pd.Series,
    *,
    symbol: str,
    target_atr: float,
    stop_atr: float,
    scaled: bool,
    verification: bool,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    mask = (frame["date"] >= SEL_END).to_numpy() if verification else (frame["date"] < SEL_END).to_numpy()
    sub = frame[mask].reset_index(drop=True)
    sub_sig = signals[mask].reset_index(drop=True)
    trades = simulate_scaled(
        sub, sub_sig, symbol=symbol,
        target_atr=target_atr, stop_atr=stop_atr, scaled=scaled,
    )
    row = summarize(trades)
    row.update({"target_atr": target_atr, "stop_atr": stop_atr})
    return row, trades


def run_block39() -> dict[str, Any]:
    """Before/after per symbol, on the Block 38 periods. Real data only."""
    declaration = (
        json.loads(DECLARATION_PATH.read_text(encoding="utf-8"))
        if DECLARATION_PATH.exists() else {}
    )
    per_symbol: dict[str, Any] = {}
    for symbol in SYMBOLS_COSTS:
        info = SYMBOLS_COSTS[symbol]
        entry: dict[str, Any] = {
            "round_trip_pct": info["round_trip_pct"],
            "fee_pct_per_side": info["fee_pct_per_side"],
            "slippage_pct_per_side": info["slippage_pct_per_side"],
            "cost_source": info["source"],
            "data_source": info["data"],
            "available": False,
        }
        try:
            frame = load_symbol_frame(symbol)
        except Exception as exc:  # noqa: BLE001 - declared, never invented
            entry["reason"] = f"dati non disponibili: {type(exc).__name__}: {exc}"[:240]
            per_symbol[symbol] = entry
            continue
        frame = frame.copy()
        if "volume" not in frame.columns:
            frame["volume"] = 1.0
        signals = signal_series(frame, require_volume=requires_volume(symbol))
        entry.update({
            "available": True,
            "candles": int(len(frame)),
            "first": str(frame["date"].iloc[0].date()),
            "last": str(frame["date"].iloc[-1].date()),
            "signals_total": int(signals.sum()),
            "volume_filter_used": requires_volume(symbol),
        })
        sel_frame = frame[(frame["date"] < SEL_END).to_numpy()].reset_index(drop=True)
        sel_sig = signals[(frame["date"] < SEL_END).to_numpy()].reset_index(drop=True)
        ver_frame = frame[(frame["date"] >= SEL_END).to_numpy()].reset_index(drop=True)
        entry["selection_candles"] = int(len(sel_frame))
        entry["verification_candles"] = int(len(ver_frame))

        for label, scaled in (("before", False), ("after", True)):
            grid = _grid(sel_frame, sel_sig, symbol=symbol, scaled=scaled)
            best = _best_on_selection(grid)
            block: dict[str, Any] = {"grid_selection": grid, "scaled": scaled}
            if best is None:
                block["best_selection"] = None
                block["best_verification"] = None
                block["euro_table_verification"] = []
                block["note"] = (
                    "nessuna configurazione con atteso positivo in prova: "
                    "un win rate alto con atteso negativo non è una vittoria"
                )
            else:
                block["best_selection"] = best
                ver_row, ver_trades = _on_period(
                    frame, signals, symbol=symbol,
                    target_atr=float(best["target_atr"]),
                    stop_atr=float(best["stop_atr"]),
                    scaled=scaled, verification=True,
                )
                block["best_verification"] = ver_row
                block["euro_table_verification"] = euro_table(ver_trades)
                block["verification_trades"] = len(ver_trades)
            entry[label] = block
        per_symbol[symbol] = entry

    def _targets_met(row: dict[str, Any] | None) -> bool:
        if not row:
            return False
        return bool(
            (row.get("win_rate_pct") or 0) >= 85.0
            and (row.get("win_loss_ratio") or 0) >= 0.76
            and (row.get("expectancy_pct") or 0) > 0
        )

    btc = per_symbol.get("BTC/USD") or {}
    after_ver = ((btc.get("after") or {}).get("best_verification") or {})
    before_ver = ((btc.get("before") or {}).get("best_verification") or {})
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "declaration": declaration,
        "selection_period": {"from": "2019-01-01", "to": "2023-12-31"},
        "verification_period": {"from": "2024-01-01", "to": "2026-06-01"},
        "entry_rule": "next candle open after the signal candle; never the signal close",
        "scaling_rule": declaration.get("scaling_rule"),
        "per_symbol": per_symbol,
        "btc_before_verification": before_ver,
        "btc_after_verification": after_ver,
        "objective_85_reached": _targets_met(after_ver),
        "objective_85_reached_before": _targets_met(before_ver),
        "note": (
            "Paper study on real candles. Past simulation, no promise of return. "
            "Costs per symbol are declared assumptions except BTC (Block 38 paper assumption)."
        ),
    }


def write_reports(result: dict[str, Any]) -> dict[str, Any]:
    REPORT_JSON.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON.write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    lines = [
        "# Block 39 scaling-out study (paper)",
        "",
        "Before/after on the same selection (2019-2023) and verification "
        "(2024-2026) periods. Half at the first target, the runner trails "
        "from break-even or closes at twice the first-target distance.",
        "",
        "| symbol | round trip % | when | n | win % | avg win % | avg loss % | ratio | expectancy % | max DD % |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for symbol, entry in result["per_symbol"].items():
        if not entry.get("available"):
            lines.append(f"| {symbol} | {entry.get('round_trip_pct')} | dati non disponibili | | | | | | | |")
            continue
        for when in ("before", "after"):
            block = entry.get(when) or {}
            ver = block.get("best_verification") or {}
            sel = block.get("best_selection") or {}
            for tag, row in (("sel", sel), ("ver", ver)):
                if not row:
                    continue
                lines.append(
                    f"| {symbol} | {entry['round_trip_pct']} | {when} {tag} "
                    f"T{row.get('target_atr')}/S{row.get('stop_atr')} | {row.get('n')} | "
                    f"{row.get('win_rate_pct')} | {row.get('avg_win_pct')} | "
                    f"{row.get('avg_loss_pct')} | {row.get('win_loss_ratio')} | "
                    f"{row.get('expectancy_pct')} | {row.get('max_drawdown_pct')} |"
                )
    lines += [
        "",
        f"Objective 85% / ratio 0.76 / positive expectancy on verification: "
        f"{'reached' if result['objective_85_reached'] else 'NOT reached'}.",
        "",
        "## Euro table (BTC verification, 1% risk, 100 trades, scaled exit)",
        "",
        "| start | left |",
        "|---|---|",
    ]
    btc = result["per_symbol"].get("BTC/USD") or {}
    for row in ((btc.get("after") or {}).get("euro_table_verification") or []):
        lines.append(f"| {row['balance_eur']} EUR | {row['left_eur']} EUR |")
    lines.append("")
    lines.append(result["note"])
    REPORT_MD.write_text("\n".join(lines), encoding="utf-8")
    return {"json": str(REPORT_JSON), "md": str(REPORT_MD)}


def declaration_payload() -> dict[str, Any]:
    if DECLARATION_PATH.exists():
        return json.loads(DECLARATION_PATH.read_text(encoding="utf-8"))
    return {}
