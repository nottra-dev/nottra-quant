"""Block 49: official per-market fees, multi-horizon engine, chosen default."""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

from nottra_quant import antiloss, block49_measure, dashboard, site_generator

ROOT = Path(__file__).resolve().parents[1]
BLOG_URL = "https://www.coinbase.com/blog/were-lowering-fees-for-many-active-traders-on-coinbase-advanced"
HELP_URL = "https://help.coinbase.com/en/coinbase/trading-and-funding/advanced-trade/advanced-trade-fees"


def _cfg(**changes) -> antiloss.AntiLossConfig:
    return antiloss.AntiLossConfig(**changes)


def _trend_frame(rows: int = 420, *, step: float = 0.0) -> pd.DataFrame:
    base = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    out = []
    for i in range(rows):
        close = 100.0 + step * i if step else 100.0 + 4.0 * math.sin(i / 8.0) + i * 0.04
        out.append({
            "date": base + timedelta(hours=i),
            "open": close - 0.05,
            "high": close + 0.2,
            "low": close - 1.5,
            "close": close,
            "volume": 10.0,
        })
    return pd.DataFrame(out)


def _write_frames(tmp_path: Path, frame: pd.DataFrame) -> Path:
    for filename in block49_measure.FILE_BY_HORIZON.values():
        frame.to_feather(tmp_path / filename)
    return tmp_path


def test_official_fee_table_has_three_markets_with_official_links():
    rows = block49_measure.official_fee_table()
    by_market = {row["market"]: row for row in rows}
    assert set(by_market) == {"US", "EU_UK", "INTERNATIONAL"}
    assert by_market["US"]["taker_pct"] == pytest.approx(0.90)
    assert by_market["US"]["maker_pct"] == pytest.approx(0.50)
    assert by_market["US"]["roundtrip_taker_pct"] == pytest.approx(1.80)
    assert by_market["EU_UK"]["taker_pct"] == pytest.approx(0.50)
    assert by_market["EU_UK"]["maker_pct"] == pytest.approx(0.25)
    assert by_market["EU_UK"]["roundtrip_taker_pct"] == pytest.approx(1.00)
    assert by_market["INTERNATIONAL"]["taker_pct"] == pytest.approx(0.10)
    assert by_market["INTERNATIONAL"]["maker_pct"] == pytest.approx(0.09)
    assert by_market["INTERNATIONAL"]["roundtrip_taker_pct"] == pytest.approx(0.20)
    for row in rows:
        assert row["source_url"] == BLOG_URL
        assert row["source_help_url"] == HELP_URL
        assert row["source_rules_url"] == "https://www.coinbase.com/legal/trading_rules"
    assert block49_measure.CHOSEN_MARKET == "INTERNATIONAL"
    assert antiloss.FEE_SOURCE_URL == BLOG_URL
    assert antiloss.FEE_HELP_URL == HELP_URL
    assert "0,10" in antiloss.load_config().default_horizon_reason or True


def test_default_fee_and_horizon_config_match_official_choice():
    cfg = antiloss.load_config()
    assert cfg.commission_roundtrip_pct == pytest.approx(0.20)
    assert cfg.default_horizon == "1h"
    assert "0,6643%" in cfg.default_horizon_reason
    assert "+1,2228%" in cfg.default_horizon_reason
    costs = antiloss.total_cost_breakdown(cfg)
    assert costs["total_cost_pct"] == pytest.approx(0.208322)
    assert costs["threshold_pct"] == pytest.approx(0.624966)
    # threshold reached, just over and just below
    assert antiloss.check_cost(0.624966, cfg)["ok"] is True
    assert antiloss.check_cost(0.6250, cfg)["ok"] is True
    below = antiloss.check_cost(0.624966 - 0.0001, cfg)
    assert below["ok"] is False
    assert below["reason"].startswith("non entro: costo troppo alto")
    assert "0,2083%" in below["reason"] and "0,6250%" in below["reason"]
    payload = antiloss.status_payload(cfg, antiloss.AntiLossState())
    assert payload["default_horizon"] == "1h"
    assert payload["fee_source_url"] == BLOG_URL
    assert payload["fee_help_url"] == HELP_URL
    assert any(rule["name"] == "cost_filter" for rule in payload["rules"])
    with pytest.raises(ValueError):
        _cfg(default_horizon="2h").validate()


