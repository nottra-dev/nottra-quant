"""Block 19: honest walk-forward versus fixed parameters.

The question: does the agent learn, or does it repeat fixed parameters?

Method (declared before measuring in ``reports/block19-preregistration.md``):
rolling windows on the Block 18 full universe (crypto + SPY, QQQ, IWM, EFA,
TLT, GLD, AAPL, MSFT), same monthly trend strategy, same 0.15% cost per side,
same engine as Block 18 (``_monthly_returns``).

- estimation window: 12 months right before a test block;
- test block: 3 months, then the window steps forward 3 months;
- candidate grid: MA length in (100, 150, 200, 250) days x cap in
  (None, 0.40), risk parity weights, leverage 1.0;
- selection rule (single declared criterion): highest Sharpe on the
  estimation window; ties -> highest total return; further ties -> the
  fixed candidate (MA200, cap 0.40). The test block is never used to fit;
- one test counts as one fold. The fixed parameters (``ma_days=200``,
  ``cap=0.40``) are the Block 12 "prudente" profile on the full universe.

"Stable" means (declared): pooled Sharpe above fixed AND a positive Sharpe
edge in more than half of the folds. Otherwise walk-forward stays inactive
(the agent keeps fixed parameters; the register still shows why).

No lookahead: candidates are scored with ``_monthly_returns`` on the
estimation window only; a fold's test returns come from the same engine run
on the test block with the chosen candidate. Prices after the estimation
window cannot enter the choice.

"Numero di operazioni" = position changes: every asset that enters or
leaves the portfolio at a month end counts 1 (``changes`` in the engine).

No promise of return. Offline: reads only the local daily cache.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from .extended_universe import extended_symbols
from .files import atomic_write_json, atomic_write_text
from .multiasset import ALL_ASSETS, _rebalance_dates, load_prices
from .multiasset_risk import _monthly_returns
from .profiles import COST_PER_SIDE, _stats

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
BLOCK19_JSON = REPORTS / "block19_walkforward.json"
BLOCK19_MD = REPORTS / "block19-walkforward.md"
REGISTER_MD = REPORTS / "block19-register.md"
SWITCH_PATH = ROOT / "configs" / "walkforward_switch.json"

MA_GRID = (100, 150, 200, 250)
CAP_GRID: tuple[float | None, ...] = (None, 0.40)
FIXED_MA = 200
FIXED_CAP = 0.40
EST_MONTHS = 12
TEST_MONTHS = 3
STEP_MONTHS = 3
PROFILE_PROXY = "prudente"  # Block 12 profile whose params = the fixed row.

CRYPTO_ONLY: tuple[str, ...] = tuple(ALL_ASSETS)


def _month_ends(prices: pd.DataFrame) -> list[pd.Timestamp]:
    """Monthly rebalance dates (month ends) of the price frame index."""
    return _rebalance_dates(prices.index, "monthly")


def full_universe(prices: pd.DataFrame) -> tuple[str, ...]:
    """Block 18 full universe: crypto 9 + declared extended with data."""
    extended = extended_symbols()
    available = tuple(s for s in extended if s in prices.columns)
    return tuple(dict.fromkeys(CRYPTO_ONLY + available)), list(extended), list(available)


def _first_test_month(prices: pd.DataFrame, universe: tuple[str, ...]) -> int:
    """Index into the month-end list of the first test block start.

    Needs 12 estimation month-ends before it and enough history so that the
    largest MA (250) can form at the start of estimation for the core assets
    of the Block 18 common window. Assets with short history are skipped by
    the engine (no invented prices). Returns -1 if there is no room.
    """
    ends = _month_ends(prices)
    core = ("BTC", "ETH", "XRP", "GOLD", "SILVER", "OIL", "SP500")
    need = max(MA_GRID) + 30  # observations before the first estimation end
    available_pos = 0
    for pos, day in enumerate(ends):
        ok = True
        for name in core:
            if name not in prices.columns:
                continue
            hist = prices[name].loc[:day].dropna()
            if len(hist) < need:
                ok = False
                break
        if ok:
            available_pos = pos
            break
    start_pos = available_pos + EST_MONTHS
    if start_pos + TEST_MONTHS > len(ends):
        return -1
    return start_pos


def _run(prices: pd.DataFrame, universe: tuple[str, ...],
         start: pd.Timestamp, end: pd.Timestamp,
         ma_days: int, cap: float | None) -> dict[str, Any]:
    res = _monthly_returns(prices, universe, start, end, ma_days=ma_days,
                           cost_per_side=COST_PER_SIDE, mode="risk_parity",
                           cap=cap)
    monthly = [float(r) for r in res["monthly_returns"]]
    stats = _stats(monthly, start, end)
    stats["changes"] = int(res.get("changes", 0))
    stats["rebalances"] = int(res.get("rebalances", 0))
    stats["monthly_returns"] = monthly
    # Total return from the equity curve (first point is after initial cost).
    eq = res.get("equity") or {}
    if eq:
        vals = list(eq.values())
        stats["total_return_pct"] = round(float(vals[-1] / vals[0] - 1.0) * 100.0, 4)
    return stats


def _better(candidate: dict[str, Any], best: dict[str, Any] | None,
            fixed: dict[str, Any]) -> bool:
    """Declared rule: Sharpe, then return, then the fixed candidate."""
    if best is None:
        return True
    for key in ("sharpe", "total_return_pct"):
        a = candidate.get(key)
        b = best.get(key)
        a = float(a) if isinstance(a, (int, float)) else float("-inf")
        b = float(b) if isinstance(b, (int, float)) else float("-inf")
        if abs(a - b) > 1e-9:
            return a > b
    return (candidate["ma_days"] == fixed["ma_days"]
            and candidate["cap"] == fixed["cap"]
            and not (best["ma_days"] == fixed["ma_days"] and best["cap"] == fixed["cap"]))


def choose_on_estimation(prices: pd.DataFrame, universe: tuple[str, ...],
                         est_start: pd.Timestamp, est_end: pd.Timestamp,
                         *, ma_grid: tuple[int, ...] = MA_GRID,
                         cap_grid: tuple[float | None, ...] = CAP_GRID,
                         fixed_ma: int = FIXED_MA,
                         fixed_cap: float | None = FIXED_CAP) -> dict[str, Any]:
    """Pick the candidate on the estimation window only. No test data here."""
    fixed = {"ma_days": fixed_ma, "cap": fixed_cap}
    best: dict[str, Any] | None = None
    scores: list[dict[str, Any]] = []
    for ma in ma_grid:
        for cap in cap_grid:
            stats = _run(prices, universe, est_start, est_end, ma, cap)
            row = {"ma_days": ma, "cap": cap,
                   "sharpe": stats.get("sharpe"),
                   "total_return_pct": stats.get("total_return_pct"),
                   "max_drawdown_pct": stats.get("max_drawdown_pct"),
                   "changes": stats.get("changes")}
            scores.append(row)
            if _better(row, best, fixed):
                best = row
    assert best is not None
    return {"chosen": best, "scores": scores, "fixed": fixed}


def _pooled_stats(monthly: list[float], changes: int, start: pd.Timestamp,
                  end: pd.Timestamp) -> dict[str, Any]:
    stats = _stats(monthly, start, end)
    stats["changes"] = changes
    stats["operations"] = changes
    stats.pop("monthly_returns", None)
    return stats


def evaluate_block19(prices: pd.DataFrame | None = None, *,
                     store_switch: bool = False) -> dict[str, Any]:
    frame = prices if prices is not None else load_prices()
    universe, declared_extended, available_extended = full_universe(frame)
    ends = _month_ends(frame)
    first_pos = _first_test_month(frame, universe)
    if first_pos < 0:
        raise ValueError("not enough history for 12+3 walk-forward windows")

    folds: list[dict[str, Any]] = []
    wf_monthly: list[float] = []
    fixed_monthly: list[float] = []
    wf_changes = 0
    fixed_changes = 0
    wf_beats = 0

    pos = first_pos
    fold_no = 0
    while pos + TEST_MONTHS <= len(ends):
        test_start = ends[pos]
        test_end = ends[pos + TEST_MONTHS - 1]
        est_start = ends[pos - EST_MONTHS]
        est_end = ends[pos - 1]

        choice = choose_on_estimation(frame, universe, est_start, est_end)
        chosen = choice["chosen"]

        wf = _run(frame, universe, test_start, test_end,
                  int(chosen["ma_days"]), chosen["cap"])
        fx = _run(frame, universe, test_start, test_end, FIXED_MA, FIXED_CAP)

        wf_monthly.extend(wf["monthly_returns"])
        fixed_monthly.extend(fx["monthly_returns"])
        wf_changes += int(wf["changes"])
        fixed_changes += int(fx["changes"])

        # Per-fold Sharpe edge (declared stability rule counts these).
        wf_sh = wf.get("sharpe")
        fx_sh = fx.get("sharpe")
        edge = None
        if isinstance(wf_sh, (int, float)) and isinstance(fx_sh, (int, float)):
            edge = round(float(wf_sh) - float(fx_sh), 4)
            if edge > 0:
                wf_beats += 1

        cap_word = "nessun tetto" if chosen["cap"] is None else f"{float(chosen['cap']):.0%}"
        reason_it = (
            "Sharpe più alto nella stima (12 mesi prima della prova); "
            f"scelti MA {chosen['ma_days']} giorni, tetto " + cap_word
        )
        if chosen["ma_days"] == FIXED_MA and chosen["cap"] == FIXED_CAP:
            reason_it = (
                "Nella stima nessuno batte i parametri fissi "
                "(MA 200 giorni, tetto 40%): restano quelli."
            )
        folds.append({
            "fold": fold_no,
            "estimation_start": str(est_start.date()),
            "estimation_end": str(est_end.date()),
            "test_start": str(test_start.date()),
            "test_end": str(test_end.date()),
            "chosen": {"ma_days": int(chosen["ma_days"]), "cap": chosen["cap"],
                       "sharpe_estimation": chosen.get("sharpe"),
                       "total_return_pct_estimation": chosen.get("total_return_pct")},
            "estimation_scores": choice["scores"],
            "reason_it": reason_it,
            "test_walkforward": {k: wf.get(k) for k in
                                 ("total_return_pct", "max_drawdown_pct",
                                  "worst_month_pct", "sharpe", "changes", "months")},
            "test_fixed": {k: fx.get(k) for k in
                           ("total_return_pct", "max_drawdown_pct",
                            "worst_month_pct", "sharpe", "changes", "months")},
            "sharpe_edge_walkforward_minus_fixed": edge,
        })
        fold_no += 1
        pos += STEP_MONTHS

    test_start_all = ends[first_pos]
    test_end_all = ends[pos - 1]
    wf_stats = _pooled_stats(wf_monthly, wf_changes, test_start_all, test_end_all)
    fixed_stats = _pooled_stats(fixed_monthly, fixed_changes, test_start_all, test_end_all)
    cash_stats = _pooled_stats([0.0] * len(wf_monthly), 0, test_start_all, test_end_all)
    cash_stats.update({"total_return_pct": 0.0, "max_drawdown_pct": 0.0,
                       "worst_month_pct": 0.0, "sharpe": None})

    wf_sharpe = wf_stats.get("sharpe")
    fx_sharpe = fixed_stats.get("sharpe")
    pooled_edge = None
    if isinstance(wf_sharpe, (int, float)) and isinstance(fx_sharpe, (int, float)):
        pooled_edge = round(float(wf_sharpe) - float(fx_sharpe), 4)
    n_folds = len(folds)
    stable = bool(
        pooled_edge is not None and pooled_edge > 0
        and n_folds > 0 and wf_beats * 2 > n_folds
    )

    # The switch: walk-forward is active in paper only when stable.
    if store_switch:
        SWITCH_PATH.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_json(SWITCH_PATH, {"enabled": stable,
                                        "reason_it": _verdict_line(stable, pooled_edge, wf_beats, n_folds),
                                        "updated_at": datetime.now(UTC).isoformat()})

    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "declared_in": "reports/block19-preregistration.md",
        "method": (
            "Walk-forward 12 mesi stima / 3 mesi prova, passo 3 mesi; griglia "
            "MA (100,150,200,250) x tetto (nessuno, 40%); risk parity; costi "
            "0,15% per lato; scelta solo sulla stima (Sharpe). Test mai usato "
            "per stimare. Nessuna promessa di rendimento."
        ),
        "grid": {"ma_days": list(MA_GRID), "cap": list(CAP_GRID),
                "fixed": {"ma_days": FIXED_MA, "cap": FIXED_CAP}},
        "windows": {"estimation_months": EST_MONTHS, "test_months": TEST_MONTHS,
                    "step_months": STEP_MONTHS, "folds": n_folds,
                    "test_start": str(test_start_all.date()),
                    "test_end": str(test_end_all.date())},
        "cost_per_side_pct": COST_PER_SIDE * 100.0,
        "universe": list(universe),
        "extended_symbols_declared": declared_extended,
        "extended_symbols_available": available_extended,
        "results": {
            "fixed": fixed_stats,
            "walkforward": wf_stats,
            "cash": cash_stats,
        },
        "walkforward_beats_fixed_folds": wf_beats,
        "pooled_sharpe_edge": pooled_edge,
        "walkforward_stable": stable,
        "walkforward_active": stable,
        "folds": folds,
    }


def _verdict_line(stable: bool, pooled_edge: float | None, beats: int, n_folds: int) -> str:
    if stable:
        return (
            "Walk-forward attivo in paper: Sharpe complessivo sopra i fissi "
            f"({pooled_edge:+.4f}) e vantaggio in {beats} finestre su {n_folds} "
            "(più della metà). Interruttore: configs/walkforward_switch.json."
        )
    return (
        "Walk-forward NON attivo: resta con i parametri fissi. "
        f"Vantaggio Sharpe complessivo: {pooled_edge}, finestre vinte: "
        f"{beats} su {n_folds} (serve più della metà)."
    )


def render_register(payload: dict[str, Any]) -> str:
    lines = [
        "# Block 19: registro dell'apprendimento (walk-forward)",
        "",
        f"- generato: {payload['generated_at']}",
        f"- dichiarazione: {payload['declared_in']}",
        f"- metodo: {payload['method']}",
        f"- prova complessiva: {payload['windows']['test_start']} -> {payload['windows']['test_end']} "
        f"({payload['windows']['folds']} finestre da 3 mesi)",
        f"- esito: {_verdict_line(payload['walkforward_stable'], payload['pooled_sharpe_edge'], payload['walkforward_beats_fixed_folds'], payload['windows']['folds'])}",
        "",
        "| Finestra | Stima | Prova | MA scelto | Tetto scelto | Motivo (italiano semplice) | Risultato prova walk-forward | Prova fissi |",
        "|---|---|---|---|---|---|---|---|",
    ]
    def val(value: Any, suffix: str = "") -> str:
        if value is None:
            return "non misurato"
        return f"{value}{suffix}"

    for fold in payload["folds"]:
        ch = fold["chosen"]
        wf = fold["test_walkforward"]
        fx = fold["test_fixed"]
        cap_txt = "nessuno" if ch["cap"] is None else f"{float(ch['cap']):.0%}"
        lines.append(
            f"| {fold['fold']} | {fold['estimation_start']} -> {fold['estimation_end']} | "
            f"{fold['test_start']} -> {fold['test_end']} | {ch['ma_days']} | {cap_txt} | "
            f"{fold['reason_it']} | rend. {val(wf.get('total_return_pct'), '%')} Sharpe {val(wf.get('sharpe'))} "
            f"DD {val(wf.get('max_drawdown_pct'), '%')} | rend. {val(fx.get('total_return_pct'), '%')} Sharpe {val(fx.get('sharpe'))} |"
        )
    lines += ["", "- Nessuna promessa di rendimento: numeri del passato misurato.", ""]
    return "\n".join(lines)


def render_markdown(payload: dict[str, Any]) -> str:
    w = payload["windows"]
    res = payload["results"]

    def fmt(v: Any, suffix: str = "%") -> str:
        return f"{v:+.2f}{suffix}" if isinstance(v, (int, float)) and suffix == "%" else (
            f"{v:.2f}" if isinstance(v, (int, float)) else "non misurato")

    lines = [
        "# Block 19: l'agente impara o ripete parametri fissi? (walk-forward onesto)",
        "",
        f"- generato: {payload['generated_at']}",
        f"- dichiarazione: {payload['declared_in']}",
        f"- metodo: {payload['method']}",
        f"- prova: {w['test_start']} -> {w['test_end']}, {w['folds']} finestre da {w['test_months']} mesi "
        f"(stima {w['estimation_months']} mesi, passo {w['step_months']} mesi)",
        f"- costo per lato: {payload['cost_per_side_pct']:.2f}% a ogni cambio pesi",
        f"- universo completo Block 18 ({len(payload['universe'])}): {', '.join(payload['universe'])}",
        "",
        "| Riga | Rendimento | Drawdown max | Peggior mese | Sharpe | Operazioni |",
        "|---|---|---|---|---|---|",
    ]
    for label, key in (("Parametri fissi (MA200, tetto 40%)", "fixed"),
                       ("Walk-forward (ricalibrato)", "walkforward"),
                       ("Nessuna operazione (cassa)", "cash")):
        r = res[key]
        lines.append(
            f"| {label} | {fmt(r.get('total_return_pct'))} | {fmt(r.get('max_drawdown_pct'))} | "
            f"{fmt(r.get('worst_month_pct'))} | {fmt(r.get('sharpe'), '')} | {r.get('operations', 'non misurato')} |"
        )
    lines += [
        "",
        f"- finestre vinte dal walk-forward: {payload['walkforward_beats_fixed_folds']} su {w['folds']}",
        f"- vantaggio Sharpe complessivo (walk-forward meno fissi): {payload['pooled_sharpe_edge']}",
        f"- walk-forward attivo in paper: {payload['walkforward_active']}",
        f"- perché: {_verdict_line(payload['walkforward_stable'], payload['pooled_sharpe_edge'], payload['walkforward_beats_fixed_folds'], w['folds'])}",
        "- Registro per finestra: reports/block19-register.md",
        "- Nessuna promessa di rendimento: questi numeri descrivono il passato misurato, non il futuro.",
        "- Dati azionari giornalieri, non intraday: attenzione a fuso e chiusura dei mercati USA.",
        "",
    ]
    return "\n".join(lines)


def write_block19(prices: pd.DataFrame | None = None, *, store_switch: bool = True) -> dict[str, Any]:
    payload = evaluate_block19(prices, store_switch=store_switch)
    REPORTS.mkdir(parents=True, exist_ok=True)
    atomic_write_json(BLOCK19_JSON, payload)
    atomic_write_text(BLOCK19_MD, render_markdown(payload))
    atomic_write_text(REGISTER_MD, render_register(payload))
    return payload


def load_register() -> dict[str, Any]:
    """Readable register for the dashboard. Declared absence, never invented."""
    path = BLOCK19_JSON
    if not path.exists():
        return {"available": False,
                "reason": "registro Block 19 non ancora generato: lancia "
                          "`nottra-quant walkforward19`",
                "folds": []}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"available": False, "reason": f"registro illeggibile: {exc}", "folds": []}
    folds = payload.get("folds")
    if not isinstance(folds, list):
        return {"available": False, "reason": "registro senza finestre", "folds": []}
    return {
        "available": True,
        "generated_at": payload.get("generated_at"),
        "walkforward_active": payload.get("walkforward_active"),
        "walkforward_stable": payload.get("walkforward_stable"),
        "pooled_sharpe_edge": payload.get("pooled_sharpe_edge"),
        "beat_folds": payload.get("walkforward_beats_fixed_folds"),
        "folds_total": (payload.get("windows") or {}).get("folds"),
        "results": payload.get("results"),
        "folds": folds,
    }


def walkforward_switch_enabled(path: Path | None = None) -> dict[str, Any]:
    """The on/off switch read by the paper cycle. Default off (declared)."""
    target = Path(path) if path is not None else SWITCH_PATH
    if not target.exists():
        return {"enabled": False,
                "reason_it": "interruttore assente: walk-forward spento "
                             "(parametri fissi, come prima del Block 19)"}
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"enabled": False, "reason_it": f"interruttore illeggibile: {exc}"}
    return {"enabled": bool(payload.get("enabled")),
            "reason_it": str(payload.get("reason_it") or "motivo non dichiarato"),
            "updated_at": payload.get("updated_at")}
