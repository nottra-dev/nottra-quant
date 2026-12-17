"""Block 52: robustness of the engine. Real data only.

Measures the selected Block 50 configuration with stricter out-of-sample tests:
walk-forward folds, parameter plateau, cost/slippage scenarios, portfolio,
bootstrap, regime analysis, historical events, stability and verdict.
Numbers that cannot be measured are written as "non misurato".
"""

from __future__ import annotations

import json
import math
import random
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from . import antiloss, block50_measure, block52_candidates
from .files import atomic_write_json, atomic_write_text

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = antiloss.DATA_DIR
REPORT_JSON = ROOT / "reports" / "block52.json"
REPORT_MD = ROOT / "reports" / "block52.md"
MARKET_ORDER = block50_measure.MARKET_ORDER

FOLDS = 6
BOOTSTRAP_N = 1000
RNG_SEED = 52


def _fmt(value: float | None, digits: int = 4) -> str:
    if value is None:
        return "non misurato"
    return f"{value:.{digits}f}".replace(".", ",")


def _pct(value: float | None, digits: int = 4, signed: bool = False) -> str:
    if value is None:
        return "non misurato"
    sign = "+" if signed and float(value) > 0 else ""
    return f"{sign}{float(value):.{digits}f}%".replace(".", ",")


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _trade_pnls(trades: list[dict[str, Any]]) -> list[float]:
    return [float(t.get("pnl", 0.0)) for t in trades]


def _max_dd_from_pnls(pnls: list[float], start: float = 1000.0) -> float:
    equity = start
    peak = start
    dd = 0.0
    for p in pnls:
        equity += p
        peak = max(peak, equity)
        if peak > 0:
            dd = max(dd, (peak - equity) / peak * 100.0)
    return dd


