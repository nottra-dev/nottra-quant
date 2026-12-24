"""Test guadagno/rischio per il confronto finale (solo paper, dati reali cached).

Fonti:
- user_data/scanner51/*.csv: 29 mercati, candele giornaliere reali (Coinbase/Yahoo),
  2016-01-04 .. 2026-12-23, gia' usate dallo scanner del Blocco 51.
- user_data/data/coinbase/*.feather: candele reali Coinbase 1h/4h/1d.
- paper/trades.sqlite: registro paper reale (dry-run) del progetto.

Motore: nottra_quant.backtest_fast.run_backtest (nessun look-ahead, entrata/uscita
all'apertura della candela, fee e slippage su entrambi i lati). Per i segnali delle
regole R1/R2 dello scanner (Blocco 51) si usano le stesse condizioni dichiarate in
nottra_quant/scanner51.py.

Nessuna promessa di rendimento. Ogni numero viene da questo file o dai dati citati.
"""
from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from nottra_quant.backtest_fast import BacktestConfig, run_backtest  # noqa: E402
from nottra_quant.indicators import rsi_series, sma_series  # noqa: E402
from nottra_quant.paper_account import PaperAccount  # noqa: E402

SCANNER_DIR = ROOT / "user_data" / "scanner51"
COINBASE_DIR = ROOT / "user_data" / "data" / "coinbase"
OUT = ROOT / "reports" / "confronto-finale.json"
PAPER_DB = ROOT / "paper" / "trades.sqlite"


def _candles(df: pd.DataFrame) -> list[dict[str, float]]:
    out = []
    for r in df.itertuples(index=False):
        out.append({
            "open": float(r.open), "high": float(r.high),
            "low": float(r.low), "close": float(r.close),
            "volume": float(r.volume) if hasattr(r, "volume") else 0.0,
        })
    return out


def _signals(df: pd.DataFrame, name: str) -> list[int]:
    close = df["close"].astype(float)
    n = len(close)
    sig = [0] * n
    if name == "buy_hold":
        if n > 1:
            sig[0] = 1
        return sig
    if name == "sma_cross_20_50":
        sma20 = sma_series(close, 20).to_numpy()
        sma50 = sma_series(close, 50).to_numpy()
        for i in range(n):
            if pd.notna(sma20[i]) and pd.notna(sma50[i]):
                sig[i] = 1 if sma20[i] > sma50[i] else -1
        return sig
    if name == "momentum_10":
        c = close.to_numpy()
        for i in range(10, n):
            if c[i] > c[i - 10]:
                sig[i] = 1
            elif c[i] < c[i - 10]:
                sig[i] = -1
        return sig
    if name in ("scanner_r1", "scanner_r2"):
        c = close.to_numpy()
        s20 = sma_series(close, 20).to_numpy()
        s50 = sma_series(close, 50).to_numpy()
        s200 = sma_series(close, 200).to_numpy()
        rsi = rsi_series(close, 14).to_numpy()
        vol = df["volume"].astype(float)
        vmean = vol.rolling(20, min_periods=20).mean().to_numpy()
        v = vol.to_numpy()
        for i in range(n):
            if not (pd.notna(s200[i]) and pd.notna(rsi[i]) and pd.notna(vmean[i]) and vmean[i] > 0):
                continue
            if name == "scanner_r1":
                on = c[i] > s50[i] > s200[i] and 50 <= rsi[i] <= 70 and v[i] >= 1.2 * vmean[i]
            else:
                on = (
                    s50[i] > s200[i] and c[i] > s200[i] and c[i] <= s20[i]
                    and 35 <= rsi[i] <= 55 and v[i] >= 0.8 * vmean[i]
                )
            sig[i] = 1 if on else -1
        return sig
    raise ValueError(name)


def _run(df: pd.DataFrame, name: str, *, fee: float = 0.001,
         slippage: str = "medium", stop: float | None = None,
         target: float | None = None, ppy: float = 365.0) -> dict[str, Any]:
    candles = _candles(df)
    sig = _signals(df, name)

    def strategy(hist: list[dict[str, float]]) -> int:
        return sig[len(hist) - 1] if 0 < len(hist) <= len(sig) else 0

    cfg = BacktestConfig(
        initial_capital=10_000.0, fee_rate=fee, slippage_level=slippage,
        stop_loss_pct=stop, take_profit_pct=target, periods_per_year=ppy,
    )
    r = run_backtest(candles, strategy, cfg)
    pf = r.profit_factor
    if pf is not None and (pf != pf or pf == float("inf")):
        pf = "inf"
    return {
        "strategy": name, "fee_rate": fee, "slippage": slippage,
        "stop_pct": stop, "take_profit_pct": target,
        "num_trades": r.num_trades, "win_rate": round(r.win_rate, 2),
        "total_return_pct": round(r.total_return_pct, 2),
        "max_drawdown_pct": round(r.max_drawdown_pct, 2),
        "profit_factor": (round(pf, 3) if isinstance(pf, float) else pf),
        "exposure_pct": round(r.exposure_pct, 2),
        "elapsed_ms": round(r.elapsed_ms, 1),
    }


