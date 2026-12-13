"""Block 26: strategy laboratory — one catalog, one engine, one gate.

Every strategy is a pure function ``(prices, day, universe) -> weights``
using only data up to ``day``. The same monthly engine runs them all:
same cached closes, same 0.15%/side cost, same rebalances. Two windows:

- out-of-sample (the admission window): 2023-05-07 -> 2026-12-12
- prior proof window:                    2019-01-01 -> 2023-05-06

Admission gate (written in reports/block26-gate.md before any run):
(a) out-of-sample Sharpe beats the current frozen risk parity measured
    with this same engine; (b) still positive net of 0.30%/side costs;
(c) prior-window total return not below -30%.

Paper trading only. No return promise anywhere: these are measured
numbers on cached historical closes, costs included.
"""
from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .files import atomic_write_json, atomic_write_text
from .multiasset import ALL_ASSETS, _rebalance_dates, load_prices

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
LAB_MD = REPORTS / "block26-lab.md"
LAB_JSON = REPORTS / "block26-lab.json"
GATE_MD = REPORTS / "block26-gate.md"

OOS_START = pd.Timestamp("2023-05-07", tz="UTC")
OOS_END = pd.Timestamp("2026-12-12", tz="UTC")
PRIOR_START = pd.Timestamp("2019-01-01", tz="UTC")
PRIOR_END = pd.Timestamp("2023-05-06", tz="UTC")
COST = 0.0015
COST_STRESS = 0.0030
PRIOR_COLLAPSE_PCT = -30.0
REFERENCE_ID = "risk_parity_ma200"

WeightFn = Callable[[pd.DataFrame, pd.Timestamp, tuple[str, ...]], dict[str, float]]


@dataclass(frozen=True)
class Strategy:
    sid: str
    name: str
    description: str
    fn: WeightFn
    params: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------- helpers
def _hist(prices: pd.DataFrame, name: str, day: pd.Timestamp) -> pd.Series:
    if name not in prices.columns:
        return pd.Series(dtype=float)
    return prices[name].loc[:day].dropna()


def _ma(prices: pd.DataFrame, name: str, day: pd.Timestamp, days: int) -> float | None:
    s = _hist(prices, name, day)
    if len(s) < days:
        return None
    return float(s.iloc[-days:].mean())


def _vol(prices: pd.DataFrame, name: str, day: pd.Timestamp, lookback: int = 126) -> float | None:
    s = _hist(prices, name, day)
    if len(s) < lookback + 1:
        return None
    rets = s.iloc[-(lookback + 1):].pct_change().dropna()
    if len(rets) < 20:
        return None
    v = float(rets.std()) * math.sqrt(252)
    return v if v > 0 else None


def _mom(prices: pd.DataFrame, name: str, day: pd.Timestamp, months: int) -> float | None:
    s = _hist(prices, name, day)
    back = months * 21
    if len(s) <= back:
        return None
    old = float(s.iloc[-1 - back])
    if old <= 0:
        return None
    return float(s.iloc[-1]) / old - 1.0


def _norm(weights: dict[str, float], cap: float | None = None) -> dict[str, float]:
    weights = {k: max(0.0, v) for k, v in weights.items() if v > 0}
    if not weights:
        return {}
    total = sum(weights.values())
    weights = {k: v / total for k, v in weights.items()}
    if cap is not None:
        for _ in range(50):
            over = {k: v for k, v in weights.items() if v > cap}
            if not over:
                break
            excess = sum(v - cap for v in over.values())
            for k in over:
                weights[k] = cap
            under = [k for k in weights if weights[k] < cap]
            room = cap * len(under) - sum(weights[k] for k in under)
            if room <= 0 or not under:
                break
            add = excess * (cap * len(under) - sum(weights[k] for k in under)) / max(room, 1e-12)
            scale = min(1.0, excess / max(room, 1e-12))
            base = sum(weights[k] for k in under) or 1e-12
            for k in under:
                weights[k] += excess * scale * (weights[k] / base)
            _ = add
            total2 = sum(weights.values())
            if total2 > 0:
                weights = {k: v / total2 for k, v in weights.items()}
    total = sum(weights.values())
    if total <= 0:
        return {}
    return {k: v / total for k, v in weights.items()}


def _eq(weights: dict[str, float]) -> dict[str, float]:
    if not weights:
        return {}
    return {k: 1.0 / len(weights) for k in weights}


