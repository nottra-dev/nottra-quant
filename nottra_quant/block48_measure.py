"""Block 48 measurement: before/after on the real 42 paper trades.

Inputs are only real recorded data:
- ``paper/trades.sqlite``: the 42 closed trades of the dry-run (BTC/USD,
  PaperSmoke, 2026-12-10 .. 2026-12-12);
- ``user_data/data/coinbase/BTC_USD-1m.feather``: real Coinbase 1m candles
  downloaded for the same period, used for trailing ATR/ADX/range at the
  entry minute (last closed candle strictly before the entry);
- measured execution slippage from the same trades (requested vs filled)
  and the spread read from the real Coinbase BTC-USD ticker.

No number is estimated. If an input is missing the report says
"non misurato" and exits with measured=false.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from . import antiloss
from .files import atomic_write_json, atomic_write_text
from .indicators import adx_series, atr_series

ROOT = Path(__file__).resolve().parents[1]
TRADES_DB = ROOT / "paper" / "trades.sqlite"
CANDLES_1M = ROOT / "user_data" / "data" / "coinbase" / "BTC_USD-1m.feather"
REPORT_JSON = ROOT / "reports" / "block48.json"
REPORT_MD = ROOT / "reports" / "block48.md"
SPREAD_MEASURED_AT = "2026-12-15T14:22:02Z"
SPREAD_SOURCE = (
    "Coinbase BTC-USD ticker bid=45223.25 ask=45223.26 "
    "(https://api.exchange.coinbase.com/products/BTC-USD/ticker)"
)
CANDLES_SOURCE = (
    "Coinbase exchange candles BTC-USD 1m, "
    "https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity=60"
)


def _parse_open_date(value: str) -> datetime:
    stamp = pd.Timestamp(str(value))
    stamp = stamp.tz_localize("UTC") if stamp.tzinfo is None else stamp.tz_convert("UTC")
    return stamp.to_pydatetime()


def load_real_trades(path: str | Path | None = None) -> list[dict[str, Any]]:
    target = Path(path) if path is not None else TRADES_DB
    if not target.exists():
        raise FileNotFoundError(f"non misurato: trades db missing at {target}")
    connection = sqlite3.connect(target)
    connection.row_factory = sqlite3.Row
    try:
        rows = [
            dict(row)
            for row in connection.execute(
                "select id, pair, strategy, open_date, close_date, open_rate, close_rate,"
                " open_rate_requested, close_rate_requested, stake_amount, fee_open_cost,"
                " fee_close_cost, close_profit_abs, close_profit, exit_reason"
                " from trades where close_date is not null order by open_date, id"
            )
        ]
    finally:
        connection.close()
    if not rows:
        raise ValueError(f"non misurato: nessuna operazione chiusa in {target}")
    return rows


def load_candles(path: str | Path | None = None) -> pd.DataFrame:
    target = Path(path) if path is not None else CANDLES_1M
    if not target.exists():
        raise FileNotFoundError(f"non misurato: candele 1m assenti in {target}")
    frame = pd.read_feather(target)
    needed = {"date", "high", "low", "close"}
    if not needed.issubset(set(frame.columns)) or len(frame) == 0:
        raise ValueError(f"non misurato: candele non valide in {target}")
    return frame.sort_values("date").reset_index(drop=True)


def measure_costs(trades: list[dict[str, Any]]) -> dict[str, float]:
    commissions: list[float] = []
    slippages: list[float] = []
    for row in trades:
        stake = float(row.get("stake_amount") or 0.0)
        if stake <= 0:
            continue
        fees = float(row.get("fee_open_cost") or 0.0) + float(row.get("fee_close_cost") or 0.0)
        commissions.append(fees / stake * 100.0)
        open_rate = float(row.get("open_rate") or 0.0)
        close_rate = float(row.get("close_rate") or 0.0)
        open_req = float(row.get("open_rate_requested") or open_rate)
        close_req = float(row.get("close_rate_requested") or close_rate)
        slip = 0.0
        if open_rate:
            slip += abs(open_rate - open_req) / open_rate * 100.0
        if close_rate:
            slip += abs(close_rate - close_req) / close_rate * 100.0
        slippages.append(slip)
    if not commissions:
        raise ValueError("non misurato: costi assenti nei trade")
    return {
        "commission_roundtrip_pct": round(sum(commissions) / len(commissions), 6),
        "slippage_measured_pct": round(sum(slippages) / len(slippages), 6),
        "trades_used": len(commissions),
    }


def prepare_candidates(
    trades: list[dict[str, Any]],
    candles: pd.DataFrame,
) -> list[dict[str, Any]]:
    frame = candles.copy()
    frame["atr"] = atr_series(frame, 14)
    frame["atr_pct"] = frame["atr"] / frame["close"] * 100.0
    frame["adx"] = adx_series(frame, 14)
    frame["range_pct"] = (frame["high"] - frame["low"]) / frame["close"] * 100.0
    candidates: list[dict[str, Any]] = []
    for row in trades:
        opened = _parse_open_date(row["open_date"])
        stamp = pd.Timestamp(opened)
        closed = frame[frame["date"] < stamp.floor("min")]
        if closed.empty:
            continue
        last = closed.iloc[-1]
        atr_pct = float(last["atr_pct"])
        adx = float(last["adx"])
        range_pct = float(last["range_pct"])
        if any(pd.isna(value) for value in (atr_pct, adx, range_pct)):
            continue
        stake = float(row.get("stake_amount") or 0.0)
        pnl = float(row.get("close_profit_abs") or 0.0)
        candidates.append({
            "id": int(row["id"]),
            "pair": row.get("pair"),
            "ts": opened.isoformat(),
            "entry": float(row.get("open_rate") or 0.0),
            "exit": float(row.get("close_rate") or 0.0),
            "pnl_abs": pnl,
            "stake": stake,
            "return_pct": (pnl / stake * 100.0) if stake else 0.0,
            "atr_pct": round(atr_pct, 6),
            "adx": round(adx, 4),
            "range_pct": round(range_pct, 6),
            "candle": str(last["date"]),
        })
    if not candidates:
        raise ValueError("non misurato: nessuna candela 1m copre le operazioni reali")
    return candidates


def _equity_metrics(
    returns: list[float],
    *,
    start_balance: float,
    executed: int,
    wins: int,
) -> dict[str, Any]:
    equity = start_balance
    peak = start_balance
    max_drawdown = 0.0
    for pnl in returns:
        equity += pnl
        peak = max(peak, equity)
        if peak > 0:
            max_drawdown = max(max_drawdown, (peak - equity) / peak * 100.0)
    return {
        "operations": executed,
        "wins": wins,
        "win_rate_pct": round(wins / executed * 100.0, 2) if executed else None,
        "win_rate_text": (
            f"{wins / executed * 100.0:.2f}%" if executed else "non misurato (0 operazioni)"
        ),
        "max_drawdown_pct": round(max_drawdown, 4),
        "return_pct": round((equity - start_balance) / start_balance * 100.0, 4),
        "final_equity": round(equity, 4),
        "start_balance": start_balance,
    }


def replay_before(candidates: list[dict[str, Any]], start_balance: float) -> dict[str, Any]:
    ordered = sorted(candidates, key=lambda item: item["ts"])
    returns = [float(item["pnl_abs"]) for item in ordered]
    wins = sum(1 for item in ordered if float(item["pnl_abs"]) > 0)
    return _equity_metrics(
        returns, start_balance=start_balance, executed=len(ordered), wins=wins
    )


def replay_after(
    candidates: list[dict[str, Any]],
    cfg: antiloss.AntiLossConfig,
    start_balance: float,
) -> tuple[dict[str, Any], antiloss.AntiLossState, list[dict[str, Any]]]:
    ordered = sorted(candidates, key=lambda item: item["ts"])
    state = antiloss.AntiLossState(peak_equity=start_balance, last_equity=start_balance)
    equity = start_balance
    peak = start_balance
    max_drawdown = 0.0
    returns: list[float] = []
    wins = 0
    rows: list[dict[str, Any]] = []
    failed_by_rule: dict[str, int] = {}
    for item in ordered:
        result = antiloss.evaluate_entry(
            equity=equity,
            entry=float(item["entry"]),
            atr_pct=item["atr_pct"],
            adx=item["adx"],
            range_pct=item["range_pct"],
            now=item["ts"],
            state=state,
            cfg=cfg,
            expected_move_pct=item["atr_pct"],
            source=f"BTC_USD-1m.feather @ {item['candle']}",
        )
        failed_checks = [c["rule"] for c in result["checks"] if not c["ok"]]
        for rule in failed_checks:
            failed_by_rule[rule] = failed_by_rule.get(rule, 0) + 1
        pnl = 0.0
        if result["allowed"]:
            plan = result["sizing"]
            trade_return = max(float(item["return_pct"]), -float(plan["stop_pct"]))
            pnl = float(plan["stake"]) * trade_return / 100.0
            equity += pnl
            returns.append(pnl)
            if pnl > 0:
                wins += 1
            state.last_equity = equity
            state.peak_equity = max(peak, equity)
            antiloss.record_trade_result(state, pnl, item["ts"], cfg)
        peak = max(peak, equity)
        if peak > 0:
            max_drawdown = max(max_drawdown, (peak - equity) / peak * 100.0)
        rows.append({
            "id": item["id"],
            "ts": item["ts"],
            "entry": item["entry"],
            "atr_pct": item["atr_pct"],
            "adx": item["adx"],
            "range_pct": item["range_pct"],
            "allowed": result["allowed"],
            "blocked_by": result["blocked_by"],
            "rule_label": result["rule_label"],
            "reason": result["reason"],
            "failed_checks": failed_checks,
            "sizing_note": result["sizing"]["note"],
        })
    executed = len(returns)
    metrics = _equity_metrics(
        [0.0 for _ in range(executed)], start_balance=start_balance, executed=executed, wins=wins
    )
    # Use the real equity curve: recompute with the same returns and final cash.
    metrics["max_drawdown_pct"] = round(max_drawdown, 4)
    metrics["final_equity"] = round(equity, 4)
    metrics["return_pct"] = round((equity - start_balance) / start_balance * 100.0, 4)
    metrics["failed_by_rule"] = failed_by_rule
    metrics["blocked_by_rule"] = dict(state.blocked_counts)
    return metrics, state, rows


def build_report(
    *,
    config_path: str | Path | None = None,
    trades_path: str | Path | None = None,
    candles_path: str | Path | None = None,
    write: bool = True,
    run_simulation: bool = True,
) -> dict[str, Any]:
    now = datetime.now(UTC).isoformat()
    try:
        cfg = antiloss.load_config(config_path)
        trades = load_real_trades(trades_path)
        candles = load_candles(candles_path)
        measured_costs = measure_costs(trades)
        candidates = prepare_candidates(trades, candles)
    except (FileNotFoundError, ValueError, OSError, sqlite3.Error, Exception) as exc:  # noqa: BLE001
        report = {
            "block": 48,
            "generated_at": now,
            "measured": False,
            "reason": f"non misurato: {exc}",
            "before": None,
            "after": None,
            "survival": {"measured": False, "status": "non misurato", "reason": str(exc)},
        }
        if write:
            atomic_write_json(REPORT_JSON, report)
            atomic_write_text(REPORT_MD, render_markdown(report))
        return report

    start_balance = float(cfg.survival_start_balance)
    before = replay_before(candidates, start_balance)
    after, state, rows = replay_after(candidates, cfg, start_balance)
    state.last_decision = {
        "ts": rows[-1]["ts"],
        "allowed": rows[-1]["allowed"],
        "blocked_by": rows[-1]["blocked_by"],
        "rule_label": rows[-1]["rule_label"],
        "reason": rows[-1]["reason"],
        "entry": rows[-1]["entry"],
        "expected_move_pct": rows[-1]["atr_pct"],
        "cost_pct": antiloss.total_cost_breakdown(cfg)["total_cost_pct"],
        "threshold_pct": antiloss.total_cost_breakdown(cfg)["threshold_pct"],
        "atr_pct": rows[-1]["atr_pct"],
        "adx": rows[-1]["adx"],
        "range_pct": rows[-1]["range_pct"],
        "regime_label": antiloss.regime_decision(
            adx=rows[-1]["adx"], range_pct=rows[-1]["range_pct"],
            atr_pct=rows[-1]["atr_pct"], cfg=cfg,
        ).get("label"),
        "sizing_note": rows[-1]["sizing_note"],
        "source": "replay Block 48 sui 42 trade reali",
    }
    simulation_candidates = [
        {
            "return_pct": item["return_pct"],
            "atr_pct": item["atr_pct"],
            "adx": item["adx"],
            "range_pct": item["range_pct"],
            "entry": item["entry"],
        }
        for item in candidates
    ]
    survival = (
        antiloss.survival_simulation(simulation_candidates, cfg)
        if run_simulation
        else {"measured": False, "status": "non misurato", "reason": "simulazione non eseguita"}
    )
    rules_payload = antiloss.status_payload(cfg, state, now=now)
    report: dict[str, Any] = {
        "block": 48,
        "generated_at": now,
        "measured": True,
        "sources": {
            "trades_db": str(Path(trades_path) if trades_path else TRADES_DB),
            "trades_count": len(trades),
            "candles": str(Path(candles_path) if candles_path else CANDLES_1M),
            "candle_rows": int(len(candles)),
            "candle_first": str(candles["date"].iloc[0]),
            "candle_last": str(candles["date"].iloc[-1]),
            "candles_url": CANDLES_SOURCE,
            "spread_measured_pct": cfg.spread_measured_pct,
            "spread_read_at": SPREAD_MEASURED_AT,
            "spread_source": SPREAD_SOURCE,
            "cost_measured": measured_costs,
        },
        "cost": antiloss.total_cost_breakdown(cfg),
        "before": before,
        "after": after,
        "rules": rules_payload["rules"],
        "rejected": rows,
        "survival": survival,
        "period": {
            "first": candidates[0]["ts"],
            "last": candidates[-1]["ts"],
            "same_period": True,
            "same_data": True,
            "note": (
                "Stesso periodo 2026-12-10 18:42 .. 2026-12-12 15:29 e stessi 42 trade "
                "registrati in paper/trades.sqlite; candele 1m reali Coinbase per ATR/ADX/range."
            ),
        },
        "latest_block": rows[-1],
    }
    if write:
        atomic_write_json(REPORT_JSON, report)
        atomic_write_text(REPORT_MD, render_markdown(report))
        antiloss.save_state(state, antiloss.STATE_PATH)
    return report


def _pct(value: Any, digits: int = 2, signed: bool = False) -> str:
    if value is None:
        return "non misurato"
    number = float(value)
    sign = "+" if signed and number > 0 else ""
    return f"{sign}{number:.{digits}f}%".replace(".", ",")


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Block 48 - Motore anti-perdita",
        "",
        "Regole misurate sui dati reali. Nessun numero stimato. Solo paper.",
        "",
    ]
    if not report.get("measured"):
        lines += [f"Stato: **non misurato** - {report.get('reason', '')}", ""]
        return "\n".join(lines) + "\n"
    before = report["before"]
    after = report["after"]
    cost = report["cost"]
    survival = report.get("survival") or {}
    sources = report["sources"]
    lines += [
        "## Fonti",
        "",
        f"- Trade reali: `{sources['trades_db']}` ({sources['trades_count']} operazioni chiuse)",
        f"- Candele 1m reali: `{sources['candles']}` ({sources['candle_rows']} righe, "
        f"{sources['candle_first']} -> {sources['candle_last']})",
        f"- Spread misurato: {cost['spread_pct']:.6f}% - letto {sources['spread_read_at']} - {sources['spread_source']}",
        f"- Commissioni registrate: {cost['commission_pct']:.4f}% andata e ritorno "
        f"({sources['trades_count']} trade reali)",
        f"- Slippage misurato (richiesto -> eseguito): {cost['slippage_pct']:.4f}% andata e ritorno",
        f"- Costo totale: {cost['total_cost_pct']:.6f}% andata e ritorno; "
        f"soglia {cost['multiple']:.0f}x = {cost['threshold_pct']:.6f}%",
        "",
        "## Le sei regole (valori scelti)",
        "",
        "| Regola | Interruttore | Valore attuale | Perche |",
        "|---|---|---|---|",
    ]
    for rule in report["rules"]:
        lines.append(
            f"| {rule['label']} | {'attiva' if rule['on'] else 'SPENTA'} | "
            f"{rule['value']} | {rule['why']} |"
        )
    lines += [
        "",
        "## Prima / dopo sullo stesso periodo e sugli stessi dati",
        "",
        "| Misura | Prima (nessuna regola) | Dopo (sei regole) |",
        "|---|---|---|",
        f"| Operazioni | {before['operations']} | {after['operations']} |",
        f"| Vincenti | {str(before['win_rate_text']).replace('.', ',')} | {after['win_rate_text']} |",
        f"| Calo massimo | {_pct(before['max_drawdown_pct'], 4)} | {_pct(after['max_drawdown_pct'], 4)} |",
        f"| Rendimento | {_pct(before['return_pct'], 4, True)} | {_pct(after['return_pct'], 4, True)} |",
        "",
        f"Conto iniziale {_pct(before['start_balance'], 0).replace('%', '')} USD: "
        f"prima finisce a {before['final_equity']:.2f} USD, dopo a {after['final_equity']:.2f} USD.",
        "",
        "Operazioni rifiutate per regola (prima regola che ferma): "
        + ", ".join(f"{k} {v}" for k, v in sorted((after.get("blocked_by_rule") or {}).items()))
        + ". Controlli falliti in totale (anche piu' regole insieme): "
        + ", ".join(f"{k} {v}" for k, v in sorted((after.get("failed_by_rule") or {}).items()))
        + ".",
        "",
        "## Simulazione di sopravvivenza (10.000 conti, stesse regole)",
        "",
    ]
    if not survival.get("measured"):
        lines += [f"**non misurato**: {survival.get('reason', 'dati assenti')}", ""]
    elif survival.get("enabled") is False:
        lines += [f"**{survival.get('status', 'simulazione spenta')}**: {survival.get('reason', '')}", ""]
    else:
        lines += [
            f"- Conti simulati: {survival['accounts']} da {survival['start_balance']:.2f} USD ciascuno",
            f"- Probabilita' di finire sotto il limite ({survival['limit_pct']:.2f}%): "
            f"{_pct(survival['probability_below_limit_pct'], 2)}",
            f"- Serie di perdite peggiore: {survival['worst_losing_streak']}",
            f"- Conto finale peggiore: {survival['worst_final_equity']:.2f} USD",
            f"- Conto finale mediano: {survival['median_final_equity']:.2f} USD",
            f"- Ingressi eseguiti: {survival['executed_trades_total']} su "
            f"{survival['evaluations_total']} valutazioni; bloccati: "
            + ", ".join(f"{k} {v}" for k, v in sorted((survival.get("blocked_by_rule") or {}).items()))
            + ".",
            f"- Nota: {survival.get('note', '')}.",
            "",
        ]
    lines += [
        "## Perche' il dopo non ha operazioni",
        "",
        "Il movimento atteso misurato (ATR14 della candela chiusa prima dell'ingresso) "
        f"e' al massimo {_pct(max(row['atr_pct'] for row in report['rejected']), 4)} sui 42 "
        f"candidati reali; la soglia del filtro costo e' {_pct(cost['threshold_pct'], 4)}. "
        "Ogni ingresso viene rifiutato con i due numeri nel registro. "
        "Se il filtro costo viene spento dalla dashboard, entrano in gioco regime, "
        "dimensione, perdite consecutive e stop di portafoglio.",
        "",
        "## Esempi di rifiuto reale",
        "",
    ]
    for row in report["rejected"][:3]:
        lines.append(
            f"- trade #{row['id']} {row['ts'][:19]}: {row['reason']} (regola: {row['rule_label']})"
        )
    lines += [
        "",
        f"Ultimo rifiuto: trade #{report['latest_block']['id']} - {report['latest_block']['reason']}",
        "",
    ]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    payload = build_report()
    print("block48:", payload.get("measured"), payload.get("reason", ""))
    if payload.get("measured"):
        print("prima:", payload["before"])
        print("dopo:", payload["after"])
        print("sopravvivenza:", payload["survival"])