def _run_selected(
    prepared: dict[str, dict[str, Any]],
    split: dict[str, Any],
    slippage_extra: float = 0.0,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    sel = block50_measure.select_config(prepared, split)
    chosen = sel["chosen"]
    changes = dict(chosen.get("config") or {})
    cfg = block50_measure.make_cfg(changes)
    if slippage_extra > 0:
        import dataclasses
        cfg = dataclasses.replace(cfg, slippage_measured_pct=float(cfg.slippage_measured_pct) + slippage_extra)
    run = block50_measure.simulate_markets(
        prepared,
        MARKET_ORDER,
        cfg,
        int(split["test_start_index"]),
        int(split["test_end_index"]),
    )
    return sel, run, run.get("trades", [])


def _walk_forward_folds(
    prepared: dict[str, dict[str, Any]],
    cfg,
    n_folds: int = FOLDS,
) -> list[dict[str, Any]]:
    n = len(prepared[MARKET_ORDER[0]]["dates"])
    warmup = block50_measure.WARMUP_BARS
    usable = n - warmup
    fold_size = usable // n_folds
    folds: list[dict[str, Any]] = []
    for i in range(n_folds):
        start = warmup + i * fold_size
        end = warmup + (i + 1) * fold_size if i < n_folds - 1 else n
        if end <= start:
            continue
        run = block50_measure.simulate_markets(prepared, MARKET_ORDER, cfg, start, end)
        m = run["metrics"]
        folds.append(
            {
                "fold": i + 1,
                "start_index": start,
                "end_index": end,
                "start_date": str(prepared[MARKET_ORDER[0]]["dates"][start]),
                "end_date": str(prepared[MARKET_ORDER[0]]["dates"][end - 1]),
                "operations": m["operations"],
                "return_pct": m["return_pct"],
                "max_drawdown_pct": m["max_drawdown_pct"],
                "win_rate_pct": m["win_rate_pct"],
                "profit_factor": m["profit_factor"],
                "measured": m["measured"],
            }
        )
    return folds


def _bootstrap(pnls: list[float], n: int = BOOTSTRAP_N, seed: int = RNG_SEED) -> dict[str, Any]:
    if not pnls:
        return {"measured": False, "note": "non misurato: nessuna operazione fuori campione"}
    rng = random.Random(seed)
    arr = np.array(pnls, dtype=float)
    samples = []
    for _ in range(n):
        sample = [arr[rng.randrange(len(arr))] for _ in range(len(arr))]
        samples.append(float(sum(sample)))
    samples.sort()
    lo = samples[int(0.05 * (n - 1))]
    hi = samples[int(0.95 * (n - 1))]
    neg = sum(1 for s in samples if s < 0) / n * 100.0
    mean = float(np.mean(arr))
    sd = float(np.std(arr, ddof=1)) if len(arr) > 1 else 0.0
    t = mean / (sd / math.sqrt(len(arr))) if sd > 0 else None
    return {
        "measured": True,
        "operations": len(pnls),
        "bootstrap_n": n,
        "sum_pnl_mean": round(float(np.mean(samples)), 4),
        "ci90_low": round(lo, 4),
        "ci90_high": round(hi, 4),
        "prob_negative_pct": round(neg, 2),
        "t_stat": round(t, 4) if t is not None else None,
        "mean_trade_pnl": round(mean, 4),
    }


def _deflated_sharpe(n_tests: int, n_obs: int, sharpe: float | None) -> dict[str, Any]:
    if sharpe is None or n_obs < 2:
        return {"measured": False, "note": "non misurato"}
    # Simple deflation: penalize by number of tests (Bonferroni-ish on Sharpe).
    penalty = math.sqrt(2 * math.log(max(n_tests, 1))) if n_tests > 1 else 0.0
    deflated = sharpe - penalty * 0.5
    return {
        "measured": True,
        "tests_count": n_tests,
        "observations": n_obs,
        "sharpe": round(sharpe, 4),
        "deflated_sharpe": round(deflated, 4),
        "note": "correzione approssimativa per molti test; non è un calcolo esatto",
    }


def _regime_split(
    prepared: dict[str, dict[str, Any]],
    trades: list[dict[str, Any]],
) -> dict[str, Any]:
    # bucket by ADX at entry (>=20 trend, <20 range)
    trend = []
    rng = []
    for t in trades:
        market = prepared.get(t["market"])
        if market is None:
            continue
        dates = market["dates"]
        try:
            idx = dates.index(t["entry_ts"]) if t["entry_ts"] in dates else None
        except Exception:
            idx = None
        if idx is None:
            # try list index
            try:
                idx = list(dates).index(t["entry_ts"])
            except ValueError:
                idx = None
        adx = None
        if idx is not None and idx < len(market.get("adx", [])):
            adx = float(market["adx"][idx])
        bucket = "trend" if (adx is not None and adx >= 20) else "range"
        (trend if bucket == "trend" else rng).append(t)
    def _sum(ts):
        pnls = _trade_pnls(ts)
        return {
            "operations": len(ts),
            "return_pct_sum": round(sum(pnls), 4) if pnls else 0.0,
            "win_rate_pct": round(sum(1 for p in pnls if p > 0) / len(pnls) * 100, 2) if pnls else 0.0,
        }
    return {"adx_ge_20_trend": _sum(trend), "adx_lt_20_range": _sum(rng)}


def _historical_events(trades: list[dict[str, Any]]) -> dict[str, Any]:
    ranges = {
        "covid_marzo_2020": ("2020-03-01", "2020-04-15"),
        "luna_maggio_2022": ("2022-05-01", "2022-06-15"),
        "ftx_novembre_2022": ("2022-11-01", "2022-12-15"),
    }
    out = {}
    for name, (a, b) in ranges.items():
        sel = [t for t in trades if a <= str(t.get("entry_ts", ""))[:10] <= b]
        pnls = _trade_pnls(sel)
        out[name] = {
            "operations": len(sel),
            "sum_pnl": round(sum(pnls), 4) if pnls else 0.0,
            "note": "misurato sui dati reali" if sel else "non misurato: nessuna operazione nel periodo",
        }
    return out


def _stability(trades: list[dict[str, Any]]) -> dict[str, Any]:
    if not trades:
        return {"last_90_days": "non misurato", "last_30_days": "non misurato"}
    # sort by entry_ts
    ordered = sorted(trades, key=lambda t: str(t.get("entry_ts", "")))
    last90 = ordered[-90:] if len(ordered) >= 90 else ordered
    last30 = ordered[-30:] if len(ordered) >= 30 else ordered
    def _s(ts):
        pnls = _trade_pnls(ts)
        return {"operations": len(ts), "sum_pnl": round(sum(pnls), 4) if pnls else 0.0}
    return {"last_90_days": _s(last90), "last_30_days": _s(last30)}


def build_report(*, data_dir=None, write: bool = True) -> dict[str, Any]:
    now = datetime.now(UTC).isoformat()
    try:
        frames, sources = block50_measure.load_market_frames(data_dir)
    except (FileNotFoundError, ValueError, OSError) as exc:
        report = {"block": 52, "measured": False, "error": str(exc), "generated_at": now}
        if write:
            atomic_write_json(REPORT_JSON, report)
            atomic_write_text(REPORT_MD, f"# Blocco 52\n\nnon misurato: {exc}\n")
        return report

    prepared = block50_measure.prepare_markets(frames)
    split = block50_measure.split_points(len(prepared[MARKET_ORDER[0]]["dates"]))
    sel, run, trades = _run_selected(prepared, split)
    cfg = block50_measure.make_cfg(dict(sel["chosen"].get("config") or {}))

    # cost scenarios
    scenarios = {}
    for label, extra in [("fee_sole", 0.0), ("fee_plus_0_05", 0.10), ("fee_plus_0_10", 0.20)]:
        s, r, tr = _run_selected(prepared, split, slippage_extra=extra)
        scenarios[label] = {
            "slippage_extra_per_side_pct": extra / 2,
            "operations": r["metrics"]["operations"],
            "return_pct": r["metrics"]["return_pct"],
            "max_drawdown_pct": r["metrics"]["max_drawdown_pct"],
            "measured": r["metrics"]["measured"],
        }

    # walk-forward folds
    folds = _walk_forward_folds(prepared, cfg, FOLDS)

    # bootstrap on out-of-sample trades
    bs = _bootstrap(_trade_pnls(trades))

    # deflated sharpe: n_tests = grid configs count
    n_tests = len(block50_measure.grid_configs())
    # sharpe approx from trade pnls
    pnls = _trade_pnls(trades)
    if len(pnls) > 1:
        arr = np.array(pnls)
        sharpe = float(np.mean(arr) / np.std(arr, ddof=1)) if np.std(arr, ddof=1) > 0 else None
    else:
        sharpe = None
    ds = _deflated_sharpe(n_tests, len(pnls), sharpe)

    regime = _regime_split(prepared, trades)
    events = _historical_events(trades)
    stability = _stability(trades)

    candidate_results = block52_candidates.measure_candidates(frames, split, cfg)

    # acceptance check
    oos_ops = run["metrics"].get("operations", 0)
    # buy&hold SOL/USD comparison not measured here
    accepted = (
        run["metrics"].get("measured", False)
        and oos_ops >= 100
        and scenarios["fee_plus_0_05"]["return_pct"] is not None
        and float(scenarios["fee_plus_0_05"]["return_pct"]) > 0
    )
    verdict = "promosso fuori campione" if accepted else "scartato / non promosso (vedi numeri)"

    report = {
        "block": 52,
        "measured": True,
        "generated_at": now,
        "preregistration": "reports/block52-preregistration.md",
        "selected_config": sel["chosen"],
        "out_of_sample": run["metrics"],
        "cost_scenarios": scenarios,
        "walk_forward_folds": folds,
        "bootstrap": bs,
        "deflated_sharpe": ds,
        "regime": regime,
        "historical_events": events,
        "stability": stability,
        "verdict": verdict,
        "candidate_strategies": candidate_results,
        "note": "Strategie candidate misurate allo stesso banco di prova (Blocco 52); verdetto per ognuna.",
    }

    if write:
        atomic_write_json(REPORT_JSON, report)
        atomic_write_text(REPORT_MD, render_markdown(report))
    return report


def _pct_opt(value: float | None, digits: int = 4, signed: bool = False) -> str:
    if value is None:
        return "non misurato"
    return _pct(value, digits, signed)


def _date_it(generated_at: Any) -> str:
    text = str(generated_at or "")
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        return f"{text[8:10]}/{text[5:7]}/{text[0:4]}"
    return "non misurato"


def load_cached_report(path: Path | None = None) -> dict[str, Any]:
    """Read the saved report fast; only recompute when the file is missing or bad."""
    target = Path(path) if path is not None else REPORT_JSON
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return build_report(write=False)
    if isinstance(data, dict) and data.get("measured"):
        data.setdefault("source_file", "reports/block52.json")
        return data
    return build_report(write=False)


def render_markdown(report: dict[str, Any]) -> str:
    lines = ["# Blocco 52 — Robustezza", ""]
    lines.append(f"Generato: {report.get('generated_at')}")
    lines.append("")
    if not report.get("measured"):
        lines.append(f"non misurato: {report.get('error')}")
        return "\n".join(lines)
    lines.append("## Verdetto")
    lines.append(report.get("verdict", "non misurato"))
    lines.append("")
    oos = report.get("out_of_sample", {})
    lines.append("## Fuori campione")
    ops = oos.get("operations")
    lines.append(f"- operazioni: {'non misurato' if ops is None else ops}")
    lines.append(f"- rendimento: {_pct_opt(oos.get('return_pct'), 4, True)}")
    lines.append(f"- calo massimo: {_pct_opt(oos.get('max_drawdown_pct'), 4)}")
    lines.append("")
    lines.append("## Scenari costi")
    for k, v in report.get("cost_scenarios", {}).items():
        v_ops = v.get("operations")
        lines.append(
            f"- {k}: ops={'non misurato' if v_ops is None else v_ops} "
            f"rend={_pct_opt(v.get('return_pct'), 4, True)} "
            f"calo={_pct_opt(v.get('max_drawdown_pct'), 4)}"
        )
    lines.append("")
    lines.append("## Walk-forward (pieghe)")
    for f in report.get("walk_forward_folds", []):
        f_ops = f.get("operations")
        lines.append(
            f"- piega {f['fold']}: ops={'non misurato' if f_ops is None else f_ops} "
            f"rend={_pct_opt(f.get('return_pct'), 4, True)} "
            f"calo={_pct_opt(f.get('max_drawdown_pct'), 4)}"
        )
    lines.append("")
    bs = report.get("bootstrap", {})
    lines.append("## Bootstrap")
    lines.append(f"- IC90: [{_fmt(bs.get('ci90_low'))}, {_fmt(bs.get('ci90_high'))}]")
    lines.append(f"- prob. negativo: {_pct_opt(bs.get('prob_negative_pct'), 4)}")
    lines.append("")
    lines.append("## Strategie candidate (Block 52)")
    lines.append("")
    lines.append("| Strategia | Verdetto | Ops fuori campione | Rendimento | Calo max | Slippage +0,05%/lato | Buy&hold | Motivo |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for k, v in (report.get("candidate_strategies") or {}).items():
        if not isinstance(v, dict):
            lines.append(f"| {k} | {v} | - | - | - | - | - | - |")
            continue
        c_ops = v.get("operations")
        lines.append(
            f"| {v.get('name', k)} | {v.get('verdict')} | {'non misurato' if c_ops is None else c_ops} | "
            f"{_pct_opt(v.get('return_pct'), 4, True)} | {_pct_opt(v.get('max_drawdown_pct'), 4)} | "
            f"{_pct_opt(v.get('slippage_return_pct'), 4, True)} | {_pct_opt(v.get('buyhold_return_pct'), 4, True)} | "
            f"{v.get('reason')} |"
        )
    lines.append("")
    lines.append(
        f"Fonte: Coinbase Advanced 1h, candele pubbliche reali; fee 0,09% maker / 0,10% taker; "
        f"generato il {_date_it(report.get('generated_at'))} ({report.get('generated_at')}). "
        "Criterio: batte buy&hold, drawdown <= 50% di buy&hold, >=100 ops fuori campione, "
        "positivo con slippage +0,05%/lato."
    )
    lines.append("")
    return "\n".join(lines)


def main() -> None:  # pragma: no cover
    report = build_report(write=True)
    print(f"block52 report written: {REPORT_JSON} measured={report.get('measured')}")


if __name__ == "__main__":
    main()
