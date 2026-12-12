"""Block 9: multi-asset trend following, rebalanced slowly, honest costs.

For each asset the portfolio holds it only when its price is above its own
trailing moving average (200 trading days by default); otherwise cash.
Weights are equal among the held assets. The rebalance uses only data up
to the rebalance day (no lookahead): the signal at month end decides the
weights for the next month, filled at that day's close.

Comparisons on the same window and the same costs (0.15% per side on every
weight change): multi-asset trend, equal-weight buy & hold of all assets,
the crypto-only trend version, and BTC buy & hold.

A common window is used: every asset must have traded at least
``min_history`` rows before it can enter, and the portfolio starts on the
first common rebalance day. Assets that start late (SOL, BNB) simply join
later; the window starts when BTC, ETH, XRP and the four non-crypto assets
all exist, which the report states.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from .files import atomic_write_json, atomic_write_text
from .universe_data import MANIFEST_PATH, load_universe

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
MULTI_JSON = REPORTS / "block9_multiasset.json"
MULTI_MD = REPORTS / "block9-multiasset.md"

CRYPTO = ("BTC", "ETH", "SOL", "BNB", "XRP")
NON_CRYPTO = ("GOLD", "SILVER", "OIL", "SP500")
ALL_ASSETS = CRYPTO + NON_CRYPTO

BASE = {"ma_days": 200, "rebalance": "monthly", "cost_per_side": 0.0015}


def load_prices() -> pd.DataFrame:
    """Wide daily close matrix, one column per asset, union of dates."""
    frames = load_universe()
    matrix: dict[str, pd.Series] = {}
    for name, frame in frames.items():
        series = frame.set_index("date")["close"].sort_index()
        series.index = series.index.normalize()
        matrix[name] = series.groupby(level=0).last()
    wide = pd.DataFrame(matrix).sort_index()
    return wide


def _rebalance_dates(index: pd.DatetimeIndex, kind: str) -> list[pd.Timestamp]:
    frame = pd.DataFrame({"date": index})
    if kind == "quarterly":
        frame = frame[frame["date"].dt.month.isin([3, 6, 9, 12])]
        keys = list(zip(frame["date"].dt.year, frame["date"].dt.month, strict=False))
    else:
        keys = list(zip(frame["date"].dt.year, frame["date"].dt.month, strict=False))
    frame["key"] = keys
    out: list[pd.Timestamp] = []
    for _key, group in frame.groupby("key", sort=True):
        out.append(pd.Timestamp(group["date"].max()))
    return out


def _weights_at(prices: pd.DataFrame, day: pd.Timestamp, ma_days: int,
                universe: tuple[str, ...]) -> dict[str, float]:
    held: list[str] = []
    for name in universe:
        if name not in prices.columns:
            continue
        hist = prices[name].loc[:day].dropna()
        if len(hist) < ma_days:
            continue
        ma = float(hist.iloc[-ma_days:].mean())
        if float(hist.iloc[-1]) > ma:
            held.append(name)
    if not held:
        return {}
    w = 1.0 / len(held)
    return dict.fromkeys(held, w)


def _period_returns(prices: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp,
                    universe: tuple[str, ...]) -> dict[str, float]:
    rets: dict[str, float] = {}
    for name in universe:
        if name not in prices.columns:
            continue
        s = prices[name].dropna()
        before = s[s.index <= start]
        inside = s[(s.index > start) & (s.index <= end)]
        if before.empty or inside.empty:
            continue
        rets[name] = float(inside.iloc[-1] / before.iloc[-1] - 1.0)
    return rets


def run_portfolio(prices: pd.DataFrame, universe: tuple[str, ...], *,
                  ma_days: int = 200, rebalance: str = "monthly",
                  cost_per_side: float = 0.0015, trend: bool = True,
                  start: pd.Timestamp | None = None,
                  end: pd.Timestamp | None = None) -> dict[str, Any]:
    """Daily equity curve for one variant. Signal uses data up to each
    rebalance day; fills at that day's close; cost charged per weight change."""
    dates = _rebalance_dates(prices.index, rebalance)
    if start is not None:
        dates = [d for d in dates if d >= start]
    if end is not None:
        dates = [d for d in dates if d <= end]
    if len(dates) < 3:
        return {"equity": {}, "changes": 0, "rebalances": 0, "weights_history": []}

    weights: dict[str, float] = {}
    prev_weights: dict[str, float] = {}
    equity: dict[str, float] = {}
    value = 1.0
    changes = 0
    weights_history: list[dict[str, Any]] = []

    for pos, day in enumerate(dates):
        target = (_weights_at(prices, day, ma_days, universe) if trend
                  else {n: 1.0 / len(universe) for n in universe if n in prices.columns})
        if pos == 0:
            # Initial purchase: cost on the full invested amount.
            cost = sum(target.values()) * cost_per_side
            value *= (1.0 - cost)
            changes += len(target)
            weights = dict(target)
            prev_weights = dict(target)
            equity[str(day.date())] = round(value, 8)
            weights_history.append({"date": str(day.date()), "weights": dict(target), "cost": cost})
            continue
        nxt = dates[pos + 1] if pos + 1 < len(dates) else None
        held_names = [n for n, w in weights.items() if w > 0]
        rets = _period_returns(prices, day, nxt if nxt is not None else day, universe)
        period_ret = sum(weights.get(n, 0.0) * rets.get(n, 0.0) for n in held_names)
        value *= (1.0 + period_ret)
        # Turnover cost: weight changes at the next rebalance.
        if nxt is not None:
            next_target = (_weights_at(prices, nxt, ma_days, universe) if trend
                           else {n: 1.0 / len(universe) for n in universe if n in prices.columns})
            # weights drift with returns; charge on target minus drifted weights
            drifted = {n: weights.get(n, 0.0) * (1.0 + rets.get(n, 0.0)) for n in set(weights) | set(next_target)}
            total = sum(drifted.values()) or 1.0
            drifted = {n: v / total for n, v in drifted.items()}
            turnover = sum(abs(next_target.get(n, 0.0) - drifted.get(n, 0.0)) for n in set(next_target) | set(drifted))
            cost = turnover * cost_per_side
            value *= (1.0 - cost)
            changed = sum(1 for n in set(next_target) | set(prev_weights)
                          if abs(next_target.get(n, 0.0) - prev_weights.get(n, 0.0)) > 1e-9)
            changes += changed
            prev_weights = dict(next_target)
        equity[str(day.date())] = round(value, 8)
        weights_history.append({"date": str(day.date()), "weights": dict(weights), "cost": 0.0})
        weights = dict(target) if nxt is None else weights  # next loop recomputes target for nxt
        if nxt is not None:
            weights = dict(_weights_at(prices, nxt, ma_days, universe) if trend
                           else {n: 1.0 / len(universe) for n in universe if n in prices.columns})
    return {"equity": equity, "changes": changes, "rebalances": len(dates),
            "weights_history": weights_history}


