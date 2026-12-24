"""Blocco 68: modello addestrato offline (gradient boosting, gratis, solo locale).

Il modello impara a stimare il rendimento delle prossime 5 sedute dalle feature
che il progetto gia' calcola. Regole ferree:

- nessun dato del futuro nel training: walk-forward, a ogni riaddestramento il
  modello vede solo righe il cui rendimento futuro era gia' chiuso prima della
  data di previsione (``target_end_date < data``);
- stesso periodo dentro/fuori campione del Blocco 67: dentro < 2023-01-01,
  fuori >= 2023-01-01;
- stessi costi: fee 0,1% + slippage 0,05% per lato;
- nessun dato esce da questo computer: biblioteca scikit-learn locale.

Il modulo serve anche all'agente autonomo (filtro di consenso) e alla
dashboard (quale dei due ha pesato: regole o modello).
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .indicators import atr_series, rsi_series, sma_series

ROOT = Path(__file__).resolve().parents[1]
SCANNER_DIR = ROOT / "user_data" / "scanner51"
SPLIT = "2023-01-01"
HORIZON = 5
FEE = 0.001
SLIP = 0.0005
STOP_PCT = 0.08
TAKE_PCT = 0.20
LOOKBACK = 20
MODEL_PATH = ROOT / "paper" / "ai_model.joblib"
FEATURES: tuple[str, ...] = (
    "trend_vs_ma200", "mom_1m", "mom_3m", "mom_12m", "vol_20d",
    "rel_volume", "dist_52w_high", "dist_52w_low", "rsi14", "atr_pct",
)
MODEL_PARAMS: dict[str, Any] = {
    "max_iter": 120, "max_depth": 3, "learning_rate": 0.05,
    "min_samples_leaf": 40, "l2_regularization": 1.0, "random_state": 0,
}


def read_market(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    df["d"] = df["date"].astype(str).str[:10]
    df = df.drop_duplicates("d").sort_values("d").reset_index(drop=True)
    for col in ("open", "high", "low", "close", "volume"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df.dropna(subset=["close"]).reset_index(drop=True)


def features_for_df(df: pd.DataFrame) -> pd.DataFrame:
    """Features trailing (solo candele fino a oggi) + etichetta futura per il training."""
    close = df["close"].astype(float)
    rsi = rsi_series(close, 14).to_numpy(dtype=float)
    sma200 = sma_series(close, 200).to_numpy(dtype=float)
    atr = atr_series(df, 14).to_numpy(dtype=float)
    c = close.to_numpy(dtype=float)
    hh = pd.Series(df["high"].astype(float)).rolling(252, min_periods=60).max().to_numpy(dtype=float)
    ll = pd.Series(df["low"].astype(float)).rolling(252, min_periods=60).min().to_numpy(dtype=float)
    vol = df["volume"].astype(float).to_numpy(dtype=float)
    vmean = pd.Series(vol).rolling(20, min_periods=20).mean().shift(1).to_numpy(dtype=float)
    rets = pd.Series(c).pct_change()
    vol20 = (rets.rolling(20, min_periods=10).std(ddof=1) * math.sqrt(252)).to_numpy(dtype=float)
    n = len(c)

    def mom(k: int) -> np.ndarray:
        out = np.full(n, np.nan)
        if n > k:
            out[k:] = c[k:] / c[:-k] - 1.0
        return out

    with np.errstate(divide="ignore", invalid="ignore"):
        feat = pd.DataFrame({
            "date": df["d"].astype(str).str[:10],
            "close": c,
            "trend_vs_ma200": np.where(sma200 > 0, c / sma200 - 1.0, np.nan),
            "mom_1m": mom(21),
            "mom_3m": mom(63),
            "mom_12m": mom(252),
            "vol_20d": vol20,
            "rel_volume": np.where(vmean > 0, vol / vmean, np.nan),
            "dist_52w_high": np.where(hh > 0, c / hh - 1.0, np.nan),
            "dist_52w_low": np.where(ll > 0, c / ll - 1.0, np.nan),
            "rsi14": rsi,
            "atr_pct": np.where(c > 0, atr / c * 100.0, np.nan),
        })
    feat["fwd_ret"] = feat["close"].shift(-HORIZON) / feat["close"] - 1.0
    feat["target_end_date"] = feat["date"].shift(-HORIZON)
    return feat


def collect_dataset(cache_dir: str | Path | None = None) -> pd.DataFrame:
    base = Path(cache_dir) if cache_dir is not None else SCANNER_DIR
    parts: list[pd.DataFrame] = []
    for path in sorted(base.glob("*.csv")):
        try:
            df = read_market(path)
        except (OSError, ValueError, KeyError):
            continue
        if len(df) < 300:
            continue
        f = features_for_df(df)
        f["market"] = path.stem
        parts.append(f)
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()


def _model():
    from sklearn.ensemble import HistGradientBoostingRegressor

    return HistGradientBoostingRegressor(**MODEL_PARAMS)


def _clean_xy(rows: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    x = rows[list(FEATURES)].replace([np.inf, -np.inf], np.nan)
    mask = x.notna().all(axis=1) & rows["fwd_ret"].notna() & np.isfinite(rows["fwd_ret"])
    return x[mask], rows.loc[mask, "fwd_ret"]


def walk_forward_scores(
    dataset: pd.DataFrame,
    *,
    retrain_every: int = 126,
    min_train_rows: int = 1500,
) -> pd.DataFrame:
    """Walk-forward: ogni previsione usa solo un modello addestrato su dati passati.

    Ritorna una tabella con date, market, score (rendimento atteso 5 sedute).
    Le righe senza storia sufficiente non hanno previsione.
    """
    dates = sorted(dataset["date"].dropna().unique().tolist())
    out: list[pd.DataFrame] = []
    model = None
    for k in range(0, len(dates), retrain_every):
        block_dates = set(dates[k:k + retrain_every])
        t0 = dates[k]
        train_rows = dataset[(dataset["target_end_date"].notna())
                             & (dataset["target_end_date"] < t0)
                             & (dataset["date"] < t0)]
        x_train, y_train = _clean_xy(train_rows)
        if len(x_train) < min_train_rows:
            continue
        model = _model()
        model.fit(x_train.to_numpy(dtype=float), y_train.to_numpy(dtype=float))
        block = dataset[dataset["date"].isin(block_dates)]
        xb = block[list(FEATURES)].replace([np.inf, -np.inf], np.nan)
        ok = xb.notna().all(axis=1)
        if int(ok.sum()) == 0:
            continue
        scores = model.predict(xb[ok].to_numpy(dtype=float))
        out.append(pd.DataFrame({
            "date": block.loc[ok, "date"].to_numpy(),
            "market": block.loc[ok, "market"].to_numpy(),
            "score": scores,
        }))
    if not out:
        return pd.DataFrame(columns=["date", "market", "score"])
    return pd.concat(out, ignore_index=True)


def score_latest(df: pd.DataFrame, model: Any) -> float | None:
    """Punteggio del modello per l'ultima seduta chiusa di un mercato."""
    f = features_for_df(df)
    last = f.iloc[-1]
    x = pd.DataFrame([{k: float(last[k]) for k in FEATURES}]).replace([np.inf, -np.inf], np.nan)
    if x.isna().any().any():
        return None
    pred = float(model.predict(x.to_numpy(dtype=float))[0])
    return pred if math.isfinite(pred) else None


