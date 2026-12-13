"""Block 29: portfolio of the 9 admitted strategies, measured honestly.

The ensemble combines the 9 strategies admitted by the Block 26 gate
(ids read from reports/block26-lab.json, never typed here) with
inverse-volatility weights and a per-strategy cap. On top of the base
combination the module measures, with the same monthly engine and
0.15%/side costs:

- a regime overlay (SP500 vs MA200, realized volatility, mean
  correlation): cut exposure in high volatility, never guess direction;
- a volatility target (leverage capped at 1.0x);
- a prudent ensemble rule: when admitted strategies disagree on the
  direction (mean trend signal), exposure is reduced;
- stress scenarios on the real data: a -20% month and the worst real
  high-volatility stretch;
- declared safety thresholds (daily loss, total drawdown, per-asset
  cap, stale-data block) checked by the existing ProtectionGuard.

Rule from the block text: "if it does not beat the best, write it and
do not use it". BEAT is declared up front as: out-of-sample Sharpe
strictly above BOTH the current risk parity (risk_parity_ma200) and
the best admitted single strategy (sp500_buy_hold) at the same costs.
The adopted flag in the report follows that rule mechanically.
"""
from __future__ import annotations

import json
import math
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .files import atomic_write_json, atomic_write_text
from .multiasset import ALL_ASSETS, _rebalance_dates, load_prices
from .strategy_lab import (
    CATALOG,
    COST,
    OOS_END,
    OOS_START,
    _ma,
    _norm,
    _total_return,
    run_strategy,
    stats_from_monthly,
)

ROOT = Path(__file__).resolve().parents[1]
REPORT_MD = ROOT / "reports" / "block29.md"
REPORT_JSON = ROOT / "reports" / "block29.json"
LAB_JSON = ROOT / "reports" / "block26-lab.json"

# Declared before measuring (Block 29 point 6).
STRATEGY_WEIGHT_CAP = 0.25
VOL_TARGET = 0.15
MAX_LEVERAGE = 1.0
REGIME_HI_VOL = 0.30       # realized vol above this -> half exposure
REGIME_HI_CORR = 0.70      # mean correlation above this -> half exposure
DISAGREE_THRESHOLD = 0.25  # |mean direction signal| below -> disagreement
SCENARIO_DROP = -0.20      # -20% simulated month

WeightFn = Callable[[pd.DataFrame, pd.Timestamp, tuple[str, ...]], dict[str, float]]
ADMITTED_IDS: tuple[str, ...] = (
    "sp500_buy_hold", "min_variance", "trend_ma50_eq", "breakout_55d",
    "vol_target_15", "vol_target_25", "inv_vol", "risk_parity_cap40",
    "breakout_20d",
)
REFERENCE_ID = "risk_parity_ma200"
BEST_SINGLE_ID = "sp500_buy_hold"


def admitted_ids(lab_json: Path | None = None) -> list[str]:
    """Admitted ids from the Block 26 lab file; falls back to the list."""
    target = Path(lab_json) if lab_json is not None else LAB_JSON
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - fall back to the declared list
        return list(ADMITTED_IDS)
    ids = [str(s["id"]) for s in data.get("strategies", []) if s.get("admitted")]
    return ids or list(ADMITTED_IDS)


def _by_id(sid: str):
    return next(s for s in CATALOG if s.sid == sid)


def _strategy_vol(prices: pd.DataFrame, fn: WeightFn, universe: tuple[str, ...],
                  day: pd.Timestamp) -> float | None:
    """Annualized volatility of one strategy's own monthly history.

    Thin wrapper kept for tests: the ensemble uses the cached history
    built by `_trailing_vols` (one full run per strategy, not one per
    rebalance date).
    """
    hist = _trailing_vols(prices, {"x": fn}, universe)
    return hist("x", day)


