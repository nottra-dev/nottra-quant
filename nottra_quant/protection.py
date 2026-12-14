"""Capital protection: hard limits that refuse entries.

Limits, all in ``configs/protection.json`` and overridable with
``NOTTRA_PROT_<NAME>`` environment variables:

- ``max_daily_loss_pct``: below this return for the UTC day, no new entry until
  the next UTC day;
- ``max_drawdown_pct``: kill switch. Below this drawdown from the peak equity
  the system stops completely and stays stopped until an explicit resume;
- ``max_data_age_minutes`` and ``max_gap_minutes``: no decision on a stale
  candle or across a hole in the data;
- ``max_open_positions`` and ``max_stake_pct``: position limits, checked before
  every entry;
- ``unstable_stake_factor``: smaller stake when the regime is unstable;
- ``max_single_asset_pct`` / ``max_total_exposure_pct`` / ``max_leverage``:
  concentration brakes (Block 12, B11);
- ``breaker_reduce_pct`` / ``breaker_stop_pct`` / ``breaker_hysteresis_pct``:
  the three-level circuit breaker (Block 12, B13), thresholds declared in
  ``reports/block12-preregistration.md`` before any measurement;
- ``kill_switch_cooldown_hours``: the kill switch cannot be resumed for this
  many hours after it fires, and never resumes by itself (B10 hysteresis).

The limits never open a trade and never promise a return. They only refuse.
Every refusal is written to the decision log with its reason, so a reviewer can
see who stopped what and when.
"""

from __future__ import annotations

import contextlib
import json
import os
from dataclasses import asdict, dataclass, field, fields
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from .decisions import DecisionLog
from .files import atomic_write_json
from .metrics import parse_ts

CONFIG_PATH = Path("configs/protection.json")
STATE_PATH = Path("paper/protection_state.json")
ENV_PREFIX = "NOTTRA_PROT_"
PAPER_CONFIG = Path("configs/paper.json")


def _paper_wallet(state_path: Path | None) -> float:
    """Paper start wallet from configs/paper.json, default no-kill-switch context.

    Kept local to the guard: the reset must not depend on the dashboard. If
    the file is missing or unreadable the wallet is 1000 (the configured
    paper start) and the log row says so implicitly via the reset reason.
    """
    if PAPER_CONFIG.exists():
        try:
            payload = json.loads(PAPER_CONFIG.read_text(encoding="utf-8"))
            wallet = float(payload.get("dry_run_wallet") or 0.0)
            if wallet > 0:
                return wallet
        except (OSError, ValueError, TypeError):
            pass
    return 1000.0


