"""Block 41: the five Block-40 positive-expectancy symbols as one portfolio.

Rules were declared in ``reports/block41_declaration.json`` before any
measurement: 1% risk per trade (risk units = ret_pct / |avg_loss_pct|
of the symbol, the same convention as Block 38/40 ``summarize``), at
most one open position per symbol, at most 3 open positions in total,
at most one open position among symbols whose selection-window daily
return correlation is >= 0.6 (they count as one position), and no new
entry while the closed-trade equity drawdown is >= 10%.

Walk-forward trades come from Block 40: per fold the scaled grid picks
the winner on the selection window, the next fold verifies it. The
portfolio layer only accepts/rejects those verified trades in entry
order. The 50/50 benchmark (SPY/TLT, monthly rebalance) runs on the
same verification window. Paper only; no return is promised.
"""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from .config_search import euro_table, summarize
from .scaling_search import (
    YAHOO_DIR,
    _best_on_selection,
    requires_volume,
    signal_series,
    simulate_scaled,
)
from .walkforward40 import FOLDS, PHASES, _grid_rows, _slice, long_frame

ROOT = Path(__file__).resolve().parents[1]
DECLARATION_PATH = ROOT / "reports" / "block41_declaration.json"
REPORT_JSON = ROOT / "reports" / "block41_portfolio.json"
REPORT_MD = ROOT / "reports" / "block41_portfolio.md"

SYMBOLS = ["BTC/USD", "XAU/USD", "QQQ", "EUR/USD", "GLD"]
RISK_PCT = 0.01
MAX_OPEN_PER_SYMBOL = 1
MAX_OPEN_TOTAL = 3
MAX_OPEN_PER_GROUP = 1
CORR_THRESHOLD = 0.6
DD_STOP_PCT = 10.0


def daily_returns(frame: pd.DataFrame) -> pd.Series:
    """Close-to-close returns indexed by calendar day (UTC normalized)."""
    day = pd.to_datetime(frame["date"], utc=True).dt.normalize()
    closes = pd.Series(frame["close"].astype(float).to_numpy(), index=day.to_numpy())
    closes = closes[~closes.index.duplicated(keep="last")]
    return closes.pct_change()


def correlation_matrix(returns: dict[str, pd.Series]) -> pd.DataFrame:
    """Pearson correlation on pairwise-aligned daily returns."""
    frame = pd.DataFrame(returns)
    return frame.corr(min_periods=20)


def grouped_pairs(matrix: pd.DataFrame, threshold: float = CORR_THRESHOLD) -> list[list[str]]:
    """Pairs (a, b) whose measured correlation reaches the threshold."""
    pairs: list[list[str]] = []
    cols = list(matrix.columns)
    for i, a in enumerate(cols):
        for b in cols[i + 1:]:
            value = matrix.loc[a, b]
            if value is not None and not (isinstance(value, float) and math.isnan(value)) and float(value) >= threshold:
                pairs.append([a, b])
    return pairs


def ret_to_risk_units(ret_pct: float, avg_loss_pct: float | None) -> float:
    """Return expressed in risk units (a full average loss = -1 unit)."""
    if not avg_loss_pct:
        return 0.0
    return float(ret_pct) / abs(float(avg_loss_pct))


def equity_curve(trades: list[dict[str, Any]], risk_pct: float = RISK_PCT) -> list[dict[str, Any]]:
    """Closed-trade equity in exit order, starting at 1.0."""
    points = [{"at": None, "equity": 1.0}]
    equity = 1.0
    for tr in sorted(trades, key=lambda t: (str(t.get("exit_at")), str(t.get("entry_at")))):
        equity *= 1.0 + risk_pct * float(tr.get("risk_units") or 0.0)
        points.append({"at": str(tr.get("exit_at")), "equity": round(equity, 6)})
    return points


