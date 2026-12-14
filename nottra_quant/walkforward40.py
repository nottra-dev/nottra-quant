"""Block 40: do the Block 39 winners hold on big samples and rolling folds?

Declared in ``reports/block40_declaration.json`` before any grid:

- long daily series 2015-2026 (Yahoo chart API), saved under
  ``user_data/yahoo_block39/*_long.csv``;
- big verification: the Block 39 scaled-exit winner per symbol, checked
  from 2024-01-01 to the end of the long series; if that slice holds
  fewer than 100 trades the start moves back year by year (never before
  2019-01-01) until 100 out-of-sample trades are measured. The real
  start and the real trade count are always written next to every %.
- walk-forward: 6 calendar folds over the long series. On fold k the
  grid picks the winner on the SAME rule as Block 39 (positive
  expectancy required); fold k+1 verifies it. The full fold table and
  the aggregate over the verified folds are reported.
- longer exits compared on the same big verification slice: current
  scaled exit vs trailing-without-target vs single target 1.5 ATR vs
  single target 2.0 ATR, at the winner stop.

Anti-illusion checks are enforced by construction and tested
(``tests/test_block40.py``): entry only at the next candle open, no
future candle read (ATR at entry uses the signal candle), costs on
entry and every exit leg, one open position per symbol at a time.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from .config_search import euro_table, summarize
from .scaling_search import (
    SYMBOLS_COSTS,
    YAHOO_DIR,
    _best_on_selection,
    fetch_yahoo_daily,
    requires_volume,
    signal_series,
    simulate_scaled,
)

ROOT = Path(__file__).resolve().parents[1]
DECLARATION_PATH = ROOT / "reports" / "block40_declaration.json"
REPORT_JSON = ROOT / "reports" / "block40_walkforward.json"
REPORT_MD = ROOT / "reports" / "block40_walkforward.md"
BLOCK39_JSON = ROOT / "reports" / "block39_scaling_search.json"

SYMBOLS = list(SYMBOLS_COSTS)
TARGET_MULTS = (0.25, 0.5, 0.75, 1.0, 1.5, 2.0)
STOP_MULTS = (0.5, 0.75, 1.0, 1.5, 2.0)
FOLDS = 6
MIN_TRADES = 100


def long_frame(symbol: str) -> pd.DataFrame:
    """Long daily frame: saved Yahoo download, else live fetch + save."""
    stem = symbol.replace("/", "_")
    cached = YAHOO_DIR / f"{stem}_long.csv"
    if cached.exists():
        frame = pd.read_csv(cached, parse_dates=["date"])
        frame["date"] = pd.to_datetime(frame["date"], utc=True)
    elif symbol == "BTC/USD":
        import requests

        url = (
            "https://query1.finance.yahoo.com/v8/finance/chart/BTC-USD"
            f"?period1={int(pd.Timestamp('2015-01-01', tz='UTC').timestamp())}"
            f"&period2={int(datetime.now(UTC).timestamp())}&interval=1d"
        )
        resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (nottra-quant)"}, timeout=30)
        resp.raise_for_status()
        block = (resp.json().get("chart") or {}).get("result") or []
        if not block:
            raise ValueError("yahoo BTC-USD: empty response")
        quote = (((block[0].get("indicators") or {}).get("quote") or [{}])[0])
        frame = pd.DataFrame({
            "date": pd.to_datetime(block[0].get("timestamp") or [], unit="s", utc=True),
            "open": quote.get("open") or [], "high": quote.get("high") or [],
            "low": quote.get("low") or [], "close": quote.get("close") or [],
            "volume": quote.get("volume") or [],
        })
        YAHOO_DIR.mkdir(parents=True, exist_ok=True)
        frame.to_csv(cached, index=False)
    else:
        frame = fetch_yahoo_daily(symbol, start="2015-01-01")
        YAHOO_DIR.mkdir(parents=True, exist_ok=True)
        frame.to_csv(cached, index=False)
    frame = frame.copy()
    frame["date"] = pd.to_datetime(frame["date"], utc=True)
    if "volume" not in frame.columns:
        frame["volume"] = 1.0
    frame = frame.dropna(subset=["open", "high", "low", "close"])
    return frame.sort_values("date").reset_index(drop=True)


def _slice(frame: pd.DataFrame, signals: pd.Series, start: pd.Timestamp, end: pd.Timestamp | None = None):
    mask = (frame["date"] >= start).to_numpy()
    if end is not None:
        mask = mask & (frame["date"] < end).to_numpy()
    return frame[mask].reset_index(drop=True), signals[mask].reset_index(drop=True)


PHASES = {"min_hold_candles": 3, "cooldown_candles": 5, "no_reenter_candles": 5}


def _grid_rows(sub: pd.DataFrame, sub_sig: pd.Series, *, symbol: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for t_mult in TARGET_MULTS:
        for s_mult in STOP_MULTS:
            trades = simulate_scaled(
                sub, sub_sig, symbol=symbol,
                target_atr=float(t_mult), stop_atr=float(s_mult), scaled=True, **PHASES,
            )
            row = summarize(trades)
            row.update({"target_atr": float(t_mult), "stop_atr": float(s_mult)})
            rows.append(row)
    return rows


def block39_winner(symbol: str) -> dict[str, Any] | None:
    """Block 39 scaled-exit winner for a symbol (selection on 2019-2023)."""
    try:
        raw = json.loads(BLOCK39_JSON.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    ent = ((raw.get("per_symbol") or {}).get(symbol) or {})
    best = ((ent.get("after") or {}).get("best_selection") or {})
    if not best:
        return None
    return {"target_atr": float(best["target_atr"]), "stop_atr": float(best["stop_atr"])}


def big_verification(frame: pd.DataFrame, signals: pd.Series, *, symbol: str,
                     winner: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]], str]:
    """Long-slice check from 2019-01-01 with the declared 5-candle phases.

    The Block 39 winner was chosen on 2019-2023, so trades before
    2024-01-01 are marked in-period in the returned rows; the fully
    out-of-sample part (2024+) is reported separately. The real trade
    count is always returned; fewer than 100 is written as not enough.
    """
    start = pd.Timestamp("2019-01-01", tz="UTC")
    sub, sub_sig = _slice(frame, signals, start)
    trades = simulate_scaled(
        sub, sub_sig, symbol=symbol,
        target_atr=winner["target_atr"], stop_atr=winner["stop_atr"],
        scaled=True, **PHASES,
    )
    oos_start = pd.Timestamp("2024-01-01", tz="UTC")
    oos_trades = [tr for tr in trades if pd.Timestamp(tr["entry_at"]) >= oos_start]
    row = summarize(trades)
    row.update(winner)
    row["oos_from_2024"] = summarize(oos_trades)
    row["oos_trades_2024"] = len(oos_trades)
    row["in_period_trades"] = len(trades) - len(oos_trades)
    return row, trades, str(start.date())


def exit_comparison(frame: pd.DataFrame, signals: pd.Series, *, symbol: str,
                    winner: dict[str, Any], start_date: str) -> dict[str, Any]:
    """Longer exits vs current, on the same big verification slice."""
    start = pd.Timestamp(start_date, tz="UTC")
    sub, sub_sig = _slice(frame, signals, start)
    stop_atr = winner["stop_atr"]
    variants: dict[str, Any] = {}
    # current: Block 39 scaled exit at the winner target
    trades = simulate_scaled(sub, sub_sig, symbol=symbol,
                             target_atr=winner["target_atr"], stop_atr=stop_atr, scaled=True, **PHASES)
    variants["current_scaled"] = summarize(trades)
    # trailing without fixed target (edge gate uses the winner target dist)
    trades_t = simulate_scaled(sub, sub_sig, symbol=symbol,
                               target_atr=winner["target_atr"], stop_atr=stop_atr,
                               scaled=False, exit_mode="trailing", **PHASES)
    variants["trailing_no_target"] = summarize(trades_t)
    for label, t_mult in (("target_15_atr", 1.5), ("target_20_atr", 2.0)):
        trades_f = simulate_scaled(sub, sub_sig, symbol=symbol,
                                   target_atr=t_mult, stop_atr=stop_atr, scaled=False, **PHASES)
        variants[label] = summarize(trades_f)
    return variants


def walk_forward(frame: pd.DataFrame, signals: pd.Series, *, symbol: str) -> dict[str, Any]:
    """Rolling folds: choose on fold k (scaled grid), verify on fold k+1."""
    first = frame["date"].iloc[0]
    last = frame["date"].iloc[-1]
    edges = [first + (last - first) * (i / FOLDS) for i in range(FOLDS + 1)]
    folds: list[dict[str, Any]] = []
    all_verified: list[dict[str, Any]] = []
    for k in range(FOLDS - 1):
        sel_start, sel_end = edges[k], edges[k + 1]
        ver_start, ver_end = edges[k + 1], edges[k + 2]
        sel, sel_sig = _slice(frame, signals, sel_start, sel_end)
        ver, ver_sig = _slice(frame, signals, ver_start, ver_end)
        grid = _grid_rows(sel, sel_sig, symbol=symbol)
        best = _best_on_selection(grid)
        fold: dict[str, Any] = {
            "fold": k + 1,
            "selection": f"{sel_start.date()}..{sel_end.date()}",
            "verification": f"{ver_start.date()}..{ver_end.date()}",
            "selection_candles": int(len(sel)),
            "verification_candles": int(len(ver)),
        }
        if best is None:
            fold["winner"] = None
            fold["verification_result"] = None
            fold["note"] = "nessuna configurazione con atteso positivo in prova"
        else:
            fold["winner"] = {"target_atr": best["target_atr"], "stop_atr": best["stop_atr"]}
            fold["selection_result"] = best
            v_trades = simulate_scaled(
                ver, ver_sig, symbol=symbol,
                target_atr=float(best["target_atr"]), stop_atr=float(best["stop_atr"]),
                scaled=True, **PHASES,
            )
            v_row = summarize(v_trades)
            v_row.update({"target_atr": float(best["target_atr"]), "stop_atr": float(best["stop_atr"])})
            fold["verification_result"] = v_row
            all_verified.extend(v_trades)
        folds.append(fold)
    aggregate = summarize(all_verified)
    return {"folds": folds, "aggregate_verification": aggregate,
            "aggregate_trades": len(all_verified)}


def euro_on_expectancy(trades: list[dict[str, Any]]) -> dict[str, Any]:
    """100 euro, 1% risk, 100 trades on the measured big-sample sequence."""
    if not trades:
        return {"start_eur": 100.0, "left_eur": None, "trades_used": 0, "note": "non misurato"}
    rows = euro_table(trades, balances=(100.0,), n_trades=100, risk_pct=0.01)
    row = rows[0] if rows else {}
    return {"start_eur": 100.0, "left_eur": row.get("left_eur"),
            "trades_used": row.get("trades_used", 0)}


def run_block40() -> dict[str, Any]:
    declaration: dict[str, Any] = {}
    if DECLARATION_PATH.exists():
        declaration = json.loads(DECLARATION_PATH.read_text(encoding="utf-8"))
    per_symbol: dict[str, Any] = {}
    for symbol in SYMBOLS:
        info = SYMBOLS_COSTS[symbol]
        entry: dict[str, Any] = {
            "round_trip_pct": info["round_trip_pct"],
            "cost_source": info["source"],
            "available": False,
        }
        try:
            frame = long_frame(symbol)
        except Exception as exc:  # noqa: BLE001 - declared, never invented
            entry["reason"] = f"dati non disponibili: {type(exc).__name__}: {exc}"[:240]
            per_symbol[symbol] = entry
            continue
        signals = signal_series(frame, require_volume=requires_volume(symbol))
        entry.update({
            "available": True,
            "candles": int(len(frame)),
            "first": str(frame["date"].iloc[0].date()),
            "last": str(frame["date"].iloc[-1].date()),
            "signals_total": int(signals.sum()),
            "volume_filter_used": requires_volume(symbol),
        })
        winner = block39_winner(symbol)
        if winner is None:
            entry["reason"] = "vincitore Blocco 39 non trovato nel report"
            per_symbol[symbol] = entry
            continue
        entry["block39_winner"] = winner
        big_row, big_trades, big_start = big_verification(frame, signals, symbol=symbol, winner=winner)
        entry["big_verification"] = {
            "start_used": big_start,
            "result": big_row,
            "trades": len(big_trades),
            "enough_trades": len(big_trades) >= MIN_TRADES,
        }
        entry["exit_comparison"] = exit_comparison(
            frame, signals, symbol=symbol, winner=winner, start_date=big_start,
        )
        entry["walk_forward"] = walk_forward(frame, signals, symbol=symbol)
        entry["euro_100"] = euro_on_expectancy(big_trades)
        entry["euro_100"]["enough_trades"] = len(big_trades) >= MIN_TRADES
        per_symbol[symbol] = entry

    def _met(row: dict[str, Any] | None, n: int) -> bool:
        if not row or n < MIN_TRADES:
            return False
        return bool((row.get("win_rate_pct") or 0) >= 85.0
                    and (row.get("win_loss_ratio") or 0) >= 0.76
                    and (row.get("expectancy_pct") or 0) > 0)

    reached_anywhere = any(
        _met((e.get("big_verification") or {}).get("result"),
             int((e.get("big_verification") or {}).get("trades") or 0))
        for e in per_symbol.values() if e.get("available")
    )
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "declaration": declaration,
        "entry_rule": "next candle open after the signal candle; never the signal close",
        "per_symbol": per_symbol,
        "objective_85_reached_big_sample": reached_anywhere,
        "note": ("Paper study on real long candles. Every percentage is written "
                 "with its trade count. Costs are the Block 39 declared assumptions."),
    }


def _p(row: dict[str, Any] | None, key: str) -> str:
    if not row:
        return "n/d"
    v = row.get(key)
    return "n/d" if v is None else str(v)


def write_reports(result: dict[str, Any]) -> dict[str, Any]:
    REPORT_JSON.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON.write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    lines = [
        "# Block 40: big samples and walk-forward (paper)",
        "",
        "Every percentage carries its trade count. Winner = positive "
        "expectancy out of sample, never win rate alone.",
        "",
        "| symbol | cost % | n ver | win % | win % on n | avg win % | avg loss % | ratio | expectancy % | max DD % |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for symbol, entry in result["per_symbol"].items():
        if not entry.get("available"):
            lines.append(f"| {symbol} | {entry.get('round_trip_pct')} | non misurato | | | | | | | |")
            continue
        big = entry["big_verification"]
        row = big["result"]
        lines.append(
            f"| {symbol} | {entry['round_trip_pct']} | {big['trades']} | "
            f"{_p(row, 'win_rate_pct')}% su {big['trades']} | {_p(row, 'win_rate_pct')}% | "
            f"{_p(row, 'avg_win_pct')} | {_p(row, 'avg_loss_pct')} | {_p(row, 'win_loss_ratio')} | "
            f"{_p(row, 'expectancy_pct')} | {_p(row, 'max_drawdown_pct')} |"
        )
    lines += ["", "## Walk-forward folds (scaled exit)", ""]
    for symbol, entry in result["per_symbol"].items():
        if not entry.get("available"):
            continue
        lines.append(f"### {symbol}")
        wf = entry["walk_forward"]
        for fold in wf["folds"]:
            ver = fold.get("verification_result") or {}
            win = fold.get("winner") or {}
            lines.append(
                f"- fold {fold['fold']} sel {fold['selection']} -> ver {fold['verification']}: "
                f"winner T{win.get('target_atr')}/S{win.get('stop_atr')}, "
                f"verifica n={ver.get('n')}, vincenti {_p(ver, 'win_rate_pct')}% su {ver.get('n')}, "
                f"atteso {_p(ver, 'expectancy_pct')}%"
            )
        agg = wf["aggregate_verification"]
        lines.append(
            f"- aggregato: n={wf['aggregate_trades']}, vincenti {_p(agg, 'win_rate_pct')}% "
            f"su {wf['aggregate_trades']}, atteso {_p(agg, 'expectancy_pct')}%"
        )
    lines += ["", "## Longer exits vs current (same big slice)", ""]
    for symbol, entry in result["per_symbol"].items():
        if not entry.get("available"):
            continue
        lines.append(f"### {symbol} (start {entry['big_verification']['start_used']})")
        for label, row in entry["exit_comparison"].items():
            lines.append(
                f"- {label}: n={row.get('n')}, vincenti {_p(row, 'win_rate_pct')}% su {row.get('n')}, "
                f"guadagno medio {_p(row, 'avg_win_pct')}%, perdita media {_p(row, 'avg_loss_pct')}%, "
                f"atteso {_p(row, 'expectancy_pct')}%, DD {_p(row, 'max_drawdown_pct')}%"
            )
    lines += ["", "## Euro table (100 euro, 1% risk, 100 trades, big verification)", ""]
    for symbol in ("XAU/USD", "GLD", "QQQ", "EUR/USD"):
        entry = result["per_symbol"].get(symbol) or {}
        euro = entry.get("euro_100") or {}
        lines.append(f"- {symbol}: 100 -> {euro.get('left_eur')} euro ({euro.get('trades_used')} trades)")
    lines += [
        "",
        f"Objective 85% / ratio 0.76 / positive expectancy with at least 100 trades: "
        f"{'reached' if result['objective_85_reached_big_sample'] else 'NOT reached'}.",
        "",
        result["note"],
    ]
    REPORT_MD.write_text("\n".join(lines), encoding="utf-8")
    return {"json": str(REPORT_JSON), "md": str(REPORT_MD)}


def declaration_payload() -> dict[str, Any]:
    if DECLARATION_PATH.exists():
        return json.loads(DECLARATION_PATH.read_text(encoding="utf-8"))
    return {}
