"""Block 48: anti-loss engine.

Six measurable rules around every new paper entry:

1. portfolio stop: stop new entries when equity falls by the configured
   percentage from its peak; resume only with an explicit command
   (``nottra-quant risk-resume``) or after the configured window;
2. volatility sizing: fixed risk per trade, units = risk / real stop
   distance, so a wider volatile stop buys fewer units;
3. cost filter: enter only when the expected move (trailing ATR) is at
   least N times the measured total cost (commission + measured slippage
   + measured spread);
4. regime filter: no entry when the market is flat (low ADX or narrow
   candle range); the dashboard shows the current regime and who decides;
5. losing streak: after N losses in a row, stop for the configured window
   or until the explicit resume;
6. survival simulation: 10,000 accounts on the real trades with the same
   rules; if the inputs are missing the answer is "non misurato".

Everything is pure Python with JSON state, so the rules can be tested
without an exchange, without Freqtrade and without network access.
"""

from __future__ import annotations

import json
import math
import random
from dataclasses import asdict, dataclass, field, fields
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from .files import atomic_write_json
from .metrics import parse_ts
from .regime import RegimeLimits, regime_indicators

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "configs" / "antiloss.json"
STATE_PATH = ROOT / "paper" / "antiloss_state.json"
DATA_DIR = ROOT / "user_data" / "data" / "coinbase"
CANDLES_1M = DATA_DIR / "BTC_USD-1m.feather"
CANDLES_BY_TIMEFRAME = {
    "15m": DATA_DIR / "BTC_USD-15m.feather",
    "1h": DATA_DIR / "BTC_USD-1h.feather",
    "4h": DATA_DIR / "BTC_USD-4h.feather",
    "1d": DATA_DIR / "BTC_USD-1d.feather",
}
FEE_SOURCE_URL = (
    "https://www.coinbase.com/blog/were-lowering-fees-for-many-active-traders-on-coinbase-advanced"
)
FEE_HELP_URL = (
    "https://help.coinbase.com/en/coinbase/trading-and-funding/advanced-trade/advanced-trade-fees"
)

RULES = (
    "portfolio_stop",
    "volatility_size",
    "cost_filter",
    "regime_filter",
    "loss_streak",
    "survival_sim",
)
RULE_LABELS = {
    "portfolio_stop": "Regola 1 - stop di portafoglio",
    "volatility_size": "Regola 2 - dimensione per volatilita",
    "cost_filter": "Regola 3 - filtro sul costo",
    "regime_filter": "Regola 4 - filtro di regime",
    "loss_streak": "Regola 5 - blocco dopo perdite consecutive",
    "survival_sim": "Regola 6 - simulazione di sopravvivenza",
}
ENABLED_FIELDS = {
    "portfolio_stop": "portfolio_stop_enabled",
    "volatility_size": "volatility_size_enabled",
    "cost_filter": "cost_filter_enabled",
    "regime_filter": "regime_filter_enabled",
    "loss_streak": "loss_streak_enabled",
    "survival_sim": "survival_sim_enabled",
    "exit_trailing": "exit_trailing_enabled",
    "exit_partial": "exit_partial_enabled",
    "exit_time": "exit_time_enabled",
    "exit_breakeven": "exit_breakeven_enabled",
}
EXIT_RULES = (
    "exit_trailing",
    "exit_partial",
    "exit_time",
    "exit_breakeven",
)
EXIT_RULE_LABELS = {
    "exit_trailing": "Uscita 1 - stop mobile (ATR)",
    "exit_partial": "Uscita 2 - prendita parziale",
    "exit_time": "Uscita 3 - chiusura a tempo massimo",
    "exit_breakeven": "Uscita 4 - stop a pari dopo il primo guadagno pari al rischio",
}
ALL_RULES = RULES + EXIT_RULES


def _fmt(value: float | None, digits: int = 4) -> str:
    if value is None:
        return "non misurato"
    return f"{value:.{digits}f}".replace(".", ",")


def _iso(ts: datetime | str | None) -> str | None:
    if ts is None:
        return None
    value = parse_ts(ts)
    return value.isoformat()