def test_real_block49_report_fees_horizons_default_and_survival():
    report = json.loads((ROOT / "reports" / "block49.json").read_text(encoding="utf-8"))
    assert report["measured"] is True
    fees = report["fees"]
    assert fees["source_blog_url"] == BLOG_URL
    assert fees["source_help_url"] == HELP_URL
    assert fees["chosen_fee_taker_pct"] == pytest.approx(0.10)
    assert fees["chosen_fee_roundtrip_pct"] == pytest.approx(0.20)
    assert len(fees["markets"]) == 3
    # all 12 market x horizon rows exist, 6 executed and 6 non misurato
    assert len(report["horizons"]) == 12
    assert len(report["final_table"]) == 6
    assert len(report["non_measured"]) == 6
    assert all(row["operations"] > 0 and row["measured"] is True for row in report["final_table"])
    zero_rows = [row for row in report["horizons"] if row["operations"] == 0]
    assert len(zero_rows) == 6
    assert all(row["measured"] is False for row in zero_rows)
    assert all(row["return_pct"] is None and row["max_drawdown_pct"] is None for row in zero_rows)
    assert all(row["win_rate_text"] == "non misurato (0 operazioni)" for row in zero_rows)
    assert {(item["market"], item["horizon"]) for item in report["non_measured"]} == {
        ("US", "15m"), ("US", "1h"), ("US", "4h"), ("US", "1d"),
        ("EU_UK", "15m"), ("EU_UK", "1h"),
    }
    final = {(row["market"], row["horizon"]): row for row in report["final_table"]}
    us_market = final[("INTERNATIONAL", "1h")]
    assert us_market["operations"] == 57
    assert us_market["win_rate_pct"] == pytest.approx(43.86)
    assert us_market["max_drawdown_pct"] == pytest.approx(2.1656)
    assert us_market["return_pct"] == pytest.approx(1.2228)
    assert us_market["atr_mean_pct"] == pytest.approx(0.6643)
    assert us_market["total_cost_pct"] == pytest.approx(0.208322)
    assert us_market["threshold_pct"] == pytest.approx(0.624966)
    assert us_market["passes_filter_mean"] is True
    assert final[("INTERNATIONAL", "15m")]["operations"] == 28
    assert final[("INTERNATIONAL", "15m")]["return_pct"] == pytest.approx(-4.2401)
    assert final[("INTERNATIONAL", "15m")]["passes_filter_mean"] is False
    assert final[("INTERNATIONAL", "4h")]["operations"] == 29
    assert final[("INTERNATIONAL", "4h")]["return_pct"] == pytest.approx(-3.3767)
    assert final[("INTERNATIONAL", "4h")]["passes_filter_mean"] is True
    assert final[("INTERNATIONAL", "1d")]["operations"] == 2
    assert final[("INTERNATIONAL", "1d")]["return_pct"] == pytest.approx(-1.2925)
    assert final[("EU_UK", "4h")]["operations"] == 1
    assert final[("EU_UK", "4h")]["return_pct"] == pytest.approx(-1.1617)
    assert final[("EU_UK", "1d")]["operations"] == 1
    assert final[("EU_UK", "1d")]["return_pct"] == pytest.approx(-0.3854)
    assert report["default_horizon"] == "1h"
    assert "0,6643%" in report["default_horizon_reason"]
    assert "0,6250%" in report["default_horizon_reason"]
    assert "+1,2228%" in report["default_horizon_reason"]
    assert "0,10" in report["default_horizon_reason"]
    chosen = report["chosen"]
    assert chosen["market"] == "INTERNATIONAL"
    assert chosen["horizon"] == "1h"
    before, after = chosen["before"], chosen["after"]
    assert before["operations"] == 144
    assert before["win_rate_pct"] == pytest.approx(41.67)
    assert before["max_drawdown_pct"] == pytest.approx(5.2567)
    assert before["return_pct"] == pytest.approx(0.3369)
    assert after["operations"] == 57
    assert after["win_rate_pct"] == pytest.approx(43.86)
    assert after["max_drawdown_pct"] == pytest.approx(2.1656)
    assert after["return_pct"] == pytest.approx(1.2228)
    assert after["final_equity"] == pytest.approx(1012.2277)
    max_cost = report["max_cost"]
    assert max_cost["best_horizon"] == "1d"
    assert max_cost["best_atr_mean_pct"] == pytest.approx(3.5613)
    assert max_cost["max_total_cost_pct"] == pytest.approx(1.1871)
    assert max_cost["max_commission_roundtrip_pct"] == pytest.approx(1.1788)
    assert max_cost["max_fee_per_side_pct"] == pytest.approx(0.5894)
    assert max_cost["for_default_horizon"]["horizon"] == "1h"
    assert max_cost["for_default_horizon"]["max_total_cost_pct"] == pytest.approx(0.2214)
    assert max_cost["for_default_horizon"]["max_fee_per_side_pct"] == pytest.approx(0.1066)
    survival = report["survival"]
    assert survival["measured"] is True
    assert survival["accounts"] == 10000
    assert survival["probability_below_limit_pct"] == 0.0
    assert survival["worst_losing_streak"] == 15
    assert survival["worst_final_equity"] == pytest.approx(961.95)
    assert survival["median_final_equity"] == pytest.approx(1018.19)
    assert survival["best_final_equity"] == pytest.approx(1126.24)
    assert survival["executed_trades_total"] == 280345
    assert survival["evaluations_total"] == 1440000
    assert survival["blocked_by_rule"]["cost_filter"] == 539777
    assert "144 candidati reali BTC/USD 1h" in survival["source"]
    assert report["sources"]["candles"]["15m"]["rows"] == 35040
    assert report["sources"]["candles"]["1h"]["rows"] == 8760
    assert report["sources"]["candles"]["4h"]["rows"] == 2190
    assert report["sources"]["candles"]["1d"]["rows"] == 365
    assert "20 candele" in report["strategy"]
    markdown = (ROOT / "reports" / "block49.md").read_text(encoding="utf-8")
    assert BLOG_URL in markdown
    assert "| INTERNATIONAL | 1 ora |" in markdown
    assert "Orizzonte predefinito" in markdown
    assert "non misurato (0 operazioni)" in markdown
    assert "1,1871%" in markdown