def current_drawdown_pct(trades: list[dict[str, Any]], risk_pct: float = RISK_PCT) -> float:
    """Drawdown of the closed-trade equity curve at this moment (percent)."""
    equity = 1.0
    peak = 1.0
    for tr in sorted(trades, key=lambda t: (str(t.get("exit_at")), str(t.get("entry_at")))):
        equity *= 1.0 + risk_pct * float(tr.get("risk_units") or 0.0)
        peak = max(peak, equity)
    return ((peak - equity) / peak * 100.0) if peak else 0.0


def apply_portfolio_rules(
    candidates: list[dict[str, Any]],
    *,
    corr_by_fold: dict[int, pd.DataFrame],
    fold_of: dict[int, int] | None = None,
    default_fold: int = 0,
    max_open_total: int = MAX_OPEN_TOTAL,
    max_open_per_symbol: int = MAX_OPEN_PER_SYMBOL,
    corr_threshold: float = CORR_THRESHOLD,
    dd_stop_pct: float = DD_STOP_PCT,
    risk_pct: float = RISK_PCT,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Accept trades in entry order under the declared portfolio rules.

    A trade is rejected when: too many positions already open, the same
    symbol is already open, a correlated symbol (selection-window
    correlation >= threshold) is already open, or the closed-trade
    drawdown is at/over the declared stop. Returns (accepted, rejected
    with reasons). Candidate ids are list positions unless ``cid`` set.
    """
    ordered = sorted(enumerate(candidates), key=lambda p: (str(p[1].get("entry_at")), str(p[1].get("exit_at"))))
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for cid, tr in ordered:
        entry_at = str(tr.get("entry_at"))
        open_trades = [t for t in accepted if str(t.get("exit_at")) > entry_at]
        reason = ""
        symbol = str(tr.get("symbol"))
        if len(open_trades) >= max_open_total:
            reason = "max_open_total"
        elif sum(1 for t in open_trades if str(t.get("symbol")) == symbol) >= max_open_per_symbol:
            reason = "max_open_per_symbol"
        else:
            fold = (fold_of or {}).get(cid, default_fold)
            matrix = corr_by_fold.get(fold)
            if matrix is not None:
                for other in open_trades:
                    osym = str(other.get("symbol"))
                    if osym == symbol or osym not in matrix.columns or symbol not in matrix.columns:
                        continue
                    value = matrix.loc[osym, symbol]
                    if value is not None and not (isinstance(value, float) and math.isnan(value)) and float(value) >= corr_threshold:
                        reason = f"correlated_open:{osym}({float(value):.3f})"
                        break
            if not reason:
                closed_before = [t for t in accepted if str(t.get("exit_at")) <= entry_at]
                if current_drawdown_pct(closed_before, risk_pct) >= dd_stop_pct:
                    reason = "drawdown_stop"
        row = dict(tr)
        row.setdefault("cid", cid)
        if reason:
            row["reject_reason"] = reason
            rejected.append(row)
        else:
            accepted.append(row)
    return accepted, rejected


def _tlt_frame() -> pd.DataFrame:
    """TLT daily closes from Yahoo, cached under yahoo_block39."""
    cached = YAHOO_DIR / "TLT_long.csv"
    if cached.exists():
        frame = pd.read_csv(cached, parse_dates=["date"])
        frame["date"] = pd.to_datetime(frame["date"], utc=True)
        return frame.dropna(subset=["close"]).sort_values("date").reset_index(drop=True)
    import requests

    begin = int(pd.Timestamp("2015-01-01", tz="UTC").timestamp())
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/TLT"
        f"?period1={begin}&period2={int(datetime.now(UTC).timestamp())}&interval=1d"
    )
    resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (nottra-quant)"}, timeout=30)
    resp.raise_for_status()
    block = (resp.json().get("chart") or {}).get("result") or []
    if not block:
        raise ValueError("yahoo TLT: empty response")
    quote = ((block[0].get("indicators") or {}).get("quote") or [{}])[0]
    frame = pd.DataFrame({
        "date": pd.to_datetime(block[0].get("timestamp") or [], unit="s", utc=True),
        "open": quote.get("open") or [], "high": quote.get("high") or [],
        "low": quote.get("low") or [], "close": quote.get("close") or [],
        "volume": quote.get("volume") or [],
    }).dropna(subset=["close"]).sort_values("date").reset_index(drop=True)
    YAHOO_DIR.mkdir(parents=True, exist_ok=True)
    frame.to_csv(cached, index=False)
    return frame


def benchmark_5050(spy: pd.Series, tlt: pd.Series, *, start: pd.Timestamp, end: pd.Timestamp) -> dict[str, Any]:
    """50/50 SPY/TLT, monthly rebalance on the first common day of a month."""
    def _day_series(s: pd.Series) -> pd.Series:
        idx = pd.to_datetime(s.index, utc=True).normalize()
        out = pd.Series(s.astype(float).to_numpy(), index=idx)
        return out[~out.index.duplicated(keep="last")]

    a, b = _day_series(spy), _day_series(tlt)
    common = a.index.intersection(b.index)
    common = common[(common >= start) & (common <= end)]
    if len(common) < 30:
        return {"available": False, "reason": "non misurato: serie comuni insufficienti"}
    pa = a.loc[common]
    pb = b.loc[common]
    equity = 100.0
    shares_a = shares_b = 0.0
    peak = equity
    max_dd = 0.0
    current_month = None
    curve: list[dict[str, Any]] = []
    for day in common:
        month = (day.year, day.month)
        if month != current_month:
            # rebalance at this day's close: 50/50 at today's prices
            equity = shares_a * float(pa.loc[day]) + shares_b * float(pb.loc[day]) if (shares_a or shares_b) else equity
            shares_a = 0.5 * equity / float(pa.loc[day])
            shares_b = 0.5 * equity / float(pb.loc[day])
            current_month = month
        equity = shares_a * float(pa.loc[day]) + shares_b * float(pb.loc[day])
        peak = max(peak, equity)
        max_dd = max(max_dd, (peak - equity) / peak if peak else 0.0)
        curve.append({"at": str(day.date()), "equity_eur": round(equity, 4)})
    return {
        "available": True,
        "start": str(common[0].date()),
        "end": str(common[-1].date()),
        "days": int(len(common)),
        "start_eur": 100.0,
        "end_eur": round(equity, 2),
        "return_pct": round((equity / 100.0 - 1.0) * 100.0, 2),
        "max_drawdown_pct": round(max_dd * 100.0, 2),
        "curve": curve[::max(1, len(curve) // 60)],
    }


def _portfolio_summary(accepted: list[dict[str, Any]]) -> dict[str, Any]:
    if not accepted:
        return {"n": 0, "win_rate_pct": None, "expectancy_risk_pct": None,
                "return_pct": None, "max_drawdown_pct": None}
    rets = [float(t["ret_pct"]) for t in accepted]
    units = [float(t["risk_units"]) for t in accepted]
    wins = [r for r in rets if r > 0]
    losses = [r for r in rets if r < 0]
    curve = equity_curve(accepted)
    peak = 1.0
    max_dd = 0.0
    for p in curve:
        peak = max(peak, p["equity"])
        max_dd = max(max_dd, (peak - p["equity"]) / peak if peak else 0.0)
    uw = [u for u in units if u > 0]
    ul = [u for u in units if u < 0]
    return {
        "n": len(accepted),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": round(len(wins) / len(rets) * 100.0, 2),
        "avg_win_pct": round(sum(wins) / len(wins), 4) if wins else None,
        "avg_loss_pct": round(sum(losses) / len(losses), 4) if losses else None,
        "win_loss_ratio_risk_units": round((sum(uw) / len(uw)) / abs(sum(ul) / len(ul)), 4) if uw and ul else None,
        "expectancy_risk_pct": round(sum(units) / len(units) * RISK_PCT * 100.0, 4),
        "return_pct": round((curve[-1]["equity"] - 1.0) * 100.0, 2),
        "max_drawdown_pct": round(max_dd * 100.0, 2),
    }


def run_block41() -> dict[str, Any]:
    declaration: dict[str, Any] = {}
    if DECLARATION_PATH.exists():
        declaration = json.loads(DECLARATION_PATH.read_text(encoding="utf-8"))

    frames: dict[str, pd.DataFrame] = {}
    signals: dict[str, pd.Series] = {}
    returns: dict[str, pd.Series] = {}
    availability: dict[str, Any] = {}
    for symbol in SYMBOLS:
        try:
            frame = long_frame(symbol)
        except Exception as exc:  # noqa: BLE001 - declared, never invented
            availability[symbol] = {"available": False, "reason": f"dati non disponibili: {type(exc).__name__}: {exc}"[:240]}
            continue
        frames[symbol] = frame
        signals[symbol] = signal_series(frame, require_volume=requires_volume(symbol))
        returns[symbol] = daily_returns(frame)
        availability[symbol] = {"available": True, "candles": int(len(frame)),
                                "first": str(frame["date"].iloc[0].date()),
                                "last": str(frame["date"].iloc[-1].date())}

    usable = [s for s in SYMBOLS if s in frames]
    cov: dict[str, Any] = {"available": False, "reason": "non misurato: simboli mancanti"}
    candidates: list[dict[str, Any]] = []
    candidate_fold: dict[int, int] = {}
    per_symbol_fold: dict[str, Any] = {}
    full_matrix: dict[str, Any] = {}
    corr_by_fold: dict[int, pd.DataFrame] = {}
    fold_windows: list[dict[str, str]] = []
    if len(usable) == len(SYMBOLS):
        first = min(frames[s]["date"].iloc[0] for s in usable)
        last = max(frames[s]["date"].iloc[-1] for s in usable)
        edges = [first + (last - first) * (i / FOLDS) for i in range(FOLDS + 1)]
        full_matrix = correlation_matrix(returns).round(4).to_dict()
        cand_by_symbol: dict[str, list[dict[str, Any]]] = {s: [] for s in SYMBOLS}
        all_verified_pre: dict[str, list[dict[str, Any]]] = {s: [] for s in SYMBOLS}
        for k in range(FOLDS - 1):
            sel_start, sel_end = edges[k], edges[k + 1]
            ver_start, ver_end = edges[k + 1], edges[k + 2]
            fold_windows.append({"fold": k + 1,
                                 "selection": f"{sel_start.date()}..{sel_end.date()}",
                                 "verification": f"{ver_start.date()}..{ver_end.date()}"})
            sel_returns = {s: r[(r.index >= sel_start.normalize()) & (r.index < sel_end.normalize())]
                           for s, r in returns.items()}
            corr_by_fold[k + 1] = correlation_matrix(sel_returns)
            per_symbol_fold[f"fold{k + 1}"] = {}
            for symbol in SYMBOLS:
                frame, sig = frames[symbol], signals[symbol]
                sel, sel_sig = _slice(frame, sig, sel_start, sel_end)
                ver, ver_sig = _slice(frame, sig, ver_start, ver_end)
                best = _best_on_selection(_grid_rows(sel, sel_sig, symbol=symbol))
                if best is None:
                    per_symbol_fold[f"fold{k + 1}"][symbol] = {"winner": None,
                        "note": "nessuna configurazione con atteso positivo in prova"}
                    continue
                v_trades = simulate_scaled(
                    ver, ver_sig, symbol=symbol,
                    target_atr=float(best["target_atr"]), stop_atr=float(best["stop_atr"]),
                    scaled=True, **PHASES)
                per_symbol_fold[f"fold{k + 1}"][symbol] = {
                    "winner": {"target_atr": float(best["target_atr"]), "stop_atr": float(best["stop_atr"])},
                    "verification_n": len(v_trades)}
                for t in v_trades:
                    row = dict(t)
                    row["symbol"] = symbol
                    cand_by_symbol[symbol].append(row)
                    all_verified_pre[symbol].append(row)
        avg_loss_by_symbol = {}
        for symbol in SYMBOLS:
            row = summarize(all_verified_pre[symbol])
            avg_loss_by_symbol[symbol] = row.get("avg_loss_pct")
        for symbol in SYMBOLS:
            for t in cand_by_symbol[symbol]:
                t["risk_units"] = round(ret_to_risk_units(float(t["ret_pct"]), avg_loss_by_symbol[symbol]), 6)
        # candidate order across folds/symbols; fold id by verification window
        ver_ranges = [(k + 1, edges[k + 1], edges[k + 2]) for k in range(FOLDS - 1)]
        for symbol in SYMBOLS:
            for t in cand_by_symbol[symbol]:
                entry_ts = pd.Timestamp(t["entry_at"])
                fold_id = next((fid for fid, s, e in ver_ranges if s <= entry_ts < e), FOLDS - 1)
                candidate_fold[len(candidates)] = fold_id
                candidates.append(t)
        cov = {"available": True, "first": str(first.date()), "last": str(last.date()),
               "folds": fold_windows}

    accepted, rejected = apply_portfolio_rules(
        candidates, corr_by_fold=corr_by_fold, fold_of=candidate_fold)
    summary = _portfolio_summary(accepted)
    curve = equity_curve(accepted) if accepted else []

    benchmark: dict[str, Any] = {"available": False, "reason": "non misurato"}
    if cov.get("available") and "SPY" not in frames:
        try:
            spy_frame = long_frame("SPY")
        except Exception:
            spy_frame = None
        try:
            tlt_frame = _tlt_frame()
        except Exception:
            tlt_frame = None
        if spy_frame is not None and tlt_frame is not None:
            start = pd.Timestamp(fold_windows[0]["verification"].split("..")[0], tz="UTC")
            end = max(frames[s]["date"].iloc[-1] for s in SYMBOLS)
            benchmark = benchmark_5050(
                spy_frame.set_index("date")["close"], tlt_frame.set_index("date")["close"],
                start=start, end=end)

    euro_rows = euro_table(accepted, balances=(100.0,), n_trades=100, risk_pct=RISK_PCT) if accepted else []
    euro_row = euro_rows[0] if euro_rows else {"balance_eur": 100.0, "left_eur": None, "trades_used": 0}
    dd = summary.get("max_drawdown_pct")
    euro = {
        "start_eur": 100.0,
        "risk_pct": RISK_PCT * 100.0,
        "trades_declared": 100,
        "left_eur": euro_row.get("left_eur"),
        "trades_used": euro_row.get("trades_used"),
        "measured_trades": summary.get("n"),
        "worst_case_eur": round(100.0 * (1.0 - dd / 100.0), 2) if dd is not None else None,
        "worst_case_note": "100 euro meno il drawdown massimo misurato del portafoglio" if dd is not None else "non misurato",
    }

    counts_by_symbol: dict[str, int] = {}
    for t in accepted:
        counts_by_symbol[str(t["symbol"])] = counts_by_symbol.get(str(t["symbol"]), 0) + 1
    reject_counts: dict[str, int] = {}
    for t in rejected:
        key = str(t.get("reject_reason", "")).split(":")[0]
        reject_counts[key] = reject_counts.get(key, 0) + 1

    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "declaration": declaration,
        "symbols": SYMBOLS,
        "availability": availability,
        "coverage": cov,
        "rules": {
            "risk_per_trade_pct": RISK_PCT * 100.0,
            "max_open_per_symbol": MAX_OPEN_PER_SYMBOL,
            "max_open_total": MAX_OPEN_TOTAL,
            "max_open_per_correlation_group": MAX_OPEN_PER_GROUP,
            "correlation_threshold": CORR_THRESHOLD,
            "drawdown_stop_pct": DD_STOP_PCT,
        },
        "correlation_full_period": full_matrix,
        "correlation_grouped_pairs_full_period": grouped_pairs(pd.DataFrame(correlation_matrix(returns))) if len(usable) == len(SYMBOLS) else [],
        "per_symbol_fold": per_symbol_fold,
        "candidates_pre_rules": len(candidates),
        "portfolio": summary,
        "equity_curve": curve[::max(1, len(curve) // 80)] if curve else [],
        "accepted_by_symbol": counts_by_symbol,
        "rejected_counts": reject_counts,
        "benchmark_5050": benchmark,
        "euro_100": euro,
        "note": ("Paper study on real candles. Portfolio trades are the Block 40 "
                 "walk-forward verification trades, filtered by the rules declared "
                 "before this run. Every percentage carries its trade count."),
    }


def _p(row: dict[str, Any] | None, key: str) -> str:
    if not row:
        return "n/d"
    v = row.get(key)
    return "n/d" if v is None else str(v)


def write_reports(result: dict[str, Any]) -> dict[str, Any]:
    REPORT_JSON.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON.write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    p = result["portfolio"]
    b = result["benchmark_5050"]
    e = result["euro_100"]
    lines = [
        "# Block 41: one portfolio, five symbols (paper)",
        "",
        "Rules declared before the run in reports/block41_declaration.json: "
        f"risk {result['rules']['risk_per_trade_pct']}% per trade, max "
        f"{result['rules']['max_open_per_symbol']} open per symbol, max "
        f"{result['rules']['max_open_total']} open in total, correlated symbols "
        f"(>= {result['rules']['correlation_threshold']}) count as one position, "
        f"no new entry while drawdown >= {result['rules']['drawdown_stop_pct']}%.",
        "",
        "## Portfolio walk-forward",
        "",
        f"- candidates before rules: {result['candidates_pre_rules']}",
        f"- accepted trades: {p.get('n')} (wins {p.get('wins')}, losses {p.get('losses')})",
        f"- win rate: {_p(p, 'win_rate_pct')}% su {p.get('n')}",
        f"- expectancy: {_p(p, 'expectancy_risk_pct')}% of equity per trade (risk units)",
        f"- total return: {_p(p, 'return_pct')}%",
        f"- max drawdown: {_p(p, 'max_drawdown_pct')}%",
        f"- rejected by rule: {result['rejected_counts']}",
        f"- accepted by symbol: {result['accepted_by_symbol']}",
        "",
        "## True correlations (full period, daily returns, descriptive)",
        "",
    ]
    matrix = result.get("correlation_full_period") or {}
    if matrix:
        header = "| | " + " | ".join(SYMBOLS) + " |"
        lines.append(header)
        lines.append("|" + "---|" * (len(SYMBOLS) + 1))
        for a in SYMBOLS:
            row = matrix.get(a) or {}
            cells = " | ".join(_p(row, b) for b in SYMBOLS)
            lines.append(f"| {a} | {cells} |")
    lines += [
        f"Grouped pairs (>= {result['rules']['correlation_threshold']}): {result.get('correlation_grouped_pairs_full_period')}",
        "",
        "## 50/50 SPY+TLT benchmark (same verification window, monthly rebalance)",
        "",
    ]
    if b.get("available"):
        lines += [
            f"- period: {b.get('start')} .. {b.get('end')} ({b.get('days')} common days)",
            f"- 100 euro -> {b.get('end_eur')} euro (return {_p(b, 'return_pct')}%)",
            f"- max drawdown: {_p(b, 'max_drawdown_pct')}%",
        ]
    else:
        lines.append("- non misurato")
    lines += [
        "",
        "## Euro table (portfolio, 100 euro, 100 trades, 1% risk)",
        "",
        f"- left after 100 trades: {e.get('left_eur')} euro (sequence repeated; measured trades {e.get('measured_trades')})",
        f"- se va male (worst measured drawdown {_p(p, 'max_drawdown_pct')}%): {e.get('worst_case_eur')} euro",
        "",
        result["note"],
    ]
    REPORT_MD.write_text("\n".join(lines), encoding="utf-8")
    return {"json": str(REPORT_JSON), "md": str(REPORT_MD)}


def declaration_payload() -> dict[str, Any]:
    if DECLARATION_PATH.exists():
        return json.loads(DECLARATION_PATH.read_text(encoding="utf-8"))
    return {}