@dataclass(frozen=True)
class AntiLossConfig:
    portfolio_stop_enabled: bool = True
    portfolio_stop_pct: float = 10.0
    portfolio_stop_window_hours: float = 24.0
    volatility_size_enabled: bool = True
    risk_per_trade_pct: float = 1.0
    max_position_pct: float = 20.0
    stop_min_pct: float = 1.0
    stop_atr_mult: float = 2.0
    stop_max_pct: float = 10.0
    cost_filter_enabled: bool = True
    cost_multiple: float = 3.0
    commission_roundtrip_pct: float = 0.20
    slippage_measured_pct: float = 0.0083
    spread_measured_pct: float = 0.000022
    regime_filter_enabled: bool = True
    regime_min_adx: float = 20.0
    regime_min_range_pct: float = 0.10
    loss_streak_enabled: bool = True
    loss_streak_limit: int = 3
    loss_streak_window_hours: float = 24.0
    survival_sim_enabled: bool = True
    survival_accounts: int = 10000
    survival_start_balance: float = 1000.0
    survival_limit_pct: float = 10.0
    default_horizon: str = "1h"
    default_horizon_reason: str = ""
    exit_trailing_enabled: bool = True
    trailing_atr_mult: float = 1.5
    exit_partial_enabled: bool = True
    partial_tp_r: float = 1.0
    partial_tp_pct: float = 50.0
    exit_time_enabled: bool = True
    max_hold_bars: int = 20
    exit_breakeven_enabled: bool = True
    breakeven_at_r: float = 1.0
    exit_config_reason: str = ""

    def validate(self) -> None:
        if self.default_horizon not in CANDLES_BY_TIMEFRAME:
            raise ValueError("default_horizon must be one of 15m, 1h, 4h, 1d")
        if not 0 < self.portfolio_stop_pct < 100:
            raise ValueError("portfolio_stop_pct must be in (0, 100)")
        if self.portfolio_stop_window_hours < 0:
            raise ValueError("portfolio_stop_window_hours must be >= 0")
        if not 0 < self.risk_per_trade_pct <= 100:
            raise ValueError("risk_per_trade_pct must be in (0, 100]")
        if not 0 < self.max_position_pct <= 100:
            raise ValueError("max_position_pct must be in (0, 100]")
        if not 0 < self.stop_min_pct <= self.stop_max_pct <= 100:
            raise ValueError("stop percentages must satisfy 0 < min <= max <= 100")
        if self.stop_atr_mult <= 0:
            raise ValueError("stop_atr_mult must be positive")
        if self.cost_multiple < 1:
            raise ValueError("cost_multiple must be >= 1")
        if min(self.commission_roundtrip_pct, self.slippage_measured_pct,
               self.spread_measured_pct) < 0:
            raise ValueError("cost components must be >= 0")
        if self.regime_min_adx < 0 or self.regime_min_range_pct < 0:
            raise ValueError("regime thresholds must be >= 0")
        if self.loss_streak_limit < 1:
            raise ValueError("loss_streak_limit must be >= 1")
        if self.loss_streak_window_hours < 0:
            raise ValueError("loss_streak_window_hours must be >= 0")
        if self.survival_accounts < 1:
            raise ValueError("survival_accounts must be >= 1")
        if self.survival_start_balance <= 0:
            raise ValueError("survival_start_balance must be positive")
        if not 0 < self.survival_limit_pct < 100:
            raise ValueError("survival_limit_pct must be in (0, 100)")
        if self.trailing_atr_mult <= 0:
            raise ValueError("trailing_atr_mult must be positive")
        if self.partial_tp_r <= 0:
            raise ValueError("partial_tp_r must be positive")
        if not 0 < self.partial_tp_pct < 100:
            raise ValueError("partial_tp_pct must be in (0, 100)")
        if self.max_hold_bars < 1:
            raise ValueError("max_hold_bars must be >= 1")
        if self.breakeven_at_r <= 0:
            raise ValueError("breakeven_at_r must be positive")

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

    def rule_enabled(self, rule: str) -> bool:
        return bool(getattr(self, ENABLED_FIELDS[rule]))


def load_config(path: str | Path | None = None) -> AntiLossConfig:
    target = Path(path) if path is not None else CONFIG_PATH
    if not target.exists():
        return AntiLossConfig()
    payload = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("antiloss config must be a JSON object")
    known = {f.name for f in fields(AntiLossConfig)}
    cfg = AntiLossConfig(**{key: value for key, value in payload.items() if key in known})
    cfg.validate()
    return cfg


def save_config(cfg: AntiLossConfig, path: str | Path | None = None) -> Path:
    cfg.validate()
    target = Path(path) if path is not None else CONFIG_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(target, cfg.as_dict())
    return target


def update_config(changes: dict[str, Any], path: str | Path | None = None) -> AntiLossConfig:
    target = Path(path) if path is not None else CONFIG_PATH
    raw: dict[str, Any] = {}
    if target.exists():
        loaded = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            raw = loaded
    known = {f.name for f in fields(AntiLossConfig)}
    unknown = sorted(set(changes) - known)
    if unknown:
        raise ValueError(f"unknown antiloss keys: {', '.join(unknown)}")
    cfg = AntiLossConfig(**{**raw, **changes})
    cfg.validate()
    save_config(cfg, target)
    return cfg


def set_rule_enabled(rule: str, on: bool, path: str | Path | None = None) -> AntiLossConfig:
    if rule not in ENABLED_FIELDS:
        raise ValueError(f"unknown antiloss rule: {rule}")
    return update_config({ENABLED_FIELDS[rule]: bool(on)}, path)


def total_cost_breakdown(cfg: AntiLossConfig) -> dict[str, float]:
    commission = float(cfg.commission_roundtrip_pct)
    slippage = float(cfg.slippage_measured_pct)
    spread = float(cfg.spread_measured_pct)
    total = commission + slippage + spread
    threshold = total * float(cfg.cost_multiple)
    return {
        "commission_pct": commission,
        "slippage_pct": slippage,
        "spread_pct": spread,
        "total_cost_pct": total,
        "multiple": float(cfg.cost_multiple),
        "threshold_pct": threshold,
    }


@dataclass
class AntiLossState:
    peak_equity: float = 0.0
    last_equity: float = 0.0
    portfolio_stop_active: bool = False
    portfolio_stop_at: str | None = None
    portfolio_stop_until: str | None = None
    portfolio_stop_reason: str = ""
    consecutive_losses: int = 0
    streak_stop_active: bool = False
    streak_stop_at: str | None = None
    streak_stop_until: str | None = None
    streak_stop_reason: str = ""
    last_decision: dict[str, Any] = field(default_factory=dict)
    blocked_counts: dict[str, int] = field(default_factory=dict)
    updated_at: str = ""
    load_error: str = ""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_state(path: str | Path | None = None) -> AntiLossState:
    target = Path(path) if path is not None else STATE_PATH
    if not target.exists():
        return AntiLossState()
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("state must be an object")
    except (OSError, ValueError) as exc:
        return AntiLossState(load_error=f"{exc.__class__.__name__}: {exc}")
    known = {f.name for f in fields(AntiLossState)} - {"load_error"}
    state = AntiLossState(**{key: payload[key] for key in payload if key in known})
    if not isinstance(state.blocked_counts, dict):
        state.blocked_counts = {}
    if not isinstance(state.last_decision, dict):
        state.last_decision = {}
    return state