@dataclass(frozen=True)
class ProtectionLimits:
    max_daily_loss_pct: float = 0.02
    max_drawdown_pct: float = 0.15
    max_data_age_minutes: float = 90.0
    max_gap_minutes: float = 90.0
    max_open_positions: int = 1
    max_stake_pct: float = 0.20
    unstable_stake_factor: float = 0.5
    # Block 12 concentration brakes (B11). Declared before measuring.
    max_single_asset_pct: float = 0.40
    max_total_exposure_pct: float = 1.0
    max_leverage: float = 1.0
    # Block 12 circuit breaker (B13): reduce at 5%, stop entries at 10%,
    # close everything at the 15% kill switch; 2pp hysteresis to de-escalate.
    breaker_reduce_pct: float = 0.05
    breaker_stop_pct: float = 0.10
    breaker_hysteresis_pct: float = 0.02
    kill_switch_cooldown_hours: float = 24.0
    # Block 38: re-entry wait and minimum hold time, declared in the config.
    cooldown_minutes: float = 60.0
    min_hold_minutes: float = 15.0
    min_edge_pct: float = 0.0

    def validate(self) -> None:
        if not 0 < self.max_daily_loss_pct < 1:
            raise ValueError("max_daily_loss_pct must be in (0, 1)")
        if not 0 < self.max_drawdown_pct < 1:
            raise ValueError("max_drawdown_pct must be in (0, 1)")
        if self.max_data_age_minutes <= 0:
            raise ValueError("max_data_age_minutes must be positive")
        if self.max_gap_minutes <= 0:
            raise ValueError("max_gap_minutes must be positive")
        if self.max_open_positions < 1:
            raise ValueError("max_open_positions must be >= 1")
        if not 0 < self.max_stake_pct <= 1:
            raise ValueError("max_stake_pct must be in (0, 1]")
        if not 0 <= self.unstable_stake_factor <= 1:
            raise ValueError("unstable_stake_factor must be in [0, 1]")
        if not 0 < self.max_single_asset_pct <= 1:
            raise ValueError("max_single_asset_pct must be in (0, 1]")
        if not 0 < self.max_total_exposure_pct <= 10:
            raise ValueError("max_total_exposure_pct must be in (0, 10]")
        if not 0 < self.max_leverage <= 10:
            raise ValueError("max_leverage must be in (0, 10]")
        # A config that only lowers the drawdown limit keeps the breaker
        # inside it: reduce/stop scale down with the kill switch.
        if not 0 < self.breaker_reduce_pct < self.breaker_stop_pct <= self.max_drawdown_pct:
            raise ValueError("breaker thresholds must satisfy reduce < stop <= drawdown")
        if not 0 <= self.breaker_hysteresis_pct < self.breaker_reduce_pct:
            raise ValueError("breaker_hysteresis_pct must be in [0, breaker_reduce_pct)")
        if self.kill_switch_cooldown_hours < 0:
            raise ValueError("kill_switch_cooldown_hours must be >= 0")

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def cooldown_ok(last_exit: datetime | None, now: datetime, cooldown_minutes: float) -> bool:
    """True when the same-symbol wait after an exit has passed."""
    if last_exit is None or cooldown_minutes <= 0:
        return True
    gap = (parse_ts(now) - parse_ts(last_exit)).total_seconds() / 60.0
    return gap >= cooldown_minutes


def min_hold_elapsed(entry_at: datetime, now: datetime, min_hold_minutes: float) -> bool:
    """True when a position was held at least the declared minimum time."""
    if min_hold_minutes <= 0:
        return True
    return (parse_ts(now) - parse_ts(entry_at)).total_seconds() / 60.0 >= min_hold_minutes


def load_limits(path: str | Path = CONFIG_PATH) -> ProtectionLimits:
    """Read the JSON file, then let NOTTRA_PROT_* variables override single keys."""
    names = {field.name: field.type for field in fields(ProtectionLimits)}
    values: dict[str, Any] = {}
    config = Path(path)
    if config.exists():
        payload = json.loads(config.read_text(encoding="utf-8"))
        unknown = set(payload) - set(names)
        if unknown:
            raise ValueError(f"unknown protection keys in {config}: {sorted(unknown)}")
        values.update(payload)
    for name, kind in names.items():
        raw = os.environ.get(ENV_PREFIX + name.upper())
        if raw not in (None, ""):
            values[name] = int(raw) if kind is int else float(raw)
    limits = ProtectionLimits(**values)
    limits.validate()
    return limits


@dataclass
class ProtectionState:
    peak_equity: float = 0.0
    last_equity: float = 0.0
    day: str = ""
    day_start_equity: float = 0.0
    day_halted: bool = False
    day_halt_reason: str = ""
    halted: bool = False
    halt_limit: str = ""
    halt_reason: str = ""
    halt_ts: str = ""
    resumed_ts: str = ""
    # Block 12: circuit-breaker level actually in force (0, 1, 2, 3) and the
    # protections the operator switched off from the dashboard (B13/A5).
    breaker_level: int = 0
    disabled_limits: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Block:
    limit: str
    reason: str