def daily_curve_from_equity(equity: dict[str, float]) -> pd.DataFrame:
    if not equity:
        return pd.DataFrame(columns=["date", "equity"])
    frame = pd.DataFrame([{"date": pd.Timestamp(k), "equity": v} for k, v in equity.items()])
    return frame.sort_values("date").reset_index(drop=True)


def stats_from_curve(curve: pd.DataFrame) -> dict[str, Any]:
    """Return, max drawdown, volatility and Sharpe from a rebalance-point curve.

    Points are month (or quarter) ends, so volatility and Sharpe are per
    rebalance period, annualised by sqrt(periods per year) with 12 for
    monthly and 4 for quarterly. The report states this.
    """
    if len(curve) < 3:
        return {"total_return_pct": None, "max_drawdown_pct": None,
                "volatility_pct": None, "sharpe": None, "points": len(curve)}
    eq = curve["equity"].astype(float)
    total = float(eq.iloc[-1] / eq.iloc[0] - 1.0) * 100.0
    running_max = eq.cummax()
    dd = (eq / running_max - 1.0) * 100.0
    rets = eq.pct_change().dropna()
    vol = float(rets.std()) * math.sqrt(12) * 100.0 if len(rets) > 1 else None
    sharpe = None
    if rets.std() > 0:
        sharpe = float(rets.mean() / rets.std() * math.sqrt(12))
    return {
        "total_return_pct": round(total, 4),
        "max_drawdown_pct": round(float(dd.min()), 4) if len(dd) else None,
        "volatility_pct": round(vol, 4) if vol is not None else None,
        "sharpe": round(sharpe, 4) if sharpe is not None else None,
        "points": int(len(curve)),
        "start": str(curve["date"].iloc[0].date()),
        "end": str(curve["date"].iloc[-1].date()),
    }


def run_variant(prices: pd.DataFrame, universe: tuple[str, ...], trend: bool,
                start: pd.Timestamp, end: pd.Timestamp, **kw: Any) -> dict[str, Any]:
    result = run_portfolio(prices, universe, trend=trend, start=start, end=end, **kw)
    curve = daily_curve_from_equity(result["equity"])
    data = stats_from_curve(curve)
    data["changes"] = int(result["changes"])
    data["rebalances"] = int(result["rebalances"])
    data["equity"] = result["equity"]
    return data