def save_state(state: AntiLossState, path: str | Path | None = None) -> Path:
    target = Path(path) if path is not None else STATE_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = state.as_dict()
    payload.pop("load_error", None)
    payload["updated_at"] = datetime.now(UTC).isoformat()
    atomic_write_json(target, payload)
    return target


def _until_from(now: datetime | str, hours: float) -> str | None:
    if hours <= 0:
        return None
    return (parse_ts(now) + timedelta(hours=float(hours))).isoformat()


def refresh_stops(state: AntiLossState, cfg: AntiLossConfig, now: datetime | str) -> None:
    """Lift time-limited stops when their declared window is over."""
    stamp = parse_ts(now)
    if (state.portfolio_stop_active and state.portfolio_stop_until
            and stamp >= parse_ts(state.portfolio_stop_until)):
        state.portfolio_stop_active = False
        state.portfolio_stop_until = None
        state.portfolio_stop_reason = ""
        if state.last_equity > 0:
            state.peak_equity = state.last_equity
    if (state.streak_stop_active and state.streak_stop_until
            and stamp >= parse_ts(state.streak_stop_until)):
        state.streak_stop_active = False
        state.streak_stop_until = None
        state.streak_stop_reason = ""
        state.consecutive_losses = 0


def observe_equity(
    state: AntiLossState,
    equity: float,
    now: datetime | str,
    cfg: AntiLossConfig,
) -> None:
    """Update peak and last equity; trigger the portfolio stop at the limit."""
    equity = float(equity)
    if not math.isfinite(equity) or equity <= 0:
        return
    refresh_stops(state, cfg, now)
    if state.peak_equity <= 0 or equity > state.peak_equity:
        state.peak_equity = equity
    state.last_equity = equity
    if not cfg.portfolio_stop_enabled:
        return
    drawdown = (state.peak_equity - equity) / state.peak_equity * 100.0
    if drawdown >= cfg.portfolio_stop_pct and not state.portfolio_stop_active:
        stamp = parse_ts(now)
        state.portfolio_stop_active = True
        state.portfolio_stop_at = stamp.isoformat()
        state.portfolio_stop_until = _until_from(stamp, cfg.portfolio_stop_window_hours)
        when = (
            f"fino a {state.portfolio_stop_until} o comando esplicito"
            if state.portfolio_stop_until
            else "fino a comando esplicito"
        )
        state.portfolio_stop_reason = (
            f"STOP DI PORTAFOGLIO: calo {_fmt(drawdown, 2)}% >= "
            f"{_fmt(cfg.portfolio_stop_pct, 2)}% dal massimo "
            f"{_fmt(state.peak_equity, 2)} USD; nuovi ingressi bloccati {when} "
            "(nottra-quant risk-resume)"
        )


def record_trade_result(
    state: AntiLossState,
    pnl_abs: float,
    now: datetime | str,
    cfg: AntiLossConfig,
) -> None:
    """Update the consecutive-loss counter after a measured closed trade."""
    refresh_stops(state, cfg, now)
    if pnl_abs > 0:
        state.consecutive_losses = 0
        return
    state.consecutive_losses += 1
    if not cfg.loss_streak_enabled:
        return
    if state.consecutive_losses >= cfg.loss_streak_limit and not state.streak_stop_active:
        stamp = parse_ts(now)
        state.streak_stop_active = True
        state.streak_stop_at = stamp.isoformat()
        state.streak_stop_until = _until_from(stamp, cfg.loss_streak_window_hours)
        when = (
            f"per {_fmt(cfg.loss_streak_window_hours, 1)} ore (fino a {state.streak_stop_until}) "
            "o fino a revisione esplicita"
            if state.streak_stop_until
            else "fino a revisione esplicita (nottra-quant risk-resume)"
        )
        state.streak_stop_reason = (
            f"BLOCCO PERDITE CONSECUTIVE: {state.consecutive_losses} perdite di fila "
            f"(limite {cfg.loss_streak_limit}); nuovi ingressi fermi {when}"
        )


def resume_all(
    state: AntiLossState,
    now: datetime | str,
    cfg: AntiLossConfig | None = None,
    *,
    note: str = "",
) -> str:
    """Explicit resume: clear portfolio and losing-streak stops, rebase the peak."""
    cfg = cfg or AntiLossConfig()
    refresh_stops(state, cfg, now)
    cleared: list[str] = []
    if state.portfolio_stop_active:
        state.portfolio_stop_active = False
        state.portfolio_stop_at = None
        state.portfolio_stop_until = None
        state.portfolio_stop_reason = ""
        cleared.append("stop di portafoglio")
    if state.streak_stop_active or state.consecutive_losses:
        state.streak_stop_active = False
        state.streak_stop_at = None
        state.streak_stop_until = None
        state.streak_stop_reason = ""
        state.consecutive_losses = 0
        cleared.append("blocco perdite consecutive")
    if not cleared:
        return "nessuno stop attivo: niente da riprendere"
    if state.last_equity > 0:
        state.peak_equity = state.last_equity
    suffix = f" ({note})" if note else ""
    return (
        "ripreso: " + ", ".join(cleared)
        + f"; massimo riallineato a {_fmt(state.peak_equity, 2)} USD{suffix}"
    )