def data_health(
    dataframe: pd.DataFrame | None,
    now: datetime,
    limits: ProtectionLimits,
) -> tuple[bool, str]:
    """False when the last candle is too old, or when two candles are too far apart."""
    if dataframe is None or len(dataframe) == 0:
        return False, "no candles to decide on"
    dates = pd.to_datetime(dataframe["date"], utc=True)
    last = dates.iloc[-1].to_pydatetime()
    age = (parse_ts(now) - last).total_seconds() / 60.0
    if age > limits.max_data_age_minutes:
        return False, (
            f"last candle is {age:.0f} minutes old, limit {limits.max_data_age_minutes:.0f}"
        )
    steps = dates.diff().dt.total_seconds().div(60.0)
    worst = steps.max()
    if pd.notna(worst) and worst > limits.max_gap_minutes:
        where = dates.loc[steps.idxmax()].isoformat()
        return False, f"gap of {worst:.0f} minutes before {where}, limit {limits.max_gap_minutes:.0f}"
    return True, "data is fresh"


def regime_stake_factor(unstable: bool, limits: ProtectionLimits) -> float:
    """1.0 in a calm market, the configured factor in an unstable one."""
    return limits.unstable_stake_factor if unstable else 1.0


def apply_regime_stake(stake: float, unstable: bool, limits: ProtectionLimits) -> tuple[float, str]:
    factor = regime_stake_factor(unstable, limits)
    if unstable and factor == 0.0:
        return 0.0, "unstable regime: no entry"
    if unstable:
        return stake * factor, f"unstable regime: stake x{factor:g}"
    return stake, ""