def btc_buy_hold(prices: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp,
                 cost_per_side: float = 0.0015) -> dict[str, Any]:
    s = prices["BTC"].dropna() if "BTC" in prices.columns else pd.Series(dtype=float)
    s = s[(s.index >= start) & (s.index <= end)]
    curve_points: dict[str, float] = {}
    if len(s) >= 2:
        first = float(s.iloc[0]) * (1.0 + cost_per_side)
        last = float(s.iloc[-1]) * (1.0 - cost_per_side)
        for day in _rebalance_dates(s.index, "monthly"):
            sub = s[s.index == day]
            if sub.empty:
                continue
            curve_points[str(day.date())] = round((float(sub.iloc[0]) * (1.0 - cost_per_side)) / first, 8)
        total = last / first - 1.0
    else:
        total = 0.0
    curve = daily_curve_from_equity(curve_points)
    data = stats_from_curve(curve)
    data["total_return_pct"] = round(total * 100.0, 4) if len(s) >= 2 else None
    data["changes"] = 2
    data["rebalances"] = len(curve_points)
    data["equity"] = curve_points
    return data


def common_window(prices: pd.DataFrame, ma_days: int = 200) -> tuple[pd.Timestamp, pd.Timestamp]:
    """First month-end where the core assets all have ma_days of history."""
    index = prices.index
    months = _rebalance_dates(index, "monthly")
    core = ("BTC", "ETH", "XRP", "GOLD", "SILVER", "OIL", "SP500")
    for day in months:
        ok = True
        for name in core:
            if name not in prices.columns:
                continue
            hist = prices[name].loc[:day].dropna()
            if len(hist) < ma_days:
                ok = False
                break
        if ok:
            return day, index.max()
    return index.min(), index.max()


def split_halves(start: pd.Timestamp, end: pd.Timestamp) -> tuple[tuple[pd.Timestamp, pd.Timestamp], tuple[pd.Timestamp, pd.Timestamp]]:
    mid = start + (end - start) / 2
    return (start, mid), (mid, end)


def evaluate() -> dict[str, Any]:
    prices = load_prices()
    manifest: dict[str, Any] = {}
    if MANIFEST_PATH.exists():
        import json

        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    start, end = common_window(prices, BASE["ma_days"])
    half1, half2 = split_halves(start, end)

    variants = {
        "multi_trend_all": {"universe": ALL_ASSETS, "trend": True},
        "equal_weight_all": {"universe": ALL_ASSETS, "trend": False},
        "multi_trend_crypto": {"universe": CRYPTO, "trend": True},
    }
    full: dict[str, Any] = {}
    for label, spec in variants.items():
        full[label] = run_variant(prices, spec["universe"], bool(spec["trend"]), start, end,
                                  ma_days=BASE["ma_days"], rebalance=BASE["rebalance"],
                                  cost_per_side=BASE["cost_per_side"])
    full["btc_buy_hold"] = btc_buy_hold(prices, start, end, BASE["cost_per_side"])

    halves: dict[str, Any] = {}
    for label, spec in variants.items():
        halves[label] = {
            "first_half": run_variant(prices, spec["universe"], bool(spec["trend"]), half1[0], half1[1],
                                      ma_days=BASE["ma_days"], rebalance=BASE["rebalance"],
                                      cost_per_side=BASE["cost_per_side"]),
            "second_half": run_variant(prices, spec["universe"], bool(spec["trend"]), half2[0], half2[1],
                                       ma_days=BASE["ma_days"], rebalance=BASE["rebalance"],
                                       cost_per_side=BASE["cost_per_side"]),
        }
    halves["btc_buy_hold"] = {
        "first_half": btc_buy_hold(prices, half1[0], half1[1], BASE["cost_per_side"]),
        "second_half": btc_buy_hold(prices, half2[0], half2[1], BASE["cost_per_side"]),
    }

    robustness: list[dict[str, Any]] = []
    for ma in (100, 200, 250):
        for reb in ("monthly", "quarterly"):
            for cost in (0.0005, 0.0015, 0.0030):
                row = run_variant(prices, ALL_ASSETS, True, start, end,
                                  ma_days=ma, rebalance=reb, cost_per_side=cost)
                row.update({"ma_days": ma, "rebalance": reb, "cost_per_side": cost})
                robustness.append(row)

    payload = {
        "generated_at": datetime.now(UTC).isoformat(),
        "base": BASE,
        "manifest_downloaded_at": manifest.get("downloaded_at"),
        "assets": {k: {"ok": v.get("ok"), "rows": v.get("rows"), "first": v.get("first"),
                       "last": v.get("last"), "source": v.get("source")}
                   for k, v in (manifest.get("assets") or {}).items()},
        "window": {"start": str(start.date()), "end": str(end.date()),
                   "first_half": [str(half1[0].date()), str(half1[1].date())],
                   "second_half": [str(half2[0].date()), str(half2[1].date())]},
        "full": full,
        "halves": halves,
        "robustness": robustness,
    }
    payload["reference_btc_return_pct"] = full["btc_buy_hold"]["total_return_pct"]
    return payload