def _scale_to_vol(prices: pd.DataFrame, weights: dict[str, float],
                  day: pd.Timestamp, target: float) -> dict[str, float]:
    port = 0.0
    for name, w in weights.items():
        v = _vol(prices, name, day)
        if v:
            port += w * v
    if port <= 0:
        return dict(weights)
    scale = min(1.0, target / port)
    return {k: v * scale for k, v in weights.items()}


def _cap40(weights: dict[str, float]) -> dict[str, float]:
    return _norm(_norm(weights), cap=0.40)


# ---------------------------------------------------------------- strategies
def _cash(prices: pd.DataFrame, day: pd.Timestamp, universe: tuple[str, ...]) -> dict[str, float]:
    return {}


def _equal_weight(prices: pd.DataFrame, day: pd.Timestamp, universe: tuple[str, ...]) -> dict[str, float]:
    names = [n for n in universe if len(_hist(prices, n, day)) >= 252]
    return _eq(dict.fromkeys(names, 1.0))


def _trend_eq(ma_days: int) -> WeightFn:
    def fn(prices: pd.DataFrame, day: pd.Timestamp, universe: tuple[str, ...]) -> dict[str, float]:
        held = []
        for n in universe:
            s = _hist(prices, n, day)
            m = _ma(prices, n, day, ma_days)
            if m is not None and len(s) and float(s.iloc[-1]) > m:
                held.append(n)
        return _eq(dict.fromkeys(held, 1.0))
    return fn


def _trend_rp(ma_days: int) -> WeightFn:
    def fn(prices: pd.DataFrame, day: pd.Timestamp, universe: tuple[str, ...]) -> dict[str, float]:
        held = []
        for n in universe:
            s = _hist(prices, n, day)
            m = _ma(prices, n, day, ma_days)
            if m is not None and len(s) and float(s.iloc[-1]) > m:
                held.append(n)
        inv = {}
        for n in held:
            v = _vol(prices, n, day)
            if v:
                inv[n] = 1.0 / v
        return _norm(inv) if inv else _eq(dict.fromkeys(held, 1.0))
    return fn


def _trend_rp_cap(prices: pd.DataFrame, day: pd.Timestamp, universe: tuple[str, ...]) -> dict[str, float]:
    return _cap40(_trend_rp(200)(prices, day, universe))


def _trend_slope(prices: pd.DataFrame, day: pd.Timestamp, universe: tuple[str, ...]) -> dict[str, float]:
    held = []
    for n in universe:
        s = _hist(prices, n, day)
        if len(s) < 221:
            continue
        ma_now = float(s.iloc[-200:].mean())
        ma_prev = float(s.iloc[-221:-21].mean())
        if float(s.iloc[-1]) > ma_now and ma_now > ma_prev:
            held.append(n)
    return _eq(dict.fromkeys(held, 1.0))


def _fast_slow(prices: pd.DataFrame, day: pd.Timestamp, universe: tuple[str, ...]) -> dict[str, float]:
    held = []
    for n in universe:
        fast = _ma(prices, n, day, 50)
        slow = _ma(prices, n, day, 200)
        if fast is not None and slow is not None and fast > slow:
            held.append(n)
    return _eq(dict.fromkeys(held, 1.0))


def _inv_vol(prices: pd.DataFrame, day: pd.Timestamp, universe: tuple[str, ...]) -> dict[str, float]:
    inv = {}
    for n in universe:
        v = _vol(prices, n, day)
        if v:
            inv[n] = 1.0 / v
    return _norm(inv)


