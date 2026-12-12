"""Block 18: extended universe, same profiles, same out-of-sample window.

Reuses the declared Block 12 profiles (``profiles.py``) on two universes,
same window (second half of the common window), same 0.15% cost per side:
crypto-only (the 9 Block 9 assets already known to the agent) versus the
full universe (crypto + the 8 declared liquid ETF/stocks). Nothing is
re-declared here: caps, leverage and window rules come from Block 12.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from .extended_universe import extended_symbols
from .files import atomic_write_json, atomic_write_text
from .multiasset import ALL_ASSETS, common_window, load_prices
from .profiles import COST_PER_SIDE, MA_DAYS, PROFILES, _stats

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
BLOCK18_JSON = REPORTS / "block18_extended.json"
BLOCK18_MD = REPORTS / "block18-extended.md"

CRYPTO_ONLY: tuple[str, ...] = tuple(ALL_ASSETS)

# profiles._profile_monthly is hard-bound to ALL_ASSETS; this block measures
# an explicit universe, so the monthly engine is called the same way it is
# there, with the universe as a parameter instead of the constant.


def _monthly_for(prices: pd.DataFrame, universe: tuple[str, ...],
                 start: pd.Timestamp, end: pd.Timestamp, spec: dict[str, Any]) -> dict[str, Any]:
    from .multiasset_risk import _monthly_returns

    res = _monthly_returns(prices, universe, start, end, ma_days=MA_DAYS,
                           cost_per_side=COST_PER_SIDE, mode="risk_parity",
                           cap=spec["cap"])
    monthly = [float(r) for r in res["monthly_returns"]]
    lev = float(spec["leverage"])
    if lev != 1.0:
        monthly = [r * lev for r in monthly]
    return {"monthly_returns": monthly, "equity": res["equity"],
            "rebalances": res["rebalances"]}


def _self_checks(prices: pd.DataFrame, universe: tuple[str, ...],
                 start: pd.Timestamp, end: pd.Timestamp) -> dict[str, Any]:
    """Numeric self-checks: caps, leverage and window rules actually hold."""
    from .multiasset_risk import _target_weights

    max_weight = 0.0
    max_gross = 0.0
    checks_ok = True
    for _profile, spec in PROFILES.items():
        lev = float(spec["leverage"])
        cap = spec["cap"]
        day = start
        while day <= end:
            w = _target_weights(prices, day, MA_DAYS, universe, "risk_parity", cap=cap)
            if w:
                gross = sum(w.values()) * lev
                max_gross = max(max_gross, gross)
                if gross > lev + 1e-9:
                    checks_ok = False
                for asset_w in w.values():
                    max_weight = max(max_weight, asset_w * lev)
                    if cap is not None and asset_w * lev > cap * lev + 1e-9:
                        checks_ok = False
                    if asset_w < -1e-12:
                        checks_ok = False
            nxt = pd.Timestamp(day) + pd.offsets.MonthBegin(1)
            day = nxt.normalize()
            if day.day != 1:
                break
    return {"max_single_weight_gross": round(max_weight, 6),
            "max_gross_exposure": round(max_gross, 6),
            "caps_and_leverage_respected": bool(checks_ok)}


def evaluate_block18(prices: pd.DataFrame | None = None) -> dict[str, Any]:
    frame = prices if prices is not None else load_prices()
    extended = extended_symbols()
    available_extended = tuple(s for s in extended if s in frame.columns)
    full_universe = tuple(dict.fromkeys(CRYPTO_ONLY + available_extended))
    start, end = common_window(frame, MA_DAYS)
    mid = start + (end - start) / 2
    oos_start, oos_end = mid, end

    def run(universe: tuple[str, ...]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for prof_name, spec in PROFILES.items():
            res = _monthly_for(frame, universe, oos_start, oos_end, spec)
            stats = _stats(res["monthly_returns"], oos_start, oos_end)
            stats["label"] = spec["label"]
            stats["cap"] = spec["cap"]
            stats["leverage_declared"] = float(spec["leverage"])
            out[prof_name] = stats
        return out

    crypto = run(CRYPTO_ONLY)
    full = run(full_universe)
    diffs: dict[str, Any] = {}
    for prof_name in PROFILES:
        def _d(key: str, _n: str = prof_name) -> float | None:
            a, b = full[_n].get(key), crypto[_n].get(key)
            ok = isinstance(a, (int, float)) and isinstance(b, (int, float))
            return round(float(a) - float(b), 4) if ok else None

        diffs[prof_name] = {
            "return_pp": _d("total_return_pct"),
            "drawdown_pp": _d("max_drawdown_pct"),
            "worst_month_pp": _d("worst_month_pct"),
            "sharpe_diff": _d("sharpe"),
        }
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "declared_in": "configs/extended_universe.json + reports/block18-preregistration.md",
        "method": "Block 12 profiles unchanged (MA200 monthly risk parity, cost 0.15% per side), same out-of-sample window for both universes",
        "window": {"start": str(oos_start.date()), "end": str(oos_end.date()),
                   "kind": "second half of common window (fuori campione), same as Block 12"},
        "common_window_full": {"start": str(start.date()), "end": str(end.date())},
        "cost_per_side_pct": COST_PER_SIDE * 100.0,
        "crypto_only_universe": list(CRYPTO_ONLY),
        "full_universe": list(full_universe),
        "extended_symbols_declared": list(extended),
        "extended_symbols_available": list(available_extended),
        "crypto_only": crypto,
        "full_universe_results": full,
        "differences_full_minus_crypto_pp": diffs,
        "self_checks": _self_checks(frame, full_universe, oos_start, oos_end),
    }



def render_markdown(payload: dict[str, Any]) -> str:
    w = payload["window"]
    lines = [
        "# Block 18: universo esteso (crypto + ETF/azioni), fuori campione, costi inclusi",
        "",
        f"- generato: {payload['generated_at']}",
        f"- finestra fuori campione: {w['start']} -> {w['end']} (stessa di Block 12)",
        f"- costo per lato: {payload['cost_per_side_pct']:.2f}% a ogni cambio pesi",
        f"- universo crypto da solo ({len(payload['crypto_only_universe'])}): {', '.join(payload['crypto_only_universe'])}",
        f"- universo completo ({len(payload['full_universe'])}): {', '.join(payload['full_universe'])}",
        f"- strumenti estesi dichiarati: {', '.join(payload['extended_symbols_declared'])}",
        f"- strumenti estesi con dati in cache: {', '.join(payload['extended_symbols_available']) or 'nessuno'}",
        "",
        "| Profilo | Universo | Rendimento | Drawdown max | Peggior mese | Sharpe |",
        "|---|---|---|---|---|---|",
    ]
    for label, key in (("crypto da sole", "crypto_only"), ("universo completo", "full_universe_results")):
        for name in ("prudente", "equilibrato", "aggressivo"):
            p = payload[key][name]

            def fmt(v: Any, suffix: str = "%") -> str:
                return f"{v:+.2f}{suffix}" if isinstance(v, (int, float)) else "non misurato"

            sharpe_v = p.get('sharpe')
            sharpe_s = f"{sharpe_v:.2f}" if isinstance(sharpe_v, (int, float)) else "non misurato"
            lines.append(
                f"| {name} | {label} | {fmt(p.get('total_return_pct'))} | {fmt(p.get('max_drawdown_pct'))} | "
                f"{fmt(p.get('worst_month_pct'))} | {sharpe_s} |"
            )
    lines += ["", "## Differenza universo completo meno crypto da sole (punti percentuali)", "",
              "| Profilo | Rendimento (pp) | Drawdown (pp) | Peggior mese (pp) | Sharpe |",
              "|---|---|---|---|---|"]
    for name in ("prudente", "equilibrato", "aggressivo"):
        d = payload["differences_full_minus_crypto_pp"][name]
        lines.append(
            f"| {name} | {d['return_pp']} | {d['drawdown_pp']} | {d['worst_month_pp']} | {d['sharpe_diff']} |"
        )
    sc = payload["self_checks"]
    lines += [
        "",
        f"- autocontrolli sui tetti: peso singolo massimo {sc['max_single_weight_gross']}, "
        f"esposizione lorda massima {sc['max_gross_exposure']}, tetti e leva rispettati: {sc['caps_and_leverage_respected']}",
        "- Nessuna promessa di rendimento: questi numeri descrivono il passato misurato, non il futuro.",
        "- Dati azionari giornalieri, non intraday: attenzione a fuso e chiusura dei mercati USA.",
        "",
    ]
    return "\n".join(lines)


def write_block18(prices: pd.DataFrame | None = None) -> dict[str, Any]:
    payload = evaluate_block18(prices)
    REPORTS.mkdir(parents=True, exist_ok=True)
    atomic_write_json(BLOCK18_JSON, payload)
    atomic_write_text(BLOCK18_MD, render_markdown(payload))
    return payload