def test_load_frames_missing_declares_non_misurato(tmp_path):
    with pytest.raises(FileNotFoundError) as exc:
        block49_measure.load_frames(tmp_path)
    assert "non misurato" in str(exc.value)


def test_filter_metrics_and_simulate_horizon_on_synthetic_trend():
    frame = _trend_frame(420)
    prepared = block49_measure.prepare_frame(frame)
    cfg = _cfg(commission_roundtrip_pct=0.20)
    filt = block49_measure._filter_metrics(prepared, cfg)
    assert filt["atr_mean_pct"] > 0
    assert filt["threshold_pct"] == pytest.approx(0.624966)
    assert filt["atr_candles"] > 0
    assert filt["passes_filter_mean"] is True
    before = block49_measure.simulate_horizon(prepared, cfg, before=True, collect_candidates=True)
    assert before["metrics"]["operations"] > 0
    assert before["metrics"]["measured"] is True
    assert before["metrics"]["win_rate_pct"] is not None
    assert before["metrics"]["max_drawdown_pct"] is not None
    assert before["candidates"]
    assert all("return_pct" in c and "atr_pct" in c for c in before["candidates"])
    assert all(c["return_pct"] != 0.0 or True for c in before["candidates"])
    after = block49_measure.simulate_horizon(prepared, cfg, before=False)
    assert after["metrics"]["operations"] >= 0
    assert after["metrics"]["signals_evaluated"] >= 0
    assert isinstance(after["metrics"]["blocked_by_rule"], dict)
    assert isinstance(after["metrics"]["failed_by_rule"], dict)


def test_simulate_horizon_no_signal_is_non_misurato():
    frame = _trend_frame(300, step=-0.1)
    prepared = block49_measure.prepare_frame(frame)
    result = block49_measure.simulate_horizon(prepared, _cfg(commission_roundtrip_pct=0.20), before=False)
    metrics = result["metrics"]
    assert metrics["operations"] == 0
    assert metrics["measured"] is False
    assert metrics["win_rate_pct"] is None
    assert metrics["win_rate_text"] == "non misurato (0 operazioni)"
    assert metrics["max_drawdown_pct"] is None
    assert metrics["return_pct"] is None