def _paper_db() -> dict[str, Any]:
    if not PAPER_DB.exists():
        return {"status": "non misurato: file trades.sqlite assente"}
    c = sqlite3.connect(str(PAPER_DB))
    rows = c.execute(
        "select pair, open_date, close_date, close_profit_abs, stake_amount, exit_reason"
        " from trades where is_open = 0 and close_profit_abs is not null order by close_date"
    ).fetchall()
    open_n = c.execute("select count(*) from trades where is_open = 1").fetchone()[0]
    c.close()
    pnls = [float(r[3]) for r in rows]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p < 0]
    stakes = [float(r[4]) for r in rows if r[4]]
    return {
        "status": "misurato",
        "source": "paper/trades.sqlite",
        "closed_trades": len(rows),
        "open_trades": int(open_n),
        "win_rate_pct": round(len(wins) / len(rows) * 100.0, 2) if rows else None,
        "total_pnl_usd": round(sum(pnls), 2),
        "gains_usd": round(sum(wins), 2),
        "losses_usd": round(sum(losses), 2),
        "avg_pnl_usd": round(sum(pnls) / len(rows), 2) if rows else None,
        "avg_stake_usd": round(sum(stakes) / len(stakes), 2) if stakes else None,
        "first_open": str(rows[0][1]) if rows else None,
        "last_close": str(rows[-1][2]) if rows else None,
        "pairs": sorted({str(r[0]) for r in rows}),
        "exit_reasons": {str(k): sum(1 for r in rows if r[5] == k) for k in sorted({r[5] for r in rows})},
    }


