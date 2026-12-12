"""Block 10: risk-first variants, no lookahead, honest laboratory status."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from nottra_quant.lab_config import load_lab_config
from nottra_quant.multiasset import common_window, load_prices
from nottra_quant.multiasset_risk import (
    RISK_JSON,
    RISK_MD,
    _asset_vol,
    _target_weights,
    bootstrap_ci,
    stats_from_monthly,
)


def test_no_lookahead_truncation_weights() -> None:
    """Weights at a day must not change when future rows are cut off."""
    prices = load_prices().head(1500)
    universe = ("BTC", "ETH", "GOLD", "SP500")
    day = prices.index[len(prices.index) // 2]
    for mode, target in (("base", None), ("risk_parity", None), ("abs_mom", None), ("base", 0.15)):
        full = _target_weights(prices, day, 200, universe, mode, target)
        cut = prices.loc[:day]
        again = _target_weights(cut, day, 200, universe, mode, target)
        assert full == again, mode
        if full:
            assert sum(full.values()) <= 1.0 + 1e-9  # capital weights, target can only cut


def test_vol_target_never_raises_exposure() -> None:
    prices = load_prices()
    start, _end = common_window(prices, 200)
    universe = ("BTC", "ETH", "GOLD", "SP500")
    base = _target_weights(prices, start, 200, universe, "base", None)
    cut = _target_weights(prices, start, 200, universe, "base", 0.15)
    assert sum(cut.values()) <= sum(base.values()) + 1e-12
    for name in cut:
        assert cut[name] <= base.get(name, 0.0) + 1e-12


def test_risk_parity_weights_sum_to_one_when_held() -> None:
    prices = load_prices()
    day = prices.index[-1]
    weights = _target_weights(prices, day, 200, ("BTC", "ETH", "GOLD", "SP500"), "risk_parity", None)
    if weights:
        assert abs(sum(weights.values()) - 1.0) < 1e-9


def test_asset_vol_uses_only_past() -> None:
    prices = load_prices()
    day = prices.index[800]
    full = _asset_vol(prices, "BTC", day)
    cut = _asset_vol(prices.loc[:day], "BTC", day)
    assert full == cut


def test_stats_and_bootstrap_shape() -> None:
    monthly = [0.02, -0.01, 0.03, 0.0, 0.01] * 6
    out = stats_from_monthly(monthly, 50.0, pd.Timestamp("2020-01-31"), pd.Timestamp("2022-12-31"))
    assert out["sharpe"] is not None
    assert out["calmar"] is not None
    ci = bootstrap_ci(monthly, n=100, seed=1)
    assert ci["sharpe_lo"] is not None and ci["sharpe_hi"] is not None
    assert ci["sharpe_lo"] <= ci["sharpe_hi"]
    small = bootstrap_ci([0.01, 0.02], n=100, seed=1)
    assert small["sharpe_lo"] is None


def test_block10_report_and_lab_status() -> None:
    assert Path(RISK_JSON).exists()
    assert Path(RISK_MD).exists()
    text = Path(RISK_MD).read_text(encoding="utf-8")
    assert "## One table" in text
    assert "## Walk-forward" in text
    assert "## Two halves separately" in text
    config = load_lab_config()
    block = config.get("multiasset_risk") or {}
    assert block.get("status") == "laboratory"
    assert block.get("passes_block10_rule") is False
    payload = json.loads(Path(RISK_JSON).read_text(encoding="utf-8"))
    btc = payload["btc_buy_hold"]
    assert btc["sharpe"] is not None and btc["calmar"] is not None
    for name, data in payload["full"].items():
        dec = payload["decisions"][name]
        assert dec["passes_block10_rule"] is False, name
        assert data["bootstrap"]["sharpe_lo"] is not None


def test_multiasset_risk_cmd_prints(capsys) -> None:
    import argparse

    from nottra_quant.cli import multiasset_risk_cmd

    multiasset_risk_cmd(argparse.Namespace())
    out = capsys.readouterr().out
    assert "btc_buy_hold" in out
    assert "risk_parity" in out