def save_model(model: Any, meta: dict[str, Any], path: str | Path | None = None) -> Path:
    import joblib

    target = Path(path) if path is not None else MODEL_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": model, "features": list(FEATURES), "meta": meta}, target)
    return target


def load_model(path: str | Path | None = None) -> dict[str, Any] | None:
    """Return {'model','features','meta'} or None when the file is missing/broken."""
    import joblib

    target = Path(path) if path is not None else MODEL_PATH
    if not target.exists():
        return None
    try:
        payload = joblib.load(target)
    except Exception:  # noqa: BLE001 - broken file means "model not available"
        return None
    if not isinstance(payload, dict) or "model" not in payload:
        return None
    if list(payload.get("features") or []) != list(FEATURES):
        return None
    return payload


def breakout_signal(df: pd.DataFrame, lookback: int = LOOKBACK) -> np.ndarray:
    """Rottura del massimo delle ultime ``lookback`` sedute (regola del Blocco 67)."""
    high = df["high"].astype(float)
    close = df["close"].astype(float).to_numpy()
    prior = high.rolling(lookback, min_periods=lookback).max().shift(1).to_numpy(dtype=float)
    with np.errstate(invalid="ignore"):
        return np.nan_to_num((close >= prior).astype(float), nan=0.0).astype(bool)


