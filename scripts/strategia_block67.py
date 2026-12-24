"""Blocco 67: ricerca sistematica della strategia dell'agente autonomo (solo paper).

Griglia dichiarata prima di guardare i risultati:
- trend: none, above200 (close > SMA200), golden (SMA50 > SMA200), stack (close > SMA50 e SMA50 > SMA200)
- entrata: always, rsi_dip (RSI14 <= 45), breakout20 (close >= max(high) ultime 20 sedute), roc20 (close > close 20 sedute fa)
- volatilita': none, calm (ATR14% <= 6), wild (ATR14% >= 2)
- uscita: trend_off (condizione di trend falsa), cross50 (close < SMA50),
  tp_sl (stop 8%, target 20%), trail3atr (stop mobile 3 x ATR14), horizon20 (max 20 sedute)

Regole misurate, non scelte a caso:
- dati: user_data/scanner51/*.csv (29 mercati giornalieri reali, Coinbase/Yahoo);
- dentro campione: candele con data < 2023-01-01; fuori campione: data >= 2023-01-01;
- costi su ogni lato: fee 0,1% + slippage 0,05% (livello medio del motore backtest_fast);
- esecuzione: segnale alla chiusura della seduta i, ingresso all'apertura di i+1;
- stop e target controllati dentro la seduta (prima lo stop, prudente);
- nessun look-ahead: ogni indicatore usa solo candele chiuse fino a i.

Selezione dichiarata: una configurazione e' "candidata" se dentro campione, sui 29 mercati,
ha almeno 20 operazioni in totale, profitto netto positivo su BTC giornaliero 2018-2022,
profitto netto positivo su almeno il 60% dei mercati e profit factor aggregato > 1,0.
Poi si guarda il fuori campione e si scrive la differenza dentro/fuori.

Uso: PYTHONPATH=. .venv/Scripts/python.exe scripts/strategia_block67.py
Scrive reports/block67-strategia.json. Nessuna promessa di rendimento.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from nottra_quant.indicators import atr_series, rsi_series, sma_series

ROOT = Path(__file__).resolve().parents[1]
SCANNER_DIR = ROOT / "user_data" / "scanner51"
OUT = ROOT / "reports" / "block67-strategia.json"
SPLIT = "2023-01-01"
FEE = 0.001
SLIP = 0.0005
MIN_IS_TRADES = 20
MIN_POSITIVE_SHARE = 0.60

TRENDS = ("none", "above200", "golden", "stack")
ENTRIES = ("always", "rsi_dip", "breakout20", "roc20")
VOLS = ("none", "calm", "wild")
EXITS = ("trend_off", "cross50", "tp_sl", "trail3atr", "horizon20")


def _prep(path: Path) -> dict[str, np.ndarray]:
    df = pd.read_csv(path)
    df["d"] = df["date"].astype(str).str[:10]
    df = df.drop_duplicates("d").sort_values("d").reset_index(drop=True)
    close = df["close"].astype(float)
    rsi = rsi_series(close, 14).to_numpy()
    sma20 = sma_series(close, 20).to_numpy()
    sma50 = sma_series(close, 50).to_numpy()
    sma200 = sma_series(close, 200).to_numpy()
    atr = atr_series(df, 14).to_numpy()
    high = df["high"].astype(float).to_numpy()
    hh20 = pd.Series(high).rolling(20, min_periods=20).max().shift(1).to_numpy()
    c = close.to_numpy()
    atr_pct = np.where(c > 0, atr / c * 100.0, np.nan)
    roc = np.full(len(c), np.nan)
    roc[20:] = c[20:] / c[:-20] - 1.0
    return {
        "dates": df["d"].to_numpy(),
        "open": df["open"].astype(float).to_numpy(),
        "high": high,
        "low": df["low"].astype(float).to_numpy(),
        "close": c,
        "sma50": sma50, "sma200": sma200, "sma20": sma20,
        "rsi": rsi, "atr": atr, "atr_pct": atr_pct, "hh20": hh20, "roc": roc,
    }


def _mask_trend(m: dict[str, np.ndarray], name: str) -> np.ndarray:
    c = m["close"]
    if name == "none":
        return np.ones(len(c), dtype=bool)
    if name == "above200":
        ok = c > m["sma200"]
    elif name == "golden":
        ok = m["sma50"] > m["sma200"]
    else:
        ok = (c > m["sma50"]) & (m["sma50"] > m["sma200"])
    return np.nan_to_num(ok.astype(float), nan=0.0).astype(bool)


def _mask_entry(m: dict[str, np.ndarray], name: str) -> np.ndarray:
    n = len(m["close"])
    if name == "always":
        return np.ones(n, dtype=bool)
    if name == "rsi_dip":
        return np.nan_to_num((m["rsi"] <= 45.0).astype(float), nan=0.0).astype(bool)
    if name == "breakout20":
        return np.nan_to_num((m["close"] >= m["hh20"]).astype(float), nan=0.0).astype(bool)
    return np.nan_to_num((m["roc"] > 0.0).astype(float), nan=0.0).astype(bool)


def _mask_vol(m: dict[str, np.ndarray], name: str) -> np.ndarray:
    n = len(m["close"])
    if name == "none":
        return np.ones(n, dtype=bool)
    if name == "calm":
        return np.nan_to_num((m["atr_pct"] <= 6.0).astype(float), nan=0.0).astype(bool)
    return np.nan_to_num((m["atr_pct"] >= 2.0).astype(float), nan=0.0).astype(bool)


def backtest(m: dict[str, np.ndarray], signal: np.ndarray, exit_name: str,
             start: int, end: int) -> dict[str, Any]:
    """Long only, all-in, fee+slippage per side, stop/target intrabar (stop first)."""
    o, h, low, c = m["open"], m["high"], m["low"], m["close"]
    atr, sma50 = m["atr"], m["sma50"]
    equity = 1.0
    peak = 1.0
    max_dd = 0.0
    trades: list[float] = []
    in_pos = False
    entry_px = 0.0
    stop_px = 0.0
    tp_px: float | None = None
    bars = 0
    highest = 0.0
    start_i = max(start, 1)
    for i in range(start_i, end):
        # stop / target inside this bar (stop checked first, conservative)
        if in_pos:
            bars += 1
            stopped = False
            if exit_name == "tp_sl":
                if low[i] <= stop_px:
                    fill = min(o[i], stop_px)
                    stopped = True
                elif tp_px is not None and h[i] >= tp_px:
                    fill = max(o[i], tp_px)
                    stopped = True
            elif exit_name == "trail3atr" and low[i] <= stop_px:
                fill = min(o[i], stop_px)
                stopped = True
            if stopped:
                fill = fill * (1.0 - SLIP)
                equity *= (fill / entry_px) * (1.0 - FEE) / (1.0 + FEE)
                trades.append(fill / entry_px - 1.0)
                in_pos = False
                peak = max(peak, equity)
                max_dd = max(max_dd, (peak - equity) / peak * 100.0)
                continue
        # exit at open when the previous close gave an exit condition
        if in_pos and i > start_i:
            prev = i - 1
            want_exit = False
            if exit_name == "trend_off":
                want_exit = not signal[prev]
            elif exit_name == "cross50":
                want_exit = not (c[prev] >= sma50[prev]) if not math.isnan(sma50[prev]) else False
            elif exit_name == "horizon20":
                want_exit = bars >= 20
            if want_exit:
                fill = o[i] * (1.0 - SLIP)
                equity *= (fill / entry_px) * (1.0 - FEE) / (1.0 + FEE)
                trades.append(fill / entry_px - 1.0)
                in_pos = False
                peak = max(peak, equity)
                max_dd = max(max_dd, (peak - equity) / peak * 100.0)
        # entry at open with the previous close signal
        if not in_pos and i > start_i and signal[i - 1]:
            entry_px = o[i] * (1.0 + SLIP)
            in_pos = True
            bars = 0
            highest = h[i]
            atr_prev = atr[i - 1] if not math.isnan(atr[i - 1]) else atr[i]
            if exit_name == "tp_sl":
                stop_px = entry_px * 0.92
                tp_px = entry_px * 1.20
            elif exit_name == "trail3atr":
                stop_px = entry_px - 3.0 * (atr_prev if not math.isnan(atr_prev) else 0.0)
                tp_px = None
                if math.isnan(stop_px) or stop_px <= 0:
                    stop_px = entry_px * 0.90
        elif in_pos and exit_name == "trail3atr":
            highest = max(highest, h[i])
            if not math.isnan(atr[i]):
                stop_px = max(stop_px, highest - 3.0 * atr[i])
        # mark to market
        if in_pos:
            mtm = equity * (c[i] / entry_px)
            peak = max(peak, mtm)
            max_dd = max(max_dd, (peak - mtm) / peak * 100.0)
    if in_pos:
        fill = c[end - 1] * (1.0 - SLIP)
        equity *= (fill / entry_px) * (1.0 - FEE) / (1.0 + FEE)
        trades.append(fill / entry_px - 1.0)
        max_dd = max(max_dd, (peak - equity) / peak * 100.0)
    wins = [t for t in trades if t > 0]
    losses = [t for t in trades if t <= 0]
    gross_p = sum(wins)
    gross_l = abs(sum(losses))
    pf = None
    if gross_l > 0:
        pf = gross_p / gross_l
    elif gross_p > 0:
        pf = 999.0
    return {
        "num_trades": len(trades),
        "wins": len(wins),
        "trade_return_sum": sum(trades),
        "gross_profit_sum": gross_p,
        "gross_loss_sum": gross_l,
        "win_rate": round(len(wins) / len(trades) * 100.0, 2) if trades else 0.0,
        "net_profit_pct": round((equity - 1.0) * 100.0, 2),
        "avg_profit_pct": round((sum(trades) / len(trades)) * 100.0, 3) if trades else 0.0,
        "max_drawdown_pct": round(max_dd, 2),
        "profit_factor": None if pf is None else round(pf, 3),
    }


def _aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    trades = sum(r["num_trades"] for r in rows)
    wins = sum(r["wins"] for r in rows)
    ret_sum = sum(r["trade_return_sum"] for r in rows)
    gp = sum(r["gross_profit_sum"] for r in rows)
    gl = sum(r["gross_loss_sum"] for r in rows)
    pos = sum(1 for r in rows if r["net_profit_pct"] > 0)
    med = float(np.median([r["net_profit_pct"] for r in rows]))
    avg = float(np.mean([r["net_profit_pct"] for r in rows]))
    return {
        "markets": len(rows),
        "markets_positive": pos,
        "positive_share": round(pos / len(rows), 3) if rows else 0.0,
        "num_trades": trades,
        "median_net_profit_pct": round(med, 2),
        "mean_net_profit_pct": round(avg, 2),
        "median_max_drawdown_pct": round(float(np.median([r["max_drawdown_pct"] for r in rows])), 2),
        "worst_max_drawdown_pct": round(float(np.max([r["max_drawdown_pct"] for r in rows])), 2),
        "avg_win_rate": round(float(np.mean([r["win_rate"] for r in rows])), 2),
        "pooled_win_rate": round(wins / trades * 100.0, 2) if trades else 0.0,
        "pooled_avg_profit_pct": round(ret_sum / trades * 100.0, 3) if trades else 0.0,
        "pooled_profit_factor": round(gp / gl, 3) if gl > 0 else None,
    }


def main() -> dict[str, Any]:
    paths = sorted(SCANNER_DIR.glob("*.csv"))
    data: dict[str, dict[str, np.ndarray]] = {}
    for p in paths:
        m = _prep(p)
        if len(m["close"]) >= 300:
            data[p.stem] = m
    split_masks = {
        sym: (np.searchsorted(m["dates"], SPLIT, side="left"), len(m["dates"]))
        for sym, m in data.items()
    }
    grid: list[dict[str, Any]] = []
    for trend in TRENDS:
        for entry in ENTRIES:
            for vol in VOLS:
                for ex in EXITS:
                    grid.append({"trend": trend, "entry": entry, "volatility": vol, "exit": ex})
    results: list[dict[str, Any]] = []
    for cfg in grid:
        per_is: list[dict[str, Any]] = []
        per_oos: list[dict[str, Any]] = []
        for sym, m in data.items():
            sig = _mask_trend(m, cfg["trend"]) & _mask_entry(m, cfg["entry"]) & _mask_vol(m, cfg["volatility"])
            if cfg["exit"] == "trend_off":
                sig = sig & _mask_trend(m, cfg["trend"]) if cfg["trend"] != "none" else sig
            s_idx, n = split_masks[sym]
            if s_idx > 250:
                r = backtest(m, sig, cfg["exit"], 0, s_idx)
                r["market"] = sym
                per_is.append(r)
            if n - s_idx > 250:
                r = backtest(m, sig, cfg["exit"], s_idx, n)
                r["market"] = sym
                per_oos.append(r)
        agg_is = _aggregate(per_is)
        agg_oos = _aggregate(per_oos)
        btc_is = next((r for r in per_is if r["market"] == "BTC"), None)
        btc_oos = next((r for r in per_oos if r["market"] == "BTC"), None)
        # profit factor aggregato (lordo utile / lordo perdita stimato dai dati per mercato)
        pf_vals = [r["profit_factor"] for r in per_is if r["profit_factor"] is not None]
        agg_is["median_profit_factor"] = round(float(np.median(pf_vals)), 3) if pf_vals else None
        pf_oos = [r["profit_factor"] for r in per_oos if r["profit_factor"] is not None]
        agg_oos["median_profit_factor"] = round(float(np.median(pf_oos)), 3) if pf_oos else None
        cand = {
            **cfg,
            "in_sample": {**agg_is, "btc": btc_is},
            "out_of_sample": {**agg_oos, "btc": btc_oos},
            "per_market_is": per_is,
            "per_market_oos": per_oos,
        }
        ok = (
            agg_is["num_trades"] >= MIN_IS_TRADES
            and btc_is is not None and btc_is["net_profit_pct"] > 0
            and agg_is["positive_share"] >= MIN_POSITIVE_SHARE
            and (agg_is["median_profit_factor"] or 0.0) > 1.0
        )
        cand["candidate"] = bool(ok)
        results.append(cand)
    cands = [r for r in results if r["candidate"]]
    cands.sort(key=lambda r: (r["in_sample"]["median_net_profit_pct"], r["in_sample"]["num_trades"]), reverse=True)
    oos_pos = [r for r in cands if r["out_of_sample"]["median_net_profit_pct"] > 0]
    best = cands[0] if cands else None
    payload = {
        "block": 67,
        "note": "Solo paper. Nessuna promessa di rendimento. Dati reali in cache, fee 0,1% + slippage 0,05% per lato.",
        "split": {"in_sample": f"< {SPLIT}", "out_of_sample": f">= {SPLIT}"},
        "grid_size": len(grid),
        "markets": sorted(data),
        "selection_rule": (
            f"candidata se dentro campione: operazioni >= {MIN_IS_TRADES}, BTC giornaliero positivo, "
            f"quota mercati positivi >= {MIN_POSITIVE_SHARE}, profit factor mediano > 1.0"
        ),
        "candidates": cands,
        "candidates_count": len(cands),
        "candidates_oos_positive_count": len(oos_pos),
        "best_in_sample": best,
        "all": results,
    }
    OUT.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print("markets", len(data), "grid", len(grid), "candidates", len(cands), "oos_pos", len(oos_pos))
    for r in cands[:15]:
        i, o = r["in_sample"], r["out_of_sample"]
        print(
            f"{r['trend']:8s} {r['entry']:10s} {r['volatility']:5s} {r['exit']:9s} | "
            f"IS trades={i['num_trades']:4d} med={i['median_net_profit_pct']:8.2f}% pos={i['markets_positive']}/{i['markets']} "
            f"btc={i['btc']['net_profit_pct'] if i['btc'] else None} | "
            f"OOS med={o['median_net_profit_pct']:8.2f}% pos={o['markets_positive']}/{o['markets']} "
            f"btc={o['btc']['net_profit_pct'] if o['btc'] else None}"
        )
    return payload


if __name__ == "__main__":
    main()