def regime_decision(
    *,
    adx: float | None,
    range_pct: float | None,
    atr_pct: float | None,
    cfg: AntiLossConfig,
    source: str = "",
    candle: str | None = None,
) -> dict[str, Any]:
    """Classify the current market and say who decides about new entries."""
    if adx is None or range_pct is None or atr_pct is None:
        return {
            "available": False,
            "label": "non misurato",
            "adx": adx,
            "range_pct": range_pct,
            "atr_pct": atr_pct,
            "thresholds": {
                "adx_min": cfg.regime_min_adx,
                "range_min_pct": cfg.regime_min_range_pct,
            },
            "flat": None,
            "blocked": False,
            "decider": "regola 4 spenta" if not cfg.regime_filter_enabled else "filtro di regime (regola 4)",
            "decision": "non misurato: ADX o range assenti, nessun ingresso",
            "reason": "non misurato: candele insufficienti per ADX/range",
            "source": source,
            "candle": candle,
        }
    low_adx = float(adx) < cfg.regime_min_adx
    tight_range = float(range_pct) < cfg.regime_min_range_pct
    flat = low_adx or tight_range
    unstable = (
        float(atr_pct) > RegimeLimits().atr_pct_max
        or float(range_pct) > RegimeLimits().range_pct_max
        or float(adx) > RegimeLimits().adx_max
    )
    label = "piatto" if flat else ("instabile" if unstable else "in movimento")
    blocked = bool(cfg.regime_filter_enabled and flat)
    parts = []
    if low_adx:
        parts.append(f"ADX {_fmt(float(adx), 2)} < {_fmt(cfg.regime_min_adx, 2)}")
    if tight_range:
        parts.append(f"range {_fmt(float(range_pct), 4)}% < {_fmt(cfg.regime_min_range_pct, 4)}%")
    if not cfg.regime_filter_enabled:
        detail = " e ".join(parts) if parts else "nessuna soglia superata"
        decider = "regola 4 spenta: nessun filtro di regime"
        decision = "permette ingressi (la dimensione resta decisa dalla regola 2)"
        reason = f"regime {label}: regola spenta, {detail}"
    elif flat:
        decider = "filtro di regime (regola 4)"
        decision = "BLOCCA nuovi ingressi: mercato piatto"
        reason = "regime piatto: " + " e ".join(parts)
    else:
        decider = "filtro di regime (regola 4)"
        decision = "permette ingressi"
        reason = (
            f"regime {label}: ADX {_fmt(float(adx), 2)} >= {_fmt(cfg.regime_min_adx, 2)} "
            f"e range {_fmt(float(range_pct), 4)}% >= {_fmt(cfg.regime_min_range_pct, 4)}%"
        )
    return {
        "available": True,
        "label": label,
        "flat": flat,
        "unstable": unstable,
        "adx": round(float(adx), 4),
        "range_pct": round(float(range_pct), 4),
        "atr_pct": round(float(atr_pct), 4),
        "thresholds": {
            "adx_min": cfg.regime_min_adx,
            "range_min_pct": cfg.regime_min_range_pct,
        },
        "blocked": blocked,
        "decider": decider,
        "decision": decision,
        "reason": reason,
        "source": source,
        "candle": candle,
    }


def regime_features(frame: Any, cfg: AntiLossConfig | None = None) -> dict[str, Any]:
    """Trailing ATR%, ADX and candle range% from the last closed row."""
    if frame is None or len(frame) < 30:
        return {"available": False, "reason": "non misurato: servono almeno 30 candele"}
    try:
        indicators = regime_indicators(frame.tail(400))
        last = indicators.iloc[-1]
        adx = float(last["adx"]) if not math.isnan(float(last["adx"])) else None
        range_pct = float(last["range_pct"]) if not math.isnan(float(last["range_pct"])) else None
        atr_pct = float(last["atr_pct"]) if not math.isnan(float(last["atr_pct"])) else None
    except Exception as exc:  # noqa: BLE001 - declared, never fatal
        return {"available": False, "reason": f"non misurato: {exc.__class__.__name__}"}
    candle = str(frame["date"].iloc[-1]) if "date" in frame else None
    decision = regime_decision(
        adx=adx, range_pct=range_pct, atr_pct=atr_pct, cfg=cfg or AntiLossConfig(), candle=candle
    )
    decision["candle"] = candle
    return decision


def current_regime_now(
    cfg: AntiLossConfig | None = None,
    candles_path: str | Path | None = None,
) -> dict[str, Any]:
    """Regime on the last closed cached BTC/USD candle of the default horizon."""
    active_cfg = cfg or AntiLossConfig()
    if candles_path is not None:
        target = Path(candles_path)
    else:
        target = CANDLES_BY_TIMEFRAME.get(
            active_cfg.default_horizon, CANDLES_1M
        )
    if not target.exists():
        return {
            **regime_decision(
                adx=None, range_pct=None, atr_pct=None, cfg=active_cfg,
                source=str(target),
            ),
            "reason": f"non misurato: candele {target.name} assenti nella cache locale",
        }
    try:
        import pandas as pd

        frame = pd.read_feather(target)
        # Drop the still-open minute: keep candles whose minute already closed.
        frame = frame.sort_values("date").reset_index(drop=True)
        if len(frame) > 1:
            closed = frame[frame["date"] < frame["date"].iloc[-1]]
            if len(closed) >= 30:
                frame = closed
    except Exception as exc:  # noqa: BLE001 - declared, never fatal
        return {
            **regime_decision(
                adx=None, range_pct=None, atr_pct=None, cfg=cfg or AntiLossConfig(),
                source=str(target),
            ),
            "reason": f"non misurato: candele illeggibili ({exc.__class__.__name__})",
        }
    result = regime_features(frame, active_cfg)
    result["source"] = str(target)
    result["read_at"] = datetime.now(UTC).isoformat()
    return result