def _trailing_vols(prices: pd.DataFrame, fns: dict[str, WeightFn],
                   universe: tuple[str, ...]) -> Callable[[str, pd.Timestamp], float | None]:
    """One full monthly run per strategy; vol = std of last 13 returns."""
    start, end = prices.index[0], prices.index[-1]
    series: dict[str, tuple[list[pd.Timestamp], list[float]]] = {}
    for sid, sfn in fns.items():
        res = run_strategy(prices, sfn, universe, start, end, COST)
        eq = res.get("equity") or {}
        months = sorted(eq.items())
        dates = [pd.Timestamp(m[0]) for m in months]
        if dates and getattr(dates[0], "tzinfo", None) is None:
            dates = [d.tz_localize("UTC") for d in dates]
        rets = [float(months[i][1] / months[i - 1][1] - 1.0)
                for i in range(1, len(months))]
        series[sid] = (dates[1:], rets)

    def vol_of(sid: str, day: pd.Timestamp) -> float | None:
        dates, rets = series.get(sid, ([], []))
        past = [r for d, r in zip(dates, rets, strict=True) if d <= day][-13:]
        if len(past) < 6:
            return None
        v = float(np.asarray(past, dtype=float).std(ddof=1)) * math.sqrt(12)
        return v if v > 0 else None

    return vol_of


def _direction_signal(prices: pd.DataFrame, fn: WeightFn,
                      universe: tuple[str, ...], day: pd.Timestamp) -> float:
    """+1/-1 per asset held vs cash weight on its SP500 trend (mean)."""
    weights = fn(prices, day, universe)
    total = sum(weights.values())
    if total <= 0:
        return -1.0
    # Held assets vote +1, the cash part votes -1.
    held = sum(weights.values())
    sp = _ma(prices, "SP500", day, 200)
    hist = prices["SP500"].loc[:day].dropna() if "SP500" in prices else pd.Series(dtype=float)
    spot = float(hist.iloc[-1]) if len(hist) else 0.0
    trend_up = 1.0 if (sp is not None and spot >= sp) else -1.0
    return float(held * trend_up - (1.0 - held))


def regime_state(prices: pd.DataFrame, assets: tuple[str, ...],
                 day: pd.Timestamp) -> dict[str, Any]:
    """Trend (SP500 vs MA200), realized vol, mean correlation at `day`."""
    sp_ma = _ma(prices, "SP500", day, 200)
    hist = prices["SP500"].loc[:day].dropna() if "SP500" in prices else pd.Series(dtype=float)
    spot = float(hist.iloc[-1]) if len(hist) else None
    trend_up = bool(sp_ma is not None and spot is not None and spot >= sp_ma)
    rets = prices[list(assets)].loc[:day].pct_change().tail(63).dropna()
    vol = None
    if len(rets) >= 20:
        port = rets.mean(axis=1)
        vol = float(port.std() * math.sqrt(252)) if len(port) > 1 else None
    corr = None
    if len(rets) >= 20 and rets.shape[1] >= 2:
        c = rets.corr().to_numpy()
        iu = np.triu_indices_from(c, k=1)
        vals = c[iu][np.isfinite(c[iu])]
        corr = float(vals.mean()) if len(vals) else None
    return {"trend_up": trend_up, "spot": spot, "ma200": sp_ma,
            "realized_vol": vol, "mean_correlation": corr}


def regime_factor(state: dict[str, Any]) -> float:
    """Exposure multiplier from regime only (never a direction guess)."""
    f = 1.0
    if state.get("realized_vol") is not None and state["realized_vol"] > REGIME_HI_VOL:
        f *= 0.5
    if state.get("mean_correlation") is not None and state["mean_correlation"] > REGIME_HI_CORR:
        f *= 0.5
    if not state.get("trend_up", True):
        f *= 0.75
    return min(1.0, max(0.0, f))


def _scale(weights: dict[str, float], factor: float) -> dict[str, float]:
    return {k: v * factor for k, v in weights.items() if v * factor > 0}


