"""Block 50: four switchable exits, long real data, 70/30 test and portfolio."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

from nottra_quant import antiloss, block50_measure, dashboard, site_generator

ROOT = Path(__file__).resolve().parents[1]
BLOG_URL = "https://www.coinbase.com/blog/were-lowering-fees-for-many-active-traders-on-coinbase-advanced"


def _exit_cfg(**overrides) -> antiloss.AntiLossConfig:
    changes = {
        "exit_trailing_enabled": False,
        "trailing_atr_mult": 1.5,
        "exit_partial_enabled": False,
        "partial_tp_r": 1.0,
        "partial_tp_pct": 50.0,
        "exit_time_enabled": False,
        "max_hold_bars": 20,
        "exit_breakeven_enabled": False,
        "breakeven_at_r": 1.0,
    }
    changes.update(overrides)
    return block50_measure.make_cfg(changes)


def _prepared(
    bars: list[dict[str, float]],
    *,
    atr: float = 2.0,
    adx: float = 30.0,
    rng: float = 1.0,
    signal_at: int = 199,
) -> dict[str, dict]:
    """Synthetic prepared market with 200 warmup bars and chosen test bars."""
    base = datetime(2026, 1, 1, tzinfo=UTC)
    n = 200 + len(bars)
    dates = [base + timedelta(hours=i) for i in range(n)]
    opens = [100.0] * 200 + [float(bar["open"]) for bar in bars]
    highs = [100.2] * 200 + [float(bar["high"]) for bar in bars]
    lows = [99.8] * 200 + [float(bar["low"]) for bar in bars]
    closes = [100.0] * 200 + [float(bar["close"]) for bar in bars]
    signal = [False] * n
    signal[signal_at] = True
    return {"TEST/USD": {
        "dates": dates,
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "atr": [atr] * n,
        "adx": [adx] * n,
        "range": [rng] * n,
        "signal": signal,
    }}


def _run(bars: list[dict[str, float]], cfg: antiloss.AntiLossConfig, **kwargs) -> dict:
    prepared = _prepared(bars, **{k: kwargs.pop(k) for k in list(kwargs) if k in {"atr", "adx", "rng"}})
    end = 200 + len(bars) - 1
    return block50_measure.simulate_markets(
        prepared, ["TEST/USD"], cfg, 200, end, **kwargs
    )


def _frame(rows: int = 900, *, step: float = 0.0) -> pd.DataFrame:
    base = datetime(2026, 1, 1, tzinfo=UTC)
    out = []
    for i in range(rows):
        close = 100.0 + step * i if step else 100.0 + 4.0 * math.sin(i / 7.0) + i * 0.03
        out.append({
            "date": base + timedelta(hours=i),
            "open": close - 0.05,
            "high": close + 0.2,
            "low": close - 1.5,
            "close": close,
            "volume": 10.0,
        })
    return pd.DataFrame(out)


def _write_markets(tmp_path: Path, frame: pd.DataFrame) -> Path:
    for symbol in block50_measure.MARKET_ORDER:
        frame.to_feather(tmp_path / block50_measure.file_for(symbol))
    return tmp_path


# --- Config, switches and exits -----------------------------------------


def test_block50_exit_switches_are_real_and_persist(tmp_path):
    cfg = antiloss.load_config()
    assert cfg.exit_trailing_enabled is False
    assert cfg.exit_partial_enabled is False
    assert cfg.exit_breakeven_enabled is False
    assert cfg.exit_time_enabled is True
    assert cfg.max_hold_bars == 20
    assert "scelta solo sul primo 70%" in cfg.exit_config_reason
    assert antiloss.EXIT_RULES == (
        "exit_trailing", "exit_partial", "exit_time", "exit_breakeven",
    )
    assert len(antiloss.ALL_RULES) == 10
    cfg_path = tmp_path / "antiloss.json"
    antiloss.save_config(cfg, cfg_path)
    payload = antiloss.status_payload(antiloss.load_config(cfg_path), antiloss.AntiLossState())
    assert len(payload["rules"]) == 6
    assert len(payload["exits"]) == 4
    assert {item["name"] for item in payload["exits"]} == set(antiloss.EXIT_RULES)
    for item in payload["exits"]:
        assert item["label"] and item["value"] and item["why"]
    for rule in antiloss.EXIT_RULES:
        off = antiloss.set_rule_enabled(rule, False, cfg_path)
        assert off.rule_enabled(rule) is False
        on = antiloss.set_rule_enabled(rule, True, cfg_path)
        assert on.rule_enabled(rule) is True
        entry = next(
            item for item in antiloss.status_payload(on, antiloss.AntiLossState())["exits"]
            if item["name"] == rule
        )
        assert entry["on"] is True
    assert payload["exit_config_reason"] == cfg.exit_config_reason
    for bad in (
        {"trailing_atr_mult": 0},
        {"partial_tp_r": 0},
        {"partial_tp_pct": 0},
        {"partial_tp_pct": 100},
        {"max_hold_bars": 0},
        {"breakeven_at_r": 0},
    ):
        with pytest.raises(ValueError):
            antiloss.AntiLossConfig(**bad).validate()


def test_trailing_atr_exit_moves_stop_up_and_exits_at_mobile_stop():
    cfg = _exit_cfg(exit_trailing_enabled=True, trailing_atr_mult=1.5)
    bars = [
        {"open": 100.0, "high": 100.5, "low": 99.5, "close": 100.5},
        {"open": 100.5, "high": 101.0, "low": 99.5, "close": 100.5},
        {"open": 100.5, "high": 100.6, "low": 97.0, "close": 97.2},
    ]
    run = _run(bars, cfg)
    metrics = run["metrics"]
    assert metrics["operations"] == 1
    trade = run["trades"][0]
    assert trade["outcome"] == "stop_mobile"
    assert trade["exit"] == pytest.approx(97.485)
    assert trade["stop_pct"] == pytest.approx(4.0)
    assert trade["net_pct"] == pytest.approx(-2.723322)
    assert trade["pnl"] == pytest.approx(-5.446644)
    assert metrics["exit_counts"] == {"stop_mobile": 1}
    assert metrics["worst_losing_streak"] == 1


def test_partial_take_profit_realizes_half_then_target_closes_rest():
    cfg = _exit_cfg(exit_partial_enabled=True, partial_tp_r=1.0, partial_tp_pct=50.0)
    bars = [
        {"open": 100.0, "high": 100.5, "low": 99.5, "close": 100.5},
        {"open": 100.5, "high": 104.5, "low": 99.5, "close": 104.0},
        {"open": 104.0, "high": 108.5, "low": 103.0, "close": 108.0},
    ]
    run = _run(bars, cfg)
    trade = run["trades"][0]
    assert trade["partial"] is True
    assert trade["outcome"] == "target"
    assert [item["outcome"] for item in trade["slices"]] == ["partial", "target"]
    assert [item["fraction"] for item in trade["slices"]] == [0.5, 0.5]
    assert trade["slices"][0]["price"] == pytest.approx(104.0)
    assert trade["net_pct"] == pytest.approx(5.791678)
    assert trade["pnl"] == pytest.approx(11.583356)
    assert run["metrics"]["win_rate_pct"] == 100.0
    assert run["metrics"]["exit_counts"] == {"partial": 1, "target": 1}


def test_partial_at_1_5r_and_breakeven_moves_stop_to_entry():
    partial_cfg = _exit_cfg(exit_partial_enabled=True, partial_tp_r=1.5)
    bars_partial = [
        {"open": 100.0, "high": 100.5, "low": 99.5, "close": 100.5},
        {"open": 100.5, "high": 106.5, "low": 100.0, "close": 105.0},
        {"open": 105.0, "high": 105.5, "low": 103.0, "close": 104.0},
    ]
    partial_run = _run(bars_partial, partial_cfg)
    assert partial_run["trades"][0]["slices"][0]["price"] == pytest.approx(106.0)
    assert partial_run["trades"][0]["outcome"] == "end_of_segment"
    # only remaining half is closed at the end of the segment
    assert partial_run["trades"][0]["slices"][1]["fraction"] == pytest.approx(0.5)

    break_cfg = _exit_cfg(exit_breakeven_enabled=True, breakeven_at_r=1.0)
    bars_break = [
        {"open": 100.0, "high": 100.5, "low": 99.5, "close": 100.5},
        {"open": 100.5, "high": 104.2, "low": 99.5, "close": 103.0},
        {"open": 103.0, "high": 103.0, "low": 99.5, "close": 100.0},
    ]
    run = _run(bars_break, break_cfg)
    trade = run["trades"][0]
    assert trade["outcome"] == "stop_pari"
    assert trade["exit"] == pytest.approx(100.0)
    assert trade["net_pct"] == pytest.approx(-0.208322)
    assert trade["pnl"] == pytest.approx(-0.416644)


def test_time_exit_at_max_hold_and_end_of_segment_when_exits_off():
    time_cfg = _exit_cfg(exit_time_enabled=True, max_hold_bars=2)
    bars = [
        {"open": 100.0, "high": 100.5, "low": 99.5, "close": 100.2},
        {"open": 100.2, "high": 101.0, "low": 99.5, "close": 100.2},
        {"open": 100.2, "high": 101.0, "low": 99.5, "close": 100.8},
    ]
    time_run = _run(bars, time_cfg)
    trade = time_run["trades"][0]
    assert trade["outcome"] == "time"
    assert trade["exit"] == pytest.approx(100.8)
    assert trade["net_pct"] == pytest.approx(0.591678)
    assert trade["pnl"] == pytest.approx(1.183356)

    off_cfg = _exit_cfg()
    short_bars = [
        {"open": 100.0, "high": 100.5, "low": 99.5, "close": 100.2},
        {"open": 100.2, "high": 100.6, "low": 99.5, "close": 100.5},
    ]
    off_run = _run(short_bars, off_cfg)
    off_trade = off_run["trades"][0]
    assert off_trade["outcome"] == "end_of_segment"
    assert off_trade["exit"] == pytest.approx(100.5)
    assert off_trade["net_pct"] == pytest.approx(0.291678)


def test_legacy_before_uses_fixed_20pct_stake_stop5_target10():
    cfg = _exit_cfg()
    bars = [
        {"open": 100.0, "high": 100.5, "low": 99.5, "close": 100.0},
        {"open": 100.0, "high": 111.0, "low": 99.5, "close": 110.0},
    ]
    run = _run(bars, cfg, legacy_before=True)
    trade = run["trades"][0]
    assert trade["outcome"] == "target"
    assert trade["stake"] == pytest.approx(200.0)
    assert trade["stop_pct"] == pytest.approx(5.0)
    assert trade["exit"] == pytest.approx(110.0)
    assert trade["net_pct"] == pytest.approx(9.791678)
    assert trade["pnl"] == pytest.approx(19.583356)


def test_ignore_rules_collects_real_candidates_even_when_rules_block():
    prepared = _prepared(
        [
            {"open": 100.0, "high": 100.5, "low": 99.5, "close": 100.2},
            {"open": 100.2, "high": 100.6, "low": 99.8, "close": 100.5},
        ],
        atr=0.5,
        adx=10.0,
    )
    cfg = _exit_cfg(exit_time_enabled=True, max_hold_bars=20)
    blocked = block50_measure.simulate_markets(prepared, ["TEST/USD"], cfg, 200, 201)
    assert blocked["metrics"]["operations"] == 0
    assert blocked["metrics"]["measured"] is False
    assert "cost_filter" in blocked["blocked_by_rule"]
    assert "regime_filter" in blocked["failed_by_rule"]
    ignored = block50_measure.simulate_markets(
        prepared, ["TEST/USD"], cfg, 200, 201,
        ignore_rules=True, collect_candidates=True,
    )
    assert ignored["metrics"]["operations"] == 1
    assert len(ignored["candidates"]) == 1
    candidate = ignored["candidates"][0]
    assert candidate["atr_pct"] == 0.5
    assert candidate["market"] == "TEST/USD"
    assert "return_pct" in candidate


def test_summarize_computes_avg_profit_loss_factor_usd_drawdown_and_streak():
    trades = [
        {"pnl": 10.0, "net_pct": 2.0, "slices": [{"outcome": "target"}]},
        {"pnl": -5.0, "net_pct": -1.0, "slices": [{"outcome": "stop"}]},
        {"pnl": -5.0, "net_pct": -1.0, "slices": [{"outcome": "time"}]},
    ]
    metrics = block50_measure.summarize(trades, 1000.0, 2.5, 1000.0)
    assert metrics["operations"] == 3
    assert metrics["wins"] == 1
    assert metrics["win_rate_pct"] == pytest.approx(33.33)
    assert metrics["avg_win_pct"] == pytest.approx(2.0)
    assert metrics["avg_loss_pct"] == pytest.approx(-1.0)
    assert metrics["avg_win_usd"] == pytest.approx(10.0)
    assert metrics["avg_loss_usd"] == pytest.approx(-5.0)
    assert metrics["profit_factor"] == pytest.approx(1.0)
    assert metrics["avg_trade_usd"] == pytest.approx(0.0)
    assert metrics["worst_losing_streak"] == 2
    assert metrics["exit_counts"] == {"stop": 1, "time": 1, "target": 1}
    empty = block50_measure.summarize([], 1000.0, 0.0, 1000.0)
    assert empty["measured"] is False
    assert empty["return_pct"] is None
    assert empty["profit_factor"] is None
    assert empty["win_rate_text"] == "non misurato (0 operazioni)"


def test_grid_and_split_and_difference_note():
    grid = block50_measure.grid_configs()
    assert len(grid) == 54
    keys = {item["key"] for item in grid}
    assert len(keys) == 54
    assert any(
        item["config"]["exit_trailing_enabled"] is False
        and item["config"]["exit_partial_enabled"] is False
        and item["config"]["exit_time_enabled"] is False
        and item["config"]["exit_breakeven_enabled"] is False
        for item in grid
    )
    assert any(
        item["config"]["exit_trailing_enabled"] is True
        and item["config"]["exit_partial_enabled"] is True
        and item["config"]["exit_time_enabled"] is True
        and item["config"]["exit_breakeven_enabled"] is True
        for item in grid
    )
    split = block50_measure.split_points(1000)
    assert split["train_rows"] == 700 and split["test_rows"] == 300
    assert split["train_end_index"] == 699 and split["test_start_index"] == 701
    assert block50_measure.file_for("BTC/USD") == "BTC_USD-1h.feather"
    assert block50_measure.product_for("BTC/USD") == "BTC-USD"
    near = block50_measure._difference_note(
        {"return_pct": 1.0}, {"return_pct": 1.2}
    )
    assert near["very_different"] is False
    far = block50_measure._difference_note(
        {"return_pct": 8.0}, {"return_pct": 0.5}
    )
    assert far["very_different"] is True
    assert "molto diversi" in far["difference_note"]
    flip = block50_measure._difference_note(
        {"return_pct": 0.5}, {"return_pct": -0.5}
    )
    assert flip["very_different"] is True
    missing = block50_measure._difference_note(
        {"return_pct": None}, {"return_pct": 1.0}
    )
    assert missing["comparable"] is False
    assert missing["very_different"] is None


# --- Real Block 50 report ------------------------------------------------


def test_real_block50_report_source_split_markets_portfolio_and_survival():
    report = __import__("json").loads(
        (ROOT / "reports" / "block50.json").read_text(encoding="utf-8")
    )
    assert report["block"] == 50 and report["measured"] is True
    source = report["source"]
    assert source["exchange"] == "Coinbase Exchange"
    assert "granularity=3600" in source["endpoint"]
    assert source["period"]["rows_per_market"] == 8776
    assert source["period"]["first"] == "2025-12-15 00:00:00+00:00"
    assert source["period"]["last"] == "2026-12-15 15:00:00+00:00"
    assert source["period"]["days"] >= 365.0
    assert set(source["markets"]) == set(block50_measure.MARKET_ORDER)
    for symbol in block50_measure.MARKET_ORDER:
        item = source["markets"][symbol]
        assert item["rows"] == 8776
        assert item["product"] in ("BTC-USD", "ETH-USD", "SOL-USD", "BNB-USD", "XRP-USD")
        assert "granularity=3600" in item["url"]
    split = report["split"]
    assert split["train_rows"] == 6143 and split["test_rows"] == 2633
    assert split["train_period"]["last"] < split["test_period"]["first"]
    assert split["train_fraction"] == pytest.approx(0.70)
    grid = report["grid"]
    assert grid["combinations"] == 54
    selection = report["selection"]
    assert selection["candidates_evaluated"] == 54
    assert len(selection["candidates"]) == 54
    chosen = report["chosen"]
    assert chosen["config"]["exit_time_enabled"] is True
    assert chosen["config"]["exit_trailing_enabled"] is False
    assert chosen["config"]["exit_partial_enabled"] is False
    assert chosen["config"]["exit_breakeven_enabled"] is False
    assert chosen["config"]["max_hold_bars"] == 20
    assert "scelta solo sul primo 70%" in chosen["reason"]
    assert chosen["in_sample"]["return_pct"] == pytest.approx(8.3305)
    assert chosen["in_sample"]["operations"] == 253
    assert chosen["out_of_sample"]["return_pct"] == pytest.approx(0.7961)
    assert chosen["out_of_sample"]["operations"] == 91
    assert chosen["out_of_sample"]["max_drawdown_pct"] == pytest.approx(9.8965)
    assert chosen["difference"]["very_different"] is True
    assert "molto diversi" in chosen["difference"]["difference_note"]
    assert len(report["final_table"]) == 5
    assert report["non_measured"] == []
    rows = {row["market"]: row for row in report["final_table"]}
    assert rows["BTC/USD"]["operations"] == 18
    assert rows["BTC/USD"]["return_pct"] == pytest.approx(-1.1121)
    assert rows["ETH/USD"]["profit_factor"] == pytest.approx(1.3388)
    assert rows["SOL/USD"]["return_pct"] == pytest.approx(1.5398)
    assert rows["SOL/USD"]["avg_trade_usd"] == pytest.approx(0.7332)
    assert rows["BNB/USD"]["avg_loss_pct"] < 0
    assert rows["XRP/USD"]["avg_win_pct"] > 0
    for row in rows.values():
        assert row["measured"] is True
        assert row["operations"] > 0
        for key in (
            "win_rate_pct", "avg_win_pct", "avg_loss_pct", "profit_factor",
            "avg_trade_usd", "max_drawdown_pct", "return_pct", "in_sample_return_pct",
        ):
            assert row[key] is not None
    portfolio = report["portfolio"]
    assert portfolio["out_of_sample"]["operations"] == 91
    assert portfolio["out_of_sample"]["return_pct"] == pytest.approx(0.7961)
    assert portfolio["out_of_sample"]["worst_losing_streak"] == 11
    best = portfolio["best_single_market_out_of_sample"]
    assert best["market"] == "SOL/USD"
    assert best["metrics"]["return_pct"] == pytest.approx(1.5398)
    assert portfolio["beats_best_single"] is False
    assert "no:" in portfolio["note"]
    assert portfolio["vs_best_single_in_sample"]["beats"] is True
    assert portfolio["vs_best_single_in_sample"]["best_market"] == "XRP/USD"
    before = report["before_after"]["before"]
    after = report["before_after"]["after"]
    assert before["operations"] == 182
    assert before["return_pct"] == pytest.approx(-13.8898)
    assert before["max_drawdown_pct"] == pytest.approx(24.8602)
    assert before["worst_losing_streak"] == 21
    assert after["operations"] == 91
    assert after["return_pct"] == pytest.approx(0.7961)
    assert after["max_drawdown_pct"] == pytest.approx(9.8965)
    assert after["worst_losing_streak"] == 11
    assert report["worst_losing_streak"]["portfolio_out_of_sample"] == 11
    assert set(report["worst_losing_streak"]["by_market_out_of_sample"]) == set(
        block50_measure.MARKET_ORDER
    )
    survival = report["survival"]
    assert survival["measured"] is True
    assert survival["accounts"] == 10000
    assert survival["probability_below_limit_pct"] == 0.0
    assert survival["worst_losing_streak"] == 15
    assert survival["worst_final_equity"] == pytest.approx(938.29)
    assert survival["median_final_equity"] == pytest.approx(1031.24)
    assert survival["executed_trades_total"] == 555725
    assert survival["candidates_count"] == 217
    assert "218" not in survival["source"] and "217 candidati reali" in survival["source"]
    assert len(report["exits"]) == 4
    assert len(report["rules"]) == 6
    assert report["fees"]["chosen_fee_taker_pct"] == pytest.approx(0.10)
    markdown = (ROOT / "reports" / "block50.md").read_text(encoding="utf-8")
    assert "Coinbase Exchange" in markdown
    assert "| BTC/USD |" in markdown
    assert "| SOL/USD |" in markdown
    assert "molto diversi" in markdown
    assert "Portafoglio 5 mercati" in markdown
    assert "non misurato" in markdown


# --- Synthetic build_report and no-lookahead split -----------------------


def test_build_report_synthetic_five_markets_and_survival(tmp_path):
    data_dir = _write_markets(tmp_path, _frame(900))
    report = block50_measure.build_report(
        data_dir=data_dir, write=False, run_simulation=True, n_accounts=50
    )
    assert report["measured"] is True
    assert len(report["selection"]["candidates"]) == 54
    assert len(report["final_table"]) == 5
    assert len(report["markets"]) == 5
    assert report["chosen"]["reason"]
    assert report["portfolio"]["out_of_sample"]["measured"] is True
    assert report["before_after"]["after"]["measured"] is True
    assert report["survival"]["measured"] is True
    assert report["survival"]["accounts"] == 50
    assert report["survival"]["candidates_count"] > 0
    assert report["split"]["train_rows"] == 630
    assert report["split"]["test_rows"] == 270
    assert report["fees"]["chosen_market"] == "INTERNATIONAL"
    markdown = block50_measure.render_markdown(report)
    assert "# Block 50" in markdown
    assert "Coinbase Exchange" in markdown
    assert "Fonte e periodo dei dati" in markdown
    assert "Confronto dentro/fuori" in markdown
    assert "Portafoglio 5 mercati" in markdown
    assert "Simulazione di sopravvivenza" in markdown
    assert "non misurato" in markdown


def test_parameters_are_chosen_only_on_first_70_percent(tmp_path):
    frame = _frame(900)
    dir_a = tmp_path / "a"
    dir_a.mkdir()
    _write_markets(dir_a, frame)
    report_a = block50_measure.build_report(
        data_dir=dir_a, write=False, run_simulation=False
    )
    changed = frame.copy()
    split_idx = int(len(changed) * block50_measure.TRAIN_FRACTION)
    for column in ("open", "high", "low", "close"):
        changed.loc[split_idx:, column] = changed.loc[split_idx:, column] * 0.5 + 10.0
    dir_b = tmp_path / "b"
    dir_b.mkdir()
    _write_markets(dir_b, changed)
    report_b = block50_measure.build_report(
        data_dir=dir_b, write=False, run_simulation=False
    )
    assert report_a["chosen"]["key"] == report_b["chosen"]["key"]
    assert report_a["chosen"]["label"] == report_b["chosen"]["label"]
    assert report_a["selection"]["candidates"] == report_b["selection"]["candidates"]
    assert report_a["chosen"]["in_sample"] == report_b["chosen"]["in_sample"]
    assert report_a["chosen"]["out_of_sample"] != report_b["chosen"]["out_of_sample"]
    assert report_a["survival"]["measured"] is False
    assert "non misurato" in report_a["survival"]["reason"]


def test_build_report_flat_markets_declares_non_misurato(tmp_path):
    data_dir = _write_markets(tmp_path, _frame(700, step=-0.2))
    report = block50_measure.build_report(
        data_dir=data_dir, write=False, run_simulation=True, n_accounts=20
    )
    assert report["measured"] is True
    assert len(report["final_table"]) == 5
    assert all(row["measured"] is False for row in report["final_table"])
    assert all(row["operations"] == 0 for row in report["final_table"])
    assert all(row["return_pct"] is None for row in report["final_table"])
    assert len(report["non_measured"]) == 5
    assert report["portfolio"]["out_of_sample"]["measured"] is False
    assert report["portfolio"]["best_single_market_out_of_sample"] is None
    assert report["portfolio"]["beats_best_single"] is None
    assert "non misurato" in report["portfolio"]["note"]
    assert "non misurato" in report["chosen"]["reason"]
    assert report["survival"]["measured"] is False
    markdown = block50_measure.render_markdown(report)
    assert "non misurato" in markdown
    assert "| BTC/USD | 0 | non misurato" in markdown


def test_load_market_frames_errors_are_non_misurato(tmp_path):
    with pytest.raises(FileNotFoundError) as exc:
        block50_measure.load_market_frames(tmp_path)
    assert "non misurato" in str(exc.value)
    frame = _frame(400)
    _write_markets(tmp_path, frame)
    frames, sources = block50_measure.load_market_frames(tmp_path)
    assert set(frames) == set(block50_measure.MARKET_ORDER)
    assert sources["BTC/USD"]["rows"] == 400
    broken = frame.copy()
    broken.loc[broken.index[-1], "date"] = broken["date"].iloc[-1] + timedelta(hours=1)
    broken.to_feather(tmp_path / block50_measure.file_for("ETH/USD"))
    with pytest.raises(ValueError) as exc2:
        block50_measure.load_market_frames(tmp_path)
    assert "non allineate" in str(exc2.value) and "non misurato" in str(exc2.value)
    frame.iloc[:50].to_feather(tmp_path / block50_measure.file_for("ETH/USD"))
    with pytest.raises(ValueError) as exc3:
        block50_measure.load_market_frames(tmp_path)
    assert "non valide" in str(exc3.value)


def test_build_report_missing_or_bad_data_is_non_misurato(tmp_path):
    report = block50_measure.build_report(data_dir=tmp_path, write=False)
    assert report["measured"] is False
    assert "non misurato" in report["reason"]
    assert report["block"] == 50
    assert len(report["fees"]["markets"]) == 3
    assert report["survival"]["measured"] is False
    assert "non misurato" in block50_measure.render_markdown(report)
    frame = _frame(400)
    _write_markets(tmp_path, frame)
    frame.iloc[:50].to_feather(tmp_path / block50_measure.file_for("SOL/USD"))
    bad = block50_measure.build_report(data_dir=tmp_path, write=False)
    assert bad["measured"] is False
    assert "non misurato" in bad["reason"]


def test_summarize_zero_trades_from_real_run_is_non_misurato():
    prepared = _prepared(
        [{"open": 100.0, "high": 100.5, "low": 99.5, "close": 100.2}],
        atr=0.1, adx=5.0,
    )
    run = block50_measure.simulate_markets(
        prepared, ["TEST/USD"], _exit_cfg(), 200, 200
    )
    assert run["metrics"]["operations"] == 0
    assert run["metrics"]["measured"] is False
    assert run["trades"] == []


# --- Dashboard, site and switches ---------------------------------------


def test_dashboard_block50_payload_and_exit_switch(tmp_path, monkeypatch):
    assert dashboard.ANTILOSS_REPORT.name == "block50.json"
    cfg_path = tmp_path / "antiloss.json"
    antiloss.save_config(antiloss.load_config(), cfg_path)
    monkeypatch.setattr(
        antiloss, "current_regime_now",
        lambda cfg=None, candles_path=None: {
            "available": True, "label": "piatto", "flat": True, "blocked": True,
            "adx": 18.1, "range_pct": 0.2, "atr_pct": 0.2,
            "thresholds": {"adx_min": 20.0, "range_min_pct": 0.1},
            "decider": "filtro di regime (regola 4)",
            "decision": "BLOCCA nuovi ingressi: mercato piatto",
            "reason": "regime piatto", "source": "test",
            "candle": "2026-12-15 14:00:00+00:00",
        },
    )
    payload = dashboard.antiloss_payload(
        cfg_path, tmp_path / "missing_state.json", ROOT / "reports" / "block50.json"
    )
    assert payload["available"] is True
    assert payload["default_horizon"] == "1h"
    assert len(payload["rules"]) == 6
    assert len(payload["exits"]) == 4
    assert payload["exits"][0]["name"] == "exit_trailing"
    rep = payload["report"]
    assert rep["block"] == 50
    assert rep["measured"] is True
    assert len(rep["final_table"]) == 5
    assert rep["chosen"]["label"].startswith("stop mobile spento")
    assert rep["chosen"]["out_of_sample"]["return_pct"] == pytest.approx(0.7961)
    assert rep["before"]["operations"] == 182
    assert rep["after"]["operations"] == 91
    assert rep["portfolio"]["beats_best_single"] is False
    assert rep["portfolio"]["best_single_market_out_of_sample"]["market"] == "SOL/USD"
    assert rep["survival"]["accounts"] == 10000
    assert rep["split"]["train_rows"] == 6143
    assert rep["worst_losing_streak"]["portfolio_out_of_sample"] == 11
    assert rep["fees"]["source_blog_url"] == BLOG_URL
    assert len(rep["exits"]) == 4
    cost_rule = next(rule for rule in payload["rules"] if rule["name"] == "cost_filter")
    assert "0,2083%" in cost_rule["value"] and "0,6250%" in cost_rule["value"]
    result = dashboard.set_antiloss_switch("exit_trailing", True, cfg_path)
    assert result["ok"] is True and result["on"] is True
    assert antiloss.load_config(cfg_path).exit_trailing_enabled is True
    result2 = dashboard.set_antiloss_switch("exit_partial", True, cfg_path)
    assert result2["ok"] is True
    assert antiloss.load_config(cfg_path).exit_partial_enabled is True
    assert dashboard.set_antiloss_switch("nope", False, cfg_path)["ok"] is False


def test_dashboard_page_mentions_block50_tables_exits_and_portfolio():
    page = dashboard.PAGE
    assert "Block 48-50" in page
    assert "Configurazione uscite scelta (Block 50)" in page
    assert "Tabella per mercato (fuori campione" in page
    assert "Portafoglio 5 mercati contro singolo mercato migliore" in page
    assert "Uscite: ognuna con il suo interruttore" in page
    assert "quattro uscite con interruttore" in page
    assert "Prima / dopo (portafoglio 5 mercati" in page
    assert "Serie di perdite peggiore" in page
    assert "Orizzonte predefinito agente" in page
    assert "Fee ufficiali per mercato" in page
    assert "Motore per mercato e orizzonte" in page
    assert "Costo massimo perche almeno un orizzonte passi il filtro" in page
    assert "/api/antiloss" in page


def test_site_block50_section_has_source_split_tables_and_non_misurato(tmp_path, monkeypatch):
    section = site_generator.render_block50_section()
    assert "Motore anti-perdita (Block 48-50)" in section
    assert "Coinbase Exchange" in section
    assert "granularity=3600" in section
    assert "2025-12-15 00:00:00+00:00" in section
    assert "2026-12-15 15:00:00+00:00" in section
    assert "8776" in section
    assert "Primi 70%" in section or "primi 70%" in section
    assert "6143" in section and "2633" in section
    assert "Configurazione uscite scelta" in section
    assert "scelta solo sul primo 70%" in section
    assert "Tabella per mercato" in section
    assert "SOL/USD" in section
    assert "1,5398%" in section
    assert "Portafoglio 5 mercati" in section
    assert "Risposta:" in section and "no:" in section
    assert "Prima / dopo" in section
    assert "-13,8898%" in section and "+0,7961%" in section
    assert "Uscite: ognuna con il suo interruttore" in section
    assert "SPENTA" in section
    assert "Serie di perdite peggiore" in section
    assert "Simulazione di sopravvivenza" in section
    assert "non misurato" in section
    assert "https://www.coinbase.com/blog/were-lowering-fees-for-many-active-traders-on-coinbase-advanced" in section
    risultati = site_generator.render_risultati(None)
    assert "Motore anti-perdita (Block 48-50)" in risultati
    assert "Configurazione uscite scelta" in risultati
    assert "Tabella per mercato" in risultati
    monkeypatch.setattr(site_generator, "ROOT", tmp_path)
    missing = site_generator.render_block50_section()
    assert "non misurato" in missing
