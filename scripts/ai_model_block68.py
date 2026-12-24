"""Blocco 68: modello gradient boosting walk-forward contro la strategia a regole.

Confronto sullo stesso periodo e con gli stessi costi del Blocco 67:
- dati: 29 mercati giornalieri in cache (user_data/scanner51/*.csv);
- dentro campione: data < 2023-01-01; fuori campione: data >= 2023-01-01;
- costi: fee 0,1% + slippage 0,05% per lato;
- gestione: stop 8%, target 20%, ingresso all'apertura dopo il segnale;
- tre modalita':
  A) solo regole: rottura del massimo delle ultime 20 sedute (configurazione del Blocco 67);
  B) solo modello: rendimento atteso a 5 sedute sopra soglia;
  C) consenso: apre solo se regole E modello sono d'accordo.

Soglia scelta solo dentro campione tra 0.0 e 0.005. Il modello si riaddestra
ogni 126 sedute solo su righe il cui rendimento futuro e' gia' chiuso prima
della data di previsione. Nessuna promessa di rendimento, solo paper.

Uso: PYTHONPATH=. .venv/Scripts/python.exe scripts/ai_model_block68.py
Scrive reports/block68-ai.json e, se il modello resta spento o meno, salva
il modello finale in paper/ai_model.joblib per l'agente.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from nottra_quant import ai_model
from nottra_quant.ai_model import (
    FEATURES,
    HORIZON,
    LOOKBACK,
    SPLIT,
    backtest_tp_sl,
    breakout_signal,
    collect_dataset,
    read_market,
    walk_forward_scores,
)

ROOT = Path(__file__).resolve().parents[1]
SCANNER_DIR = ROOT / "user_data" / "scanner51"
OUT = ROOT / "reports" / "block68-ai.json"
THRESHOLDS = (0.0, 0.005)
MIN_TRADES = 20
MIN_POSITIVE_SHARE = 0.60


def _agg(rows: list[dict[str, Any]]) -> dict[str, Any]:
    trades = sum(r["num_trades"] for r in rows)
    wins = sum(r["wins"] for r in rows)
    ret_sum = sum(r["trade_return_sum"] for r in rows)
    gp = sum(r["gross_profit_sum"] for r in rows)
    gl = sum(r["gross_loss_sum"] for r in rows)
    pos = sum(1 for r in rows if r["net_profit_pct"] > 0)
    return {
        "markets": len(rows),
        "markets_positive": pos,
        "positive_share": round(pos / len(rows), 3) if rows else 0.0,
        "num_trades": trades,
        "pooled_win_rate": round(wins / trades * 100.0, 2) if trades else 0.0,
        "median_net_profit_pct": round(float(np.median([r["net_profit_pct"] for r in rows])), 2) if rows else 0.0,
        "mean_net_profit_pct": round(float(np.mean([r["net_profit_pct"] for r in rows])), 2) if rows else 0.0,
        "median_final_100_eur": round(float(np.median([r["final_100_eur"] for r in rows])), 2) if rows else 0.0,
        "mean_final_100_eur": round(float(np.mean([r["final_100_eur"] for r in rows])), 2) if rows else 0.0,
        "pooled_avg_profit_pct": round(ret_sum / trades * 100.0, 3) if trades else 0.0,
        "median_max_drawdown_pct": round(float(np.median([r["max_drawdown_pct"] for r in rows])), 2) if rows else 0.0,
        "worst_max_drawdown_pct": round(float(np.max([r["max_drawdown_pct"] for r in rows])), 2) if rows else 0.0,
        "pooled_profit_factor": round(gp / gl, 3) if gl > 0 else None,
    }


def main() -> dict[str, Any]:
    print("dataset", flush=True)
    dataset = collect_dataset(SCANNER_DIR)
    print("rows", len(dataset), "markets", dataset["market"].nunique(), flush=True)
    print("walk-forward", flush=True)
    scores = walk_forward_scores(dataset)
    print("score rows", len(scores), flush=True)

    markets = sorted(dataset["market"].unique())
    score_map: dict[str, dict[str, float]] = {}
    for m, g in scores.groupby("market"):
        score_map[str(m)] = dict(zip(g["date"].astype(str), g["score"].astype(float), strict=True))

    frames: dict[str, pd.DataFrame] = {}
    for m in markets:
        df = read_market(SCANNER_DIR / f"{m}.csv")
        idx = int(np.searchsorted(df["d"].to_numpy(dtype=str), SPLIT, side="left"))
        frames[m] = df.assign(_split=idx)

    def run(mode: str, threshold: float) -> dict[str, Any]:
        per_is: list[dict[str, Any]] = []
        per_oos: list[dict[str, Any]] = []
        for m in markets:
            df = frames[m]
            idx = int(df["_split"].iloc[0])
            rule_sig = breakout_signal(df, LOOKBACK)
            smap = score_map.get(m, {})
            model_sig = np.array(
                [bool(smap.get(d, float("nan")) > threshold) for d in df["d"]], dtype=bool
            )
            if mode == "rules_only":
                sig = rule_sig
            elif mode == "model_only":
                sig = model_sig
            else:
                sig = rule_sig & model_sig
            if idx > 250:
                r = backtest_tp_sl(df, sig, start=0, end=idx)
                r["market"] = m
                per_is.append(r)
            if len(df) - idx > 250:
                r = backtest_tp_sl(df, sig, start=idx, end=len(df))
                r["market"] = m
                per_oos.append(r)
        agg_is, agg_oos = _agg(per_is), _agg(per_oos)
        btc_is = next((r for r in per_is if r["market"] == "BTC"), None)
        btc_oos = next((r for r in per_oos if r["market"] == "BTC"), None)
        return {"mode": mode, "threshold": threshold, "in_sample": {**agg_is, "btc": btc_is},
                "out_of_sample": {**agg_oos, "btc": btc_oos},
                "per_market_is": per_is, "per_market_oos": per_oos}

    results: dict[str, Any] = {}
    results["rules_only"] = run("rules_only", 0.0)
    for thr in THRESHOLDS:
        results[f"model_only@{thr}"] = run("model_only", thr)
        results[f"consensus@{thr}"] = run("consensus", thr)

    def beats(a: dict[str, Any], b: dict[str, Any]) -> bool:
        """True if a >= b on in-sample median 100 EUR across markets AND on BTC."""
        if a["in_sample"]["median_final_100_eur"] < b["in_sample"]["median_final_100_eur"]:
            return False
        btc_a = (a["in_sample"].get("btc") or {}).get("final_100_eur", 0.0)
        btc_b = (b["in_sample"].get("btc") or {}).get("final_100_eur", 0.0)
        return btc_a >= btc_b

    base = results["rules_only"]
    # threshold for model_only and consensus picked on IN-SAMPLE only
    best_model_key = max(
        (k for k in results if k.startswith("model_only@")),
        key=lambda k: (results[k]["in_sample"]["median_final_100_eur"],
                       results[k]["in_sample"]["num_trades"]),
    )
    best_cons_key = max(
        (k for k in results if k.startswith("consensus@")),
        key=lambda k: (results[k]["in_sample"]["median_final_100_eur"],
                       results[k]["in_sample"]["num_trades"]),
    )
    model_beats = beats(results[best_model_key], base)
    cons_beats = beats(results[best_cons_key], base)
    enabled_by_default = bool(model_beats or cons_beats)
    chosen_key = best_cons_key if cons_beats else (best_model_key if model_beats else None)
    thr = results[best_cons_key]["threshold"] if cons_beats else results[best_model_key]["threshold"]

    # final model trained on every row with a known target before the last date; saved for the agent
    last_date = dataset["date"].max()
    train = dataset[(dataset["target_end_date"].notna()) & (dataset["target_end_date"] <= last_date)]
    x = train[list(FEATURES)].replace([np.inf, -np.inf], np.nan)
    mask = x.notna().all(axis=1) & train["fwd_ret"].notna()
    final_model = ai_model._model()
    final_model.fit(x[mask].to_numpy(dtype=float), train.loc[mask, "fwd_ret"].to_numpy(dtype=float))
    model_path = ai_model.save_model(final_model, {
        "trained_until": str(last_date), "rows": int(mask.sum()),
        "threshold": thr, "horizon": HORIZON,
        "note": "Modello addestrato offline, solo paper. Nessuna promessa di rendimento.",
    })

    summary = {
        "block": 68,
        "note": "Solo paper. Dati reali in cache, fee 0,1% + slippage 0,05% per lato. Nessuna promessa di rendimento.",
        "model": {
            "type": "HistGradientBoostingRegressor (scikit-learn, locale, gratis)",
            "params": ai_model.MODEL_PARAMS,
            "features": list(FEATURES),
            "target": f"rendimento delle prossime {HORIZON} sedute",
            "walk_forward_retrain_every": 126,
            "walk_forward_min_train_rows": 1500,
            "score_rows": int(len(scores)),
            "first_score_date": str(scores["date"].min()) if len(scores) else None,
            "last_score_date": str(scores["date"].max()) if len(scores) else None,
        },
        "split": {"in_sample": f"< {SPLIT}", "out_of_sample": f">= {SPLIT}"},
        "grid": {"thresholds": list(THRESHOLDS), "lookback_rules": LOOKBACK,
                 "stop_pct": ai_model.STOP_PCT, "take_profit_pct": ai_model.TAKE_PCT,
                 "fee": ai_model.FEE, "slippage": ai_model.SLIP},
        "results": results,
        "best_model_key": best_model_key,
        "best_consensus_key": best_cons_key,
        "model_beats_rules_in_sample": model_beats,
        "consensus_beats_rules_in_sample": cons_beats,
        "enabled_by_default": enabled_by_default,
        "chosen_configuration": chosen_key,
        "chosen_threshold": thr,
        "reason": (
            f"modello {'batte' if model_beats or cons_beats else 'NON batte'} la configurazione a regole "
            f"dentro campione (confronto su 100 euro: mediana mercati e BTC)"
        ),
        "saved_model": str(model_path),
    }
    OUT.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print("rules_only IS median100", base["in_sample"]["median_final_100_eur"],
          "OOS", base["out_of_sample"]["median_final_100_eur"])
    for k in sorted(results):
        r = results[k]
        print(f"{k:18s} IS med100={r['in_sample']['median_final_100_eur']:8.2f} "
              f"btc={((r['in_sample'].get('btc') or {}).get('final_100_eur') or 0):8.2f} trades={r['in_sample']['num_trades']:5d} | "
              f"OOS med100={r['out_of_sample']['median_final_100_eur']:8.2f} "
              f"btc={((r['out_of_sample'].get('btc') or {}).get('final_100_eur') or 0):8.2f} trades={r['out_of_sample']['num_trades']:5d}")
    print("model_beats", model_beats, "consensus_beats", cons_beats,
          "enabled", enabled_by_default, "chosen", chosen_key, "thr", thr)
    return summary


if __name__ == "__main__":
    main()