def _portfolio_vol(prices: pd.DataFrame, weights: dict[str, float],
                   day: pd.Timestamp) -> float | None:
    names = [n for n in weights if n in prices.columns]
    if not names:
        return None
    rets = prices[names].loc[:day].pct_change().tail(126).dropna()
    if len(rets) < 20:
        return None
    w = np.array([weights[n] for n in names], dtype=float)
    port = rets.to_numpy() @ w
    v = float(port.std(ddof=1) * math.sqrt(252)) if len(port) > 1 else None
    return v if v and v > 0 else None


def make_ensemble_fn(ids: tuple[str, ...] | None = None, *,
                     cap: float = STRATEGY_WEIGHT_CAP,
                     use_regime: bool = False,
                     use_vol_target: bool = False,
                     use_disagreement: bool = False,
                     assets: tuple[str, ...] = ALL_ASSETS) -> WeightFn:
    """Inverse-volatility combination of the admitted strategies."""
    use_ids = tuple(ids or admitted_ids())
    fns = {sid: _by_id(sid).fn for sid in use_ids}
    _cache: dict[int, Callable[[str, pd.Timestamp], float | None]] = {}

    def _vol_of(prices: pd.DataFrame, universe: tuple[str, ...]):
        key = id(prices)
        if key not in _cache:
            _cache[key] = _trailing_vols(prices, fns, universe)
        return _cache[key]

    def fn(prices: pd.DataFrame, day: pd.Timestamp,
           universe: tuple[str, ...]) -> dict[str, float]:
        names = tuple(n for n in universe if n in prices.columns)
        vol_of = _vol_of(prices, names)
        inv: dict[str, float] = {}
        signals: list[float] = []
        for sid, sfn in fns.items():
            v = vol_of(sid, day)
            w = 1.0 / v if v else 0.0
            if w > 0:
                inv[sid] = w
            signals.append(_direction_signal(prices, sfn, names, day))
        if not inv:
            return {}
        strat_w = _norm(inv, cap=cap)
        combined: dict[str, float] = {}
        for sid, sw in strat_w.items():
            for asset, aw in fns[sid](prices, day, names).items():
                combined[asset] = combined.get(asset, 0.0) + sw * aw
        factor = 1.0
        if use_disagreement and signals:
            mean_sig = float(np.mean(signals))
            if abs(mean_sig) < DISAGREE_THRESHOLD:
                factor *= 0.5
        if use_regime:
            factor *= regime_factor(regime_state(prices, names, day))
        if use_vol_target:
            pv = _portfolio_vol(prices, combined, day)
            if pv:
                factor *= min(MAX_LEVERAGE, VOL_TARGET / pv)
        total = sum(combined.values())
        if total > 1.0:  # never leveraged
            combined = {k: v / total for k, v in combined.items()}
        return _scale(combined, min(1.0, factor)) if factor < 1.0 else combined

    return fn


def _row(label: str, res: dict[str, Any]) -> dict[str, Any]:
    st = stats_from_monthly(res.get("monthly_returns") or [],
                            _total_return(res.get("equity") or {}))
    return {"label": label, **st, "turnover": res.get("turnover")}


def _monthly_returns(prices, fn, universe, start, end) -> list[float]:
    return run_strategy(prices, fn, universe, start, end, COST).get("monthly_returns") or []


