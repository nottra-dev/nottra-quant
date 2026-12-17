"""Block 52 candidate strategies (Parte L): measured on the same bench.

Each candidate is an entry-signal generator. It is replayed through the same
Block 50 engine (5 markets, antiloss rules, chosen exit config, fees) and the
same 6 walk-forward folds. Numbers that cannot be measured stay 'non misurato'.
"""
from __future__ import annotations

import dataclasses
from collections.abc import Callable
from typing import Any

import numpy as np
import pandas as pd

from . import block50_measure as b50
from . import block52_measure as b52
from .indicators import adx_series, atr_series, bbands_series, ema_series, rsi_series


def _supertrend(df: pd.DataFrame, period: int = 10, mult: float = 3.0) -> pd.Series:
    d = df.copy().reset_index(drop=True)
    atr = atr_series(d, period)
    hl2 = (d["high"] + d["low"]) / 2.0
    basic_upper = hl2 + mult * atr
    basic_lower = hl2 - mult * atr
    final_upper = pd.Series(np.nan, index=d.index)
    final_lower = pd.Series(np.nan, index=d.index)
    direction = pd.Series(1, index=d.index)
    for i in range(len(d)):
        if i == 0 or pd.isna(atr.iloc[i]):
            final_upper.iloc[i] = basic_upper.iloc[i]
            final_lower.iloc[i] = basic_lower.iloc[i]
            direction.iloc[i] = 1
            continue
        if basic_upper.iloc[i] < final_upper.iloc[i - 1] or d["close"].iloc[i - 1] > final_upper.iloc[i - 1]:
            final_upper.iloc[i] = basic_upper.iloc[i]
        else:
            final_upper.iloc[i] = final_upper.iloc[i - 1]
        if basic_lower.iloc[i] > final_lower.iloc[i - 1] or d["close"].iloc[i - 1] < final_lower.iloc[i - 1]:
            final_lower.iloc[i] = basic_lower.iloc[i]
        else:
            final_lower.iloc[i] = final_lower.iloc[i - 1]
        if direction.iloc[i - 1] == 1:
            direction.iloc[i] = -1 if d["close"].iloc[i] < final_lower.iloc[i] else 1
        else:
            direction.iloc[i] = 1 if d["close"].iloc[i] > final_upper.iloc[i] else -1
    return direction


def _stoch_rsi(close: pd.Series, period: int = 14, smooth: int = 3):
    rsi = rsi_series(close, period)
    rmin = rsi.rolling(period).min()
    rmax = rsi.rolling(period).max()
    denom = (rmax - rmin).replace(0, np.nan)
    stoch = (rsi - rmin) / denom
    k = stoch.rolling(smooth).mean()
    dline = k.rolling(smooth).mean()
    return k, dline


def sig_donchian55(frame: pd.DataFrame) -> pd.Series:
    d = frame.copy().reset_index(drop=True)
    prev_high = d["high"].shift(1).rolling(55).max()
    return (d["close"] > prev_high).fillna(False)


def sig_keltner(frame: pd.DataFrame) -> pd.Series:
    d = frame.copy().reset_index(drop=True)
    ema20 = ema_series(d["close"], 20)
    atr = atr_series(d, 20)
    upper = ema20 + 2 * atr
    vol_avg = d["volume"].rolling(20).mean()
    cond = (d["close"] > upper) & (d["volume"] > vol_avg)
    return cond.fillna(False)


def sig_supertrend(frame: pd.DataFrame) -> pd.Series:
    d = frame.copy().reset_index(drop=True)
    direction = _supertrend(d, 10, 3.0)
    flip = (direction == 1) & (direction.shift(1) == -1)
    return flip.fillna(False)


def sig_bollinger_filtered(frame: pd.DataFrame) -> pd.Series:
    d = frame.copy().reset_index(drop=True)
    bands = bbands_series(d["close"], 20, 2.0, 2.0)
    vol_avg = d["volume"].rolling(20).mean()
    adx = adx_series(d, 14)
    cond = (d["close"] > bands["upperband"]) & (d["volume"] > vol_avg * 1.5) & (adx >= 20)
    return cond.fillna(False)


def sig_stoch_rsi_range(frame: pd.DataFrame) -> pd.Series:
    d = frame.copy().reset_index(drop=True)
    k, dline = _stoch_rsi(d["close"], 14, 3)
    adx = adx_series(d, 14)
    cross = (k > dline) & (k.shift(1) <= dline.shift(1))
    in_range = adx < 20
    oversold = (k < 0.2) & (dline < 0.2)
    cond = cross & in_range & oversold
    return cond.fillna(False)


CANDIDATES: dict[str, tuple[str, Callable[[pd.DataFrame], pd.Series]]] = {
    "donchian": ("Donchian 20/55 con stop ATR", sig_donchian55),
    "keltner": ("Keltner Breakout con filtro ATR e volume", sig_keltner),
    "supertrend": ("Supertrend Flip ATR10 x3", sig_supertrend),
    "bollinger_breakout_filtered": ("Bollinger Breakout con filtro volume/regime", sig_bollinger_filtered),
    "stoch_rsi_range": ("Stochastic RSI Cross nei range", sig_stoch_rsi_range),
}


