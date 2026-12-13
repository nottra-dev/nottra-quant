"""Block 29 engine units: synthetic frames only, no real run needed."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from nottra_quant.portfolio_engine import (
    _scale,
    admitted_ids,
    load_portfolio,
    make_ensemble_fn,
    regime_factor,
    regime_state,
    render_markdown,
    stress_scenarios,
)


def _frame(n_days: int = 400) -> pd.DataFrame:
    idx = pd.date_range("2024-01-01", periods=n_days, freq="D", tz="UTC")
    rng = np.random.default_rng(7)
    up = np.cumprod(1.0 + rng.normal(0.0005, 0.01, n_days))
    down = np.cumprod(1.0 + rng.normal(-0.0005, 0.02, n_days))
    flat = np.full(n_days, 100.0)
    return pd.DataFrame({"SP500": 5000 * up, "BTC": 60000 * down,
                         "GLD": flat, "TLT": 90 * down}, index=idx)


def test_regime_state_and_factor() -> None:
    prices = _frame()
    day = prices.index[-1]
    st = regime_state(prices, ("SP500", "BTC", "GLD"), day)
    assert st["spot"] is not None and st["ma200"] is not None
    assert st["realized_vol"] is None or st["realized_vol"] >= 0
    assert regime_factor({"trend_up": False, "realized_vol": 0.5,
                          "mean_correlation": 0.9}) == 0.1875


def test_scale_clamps() -> None:
    assert _scale({"A": 0.5}, 0.0) == {}
    assert _scale({"A": 0.5}, 2.0) == {"A": 1.0}


def test_ensemble_weights_valid() -> None:
    prices = _frame(500)
    fn = make_ensemble_fn(("sp500_buy_hold", "inv_vol"), assets=tuple(prices.columns))
    for day in prices.index[::120]:
        w = fn(prices, day, tuple(prices.columns))
        assert all(v >= 0 for v in w.values())
        assert sum(w.values()) <= 1.0 + 1e-9


def test_stress_scenarios_shape() -> None:
    prices = _frame(500)
    fn = make_ensemble_fn(("sp500_buy_hold",), assets=tuple(prices.columns))
    sc = stress_scenarios(prices, {"base": fn}, tuple(prices.columns))
    assert sc["drop_pct"] == -20.0
    assert "shock_minus20_month_pct" in sc["variants"]["base"]


def test_load_portfolio_and_render() -> None:
    rep = load_portfolio()
    assert rep["available"] is True
    md = render_markdown(rep)
    assert "Block 29" in md
    assert json.dumps(rep["variants"])  # serializable


def test_admitted_fallback(tmp_path) -> None:
    assert admitted_ids(tmp_path / "missing.json")