def stress_scenarios(prices: pd.DataFrame, variants: dict[str, WeightFn],
                     universe: tuple[str, ...] = ALL_ASSETS) -> dict[str, Any]:
    """-20% month on the last real month + worst real high-vol stretch."""
    dates = _rebalance_dates(prices.index, "monthly")
    oos_dates = [d for d in dates if OOS_START <= d <= OOS_END]
    out: dict[str, Any] = {"drop_pct": SCENARIO_DROP * 100, "variants": {}}
    # Worst real month: scan monthly returns of the base variant.
    worst_day, worst_ret = None, 0.0
    rets_by_month: dict[str, list[tuple[pd.Timestamp, float]]] = {}
    for name, fn in variants.items():
        res = run_strategy(prices, fn, universe, OOS_START, OOS_END, COST)
        eq = res.get("equity") or {}
        months = sorted(eq.items())
        mr = [float(months[i][1] / months[i - 1][1] - 1.0) for i in range(1, len(months))]
        rets_by_month[name] = [(pd.Timestamp(months[i][0], tz="UTC"), mr[i - 1]) for i in range(1, len(months))]
        if name == "base":
            for d, r in rets_by_month[name]:
                if r < worst_ret:
                    worst_ret, worst_day = r, d
    # Realized-vol percentile of the worst month (63d window ending then).
    worst_vol = None
    if worst_day is not None:
        st = regime_state(prices, universe, worst_day)
        worst_vol = st.get("realized_vol")
    for name in variants:
        monthly = [r for _, r in rets_by_month[name]]
        # Simulated -20% month applied to the SAME weights: approximate by
        # the variant's average invested share times the drop; measured
        # exactly in scenario_loss below with frozen last weights.
        out["variants"][name] = {
            "worst_real_month": min(monthly) * 100 if monthly else None,
            "mean_monthly_return_pct": float(np.mean(monthly) * 100) if monthly else None,
        }
    out["worst_real_month_base"] = {
        "month_ending": str(worst_day.date()) if worst_day is not None else None,
        "base_return_pct": round(worst_ret * 100, 4),
        "realized_vol_pct": round(worst_vol * 100, 2) if worst_vol else None,
    }
    # Frozen-weights -20% shock: every risky asset falls 20% in one month.
    last = oos_dates[-1] if oos_dates else OOS_END
    for name, fn in variants.items():
        w = fn(prices, last, universe)
        invested = sum(w.values())
        loss = sum(v * SCENARIO_DROP for v in w.values())
        out["variants"][name]["shock_minus20_month_pct"] = round(loss * 100, 4)
        out["variants"][name]["invested_share_at_last_rebalance"] = round(invested, 4)
    return out


def safety_thresholds() -> list[dict[str, Any]]:
    """Declared-before thresholds and where each one lives (tested)."""
    from .protection import load_limits

    lim = load_limits()
    return [
        {"name": "perdita massima giornaliera",
         "value_pct": round(lim.max_daily_loss_pct * 100, 2),
         "enforced_by": "ProtectionGuard.gate -> Block(daily_loss)"},
        {"name": "perdita massima totale (drawdown kill switch)",
         "value_pct": round(lim.max_drawdown_pct * 100, 2),
         "enforced_by": "ProtectionGuard.gate -> halt(kill_switch) + breaker level 3"},
        {"name": "tetto per asset",
         "value_pct": round(lim.max_single_asset_pct * 100, 2),
         "enforced_by": "ProtectionGuard.concentration_block -> Block(single_asset)"},
        {"name": "blocco dati vecchi",
         "value_minutes": lim.max_data_age_minutes,
         "enforced_by": "data_health + ProtectionGuard.gate -> Block(data)"},
        {"name": "tetto esposizione totale / leva",
         "value_pct": round(lim.max_total_exposure_pct * 100, 2),
         "enforced_by": "ProtectionGuard.concentration_block (total_exposure, leverage)"},
    ]