def _min_var(prices: pd.DataFrame, day: pd.Timestamp, universe: tuple[str, ...]) -> dict[str, float]:
    # Lowest-volatility half, equal weight: a simple minimum-variance proxy.
    vols = {}
    for n in universe:
        v = _vol(prices, n, day)
        if v:
            vols[n] = v
    if not vols:
        return {}
    keep = sorted(vols, key=vols.get)[: max(1, len(vols) // 2)]
    return _norm({n: 1.0 / vols[n] for n in keep})


def _mom_topn(months: int, topn: int, positive_only: bool) -> WeightFn:
    def fn(prices: pd.DataFrame, day: pd.Timestamp, universe: tuple[str, ...]) -> dict[str, float]:
        moms = {}
        for n in universe:
            m = _mom(prices, n, day, months)
            if m is None:
                continue
            if positive_only and m <= 0:
                continue
            moms[n] = m
        keep = sorted(moms, key=moms.get, reverse=True)[:topn]
        return _eq(dict.fromkeys(keep, 1.0))
    return fn


def _dual_momentum(prices: pd.DataFrame, day: pd.Timestamp, universe: tuple[str, ...]) -> dict[str, float]:
    rel = _mom_topn(12, 3, positive_only=False)(prices, day, universe)
    if not rel:
        return {}
    held = {n: 1.0 for n in rel if (_mom(prices, n, day, 12) or 0) > 0}
    return _eq(held)


def _breakout(days: int) -> WeightFn:
    def fn(prices: pd.DataFrame, day: pd.Timestamp, universe: tuple[str, ...]) -> dict[str, float]:
        held = []
        for n in universe:
            s = _hist(prices, n, day)
            if len(s) < days + 1:
                continue
            high = float(s.iloc[-(days + 1):-1].max())
            if float(s.iloc[-1]) > high:
                held.append(n)
        return _eq(dict.fromkeys(held, 1.0))
    return fn


def _rsi_neutral(prices: pd.DataFrame, day: pd.Timestamp, universe: tuple[str, ...]) -> dict[str, float]:
    held = []
    for n in universe:
        s = _hist(prices, n, day)
        if len(s) < 15:
            continue
        r = s.iloc[-15:].pct_change().dropna()
        gains = r[r > 0].sum()
        losses = -r[r < 0].sum()
        if losses <= 0:
            continue
        rsi = 100.0 - 100.0 / (1.0 + gains / losses)
        if rsi < 35.0:
            held.append(n)  # oversold: buy the dip back toward the mean
    return _eq(dict.fromkeys(held, 1.0))


def _band_meanrev(prices: pd.DataFrame, day: pd.Timestamp, universe: tuple[str, ...]) -> dict[str, float]:
    held = []
    for n in universe:
        s = _hist(prices, n, day)
        if len(s) < 20:
            continue
        window = s.iloc[-20:]
        mean = float(window.mean())
        sd = float(window.std())
        if sd <= 0:
            continue
        if float(s.iloc[-1]) < mean - 2.0 * sd:
            held.append(n)
    return _eq(dict.fromkeys(held, 1.0))


def _vol_target(target: float) -> WeightFn:
    base = _trend_rp(200)

    def fn(prices: pd.DataFrame, day: pd.Timestamp, universe: tuple[str, ...]) -> dict[str, float]:
        return _scale_to_vol(prices, base(prices, day, universe), day, target)
    return fn


def _regime_filter(prices: pd.DataFrame, day: pd.Timestamp, universe: tuple[str, ...]) -> dict[str, float]:
    # Long-MA regime on SP500: risk-on = risk parity capped; risk-off = cash.
    m = _ma(prices, "SP500", day, 200)
    s = _hist(prices, "SP500", day)
    if m is None or not len(s) or float(s.iloc[-1]) <= m:
        return {}
    return _trend_rp_cap(prices, day, universe)


def _crypto_vs_equity(prices: pd.DataFrame, day: pd.Timestamp, universe: tuple[str, ...]) -> dict[str, float]:
    crypto = [n for n in universe if n in ("BTC", "ETH", "SOL", "BNB", "XRP")]
    equity = [n for n in universe if n in ("SP500", "SPY", "QQQ", "AAPL", "MSFT")]
    cvals = [_mom(prices, n, day, 6) for n in crypto]
    evals = [_mom(prices, n, day, 6) for n in equity]
    cvals = [v for v in cvals if v is not None]
    evals = [v for v in evals if v is not None]
    if not cvals or not evals:
        return {}
    cm, em = sum(cvals) / len(cvals), sum(evals) / len(evals)
    chosen = crypto if cm >= em else equity
    held = []
    for n in chosen:
        m = _ma(prices, n, day, 200)
        s = _hist(prices, n, day)
        if m is not None and len(s) and float(s.iloc[-1]) > m:
            held.append(n)
    return _eq(dict.fromkeys(held, 1.0))


def _sector_rotation(prices: pd.DataFrame, day: pd.Timestamp, universe: tuple[str, ...]) -> dict[str, float]:
    # Declared ETF sleeve, independent of the caller's universe: the rule
    # is "rotate among these ETFs", so it looks at prices directly.
    etfs = tuple(n for n in ("QQQ", "SPY", "IWM", "GLD", "TLT", "EFA") if n in prices.columns)
    return _mom_topn(6, 2, positive_only=True)(prices, day, etfs)


def _portfolio_stop(prices: pd.DataFrame, day: pd.Timestamp, universe: tuple[str, ...]) -> dict[str, float]:
    w = _trend_eq(200)(prices, day, universe)
    # Drawdown stop on BTC as the risk gauge: deep fall -> half exposure.
    s = _hist(prices, "BTC", day)
    if len(s) < 60:
        return w
    window = s.iloc[-60:]
    dd = float(window.iloc[-1]) / float(window.max()) - 1.0
    if dd < -0.20:
        return {k: v * 0.5 for k, v in w.items()}
    return w


def _single(name: str) -> WeightFn:
    def fn(prices: pd.DataFrame, day: pd.Timestamp, universe: tuple[str, ...]) -> dict[str, float]:
        if name not in prices.columns:
            return {}
        return {name: 1.0} if len(_hist(prices, name, day)) >= 200 else {}
    return fn


CATALOG: tuple[Strategy, ...] = (
    Strategy("cash", "Solo cassa", "100% cash, zero posizioni. The do-nothing reference: return 0, drawdown 0.", _cash),
    Strategy("equal_weight", "Peso uguale (buy & hold)", "Equal weight on every asset with at least a year of history, no filter.", _equal_weight),
    Strategy("trend_ma200_eq", "Trend MA200, peso uguale", "Hold only assets above their 200-day average, equal weight, else cash.", _trend_eq(200), {"ma_days": 200}),
    Strategy("trend_ma100_eq", "Trend MA100, peso uguale", "Same trend rule with a faster 100-day average.", _trend_eq(100), {"ma_days": 100}),
    Strategy("trend_ma50_eq", "Trend MA50, peso uguale", "Same trend rule with a fast 50-day average.", _trend_eq(50), {"ma_days": 50}),
    Strategy(REFERENCE_ID, "Risk parity MA200 (current)", "Trend MA200 filter, weight inverse to each asset volatility. The live reference the gate uses.", _trend_rp(200), {"ma_days": 200}),
    Strategy("risk_parity_cap40", "Risk parity MA200, cap 40%", "Risk parity MA200 with each asset capped at 40% of the portfolio.", _trend_rp_cap, {"cap": 0.40}),
    Strategy("trend_slope", "Trend MA200 + pendenza", "Hold only above MA200 AND the average is rising vs 21 days ago.", _trend_slope, {"ma_days": 200}),
    Strategy("fast_slow_50_200", "MA50 sopra MA200", "Hold only when the 50-day average is above the 200-day average, equal weight.", _fast_slow, {"fast": 50, "slow": 200}),
    Strategy("inv_vol", "Volatilità inversa", "No trend filter: weight inverse to recent volatility on all assets.", _inv_vol),
    Strategy("min_variance", "Minima varianza (metà più calma)", "Hold the calmer half of the universe, inverse-volatility weights.", _min_var),
    Strategy("momentum_3m_top3", "Momentum 3 mesi, top 3", "Top 3 assets by 3-month return, equal weight.", _mom_topn(3, 3, False), {"months": 3, "topn": 3}),
    Strategy("momentum_6m_top3", "Momentum 6 mesi, top 3", "Top 3 assets by 6-month return, equal weight.", _mom_topn(6, 3, False), {"months": 6, "topn": 3}),
    Strategy("momentum_12m_top3", "Momentum 12 mesi, top 3", "Top 3 assets by 12-month return, equal weight.", _mom_topn(12, 3, False), {"months": 12, "topn": 3}),
    Strategy("momentum_12m_positive", "Momentum 12 mesi, solo positivi", "All assets with positive 12-month return, equal weight, else cash.", _mom_topn(12, 99, True), {"months": 12}),
    Strategy("dual_momentum", "Dual momentum 12 mesi", "Top 3 by 12-month relative momentum, kept only if that return is positive.", _dual_momentum, {"months": 12, "topn": 3}),
    Strategy("breakout_20d", "Breakout 20 giorni", "Hold only assets at a new 20-day high, equal weight.", _breakout(20), {"days": 20}),
    Strategy("breakout_55d", "Breakout 55 giorni", "Hold only assets at a new 55-day high, equal weight.", _breakout(55), {"days": 55}),
    Strategy("rsi_oversold", "Ritorno alla media RSI", "Hold only oversold assets (RSI14 below 35): buy the dip.", _rsi_neutral, {"period": 14, "threshold": 35}),
    Strategy("band_meanrev", "Ritorno alla media (bande)", "Hold only assets more than 2 standard deviations below their 20-day mean.", _band_meanrev, {"window": 20, "sd": 2.0}),
    Strategy("vol_target_15", "Volatilità target 15%", "Risk parity MA200 scaled down toward 15% annual volatility (never leveraged).", _vol_target(0.15), {"vol_target": 0.15}),
    Strategy("vol_target_25", "Volatilità target 25%", "Risk parity MA200 scaled down toward 25% annual volatility (never leveraged).", _vol_target(0.25), {"vol_target": 0.25}),
    Strategy("regime_sp500", "Filtro regime SP500", "Risk parity capped only while SP500 is above its 200-day average, else cash.", _regime_filter, {"ma_days": 200}),
    Strategy("crypto_vs_equity", "Crypto contro azioni (6 mesi)", "Whole sleeve (crypto or equities) with the stronger 6-month momentum, trend-filtered.", _crypto_vs_equity, {"months": 6}),
    Strategy("sector_rotation", "Rotazione ETF (6 mesi)", "Top 2 of QQQ/SPY/IWM/GLD/TLT/EFA by 6-month return, positive only.", _sector_rotation, {"months": 6, "topn": 2}),
    Strategy("portfolio_stop", "Stop di portafoglio", "Trend MA200 equal weight, halved when BTC is over 20% below its 60-day high.", _portfolio_stop, {"stop_dd": -0.20}),
    Strategy("btc_buy_hold", "BTC compra e tieni", "100% BTC always. The concentrated reference.", _single("BTC")),
    Strategy("sp500_buy_hold", "SP500 compra e tieni", "100% SP500 always. The slow reference.", _single("SP500")),
)


# ---------------------------------------------------------------- engine
def run_strategy(prices: pd.DataFrame, fn: WeightFn, universe: tuple[str, ...],
                 start: pd.Timestamp, end: pd.Timestamp,
                 cost_per_side: float = COST) -> dict[str, Any]:
    """Monthly engine: signal at month end, fill at that close, cost per change."""
    dates_all = _rebalance_dates(prices.index, "monthly")
    dates = [d for d in dates_all if start <= d <= end]
    if len(dates) < 3:
        return {"equity": {}, "monthly_returns": [], "rebalances": 0, "turnover": 0.0}
    names = [n for n in universe if n in prices.columns]
    weights = dict(fn(prices, dates[0], tuple(names)))
    value = 1.0 * (1.0 - sum(weights.values()) * cost_per_side)
    equity: dict[str, float] = {str(dates[0].date()): round(value, 8)}
    turnover_total = sum(weights.values())
    cash_weight = 1.0 - sum(weights.values())
    for pos in range(1, len(dates)):
        day, nxt = dates[pos - 1], dates[pos]
        rets: dict[str, float] = {}
        for name in names:
            s = prices[name].dropna()
            before = s[s.index <= day]
            inside = s[(s.index > day) & (s.index <= nxt)]
            if before.empty or inside.empty:
                continue
            rets[name] = float(inside.iloc[-1] / before.iloc[-1] - 1.0)
        period_ret = sum(weights.get(n, 0.0) * rets.get(n, 0.0) for n in weights)
        value *= 1.0 + period_ret
        next_weights = dict(fn(prices, nxt, tuple(names)))
        drifted = {n: weights.get(n, 0.0) * (1.0 + rets.get(n, 0.0))
                   for n in set(weights) | set(next_weights)}
        total = sum(drifted.values()) + cash_weight
        drifted = {n: v / total for n, v in drifted.items()} if total > 0 else drifted
        # cash share drifts too: target cash vs drifted cash counts in turnover
        next_cash = 1.0 - sum(next_weights.values())
        drifted_cash = cash_weight / total if total > 0 else cash_weight
        turnover = sum(abs(next_weights.get(n, 0.0) - drifted.get(n, 0.0))
                       for n in set(next_weights) | set(drifted))
        turnover += abs(next_cash - drifted_cash)
        turnover_total += turnover
        value *= 1.0 - turnover * cost_per_side
        weights = dict(next_weights)
        cash_weight = next_cash
        equity[str(nxt.date())] = round(value, 8)
    eq = pd.Series(equity, dtype=float)
    monthly = [float(x) for x in eq.pct_change().dropna()]
    return {"equity": equity, "monthly_returns": monthly,
            "rebalances": len(dates), "turnover": round(turnover_total, 4)}


def stats_from_monthly(monthly: list[float], total_return_pct: float | None) -> dict[str, Any]:
    if len(monthly) < 3 or total_return_pct is None:
        return {"total_return_pct": total_return_pct, "sharpe": None,
                "max_drawdown_pct": None, "volatility_pct": None, "points": len(monthly)}
    arr = np.asarray(monthly, dtype=float)
    eq = np.cumprod(1.0 + arr)
    peak = np.maximum.accumulate(eq)
    dd = float(np.min(eq / peak - 1.0) * 100.0)
    std = float(arr.std(ddof=1)) if len(arr) > 1 else 0.0
    return {
        "total_return_pct": round(float(total_return_pct), 4),
        "sharpe": round(float(arr.mean() / std * math.sqrt(12)), 4) if std > 0 else None,
        "max_drawdown_pct": round(dd, 4),
        "volatility_pct": round(std * math.sqrt(12) * 100.0, 4) if std > 0 else None,
        "points": len(monthly),
    }


def _total_return(equity: dict[str, float]) -> float | None:
    if len(equity) < 2:
        return None
    vals = list(equity.values())
    if vals[0] <= 0:
        return None
    return float(vals[-1] / vals[0] - 1.0) * 100.0


def evaluate(prices: pd.DataFrame, universe: tuple[str, ...] = ALL_ASSETS) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for strat in CATALOG:
        oos = run_strategy(prices, strat.fn, universe, OOS_START, OOS_END, COST)
        stress = run_strategy(prices, strat.fn, universe, OOS_START, OOS_END, COST_STRESS)
        prior = run_strategy(prices, strat.fn, universe, PRIOR_START, PRIOR_END, COST)
        row = {
            "id": strat.sid,
            "name": strat.name,
            "description": strat.description,
            "params": dict(strat.params),
            "oos": stats_from_monthly(oos["monthly_returns"], _total_return(oos["equity"])),
            "oos_turnover": oos["turnover"],
            "stress_total_return_pct": round(_total_return(stress["equity"]), 4)
                if _total_return(stress["equity"]) is not None else None,
            "prior": stats_from_monthly(prior["monthly_returns"], _total_return(prior["equity"])),
        }
        rows.append(row)
    ref = next((r for r in rows if r["id"] == REFERENCE_ID), None)
    ref_sharpe = ref["oos"]["sharpe"] if ref else None
    for row in rows:
        reasons: list[str] = []
        sharpe = row["oos"]["sharpe"]
        if row["id"] == REFERENCE_ID:
            reasons.append("reference itself: it is the live baseline, not a candidate")
        elif sharpe is None or ref_sharpe is None or sharpe <= ref_sharpe:
            reasons.append(f"Sharpe fuori campione {sharpe} non batte il riferimento {ref_sharpe}")
        stress_ret = row["stress_total_return_pct"]
        if stress_ret is None or stress_ret <= 0:
            reasons.append(f"a costi 0,30%/lato rende {stress_ret}% (serve > 0)")
        prior_ret = row["prior"]["total_return_pct"]
        if prior_ret is None or prior_ret < PRIOR_COLLAPSE_PCT:
            reasons.append(f"periodo di prova crolla: {prior_ret}% (soglia {PRIOR_COLLAPSE_PCT}%)")
        row["admitted"] = not reasons
        row["verdict"] = "ammessa" if not reasons else "scartata"
        row["reasons"] = reasons
    rows.sort(key=lambda r: (r["oos"]["sharpe"] is None, -(r["oos"]["sharpe"] or -1e9)))
    return rows


def gate_reasons(sharpe: float | None, ref_sharpe: float | None,
                 stress_return_pct: float | None, prior_return_pct: float | None) -> list[str]:
    """The admission gate as a pure function (testable with invented cases)."""
    reasons: list[str] = []
    if sharpe is None or ref_sharpe is None or sharpe <= ref_sharpe:
        reasons.append("sharpe_non_batte_riferimento")
    if stress_return_pct is None or stress_return_pct <= 0:
        reasons.append("negativa_a_costi_030")
    if prior_return_pct is None or prior_return_pct < PRIOR_COLLAPSE_PCT:
        reasons.append("crollo_periodo_prova")
    return reasons


def render_markdown(rows: list[dict[str, Any]], generated_at: str,
                    ref_sharpe: float | None) -> str:
    admitted = sum(1 for r in rows if r["admitted"])
    lines = [
        "# Block 26 — strategy lab (paper trading, no promises)",
        "",
        f"Generated: {generated_at}. Engine: monthly rebalance, cost 0.15%/side "
        f"(stress 0.30%/side), same cached closes for every strategy.",
        f"Out-of-sample: {OOS_START.date()} -> {OOS_END.date()}. "
        f"Prior proof: {PRIOR_START.date()} -> {PRIOR_END.date()}.",
        "All numbers below come from `nottra-quant lab`; nothing is typed by hand.",
        f"Strategies tried: {len(rows)}. Admitted: {admitted}. Discarded: {len(rows) - admitted}.",
        f"Reference ({REFERENCE_ID}) out-of-sample Sharpe: {ref_sharpe}.",
        "Gate (reports/block26-gate.md, written before the first run): "
        "(a) beats the reference Sharpe out-of-sample, "
        "(b) still positive at 0.30%/side, "
        "(c) prior window not below -30%.",
        "",
        "| # | Strategy | ESITO | Sharpe (OOS) | Rendimento % (OOS) | Max DD % (OOS) | Turnover (OOS) | Rendimento % a 0,30%/lato | Rendimento % (prova) | Sharpe (prova) |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for i, r in enumerate(rows, start=1):
        oos, prior = r["oos"], r["prior"]
        def fmt(v: Any) -> str:
            return "n.d." if v is None else str(v)
        lines.append(
            f"| {i} | {r['name']} (`{r['id']}`) | {r['verdict']} | {fmt(oos['sharpe'])} | "
            f"{fmt(oos['total_return_pct'])} | {fmt(oos['max_drawdown_pct'])} | {fmt(r['oos_turnover'])} | "
            f"{fmt(r['stress_total_return_pct'])} | {fmt(prior['total_return_pct'])} | {fmt(prior['sharpe'])} |"
        )
    lines += ["", "## Discarded — reasons", ""]
    for r in rows:
        if not r["admitted"]:
            lines.append(f"- **{r['name']}** (`{r['id']}`): " + "; ".join(r["reasons"]))
    lines += ["", "## Admitted", ""]
    for r in rows:
        if r["admitted"]:
            lines.append(f"- **{r['name']}** (`{r['id']}`): {r['description']}")
    lines += [
        "",
        "## Catalog (plain words)",
        "",
    ]
    for r in rows:
        lines.append(f"- `{r['id']}` — {r['name']}: {r['description']} Params: {r['params'] or 'none'}.")
    lines.append("")
    lines.append("Paper trading only. Past measured windows are not a promise of future returns.")
    lines.append("")
    return "\n".join(lines)


def run_lab(prices: pd.DataFrame | None = None) -> dict[str, Any]:
    prices = prices if prices is not None else load_prices()
    rows = evaluate(prices)
    ref = next((r for r in rows if r["id"] == REFERENCE_ID), None)
    ref_sharpe = ref["oos"]["sharpe"] if ref else None
    generated_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    md = render_markdown(rows, generated_at, ref_sharpe)
    atomic_write_text(LAB_MD, md)
    payload = {
        "generated_at": generated_at,
        "oos": {"start": str(OOS_START.date()), "end": str(OOS_END.date()), "cost_per_side": COST},
        "prior": {"start": str(PRIOR_START.date()), "end": str(PRIOR_END.date()), "cost_per_side": COST},
        "stress_cost_per_side": COST_STRESS,
        "reference_sharpe": ref_sharpe,
        "strategies": rows,
    }
    atomic_write_json(LAB_JSON, payload)
    return payload


def load_lab() -> dict[str, Any]:
    """Read the last lab run for the dashboard; never invent numbers."""
    if not LAB_JSON.exists():
        return {"available": False, "reason": "lab not run yet: run nottra-quant lab"}
    try:
        import json as _json
        data = _json.loads(LAB_JSON.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {"available": False, "reason": "lab file unreadable"}
    data = {"available": True, **data}
    return data
