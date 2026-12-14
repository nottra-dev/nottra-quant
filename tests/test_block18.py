"""Block 18: declared extended universe, same protections, honest measure."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import pytest

from nottra_quant.agent import decision_score
from nottra_quant.block18_measure import evaluate_block18
from nottra_quant.extended_universe import (
    download_extended,
    extended_symbols,
    instrument_status,
    load_instruments,
)
from nottra_quant.multiasset import load_prices
from nottra_quant.multiasset_risk import forward_weights_extended
from nottra_quant.protection import ProtectionGuard, ProtectionLimits


@pytest.fixture(autouse=True)
def _isolate_universe_dir(tmp_path, monkeypatch):
    """Fake downloads must never touch the real user_data/universe cache."""
    import nottra_quant.extended_universe as eu

    monkeypatch.setattr(eu, "UNIVERSE_DIR", tmp_path)
    monkeypatch.setattr(eu, "MANIFEST_PATH", tmp_path / "manifest.json")
    yield


def _synthetic_prices(days: int = 900) -> pd.DataFrame:
    idx = pd.date_range("2020-01-01", periods=days, freq="D", tz="UTC")
    data: dict[str, list[float]] = {}
    for k, name in enumerate(("BTC", "SPY")):
        base = 100.0 + k * 50
        data[name] = [base * (1.0 + 0.001 * i) for i in range(days)]
    return pd.DataFrame(data, index=idx)


def test_declared_universe_has_eight_instruments_with_market_and_currency():
    instruments = load_instruments()
    symbols = [i["symbol"] for i in instruments]
    assert symbols == ["SPY", "QQQ", "IWM", "EFA", "TLT", "GLD", "AAPL", "MSFT"]
    for inst in instruments:
        assert inst["market"]
        assert inst["currency"] == "USD"
    assert extended_symbols() == tuple(symbols)


def test_failed_symbol_is_declared_and_others_continue(tmp_path, monkeypatch):
    import nottra_quant.extended_universe as eu

    monkeypatch.setattr(eu, "UNIVERSE_DIR", tmp_path)
    monkeypatch.setattr(eu, "MANIFEST_PATH", tmp_path / "manifest.json")

    def fake_fetch(ticker, session=None, timeout=30.0):
        if ticker == "QQQ":
            raise RuntimeError("network down")
        idx = pd.date_range("2024-01-01", periods=5, freq="D", tz="UTC")
        return pd.DataFrame({"date": idx, "close": [100.0, 101.0, 102.0, 103.0, 104.0]})

    monkeypatch.setattr(eu, "stooq_daily_close", fake_fetch)
    result = download_extended(symbols=("SPY", "QQQ"))
    assert result["assets"]["SPY"]["ok"] is True
    assert result["assets"]["QQQ"]["ok"] is False
    assert "network down" in result["assets"]["QQQ"]["error"]
    status = instrument_status(now=datetime(2024, 1, 10, tzinfo=UTC))
    by_symbol = {r["symbol"]: r for r in status["instruments"]}
    assert by_symbol["SPY"]["available"] is True
    assert by_symbol["SPY"]["price"] == pytest.approx(104.0)
    assert by_symbol["QQQ"]["available"] is False
    assert by_symbol["QQQ"]["price"] is None


def test_stale_flag_is_declared(tmp_path, monkeypatch):
    import nottra_quant.extended_universe as eu

    monkeypatch.setattr(eu, "UNIVERSE_DIR", tmp_path)
    monkeypatch.setattr(eu, "MANIFEST_PATH", tmp_path / "manifest.json")
    idx = pd.date_range("2024-01-01", periods=5, freq="D", tz="UTC")
    pd.DataFrame({"date": idx.strftime("%Y-%m-%d"), "close": [1, 2, 3, 4, 5]}).to_csv(
        tmp_path / "SPY.csv", index=False
    )
    import json

    manifest = {"downloaded_at": "2024-01-05T00:00:00+00:00", "assets": {
        "SPY": {"file": "SPY.csv", "rows": 5, "first": "2024-01-01", "last": "2024-01-05",
                "ok": True, "source": "test"}}}
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    status = instrument_status(now=datetime(2024, 3, 1, tzinfo=UTC))
    spy = next(r for r in status["instruments"] if r["symbol"] == "SPY")
    assert spy["stale"] is True
    assert spy["age_days"] > 7


def test_extended_factor_does_not_change_the_score():
    base = decision_score(regime_label="calmo", risk_parity_weight=0.25,
                          signals={"trend": True})
    ext = decision_score(regime_label="calmo", risk_parity_weight=0.25,
                         risk_parity_extended_weight=0.42,
                         risk_parity_extended_source="vista Block 18",
                         signals={"trend": True})
    assert ext["score"] == base["score"]
    factor = next(f for f in ext["factors"] if f["name"] == "risk_parity_extended")
    assert factor["weight"] == 0.0
    assert factor["available"] is True


def test_protections_apply_to_the_extended_universe():
    limits = ProtectionLimits()
    limits.validate()
    guard = ProtectionGuard(limits)
    now = datetime.now(UTC)
    equity = 10_000.0
    # Single-asset cap (40%): 41% of equity in one (new) instrument blocks.
    block = guard.concentration_block(equity=equity, asset_exposure=4_000.0,
                                      new_stake=200.0)
    assert block is not None and block.limit == "single_asset"
    # Total exposure cap (100%): 99% already open plus a new stake blocks.
    block = guard.concentration_block(equity=equity, total_exposure=9_900.0,
                                      new_stake=200.0)
    assert block is not None and block.limit == "total_exposure"
    # Leverage cap (1.0x default): 1.6x blocks.
    block = guard.concentration_block(equity=equity, new_leverage=1.6)
    assert block is not None and block.limit == "leverage"
    # Daily loss (2%) blocks next entries via gate() on a fresh guard.
    fresh_guard = ProtectionGuard(limits)
    assert fresh_guard.gate(equity, now, data_ok=True) is None
    day_block = fresh_guard.gate(equity * 0.97, now, data_ok=True)
    assert day_block is not None and day_block.limit == "daily_loss"
    # Drawdown kill switch (15% from peak) blocks on a separate guard.
    dd_guard = ProtectionGuard(limits)
    assert dd_guard.gate(equity, now, data_ok=True) is None
    dd_block = dd_guard.gate(equity * 0.80, now, data_ok=True)
    assert dd_block is not None and dd_block.limit == "kill_switch"
    # Stale data blocks.
    block = dd_guard.gate(equity, now, data_ok=False, data_reason="vecchio")
    assert block is None or block.limit == "kill_switch"  # halted strappa prima
    stale_guard = ProtectionGuard(limits)
    block = stale_guard.gate(equity, now, data_ok=False, data_reason="vecchio")
    assert block is not None and block.limit == "data"


def test_forward_weights_extended_respects_cap_and_skips_missing():
    prices = _synthetic_prices()
    weights = forward_weights_extended(prices, prices.index[-1])
    assert weights
    assert all(0.0 <= w <= 0.40 + 1e-9 for w in weights.values())
    assert sum(weights.values()) <= 1.0 + 1e-9


def test_block18_measure_same_window_and_real_cache():
    prices = load_prices()
    if "SPY" not in prices.columns:
        pytest.skip("extended universe cache not downloaded on this machine")
    payload = evaluate_block18(prices)
    # The first common day depends on the local extended-universe cache, which
    # can advance when the CSVs are refreshed. The contract is the 2023-05
    # window, not the exact calendar day stored in the file.
    from datetime import date as _date

    start = _date.fromisoformat(payload["window"]["start"])
    assert (start.year, start.month) == (2023, 5)
    assert payload["window"]["end"] == str(prices.index.max().date())
    for scope in ("crypto_only", "full_universe_results"):
        for name in ("prudente", "equilibrato", "aggressivo"):
            row = payload[scope][name]
            assert row["months"] >= 40
            assert row["total_return_pct"] is not None
    # Hand-check: differences are full minus crypto (rounding only).
    d = payload["differences_full_minus_crypto_pp"]["prudente"]
    expected = (payload["full_universe_results"]["prudente"]["total_return_pct"]
                - payload["crypto_only"]["prudente"]["total_return_pct"])
    assert d["return_pp"] == pytest.approx(expected, abs=0.01)
    assert payload["self_checks"]["caps_and_leverage_respected"] is True
    assert payload["self_checks"]["max_gross_exposure"] <= 1.5 + 1e-9


def test_extended_csvs_are_declared_in_manifest_when_present():
    root = Path(__file__).resolve().parents[1]
    manifest = root / "user_data" / "universe" / "manifest.json"
    if not manifest.exists():
        pytest.skip("universe manifest not present")
    import json

    data = json.loads(manifest.read_text(encoding="utf-8"))
    for symbol in extended_symbols():
        if (root / "user_data" / "universe" / f"{symbol}.csv").exists():
            assert symbol in data.get("assets", {})
            assert data["assets"][symbol].get("downloaded_at")