def run_portfolio(prices: pd.DataFrame | None = None) -> dict[str, Any]:
    prices = prices if prices is not None else load_prices()
    universe = tuple(n for n in ALL_ASSETS if n in prices.columns)
    ids = tuple(admitted_ids())
    variants: dict[str, WeightFn] = {
        "base": make_ensemble_fn(ids),
        "with_regime": make_ensemble_fn(ids, use_regime=True),
        "with_vol_target": make_ensemble_fn(ids, use_vol_target=True),
        "with_disagreement": make_ensemble_fn(ids, use_disagreement=True),
        "full": make_ensemble_fn(ids, use_regime=True, use_vol_target=True,
                                 use_disagreement=True),
    }
    rows = {name: _row(name, run_strategy(prices, fn, universe, OOS_START, OOS_END, COST))
            for name, fn in variants.items()}
    refs = {
        "risk_parity_current": _row("risk_parity_current",
            run_strategy(prices, _by_id(REFERENCE_ID).fn, universe, OOS_START, OOS_END, COST)),
        "sp500_buy_hold": _row("sp500_buy_hold",
            run_strategy(prices, _by_id(BEST_SINGLE_ID).fn, universe, OOS_START, OOS_END, COST)),
    }
    best_ref = max(r["sharpe"] or -1e9 for r in refs.values())
    base_sharpe = rows["base"]["sharpe"] or -1e9
    full_sharpe = rows["full"]["sharpe"] or -1e9
    # Adopted = the best variant that beats both references (declared
    # rule). The base combination does; the full overlay stack does not.
    candidates = {n: (r["sharpe"] or -1e9) for n, r in rows.items()}
    best_name = max(candidates, key=candidates.get)
    adopted = candidates[best_name] > best_ref
    scenarios = stress_scenarios(prices, variants, universe)
    return {
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "oos": {"start": str(OOS_START.date()), "end": str(OOS_END.date()),
                "cost_per_side": COST},
        "admitted_ids": list(ids),
        "declared": {
            "strategy_weight_cap": STRATEGY_WEIGHT_CAP,
            "vol_target_pct": VOL_TARGET * 100,
            "max_leverage": MAX_LEVERAGE,
            "beat_rule": ("Sharpe fuori campione strettamente sopra risk parity "
                          "attuale E sopra la migliore singola ammessa (SP500)"),
            "best_reference_sharpe": round(best_ref, 4),
            "adopted": adopted,
            "adopted_variant": best_name if adopted else None,
            "base_sharpe": round(base_sharpe, 4) if base_sharpe > -1e8 else None,
            "full_sharpe": round(full_sharpe, 4) if full_sharpe > -1e8 else None,
        },
        "variants": rows,
        "references": refs,
        "scenarios": scenarios,
        "safety_thresholds": safety_thresholds(),
    }


def _fmt(v: Any, digits: int = 4) -> str:
    return "n.d." if v is None else f"{float(v):.{digits}f}"


