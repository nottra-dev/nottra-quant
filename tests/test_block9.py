"""Block 9: multi-asset trend, no lookahead, honest laboratory status."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from nottra_quant.lab_config import load_lab_config
from nottra_quant.multiasset import (
    MULTI_JSON,
    MULTI_MD,
    _rebalance_dates,
    _weights_at,
    btc_buy_hold,
    common_window,
    load_prices,
    run_variant,
    split_halves,
    stats_from_curve,
)
from nottra_quant.universe_data import MANIFEST_PATH, load_universe, stooq_daily_close


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self):
        return self._payload


class _FakeSession:
    def __init__(self, payload):
        self._payload = payload

    def get(self, url, timeout=None, headers=None):
        return _FakeResponse(self._payload)


def test_yahoo_parse_with_fake_session() -> None:
    payload = {"chart": {"result": [{"timestamp": [1704067200, 1704153600],
               "indicators": {"quote": [{"close": [10.0, 11.0]}]}}]}}
    frame = stooq_daily_close("GC=F", session=_FakeSession(payload))
    assert len(frame) == 2
    assert float(frame["close"].iloc[-1]) == 11.0


def test_load_universe_returns_saved_assets() -> None:
    universe = load_universe()
    assert "BTC" in universe
    assert "GOLD" in universe
    assert list(universe["BTC"].columns)[:2] == ["date", "close"]


def test_universe_saved_with_sources() -> None:
    assert MANIFEST_PATH.exists()
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    assert manifest["downloaded_at"]
    ok = [name for name, info in manifest["assets"].items() if info.get("ok")]
    assert len(ok) >= 8
    for name in ("BTC", "ETH", "SOL", "XRP", "GOLD", "SILVER", "OIL", "SP500"):
        assert manifest["assets"][name]["ok"] is True, name
        assert manifest["assets"][name]["source"]


def test_no_lookahead_truncation() -> None:
    """Weights at a day must not change when future rows are cut off."""
    prices = load_prices().head(1500)
    months = _rebalance_dates(prices.index, "monthly")
    day = months[len(months) // 2]
    full = _weights_at(prices, day, 200, ("BTC", "ETH", "GOLD", "SP500"))
    cut = prices.loc[:day]
    cut_months = _rebalance_dates(cut.index, "monthly")
    assert cut_months[-1] == day
    again = _weights_at(cut, day, 200, ("BTC", "ETH", "GOLD", "SP500"))
    assert full == again
    # Weights are equal among held assets and sum to 1 when non-empty.
    if full:
        assert abs(sum(full.values()) - 1.0) < 1e-9
        vals = list(full.values())
        assert max(vals) - min(vals) < 1e-12


def test_common_window_and_halves() -> None:
    prices = load_prices()
    start, end = common_window(prices, 200)
    assert start < end
    half1, half2 = split_halves(start, end)
    assert half1[0] == start and half1[1] == half2[0] and half2[1] == end


def test_variants_run_and_btc_reference() -> None:
    prices = load_prices()
    start, end = common_window(prices, 200)
    multi = run_variant(prices, ("BTC", "ETH", "GOLD", "SP500"), True, start, end,
                        ma_days=200, rebalance="monthly", cost_per_side=0.0015)
    assert multi["total_return_pct"] is not None
    assert multi["rebalances"] >= 12
    btc = btc_buy_hold(prices, start, end, 0.0015)
    assert btc["total_return_pct"] is not None
    assert btc["changes"] == 2


def test_stats_shape_on_empty() -> None:
    out = stats_from_curve(pd.DataFrame(columns=["date", "equity"]))
    assert out["total_return_pct"] is None
    assert out["points"] == 0


def test_multiasset_cmd_prints(capsys, monkeypatch) -> None:
    import argparse

    from nottra_quant.cli import multiasset_cmd

    stub = {"full": {
        "multi_trend_all": {"total_return_pct": 1.0, "max_drawdown_pct": 0.5, "sharpe": 1.0, "changes": 2},
        "equal_weight_all": {"total_return_pct": 1.0, "max_drawdown_pct": 0.5, "sharpe": 1.0, "changes": 2},
        "multi_trend_crypto": {"total_return_pct": 1.0, "max_drawdown_pct": 0.5, "sharpe": 1.0, "changes": 2},
        "btc_buy_hold": {"total_return_pct": 2.0, "max_drawdown_pct": 0.5, "sharpe": 1.0, "changes": 2},
    }, "window": {"start": "s", "end": "e"}}
    monkeypatch.setattr("nottra_quant.multiasset.write_multiasset", lambda: stub)
    multiasset_cmd(argparse.Namespace())
    out = capsys.readouterr().out
    assert "multi_trend_all" in out
    assert "btc_buy_hold" in out


def test_weights_history_and_quarterly_run() -> None:
    from nottra_quant.multiasset import run_portfolio

    prices = load_prices()
    start, end = common_window(prices, 100)
    result = run_portfolio(prices, ("BTC", "GOLD"), ma_days=100, rebalance="quarterly",
                           cost_per_side=0.0015, trend=True, start=start, end=end)
    assert result["rebalances"] >= 4
    assert result["equity"]



def test_block9_report_exists_and_multi_stays_in_lab() -> None:
    assert Path(MULTI_JSON).exists()
    assert Path(MULTI_MD).exists()
    text = Path(MULTI_MD).read_text(encoding="utf-8")
    assert "## Two halves separately" in text
    assert "## Robustness" in text
    config = load_lab_config()
    block = config.get("multiasset") or {}
    assert block.get("status") == "laboratory"
    assert block.get("passes_acceptance_rule") is False
    payload = json.loads(Path(MULTI_JSON).read_text(encoding="utf-8"))
    multi = payload["full"]["multi_trend_all"]["total_return_pct"]
    btc = payload["full"]["btc_buy_hold"]["total_return_pct"]
    assert multi < btc  # measured: multi-asset trend does not beat BTC buy & hold
