"""Block 10: risk-first variants of the Block 9 multi-asset trend.

Three changes, each with its own economic reason:
- portfolio volatility control: scale total exposure toward an annual target
  (15% or 25%), scale factor capped at 1.0 so exposure is only reduced,
  never raised above the trend weights;
- risk parity weights: each held asset weighs in inverse proportion to its
  own recent volatility, instead of equal capital per asset;
- absolute momentum filter: hold an asset only when price is above its
  average AND that average is rising, otherwise cash.

Monthly returns drive Sharpe, Calmar and the bootstrap. Walk-forward uses
3 years of history to form the signals and rolling 1-year test windows.
No lookahead: a month's weights use only prices up to that month end.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .files import atomic_write_json, atomic_write_text
from .multiasset import (
    ALL_ASSETS,
    _rebalance_dates,
    btc_buy_hold,
    common_window,
    load_prices,
    split_halves,
)
from .universe_data import MANIFEST_PATH

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
RISK_JSON = REPORTS / "block10_risk.json"
RISK_MD = REPORTS / "block10-risk.md"

BASE = {"ma_days": 200, "rebalance": "monthly", "cost_per_side": 0.0015}
BOOTSTRAP_N = 1000
BOOTSTRAP_SEED = 20261212
CONF = 0.95
FROZEN = {"ma_days": 200, "cap": 0.40, "costs": [0.0005, 0.0015, 0.0030]}


def _ma_and_slope(prices: pd.DataFrame, name: str, day: pd.Timestamp,
                  ma_days: int) -> tuple[float | None, float | None, float | None]:
    """(close, MA, MA 21 trading days ago) using only data up to day."""
    if name not in prices.columns:
        return None, None, None
    hist = prices[name].loc[:day].dropna()
    if len(hist) < ma_days + 21:
        return None, None, None
    close = float(hist.iloc[-1])
    ma_now = float(hist.iloc[-ma_days:].mean())
    ma_prev = float(hist.iloc[-ma_days - 21 : -21].mean()) if len(hist) >= ma_days + 21 else ma_now
    return close, ma_now, ma_prev


def _asset_vol(prices: pd.DataFrame, name: str, day: pd.Timestamp,
               lookback: int = 126) -> float | None:
    """Annualised volatility from daily returns over the last lookback days."""
    if name not in prices.columns:
        return None
    hist = prices[name].loc[:day].dropna()
    if len(hist) < lookback + 1:
        return None
    rets = hist.iloc[-lookback - 1 :].pct_change().dropna()
    if rets.std() == 0 or len(rets) < 20:
        return None
    return float(rets.std() * math.sqrt(252))


def _apply_cap(weights: dict[str, float], cap: float | None) -> dict[str, float]:
    """Cap each weight at ``cap`` and give spread back to uncapped names."""
    if cap is None or not weights:
        return dict(weights)
    out = dict(weights)
    for _ in range(len(out) + 2):
        over = [n for n, w in out.items() if w > cap]
        if not over:
            break
        excess = sum(out[n] - cap for n in over)
        for n in over:
            out[n] = cap
        under = [n for n, w in out.items() if w < cap]
        if not under:
            break
        share = excess / len(under)
        for n in under:
            out[n] += share
    # Block 18 fix: dividing through the total re-inflates a capped weight
    # when excess has nowhere to go (e.g. only one asset passes the MA rule).
    # Clamp to the cap instead; gross exposure then stays <= 1 by construction.
    clamped = {n: min(w, cap) for n, w in out.items()}
    return clamped


def _target_weights(prices: pd.DataFrame, day: pd.Timestamp, ma_days: int,
                    universe: tuple[str, ...], mode: str,
                    vol_target: float | None = None, cap: float | None = None,
                    signal_day: pd.Timestamp | None = None) -> dict[str, float]:
    signal = signal_day if signal_day is not None else day
    held: list[str] = []
    for name in universe:
        close, ma_now, ma_prev = _ma_and_slope(prices, name, signal, ma_days)
        if close is None or ma_now is None:
            continue
        if mode == "abs_mom":
            if close > ma_now and ma_prev is not None and ma_now > ma_prev:
                held.append(name)
        elif close > ma_now:
            held.append(name)
    if not held:
        return {}
    if mode == "risk_parity":
        inv: dict[str, float] = {}
        for name in held:
            vol = _asset_vol(prices, name, signal)
            if vol and vol > 0:
                inv[name] = 1.0 / vol
        if not inv:
            return dict.fromkeys(held, 1.0 / len(held))
        total = sum(inv.values())
        weights = {n: v / total for n, v in inv.items()}
    else:
        weights = dict.fromkeys(held, 1.0 / len(held))
    if vol_target is not None and weights:
        # Estimate portfolio volatility from asset vols (independence approx
        # is not used for the claim; we use the weighted realised vol of the
        # held assets as the scale input, stated in the report).
        port_vol = 0.0
        for name, w in weights.items():
            vol = _asset_vol(prices, name, signal)
            if vol:
                port_vol += w * vol
        if port_vol and port_vol > 0:
            scale = min(1.0, vol_target / port_vol)
            weights = {n: w * scale for n, w in weights.items()}
    return _apply_cap(weights, cap)


def _monthly_returns(prices: pd.DataFrame, universe: tuple[str, ...],
                     start: pd.Timestamp, end: pd.Timestamp, *,
                     ma_days: int = 200, cost_per_side: float = 0.0015,
                     mode: str = "base", vol_target: float | None = None,
                     cap: float | None = None, delay_months: int = 0) -> dict[str, Any]:
    """Monthly equity points and returns. Costs on every weight change."""
    all_dates = _rebalance_dates(prices.index, "monthly")
    date_index = {d: i for i, d in enumerate(all_dates)}

    def target_for(day: pd.Timestamp) -> dict[str, float]:
        idx = date_index.get(day, 0)
        sig_idx = max(0, idx - delay_months)
        return _target_weights(prices, day, ma_days, universe, mode, vol_target,
                               cap=cap, signal_day=all_dates[sig_idx])

    dates = [d for d in all_dates if start <= d <= end]
    if len(dates) < 3:
        return {"equity": {}, "monthly_returns": [], "rebalances": 0, "changes": 0}
    weights = target_for(dates[0])
    value = 1.0 * (1.0 - sum(weights.values()) * cost_per_side)
    equity: dict[str, float] = {str(dates[0].date()): round(value, 8)}
    changes = len(weights)
    prev_weights = dict(weights)
    for pos in range(1, len(dates)):
        day, nxt = dates[pos - 1], dates[pos]
        rets: dict[str, float] = {}
        for name in universe:
            if name not in prices.columns:
                continue
            s = prices[name].dropna()
            before = s[s.index <= day]
            inside = s[(s.index > day) & (s.index <= nxt)]
            if before.empty or inside.empty:
                continue
            rets[name] = float(inside.iloc[-1] / before.iloc[-1] - 1.0)
        period_ret = sum(weights.get(n, 0.0) * rets.get(n, 0.0) for n in weights)
        value *= 1.0 + period_ret
        next_weights = target_for(nxt)
        drifted = {n: weights.get(n, 0.0) * (1.0 + rets.get(n, 0.0))
                   for n in set(weights) | set(next_weights)}
        total = sum(drifted.values()) or 1.0
        drifted = {n: v / total for n, v in drifted.items()}
        turnover = sum(abs(next_weights.get(n, 0.0) - drifted.get(n, 0.0))
                       for n in set(next_weights) | set(drifted))
        value *= 1.0 - turnover * cost_per_side
        changed = sum(1 for n in set(next_weights) | set(prev_weights)
                      if abs(next_weights.get(n, 0.0) - prev_weights.get(n, 0.0)) > 1e-9)
        changes += changed
        prev_weights = dict(next_weights)
        weights = dict(next_weights)
        equity[str(nxt.date())] = round(value, 8)
    eq = pd.Series(equity, dtype=float)
    monthly = eq.pct_change().dropna().tolist()
    return {"equity": equity, "monthly_returns": [float(x) for x in monthly],
            "rebalances": len(dates), "changes": int(changes)}


def stats_from_monthly(monthly: list[float], total_return_pct: float | None,
                       start: pd.Timestamp, end: pd.Timestamp) -> dict[str, Any]:
    """Sharpe, max drawdown, Calmar from monthly returns."""
    out: dict[str, Any] = {"total_return_pct": total_return_pct, "sharpe": None,
                           "max_drawdown_pct": None, "calmar": None,
                           "volatility_pct": None, "points": len(monthly)}
    if len(monthly) < 3:
        return out
    arr = np.asarray(monthly, dtype=float)
    eq = np.cumprod(1.0 + arr)
    peak = np.maximum.accumulate(eq)
    dd = float(np.min(eq / peak - 1.0) * 100.0)
    std = float(arr.std(ddof=1)) if len(arr) > 1 else 0.0
    years = max((end - start).days / 365.25, 1e-9)
    cagr = None
    if total_return_pct is not None:
        growth = 1.0 + total_return_pct / 100.0
        if growth > 0:
            cagr = float(growth ** (1.0 / years) - 1.0)
    maxdd = abs(dd) / 100.0
    calmar = float(cagr / maxdd) if (cagr is not None and maxdd > 0) else None
    out["max_drawdown_pct"] = round(dd, 4)
    out["volatility_pct"] = round(std * math.sqrt(12) * 100.0, 4) if std > 0 else None
    out["sharpe"] = round(float(arr.mean() / std * math.sqrt(12)), 4) if std > 0 else None
    out["calmar"] = round(calmar, 4) if calmar is not None else None
    out["cagr_pct"] = round(cagr * 100.0, 4) if cagr is not None else None
    return out


def bootstrap_ci(monthly: list[float], n: int = BOOTSTRAP_N,
                 seed: int = BOOTSTRAP_SEED) -> dict[str, Any]:
    """95% interval for Sharpe and max drawdown from resampled monthly returns."""
    if len(monthly) < 12:
        return {"sharpe_lo": None, "sharpe_hi": None, "dd_lo": None, "dd_hi": None,
                "n": 0, "seed": seed}
    arr = np.asarray(monthly, dtype=float)
    rng = np.random.default_rng(seed)
    sharpes: list[float] = []
    dds: list[float] = []
    for _ in range(n):
        sample = rng.choice(arr, size=len(arr), replace=True)
        std = float(sample.std(ddof=1))
        if std > 0:
            sharpes.append(float(sample.mean() / std * math.sqrt(12)))
        eq = np.cumprod(1.0 + sample)
        peak = np.maximum.accumulate(eq)
        dds.append(float(np.min(eq / peak - 1.0) * 100.0))
    alpha = (1.0 - CONF) / 2.0
    def quant(values: list[float], q: float) -> float | None:
        return round(float(np.quantile(values, q)), 4) if values else None
    return {"sharpe_lo": quant(sharpes, alpha), "sharpe_hi": quant(sharpes, 1 - alpha),
            "dd_lo": quant(dds, alpha), "dd_hi": quant(dds, 1 - alpha),
            "n": n, "seed": seed}


def btc_monthly(prices: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> dict[str, Any]:
    ref = btc_buy_hold(prices, start, end, BASE["cost_per_side"])
    eq = ref.get("equity") or {}
    series = pd.Series(eq, dtype=float).sort_index()
    monthly = series.pct_change().dropna().tolist()
    data = stats_from_monthly([float(x) for x in monthly], ref.get("total_return_pct"), start, end)
    data["changes"] = int(ref.get("changes", 2))
    data["rebalances"] = int(ref.get("rebalances", 0))
    data["monthly_returns"] = [float(x) for x in monthly]
    return data


VARIANTS: dict[str, dict[str, Any]] = {
    "base_ma200": {"mode": "base", "vol_target": None,
                   "reason": "Block 9 base: equal capital per held asset above its 200-day average."},
    "vol_target_15": {"mode": "base", "vol_target": 0.15,
                      "reason": "Cut total exposure when held assets are volatile, keep cash. Scale never above 1.0, so leverage is zero: reduction only."},
    "vol_target_25": {"mode": "base", "vol_target": 0.25,
                      "reason": "Same exposure cut with a higher annual volatility target (25%). Reduction only, never above 1.0."},
    "risk_parity": {"mode": "risk_parity", "vol_target": None,
                    "reason": "Equal risk per asset, not equal capital: weight inversely to each asset's own recent volatility. Calm assets carry more, wild assets less."},
    "abs_momentum": {"mode": "abs_mom", "vol_target": None,
                     "reason": "Hold only when price is above its average AND the average is rising. Adds a demand for an improving trend, else cash."},
}


def _variant_stats(prices: pd.DataFrame, spec: dict[str, Any],
                   start: pd.Timestamp, end: pd.Timestamp,
                   universe: tuple[str, ...] = ALL_ASSETS,
                   cost_per_side: float | None = None,
                   cap: float | None = None, delay_months: int = 0) -> dict[str, Any]:
    res = _monthly_returns(prices, universe, start, end, ma_days=BASE["ma_days"],
                           cost_per_side=BASE["cost_per_side"] if cost_per_side is None else cost_per_side,
                           mode=spec["mode"], vol_target=spec["vol_target"], cap=cap,
                           delay_months=delay_months)
    monthly = res["monthly_returns"]
    equity = res["equity"]
    if equity:
        first = next(iter(equity.values()))
        last = list(equity.values())[-1]
        total = float(last / first - 1.0) * 100.0
    else:
        total = None
    data = stats_from_monthly(monthly, total, start, end)
    data["changes"] = int(res["changes"])
    data["rebalances"] = int(res["rebalances"])
    data["monthly_returns"] = monthly
    return data


def forward_weights(prices: pd.DataFrame, day: pd.Timestamp) -> dict[str, float]:
    """Frozen risk parity on the BLOCK 17 universe (Block 9 assets).

    Kept unchanged on purpose: the whole Block 10/11/12 history (and the
    forward register) was measured on these 9 assets. Block 18 adds a
    wider view (``extended_universe``) used by the dashboard and by
    ``block18_measure``; switching this function would rewrite history.
    """
    return _target_weights(prices, day, FROZEN["ma_days"], ALL_ASSETS, "risk_parity")


def forward_weights_extended(prices: pd.DataFrame, day: pd.Timestamp) -> dict[str, float]:
    """Block 18: same frozen risk parity, cap 0.40, on crypto + declared ETF/stocks.

    Same engine, same MA200 rule, same costs. Symbols without cached data
    are simply absent from ``prices`` and skipped, never invented.
    """
    from .extended_universe import extended_symbols

    universe = tuple(dict.fromkeys(ALL_ASSETS + extended_symbols()))
    present = tuple(n for n in universe if n in prices.columns)
    return _target_weights(prices, day, FROZEN["ma_days"], present, "risk_parity", cap=FROZEN["cap"])


def robustness_eval() -> dict[str, Any]:
    prices = load_prices()
    start, end = common_window(prices, BASE["ma_days"])
    spec = VARIANTS["risk_parity"]
    trials: list[dict[str, Any]] = []
    def add(trial: str, data: dict[str, Any]) -> None:
        trials.append({"trial": trial, "sharpe": data.get("sharpe"),
                       "max_drawdown_pct": data.get("max_drawdown_pct"),
                       "total_return_pct": data.get("total_return_pct"),
                       "positive": bool(
                           data.get("total_return_pct") is not None
                           and float(data["total_return_pct"]) > 0)})
    for cost in FROZEN["costs"]:
        add(f"cost_{cost * 100:.2f}pct", _variant_stats(prices, spec, start, end, cost_per_side=cost))
    for asset in ALL_ASSETS:
        universe = tuple(a for a in ALL_ASSETS if a != asset)
        add(f"drop_{asset}", _variant_stats(prices, spec, start, end, universe=universe))
    base = _variant_stats(prices, spec, start, end)
    add("base_cost_0.15pct", base)
    for year in (2019, 2020, 2021):
        s = pd.Timestamp(f"{year}-01-01").tz_localize(start.tz) if start.tz else pd.Timestamp(f"{year}-01-01")
        add(f"start_{year}", _variant_stats(prices, spec, s, end))
    add("delay_1month", _variant_stats(prices, spec, start, end, delay_months=1))
    capped = _variant_stats(prices, spec, start, end, cap=FROZEN["cap"])
    add("cap_40pct", capped)
    btc = btc_monthly(prices, start, end)
    breaks = [t["trial"] for t in trials if not t["positive"]]
    sharpe_ok = all((t["sharpe"] is None or t["sharpe"] > 0) for t in trials)
    return {"generated_at": datetime.now(UTC).isoformat(), "frozen": FROZEN,
            "window": {"start": str(start.date()), "end": str(end.date())},
            "btc": {"sharpe": btc.get("sharpe"), "max_drawdown_pct": btc.get("max_drawdown_pct"),
                    "total_return_pct": btc.get("total_return_pct")},
            "trials": trials, "breaks": breaks, "all_positive": not breaks,
            "all_sharpe_positive": sharpe_ok,
            "cap_change": {"sharpe_delta": (capped.get("sharpe") or 0) - (base.get("sharpe") or 0),
                           "dd_delta_pct": (capped.get("max_drawdown_pct") or 0) - (base.get("max_drawdown_pct") or 0),
                           "return_delta_pct": (capped.get("total_return_pct") or 0) - (base.get("total_return_pct") or 0)}}


def render_robustness(payload: dict[str, Any]) -> str:
    lines = ["# Block 11: robustness of frozen risk parity", "",
             f"- generated: {payload['generated_at']}",
             f"- window: {payload['window']['start']} to {payload['window']['end']}",
             "- frozen configuration: MA200, risk parity, no parameter chosen after seeing results.",
             "", "| Trial | Sharpe | Max drawdown | Net return | Positive |", "|---|---|---|---|---|"]
    for t in payload["trials"]:
        lines.append(f"| {t['trial']} | {_num(t.get('sharpe'))} | {_pct(t.get('max_drawdown_pct'))} | {_pct(t.get('total_return_pct'))} | {t['positive']} |")
    b = payload["btc"]
    lines += ["", f"- BTC same window: Sharpe {_num(b.get('sharpe'))}, DD {_pct(b.get('max_drawdown_pct'))}, return {_pct(b.get('total_return_pct'))}.",
              f"- Breaks (non-positive trials): {payload['breaks'] or 'none'}.",
              f"- All trials positive: {payload['all_positive']}; all Sharpe positive: {payload['all_sharpe_positive']}.",
              f"- Cap 40% change vs base: Sharpe {payload['cap_change']['sharpe_delta']:+.2f}, DD {payload['cap_change']['dd_delta_pct']:+.2f}pp, return {payload['cap_change']['return_delta_pct']:+.2f}pp.",
              "- Declaration: a trial counts as a break only if its net return is not positive.", ""]
    return "\n".join(lines)


def write_robustness() -> dict[str, Any]:
    payload = robustness_eval()
    REPORTS.mkdir(parents=True, exist_ok=True)
    atomic_write_json(REPORTS / "block11_robustness.json", payload)
    atomic_write_text(REPORTS / "block11-robustness.md", render_robustness(payload))
    return payload


def walk_forward(prices: pd.DataFrame, btc: dict[str, Any]) -> dict[str, Any]:
    """3 years history to form signals, 1-year test windows stepped 1 year."""
    start_all, end_all = common_window(prices, BASE["ma_days"])
    windows: list[dict[str, Any]] = []
    pooled: dict[str, list[float]] = {name: [] for name in VARIANTS}
    pooled_btc: list[float] = []
    t0 = start_all + pd.DateOffset(years=3)
    while t0 + pd.DateOffset(years=1) <= end_all + pd.DateOffset(days=31):
        t_end = min(t0 + pd.DateOffset(years=1), end_all)
        row_btc = btc_monthly(prices, t0, t_end)
        win: dict[str, Any] = {"test_start": str(t0.date()), "test_end": str(t_end.date()),
                               "btc_sharpe": row_btc.get("sharpe"), "variants": {}}
        pooled_btc.extend(row_btc["monthly_returns"])
        for name, spec in VARIANTS.items():
            res = _monthly_returns(prices, ALL_ASSETS, t0, t_end, ma_days=BASE["ma_days"],
                                   cost_per_side=BASE["cost_per_side"], mode=spec["mode"],
                                   vol_target=spec["vol_target"])
            monthly = res["monthly_returns"]
            pooled[name].extend(monthly)
            eq = res["equity"]
            total = None
            if eq:
                vals = list(eq.values())
                total = float(vals[-1] / vals[0] - 1.0) * 100.0
            win["variants"][name] = stats_from_monthly(monthly, total, t0, t_end)
        windows.append(win)
        t0 = t0 + pd.DateOffset(years=1)
        if t_end >= end_all:
            break
    pooled_stats: dict[str, Any] = {}
    btc_pooled = stats_from_monthly(pooled_btc, None, start_all, end_all)
    for name in VARIANTS:
        pooled_stats[name] = stats_from_monthly(pooled[name], None, start_all, end_all)
        pooled_stats[name]["windows_beat_btc"] = sum(
            1 for w in windows
            if (w["variants"].get(name) or {}).get("sharpe") is not None
            and w.get("btc_sharpe") is not None
            and w["variants"][name]["sharpe"] > w["btc_sharpe"])
        pooled_stats[name]["windows_total"] = len(windows)
    return {"windows": windows, "pooled": pooled_stats, "btc_pooled_sharpe": btc_pooled.get("sharpe"),
            "pooled_months_btc": len(pooled_btc)}


def evaluate() -> dict[str, Any]:
    prices = load_prices()
    start, end = common_window(prices, BASE["ma_days"])
    half1, half2 = split_halves(start, end)
    manifest: dict[str, Any] = {}
    if MANIFEST_PATH.exists():
        import json

        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    btc_full = btc_monthly(prices, start, end)
    btc_full["bootstrap"] = bootstrap_ci(btc_full["monthly_returns"])
    btc_h1 = btc_monthly(prices, half1[0], half1[1])
    btc_h2 = btc_monthly(prices, half2[0], half2[1])

    full: dict[str, Any] = {}
    halves: dict[str, Any] = {}
    for name, spec in VARIANTS.items():
        data = _variant_stats(prices, spec, start, end)
        data["bootstrap"] = bootstrap_ci(data["monthly_returns"])
        data["reason"] = spec["reason"]
        full[name] = data
        h1 = _variant_stats(prices, spec, half1[0], half1[1])
        h2 = _variant_stats(prices, spec, half2[0], half2[1])
        halves[name] = {"first_half": h1, "second_half": h2}

    wf = walk_forward(prices, btc_full)

    floor_pct = None
    if btc_full.get("total_return_pct") is not None:
        floor_pct = 0.80 * float(btc_full["total_return_pct"])
    decisions: dict[str, Any] = {}
    for name, data in full.items():
        checks: dict[str, bool] = {}
        checks["return_floor"] = bool(
            data.get("total_return_pct") is not None and floor_pct is not None
            and float(data["total_return_pct"]) >= floor_pct)
        checks["sharpe_above_btc_full"] = bool(
            data.get("sharpe") is not None and btc_full.get("sharpe") is not None
            and float(data["sharpe"]) > float(btc_full["sharpe"]))
        checks["calmar_above_btc_full"] = bool(
            data.get("calmar") is not None and btc_full.get("calmar") is not None
            and float(data["calmar"]) > float(btc_full["calmar"]))
        h = halves[name]
        checks["sharpe_above_btc_h1"] = bool(
            (h["first_half"].get("sharpe") or -9e9) > (btc_h1.get("sharpe") or 9e9))
        checks["sharpe_above_btc_h2"] = bool(
            (h["second_half"].get("sharpe") or -9e9) > (btc_h2.get("sharpe") or 9e9))
        pooled = wf["pooled"].get(name) or {}
        checks["wf_pooled_above_btc"] = bool(
            pooled.get("sharpe") is not None and wf.get("btc_pooled_sharpe") is not None
            and float(pooled["sharpe"]) > float(wf["btc_pooled_sharpe"]))
        checks["wf_majority"] = bool(
            pooled.get("windows_total") and pooled.get("windows_beat_btc") is not None
            and int(pooled["windows_beat_btc"]) * 2 > int(pooled["windows_total"]))
        checks["wf_months_enough"] = bool(len(data.get("monthly_returns") or []) >= 30)
        boot = data.get("bootstrap") or {}
        checks["bootstrap_sharpe_lo_positive"] = bool(
            boot.get("sharpe_lo") is not None and float(boot["sharpe_lo"]) > 0)
        passes = all(checks.values())
        decisions[name] = {"checks": checks, "passes_block10_rule": passes,
                           "return_floor_pct": floor_pct}

    payload = {
        "generated_at": datetime.now(UTC).isoformat(),
        "base": BASE,
        "bootstrap_n": BOOTSTRAP_N,
        "bootstrap_seed": BOOTSTRAP_SEED,
        "manifest_downloaded_at": manifest.get("downloaded_at"),
        "window": {"start": str(start.date()), "end": str(end.date()),
                   "first_half": [str(half1[0].date()), str(half1[1].date())],
                   "second_half": [str(half2[0].date()), str(half2[1].date())]},
        "full": full,
        "btc_buy_hold": btc_full,
        "halves": halves,
        "btc_halves": {"first_half": btc_h1, "second_half": btc_h2},
        "walk_forward": wf,
        "decisions": decisions,
        "reference_btc_return_pct": btc_full.get("total_return_pct"),
        "reference_btc_sharpe": btc_full.get("sharpe"),
        "reference_btc_calmar": btc_full.get("calmar"),
    }
    return payload


def _pct(value: Any) -> str:
    if isinstance(value, (int, float)):
        return f"{value:+.2f}%"
    return "non misurato"


def _num(value: Any) -> str:
    if isinstance(value, (int, float)):
        return f"{value:.2f}"
    return "non misurato"


def _ci(data: dict[str, Any]) -> str:
    boot = data.get("bootstrap") or {}
    lo, hi = boot.get("sharpe_lo"), boot.get("sharpe_hi")
    if isinstance(lo, (int, float)) and isinstance(hi, (int, float)):
        return f"[{lo:.2f}, {hi:.2f}]"
    return "non misurato"


def render_markdown(payload: dict[str, Any]) -> str:
    w = payload["window"]
    btc = payload["btc_buy_hold"]
    labels = {
        "base_ma200": "Base MA200 (Block 9)",
        "vol_target_15": "Volatility control 15% (reduction only)",
        "vol_target_25": "Volatility control 25% (reduction only)",
        "risk_parity": "Risk parity (inverse volatility)",
        "abs_momentum": "Absolute momentum filter (price above rising average)",
    }
    lines = [
        "# Block 10: risk first, return per unit of risk",
        "",
        f"- generated: {payload['generated_at']}",
        f"- window: {w['start']} to {w['end']} (monthly points)",
        "- base: MA200, monthly, cost 0.15% per side on every weight change, no lookahead",
        f"- bootstrap: {payload['bootstrap_n']} resamples of monthly returns, seed {payload['bootstrap_seed']}, 95% interval",
        "- Calmar = annualised return / |maximum drawdown|. Sharpe uses monthly returns, sqrt(12).",
        "- Volatility control scale uses the weighted realised volatility of held assets at each rebalance day and is capped at 1.0: exposure is only reduced.",
        "- Risk criterion written before measurement: `reports/acceptance-rule.md` (Block 10 addendum).",
        "",
        "## One table: full window, same window and costs for everyone",
        "",
        "| Variant | Net return | Max drawdown | Sharpe | Sharpe 95% interval | Calmar | Rebalances |",
        "|---|---|---|---|---|---|---|",
    ]
    btc_line = (
        f"| BTC buy & hold | {_pct(btc.get('total_return_pct'))} | {_pct(btc.get('max_drawdown_pct'))} | "
        f"{_num(btc.get('sharpe'))} | {_ci(btc)} | {_num(btc.get('calmar'))} | {btc.get('rebalances')} |"
    )
    lines.append(btc_line)
    for key, label in labels.items():
        d = payload["full"].get(key) or {}
        lines.append(
            f"| {label} | {_pct(d.get('total_return_pct'))} | {_pct(d.get('max_drawdown_pct'))} | "
            f"{_num(d.get('sharpe'))} | {_ci(d)} | {_num(d.get('calmar'))} | {d.get('rebalances')} |"
        )
    lines += [
        "",
        "## Economic reasons",
        "",
    ]
    for key, label in labels.items():
        d = payload["full"].get(key) or {}
        lines.append(f"- **{label}**: {d.get('reason') or 'non misurato'}")
    lines += [
        "",
        "## Two halves separately",
        "",
        f"- first half: {w['first_half'][0]} to {w['first_half'][1]}",
        f"- second half: {w['second_half'][0]} to {w['second_half'][1]}",
        "",
        "| Variant | First half Sharpe | Second half Sharpe | First half return | Second half return |",
        "|---|---|---|---|---|",
        f"| BTC buy & hold | {_num((payload['btc_halves']['first_half'] or {}).get('sharpe'))} | {_num((payload['btc_halves']['second_half'] or {}).get('sharpe'))} | {_pct((payload['btc_halves']['first_half'] or {}).get('total_return_pct'))} | {_pct((payload['btc_halves']['second_half'] or {}).get('total_return_pct'))} |",
    ]
    for key, label in labels.items():
        h = payload["halves"].get(key) or {}
        h1, h2 = h.get("first_half") or {}, h.get("second_half") or {}
        lines.append(
            f"| {label} | {_num(h1.get('sharpe'))} | {_num(h2.get('sharpe'))} | "
            f"{_pct(h1.get('total_return_pct'))} | {_pct(h2.get('total_return_pct'))} |"
        )
    wf = payload["walk_forward"]
    lines += [
        "",
        "## Walk-forward: 3 years to form signals, 1 year test, stepped 1 year",
        "",
        f"- pooled BTC test Sharpe: {_num(wf.get('btc_pooled_sharpe'))} on {wf.get('pooled_months_btc')} pooled months",
        "",
        "| Variant | Pooled test Sharpe | Windows beat BTC | Windows total |",
        "|---|---|---|---|",
    ]
    for key, label in labels.items():
        p = (wf.get("pooled") or {}).get(key) or {}
        lines.append(f"| {label} | {_num(p.get('sharpe'))} | {p.get('windows_beat_btc', 'non misurato')} | {p.get('windows_total', 'non misurato')} |")
    lines += [
        "",
        "## Decision against the Block 10 risk rule",
        "",
        f"- BTC buy & hold full window: return {_pct(payload['reference_btc_return_pct'])}, Sharpe {_num(payload['reference_btc_sharpe'])}, Calmar {_num(payload['reference_btc_calmar'])}.",
        f"- Return floor (80% of BTC): {_pct((next(iter(payload['decisions'].values())) if payload['decisions'] else {}).get('return_floor_pct'))}.",
    ]
    for key, label in labels.items():
        dec = payload["decisions"].get(key) or {}
        verdict = "PASSES" if dec.get("passes_block10_rule") else "does not pass, stays in the laboratory"
        checks = dec.get("checks") or {}
        failed = [name for name, ok in checks.items() if not ok]
        detail = ("failed: " + ", ".join(failed)) if failed else "all checks hold"
        lines.append(f"- **{label}**: {verdict} ({detail}).")
    lines += [
        "",
        "- Any passing variant is a risk advantage only. It is not a promise of higher return.",
        "",
    ]
    return "\n".join(lines)


def write_risk() -> dict[str, Any]:
    payload = evaluate()
    REPORTS.mkdir(parents=True, exist_ok=True)
    atomic_write_json(RISK_JSON, payload)
    atomic_write_text(RISK_MD, render_markdown(payload))
    return payload