def backtest_tp_sl(
    df: pd.DataFrame,
    signal: np.ndarray,
    *,
    start: int = 0,
    end: int | None = None,
    stop_pct: float = STOP_PCT,
    take_pct: float = TAKE_PCT,
    fee: float = FEE,
    slip: float = SLIP,
) -> dict[str, Any]:
    """Long only, all-in, fee+slippage per lato, stop poi target dentro la seduta.

    Stesso motore del Blocco 67 (stessa griglia di costi e regole di ingresso).
    """
    o = df["open"].astype(float).to_numpy()
    h = df["high"].astype(float).to_numpy()
    low = df["low"].astype(float).to_numpy()
    c = df["close"].astype(float).to_numpy()
    n = len(c)
    end_i = n if end is None else min(end, n)
    equity = 1.0
    peak = 1.0
    max_dd = 0.0
    trades: list[float] = []
    in_pos = False
    entry_px = 0.0
    stop_px = 0.0
    tp_px = 0.0
    start_i = max(start, 1)
    for i in range(start_i, end_i):
        if in_pos:
            fill = None
            if low[i] <= stop_px:
                fill = min(o[i], stop_px)
            elif h[i] >= tp_px:
                fill = max(o[i], tp_px)
            if fill is not None:
                fill = fill * (1.0 - slip)
                equity *= (fill / entry_px) * (1.0 - fee) / (1.0 + fee)
                trades.append(fill / entry_px - 1.0)
                in_pos = False
                peak = max(peak, equity)
                max_dd = max(max_dd, (peak - equity) / peak * 100.0)
                continue
        elif i > start_i and signal[i - 1]:
            entry_px = o[i] * (1.0 + slip)
            in_pos = True
            stop_px = entry_px * (1.0 - stop_pct)
            tp_px = entry_px * (1.0 + take_pct)
        if in_pos:
            mtm = equity * (c[i] / entry_px)
            peak = max(peak, mtm)
            max_dd = max(max_dd, (peak - mtm) / peak * 100.0)
    if in_pos:
        fill = c[end_i - 1] * (1.0 - slip)
        equity *= (fill / entry_px) * (1.0 - fee) / (1.0 + fee)
        trades.append(fill / entry_px - 1.0)
        max_dd = max(max_dd, (peak - equity) / peak * 100.0)
    wins = [t for t in trades if t > 0]
    losses = [t for t in trades if t <= 0]
    gp = sum(wins)
    gl = abs(sum(losses))
    pf = None
    if gl > 0:
        pf = gp / gl
    elif gp > 0:
        pf = 999.0
    return {
        "num_trades": len(trades),
        "wins": len(wins),
        "trade_return_sum": sum(trades),
        "gross_profit_sum": gp,
        "gross_loss_sum": gl,
        "win_rate": round(len(wins) / len(trades) * 100.0, 2) if trades else 0.0,
        "net_profit_pct": round((equity - 1.0) * 100.0, 2),
        "final_100_eur": round(100.0 * equity, 2),
        "avg_profit_pct": round(sum(trades) / len(trades) * 100.0, 3) if trades else 0.0,
        "max_drawdown_pct": round(max_dd, 2),
        "profit_factor": None if pf is None else round(pf, 3),
    }