def _portfolio(configs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Portafoglio paper multi-mercato con PaperAccount (segnale R1/R2, dati giornalieri reali)."""
    markets: dict[str, dict[str, Any]] = {}
    for path in sorted(SCANNER_DIR.glob("*.csv")):
        df = pd.read_csv(path)
        df["d"] = df["date"].astype(str).str[:10]
        df = df.drop_duplicates("d").sort_values("d").reset_index(drop=True)
        if len(df) < 210:
            continue
        r1 = _signals(df, "scanner_r1")
        r2 = _signals(df, "scanner_r2")
        # segnale del giorno precedente: 1 = entra, 0 = nessuno, -1 = esci
        sig = []
        for a, b in zip(r1, r2, strict=True):
            sig.append(1 if a == 1 or b == 1 else (-1 if a == -1 and b == -1 else 0))
        markets[path.stem] = {
            "dates": list(df["d"]), "open": list(df["open"].astype(float)),
            "high": list(df["high"].astype(float)), "low": list(df["low"].astype(float)),
            "close": list(df["close"].astype(float)), "sig": sig,
            "idx": {d: i for i, d in enumerate(df["d"])},
        }
    all_dates = sorted({d for m in markets.values() for d in m["dates"]})
    results = []
    for cfg in configs:
        tmp = Path(tempfile.gettempdir()) / f"nq_cf_{cfg['name'].replace(' ', '_')}.json"
        if tmp.exists():
            tmp.unlink()
        acct = PaperAccount(tmp)
        acct.save = lambda: None  # niente scrittura su disco a ogni trade nella simulazione
        acct.state.fee_rate = float(cfg["fee_rate"])
        acct.state.slippage_level = str(cfg["slippage"])
        acct.state.risk_per_trade = float(cfg["risk_per_trade"])
        acct.state.max_positions = int(cfg["max_positions"])
        acct.state.cash = 100_000.0
        equity_curve: list[float] = []
        prev: dict[str, Any] = {}
        for d in all_dates:
            prices: dict[str, float] = {}
            opens: dict[str, float] = {}
            src_dates: dict[str, str] = {}
            for sym, m in markets.items():
                i = m["idx"].get(d)
                if i is not None:
                    prev[sym] = i
                    src_dates[sym] = d
                if sym in prev and src_dates.get(sym) is not None:
                    i = prev[sym]
                    prices[sym] = m["close"][i]
                    opens[sym] = m["open"][i]
            # stop loss sul minimo del giorno, chiusura al prezzo di stop
            for pos in list(acct.state.positions):
                m = markets.get(pos.pair)
                if m is None or pos.pair not in prices:
                    continue
                i = prev[pos.pair]
                if pos.stop_price is not None and m["low"][i] <= pos.stop_price:
                    fill = min(pos.stop_price, m["open"][i])
                    acct.close_position(pos.pair, fill, d, "stop")
            # uscite per segnale contrario del giorno prima
            for pos in list(acct.state.positions):
                m = markets.get(pos.pair)
                if m is None or pos.pair not in prev:
                    continue
                i = prev[pos.pair]
                if i > 0 and m["sig"][i - 1] == -1:
                    acct.close_position(pos.pair, opens[pos.pair], d, "signal")
            # ingressi con segnale del giorno prima, all'apertura di oggi
            for sym in sorted(markets):
                if sym not in prev or sym not in opens or len(acct.state.positions) >= acct.state.max_positions:
                    continue
                if any(p.pair == sym for p in acct.state.positions):
                    continue
                m = markets[sym]
                i = prev[sym]
                if i > 0 and m["sig"][i - 1] == 1:
                    if cfg.get("require_reset") and i > 1 and m["sig"][i - 2] == 1:
                        continue
                    entry = opens[sym]
                    stop = entry * (1.0 - float(cfg["stop_pct"]))
                    acct.open_position(sym, entry, d, stop_price=stop, tag=cfg["name"])
            equity_curve.append(acct.equity(prices))
        if acct.state.positions:
            last_prices = {s: markets[s]["close"][prev[s]] for s in markets if s in prev}
            for p in list(acct.state.positions):
                acct.close_position(p.pair, last_prices[p.pair], all_dates[-1], "end")
            equity_curve[-1] = acct.equity()
        peak = 100_000.0
        max_dd = 0.0
        for e in equity_curve:
            peak = max(peak, e)
            max_dd = max(max_dd, (peak - e) / peak * 100.0)
        trades = acct.state.trades
        wins = sum(1 for t in trades if t.pnl > 0)
        results.append({
            **cfg,
            "markets": len(markets),
            "num_trades": len(trades),
            "win_rate": round(wins / len(trades) * 100.0, 2) if trades else 0.0,
            "final_equity_usd": round(equity_curve[-1], 2),
            "total_return_pct": round((equity_curve[-1] / 100_000.0 - 1) * 100.0, 2),
            "max_drawdown_pct": round(max_dd, 2),
            "avg_pnl_usd": round(sum(t.pnl for t in trades) / len(trades), 2) if trades else 0.0,
        })
        if tmp.exists():
            tmp.unlink()
    return results


def main() -> dict[str, Any]:
    print("start", datetime.now().isoformat(), flush=True)
    out: dict[str, Any] = {
        "generated_at": datetime.now().astimezone().isoformat(),
        "paper_only": True,
        "engine": "nottra_quant.backtest_fast.run_backtest",
        "disclaimer": "Nessuna promessa di rendimento. Solo dati reali in cache e paper trading.",
        "paper_db": _paper_db(),
    }

    print("section 1", flush=True)
    # 1) BTC giornaliero, storia lunga (scanner51/BTC.csv): costi e stop/target
    btc = pd.read_csv(SCANNER_DIR / "BTC.csv")
    out["btc_daily_period"] = [str(btc["date"].iloc[0])[:10], str(btc["date"].iloc[-1])[:10]]
    out["btc_daily_costs"] = []
    for strat in ("buy_hold", "sma_cross_20_50", "momentum_10", "scanner_r1"):
        for fee in (0.0, 0.001, 0.0015):
            for slip in ("low", "medium", "high"):
                if strat != "scanner_r1" and (fee != 0.001 or slip != "medium"):
                    continue
                if strat == "scanner_r1" and fee == 0.0015 and slip == "low":
                    continue
                r = _run(btc, strat, fee=fee, slippage=slip)
                out["btc_daily_costs"].append(r)
    out["btc_daily_stops"] = []
    for strat in ("sma_cross_20_50", "scanner_r1"):
        for stop, target in ((None, None), (0.02, 0.04), (0.03, 0.06), (0.05, 0.10)):
            out["btc_daily_stops"].append(_run(btc, strat, stop=stop, target=target))

    print("section 2", flush=True)
    # 2) Tutti i 29 mercati giornalieri, strategie e regola R1
    rows = []
    for path in sorted(SCANNER_DIR.glob("*.csv")):
        df = pd.read_csv(path)
        if len(df) < 210:
            continue
        for strat in ("buy_hold", "sma_cross_20_50", "momentum_10", "scanner_r1"):
            r = _run(df, strat)
            r.update({"market": path.stem, "candles": len(df),
                      "period_start": str(df["date"].iloc[0])[:10],
                      "period_end": str(df["date"].iloc[-1])[:10]})
            rows.append(r)
    out["markets_daily"] = rows

    print("section 3", flush=True)
    # 3) Timeframe Coinbase reali (1h/4h/1d)
    tf_rows = []
    for fname, label, ppy in (
        ("BTC_USD-1h.feather", "BTC 1h", 365 * 24),
        ("BTC_USD-4h.feather", "BTC 4h", 365 * 6),
        ("BTC_USD-1d.feather", "BTC 1d", 365),
        ("ETH_USD-1h.feather", "ETH 1h", 365 * 24),
        ("SOL_USD-1h.feather", "SOL 1h", 365 * 24),
        ("XRP_USD-1h.feather", "XRP 1h", 365 * 24),
        ("BNB_USD-1h.feather", "BNB 1h", 365 * 24),
    ):
        df = pd.read_feather(COINBASE_DIR / fname)
        for strat in ("sma_cross_20_50", "momentum_10", "scanner_r1"):
            r = _run(df, strat, ppy=ppy)
            r.update({"market": label, "candles": len(df),
                      "period_start": str(df["date"].iloc[0])[:10],
                      "period_end": str(df["date"].iloc[-1])[:10]})
            tf_rows.append(r)
    out["timeframes"] = tf_rows

    print("section 4", flush=True)
    # 4) Portafoglio paper multi-mercato con configurazioni diverse
    out["portfolio"] = _portfolio([
        {"name": "base r0.5 stop2 max5 fee0.1 slip med", "risk_per_trade": 0.005, "stop_pct": 0.02,
         "max_positions": 5, "fee_rate": 0.001, "slippage": "medium"},
        {"name": "rischio 1.0% stop2 max5", "risk_per_trade": 0.01, "stop_pct": 0.02,
         "max_positions": 5, "fee_rate": 0.001, "slippage": "medium"},
        {"name": "stop 3% max5", "risk_per_trade": 0.005, "stop_pct": 0.03,
         "max_positions": 5, "fee_rate": 0.001, "slippage": "medium"},
        {"name": "max 3 posizioni", "risk_per_trade": 0.005, "stop_pct": 0.02,
         "max_positions": 3, "fee_rate": 0.001, "slippage": "medium"},
        {"name": "fee 0.15% slippage alto", "risk_per_trade": 0.005, "stop_pct": 0.02,
         "max_positions": 5, "fee_rate": 0.0015, "slippage": "high"},
        {"name": "senza costi fee0 slippage basso", "risk_per_trade": 0.005, "stop_pct": 0.02,
         "max_positions": 5, "fee_rate": 0.0, "slippage": "low"},
        {"name": "solo cambio segnale fee0.1 slip med", "risk_per_trade": 0.005, "stop_pct": 0.02,
         "max_positions": 5, "fee_rate": 0.001, "slippage": "medium", "require_reset": True},
        {"name": "solo cambio segnale senza costi", "risk_per_trade": 0.005, "stop_pct": 0.02,
         "max_positions": 5, "fee_rate": 0.0, "slippage": "low", "require_reset": True},
        {"name": "max 1 posizione", "risk_per_trade": 0.005, "stop_pct": 0.02,
         "max_positions": 1, "fee_rate": 0.001, "slippage": "medium"},
    ])

    OUT.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print("scritto", OUT)
    return out


if __name__ == "__main__":
    data = main()
    print("paper_db:", data["paper_db"])
    print("btc costs rows:", len(data["btc_daily_costs"]), "stops:", len(data["btc_daily_stops"]))
    print("markets rows:", len(data["markets_daily"]), "timeframes:", len(data["timeframes"]))
    for p in data["portfolio"]:
        print("portfolio:", p["name"], p["num_trades"], p["win_rate"], p["total_return_pct"],
              p["max_drawdown_pct"])