def prepare_custom(frames: dict[str, pd.DataFrame], sig_fn) -> dict[str, dict[str, Any]]:
    prepared = b50.prepare_markets(frames)
    for symbol, frame in frames.items():
        sig = sig_fn(frame)
        prepared[symbol]["signal"] = [bool(x) for x in sig.fillna(False).tolist()]
    return prepared


def _buyhold_oos(frames: dict[str, pd.DataFrame], split: dict[str, Any]) -> tuple[float, float]:
    si = int(split["test_start_index"])
    ei = int(split["test_end_index"])
    starts = [float(frames[s]["close"].iloc[si]) for s in b50.MARKET_ORDER]
    eq = []
    for i in range(si, ei + 1):
        val = 0.0
        for idx, s in enumerate(b50.MARKET_ORDER):
            val += (1000.0 / 5.0) * (float(frames[s]["close"].iloc[i]) / starts[idx])
        eq.append(val)
    ret = (eq[-1] / 1000.0 - 1.0) * 100.0
    peak = eq[0]
    dd = 0.0
    for v in eq:
        peak = max(peak, v)
        if peak > 0:
            dd = max(dd, (peak - v) / peak * 100.0)
    return ret, dd


def measure_candidates(
    frames: dict[str, pd.DataFrame],
    split: dict[str, Any],
    cfg_base: Any,
) -> dict[str, Any]:
    """Return per-candidate measured numbers + verdict."""
    out: dict[str, Any] = {}
    bh_ret, bh_dd = _buyhold_oos(frames, split)
    for key, (display, sig_fn) in CANDIDATES.items():
        prepared = prepare_custom(frames, sig_fn)
        oos_run = b50.simulate_markets(
            prepared, b50.MARKET_ORDER, cfg_base,
            int(split["test_start_index"]), int(split["test_end_index"]),
        )
        oos_m = oos_run["metrics"]
        folds = b52._walk_forward_folds(prepared, cfg_base, b52.FOLDS)
        cfg_slip = dataclasses.replace(
            cfg_base, slippage_measured_pct=float(cfg_base.slippage_measured_pct) + 0.10
        )
        slip_run = b50.simulate_markets(
            prepared, b50.MARKET_ORDER, cfg_slip,
            int(split["test_start_index"]), int(split["test_end_index"]),
        )
        slip_m = slip_run["metrics"]
        ops = int(oos_m.get("operations") or 0)
        ret = oos_m.get("return_pct")
        dd = oos_m.get("max_drawdown_pct")
        slip_ret = slip_m.get("return_pct")
        beats_bh = (ret is not None) and (ret > bh_ret)
        dd_ok = (dd is not None) and (dd <= bh_dd * 0.5)
        ops_ok = ops >= 100
        slip_ok = (slip_ret is not None) and (slip_ret > 0)
        verdict = "TENERE" if (beats_bh and dd_ok and ops_ok and slip_ok) else "SCARTARE"
        reasons = []
        ret_s = "non misurato" if ret is None else f"{float(ret):.4f}"
        dd_s = "non misurato" if dd is None else f"{float(dd):.4f}"
        slip_s = "non misurato" if slip_ret is None else f"{float(slip_ret):.4f}"
        if not beats_bh:
            if ret is None:
                reasons.append(f"rendimento non misurato: non batte buy&hold ({bh_ret:.2f})")
            else:
                reasons.append(f"non batte buy&hold ({ret_s} vs {bh_ret:.2f})")
        if not dd_ok:
            if dd is None:
                reasons.append("calo massimo non misurato")
            else:
                reasons.append(f"calo massimo {dd_s} > 50% di {bh_dd:.2f}")
        if not ops_ok:
            reasons.append(f"operazioni {ops} < 100")
        if not slip_ok:
            if slip_ret is None:
                reasons.append("slippage non misurato")
            else:
                reasons.append(f"slippage non positivo ({slip_s})")
        # if zero trades, add antiloss note
        if ops == 0 and oos_run.get("signals_evaluated", 0) > 0:
            blocked = oos_run.get("blocked_by_rule") or {}
            if blocked:
                reasons.append("tutte le entrate bloccate dalle regole anti-perdita: " + ", ".join(f"{k}={v}" for k, v in blocked.items()))
        out[key] = {
            "name": display,
            "verdict": verdict,
            "reason": "; ".join(reasons) if reasons else "passa tutti i criteri",
            "operations": ops,
            "return_pct": ret,
            "max_drawdown_pct": dd,
            "win_rate_pct": oos_m.get("win_rate_pct"),
            "slippage_return_pct": slip_ret,
            "buyhold_return_pct": round(bh_ret, 4),
            "buyhold_max_drawdown_pct": round(bh_dd, 4),
            "walk_forward_folds": [
                {
                    "fold": f.get("fold"),
                    "operations": f.get("operations"),
                    "return_pct": f.get("return_pct"),
                    "max_drawdown_pct": f.get("max_drawdown_pct"),
                }
                for f in folds
            ],
            "fold_returns_positive": sum(1 for f in folds if (f.get("return_pct") or 0) > 0),
            "min_fold_operations": min((f.get("operations") or 0) for f in folds) if folds else 0,
        }
    return out