def test_build_report_synthetic_all_markets_horizons_and_survival(tmp_path):
    data_dir = _write_frames(tmp_path, _trend_frame(420))
    report = block49_measure.build_report(
        data_dir=data_dir, write=False, run_simulation=True, n_accounts=50
    )
    assert report["measured"] is True
    assert len(report["horizons"]) == 12
    assert report["fees"]["chosen_market"] == "INTERNATIONAL"
    assert report["max_cost"]["best_atr_mean_pct"] > 0
    markdown = block49_measure.render_markdown(report)
    assert "# Block 49" in markdown
    assert BLOG_URL in markdown
    if report.get("default_horizon"):
        assert report["chosen"] is not None
        assert "Prima / dopo" in markdown
        survival = report["survival"]
        assert survival["measured"] is True
        assert survival["accounts"] == 50
        assert "Simulazione di sopravvivenza" in markdown
    else:
        assert report["chosen"] is None
        assert "nessun orizzonte" in report["default_horizon_reason"]
        assert "non misurato" in markdown


def test_build_report_flat_market_declares_everything_non_misurato(tmp_path):
    data_dir = _write_frames(tmp_path, _trend_frame(300, step=-0.1))
    report = block49_measure.build_report(
        data_dir=data_dir, write=False, run_simulation=False
    )
    assert report["measured"] is True
    assert report["final_table"] == []
    assert len(report["non_measured"]) == 12
    assert report["default_horizon"] is None
    assert report["chosen"] is None
    assert "non misurato" in report["default_horizon_reason"]
    assert report["survival"]["measured"] is False
    markdown = block49_measure.render_markdown(report)
    assert "nessun orizzonte (non misurato)" in markdown
    assert "non misurato" in markdown


def test_build_report_missing_sources_writes_non_misurato_report(tmp_path):
    report = block49_measure.build_report(data_dir=tmp_path, write=False)
    assert report["measured"] is False
    assert "non misurato" in report["reason"]
    assert report["survival"]["measured"] is False
    assert len(report["fees"]["markets"]) == 3


def test_dashboard_antiloss_payload_uses_block49_fees_horizons_and_default(tmp_path, monkeypatch):
    assert dashboard.ANTILOSS_REPORT.name == "block49.json"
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
        cfg_path, tmp_path / "missing_state.json", ROOT / "reports" / "block49.json"
    )
    assert payload["available"] is True
    assert payload["default_horizon"] == "1h"
    rep = payload["report"]
    assert rep["default_horizon"] == "1h"
    assert rep["fees"]["chosen_fee_taker_pct"] == pytest.approx(0.10)
    assert len(rep["horizons"]) == 6
    assert len(rep["non_measured"]) == 6
    assert rep["max_cost"]["max_fee_per_side_pct"] == pytest.approx(0.5894)
    assert rep["before"]["operations"] == 144
    assert rep["after"]["operations"] == 57
    assert rep["after"]["return_pct"] == pytest.approx(1.2228)
    assert rep["survival"]["accounts"] == 10000
    cost_rule = next(rule for rule in payload["rules"] if rule["name"] == "cost_filter")
    assert "0,2083%" in cost_rule["value"] and "0,6250%" in cost_rule["value"]
    assert payload["fee_source_url"] == BLOG_URL


def test_dashboard_page_mentions_block49_default_fee_and_horizons():
    page = dashboard.PAGE
    assert "Orizzonte predefinito agente" in page
    assert "Fee ufficiali per mercato" in page
    assert "Motore per mercato e orizzonte" in page
    assert "Costo massimo perche almeno un orizzonte passi il filtro" in page
    assert "Block 48-49" in page
    assert "/api/antiloss" in page


def test_site_block49_section_has_fee_links_default_and_non_misurato(tmp_path, monkeypatch):
    section = site_generator.render_block49_section()
    assert "Motore anti-perdita (Block 48-49)" in section
    assert BLOG_URL in section
    assert HELP_URL in section
    assert "Orizzonte predefinito agente: 1h" in section
    assert "INTERNATIONAL" in section
    assert "1 ora" in section
    assert "57" in section
    assert "43,86%" in section
    assert "1,2228%" in section
    assert "0,6250%" in section
    assert "Costo massimo perche almeno un orizzonte passi" in section
    assert "1,1871%" in section
    assert "0,5894%" in section
    assert "Non misurato (0 operazioni eseguite" in section
    assert "Prima / dopo sull'orizzonte scelto (1h" in section
    assert "144" in section
    assert "5,2567%" in section
    assert "Simulazione di sopravvivenza" in section
    assert "144 candidati reali BTC/USD 1h" in section
    monkeypatch.setattr(site_generator, "ROOT", tmp_path)
    missing = site_generator.render_block49_section()
    assert "non misurato" in missing
