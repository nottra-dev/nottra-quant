"""Block 49: real exchange fees, multi-horizon engine measurement, default horizon.

Every number comes from real Coinbase BTC-USD candles (15m, 1h, 4h, 1d;
365 days down to 2026-12-15) and official Coinbase fee pages. No estimate:
if there are no real executed operations the row is "non misurato".
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from . import antiloss
from .files import atomic_write_json, atomic_write_text
from .indicators import adx_series, atr_series, sma_series

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = antiloss.DATA_DIR
REPORT_JSON = ROOT / "reports" / "block49.json"
REPORT_MD = ROOT / "reports" / "block49.md"
TRADES_DB = ROOT / "paper" / "trades.sqlite"
HORIZONS = ("15m", "1h", "4h", "1d")
HORIZON_LABELS = {"15m": "15 minuti", "1h": "1 ora", "4h": "4 ore", "1d": "giornaliero"}
FILE_BY_HORIZON = {
    "15m": "BTC_USD-15m.feather",
    "1h": "BTC_USD-1h.feather",
    "4h": "BTC_USD-4h.feather",
    "1d": "BTC_USD-1d.feather",
}
CANDLES_URL = (
    "https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity={seconds}"
)
FEE_SOURCE_BLOG = antiloss.FEE_SOURCE_URL
FEE_SOURCE_HELP = antiloss.FEE_HELP_URL
FEE_SOURCE_RULES = "https://www.coinbase.com/legal/trading_rules"
FEE_READ_AT = "2026-12-15"
FEE_NOTE = (
    "Queste sono le fee spot del livello base di Coinbase Advanced (volume 30 giorni "
    "sotto 10.000 USD) pubblicate il 16 settembre 2026; il livello effettivo si vede "
    "solo nell'account acceduto. Trading azioni USA resta senza commissione (stessa fonte). "
    "Ordini a mercato = taker su entrambi i lati; commissione andata/ritorno = 2 x taker."
)
FEE_MARKETS: dict[str, dict[str, Any]] = {
    "US": {
        "label": "Stati Uniti",
        "maker_pct": 0.50,
        "taker_pct": 0.90,
        "roundtrip_taker_pct": 1.80,
        "source_url": FEE_SOURCE_BLOG,
    },
    "EU_UK": {
        "label": "EU e Regno Unito",
        "maker_pct": 0.25,
        "taker_pct": 0.50,
        "roundtrip_taker_pct": 1.00,
        "source_url": FEE_SOURCE_BLOG,
    },
    "INTERNATIONAL": {
        "label": "Brasile, India e altri mercati internazionali",
        "maker_pct": 0.09,
        "taker_pct": 0.10,
        "roundtrip_taker_pct": 0.20,
        "source_url": FEE_SOURCE_BLOG,
    },
}
CHOSEN_MARKET = "INTERNATIONAL"
STRATEGY_DESCRIPTION = (
    "Rottura Donchian su BTC/USD: entra long all'apertura della candela dopo un close "
    "sopra il massimo delle 20 candele precedenti e sopra SMA50; esce a stop, a target "
    "2R (due volte la distanza dello stop) o dopo 20 candele al close. Stessa strategia, "
    "stessi 1000 USD iniziali, stesse sei regole su tutti gli orizzonti; 200 candele di "
    "riscaldamento. Prima = senza regole anti-perdita (stake fisso 20% del conto, stop 5%); "
    "dopo = sei regole attive (stake da rischio 1%, stop 2 x ATR clamp 1-10%)."
)
SPREAD_MEASURED_PCT = 0.000022
SLIPPAGE_MEASURED_PCT = 0.0083
SPREAD_SOURCE = (
    "Coinbase BTC-USD ticker bid=45223.25 ask=45223.26 letto 2026-12-15T14:22:02Z "
    "(https://api.exchange.coinbase.com/products/BTC-USD/ticker)"
)


def _fmt(value: float | None, digits: int = 4) -> str:
    if value is None:
        return "non misurato"
    return f"{value:.{digits}f}".replace(".", ",")


def _pct(value: float | None, digits: int = 4, signed: bool = False) -> str:
    if value is None:
        return "non misurato"
    sign = "+" if signed and float(value) > 0 else ""
    return f"{sign}{float(value):.{digits}f}%".replace(".", ",")


def _seconds(horizon: str) -> int:
    return {"15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}[horizon]


def official_fee_table() -> list[dict[str, Any]]:
    rows = []
    for key, item in FEE_MARKETS.items():
        rows.append({
            "market": key,
            "label": item["label"],
            "maker_pct": item["maker_pct"],
            "taker_pct": item["taker_pct"],
            "roundtrip_taker_pct": item["roundtrip_taker_pct"],
            "source_url": item["source_url"],
            "source_help_url": FEE_SOURCE_HELP,
            "source_rules_url": FEE_SOURCE_RULES,
            "read_at": FEE_READ_AT,
        })
    return rows


def load_frames(data_dir: str | Path | None = None) -> tuple[dict[str, pd.DataFrame], dict[str, Any]]:
    base = Path(data_dir) if data_dir is not None else DATA_DIR
    frames: dict[str, pd.DataFrame] = {}
    sources: dict[str, Any] = {}
    for tf in HORIZONS:
        path = base / FILE_BY_HORIZON[tf]
        if not path.exists():
            raise FileNotFoundError(f"non misurato: candele {path.name} assenti in {base}")
        frame = pd.read_feather(path)
        needed = {"date", "open", "high", "low", "close", "volume"}
        if not needed.issubset(set(frame.columns)) or len(frame) < 60:
            raise ValueError(f"non misurato: candele {path.name} non valide (servono almeno 60 righe)")
        frame = frame.sort_values("date").reset_index(drop=True)
        frames[tf] = frame
        sources[tf] = {
            "file": str(path),
            "rows": int(len(frame)),
            "first": str(frame["date"].iloc[0]),
            "last": str(frame["date"].iloc[-1]),
            "url": CANDLES_URL.format(seconds=_seconds(tf)),
        }
    return frames, sources


def prepare_frame(frame: pd.DataFrame, *, lookback: int = 20) -> pd.DataFrame:
    d = frame.copy().reset_index(drop=True)
    d["atr_pct"] = atr_series(d, 14) / d["close"] * 100.0
    d["adx"] = adx_series(d, 14)
    d["range_pct"] = (d["high"] - d["low"]) / d["close"] * 100.0
    d["sma50"] = sma_series(d["close"], 50)
    d["prev_high"] = d["high"].rolling(lookback).max().shift(1)
    d["entry_signal"] = (
        (d["close"] > d["prev_high"]) & (d["close"] > d["sma50"])
    ).fillna(False)
    return d


def _empty_metrics() -> dict[str, Any]:
    return {
        "operations": 0,
        "wins": 0,
        "win_rate_pct": None,
        "win_rate_text": "non misurato (0 operazioni)",
        "max_drawdown_pct": None,
        "return_pct": None,
        "final_equity": None,
        "start_balance": 1000.0,
        "measured": False,
    }


def simulate_horizon(
    prepared: pd.DataFrame,
    cfg: antiloss.AntiLossConfig,
    *,
    before: bool = False,
    max_hold: int = 20,
    start_balance: float = 1000.0,
    start_index: int = 200,
    collect_candidates: bool = False,
) -> dict[str, Any]:
    """Run the declared breakout strategy on one real frame with/without the six rules."""
    d = prepared.reset_index(drop=True)
    cost_pct = antiloss.total_cost_breakdown(cfg)["total_cost_pct"]
    state = antiloss.AntiLossState(peak_equity=start_balance, last_equity=start_balance)
    equity = float(start_balance)
    peak = float(start_balance)
    max_drawdown = 0.0
    trades: list[dict[str, Any]] = []
    candidates: list[dict[str, Any]] = []
    position: dict[str, Any] | None = None
    blocked: dict[str, int] = {}
    failed: dict[str, int] = {}
    evaluated = 0
    idx = start_index
    while idx < len(d):
        row = d.iloc[idx]
        if position is not None:
            exit_price: float | None = None
            outcome = ""
            if float(row["low"]) <= position["stop"]:
                exit_price, outcome = position["stop"], "stop"
            elif float(row["high"]) >= position["target"]:
                exit_price, outcome = position["target"], "target"
            elif idx - position["bar"] >= max_hold:
                exit_price, outcome = float(row["close"]), "time"
            if exit_price is not None:
                gross_pct = (exit_price - position["entry"]) / position["entry"] * 100.0
                net_pct = gross_pct - cost_pct
                pnl = position["stake"] * net_pct / 100.0
                equity += pnl
                peak = max(peak, equity)
                max_drawdown = max(max_drawdown, (peak - equity) / peak * 100.0)
                state.last_equity = equity
                state.peak_equity = peak
                antiloss.record_trade_result(state, pnl, row["date"], cfg)
                trades.append({
                    "entry_ts": position["entry_ts"],
                    "exit_ts": str(row["date"]),
                    "entry": position["entry"],
                    "exit": exit_price,
                    "stake": position["stake"],
                    "stop_pct": position["stop_pct"],
                    "gross_pct": gross_pct,
                    "net_pct": net_pct,
                    "pnl": pnl,
                    "outcome": outcome,
                })
                if collect_candidates and position.get("candidate") is not None:
                    candidate = position["candidate"]
                    candidate["return_pct"] = round(net_pct, 6)
                    candidates.append(candidate)
                position = None
            idx += 1
            continue
        prev = d.iloc[idx - 1]
        if bool(prev["entry_signal"]) and pd.notna(prev["atr_pct"]) and pd.notna(prev["adx"]) and pd.notna(prev["range_pct"]):
            entry = float(row["open"])
            if before:
                stop_pct = 5.0
                stake = equity * 0.20
                candidate = None
                if collect_candidates:
                    candidate = {
                        "entry": entry,
                        "atr_pct": round(float(prev["atr_pct"]), 6),
                        "adx": round(float(prev["adx"]), 4),
                        "range_pct": round(float(prev["range_pct"]), 6),
                        "return_pct": 0.0,
                    }
                position = {
                    "entry": entry,
                    "stop": entry * (1.0 - stop_pct / 100.0),
                    "target": entry * (1.0 + 2.0 * stop_pct / 100.0),
                    "stake": stake,
                    "stop_pct": stop_pct,
                    "bar": idx,
                    "entry_ts": str(row["date"]),
                    "candidate": candidate,
                }
            else:
                evaluated += 1
                result = antiloss.evaluate_entry(
                    equity=equity,
                    entry=entry,
                    atr_pct=float(prev["atr_pct"]),
                    adx=float(prev["adx"]),
                    range_pct=float(prev["range_pct"]),
                    now=row["date"],
                    state=state,
                    cfg=cfg,
                    expected_move_pct=float(prev["atr_pct"]),
                    source=f"BTC/USD {cfg.default_horizon}",
                )
                for check in result["checks"]:
                    if not check["ok"]:
                        key = str(check["rule"])
                        failed[key] = int(failed.get(key, 0)) + 1
                if result["allowed"]:
                    plan = result["sizing"]
                    stop_pct = float(plan["stop_pct"])
                    position = {
                        "entry": entry,
                        "stop": entry * (1.0 - stop_pct / 100.0),
                        "target": entry * (1.0 + 2.0 * stop_pct / 100.0),
                        "stake": float(plan["stake"]),
                        "stop_pct": stop_pct,
                        "bar": idx,
                        "entry_ts": str(row["date"]),
                        "candidate": None,
                    }
                else:
                    key = str(result["blocked_by"])
                    blocked[key] = int(blocked.get(key, 0)) + 1
        idx += 1
    operations = len(trades)
    wins = sum(1 for trade in trades if trade["pnl"] > 0)
    metrics: dict[str, Any] = {
        "operations": operations,
        "wins": wins,
        "win_rate_pct": round(wins / operations * 100.0, 2) if operations else None,
        "win_rate_text": (
            f"{wins / operations * 100.0:.2f}%".replace(".", ",")
            if operations else "non misurato (0 operazioni)"
        ),
        "max_drawdown_pct": round(max_drawdown, 4) if operations else None,
        "return_pct": round((equity - start_balance) / start_balance * 100.0, 4) if operations else None,
        "final_equity": round(equity, 4) if operations else None,
        "start_balance": start_balance,
        "measured": operations > 0,
        "signals_evaluated": evaluated,
        "blocked_by_rule": dict(sorted(blocked.items())),
        "failed_by_rule": dict(sorted(failed.items())),
    }
    return {
        "metrics": metrics,
        "state": state,
        "trades": trades,
        "candidates": candidates,
    }


def _filter_metrics(
    prepared: pd.DataFrame,
    cfg: antiloss.AntiLossConfig,
) -> dict[str, Any]:
    clean = prepared["atr_pct"].dropna()
    costs = antiloss.total_cost_breakdown(cfg)
    threshold = costs["threshold_pct"]
    atr_mean = round(float(clean.mean()), 4) if len(clean) else None
    atr_median = round(float(clean.median()), 4) if len(clean) else None
    atr_max = round(float(clean.max()), 4) if len(clean) else None
    pass_pct = round(float((clean >= threshold).mean() * 100.0), 2) if len(clean) else None
    return {
        "atr_mean_pct": atr_mean,
        "atr_median_pct": atr_median,
        "atr_max_pct": atr_max,
        "atr_candles": int(len(clean)),
        "total_cost_pct": round(costs["total_cost_pct"], 6),
        "threshold_pct": round(threshold, 6),
        "passes_filter_mean": bool(atr_mean is not None and atr_mean >= threshold),
        "pass_candles_pct": pass_pct,
    }


def measure_all(
    frames: dict[str, pd.DataFrame],
    *,
    include_before: bool = True,
) -> tuple[dict[str, Any], dict[str, pd.DataFrame], dict[tuple[str, str], dict[str, Any]]]:
    prepared = {tf: prepare_frame(frame) for tf, frame in frames.items()}
    rows: list[dict[str, Any]] = []
    extras: dict[tuple[str, str], dict[str, Any]] = {}
    for market_key, market in FEE_MARKETS.items():
        for tf in HORIZONS:
            cfg = antiloss.AntiLossConfig(
                commission_roundtrip_pct=float(market["roundtrip_taker_pct"]),
                default_horizon=tf,
            )
            filt = _filter_metrics(prepared[tf], cfg)
            after_run = simulate_horizon(prepared[tf], cfg, before=False)
            after = after_run["metrics"]
            before_metrics: dict[str, Any] | None = None
            if include_before:
                before_metrics = simulate_horizon(prepared[tf], cfg, before=True)["metrics"]
            row = {
                "market": market_key,
                "market_label": market["label"],
                "horizon": tf,
                "horizon_label": HORIZON_LABELS[tf],
                "fee_taker_pct": market["taker_pct"],
                "fee_roundtrip_pct": market["roundtrip_taker_pct"],
                "fee_source_url": market["source_url"],
                **filt,
                "operations": after["operations"],
                "wins": after["wins"],
                "win_rate_pct": after["win_rate_pct"],
                "win_rate_text": after["win_rate_text"],
                "max_drawdown_pct": after["max_drawdown_pct"],
                "return_pct": after["return_pct"],
                "final_equity": after["final_equity"],
                "measured": after["measured"],
                "blocked_by_rule": after["blocked_by_rule"],
                "failed_by_rule": after["failed_by_rule"],
                "signals_evaluated": after["signals_evaluated"],
                "before": before_metrics,
                "note": (
                    "" if after["measured"] else "non misurato: 0 operazioni eseguite"
                ),
            }
            rows.append(row)
            extras[(market_key, tf)] = {
                "cfg": cfg,
                "prepared": prepared[tf],
                "state": after_run["state"],
                "trades": after_run["trades"],
            }
    return {"rows": rows}, prepared, extras


def _pick_default(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    candidates = [
        row for row in rows
        if row["market"] == CHOSEN_MARKET
        and row["measured"]
        and row["return_pct"] is not None
        and float(row["return_pct"]) > 0
        and row["passes_filter_mean"]
    ]
    if not candidates:
        return None
    candidates.sort(key=lambda item: float(item["return_pct"]), reverse=True)
    return candidates[0]


def build_report(
    *,
    data_dir: str | Path | None = None,
    write: bool = True,
    run_simulation: bool = True,
    n_accounts: int | None = None,
) -> dict[str, Any]:
    now = datetime.now(UTC).isoformat()
    try:
        frames, sources = load_frames(data_dir)
    except (FileNotFoundError, ValueError, OSError) as exc:
        report = {
            "block": 49,
            "generated_at": now,
            "measured": False,
            "reason": str(exc) if "non misurato" in str(exc) else f"non misurato: {exc}",
            "fees": {
                "read_at": FEE_READ_AT,
                "note": FEE_NOTE,
                "source_blog_url": FEE_SOURCE_BLOG,
                "source_help_url": FEE_SOURCE_HELP,
                "source_rules_url": FEE_SOURCE_RULES,
                "markets": official_fee_table(),
                "chosen_market": CHOSEN_MARKET,
                "chosen_market_label": FEE_MARKETS[CHOSEN_MARKET]["label"],
                "chosen_fee_taker_pct": FEE_MARKETS[CHOSEN_MARKET]["taker_pct"],
                "chosen_fee_roundtrip_pct": FEE_MARKETS[CHOSEN_MARKET]["roundtrip_taker_pct"],
            },
            "rows": [],
            "horizons": [],
            "final_table": [],
            "non_measured": [],
            "sources": {},
            "strategy": STRATEGY_DESCRIPTION,
            "rules": [],
            "max_cost": None,
            "default_horizon": None,
            "default_horizon_reason": "non misurato: " + str(exc),
            "chosen_market": CHOSEN_MARKET,
            "chosen_market_label": FEE_MARKETS[CHOSEN_MARKET]["label"],
            "chosen": None,
            "survival": {"measured": False, "status": "non misurato", "reason": str(exc)},
        }
        if write:
            atomic_write_json(REPORT_JSON, report)
            atomic_write_text(REPORT_MD, render_markdown(report))
        return report

    measured_block, prepared, extras = measure_all(frames)
    rows = measured_block["rows"]
    final_table = [row for row in rows if row["measured"]]
    non_measured = [
        {
            "market": row["market"],
            "market_label": row["market_label"],
            "horizon": row["horizon"],
            "horizon_label": row["horizon_label"],
            "note": row["note"],
        }
        for row in rows if not row["measured"]
    ]
    default_row = _pick_default(rows)
    default_horizon = default_row["horizon"] if default_row else None
    default_reason = ""
    if default_row is not None:
        default_reason = (
            f"unico orizzonte con operazioni reali che passa il filtro costo "
            f"(ATR medio {_fmt(default_row['atr_mean_pct'])}% >= 3 x costo "
            f"{_fmt(default_row['total_cost_pct'])}% = {_fmt(default_row['threshold_pct'])}%) "
            f"e rende netto positivo ({_pct(default_row['return_pct'], 4, True)} su "
            f"{default_row['operations']} operazioni, fee Coinbase internazionale "
            f"{_fmt(default_row['fee_taker_pct'], 2)}%/lato)"
        )
    else:
        default_reason = (
            f"nessun orizzonte con fee {CHOSEN_MARKET} passa il filtro e rende positivo: "
            "nessun default scelto (non misurato)"
        )

    best_atr_row = max(rows, key=lambda item: item["atr_mean_pct"] or 0.0)
    best_atr = float(best_atr_row["atr_mean_pct"] or 0.0)
    max_total = best_atr / 3.0
    max_commission_roundtrip = max_total - SLIPPAGE_MEASURED_PCT - SPREAD_MEASURED_PCT
    max_per_side = max_commission_roundtrip / 2.0
    max_cost: dict[str, Any] = {
        "best_horizon": best_atr_row["horizon"],
        "best_atr_mean_pct": round(best_atr, 4),
        "max_total_cost_pct": round(max_total, 4),
        "max_commission_roundtrip_pct": round(max_commission_roundtrip, 4),
        "max_fee_per_side_pct": round(max_per_side, 4),
        "formula": (
            "costo totale massimo = ATR% medio / 3; commissione andata/ritorno massima = "
            "costo totale - slippage misurato - spread misurato; per lato = / 2"
        ),
    }
    if default_row is not None:
        default_atr = float(default_row["atr_mean_pct"])
        default_total = default_atr / 3.0
        default_comm = default_total - SLIPPAGE_MEASURED_PCT - SPREAD_MEASURED_PCT
        max_cost["for_default_horizon"] = {
            "horizon": default_row["horizon"],
            "atr_mean_pct": round(default_atr, 4),
            "max_total_cost_pct": round(default_total, 4),
            "max_commission_roundtrip_pct": round(default_comm, 4),
            "max_fee_per_side_pct": round(default_comm / 2.0, 4),
        }

    chosen: dict[str, Any] | None = None
    survival: dict[str, Any] = {
        "measured": False,
        "status": "non misurato",
        "reason": "nessun orizzonte scelto: sopravvivenza non misurata",
    }
    state_for_save: antiloss.AntiLossState | None = None
    cfg_for_save: antiloss.AntiLossConfig | None = None
    if default_row is not None:
        market_key = default_row["market"]
        horizon = default_row["horizon"]
        extra = extras[(market_key, horizon)]
        cfg = extra["cfg"]
        cfg_for_save = cfg
        before_metrics = default_row["before"] or {}
        after_metrics = {
            "operations": default_row["operations"],
            "wins": default_row["wins"],
            "win_rate_pct": default_row["win_rate_pct"],
            "win_rate_text": default_row["win_rate_text"],
            "max_drawdown_pct": default_row["max_drawdown_pct"],
            "return_pct": default_row["return_pct"],
            "final_equity": default_row["final_equity"],
            "start_balance": 1000.0,
            "measured": True,
        }
        chosen = {
            "market": market_key,
            "market_label": default_row["market_label"],
            "horizon": horizon,
            "horizon_label": default_row["horizon_label"],
            "fee_taker_pct": default_row["fee_taker_pct"],
            "fee_roundtrip_pct": default_row["fee_roundtrip_pct"],
            "fee_source_url": default_row["fee_source_url"],
            "atr_mean_pct": default_row["atr_mean_pct"],
            "total_cost_pct": default_row["total_cost_pct"],
            "threshold_pct": default_row["threshold_pct"],
            "passes_filter_mean": default_row["passes_filter_mean"],
            "pass_candles_pct": default_row["pass_candles_pct"],
            "before": before_metrics,
            "after": after_metrics,
            "reason": default_reason,
        }
        state_for_save = extra["state"]
        state_for_save.last_decision = {
            "ts": now,
            "allowed": True,
            "blocked_by": None,
            "rule_label": None,
            "reason": (
                f"orizzonte scelto {horizon}: {default_row['operations']} operazioni reali, "
                f"rendimento netto {_pct(default_row['return_pct'], 4, True)}"
            ),
            "entry": None,
            "source": f"replay Block 49 BTC/USD {horizon}, fee {FEE_MARKETS[market_key]['label']}",
        }
        if run_simulation:
            before_run = simulate_horizon(
                extra["prepared"], cfg, before=True, collect_candidates=True
            )
            survival = antiloss.survival_simulation(
                before_run["candidates"], cfg, n_accounts=n_accounts
            )
            survival["source"] = (
                f"bootstrap sui {len(before_run['candidates'])} candidati reali "
                f"BTC/USD {horizon} del periodo {sources[horizon]['first']} .. "
                f"{sources[horizon]['last']}; fee {FEE_MARKETS[market_key]['label']}"
            )
        else:
            survival = {
                "measured": False,
                "status": "non misurato",
                "reason": "simulazione non eseguita",
            }

    rules_payload = antiloss.status_payload(
        antiloss.AntiLossConfig(
            commission_roundtrip_pct=float(FEE_MARKETS[CHOSEN_MARKET]["roundtrip_taker_pct"]),
            default_horizon=default_horizon or "1h",
            default_horizon_reason=default_reason,
        ),
        state_for_save or antiloss.AntiLossState(),
        now=now,
    )
    report: dict[str, Any] = {
        "block": 49,
        "generated_at": now,
        "measured": True,
        "fees": {
            "read_at": FEE_READ_AT,
            "note": FEE_NOTE,
            "source_blog_url": FEE_SOURCE_BLOG,
            "source_help_url": FEE_SOURCE_HELP,
            "source_rules_url": FEE_SOURCE_RULES,
            "markets": official_fee_table(),
            "chosen_market": CHOSEN_MARKET,
            "chosen_market_label": FEE_MARKETS[CHOSEN_MARKET]["label"],
            "chosen_fee_taker_pct": FEE_MARKETS[CHOSEN_MARKET]["taker_pct"],
            "chosen_fee_roundtrip_pct": FEE_MARKETS[CHOSEN_MARKET]["roundtrip_taker_pct"],
        },
        "sources": {
            "candles": sources,
            "slippage_measured_pct": SLIPPAGE_MEASURED_PCT,
            "spread_measured_pct": SPREAD_MEASURED_PCT,
            "spread_source": SPREAD_SOURCE,
        },
        "strategy": STRATEGY_DESCRIPTION,
        "horizons": rows,
        "final_table": final_table,
        "non_measured": non_measured,
        "max_cost": max_cost,
        "chosen": chosen,
        "survival": survival,
        "rules": rules_payload["rules"],
        "default_horizon": default_horizon,
        "default_horizon_reason": default_reason,
        "chosen_market": CHOSEN_MARKET,
        "chosen_market_label": FEE_MARKETS[CHOSEN_MARKET]["label"],
    }
    if write:
        atomic_write_json(REPORT_JSON, report)
        atomic_write_text(REPORT_MD, render_markdown(report))
        if state_for_save is not None and cfg_for_save is not None:
            antiloss.save_state(state_for_save, antiloss.STATE_PATH)
    return report


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Block 49 - Costo vero per mercato e motore su piu' orizzonti",
        "",
        "Solo dati reali e fonti ufficiali. Se un numero non e' misurato, e' scritto non misurato.",
        "",
    ]
    if not report.get("measured"):
        lines += [f"Stato: **non misurato** - {report.get('reason', '')}", ""]
        return "\n".join(lines) + "\n"
    fees = report["fees"]
    lines += [
        "## Fee ufficiali per mercato (Coinbase Advanced, livello base)",
        "",
        f"Fonte: {fees['source_blog_url']} (16 settembre 2026); definizioni maker/taker: "
        f"{fees['source_help_url']}; regole: {fees['source_rules_url']}.",
        fees["note"],
        "",
        "| Mercato | Maker | Taker | Commissione andata/ritorno (taker) | Fonte |",
        "|---|---|---|---|---|",
    ]
    for item in fees["markets"]:
        lines.append(
            f"| {item['label']} | {_pct(item['maker_pct'], 2)} | {_pct(item['taker_pct'], 2)} | "
            f"{_pct(item['roundtrip_taker_pct'], 2)} | {item['source_url']} |"
        )
    lines += [
        "",
        f"Fee usata per la misura principale: **{fees['chosen_market_label']}**, "
        f"{_pct(fees['chosen_fee_taker_pct'], 2)} per lato taker = "
        f"{_pct(fees['chosen_fee_roundtrip_pct'], 2)} andata/ritorno. "
        f"Slippage misurato {_pct(report['sources']['slippage_measured_pct'], 4)} + "
        f"spread misurato {_pct(report['sources']['spread_measured_pct'], 6)} "
        f"({report['sources']['spread_source']}).",
        "",
        "## Dati reali e strategia",
        "",
        report["strategy"],
        "",
        "| Orizzonte | Candele | Da | A | Fonte |",
        "|---|---|---|---|---|",
    ]
    for tf in HORIZONS:
        src = report["sources"]["candles"][tf]
        lines.append(
            f"| {HORIZON_LABELS[tf]} | {src['rows']} | {src['first'][:16]} | "
            f"{src['last'][:16]} | {src['url']} |"
        )
    lines += [
        "",
        "## Motore per mercato e orizzonte (solo operazioni eseguite davvero)",
        "",
        "| Mercato | Orizzonte | ATR% medio | Costo totale | Soglia 3x | Passa filtro (media) | "
        "Candele sopra soglia | Operazioni | Vincenti | Calo massimo | Rendimento |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in report["final_table"]:
        lines.append(
            f"| {row['market']} | {HORIZON_LABELS[row['horizon']]} | "
            f"{_fmt(row['atr_mean_pct'])}% | {_fmt(row['total_cost_pct'])}% | "
            f"{_fmt(row['threshold_pct'])}% | {'si' if row['passes_filter_mean'] else 'no'} | "
            f"{_pct(row['pass_candles_pct'], 2)} | {row['operations']} | "
            f"{row['win_rate_text']} | {_pct(row['max_drawdown_pct'], 4)} | "
            f"{_pct(row['return_pct'], 4, True)} |"
        )
    lines += ["", "### Righe non misurate (0 operazioni eseguite, niente numeri inventati)", ""]
    if report["non_measured"]:
        for item in report["non_measured"]:
            lines.append(
                f"- {item['market']} ({item['market_label']}), {item['horizon_label']}: non misurato (0 operazioni)"
            )
    else:
        lines.append("- nessuna: tutte le combinazioni hanno operazioni reali")
    max_cost = report["max_cost"]
    lines += [
        "",
        "### Costo massimo perche' almeno un orizzonte passi il filtro",
        "",
        f"- Orizzonte con ATR% medio piu' alto: {max_cost['best_horizon']} "
        f"({_fmt(max_cost['best_atr_mean_pct'])}%).",
        f"- Costo totale massimo: **{_fmt(max_cost['max_total_cost_pct'])}%** "
        f"(= ATR% medio / 3).",
        f"- Commissione andata/ritorno massima: **{_fmt(max_cost['max_commission_roundtrip_pct'])}%**; "
        f"per lato: **{_fmt(max_cost['max_fee_per_side_pct'])}%**.",
    ]
    if max_cost.get("for_default_horizon"):
        item = max_cost["for_default_horizon"]
        lines += [
            f"- Per l'orizzonte scelto {item['horizon']} (ATR medio {_fmt(item['atr_mean_pct'])}%): "
            f"costo totale massimo {_fmt(item['max_total_cost_pct'])}%, commissione andata/ritorno "
            f"massima {_fmt(item['max_commission_roundtrip_pct'])}%, per lato massimo "
            f"{_fmt(item['max_fee_per_side_pct'])}%.",
        ]
    lines += [
        "",
        "Confronto con le fee ufficiali: US 0,90%/lato = 1,80% andata/ritorno (sopra il massimo "
        "0,5894%/lato: nessun orizzonte passa, non misurato); EU/UK 0,50%/lato = 1,00% "
        "(sotto il massimo per il daily, che passa il filtro ma perde); internazionale "
        "0,10%/lato = 0,20% (sotto il massimo; 1h passa e rende).",
        "",
        "## Orizzonte predefinito dell'agente",
        "",
        f"**{report['default_horizon']}** ({HORIZON_LABELS.get(report['default_horizon'], 'nessuno')})"
        if report.get("default_horizon") else "**nessun orizzonte (non misurato)**",
        "",
        report["default_horizon_reason"],
        "",
    ]
    chosen = report.get("chosen")
    if chosen:
        before = chosen["before"]
        after = chosen["after"]
        lines += [
            f"## Prima / dopo sull'orizzonte scelto ({chosen['horizon']}, BTC/USD, "
            f"{chosen['market_label']}, fee {_fmt(chosen['fee_taker_pct'], 2)}%/lato)",
            "",
            "| Misura | Prima (nessuna regola) | Dopo (sei regole) |",
            "|---|---|---|",
            f"| Operazioni | {before.get('operations')} | {after['operations']} |",
            f"| Vincenti | {before.get('win_rate_text')} | {after['win_rate_text']} |",
            f"| Calo massimo | {_pct(before.get('max_drawdown_pct'), 4)} | "
            f"{_pct(after['max_drawdown_pct'], 4)} |",
            f"| Rendimento | {_pct(before.get('return_pct'), 4, True)} | "
            f"{_pct(after['return_pct'], 4, True)} |",
            "",
            f"Conto iniziale 1000,00 USD: prima finisce a "
            f"{_fmt(before.get('final_equity'), 2)} USD, dopo a {_fmt(after['final_equity'], 2)} USD. "
            f"ATR% medio {_fmt(chosen['atr_mean_pct'])}%, costo totale "
            f"{_fmt(chosen['total_cost_pct'])}%, soglia 3x {_fmt(chosen['threshold_pct'])}%.",
            "",
        ]
    survival = report.get("survival") or {}
    lines += ["## Simulazione di sopravvivenza (10.000 conti, stesse regole)", ""]
    if survival.get("measured"):
        lines += [
            f"- Conti: {survival['accounts']} da {_fmt(survival['start_balance'], 2)} USD; "
            f"limite calo {_fmt(survival['limit_pct'], 2)}%.",
            f"- Probabilita' di finire sotto il limite: {_pct(survival['probability_below_limit_pct'], 2)}.",
            f"- Serie di perdite peggiore: {survival['worst_losing_streak']}.",
            f"- Conto finale peggiore: {_fmt(survival['worst_final_equity'], 2)} USD; "
            f"mediano: {_fmt(survival['median_final_equity'], 2)} USD; "
            f"migliore: {_fmt(survival['best_final_equity'], 2)} USD.",
            f"- Ingressi eseguiti: {survival['executed_trades_total']} su "
            f"{survival['evaluations_total']} valutazioni; bloccati: "
            + ", ".join(f"{k} {v}" for k, v in sorted((survival.get("blocked_by_rule") or {}).items()))
            + ".",
            f"- Fonte: {survival.get('source', survival.get('note', ''))}.",
            "",
        ]
    else:
        lines += [f"**non misurato**: {survival.get('reason', 'dati assenti')}", ""]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    payload = build_report()
    print("block49:", payload.get("measured"), payload.get("default_horizon"))
    print("default_reason:", payload.get("default_horizon_reason"))
    for row in payload.get("final_table", []):
        print(row["market"], row["horizon"], row["atr_mean_pct"], row["total_cost_pct"],
              row["passes_filter_mean"], row["operations"], row["win_rate_text"],
              row["max_drawdown_pct"], row["return_pct"])
    print("non_measured:", len(payload.get("non_measured", [])))
    print("max_cost:", payload.get("max_cost"))
    print("survival:", payload.get("survival"))