class ProtectionGuard:
    """Stateful gate. Reads and writes a small JSON file when given a path."""

    def __init__(
        self,
        limits: ProtectionLimits | None = None,
        state_path: str | Path | None = None,
        log: DecisionLog | None = None,
    ) -> None:
        self.limits = limits or load_limits()
        self.limits.validate()
        self.state_path = Path(state_path) if state_path is not None else None
        self.log = log
        self.state = ProtectionState()
        if self.state_path is not None and self.state_path.exists():
            payload = json.loads(self.state_path.read_text(encoding="utf-8"))
            known = {field.name for field in fields(ProtectionState)}
            self.state = ProtectionState(**{k: v for k, v in payload.items() if k in known})

    def save(self) -> None:
        if self.state_path is None:
            return
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_json(self.state_path, self.state.as_dict())

    def observe(self, equity: float, now: datetime) -> None:
        """Update the day start, the peak equity and the last equity seen."""
        stamp = parse_ts(now)
        day = stamp.date().isoformat()
        if day != self.state.day or self.state.day_start_equity <= 0:
            self.state.day = day
            self.state.day_start_equity = float(equity)
            # A new UTC day lifts the daily stop. Nothing else does.
            self.state.day_halted = False
            self.state.day_halt_reason = ""
        if equity > self.state.peak_equity:
            self.state.peak_equity = float(equity)
        self.state.last_equity = float(equity)
        self._update_breaker()
        self.save()
        self._flush_breaker_alert()

    # -- Block 12: breaker, switches, concentration --------------------------
    def is_enabled(self, limit_name: str) -> bool:
        """False when the operator switched this protection off (A5)."""
        return limit_name not in (self.state.disabled_limits or [])

    def set_limit_enabled(self, limit_name: str, on: bool) -> None:
        disabled = list(self.state.disabled_limits or [])
        if on and limit_name in disabled:
            disabled.remove(limit_name)
        if not on and limit_name not in disabled:
            disabled.append(limit_name)
        self.state.disabled_limits = disabled
        self.save()

    def _update_breaker(self) -> None:
        """Escalate at once, de-escalate only past the hysteresis band (B13)."""
        dd = self.drawdown_pct(self.state.last_equity)
        lim = self.limits
        level = 0
        if dd >= lim.breaker_reduce_pct:
            level = 1
        if dd >= lim.breaker_stop_pct:
            level = 2
        if dd >= lim.max_drawdown_pct:
            level = 3
        current = int(self.state.breaker_level or 0)
        if level > current:
            self.state.breaker_level = level
            self._pending_breaker_alert = (current, level, dd)  # noqa: SLF001
            return
        if level < current:
            # Stay at the higher level until the drawdown is hysteresis
            # below that level's threshold: no flip-flopping at the edge.
            thresholds = {1: lim.breaker_reduce_pct, 2: lim.breaker_stop_pct,
                          3: lim.max_drawdown_pct}
            while current > level and current > 0 and (
                dd < thresholds[current] - lim.breaker_hysteresis_pct
            ):
                current -= 1
            if current != int(self.state.breaker_level or 0):
                self._pending_breaker_alert = (int(self.state.breaker_level or 0), current, dd)  # noqa: SLF001
            self.state.breaker_level = current

    def _flush_breaker_alert(self) -> None:
        info = getattr(self, "_pending_breaker_alert", None)
        if not info:
            return
        self._pending_breaker_alert = None
        old, new, dd = info
        if old == new:
            return
        labels = {0: "normale", 1: "riduci (stake dimezzato)",
                  2: "ferma le nuove entrate", 3: "chiudi tutto (kill switch)"}
        reason = (f"breaker dal livello {old} ({labels.get(old, '?')}) al livello {new} "
                  f"({labels.get(new, '?')}); drawdown {dd:.2%}")
        with contextlib.suppress(Exception):
            from .notify import notify_quiet as _notify
            _notify("breaker", f"Breaker livello {old} -> {new}", price=None,
                    reason=reason, now=datetime.now(UTC))
        if self.log is not None:
            with contextlib.suppress(Exception):
                self.log.record_protection(ts=datetime.now(UTC).isoformat(), pair="paper",
                                           limit="breaker_change", reason=reason)

    def breaker_level(self, equity: float) -> int:
        self.state.last_equity = float(equity)
        self._update_breaker()
        self._flush_breaker_alert()
        return int(self.state.breaker_level or 0)

    def concentration_block(
        self, *, equity: float, asset_exposure: float = 0.0,
        new_stake: float = 0.0, total_exposure: float = 0.0,
        new_leverage: float = 1.0,
    ) -> Block | None:
        """Concentration brakes (B11): single asset, total exposure, leverage."""
        lim = self.limits
        if equity <= 0:
            return None
        checks = (
            ("single_asset", self.is_enabled("single_asset"),
             (asset_exposure + new_stake) / equity, lim.max_single_asset_pct,
             "single-asset exposure {:.2%} > tetto {:.2%}"),
            ("total_exposure", self.is_enabled("total_exposure"),
             (total_exposure + new_stake) / equity, lim.max_total_exposure_pct,
             "total exposure {:.2%} > tetto {:.2%}"),
            ("leverage", self.is_enabled("leverage"),
             new_leverage, lim.max_leverage, "leva {:.2f}x > tetto {:.2f}x"),
        )
        for name, enabled, value, cap, template in checks:
            if enabled and value > cap:
                return Block(name, template.format(value, cap))
        return None

    def daily_loss_pct(self, equity: float) -> float:
        if self.state.day_start_equity <= 0:
            return 0.0
        return max(0.0, 1.0 - equity / self.state.day_start_equity)

    def drawdown_pct(self, equity: float) -> float:
        if self.state.peak_equity <= 0:
            return 0.0
        return max(0.0, 1.0 - equity / self.state.peak_equity)

    def halt(self, limit: str, reason: str, now: datetime) -> None:
        self.state.halted = True
        self.state.halt_limit = limit
        self.state.halt_reason = reason
        self.state.halt_ts = parse_ts(now).isoformat()
        self.save()
        with contextlib.suppress(Exception):
            from .notify import notify_quiet as _notify
            _nlabels = {"kill_switch": "Kill switch scattato: tutto fermo"}
            _notify("protection", _nlabels.get(limit, f"Protezione scattata: {limit}"),
                    price=None, reason=reason, now=parse_ts(now))

    def resume(self, now: datetime | None = None, note: str = "") -> str:
        """Clear the kill switch and rebase the peak on the current equity.

        Without the rebase the same loss would trip the switch again on the next
        candle, and the operator could never restart the paper run.

        Block 12 hysteresis (B10): the resume is refused during the cooldown
        declared in ``kill_switch_cooldown_hours`` after the halt, so the
        switch never reactivates itself a minute later. Only an explicit
        operator resume after the cooldown clears it.
        """
        stamp = parse_ts(now or datetime.now().astimezone())
        if not self.state.halted:
            return "not halted"
        halted_at = parse_ts(self.state.halt_ts) if self.state.halt_ts else None
        if halted_at is not None and self.limits.kill_switch_cooldown_hours > 0:
            waited_h = (stamp - halted_at).total_seconds() / 3600.0
            if waited_h < self.limits.kill_switch_cooldown_hours:
                return (
                    f"kill switch in raffreddamento: attesa {waited_h:.1f}h, "
                    f"minimo {self.limits.kill_switch_cooldown_hours:.0f}h "
                    f"(ripresa manuale dopo {self.state.halt_ts})"
                )
        self.state.halted = False
        self.state.resumed_ts = stamp.isoformat()
        self.state.peak_equity = self.state.last_equity
        self.state.breaker_level = 0
        self.state.halt_reason = f"resumed {stamp.isoformat()} {note}".strip()
        self.state.day = ""
        self.state.day_start_equity = 0.0
        self.state.day_halted = False
        self.state.day_halt_reason = ""
        self.save()
        return self.state.halt_reason

    def paper_reset(
        self,
        now: datetime | None = None,
        pair: str = "BTC/USDT",
        note: str = "explicit paper-reset from the operator",
    ) -> dict[str, Any]:
        """Zero the paper protection state, traced in the decision log.

        This is the Block 6 clean start: the previous state was halted by a
        drawdown measured from a peak of 10000 while the paper wallet is
        1000, so the guard could never pass again. The reset keeps the old
        numbers in the log row, then writes a fresh state with peak and
        last equity at the configured paper wallet, no halt, no day halt.
        The archive of the previous file (if any) is the caller's job
        (session.reset_protection_state).
        """
        stamp = parse_ts(now or datetime.now().astimezone())
        before = self.state.as_dict()
        wallet = _paper_wallet(self.state_path)
        self.state = ProtectionState(
            peak_equity=wallet,
            last_equity=wallet,
            day="",
            day_start_equity=0.0,
            day_halted=False,
            day_halt_reason="",
            halted=False,
            halt_limit="",
            halt_reason="",
            halt_ts="",
            resumed_ts=stamp.isoformat(),
        )
        self.save()
        if self.log is not None:
            self.log.record_protection(
                ts=stamp.isoformat(),
                pair=pair,
                limit="paper_reset",
                reason=(
                    f"paper-reset: halted={before.get('halted')} "
                    f"peak={before.get('peak_equity')} last={before.get('last_equity')} "
                    f"halt={before.get('halt_reason')!r} -> fresh state at wallet {wallet}; {note}"
                ),
            )
        return {"before": before, "after": self.state.as_dict(), "reset_ts": stamp.isoformat(), "wallet": wallet}

    def gate(
        self,
        equity: float,
        now: datetime,
        open_positions: int = 0,
        data_ok: bool = True,
        data_reason: str = "",
        paused: bool = False,
    ) -> Block | None:
        """The full check, in order. Returns the first reason that blocks."""
        self.observe(equity, now)
        if self.state.halted:
            return Block("kill_switch", self.state.halt_reason or "kill switch is on")
        if paused:
            return Block("paused", "the paper session is paused")
        if not data_ok and self.is_enabled("data"):
            return Block("data", data_reason)
        drawdown = self.drawdown_pct(equity)
        if drawdown >= self.limits.max_drawdown_pct and self.is_enabled("kill_switch"):
            reason = (
                f"drawdown {drawdown:.2%} from the peak of {self.state.peak_equity:.2f} "
                f">= {self.limits.max_drawdown_pct:.2%}: system halted"
            )
            self.halt("kill_switch", reason, now)
            return Block("kill_switch", reason)
        # Circuit breaker level 2 (B13): stop new entries. Level 1 only
        # halves the stake (see allowed_stake); level 3 is the halt above.
        if self.state.breaker_level >= 2 and self.is_enabled("breaker_stop"):
            return Block(
                "breaker_stop",
                f"circuit breaker livello 2: drawdown {drawdown:.2%} >= "
                f"{self.limits.breaker_stop_pct:.2%}: niente nuove entrate",
            )
        if self.state.day_halted and self.is_enabled("daily_loss"):
            return Block("daily_loss", self.state.day_halt_reason)
        daily = self.daily_loss_pct(equity)
        if daily >= self.limits.max_daily_loss_pct and self.is_enabled("daily_loss"):
            reason = (
                f"perdita giornaliera {daily:.2%} >= "
                f"{self.limits.max_daily_loss_pct:.2%}: agente fermato fino "
                f"al prossimo giorno UTC (scritto nel registro)"
            )
            self.state.day_halted = True
            self.state.day_halt_reason = reason
            self.save()
            if self.log is not None:
                self.log.record_protection(ts=now, pair="paper", limit="daily_loss", reason=reason)
            with contextlib.suppress(Exception):
                from .notify import notify_quiet as _notify
                _notify("protection", "Protezione scattata: perdita giornaliera", price=None, reason=reason, now=parse_ts(now))
            return Block("daily_loss", reason)
        if open_positions >= self.limits.max_open_positions:
            return Block(
                "max_positions",
                f"{open_positions} positions open, limit {self.limits.max_open_positions}",
            )
        return None

    def allowed_stake(self, equity: float, stake: float) -> tuple[float, str]:
        cap = max(0.0, equity * self.limits.max_stake_pct)
        # Breaker level 1 (B13): halve the stake while it is in force.
        if int(self.state.breaker_level or 0) >= 1 and self.is_enabled("breaker_reduce"):
            cap *= 0.5
        if stake > cap:
            return cap, (
                f"stake {stake:.2f} above the {cap:.2f} cap "
                f"({self.limits.max_stake_pct:.0%} of {equity:.2f})"
            )
        return stake, ""

    def record_block(self, block: Block, pair: str, ts: datetime, price: float | None = None) -> None:
        if self.log is None:
            return
        self.log.record_protection(ts=ts, pair=pair, limit=block.limit, reason=block.reason)

    def status(self) -> dict[str, Any]:
        return {
            "limits": self.limits.as_dict(),
            "state": self.state.as_dict(),
            "breaker_level": int(self.state.breaker_level or 0),
            "breaker_thresholds_pct": {
                "riduci": round(self.limits.breaker_reduce_pct * 100.0, 2),
                "ferma_entrate": round(self.limits.breaker_stop_pct * 100.0, 2),
                "chiudi_tutto": round(self.limits.max_drawdown_pct * 100.0, 2),
                "isteresi_pct": round(self.limits.breaker_hysteresis_pct * 100.0, 2),
            },
            "disabled_limits": list(self.state.disabled_limits or []),
            "cooldown_hours": self.limits.kill_switch_cooldown_hours,
            "daily_loss_pct": round(self.daily_loss_pct(self.state.last_equity) * 100.0, 4),
            "drawdown_pct": round(self.drawdown_pct(self.state.last_equity) * 100.0, 4),
            "state_path": str(self.state_path) if self.state_path else None,
        }
