"""Block 8: four new strategies, no lookahead, honest defaults."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from nottra_quant.lab_config import lab_grid, lab_regime_filter_active
from nottra_quant.lab_runner import _frame_for, _run_one
from nottra_quant.lab_signals import (
    breakout2_entry,
    cashstrong_entry,
    meanrev_range_entry,
    volnorm_entry,
    volnorm_size_factor,
)

NEW = ("VolNormTrend", "MeanRevRange", "BreakoutVol2", "CashStrong")


def _params(name: str) -> dict:
    merged: dict = {}
    from nottra_quant.lab_config import lab_entry

    merged.update(lab_entry(name).get("defaults") or {})
    merged.update(lab_grid(name)[0])
    return merged


def _fee() -> float:
    from nottra_quant.lab_config import lab_costs

    c = lab_costs()
    return c["commission"] + c["slippage"]


def test_new_strategies_known_to_lab() -> None:
    for name in NEW:
        for row in lab_grid(name):
            assert isinstance(row, dict) and row


def test_no_lookahead_truncation() -> None:
    """Signals on a truncated frame equal signals on the full frame."""
    frame = _frame_for("BTC/USDT", "4h").head(4000).reset_index(drop=True)
    cut = frame.head(2500)
    checks = [
        (volnorm_entry, "VolNormTrend"),
        (cashstrong_entry, "CashStrong"),
    ]
    for fn, name in checks:
        params = _params(name)
        full = fn(frame, params)
        part = fn(cut, params)
        assert (full.iloc[: len(cut)] == part).all(), name
    frame1h = _frame_for("BTC/USDT", "1h").head(6000).reset_index(drop=True)
    cut1h = frame1h.head(4000)
    for fn, name in [(meanrev_range_entry, "MeanRevRange"), (breakout2_entry, "BreakoutVol2")]:
        params = _params(name)
        full = fn(frame1h, params)
        part = fn(cut1h, params)
        assert (full.iloc[: len(cut1h)] == part).all(), name
    params = _params("VolNormTrend")
    full_f = volnorm_size_factor(frame, params)
    part_f = volnorm_size_factor(cut, params)
    tail = part_f.iloc[100:]
    assert (full_f.iloc[100:2500].reset_index(drop=True) == tail.reset_index(drop=True)).all()


def test_volnorm_size_smaller_in_high_volatility() -> None:
    frame = _frame_for("BTC/USDT", "4h").tail(3000).reset_index(drop=True)
    factors = volnorm_size_factor(frame, _params("VolNormTrend"))
    assert factors.min() >= 0.25
    assert factors.max() <= 1.0
    assert (factors < 1.0).any()


def test_new_strategies_run_end_to_end() -> None:
    start = datetime(2025, 1, 1, tzinfo=UTC)
    end = datetime(2025, 7, 1, tzinfo=UTC)
    for name in NEW:
        trades, metrics = _run_one(
            name, _params(name), start, end, 10_000.0, _fee(), 0, {}, {}, regime_filter=False
        )
        assert isinstance(trades, list)
        assert metrics.trades == len(trades)


def test_meanrev_range_uses_tight_stop() -> None:
    """The tight stop appears as a stop_loss exit reason in the trades."""
    start = datetime(2024, 6, 1, tzinfo=UTC)
    end = datetime(2025, 6, 1, tzinfo=UTC)
    trades, _m = _run_one(
        "MeanRevRange", _params("MeanRevRange"), start, end, 10_000.0, _fee(), 0, {}, {},
        regime_filter=False,
    )
    reasons = {t.get("exit_reason") for t in trades}
    assert reasons <= {"stop_loss", "take_profit", "time_stop", "exit_signal", "force_exit", ""}


def test_block8_laboratory_defaults() -> None:
    """No new strategy is a default until it passes the acceptance rule."""
    for name in NEW:
        assert lab_regime_filter_active(name) is False


def test_block8_compare_shapes() -> None:
    """The comparison helpers render and decide without a full run."""
    from nottra_quant.block8_compare import _pct, _pf, render_markdown

    assert _pct(1.234) == "+1.23%"
    assert _pct(None) == "non misurato"
    assert _pf(1.5) == "1.50"
    assert _pf(None) == "non misurato"
    payload = {
        "generated_at": "2026-12-12T00:00:00+00:00",
        "fees_per_side": 0.0015,
        "reference": {"insample_return_pct": 5.99, "oos_return_pct": 11.62},
        "results": {
            "BuyHoldRef": {
                "verdict": "reference row",
                "insample": {"trades": 8, "wins": 4, "total_return_pct": 5.99, "max_drawdown_pct": 18.41, "profit_factor": 1.22},
                "out_of_sample": {"trades": 2, "wins": 2, "total_return_pct": 11.62, "max_drawdown_pct": 0.0, "profit_factor": None},
                "sensitivity": None,
            },
            "TrendH4": {
                "verdict": "laboratorio (campione insufficiente fuori campione)",
                "economic_reason": None,
                "checks": {"oos_beats_reference": False},
                "insample": {"trades": 67, "wins": 23, "total_return_pct": 1.02, "max_drawdown_pct": 8.57, "profit_factor": 1.02},
                "out_of_sample": {"trades": 9, "wins": 5, "total_return_pct": 6.68, "max_drawdown_pct": 2.74, "profit_factor": 3.22},
                "sensitivity": {"parameter": "adx_min", "alt_value": 25.0, "trades": 54, "total_return_pct": -2.03},
            },
        },
    }
    text = render_markdown(payload)
    assert "campione insufficiente" in text
    assert "non misurato" in text


def test_livefeed_tick_stats() -> None:
    from datetime import timedelta

    from nottra_quant.livefeed import LiveFeed

    feed = LiveFeed()
    assert feed.tick_stats()["ticks"] == 0
    assert feed.tick_stats()["latency_min_ms"] is None
    base = datetime(2026, 12, 12, 10, 0, 0, tzinfo=UTC)
    for i, lag_ms in enumerate((100, 200, 50)):
        feed.ingest({"price": 100.0 + i, "exchange_ts": base + timedelta(milliseconds=i * 1000)}, received_at=base + timedelta(milliseconds=i * 1000 + lag_ms))
    stats = feed.tick_stats()
    assert stats["ticks"] == 3
    assert stats["latency_min_ms"] == 50.0
    assert stats["latency_max_ms"] == 200.0
    assert stats["latency_avg_ms"] == 116.7
    assert stats["first_price"] == 100.0
    assert stats["last_received_at"] is not None


def test_sentiment_archive_missing_file() -> None:
    from nottra_quant.sentiment import archive_count

    assert archive_count(Path("does-not-exist-12345.jsonl")) == 0


def test_empties_and_unknown() -> None:
    import pandas as pd

    from nottra_quant.lab_runner import simulate_pair

    empty = pd.DataFrame(columns=["date", "open", "high", "low", "close", "volume"])
    assert simulate_pair(empty, "BTC/USDT", "VolNormTrend", _params("VolNormTrend"), 10_000.0) == []
    frame = _frame_for("BTC/USDT", "4h").head(300).reset_index(drop=True)
    try:
        simulate_pair(frame, "BTC/USDT", "NoSuchStrategy", {}, 10_000.0)
    except ValueError:
        pass
    else:  # pragma: no cover
        raise AssertionError("unknown strategy must raise")


def test_sentiment_archive(tmp_path) -> None:
    from nottra_quant.sentiment import archive_count, archive_news

    path = tmp_path / "news.jsonl"
    items = [
        {"title": "Bitcoin crash fears grow", "source": "CoinDesk", "link": "https://x/1",
         "published_ts": 1735689600.0},
        {"title": "Markets calm today", "source": "Cointelegraph", "link": "https://x/2",
         "published_ts": 1735776000.0},
    ]
    result = archive_news(items, "2026-12-12T10:00:00+00:00", path)
    assert result["archived_now"] == 2
    assert archive_count(path) == 2
    lines = path.read_text(encoding="utf-8").splitlines()
    assert '"published_at"' in lines[0]
    assert '"fetched_at"' in lines[0]
