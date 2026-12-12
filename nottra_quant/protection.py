"""Capital protection: hard limits that refuse entries.

Five limits, all in ``configs/protection.json`` and overridable with
``NOTTRA_PROT_<NAME>`` environment variables:

- ``max_daily_loss_pct``: below this return for the UTC day, no new entry until
  the next UTC day;
- ``max_drawdown_pct``: kill switch. Below this drawdown from the peak equity
  the system stops completely and stays stopped until an explicit resume;
- ``max_data_age_minutes`` and ``max_gap_minutes``: no decision on a stale
  candle or across a hole in the data;
- ``max_open_positions`` and ``max_stake_pct``: position limits, checked before
  every entry;
- ``unstable_stake_factor``: smaller stake when the regime is unstable.

The limits never open a trade and never promise a return. They only refuse.
Every refusal is written to the decision log with its reason, so a reviewer can
see who stopped what and when.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from datetime import datetime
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

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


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
        self.save()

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

    def resume(self, now: datetime | None = None, note: str = "") -> str:
        """Clear the kill switch and rebase the peak on the current equity.

        Without the rebase the same loss would trip the switch again on the next
        candle, and the operator could never restart the paper run.
        """
        stamp = parse_ts(now or datetime.now().astimezone())
        if not self.state.halted:
            return "not halted"
        self.state.halted = False
        self.state.resumed_ts = stamp.isoformat()
        self.state.peak_equity = self.state.last_equity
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
        if not data_ok:
            return Block("data", data_reason)
        drawdown = self.drawdown_pct(equity)
        if drawdown >= self.limits.max_drawdown_pct:
            reason = (
                f"drawdown {drawdown:.2%} from the peak of {self.state.peak_equity:.2f} "
                f">= {self.limits.max_drawdown_pct:.2%}: system halted"
            )
            self.halt("kill_switch", reason, now)
            return Block("kill_switch", reason)
        if self.state.day_halted:
            return Block("daily_loss", self.state.day_halt_reason)
        daily = self.daily_loss_pct(equity)
        if daily >= self.limits.max_daily_loss_pct:
            reason = (
                f"daily loss {daily:.2%} >= {self.limits.max_daily_loss_pct:.2%}: "
                "no entry until the next UTC day"
            )
            self.state.day_halted = True
            self.state.day_halt_reason = reason
            self.save()
            return Block("daily_loss", reason)
        if open_positions >= self.limits.max_open_positions:
            return Block(
                "max_positions",
                f"{open_positions} positions open, limit {self.limits.max_open_positions}",
            )
        return None

    def allowed_stake(self, equity: float, stake: float) -> tuple[float, str]:
        cap = max(0.0, equity * self.limits.max_stake_pct)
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
            "daily_loss_pct": round(self.daily_loss_pct(self.state.last_equity) * 100.0, 4),
            "drawdown_pct": round(self.drawdown_pct(self.state.last_equity) * 100.0, 4),
            "state_path": str(self.state_path) if self.state_path else None,
        }