def check_cost(expected_move_pct: float | None, cfg: AntiLossConfig) -> dict[str, Any]:
    costs = total_cost_breakdown(cfg)
    expected: float | None = None
    if expected_move_pct is not None and math.isfinite(float(expected_move_pct)):
        expected = float(expected_move_pct)
    if not cfg.cost_filter_enabled:
        return {
            "ok": True,
            "expected_move_pct": expected,
            "cost_pct": costs["total_cost_pct"],
            "threshold_pct": costs["threshold_pct"],
            "reason": (
                f"regola 3 spenta: costo totale {_fmt(costs['total_cost_pct'])}% "
                f"non filtra (atteso {_fmt(expected)}%)"
            ),
            "costs": costs,
        }
    if expected is None:
        return {
            "ok": False,
            "expected_move_pct": None,
            "cost_pct": costs["total_cost_pct"],
            "threshold_pct": costs["threshold_pct"],
            "reason": "non misurato: movimento atteso assente (regola 3)",
            "costs": costs,
        }
    threshold = costs["threshold_pct"]
    if expected >= threshold:
        return {
            "ok": True,
            "expected_move_pct": expected,
            "cost_pct": costs["total_cost_pct"],
            "threshold_pct": threshold,
            "reason": (
                f"costo ok: movimento atteso {_fmt(expected)}% >= "
                f"{_fmt(costs['multiple'], 0)} x costo totale {_fmt(costs['total_cost_pct'])}% "
                f"= {_fmt(threshold)}%"
            ),
            "costs": costs,
        }
    return {
        "ok": False,
        "expected_move_pct": expected,
        "cost_pct": costs["total_cost_pct"],
        "threshold_pct": threshold,
        "reason": (
            f"non entro: costo troppo alto - movimento atteso {_fmt(expected)}% < "
            f"{_fmt(costs['multiple'], 0)} x costo totale {_fmt(costs['total_cost_pct'])}% "
            f"(commissioni {_fmt(costs['commission_pct'])}% + slippage misurato "
            f"{_fmt(costs['slippage_pct'])}% + spread misurato {_fmt(costs['spread_pct'], 6)}%) "
            f"= {_fmt(threshold)}%"
        ),
        "costs": costs,
    }


def position_plan(
    *,
    equity: float,
    entry: float,
    atr_pct: float | None,
    cfg: AntiLossConfig,
) -> dict[str, Any]:
    """Units from the real stop distance; fixed risk when the cap allows it."""
    equity = float(equity)
    entry = float(entry)
    if equity <= 0 or entry <= 0:
        return {
            "enabled": cfg.volatility_size_enabled,
            "entry": entry,
            "stop_price": entry,
            "stop_pct": 0.0,
            "units": 0.0,
            "units_by_risk": 0.0,
            "stake": 0.0,
            "notional": 0.0,
            "cap_stake": 0.0,
            "capped": False,
            "risk_amount_target": 0.0,
            "actual_risk_usd": 0.0,
            "actual_risk_pct": 0.0,
            "note": "capitale o prezzo non validi: dimensione zero",
        }
    if cfg.volatility_size_enabled:
        raw_stop = cfg.stop_min_pct if atr_pct is None else float(atr_pct) * cfg.stop_atr_mult
        stop_pct = max(cfg.stop_min_pct, min(cfg.stop_max_pct, raw_stop))
        risk_target = equity * cfg.risk_per_trade_pct / 100.0
        stop_price = entry * (1.0 - stop_pct / 100.0)
        distance = entry - stop_price
        units_by_risk = risk_target / distance if distance > 0 else 0.0
        desired_stake = units_by_risk * entry
        cap_stake = equity * cfg.max_position_pct / 100.0
        stake = min(desired_stake, cap_stake)
        units = stake / entry
        actual_risk = units * distance
        capped = desired_stake > cap_stake + 1e-9
        note = (
            f"regola 2 attiva: stop reale {_fmt(stop_pct, 2)}% "
            f"({'2 x ATR' if atr_pct is not None else 'minimo'}), "
            f"{_fmt(units_by_risk, 6)} unita dal rischio {_fmt(cfg.risk_per_trade_pct, 2)}%; "
            f"stake {_fmt(stake, 2)} USD"
            + (
                f" (tetto {_fmt(cfg.max_position_pct, 0)}% = {_fmt(cap_stake, 2)} USD; "
                f"rischio effettivo {_fmt(actual_risk / equity * 100.0, 3)}%)"
                if capped
                else f" (rischio effettivo {_fmt(actual_risk / equity * 100.0, 3)}%)"
            )
        )
    else:
        stop_pct = cfg.stop_min_pct
        stop_price = entry * (1.0 - stop_pct / 100.0)
        cap_stake = equity * cfg.max_position_pct / 100.0
        stake = cap_stake
        units_by_risk = stake / entry
        units = units_by_risk
        actual_risk = stake * stop_pct / 100.0
        capped = False
        note = (
            f"regola 2 spenta: stake fisso {_fmt(cfg.max_position_pct, 0)}% = "
            f"{_fmt(stake, 2)} USD, {_fmt(units, 6)} unita, stop {_fmt(stop_pct, 2)}%"
        )
    actual_risk_pct = actual_risk / equity * 100.0
    return {
        "enabled": cfg.volatility_size_enabled,
        "entry": entry,
        "stop_price": stop_price,
        "stop_pct": stop_pct,
        "units": units,
        "units_by_risk": units_by_risk,
        "stake": stake,
        "notional": units * entry,
        "cap_stake": cap_stake,
        "capped": capped,
        "risk_amount_target": equity * cfg.risk_per_trade_pct / 100.0,
        "actual_risk_usd": actual_risk,
        "actual_risk_pct": actual_risk_pct,
        "note": note,
    }


