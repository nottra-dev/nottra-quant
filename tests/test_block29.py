"""Block 29: portfolio of the 9 admitted strategies + safety thresholds.

All numbers are read from reports/block29.json (written by a real run
on this PC) or computed on tiny synthetic frames. Nothing here calls a
real exchange. Paper trading only.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from nottra_quant.portfolio_engine import (
    ADMITTED_IDS,
    MAX_LEVERAGE,
    STRATEGY_WEIGHT_CAP,
    admitted_ids,
    regime_factor,
    safety_thresholds,
)
from nottra_quant.protection import (
    ProtectionGuard,
    ProtectionLimits,
    data_health,
)

ROOT = Path(__file__).resolve().parents[1]
REP = json.loads((ROOT / "reports" / "block29.json").read_text(encoding="utf-8"))


def test_admitted_ids_are_the_nine_lab_winners() -> None:
    assert admitted_ids() == list(ADMITTED_IDS)
    assert len(ADMITTED_IDS) == 9
    assert STRATEGY_WEIGHT_CAP == 0.25
    assert MAX_LEVERAGE == 1.0


def test_report_numbers_beat_both_references() -> None:
    base = REP["variants"]["base"]
    rp = REP["references"]["risk_parity_current"]
    sp = REP["references"]["sp500_buy_hold"]
    assert base["sharpe"] > rp["sharpe"]
    assert base["sharpe"] > sp["sharpe"]
    assert base["max_drawdown_pct"] > rp["max_drawdown_pct"]  # less negative
    assert REP["declared"]["adopted"] is True
    assert REP["declared"]["adopted_variant"] == "base"


def test_full_stack_does_not_beat_base() -> None:
    assert REP["variants"]["full"]["sharpe"] < REP["variants"]["base"]["sharpe"]
    assert REP["declared"]["full_sharpe"] == REP["variants"]["full"]["sharpe"]


def test_scenarios_present() -> None:
    sc = REP["scenarios"]
    assert sc["drop_pct"] == -20.0
    for name in ("base", "with_regime", "full"):
        assert "shock_minus20_month_pct" in sc["variants"][name]
    assert sc["worst_real_month_base"]["month_ending"] is not None


def test_regime_factor_never_increases_exposure() -> None:
    calm = {"trend_up": True, "realized_vol": 0.10, "mean_correlation": 0.30}
    wild = {"trend_up": True, "realized_vol": 0.45, "mean_correlation": 0.85}
    assert regime_factor(calm) == 1.0
    assert regime_factor(wild) == 0.25


def test_safety_thresholds_declared_and_active() -> None:
    th = safety_thresholds()
    names = {t["name"] for t in th}
    assert len(th) == 5
    assert "perdita massima giornaliera" in names
    assert "tetto per asset" in names


def test_daily_loss_trips_block() -> None:
    limits = ProtectionLimits(max_daily_loss_pct=0.02, max_drawdown_pct=0.50,
                              breaker_reduce_pct=0.10, breaker_stop_pct=0.20)
    guard = ProtectionGuard(limits=limits)
    now = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    guard.observe(1000.0, now)
    block = guard.gate(970.0, now)  # -3.0% in the day
    assert block is not None and block.limit == "daily_loss"


def test_total_loss_trips_kill_switch() -> None:
    limits = ProtectionLimits(max_daily_loss_pct=0.50, max_drawdown_pct=0.15,
                              breaker_reduce_pct=0.05, breaker_stop_pct=0.10)
    guard = ProtectionGuard(limits=limits)
    now = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    guard.observe(1000.0, now)
    block = guard.gate(820.0, now)  # -18% from peak
    assert block is not None and block.limit == "kill_switch"
    assert guard.state.halted is True


def test_per_asset_cap_trips_block() -> None:
    limits = ProtectionLimits(max_single_asset_pct=0.40)
    guard = ProtectionGuard(limits=limits)
    block = guard.concentration_block(equity=1000.0, asset_exposure=450.0)
    assert block is not None and block.limit == "single_asset"


def test_stale_data_blocks() -> None:
    limits = ProtectionLimits(max_data_age_minutes=90.0)
    df = pd.DataFrame({"date": [pd.Timestamp("2026-01-01", tz="UTC")]})
    ok, _reason = data_health(df, datetime(2026, 1, 2, tzinfo=UTC), limits)
    assert ok is False
    guard = ProtectionGuard(limits=limits)
    block = guard.gate(1000.0, datetime(2026, 1, 1, 12, tzinfo=UTC),
                       data_ok=False, data_reason="stale")
    assert block is not None and block.limit == "data"