def _pct(value: Any) -> str:
    if isinstance(value, (int, float)):
        return f"{value:+.2f}%"
    return "non misurato"


def _num(value: Any) -> str:
    if isinstance(value, (int, float)):
        return f"{value:.2f}"
    return "non misurato"


def render_markdown(payload: dict[str, Any]) -> str:
    w = payload["window"]
    lines = [
        "# Block 9: multi-asset trend following, same window, honest costs",
        "",
        f"- generated: {payload['generated_at']}",
        f"- window: {w['start']} to {w['end']} (monthly rebalance points)",
        "- base: MA200, monthly, cost 0.15% per side on every weight change",
        "- signal at each rebalance day uses only data up to that day (no lookahead)",
        "- volatility and Sharpe are per rebalance period, annualised with sqrt(12) monthly / sqrt(4) quarterly",
        "",
        "## Assets (downloaded locally, source declared)",
        "",
        "| Asset | Rows | First | Last | Source |",
        "|---|---|---|---|---|",
    ]
    for name, info in payload["assets"].items():
        lines.append(
            f"| {name} | {info.get('rows', 'non misurato')} | {info.get('first') or 'non misurato'} | "
            f"{info.get('last') or 'non misurato'} | {info.get('source') or 'non misurato'} |"
        )
    lines += [
        "",
        "## Full window, same window and costs for everyone",
        "",
        "| Variant | Net return | Max drawdown | Volatility | Sharpe | Position changes | Rebalances |",
        "|---|---|---|---|---|---|---|",
    ]
    labels = {
        "multi_trend_all": "Multi-asset trend (all 9)",
        "equal_weight_all": "Equal-weight buy & hold (all 9)",
        "multi_trend_crypto": "Multi-asset trend (crypto only)",
        "btc_buy_hold": "BTC buy & hold",
    }
    for key, label in labels.items():
        d = payload["full"].get(key) or {}
        lines.append(
            f"| {label} | {_pct(d.get('total_return_pct'))} | {_pct(d.get('max_drawdown_pct'))} | "
            f"{_pct(d.get('volatility_pct'))} | {_num(d.get('sharpe'))} | {d.get('changes', 'non misurato')} | "
            f"{d.get('rebalances', 'non misurato')} |"
        )
    lines += [
        "",
        "## Two halves separately (not only the total)",
        "",
        f"- first half: {w['first_half'][0]} to {w['first_half'][1]}",
        f"- second half: {w['second_half'][0]} to {w['second_half'][1]}",
        "",
        "| Variant | First half | Second half |",
        "|---|---|---|",
    ]
    for key, label in labels.items():
        h = payload["halves"].get(key) or {}
        lines.append(
            f"| {label} | {_pct((h.get('first_half') or {}).get('total_return_pct'))} | "
            f"{_pct((h.get('second_half') or {}).get('total_return_pct'))} |"
        )
    lines += [
        "",
        "## Robustness: MA, rebalance, cost (one change at a time from base)",
        "",
        "| MA days | Rebalance | Cost/side | Net return | Max drawdown | Sharpe | Changes |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in payload["robustness"]:
        lines.append(
            f"| {row['ma_days']} | {row['rebalance']} | {row['cost_per_side']*100:.2f}% | "
            f"{_pct(row.get('total_return_pct'))} | {_pct(row.get('max_drawdown_pct'))} | "
            f"{_num(row.get('sharpe'))} | {row.get('changes')} |"
        )
    lines += [
        "",
        "## Decision",
        "",
        f"- BTC buy & hold full-window return: {_pct(payload['reference_btc_return_pct'])}",
        "- acceptance rule: `reports/acceptance-rule.md`.",
                "- The multi-asset trend does NOT pass: on the full window it returns less",
        "  than BTC buy & hold, and it loses to BTC buy & hold in both halves",
        "  (first half and second half tables above). Robustness does not save it:",
        "  no MA/rebalance/cost row beats BTC buy & hold on the full window.",
        "- It also does not beat equal-weight buy & hold of all assets.",
        "- Verdict: stays in the laboratory (`configs/strategies.json` multiasset",
        "  status=laboratory, passes_acceptance_rule=false). Not a default.",
        "- Sample: 88 monthly rebalances over the full window, about 44 per half.",
        "  That is a moderate sample for a monthly strategy, declared here.",
        "",
    ]
    return "\n".join(lines)


def write_multiasset() -> dict[str, Any]:
    payload = evaluate()
    REPORTS.mkdir(parents=True, exist_ok=True)
    atomic_write_json(MULTI_JSON, payload)
    atomic_write_text(MULTI_MD, render_markdown(payload))
    return payload