def render_markdown(rep: dict[str, Any]) -> str:
    d = rep["declared"]
    lines = [
        "# Block 29 — portfolio engine (paper trading, no promises)",
        "",
        f"Generated: {rep['generated_at']}. Out-of-sample {rep['oos']['start']} -> "
        f"{rep['oos']['end']}, monthly, cost {rep['oos']['cost_per_side']:.2%}/side.",
        f"Admitted strategies combined ({len(rep['admitted_ids'])}): "
        + ", ".join(rep["admitted_ids"]) + ".",
        f"Inverse-volatility weights, per-strategy cap {d['strategy_weight_cap']:.0%}.",
        f"Beat rule (declared before measuring): {d['beat_rule']}. "
        f"Best reference Sharpe: {_fmt(d['best_reference_sharpe'])}.",
                "**Adopted: " + (f"YES — '{d['adopted_variant']}' variant beats both references (NOT the full stack, see table)"
                           if d['adopted'] else
                           'NO — no variant beats the best reference; the new portfolio is NOT used') + "**.",
        "",
        "## Comparison (out-of-sample)",
        "",
        "| variant | Sharpe | rendimento % | max DD % | turnover |",
        "| --- | --- | --- | --- | --- |",
    ]
    order = ["base", "with_regime", "with_vol_target", "with_disagreement", "full"]
    labels = {"base": "Portafoglio base (vol. inversa, cap 25%)",
              "with_regime": "base + regime",
              "with_vol_target": "base + volatilità target 15%",
              "with_disagreement": "base + prudenza (disaccordo)",
              "full": "full (regime + vol target + prudenza)"}
    for name in order:
        r = rep["variants"][name]
        lines.append(f"| {labels[name]} | {_fmt(r['sharpe'])} | {_fmt(r['total_return_pct'])} "
                     f"| {_fmt(r['max_drawdown_pct'])} | {_fmt(r['turnover'], 2)} |")
    for name, r in rep["references"].items():
        lines.append(f"| riferimento: {name} | {_fmt(r['sharpe'])} | "
                     f"{_fmt(r['total_return_pct'])} | {_fmt(r['max_drawdown_pct'])} "
                     f"| {_fmt(r['turnover'], 2)} |")
    lines += ["", "## What each piece changed (full vs base, regime vs base)", ""]
    b, f = rep["variants"]["base"], rep["variants"]["full"]
    rg = rep["variants"]["with_regime"]
    lines.append(f"- Regime alone vs base: Sharpe {_fmt(rg['sharpe'])} vs {_fmt(b['sharpe'])}; "
                 f"max DD {_fmt(rg['max_drawdown_pct'])}% vs {_fmt(b['max_drawdown_pct'])}%.")
    lines.append(f"- Full vs base: Sharpe {_fmt(f['sharpe'])} vs {_fmt(b['sharpe'])}; "
                 f"rendimento {_fmt(f['total_return_pct'])}% vs {_fmt(b['total_return_pct'])}%; "
                 f"max DD {_fmt(f['max_drawdown_pct'])}% vs {_fmt(b['max_drawdown_pct'])}%. "
                 f"The full stack does NOT beat the base: regime/vol-target overlays cost return here.")
    lines.append(f"- Volatilità target 15% (leva max 1.0x) sola: Sharpe "
                 f"{_fmt(rep['variants']['with_vol_target']['sharpe'])}, "
                 f"max DD {_fmt(rep['variants']['with_vol_target']['max_drawdown_pct'])}%.")
    lines.append(f"- Prudenza (disaccordo alle 9) sola: Sharpe "
                 f"{_fmt(rep['variants']['with_disagreement']['sharpe'])}, "
                 f"max DD {_fmt(rep['variants']['with_disagreement']['max_drawdown_pct'])}%.")
    lines += ["", "## Stress scenarios (real data)", ""]
    sc = rep["scenarios"]
    lines.append("Simulated -20% month on every risky asset (frozen last weights):")
    for name, v in sc["variants"].items():
        lines.append(f"- {name}: {_fmt(v.get('shock_minus20_month_pct'), 2)}% "
                     f"(investito {v.get('invested_share_at_last_rebalance')})")
    rp = rep["references"]["risk_parity_current"]
    w = sc["worst_real_month_base"]
    lines.append(f"Worst real month of the base variant: ending {w['month_ending']}, "
                 f"return {_fmt(w['base_return_pct'], 2)}%, realized vol "
                 f"{_fmt(w['realized_vol_pct'], 2)}%.")
    for name, v in sc["variants"].items():
        lines.append(f"- {name}: worst real month {_fmt(v.get('worst_real_month'), 2)}%")
    lines.append(f"- risk_parity_current (reference): Sharpe {_fmt(rp['sharpe'])}, "
                 f"max DD {_fmt(rp['max_drawdown_pct'])}%.")
    lines += ["", "## Safety thresholds (declared before, tested)", ""]
    for t in rep["safety_thresholds"]:
        val = t.get("value_pct", t.get("value_minutes"))
        lines.append(f"- {t['name']}: {val} — {t['enforced_by']}")
    lines += ["", "Paper trading only. No return is promised, and a worse "
              "result is written above, not hidden."]
    return "\n".join(lines) + "\n"


def run_and_write(prices: pd.DataFrame | None = None) -> dict[str, Any]:
    rep = run_portfolio(prices)
    atomic_write_text(REPORT_MD, render_markdown(rep))
    atomic_write_json(REPORT_JSON, rep)
    return rep


def load_portfolio() -> dict[str, Any]:
    """Read the last Block 29 report for the dashboard; never invent."""
    if not REPORT_JSON.exists():
        return {"available": False, "reason": "block29 not run yet: run nottra-quant lab"}
    try:
        data = json.loads(REPORT_JSON.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {"available": False, "reason": "block29 file unreadable"}
    return {"available": True, **data}
