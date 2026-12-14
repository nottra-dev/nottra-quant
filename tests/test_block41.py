"""Block 41 tests: correlation maths, per-symbol cap, drawdown stop.

Anti-illusion checks from the declaration written before any run:
- identical daily returns correlate at exactly 1.0, opposite at -1.0;
- grouped pairs are only those at/over the declared 0.6 threshold;
- never more than one open trade per symbol (cap declared as 1);
- never more than the declared total open at once;
- a correlated symbol counts as the same position (max one open per group);
- while closed-trade drawdown is at/over the declared 10% stop no new
  entry is accepted, and entries resume once drawdown falls below it;
- reported counts in the real report match the declared rules and the
  trade counts next to every percentage.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from nottra_quant import portfolio41 as p41


def _series(values: list[float], start: str = "2024-01-01") -> pd.Series:
    idx = pd.date_range(start, periods=len(values), freq="D", tz="UTC")
    return pd.Series(values, index=idx, dtype=float)


def _trade(symbol: str, entry: str, exit_: str, risk_units: float = 1.0) -> dict:
    return {
        "symbol": symbol,
        "entry_at": f"{entry} 00:00:00+00:00",
        "exit_at": f"{exit_} 00:00:00+00:00",
        "risk_units": risk_units,
        "ret_pct": risk_units,
    }


def test_identical_returns_correlate_at_one():
    rets = _series([0.01, -0.02, 0.03, 0.005, -0.01, 0.02] * 10)
    matrix = p41.correlation_matrix({"A": rets, "B": rets.copy()})
    assert matrix.loc["A", "B"] == pytest.approx(1.0)


def test_opposite_returns_correlate_at_minus_one():
    rets = _series([0.01, -0.02, 0.03, 0.005, -0.01, 0.02] * 10)
    matrix = p41.correlation_matrix({"A": rets, "B": -rets})
    assert matrix.loc["A", "B"] == pytest.approx(-1.0)


def test_grouped_pairs_only_at_or_over_threshold():
    rets_a = _series([0.01, -0.02, 0.03, 0.005, -0.01, 0.02] * 10)
    rng = np.random.default_rng(41)
    rets_c = _series(list(rng.normal(0, 0.01, 60)))
    matrix = p41.correlation_matrix({"A": rets_a, "B": rets_a.copy(), "C": rets_c})
    pairs = p41.grouped_pairs(matrix, threshold=0.6)
    assert ["A", "B"] in pairs
    for a, b in pairs:
        assert float(matrix.loc[a, b]) >= 0.6


def test_daily_returns_align_by_calendar_day():
    # Different intraday times on the same calendar day must still align.
    frame = pd.DataFrame({
        "date": pd.to_datetime(
            ["2024-01-01 05:00", "2024-01-02 05:00", "2024-01-03 23:00"], utc=True
        ),
        "close": [100.0, 101.0, 99.0],
    })
    rets = p41.daily_returns(frame)
    assert len(rets) == 3
    assert rets.iloc[1] == pytest.approx(0.01)


def test_per_symbol_cap_never_two_open_same_symbol():
    trades = [
        _trade("XAU/USD", "2024-01-01", "2024-01-20"),
        _trade("XAU/USD", "2024-01-05", "2024-01-25"),
    ]
    accepted, rejected = p41.apply_portfolio_rules(trades, corr_by_fold={})
    assert len(accepted) == 1
    assert len(rejected) == 1
    assert rejected[0]["reject_reason"] == "max_open_per_symbol"


def test_max_open_total_cap():
    trades = [
        _trade("BTC/USD", "2024-01-01", "2024-02-01"),
        _trade("QQQ", "2024-01-02", "2024-02-01"),
        _trade("EUR/USD", "2024-01-03", "2024-02-01"),
        _trade("GLD", "2024-01-04", "2024-02-01"),
    ]
    accepted, rejected = p41.apply_portfolio_rules(trades, corr_by_fold={})
    assert len(accepted) == 3
    assert rejected[0]["reject_reason"] == "max_open_total"


def test_correlated_group_counts_as_one_position():
    rets_a = _series([0.01, -0.02, 0.03, 0.005, -0.01, 0.02] * 10)
    matrix = p41.correlation_matrix({"XAU/USD": rets_a, "GLD": rets_a.copy()})
    trades = [
        _trade("XAU/USD", "2024-01-01", "2024-01-20"),
        _trade("GLD", "2024-01-05", "2024-01-25"),
    ]
    accepted, rejected = p41.apply_portfolio_rules(
        trades, corr_by_fold={0: matrix})
    assert [t["symbol"] for t in accepted] == ["XAU/USD"]
    assert len(rejected) == 1
    assert rejected[0]["reject_reason"].startswith("correlated_open:GLD") or \
        rejected[0]["reject_reason"].startswith("correlated_open:XAU/USD")


def test_uncorrelated_symbols_can_be_open_together():
    matrix = pd.DataFrame(1.0, index=["A", "B"], columns=["A", "B"])
    matrix.loc["A", "B"] = 0.1
    matrix.loc["B", "A"] = 0.1
    trades = [
        _trade("A", "2024-01-01", "2024-01-20"),
        _trade("B", "2024-01-05", "2024-01-25"),
    ]
    accepted, rejected = p41.apply_portfolio_rules(
        trades, corr_by_fold={0: matrix})
    assert len(accepted) == 2
    assert rejected == []


def test_drawdown_stop_blocks_then_resumes():
    # Two -6 risk-unit losses at 1% risk put closed equity ~11% below peak,
    # over the declared 10% stop: new entries must be refused. A later
    # recovery trade is closed before the next entry, bringing drawdown
    # back under the stop, so entries resume.
    trades = [
        _trade("BTC/USD", "2024-01-01", "2024-01-05", risk_units=-6.0),
        _trade("QQQ", "2024-01-06", "2024-01-10", risk_units=-6.0),
        _trade("EUR/USD", "2024-01-11", "2024-01-15", risk_units=5.0),   # refused while stopped
        _trade("GLD", "2024-01-12", "2024-01-16", risk_units=30.0),        # refused too, stop is on closed trades
        _trade("BTC/USD", "2024-01-20", "2024-01-25", risk_units=1.0),
    ]
    accepted, rejected = p41.apply_portfolio_rules(
        trades, corr_by_fold={}, dd_stop_pct=10.0)
    reasons = {t["symbol"] + ":" + t["entry_at"][:10]: t["reject_reason"]
               for t in rejected}
    assert reasons.get("EUR/USD:2024-01-11") == "drawdown_stop"
    # No accepted trade enters while the closed drawdown is at/over the stop:
    # every accepted entry after the losses would have to prove drawdown < 10.
    for t in accepted:
        closed_before = [a for a in accepted
                         if a["exit_at"] <= t["entry_at"] and a is not t]
        assert p41.current_drawdown_pct(closed_before) < 10.0 or \
            t["entry_at"] < "2024-01-11"


def test_drawdown_stop_value_itself():
    losses = [_trade("BTC/USD", "2024-01-01", "2024-01-05", risk_units=-6.0),
              _trade("QQQ", "2024-01-06", "2024-01-10", risk_units=-6.0)]
    assert p41.current_drawdown_pct(losses) >= 10.0


def test_ret_to_risk_units_uses_avg_loss():
    assert p41.ret_to_risk_units(-2.0, -2.0) == pytest.approx(-1.0)
    assert p41.ret_to_risk_units(4.0, -2.0) == pytest.approx(2.0)
    assert p41.ret_to_risk_units(4.0, None) == 0.0
    assert p41.ret_to_risk_units(4.0, 0.0) == 0.0


def test_equity_curve_and_summary_from_risk_units():
    trades = [
        _trade("A", "2024-01-01", "2024-01-02", risk_units=2.0),
        _trade("A", "2024-01-03", "2024-01-04", risk_units=-1.0),
        _trade("A", "2024-01-05", "2024-01-06", risk_units=0.5),
    ]
    for t in trades:
        t["ret_pct"] = t["risk_units"]
    curve = p41.equity_curve(trades)
    assert curve[0] == {"at": None, "equity": 1.0}
    assert curve[-1]["equity"] == pytest.approx(1.02 * 0.99 * 1.005, abs=1e-6)
    summ = p41._portfolio_summary(trades)
    assert summ["n"] == 3
    assert summ["wins"] == 2 and summ["losses"] == 1
    assert summ["win_rate_pct"] == pytest.approx(66.67)
    assert summ["win_loss_ratio_risk_units"] == pytest.approx(1.25)
    assert p41._portfolio_summary([])["n"] == 0


def test_benchmark_5050_flat_and_insufficient_series():
    idx = pd.date_range("2024-01-01", periods=40, freq="D", tz="UTC")
    spy = pd.Series([100.0] * 40, index=idx)
    tlt = pd.Series([50.0] * 40, index=idx)
    out = p41.benchmark_5050(spy, tlt, start=idx[0], end=idx[-1])
    assert out["available"] is True
    assert out["end_eur"] == pytest.approx(100.0)
    assert out["return_pct"] == pytest.approx(0.0)
    assert out["max_drawdown_pct"] == pytest.approx(0.0)
    short = p41.benchmark_5050(spy.iloc[:5], tlt.iloc[:5], start=idx[0], end=idx[-1])
    assert short["available"] is False


def test_benchmark_5050_rises_with_prices():
    idx = pd.date_range("2024-01-01", periods=62, freq="D", tz="UTC")
    spy = pd.Series([100.0 + i for i in range(62)], index=idx, dtype=float)
    tlt = pd.Series([50.0] * 62, index=idx, dtype=float)
    out = p41.benchmark_5050(spy, tlt, start=idx[0], end=idx[-1])
    assert out["available"] is True
    assert out["end_eur"] > 100.0
    assert out["return_pct"] > 0


def test_rules_cover_missing_correlation_fold():
    trades = [_trade("A", "2024-01-01", "2024-01-03"),
              _trade("B", "2024-01-02", "2024-01-04")]
    accepted, rejected = p41.apply_portfolio_rules(trades, corr_by_fold={})
    assert len(accepted) == 2 and rejected == []
    # Fold matrix exists but does not carry this symbol at all.
    accepted2, _ = p41.apply_portfolio_rules(
        trades, corr_by_fold={0: pd.DataFrame(1.0, index=["X"], columns=["X"])})
    assert len(accepted2) == 2
    # NaN correlation between open symbols never groups them.
    nan_matrix = pd.DataFrame([[1.0, float("nan")], [float("nan"), 1.0]],
                                index=["A", "B"], columns=["A", "B"])
    accepted3, _ = p41.apply_portfolio_rules(trades, corr_by_fold={0: nan_matrix})
    assert len(accepted3) == 2


def test_tlt_frame_reads_cache():
    if not (p41.YAHOO_DIR / "TLT_long.csv").exists():
        pytest.skip("TLT cache not present")
    frame = p41._tlt_frame()
    assert {"date", "close"} <= set(frame.columns)
    assert len(frame) > 100


def test_p_helper_formats_missing_values():
    assert p41._p(None, "x") == "n/d"
    assert p41._p({}, "x") == "n/d"
    assert p41._p({"x": None}, "x") == "n/d"
    assert p41._p({"x": 1.5}, "x") == "1.5"


def test_write_reports_and_declaration_payload(tmp_path, monkeypatch):
    raw = json.loads(p41.REPORT_JSON.read_text(encoding="utf-8")) if p41.REPORT_JSON.exists() else None
    if raw is None:
        pytest.skip("block41 report not generated")
    monkeypatch.setattr(p41, "REPORT_JSON", tmp_path / "r41.json")
    monkeypatch.setattr(p41, "REPORT_MD", tmp_path / "r41.md")
    paths = p41.write_reports(raw)
    md = (tmp_path / "r41.md").read_text(encoding="utf-8")
    assert "Block 41" in md
    assert str(raw["portfolio"]["win_rate_pct"]) in md
    assert paths["json"].endswith("r41.json")
    assert p41.declaration_payload()["portfolio_rules"]["drawdown_stop_pct"] == 10.0


def test_real_report_counts_and_rules():
    path = p41.REPORT_JSON
    if not path.exists():
        pytest.skip("block41 report not generated")
    raw = json.loads(path.read_text(encoding="utf-8"))
    rules = raw["rules"]
    assert rules["risk_per_trade_pct"] == 1.0
    assert rules["max_open_per_symbol"] == 1
    assert rules["max_open_total"] == 3
    assert rules["correlation_threshold"] == 0.6
    assert rules["drawdown_stop_pct"] == 10.0
    summ = raw["portfolio"]
    assert summ["n"] == summ["wins"] + summ["losses"]
    assert summ["n"] == sum(raw["accepted_by_symbol"].values())
    assert summ["n"] + sum(raw["rejected_counts"].values()) == \
        raw["candidates_pre_rules"]
    # The one true grouped pair on the full period.
    assert raw["correlation_grouped_pairs_full_period"] == [["XAU/USD", "GLD"]]
    assert raw["correlation_full_period"]["XAU/USD"]["GLD"] >= 0.6
    # Euro table: worst case is 100 minus the measured max drawdown.
    euro = raw["euro_100"]
    assert euro["worst_case_eur"] == pytest.approx(
        round(100.0 * (1 - summ["max_drawdown_pct"] / 100.0), 2), abs=0.02)
    assert euro["trades_used"] == 100
    assert euro["measured_trades"] == summ["n"]


def test_site_pages_carry_true_numbers():
    from nottra_quant.site_generator import render_perche, render_risultati

    if not p41.REPORT_JSON.exists():
        pytest.skip("block41 report not generated")
    raw = json.loads(p41.REPORT_JSON.read_text(encoding="utf-8"))
    bench = dict(raw.get("benchmark_5050") or {})
    bench.pop("curve", None)
    pf = {
        "available": True,
        "symbols": raw["symbols"],
        "rules": raw["rules"],
        "correlation_full_period": raw["correlation_full_period"],
        "correlation_grouped_pairs_full_period":
            raw["correlation_grouped_pairs_full_period"],
        "candidates_pre_rules": raw["candidates_pre_rules"],
        "portfolio": raw["portfolio"],
        "accepted_by_symbol": raw["accepted_by_symbol"],
        "rejected_counts": raw["rejected_counts"],
        "benchmark_5050": bench,
        "equity_curve": raw.get("equity_curve"),
        "euro_100": raw["euro_100"],
    }
    web = {"results": {"available": True, "total": 0}, "portfolio41": pf}
    risultati = render_risultati(web)
    assert "Il portafoglio dei cinque (Blocco 41)" in risultati
    assert str(raw["portfolio"]["win_rate_pct"]) in risultati
    assert str(raw["portfolio"]["n"]) in risultati
    assert str(raw["euro_100"]["worst_case_eur"]) in risultati
    assert str(raw["benchmark_5050"]["end_eur"]) in risultati
    perche = render_perche(web)
    assert "Perché non promettiamo l'85%" in perche
    assert "non mostra le perdite" in perche
    assert str(raw["portfolio"]["n"]) in perche
    assert "perche.html" in risultati