def evaluate_entry(
    *,
    equity: float,
    entry: float,
    atr_pct: float | None,
    adx: float | None,
    range_pct: float | None,
    now: datetime | str,
    state: AntiLossState,
    cfg: AntiLossConfig,
    expected_move_pct: float | None = None,
    source: str = "",
) -> dict[str, Any]:
    """Run all six-rule checks for one candidate entry.

    Every rule is evaluated, so the dashboard can show all failures; the
    first failing rule in order is the one written as ``blocked_by``.
    The function mutates ``state`` in memory; the caller decides when to save.
    """
    stamp = parse_ts(now)
    observe_equity(state, equity, stamp, cfg)
    checks: list[dict[str, Any]] = []

    if cfg.portfolio_stop_enabled and state.portfolio_stop_active:
        checks.append({
            "rule": "portfolio_stop",
            "label": RULE_LABELS["portfolio_stop"],
            "ok": False,
            "reason": state.portfolio_stop_reason,
        })
    else:
        drawdown = (
            (state.peak_equity - float(equity)) / state.peak_equity * 100.0
            if state.peak_equity > 0
            else 0.0
        )
        reason = (
            f"stop di portafoglio spento: calo {_fmt(drawdown, 2)}% non blocca"
            if not cfg.portfolio_stop_enabled
            else f"calo {_fmt(drawdown, 2)}% < {_fmt(cfg.portfolio_stop_pct, 2)}% dal massimo"
        )
        checks.append({
            "rule": "portfolio_stop",
            "label": RULE_LABELS["portfolio_stop"],
            "ok": True,
            "reason": reason,
        })

    if cfg.loss_streak_enabled and state.streak_stop_active:
        checks.append({
            "rule": "loss_streak",
            "label": RULE_LABELS["loss_streak"],
            "ok": False,
            "reason": state.streak_stop_reason,
        })
    else:
        reason = (
            f"blocco perdite spento: {state.consecutive_losses} perdite di fila"
            if not cfg.loss_streak_enabled
            else (
                f"{state.consecutive_losses} perdite di fila < limite "
                f"{cfg.loss_streak_limit}"
            )
        )
        checks.append({
            "rule": "loss_streak",
            "label": RULE_LABELS["loss_streak"],
            "ok": True,
            "reason": reason,
        })

    expected = expected_move_pct if expected_move_pct is not None else atr_pct
    cost = check_cost(expected, cfg)
    checks.append({
        "rule": "cost_filter",
        "label": RULE_LABELS["cost_filter"],
        "ok": bool(cost["ok"]),
        "reason": cost["reason"],
    })

    regime = regime_decision(
        adx=adx, range_pct=range_pct, atr_pct=atr_pct, cfg=cfg, source=source
    )
    if not cfg.regime_filter_enabled:
        regime_ok = True
        regime_reason = (
            "regola 4 spenta: nessun filtro di regime"
            if regime.get("available")
            else "regola 4 spenta: dati regime non misurati, non blocca"
        )
    else:
        regime_ok = bool(regime.get("available")) and not bool(regime.get("blocked"))
        regime_reason = regime["reason"] if regime_ok else (
            regime["decision"] if not regime.get("available") else regime["reason"]
        )
    checks.append({
        "rule": "regime_filter",
        "label": RULE_LABELS["regime_filter"],
        "ok": regime_ok,
        "reason": regime_reason,
    })

    plan = position_plan(equity=equity, entry=entry, atr_pct=atr_pct, cfg=cfg)
    sizing_ok = bool(plan["units"] > 0 and plan["stake"] > 0)
    checks.append({
        "rule": "volatility_size",
        "label": RULE_LABELS["volatility_size"],
        "ok": sizing_ok,
        "reason": plan["note"],
        "plan": plan,
    })

    blocked_check = next((item for item in checks if not item["ok"]), None)
    allowed = blocked_check is None
    result: dict[str, Any] = {
        "allowed": allowed,
        "blocked_by": None if allowed else blocked_check["rule"],
        "rule_label": None if allowed else blocked_check["label"],
        "reason": "ingresso permesso: tutte le regole sono passate" if allowed else blocked_check["reason"],
        "checks": checks,
        "cost": cost,
        "regime": regime,
        "sizing": plan,
        "expected_move_pct": expected,
        "equity": float(equity),
        "entry": float(entry),
        "ts": stamp.isoformat(),
    }
    state.last_decision = {
        "ts": stamp.isoformat(),
        "allowed": allowed,
        "blocked_by": result["blocked_by"],
        "rule_label": result["rule_label"],
        "reason": result["reason"],
        "entry": float(entry),
        "expected_move_pct": expected,
        "cost_pct": cost["cost_pct"],
        "threshold_pct": cost["threshold_pct"],
        "atr_pct": atr_pct,
        "adx": adx,
        "range_pct": range_pct,
        "regime_label": regime.get("label"),
        "sizing_note": plan["note"],
        "all_checks": [
            {"rule": item["rule"], "ok": item["ok"], "reason": item["reason"]}
            for item in checks
        ],
    }
    if not allowed and blocked_check is not None:
        key = str(blocked_check["rule"])
        state.blocked_counts[key] = int(state.blocked_counts.get(key, 0)) + 1
    state.updated_at = stamp.isoformat()
    return result


def _candidate_features(candidate: dict[str, Any]) -> dict[str, Any]:
    return {
        "return_pct": float(candidate.get("return_pct") or 0.0),
        "atr_pct": candidate.get("atr_pct"),
        "adx": candidate.get("adx"),
        "range_pct": candidate.get("range_pct"),
        "entry": float(candidate.get("entry") or 1.0),
    }


