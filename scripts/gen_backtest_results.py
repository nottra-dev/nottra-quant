"""Genera site/backtest_results.json da dati reali cached (Blocco 60)."""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from nottra_quant.backtest_fast import BacktestConfig, run_backtest

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "site" / "backtest_results.json"


def candles_from_df(df: pd.DataFrame) -> list[dict]:
    out = []
    for _, r in df.iterrows():
        out.append({"open": float(r["open"]), "high": float(r["high"]),
                    "low": float(r["low"]), "close": float(r["close"])})
    return out


def run_all() -> dict:
    path = ROOT / "user_data" / "data" / "coinbase" / "BTC_USD-1d.feather"
    df = pd.read_feather(path)
    c = candles_from_df(df)
    period_start = str(df["date"].iloc[0])[:10]
    period_end = str(df["date"].iloc[-1])[:10]

    strategies = {
        "buy_hold": lambda hist: 1 if len(hist) == 1 else 0,
        "sma_cross_20_50": lambda hist: (1 if (sum(x["close"] for x in hist[-20:]) / 20 >
                                                sum(x["close"] for x in hist[-50:]) / 50) else -1) if len(hist) >= 50 else 0,
        "momentum_10": lambda hist: (1 if len(hist) >= 11 and hist[-1]["close"] > hist[-11]["close"] else
                                     (-1 if len(hist) >= 11 and hist[-1]["close"] < hist[-11]["close"] else 0)),
    }

    results = []
    for name, fn in strategies.items():
        for slip in ("low", "medium", "high"):
            cfg = BacktestConfig(fee_rate=0.001, slippage_level=slip)
            r = run_backtest(c, fn, cfg)
            results.append({
                "strategy": name,
                "instrument": "BTC",
                "timeframe": "1d",
                "period_start": period_start,
                "period_end": period_end,
                "slippage_level": slip,
                "num_trades": r.num_trades,
                "win_rate": round(r.win_rate, 2),
                "total_return_pct": round(r.total_return_pct, 2),
                "max_drawdown_pct": round(r.max_drawdown_pct, 2),
                "profit_factor": (round(r.profit_factor, 3) if r.profit_factor not in (None, float("inf")) else r.profit_factor),
                "sharpe": (round(r.sharpe, 3) if r.sharpe is not None else None),
                "exposure_pct": round(r.exposure_pct, 2),
                "status": "misurato",
            })

    payload = {
        "generated_at": datetime.now(UTC).isoformat(),
        "source": "nottra-quant backtest_fast (Blocco 60)",
        "data_source": "Coinbase Exchange public daily candles (user_data/data/coinbase/BTC_USD-1d.feather)",
        "paper_only": True,
        "results": results,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print("written", OUT, "results:", len(results))
    return payload


if __name__ == "__main__":
    run_all()
