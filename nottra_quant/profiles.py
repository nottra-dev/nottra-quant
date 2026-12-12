"""Block 12 C15: three declared profiles, measured out of sample.

Declared before measuring in ``reports/block12-preregistration.md``:

- prudente: frozen risk parity (Block 11), cap 40% per asset, leverage 1.0;
- equilibrato: risk parity without the 40% cap, leverage 1.0;
- aggressivo: risk parity, cap 50% before leverage, leverage 1.5.

Window: second half of the common window (out of sample against Block 10),
MA200 monthly, cost 0.15% per side. A forced pause is one episode where
month-end drawdown from peak reaches >= 10% (breaker level 2). Leverage is
applied as a gross multiplier on the weights; the declared ceiling for the
aggressivo profile is 1.5x (test C17).

B14: the same aggressivo monthly returns replayed with the three-level
breaker applied month by month, and without it. The difference is measured.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .files import atomic_write_json, atomic_write_text
from .multiasset import ALL_ASSETS, common_window, load_prices, split_halves
from .multiasset_risk import (
    _monthly_returns,
    stats_from_monthly,
)

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
PROFILES_JSON = REPORTS / "block12_profiles.json"
PROFILES_MD = REPORTS / "block12-profiles.md"

COST_PER_SIDE = 0.0015
MA_DAYS = 200
AGGRESSIVE_LEVERAGE = 1.5
AGGRESSIVE_CAP = 0.50
BREAKER_STOP_PCT = 10.0
BREAKER_CLOSE_PCT = 15.0
BREAKER_HYSTERESIS_PCT = 2.0

PROFILES: dict[str, dict[str, Any]] = {
    "prudente": {"cap": 0.40, "leverage": 1.0,
                 "label": "prudente (risk parity congelata, tetto 40%)"},
    "equilibrato": {"cap": None, "leverage": 1.0,
                    "label": "equilibrato (risk parity senza tetto 40%)"},
    "aggressivo": {"cap": AGGRESSIVE_CAP, "leverage": AGGRESSIVE_LEVERAGE,
                   "label": "aggressivo (risk parity, leva 1.5x, tetto 50%)"},
}


def _profile_monthly(prices: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp,
                     spec: dict[str, Any]) -> dict[str, Any]:
    """Monthly returns with the declared gross leverage applied."""
    res = _monthly_returns(prices, ALL_ASSETS, start, end, ma_days=MA_DAYS,
                           cost_per_side=COST_PER_SIDE, mode="risk_parity",
                           cap=spec["cap"])
    monthly = [float(r) for r in res["monthly_returns"]]
    lev = float(spec["leverage"])
    if lev != 1.0:
        # Gross exposure lev times the same weights: every monthly return
        # scales by lev (cash part stays cash, so this is exact for the
        # leveraged sleeve; costs were already charged by _monthly_returns).
        monthly = [r * lev for r in monthly]
    return {"monthly_returns": monthly, "equity": res["equity"],
            "rebalances": res["rebalances"]}


def _forced_pause_episodes(monthly: list[float]) -> int:
    """Episodes where month-end drawdown from peak >= 10% (breaker level 2)."""
    if not monthly:
        return 0
    eq = np.cumprod(1.0 + np.asarray(monthly, dtype=float))
    peak = np.maximum.accumulate(eq)
    dd = (eq / peak - 1.0) * 100.0
    episodes = 0
    above = False
    for value in dd:
        if value <= -BREAKER_STOP_PCT and not above:
            episodes += 1
            above = True
        elif value > -BREAKER_STOP_PCT:
            above = False
    return episodes


def _worst_month(monthly: list[float]) -> float | None:
    return round(min(monthly) * 100.0, 4) if monthly else None


def _stats(monthly: list[float], start: pd.Timestamp, end: pd.Timestamp) -> dict[str, Any]:
    if not monthly:
        return {"total_return_pct": None, "max_drawdown_pct": None,
                "worst_month_pct": None, "sharpe": None, "forced_pauses": 0,
                "months": 0}
    eq = np.cumprod(1.0 + np.asarray(monthly, dtype=float))
    total = round(float(eq[-1] - 1.0) * 100.0, 4)
    base = stats_from_monthly(monthly, total, start, end)
    base["worst_month_pct"] = _worst_month(monthly)
    base["forced_pauses"] = _forced_pause_episodes(monthly)
    base["months"] = len(monthly)
    # Worst drawdown episode length, in months (for the README worst case).
    peak = np.maximum.accumulate(eq)
    dd = eq / peak - 1.0
    worst_i = int(np.argmin(dd))
    peak_i = int(np.argmax(eq[: worst_i + 1])) if worst_i > 0 else 0
    base["worst_episode_months"] = worst_i - peak_i if worst_i else 0
    return base


def apply_breaker(monthly: list[float]) -> list[float]:
    """B14 replay: level 2 -> flat next month; level 3 -> flat until -13%.

    Hysteresis 2pp: once flat for level 3, trading resumes only when the
    drawdown from the protected peak falls below 15% - 2% = 13%.
    """
    out: list[float] = []
    value = 1.0
    peak = 1.0
    flat_next = False
    halted = False
    for ret in monthly:
        if halted or flat_next:
            out.append(0.0)
            flat_next = False
            dd_now = (value / peak - 1.0) * 100.0 if peak > 0 else 0.0
            if halted and dd_now > -(BREAKER_CLOSE_PCT - BREAKER_HYSTERESIS_PCT):
                halted = False
            continue
        value *= 1.0 + ret
        peak = max(peak, value)
        out.append(ret)
        dd = (value / peak - 1.0) * 100.0 if peak > 0 else 0.0
        if dd <= -BREAKER_CLOSE_PCT:
            halted = True
        elif dd <= -BREAKER_STOP_PCT:
            flat_next = True
    return out


def evaluate_profiles() -> dict[str, Any]:
    prices = load_prices()
    start_all, end_all = common_window(prices, MA_DAYS)
    _first, second = split_halves(start_all, end_all)
    start, end = second
    profiles: dict[str, Any] = {}
    for name, spec in PROFILES.items():
        raw = _profile_monthly(prices, start, end, spec)
        data = _stats(raw["monthly_returns"], start, end)
        data["label"] = spec["label"]
        data["cap"] = spec["cap"]
        data["leverage_declared"] = spec["leverage"]
        data["gross_exposure_max"] = round(float(spec["leverage"]), 4)
        profiles[name] = data
    # B14: aggressivo with and without the breaker.
    raw = _profile_monthly(prices, start, end, PROFILES["aggressivo"])
    unprotected = _stats(raw["monthly_returns"], start, end)
    protected_monthly = apply_breaker(raw["monthly_returns"])
    protected = _stats(protected_monthly, start, end)
    without = {
        "profile": "aggressivo",
        "with_breaker": {"total_return_pct": protected.get("total_return_pct"),
                         "max_drawdown_pct": protected.get("max_drawdown_pct")},
        "without_breaker": {"total_return_pct": unprotected.get("total_return_pct"),
                            "max_drawdown_pct": unprotected.get("max_drawdown_pct")},
        "drawdown_avoided_pct": (
            round(abs(float(unprotected["max_drawdown_pct"]))
                  - abs(float(protected["max_drawdown_pct"])), 4)
            if unprotected.get("max_drawdown_pct") is not None
            and protected.get("max_drawdown_pct") is not None else None),
        "method": ("monthly replay: drawdown >=10% -> flat next month; "
                   ">=15% -> flat until drawdown > -13% (isteresi 2pp)"),
    }
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "declared_in": "reports/block12-preregistration.md",
        "window": {"start": str(start.date()), "end": str(end.date()),
                   "kind": "second half of common window (fuori campione)"},
        "cost_per_side_pct": COST_PER_SIDE * 100.0,
        "profiles": profiles,
        "without_protections": without,
    }


def render_profiles(payload: dict[str, Any]) -> str:
    w = payload["window"]
    lines = [
        "# Block 12: tre profili, fuori campione, costi inclusi",
        "",
        f"- generato: {payload['generated_at']}",
        f"- finestra: {w['start']} -> {w['end']} ({w['kind']})",
        f"- costo per lato: {payload['cost_per_side_pct']:.2f}% a ogni cambio pesi",
        "- profili e soglie dichiarati prima della misura in reports/block12-preregistration.md",
        "- pausa forzata = episodio con drawdown di fine mese >= 10% (livello 2 del breaker)",
        "",
        "| Profilo | Rendimento | Drawdown max | Peggior mese | Sharpe | Pause forzate | Mesi |",
        "|---|---|---|---|---|---|---|",
    ]
    for name in ("prudente", "equilibrato", "aggressivo"):
        p = payload["profiles"][name]

        def fmt(key, suffix="%", row=None):
            v = (row or {}).get(key)
            return f"{v:+.2f}{suffix}" if isinstance(v, (int, float)) and key != "sharpe" else (
                f"{v:.2f}" if isinstance(v, (int, float)) else "non misurato")
        lines.append(
            f"| {p['label']} | {fmt('total_return_pct', row=p)} | {fmt('max_drawdown_pct', row=p)} | "
            f"{fmt('worst_month_pct', row=p)} | {fmt('sharpe', row=p)} | {p.get('forced_pauses', 'non misurato')} | {p.get('months', 'non misurato')} |"
        )
    wo = payload["without_protections"]
    lines += [
        "",
        "## B14: aggressivo con e senza protezioni (misurato)",
        "",
        f"- con breaker: rendimento {wo['with_breaker']['total_return_pct']}%, "
        f"drawdown max {wo['with_breaker']['max_drawdown_pct']}%",
        f"- senza breaker: rendimento {wo['without_breaker']['total_return_pct']}%, "
        f"drawdown max {wo['without_breaker']['max_drawdown_pct']}%",
        f"- drawdown evitato: {wo['drawdown_avoided_pct']} punti percentuali",
        f"- metodo: {wo['method']}",
        "",
        "- Nessuna promessa di rendimento: questi numeri descrivono il passato misurato, non il futuro.",
        "",
    ]
    return "\n".join(lines)


def write_profiles() -> dict[str, Any]:
    payload = evaluate_profiles()
    REPORTS.mkdir(parents=True, exist_ok=True)
    atomic_write_json(PROFILES_JSON, payload)
    atomic_write_text(PROFILES_MD, render_profiles(payload))
    return payload