def survival_simulation(
    candidates: list[dict[str, Any]],
    cfg: AntiLossConfig | None = None,
    *,
    n_accounts: int | None = None,
    seed: int = 20261215,
) -> dict[str, Any]:
    """10,000 accounts on the real candidates with the same rules.

    Every account draws ``len(candidates)`` opportunities with replacement
    from the real recorded candidates (bootstrap), evaluates the same six
    rules on each drawn opportunity, and applies the measured return only
    when every rule allows the entry. If there are no real candidates the
    answer is declared "non misurato"; nothing is estimated.
    """
    cfg = cfg or AntiLossConfig()
    cfg.validate()
    if not candidates:
        return {
            "measured": False,
            "status": "non misurato",
            "reason": "non misurato: nessun candidato reale disponibile",
        }
    if not cfg.survival_sim_enabled:
        return {
            "measured": True,
            "enabled": False,
            "status": "simulazione spenta",
            "reason": "regola 6 spenta dalla dashboard: nessuna simulazione eseguita",
            "accounts": 0,
        }
    accounts = int(n_accounts or cfg.survival_accounts)
    groups = [_candidate_features(item) for item in candidates]
    cost_cache = [check_cost(item["atr_pct"], cfg) for item in groups]
    regime_cache = [
        regime_decision(
            adx=item["adx"],
            range_pct=item["range_pct"],
            atr_pct=item["atr_pct"],
            cfg=cfg,
        )
        for item in groups
    ]
    # Static market checks are fixed per candidate; state rules depend on the
    # drawn path. This keeps 10,000 x 42 evaluations fast and deterministic.
    rng = random.Random(seed)
    start_balance = float(cfg.survival_start_balance)
    limit_equity = start_balance * (1.0 - cfg.survival_limit_pct / 100.0)
    finals: list[float] = []
    worst_streak = 0
    below_limit = 0
    executed_total = 0
    blocked_evaluations = 0
    blocked_by_rule: dict[str, int] = {}
    horizon = len(groups)
    for _account in range(accounts):
        equity = start_balance
        peak = start_balance
        state = AntiLossState(peak_equity=start_balance, last_equity=start_balance)
        streak = 0
        account_worst_streak = 0
        base_time = datetime(2026, 12, 10, tzinfo=UTC)
        min_equity = equity
        for step in range(horizon):
            idx = rng.randrange(len(groups))
            group = groups[idx]
            now = base_time + timedelta(hours=step)
            blocked_rule: str | None = None
            if cfg.portfolio_stop_enabled and state.portfolio_stop_active:
                blocked_rule = "portfolio_stop"
            elif cfg.loss_streak_enabled and state.streak_stop_active:
                blocked_rule = "loss_streak"
            elif not cost_cache[idx]["ok"]:
                blocked_rule = "cost_filter"
            elif not regime_cache[idx].get("available") or regime_cache[idx].get("blocked"):
                blocked_rule = "regime_filter"
            if blocked_rule is None:
                plan = position_plan(
                    equity=equity, entry=group["entry"], atr_pct=group["atr_pct"], cfg=cfg
                )
                if plan["units"] <= 0:
                    blocked_rule = "volatility_size"
            if blocked_rule is not None:
                blocked_evaluations += 1
                blocked_by_rule[blocked_rule] = int(blocked_by_rule.get(blocked_rule, 0)) + 1
                # The stateful rules still mature with the simulated clock.
                refresh_stops(state, cfg, now)
                observe_equity(state, equity, now, cfg)
                if state.portfolio_stop_active:
                    state.last_equity = equity
                continue
            plan = position_plan(
                equity=equity, entry=group["entry"], atr_pct=group["atr_pct"], cfg=cfg
            )
            stop_floor = -plan["stop_pct"]
            trade_return = max(group["return_pct"], stop_floor)
            pnl = plan["stake"] * trade_return / 100.0
            equity += pnl
            executed_total += 1
            peak = max(peak, equity)
            min_equity = min(min_equity, equity)
            state.last_equity = equity
            state.peak_equity = peak
            if pnl > 0:
                streak = 0
                state.consecutive_losses = 0
            else:
                streak += 1
                account_worst_streak = max(account_worst_streak, streak)
                record_trade_result(state, pnl, now, cfg)
            observe_equity(state, equity, now, cfg)
            refresh_stops(state, cfg, now)
        finals.append(equity)
        if min_equity <= limit_equity:
            below_limit += 1
        worst_streak = max(worst_streak, account_worst_streak)
    finals.sort()
    median = finals[len(finals) // 2] if len(finals) % 2 else (
        finals[len(finals) // 2 - 1] + finals[len(finals) // 2]
    ) / 2.0
    return {
        "measured": True,
        "enabled": True,
        "status": "misurato",
        "accounts": accounts,
        "start_balance": round(start_balance, 2),
        "limit_pct": cfg.survival_limit_pct,
        "limit_equity": round(limit_equity, 2),
        "probability_below_limit_pct": round(below_limit / accounts * 100.0, 4),
        "worst_losing_streak": int(worst_streak),
        "worst_final_equity": round(finals[0], 2),
        "median_final_equity": round(median, 2),
        "best_final_equity": round(finals[-1], 2),
        "executed_trades_total": int(executed_total),
        "blocked_evaluations": int(blocked_evaluations),
        "evaluations_total": int(accounts * horizon),
        "blocked_by_rule": blocked_by_rule,
        "horizon": horizon,
        "seed": seed,
        "note": (
            "bootstrap sui candidati reali registrati; ogni conto parte da "
            f"{_fmt(start_balance, 2)} USD, limita il calo al "
            f"{_fmt(cfg.survival_limit_pct, 2)}% e applica le stesse regole; "
            "orologio simulato di 1 ora per passo"
        ),
    }


def status_payload(
    cfg: AntiLossConfig,
    state: AntiLossState,
    *,
    now: datetime | str | None = None,
) -> dict[str, Any]:
    """Dashboard-ready state of the six rules with current values and switches."""
    stamp = parse_ts(now or datetime.now(UTC))
    refresh_stops(state, cfg, stamp)
    costs = total_cost_breakdown(cfg)
    values = {
        "portfolio_stop": (
            f"calo {_fmt(cfg.portfolio_stop_pct, 2)}% dal massimo; ripresa dopo "
            f"{_fmt(cfg.portfolio_stop_window_hours, 1)} h o comando risk-resume"
        ),
        "volatility_size": (
            f"rischio {_fmt(cfg.risk_per_trade_pct, 2)}% per operazione; "
            f"stop = max({_fmt(cfg.stop_min_pct, 2)}%, {_fmt(cfg.stop_atr_mult, 1)} x ATR%) "
            f"fino a {_fmt(cfg.stop_max_pct, 2)}%; tetto posizione "
            f"{_fmt(cfg.max_position_pct, 0)}%"
        ),
        "cost_filter": (
            f"atteso >= {_fmt(cfg.cost_multiple, 0)} x costo {_fmt(costs['total_cost_pct'])}% "
            f"= {_fmt(costs['threshold_pct'])}% (commissioni {_fmt(costs['commission_pct'])}% + "
            f"slippage {_fmt(costs['slippage_pct'])}% + spread {_fmt(costs['spread_pct'], 6)}%)"
        ),
        "regime_filter": (
            f"blocca se ADX < {_fmt(cfg.regime_min_adx, 2)} o range < "
            f"{_fmt(cfg.regime_min_range_pct, 4)}%"
        ),
        "loss_streak": (
            f"blocca dopo {cfg.loss_streak_limit} perdite di fila per "
            f"{_fmt(cfg.loss_streak_window_hours, 1)} h o fino a risk-resume"
        ),
        "survival_sim": (
            f"{cfg.survival_accounts} conti da {_fmt(cfg.survival_start_balance, 2)} USD; "
            f"limite calo {_fmt(cfg.survival_limit_pct, 2)}%"
        ),
    }
    whys = {
        "portfolio_stop": "ferma il conto prima di una perdita lunga; riparte solo in modo esplicito o dopo la finestra",
        "volatility_size": "rischio fisso in dollari: su mercato agitato lo stop e' piu' largo e le unita' sono meno",
        "cost_filter": "il costo di andata e ritorno mangia i movimenti piccoli: senza margine di 3 volte non si entra",
        "regime_filter": "in un mercato piatto il prezzo non paga ne' il costo ne' lo stop",
        "loss_streak": "dopo N perdite di fila il mercato o il segnale non stanno funzionando: si ferma e si rivede",
        "survival_sim": "misura su dati reali quanto e' fragile il conto, senza stimare rendimenti futuri",
    }
    rules = [
        {
            "name": rule,
            "label": RULE_LABELS[rule],
            "on": cfg.rule_enabled(rule),
            "value": values[rule],
            "why": whys[rule],
        }
        for rule in RULES
    ]
    exit_values = {
        "exit_trailing": (
            f"stop mobile = {_fmt(cfg.trailing_atr_mult, 1)} x ATR%; "
            "si alza solo, mai si abbassa"
        ),
        "exit_partial": (
            f"chiude {_fmt(cfg.partial_tp_pct, 0)}% della posizione a "
            f"{_fmt(cfg.partial_tp_r, 1)}R (guadagno pari a "
            f"{_fmt(cfg.partial_tp_r, 1)} volte il rischio)"
        ),
        "exit_time": (
            f"chiude la posizione rimasta al close dopo {cfg.max_hold_bars} candele"
        ),
        "exit_breakeven": (
            f"porta lo stop a pari (prezzo di ingresso) dopo un guadagno di "
            f"{_fmt(cfg.breakeven_at_r, 1)}R"
        ),
    }
    exit_whys = {
        "exit_trailing": "blocca il guadagno quando il prezzo torna indietro seguendo la volatilita' ATR",
        "exit_partial": "mette in cassaforte una parte del guadagno senza chiudere tutta la posizione",
        "exit_time": "una posizione che non si muove consuma tempo e rischio: dopo N candele si chiude",
        "exit_breakeven": "dopo aver guadagnato quanto il rischio, la perdita massima torna zero al netto dello stop a pari",
    }
    exits = [
        {
            "name": rule,
            "label": EXIT_RULE_LABELS[rule],
            "on": cfg.rule_enabled(rule),
            "value": exit_values[rule],
            "why": exit_whys[rule],
        }
        for rule in EXIT_RULES
    ]
    drawdown = (
        (state.peak_equity - state.last_equity) / state.peak_equity * 100.0
        if state.peak_equity > 0
        else 0.0
    )
    return {
        "available": True,
        "rules": rules,
        "exits": exits,
        "exit_config_reason": cfg.exit_config_reason,
        "costs": costs,
        "state": {
            "peak_equity": round(state.peak_equity, 2),
            "last_equity": round(state.last_equity, 2),
            "drawdown_pct": round(drawdown, 4),
            "portfolio_stop_active": bool(state.portfolio_stop_active),
            "portfolio_stop_reason": state.portfolio_stop_reason,
            "portfolio_stop_until": state.portfolio_stop_until,
            "consecutive_losses": int(state.consecutive_losses),
            "streak_stop_active": bool(state.streak_stop_active),
            "streak_stop_reason": state.streak_stop_reason,
            "streak_stop_until": state.streak_stop_until,
            "blocked_counts": dict(state.blocked_counts or {}),
            "last_decision": state.last_decision or {},
            "updated_at": state.updated_at or None,
            "load_error": state.load_error or None,
        },
        "resume_command": "nottra-quant risk-resume",
        "default_horizon": cfg.default_horizon,
        "default_horizon_reason": cfg.default_horizon_reason,
        "fee_source_url": FEE_SOURCE_URL,
        "fee_help_url": FEE_HELP_URL,
        "read_at": stamp.isoformat(),
    }
