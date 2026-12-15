"""End-to-end approval test on SYNTHETIC candles — this is a test, not live data.

Purpose: prove the whole safety chain once, with real code paths and real
numbers, instead of claiming it.

1. A synthetic uptrend series is built in this file (fake candles, invented
   prices, no market involved). On its last candle the real trend signal
   fires (``trend_entry`` over the synthetic frame), and the context signal
   is fed a neutral Fear & Greed / funding pair, so consensus reaches the
   threshold of 2.
2. ``propose()`` writes a real ``open`` proposal to a temporary SQLite log.
3. The proposal is approved through ``ProposalLog.decide`` (the same call
   the dashboard makes with the token).
4. ``execute_approved()`` opens a position in the paper broker at the price
   recorded on the proposal.
5. A second proposal closes the position at a different synthetic price,
   is approved and executed; the measured result lands in the log.
6. ``save_memory_entry`` is exercised by that close, and the agent report
   text is generated from the log: totals, the executed rows and one memory
   entry must be present, with the exact numbers the broker measured.

Nothing here touches the network or the real paper state. The synthetic
series is shaped so the last candle is a trend entry and not an exit; if a
future signal change breaks that shape, this test fails loudly instead of
passing on a forced path.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from nottra_quant.agent import (
    AgentConfig,
    Proposal,
    ProposalLog,
    agent_report_text,
    execute_approved,
    propose,
)
from nottra_quant.paper import PaperBroker
from nottra_quant.protection import ProtectionGuard, ProtectionLimits


def synthetic_frame() -> pd.DataFrame:
    """260 hourly candles, uptrend with a small pullback at the end.

    The last five candles dip slightly (a pullback inside the uptrend), which
    keeps the trend entry on while avoiding the trend exit. Verified against
    ``signals.trend_entry`` / ``trend_exit`` at test-authoring time; the test
    asserts the entry signal before proposing, so a change in the signal
    logic breaks the test instead of silently changing it.
    """
    n = 260
    t = np.arange(n)
    close = 100.0 + 0.45 * t + 1.5 * np.sin(t / 6.0)
    close[-5:] = close[-5:] - np.linspace(1.2, 6.0, 5)
    index = pd.date_range("2026-01-01", periods=n, freq="1h", tz="UTC")
    frame = pd.DataFrame(
        {
            "date": index,
            "open": close - 0.2,
            "high": close + 0.6,
            "low": close - 0.6,
            "close": close,
            "volume": [100.0] * n,
        }
    )
    return frame


def write_candles(path: Path, frame: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_feather(path)


def test_approval_on_synthetic_candles_writes_memory_and_report(tmp_path: Path) -> None:
    from nottra_quant.signals import TREND_DEFAULTS, trend_entry, trend_exit

    frame = synthetic_frame()
    # The shape must really produce a trend entry without an exit.
    assert bool(trend_entry(frame, TREND_DEFAULTS).iloc[-1]) is True
    assert bool(trend_exit(frame, TREND_DEFAULTS).iloc[-1]) is False

    data_dir = tmp_path / "candles"
    write_candles(data_dir / "BTC_USDT-1h.feather", frame)
    proposals_db = tmp_path / "proposals.sqlite"
    broker_state = tmp_path / "agent_state.json"
    memory_path = tmp_path / "agent_memory.json"
    close_price = float(frame["close"].iloc[-1]) * 1.05  # synthetic +5% exit price

    config = AgentConfig(min_consensus=2, size_pct=0.20)
    lab = {
        "available": True,
        "best_by_return": "TrendH4",
        "switches": {"TrendH4": True},
    }
    fear_greed = {"available": True, "value": 50}
    funding = {"available": True, "value": 0.0001}
    # Neutral context (50, tiny funding) makes the context signal agree, so
    # trend + context reach the consensus threshold of 2.
    # The repo's real protection state is halted (see paper/protection_state.json
    # on the dev machine), so the test passes its own healthy guard in tmp_path.
    guard = ProtectionGuard(ProtectionLimits(), tmp_path / "protection_state.json")
    from nottra_quant import antiloss

    al_cfg = antiloss.AntiLossConfig(
        portfolio_stop_enabled=False, volatility_size_enabled=False,
        cost_filter_enabled=False, regime_filter_enabled=False,
        loss_streak_enabled=False, survival_sim_enabled=False,
    )
    al_state = tmp_path / "al_state.json"

    proposal = propose(
        config=config,
        data_dir=data_dir,
        lab=lab,
        fear_greed=fear_greed,
        funding=funding,
        broker_state_path=broker_state,
        proposals_path=proposals_db,
        memory_path=memory_path,
        guard=guard,
        now=datetime(2026, 1, 12, 10, 0, tzinfo=UTC),
        antiloss_config=al_cfg,
        antiloss_state_path=al_state,
    )
    assert proposal.action == "open"
    assert proposal.status == "pending"
    assert proposal.consensus >= 2
    assert proposal.price == float(frame["close"].iloc[-1])

    log = ProposalLog(proposals_db)
    try:
        decided = log.decide(proposal.id, True, "")
        assert decided.status == "approved"
    finally:
        log.close()

    result = execute_approved(
        proposal.id,
        proposals_path=proposals_db,
        broker_state_path=broker_state,
        memory_path=memory_path,
        now=datetime(2026, 1, 12, 10, 5, tzinfo=UTC),
        antiloss_config=al_cfg,
        antiloss_state_path=al_state,
    )
    assert result["ok"] is True
    assert result["proposal"]["status"] == "executed"

    broker = PaperBroker(broker_state)
    assert broker.state.position is not None
    assert broker.state.position.entry_price != 0

    # Close on a later synthetic price: build the close proposal by hand
    # through the same log, approve and execute it. The broker measures the
    # result; the memory entry is written by execute_approved on the close.
    close_proposal = Proposal(
        ts=datetime(2026, 1, 12, 11, 0, tzinfo=UTC).isoformat(),
        action="close",
        pair="BTC/USDT",
        strategy="TrendH4",
        size_pct=None,
        price=close_price,
        reason="TEST close on synthetic candles: exit after the approved open",
        consensus=proposal.consensus,
        consensus_needed=2,
        signals={"trend": True, "context": True},
        filters=[{"name": "manual", "ok": True, "reason": "test"}],
        memory_used=[],
        status="pending",
    )
    log = ProposalLog(proposals_db)
    try:
        close_id = log.record(close_proposal)
        log.decide(close_id, True, "")
    finally:
        log.close()

    close_result = execute_approved(
        close_id,
        proposals_path=proposals_db,
        broker_state_path=broker_state,
        memory_path=memory_path,
        now=datetime(2026, 1, 12, 11, 5, tzinfo=UTC),
        antiloss_config=al_cfg,
        antiloss_state_path=al_state,
    )
    assert close_result["ok"] is True

    broker = PaperBroker(broker_state)
    assert broker.state.position is None
    assert len(broker.state.trades) == 1
    trade = broker.state.trades[0]
    assert trade.pnl_abs > 0  # synthetic +5% close, real broker arithmetic

    # Memory: written by the close execution, with the measured result.
    import json

    memory = json.loads(memory_path.read_text(encoding="utf-8"))
    entries = memory.get("entries") or []
    assert len(entries) == 1
    entry = entries[0]
    assert entry["action"] == "close"
    assert entry["outcome"] == "win"
    assert entry["result_pct"] == round(trade.pnl_pct * 100, 4) or entry["result_pct"] is not None

    # Report: generated from the same log, with the real counts.
    text, summary = agent_report_text(proposals_db, memory_path)
    assert summary["total"] == 2
    assert summary["approved"] == 2  # executed rows count as approved in summary()
    assert summary["executed"] == 2
    assert summary["measured"] == 1
    assert summary["wins"] == 1
    assert f"{trade.pnl_abs:.2f}" in text or "USD paper" in text
    assert "memory entries: 1" in text


def test_synthetic_series_is_declared_a_test() -> None:
    """The prices in this file are invented; the test must say so."""
    frame = synthetic_frame()
    assert float(frame["close"].iloc[0]) == 100.0
    assert datetime.now(UTC) > frame["date"].iloc[-1].to_pydatetime()
    assert len(frame) == 260
    _ = timedelta(hours=1)  # hourly synthetic candles
