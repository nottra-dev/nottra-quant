"""Block 51 scanner: synthetic data and fakes only, no network."""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from nottra_quant import antiloss, cli, dashboard, scanner51, site_generator

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


def _sine_frame(
    n: int = 420,
    start: float = 100.0,
    end: datetime | None = None,
    drift: float = 0.0009,
    amp: float = 0.05,
    wave: float = 5.0,
    volume_base: float = 1000.0,
) -> pd.DataFrame:
    idx = pd.date_range(end=(end or (NOW - timedelta(days=1))).date(), periods=n, freq="D", tz="UTC")
    x = np.arange(n, dtype=float)
    close = start * (1.0 + drift * x) * (1.0 + amp * np.sin(x / wave))
    open_ = close * 0.998
    high = close * 1.02
    low = close * 0.98
    volume = volume_base * (1.0 + 0.3 * np.cos(x / 3.0))
    return pd.DataFrame(
        {"date": idx, "open": open_, "high": high, "low": low, "close": close, "volume": volume}
    )


def _find_rule_frame(rule_id: str, n: int = 460) -> pd.DataFrame:
    """Trim a synthetic series so its last closed bar triggers rule_id."""
    variants = []
    if rule_id == "R3_TREND_DOWN":
        for amp in (0.06, 0.10, 0.14):
            for wave in (4.0, 5.0, 6.0):
                variants.append(_sine_frame(n=n, start=220.0, drift=-0.0014, amp=amp,
                                            wave=wave, volume_base=1000.0))
    elif rule_id == "R2_PULLBACK_UP":
        for amp in (0.06, 0.10, 0.14):
            for wave in (4.0, 5.0, 6.0):
                variants.append(_sine_frame(n=n, drift=0.0010, amp=amp, wave=wave,
                                            volume_base=1000.0))
    else:
        for amp in (0.08, 0.10, 0.12):
            for wave in (4.0, 5.0):
                variants.append(_sine_frame(n=n, drift=0.0012, amp=amp, wave=wave,
                                            volume_base=1000.0))
    for base in variants:
        for vol_mult in (1.0, 1.5, 2.5):
            test = base.copy()
            test.loc[test.index[-1], "volume"] = 1000.0 * vol_mult
            ind = scanner51.add_indicators(test)
            hits = np.flatnonzero(scanner51.rule_conditions(ind)[rule_id].to_numpy(dtype=bool))
            late = hits[hits >= 210]
            if len(late):
                idx = int(late[-1])
                return test.iloc[: idx + 1].reset_index(drop=True)
    raise AssertionError(f"no synthetic hit for {rule_id}")


def _inst(symbol: str = "AAA", provider: str = "yahoo", kind: str = "azione") -> dict:
    return {
        "symbol": symbol,
        "name": f"Asset {symbol}",
        "kind": kind,
        "currency": "USD",
        "provider": provider,
        "ticker": symbol,
        "source_label": "Yahoo Finance chart API (pubblica, senza chiave) candele 1g",
        "source_url": "https://example.invalid/source",
    }


def _cfg(weights: dict | None = None, **extra) -> dict:
    cfg = scanner51.load_config()
    cfg["instruments"] = [_inst("AAA")]
    cfg["min_candles"] = 210
    if weights is not None:
        cfg["score_weights"] = weights
    cfg.update(extra)
    return cfg


def _fake_response(payload: dict, status: int = 200) -> SimpleNamespace:
    return SimpleNamespace(status_code=status, json=lambda: payload)


class _FakeHttp:
    def __init__(self, responses: list[SimpleNamespace]):
        self.responses = list(responses)
        self.calls: list[str] = []

    def get(self, url: str, **kwargs):
        self.calls.append(url)
        if not self.responses:
            raise RuntimeError("no response")
        return self.responses.pop(0)


# ---------------------------------------------------------------- components
def test_score_components_exact_values_and_weighted_total() -> None:
    regime_ok = {"available": True, "label": "in movimento", "flat": False, "unstable": False,
                 "adx": 30.0, "range_pct": 1.0, "atr_pct": 1.5}
    out = scanner51.quality_components(
        adx=40.0, rel_volume=2.0, vol20_pct=20.0, regime=regime_ok,
        atr_pct=1.875, cost_threshold_pct=0.625, total_cost_pct=0.2083,
        cost_multiple=3.0,
        weights={"trend": 25, "volume": 20, "volatility": 20, "regime": 20, "cost": 15},
    )
    assert out["measured"] is True
    assert out["total"] == 100.0
    assert out["components"]["trend"]["value"] == 100.0
    assert out["components"]["volume"]["value"] == 100.0
    assert out["components"]["volatility"]["value"] == 100.0
    assert out["components"]["regime"]["value"] == 100.0
    assert out["components"]["cost"]["value"] == 100.0
    mixed = scanner51.quality_components(
        adx=25.0, rel_volume=1.25, vol20_pct=50.0,
        regime={"available": True, "label": "instabile", "flat": False, "unstable": True,
                "adx": 25.0, "range_pct": 1.0, "atr_pct": 5.0},
        atr_pct=1.25, cost_threshold_pct=0.625, total_cost_pct=0.2083, cost_multiple=3.0,
        weights={"trend": 25, "volume": 20, "volatility": 20, "regime": 20, "cost": 15},
    )
    assert mixed["components"]["trend"]["value"] == 50.0
    assert mixed["components"]["volume"]["value"] == 50.0
    assert mixed["components"]["volatility"]["value"] == 50.0
    assert mixed["components"]["regime"]["value"] == 50.0
    assert mixed["components"]["cost"]["value"] == 50.0
    assert mixed["total"] == 50.0


def test_score_components_bounds_flat_and_missing() -> None:
    flat = {"available": True, "label": "piatto", "flat": True, "unstable": False,
            "adx": 5.0, "range_pct": 0.01, "atr_pct": 0.01}
    out = scanner51.quality_components(
        adx=5.0, rel_volume=0.1, vol20_pct=120.0, regime=flat,
        atr_pct=0.1, cost_threshold_pct=0.625, total_cost_pct=0.2083, cost_multiple=3.0,
        weights={"trend": 25, "volume": 20, "volatility": 20, "regime": 20, "cost": 15},
    )
    assert out["components"]["trend"]["value"] == 0.0
    assert out["components"]["volume"]["value"] == 0.0
    assert out["components"]["volatility"]["value"] == 0.0
    assert out["components"]["regime"]["value"] == 0.0
    assert out["components"]["cost"]["value"] == 0.0
    for missing in (
        {"adx": None},
        {"rel_volume": None},
        {"vol20_pct": None},
        {"regime": {"available": False, "reason": "non misurato: candele"}},
        {"atr_pct": None},
        {"cost_threshold_pct": 0.0},
    ):
        kwargs = {
            "adx": 25.0, "rel_volume": 1.25, "vol20_pct": 50.0,
            "regime": {"available": True, "label": "in movimento", "flat": False,
                       "unstable": False, "adx": 25.0, "range_pct": 1.0, "atr_pct": 1.0},
            "atr_pct": 1.25, "cost_threshold_pct": 0.625, "total_cost_pct": 0.2,
            "cost_multiple": 3.0,
            "weights": {"trend": 25, "volume": 20, "volatility": 20,
                        "regime": 20, "cost": 15},
        }
        kwargs.update(missing)
        partial = scanner51.quality_components(**kwargs)
        assert partial["measured"] is False
        assert partial["total"] is None
        assert partial["missing"]


def test_config_bad_json_falls_back_and_bad_weights_raise(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert scanner51.load_config(bad)["min_candles"] == 210
    wrong = tmp_path / "wrong.json"
    wrong.write_text(json.dumps({"score_weights": {"trend": 1, "volume": 1, "volatility": 1,
                                                    "regime": 1, "cost": 1}}), encoding="utf-8")
    with pytest.raises(ValueError, match="sum to 100"):
        scanner51.load_config(wrong)


# --------------------------------------------------------------- indicators
def test_indicators_are_trailing_no_lookahead() -> None:
    frame = _sine_frame(n=300)
    ind_full = scanner51.add_indicators(frame)
    cut = 250
    ind_cut = scanner51.add_indicators(frame.iloc[: cut + 1].reset_index(drop=True))
    cols = ["sma20", "sma50", "sma200", "rsi", "atr", "adx", "vol20_pct", "vol_ratio"]
    for col in cols:
        a = ind_full[col].iloc[cut]
        b = ind_cut[col].iloc[cut]
        assert (pd.isna(a) and pd.isna(b)) or abs(float(a) - float(b)) < 1e-9, col
    mutated = frame.copy()
    mutated.loc[mutated.index[cut + 1 :], ["open", "high", "low", "close"]] *= 5.0
    ind_mut = scanner51.add_indicators(mutated)
    assert ind_mut["rsi"].iloc[cut] == pytest.approx(ind_full["rsi"].iloc[cut])
    assert scanner51.rule_conditions(ind_mut)["R1_TREND_UP"].iloc[cut] == scanner51.rule_conditions(ind_full)["R1_TREND_UP"].iloc[cut]


def test_rule_conditions_cover_all_rules_and_reasons_have_numbers() -> None:
    for rule_id in scanner51.RULE_IDS:
        frame = _find_rule_frame(rule_id)
        ind = scanner51.add_indicators(frame)
        conds = scanner51.rule_conditions(ind)
        assert bool(conds[rule_id].iloc[-1]) is True
        reason = scanner51._rule_reason(rule_id, ind.iloc[-1])
        assert "RSI" in reason and "volume" in reason and "media" in reason
        if rule_id == "R3_TREND_DOWN":
            assert "sotto media 200" in reason
        else:
            assert "sopra media 200" in reason
    no_reason = scanner51._no_signal_reason({"rsi": 50.0, "ma50_pct": 0.0, "ma200_pct": 0.0,
                                             "vol_ratio": None})
    assert "volume non misurato" in no_reason
    assert "nessuna regola soddisfatta" in no_reason
    empty = scanner51.rule_conditions(pd.DataFrame())
    assert all(not bool(v.any()) for v in empty.values())


# ------------------------------------------------------------------ outcome
def _bars(rows: list[tuple[float, float, float, float]]) -> pd.DataFrame:
    dates = pd.date_range("2026-01-01", periods=len(rows), freq="D", tz="UTC")
    return pd.DataFrame(
        {
            "date": dates,
            "open": [r[0] for r in rows],
            "high": [r[1] for r in rows],
            "low": [r[2] for r in rows],
            "close": [r[3] for r in rows],
            "volume": [1000.0] * len(rows),
        }
    )


def test_outcome_after_long_short_hit_expiry_and_short_history() -> None:
    hit_long = _bars([(100, 100, 100, 100), (100, 103, 100, 102), (102, 103, 101, 102)])
    assert scanner51.outcome_after(hit_long, 0, "long", 2.0, 2) == {
        "hit": True, "gain_pct": 2.0, "time_bars": 1
    }
    no_hit = _bars([(100, 100, 100, 100), (100, 101, 99, 101), (101, 101, 99, 99)])
    out = scanner51.outcome_after(no_hit, 0, "long", 2.0, 2)
    assert out == {"hit": False, "gain_pct": -1.0, "time_bars": 2}
    hit_short = _bars([(100, 100, 100, 100), (100, 100, 97, 98), (98, 99, 97, 98)])
    assert scanner51.outcome_after(hit_short, 0, "short", 2.0, 2) == {
        "hit": True, "gain_pct": 2.0, "time_bars": 1
    }
    short_no_hit = _bars([(100, 100, 100, 100), (100, 102, 99, 102), (102, 102, 101, 102)])
    out_short = scanner51.outcome_after(short_no_hit, 0, "short", 2.0, 2)
    assert out_short["hit"] is False and out_short["gain_pct"] == pytest.approx(-2.0)
    assert scanner51.outcome_after(hit_long, 2, "long", 2.0, 2) is None
    assert scanner51.outcome_after(_bars([(0, 0, 0, 0), (0, 0, 0, 0), (0, 0, 0, 0)]), 0, "long", 2.0, 2) is None


def test_histories_windows_and_non_misurato() -> None:
    frames = {f"S{i}": _sine_frame(n=420, drift=0.001 + i * 0.0002) for i in range(3)}
    cfg = scanner51.load_config()
    cfg["min_candles"] = 60
    cfg["history_windows"] = [30, 60, 100]
    hist = scanner51.evaluate_histories(frames, cfg, now=NOW)
    measured_any = False
    for rid in scanner51.RULE_IDS:
        item = hist[rid]
        assert item["total_closed"] >= 0
        for w in ("30", "60", "100"):
            stat = item["windows"][w]
            if stat["measured"]:
                measured_any = True
                assert stat["evaluated"] == int(w)
                assert 0 <= stat["target_hit_count"] <= stat["evaluated"]
                assert stat["target_hit_pct"] == round(stat["target_hit_count"] / stat["evaluated"] * 100, 2)
                assert stat["avg_time_bars"] >= 1
            else:
                assert stat["status"] == "non misurato"
                assert stat["reason"].startswith("non misurato")
                assert stat["avg_gain_pct"] is None
    assert measured_any
    tiny_cfg = {**cfg, "min_candles": 10, "history_windows": [1000]}
    hist_tiny = scanner51.evaluate_histories(frames, tiny_cfg, now=NOW)
    for rid in scanner51.RULE_IDS:
        assert hist_tiny[rid]["windows"]["1000"]["measured"] is False


def test_histories_do_not_change_when_recent_future_bars_mutate() -> None:
    frame = _sine_frame(n=420)
    cfg = scanner51.load_config()
    cfg["min_candles"] = 60
    cfg["history_windows"] = [5]
    base = scanner51.evaluate_histories({"AAA": frame}, cfg, now=NOW)
    mutated = frame.copy()
    mutated.loc[mutated.index[-10:], ["high", "low", "close"]] *= 3.0
    # The last horizon bars are excluded from closed signals, so the windows stay equal.
    changed = scanner51.evaluate_histories({"AAA": mutated}, cfg, now=NOW)
    for rid in scanner51.RULE_IDS:
        assert base[rid]["total_closed"] == changed[rid]["total_closed"]


# ---------------------------------------------------------------- scan rows
def test_scan_market_triggers_rule_and_passes_engine() -> None:
    frame = _find_rule_frame("R1_TREND_UP")
    cfg = _cfg()
    fresh_now = frame["date"].iloc[-1].to_pydatetime() + timedelta(days=1)
    row = scanner51.scan_market(
        _inst(), frame, {}, cfg=cfg, antiloss_cfg=antiloss.AntiLossConfig(),
        antiloss_state=antiloss.AntiLossState(), now=fresh_now,
    )
    assert row["signal"] == "rialzista"
    assert row["rule"] == "R1_TREND_UP"
    assert row["data_status"] == "ok"
    assert row["score"] is not None and row["score_measured"] is True
    assert set(row["components"]) == {"trend", "volume", "volatility", "regime", "cost"}
    assert row["entry_status"] == "ingresso valido"
    assert row["blocked_by"] is None
    assert row["cost_ok"] is True
    assert row["anti_loss"]["checks"]
    assert row["spark"] and len(row["spark"]) <= 60
    assert row["price"] is not None and row["price_at"]
    assert "buy" not in row["reason"].lower()


def test_scan_market_edge_cases_missing_insufficient_flat_and_zero_volume() -> None:
    cfg = _cfg()
    state = antiloss.AntiLossState()
    anti_cfg = antiloss.AntiLossConfig()
    missing = scanner51.scan_market(
        _inst(), None, {"error": "HTTP 500", "source_status": "fonte giu"},
        cfg=cfg, antiloss_cfg=anti_cfg, antiloss_state=state, now=NOW,
    )
    assert missing["data_status"] == "dati mancanti"
    assert missing["price"] is None and missing["signal"] == "non misurato"
    assert missing["entry_status"] == "non misurato"
    assert missing["source_status"] == "fonte giu"
    short = scanner51.scan_market(
        _inst(), _sine_frame(n=60), {}, cfg=cfg, antiloss_cfg=anti_cfg,
        antiloss_state=state, now=NOW,
    )
    assert short["data_status"] == "candele insufficienti"
    assert short["entry_status"] == "non misurato"
    assert "servono almeno" in short["reason"]
    incomplete = pd.DataFrame({"date": [NOW - timedelta(days=i) for i in range(3)], "close": [1, 2, 3]})
    bad = scanner51.scan_market(
        _inst(), incomplete, {}, cfg=cfg, antiloss_cfg=anti_cfg,
        antiloss_state=state, now=NOW,
    )
    assert bad["data_status"] == "dati incompleti"
    flat = _sine_frame(n=230, drift=0.0, amp=0.0)
    flat["volume"] = 0.0
    flat["open"] = flat["close"]
    flat["high"] = flat["close"]
    flat["low"] = flat["close"]
    row = scanner51.scan_market(
        _inst(), flat, {}, cfg=cfg, antiloss_cfg=anti_cfg,
        antiloss_state=state, now=NOW + timedelta(days=2),
    )
    assert row["data_status"] == "ok"
    assert row["signal"] == "nessun segnale"
    assert row["score"] is None
    assert row["components"]["volume"]["measured"] is False
    assert "volume non misurato" in row["reason"]


def test_scan_market_stale_flags_and_blocks_entry() -> None:
    frame = _find_rule_frame("R1_TREND_UP")
    old_end = NOW - timedelta(days=30)
    old = frame.copy()
    old["date"] = pd.date_range(end=old_end.date(), periods=len(frame), freq="D", tz="UTC")
    cfg = _cfg()
    row = scanner51.scan_market(
        _inst("STALE"), old, {}, cfg=cfg, antiloss_cfg=antiloss.AntiLossConfig(),
        antiloss_state=antiloss.AntiLossState(), now=NOW,
    )
    assert row["stale"] is True
    assert row["data_status"] == "dato fermo"
    assert row["entry_status"] == "scartato"
    assert row["blocked_by"] == "stale_data"
    assert "limite" in row["blocked_reason"]
    crypto = _inst("OLDCRYPTO", provider="coinbase", kind="crypto")
    row_crypto = scanner51.scan_market(
        crypto, old, {}, cfg=cfg, antiloss_cfg=antiloss.AntiLossConfig(),
        antiloss_state=antiloss.AntiLossState(), now=NOW,
    )
    assert row_crypto["blocked_by"] == "stale_data"


def test_scan_market_coherence_blocks_each_anti_loss_rule() -> None:
    frame = _find_rule_frame("R1_TREND_UP")
    folder_end = frame["date"].iloc[-1] + timedelta(days=1)
    now = folder_end.to_pydatetime() + timedelta(hours=1)
    # Cost filter blocked: cost threshold huge.
    cost_cfg = antiloss.AntiLossConfig(commission_roundtrip_pct=80.0, cost_multiple=5.0)
    row_cost = scanner51.scan_market(
        _inst(), frame, {}, cfg=_cfg(), antiloss_cfg=cost_cfg,
        antiloss_state=antiloss.AntiLossState(), now=now,
    )
    assert row_cost["entry_status"] == "scartato"
    assert row_cost["blocked_by"] == "cost_filter"
    assert row_cost["cost_ok"] is False
    # Regime filter blocked: thresholds impossible.
    regime_cfg = antiloss.AntiLossConfig(regime_min_adx=100.0, regime_min_range_pct=99.0)
    row_regime = scanner51.scan_market(
        _inst(), frame, {}, cfg=_cfg(), antiloss_cfg=regime_cfg,
        antiloss_state=antiloss.AntiLossState(), now=now,
    )
    assert row_regime["entry_status"] == "scartato"
    assert row_regime["blocked_by"] == "regime_filter"
    # Portfolio stop active.
    stopped = antiloss.AntiLossState(
        portfolio_stop_active=True, portfolio_stop_reason="STOP DI PORTAFOGLIO: test",
        last_equity=900.0,
    )
    row_stop = scanner51.scan_market(
        _inst(), frame, {}, cfg=_cfg(), antiloss_cfg=antiloss.AntiLossConfig(),
        antiloss_state=stopped, now=now,
    )
    assert row_stop["entry_status"] == "scartato"
    assert row_stop["blocked_by"] == "portfolio_stop"
    assert row_stop["anti_loss"]["blocked_by"] == "portfolio_stop"
    # With all rules off except sizing, it becomes valid (tests switches too).
    loose = antiloss.AntiLossConfig(
        cost_filter_enabled=False, regime_filter_enabled=False,
        portfolio_stop_enabled=False, loss_streak_enabled=False,
    )
    row_ok = scanner51.scan_market(
        _inst(), frame, {}, cfg=_cfg(), antiloss_cfg=loose,
        antiloss_state=stopped, now=now,
    )
    assert row_ok["entry_status"] == "ingresso valido"


def test_scan_universe_counts_and_sorting_with_synthetic_meta() -> None:
    frames = {
        "AAA": _find_rule_frame("R1_TREND_UP"),
        "BBB": _sine_frame(n=240, drift=0.0, amp=0.0),
    }
    cfg = _cfg()
    cfg["instruments"] = [_inst("AAA"), _inst("BBB"), _inst("MISSING")]
    cfg["min_candles"] = 210
    meta = {
        "assets": {
            "AAA": {"ok": True, "price": 123.45, "price_at": NOW.isoformat(), "source": "fake"},
        },
        "sources": [{"provider": "yahoo", "label": "fake", "status": "ok", "ok": 2, "failed": 0, "cache": 0}],
    }
    report = scanner51.scan_universe(
        frames, meta, cfg, antiloss.AntiLossConfig(), antiloss.AntiLossState(),
        now=max(f["date"].iloc[-1].to_pydatetime() for f in frames.values()) + timedelta(days=1),
    )
    assert report["block"] == 51
    assert report["summary"]["mercati"] == 3
    assert report["summary"]["ingressi_validi"] == 1
    assert report["summary"]["non_misurato"] == 1
    rows = {r["asset"]: r for r in report["rows"]}
    assert rows["AAA"]["price"] == 123.45
    assert rows["MISSING"]["data_status"] == "dati mancanti"
    assert report["sources"][0]["label"] == "fake"
    assert report["rows"][0]["score"] is not None
    assert "data_period" in report
    md = scanner51.render_markdown51(report)
    assert "# Block 51" in md and "AAA" in md and "non misurato" in md
    # Missing meta sources are reconstructed from rows.
    report2 = scanner51.scan_universe(
        {"AAA": frames["AAA"]}, {}, cfg, antiloss.AntiLossConfig(),
        antiloss.AntiLossState(),
        now=frames["AAA"]["date"].iloc[-1].to_pydatetime() + timedelta(days=1),
    )
    assert report2["sources"]


# --------------------------------------------------------------- data fetch
def test_fetch_yahoo_parses_frame_and_quote() -> None:
    stamps = [int((NOW - timedelta(days=2 - i)).timestamp()) for i in range(2)]
    payload = {
        "chart": {
            "result": [
                {
                    "timestamp": stamps,
                    "meta": {
                        "regularMarketPrice": 105.5,
                        "regularMarketTime": int((NOW - timedelta(hours=1)).timestamp()),
                        "exchangeName": "NMS",
                    },
                    "indicators": {
                        "quote": [
                            {
                                "open": [100.0, 102.0], "high": [103.0, 107.0],
                                "low": [99.0, 101.0], "close": [102.0, 105.0],
                                "volume": [1000, 1500],
                            }
                        ]
                    },
                }
            ]
        }
    }
    http = _FakeHttp([_fake_response(payload)])
    frame, info = scanner51.fetch_yahoo_ohlcv(_inst("AAA"), session=http, end=NOW)
    assert len(frame) == 2 and list(frame.columns) == ["date", *scanner51.OHLCV_COLUMNS]
    assert info["price"] == 105.5
    assert info["price_at"].startswith("2026-12-15")
    assert "Yahoo" in info["quote_source"]
    assert "AAA" in http.calls[0] or "AAA" in http.calls[0].upper()
    with pytest.raises(RuntimeError, match="HTTP 503"):
        scanner51.fetch_yahoo_ohlcv(_inst("AAA"), session=_FakeHttp([_fake_response({}, 503)]), end=NOW)
    with pytest.raises(RuntimeError, match="empty response"):
        scanner51.fetch_yahoo_ohlcv(_inst("AAA"), session=_FakeHttp([_fake_response({"chart": {"result": []}})]), end=NOW)
    no_meta = {"chart": {"result": [{"timestamp": stamps, "indicators": {"quote": [{"close": [1.0, 2.0], "open": [1, 1], "high": [1, 2], "low": [1, 1], "volume": [1, 1]}]}}]}}
    frame2, info2 = scanner51.fetch_yahoo_ohlcv(_inst("AAA"), session=_FakeHttp([_fake_response(no_meta)]), end=NOW)
    assert info2["price"] == 2.0 and len(frame2) == 2


def test_fetch_coinbase_uses_candles_and_ticker_with_fallback(monkeypatch) -> None:
    frame = _sine_frame(n=3)
    monkeypatch.setattr(scanner51, "coinbase_ohlc", lambda *a, **k: frame)
    ticker = {"price": "45000.5", "time": "2026-12-15T11:00:00Z"}
    http = _FakeHttp([_fake_response(ticker)])
    out, info = scanner51.fetch_coinbase_ohlcv(
        _inst("BTC", provider="coinbase", kind="crypto"), session=http, end=NOW
    )
    assert len(out) == 3 and info["price"] == 45000.5
    assert info["price_at"].startswith("2026-12-15T11:00")
    http_fail = _FakeHttp([_fake_response({}, 500)])
    out2, info2 = scanner51.fetch_coinbase_ohlcv(
        _inst("BTC", provider="coinbase", kind="crypto"), session=http_fail, end=NOW
    )
    assert info2["price"] == pytest.approx(float(frame["close"].iloc[-1]))
    monkeypatch.setattr(scanner51, "coinbase_ohlc", lambda *a, **k: pd.DataFrame())
    with pytest.raises(RuntimeError, match="no candles"):
        scanner51.fetch_coinbase_ohlcv(_inst("BTC", provider="coinbase", kind="crypto"), session=http, end=NOW)


def test_refresh_data_ok_fallback_cache_failure_and_sources(tmp_path: Path, monkeypatch) -> None:
    cfg = _cfg()
    cfg["instruments"] = [
        _inst("OK"), _inst("CACHE"), _inst("DOWN"),
    ]
    frame = _sine_frame(n=30)
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    scanner51._write_cache_csv(cache_dir / "CACHE.csv", frame)
    calls: list[str] = []

    def fake_fetch(inst, session=None, start=None, end=None):
        calls.append(inst["symbol"])
        if inst["symbol"] == "OK":
            return frame.copy(), {"price": 111.0, "price_at": NOW.isoformat(), "quote_source": "fake"}
        raise RuntimeError("HTTP 429")

    monkeypatch.setattr(scanner51, "fetch_instrument", fake_fetch)
    meta = scanner51.refresh_data(cfg, cache_dir=cache_dir, meta_path=cache_dir / "meta.json", now=NOW)
    assets = meta["assets"]
    assert assets["OK"]["ok"] is True and assets["OK"]["price"] == 111.0
    assert assets["CACHE"]["ok"] is False and assets["CACHE"]["fallback_cache"] is True
    assert assets["CACHE"]["source_status"] == "fonte giu: uso cache"
    assert assets["CACHE"]["price"] is not None
    assert assets["DOWN"]["ok"] is False and assets["DOWN"]["fallback_cache"] is False
    assert assets["DOWN"]["source_status"] == "fonte giu"
    yahoo = next(s for s in meta["sources"] if s["provider"] == "yahoo")
    assert yahoo["ok"] == 1 and yahoo["failed"] == 2 and yahoo["cache"] == 1
    assert yahoo["status"] == "degradata"
    assert (cache_dir / "OK.csv").exists()
    saved_meta = scanner51.load_meta(cache_dir / "meta.json")
    assert saved_meta["assets"]["OK"]["ok"] is True
    # All failed -> status giu
    def all_fail(inst, **kwargs):
        raise RuntimeError("down")
    monkeypatch.setattr(scanner51, "fetch_instrument", all_fail)
    cfg2 = _cfg()
    cfg2["instruments"] = [_inst("Z")]
    meta2 = scanner51.refresh_data(cfg2, cache_dir=tmp_path / "empty", meta_path=tmp_path / "empty/meta.json", now=NOW)
    assert meta2["sources"][0]["status"] == "giu"


def test_cache_loaders_handle_corrupt_files(tmp_path: Path) -> None:
    cfg = _cfg()
    cfg["instruments"] = [_inst("A"), _inst("B")]
    path = tmp_path / "A.csv"
    scanner51._write_cache_csv(path, _sine_frame(n=10))
    (tmp_path / "B.csv").write_text("not,a,valid\ncsv", encoding="utf-8")
    frames = scanner51.load_frames(cfg, cache_dir=tmp_path)
    assert "A" in frames and "B" not in frames
    assert scanner51._read_cache_csv(tmp_path / "missing.csv") is None
    (tmp_path / "empty.csv").write_text("", encoding="utf-8")
    assert scanner51._read_cache_csv(tmp_path / "empty.csv") is None
    meta = tmp_path / "meta.json"
    meta.write_text("{bad", encoding="utf-8")
    assert scanner51.load_meta(meta) == {"assets": {}, "sources": []}
    meta.write_text("[]", encoding="utf-8")
    assert scanner51.load_meta(meta) == {"assets": {}, "sources": []}


def test_closed_frame_drops_in_progress_bar_and_handles_empty() -> None:
    frame = _sine_frame(n=5, end=NOW)
    assert len(scanner51.closed_frame(frame, now=NOW)) == 4
    assert scanner51.closed_frame(pd.DataFrame(), now=NOW).empty
    old = frame.copy()
    old["date"] = old["date"] - pd.Timedelta(days=5)
    assert len(scanner51.closed_frame(old, now=NOW)) == 5
    assert scanner51.has_ohlcv(frame) is True
    assert scanner51.has_ohlcv(frame[["date", "close"]]) is False
    assert scanner51.has_ohlcv(None) is False


# ------------------------------------------------------------------ runtime
def _write_three_cache(tmp_path: Path) -> tuple[dict, Path]:
    cfg = _cfg()
    cfg["instruments"] = [
        _inst("AAA"), _inst("BBB"), _inst("CCC", kind="crypto", provider="coinbase"),
    ]
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    frames = {"AAA": _find_rule_frame("R1_TREND_UP"), "BBB": _sine_frame(n=230),
              "CCC": _find_rule_frame("R3_TREND_DOWN")}
    for sym, frame in frames.items():
        scanner51._write_cache_csv(cache_dir / f"{sym}.csv", frame)
    cfg_path = tmp_path / "cfg.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    return cfg, cache_dir


def test_run_and_store_writes_report_latest_and_history(tmp_path: Path) -> None:
    cfg, cache_dir = _write_three_cache(tmp_path)
    cfg_path = tmp_path / "cfg.json"
    report_json = tmp_path / "reports/block51.json"
    report_md = tmp_path / "reports/block51.md"
    runtime = tmp_path / "runtime"
    kwargs = {
        "cached_only": True, "refresh": False, "config_path": cfg_path,
        "cache_dir": cache_dir, "report_json": report_json, "report_md": report_md,
        "runtime_dir": runtime, "now": NOW,
    }
    rep = scanner51.run_and_store51(**kwargs)
    assert rep["data_mode"] == "cache" and rep["summary"]["mercati"] == 3
    assert report_json.exists() and report_md.exists()
    assert (runtime / "latest.json").exists()
    rep2 = scanner51.run_and_store51(**kwargs)
    lines = (runtime / "history.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert json.loads(lines[-1])["markets"] == 3
    loaded = scanner51.load_latest51(report_json, runtime / "latest.json", runtime / "history.jsonl")
    assert loaded["available"] is True
    assert loaded["runtime_history_count"] == 2
    assert loaded["source_file"].endswith("latest.json")
    # Corrupt latest falls back to the report file.
    (runtime / "latest.json").write_text("{bad", encoding="utf-8")
    fallback = scanner51.load_latest51(report_json, runtime / "latest.json", runtime / "history.jsonl")
    assert fallback["available"] is True
    assert fallback["source_file"].endswith("block51.json")
    missing = scanner51.load_latest51(tmp_path / "no.json", tmp_path / "no-latest.json", runtime / "none.jsonl")
    assert missing["available"] is False and "scan51" in missing["reason"]
    assert scanner51.load_runtime_history(tmp_path / "none.jsonl") == []
    hist = tmp_path / "h.jsonl"
    hist.write_text('{"x":1}\nnot-json\n{"y":2}\n', encoding="utf-8")
    assert scanner51.load_runtime_history(hist) == [{"x": 1}, {"y": 2}]
    assert rep2["runtime_history_count"] == 2


def test_ensure_fresh_auto_force_failure_and_lock(tmp_path: Path, monkeypatch) -> None:
    cfg_path = tmp_path / "cfg.json"
    cfg_path.write_text(json.dumps(_cfg()), encoding="utf-8")
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    report_json = tmp_path / "report.json"
    old = {"available": True, "generated_at": (NOW - timedelta(hours=2)).isoformat(), "rows": [], "summary": {}}
    report_json.write_text(json.dumps(old), encoding="utf-8")
    # auto with fresh report does nothing.
    fresh = {**old, "generated_at": NOW.isoformat()}
    report_json.write_text(json.dumps(fresh), encoding="utf-8")
    out_fresh = scanner51.ensure_fresh51(
        auto=True, config_path=cfg_path, report_json=report_json,
        runtime_dir=runtime, now=NOW,
    )
    assert out_fresh["generated_at"] == NOW.isoformat()
    # auto with old report triggers run_and_store51 (monkeypatched, no network).
    report_json.write_text(json.dumps(old), encoding="utf-8")
    called = []
    def fake_run(**kwargs):
        called.append(kwargs)
        return {**old, "generated_at": NOW.isoformat(), "refreshed": True}
    monkeypatch.setattr(scanner51, "run_and_store51", fake_run)
    out_auto = scanner51.ensure_fresh51(
        auto=True, config_path=cfg_path, report_json=report_json,
        runtime_dir=runtime, now=NOW,
    )
    assert out_auto["refreshed"] is True and len(called) == 1
    # force triggers even when fresh.
    called.clear()
    out_force = scanner51.ensure_fresh51(
        auto=False, force=True, config_path=cfg_path, report_json=report_json,
        runtime_dir=runtime, now=NOW,
    )
    assert out_force["refreshed"] is True and len(called) == 1
    # failure keeps the last good run visible and declares the error.
    def boom(**kwargs):
        raise RuntimeError("network down")
    monkeypatch.setattr(scanner51, "run_and_store51", boom)
    out_err = scanner51.ensure_fresh51(
        auto=False, force=True, config_path=cfg_path, report_json=report_json,
        runtime_dir=runtime, now=NOW,
    )
    assert out_err["available"] is True
    assert "RuntimeError: network down" in out_err["refresh_error"]
    # A second force while the lock is held returns the current payload.
    assert scanner51._REFRESH_LOCK.acquire(blocking=False)
    try:
        held = scanner51.ensure_fresh51(
            auto=False, force=True, config_path=cfg_path, report_json=report_json,
            runtime_dir=runtime, now=NOW,
        )
        assert held.get("available") is True and "refresh_error" not in held
    finally:
        scanner51._REFRESH_LOCK.release()


# ------------------------------------------------------------- pages and cli
def test_dashboard_page_has_block51_scanner_controls() -> None:
    page = dashboard.PAGE
    for needle in (
        "Scanner (Block 51)", "scan51-q", "scan51-direction", "scan51-sort",
        "scan51-valid", "scan51-cost", "scan51-refresh", "scan51-sources",
        "scan51-cards", "scan51-runs", "Solo ingressi validi",
        "Solo mercati che passano il costo", "s51HistoryTable",
        "s51Detail", "loadScanner51", "/api/scanner51", "data-scan-sort", "aria-sort",
        "non misurato", "componenti",
    ):
        assert needle in page, needle
    assert 'id="scanner"' in page and 'id="scanner-host"' in page


def test_site_block51_section_real_report_and_synthetic_non_misurato(monkeypatch) -> None:
    section = site_generator.render_block51_section()
    assert "Scanner Block 51" in section
    assert "29 mercati" in section
    assert "Coinbase Exchange" in section and "Yahoo Finance" in section
    assert "V" in section and "KO" in section
    assert "non misurato" in section
    assert "https://" not in section and "http://" not in section
    assert "Forza del trend" in section and "ADX 14" in section
    assert "Ultimi 30" in section
    assert "nessun segnale" in section
    assert "Esito storico" in section
    synthetic = {
        "available": True, "generated_at": NOW.isoformat(), "data_mode": "cache",
        "summary": {"mercati": 1, "ingressi_validi": 0, "scartati": 0, "punteggio_medio": None,
                    "copertura_punteggio_pct": 0},
        "data_period": {"first": None, "last": None},
        "sources": [{"provider": "yahoo", "label": "fonte test", "status": "giu", "ok": 0,
                     "failed": 1, "cache": 0}],
        "rules": [{"id": "R1_TREND_UP", "label": "R1 test", "direction_label": "rialzista",
                   "description": "test"}],
        "history": {"R1_TREND_UP": {"label": "R1 test", "windows": {
            "30": {"measured": False, "reason": "non misurato: servono 30"},
            "60": {"measured": False, "reason": "non misurato: servono 60"},
            "100": {"measured": False, "reason": "non misurato: servono 100"}}}},
        "config": {"score_formula": "formula test"},
        "rows": [{
            "asset": "AAA", "name": "Asset", "kind": "azione", "source": "fonte test",
            "price": None, "currency": "USD", "price_at": None, "change_pct": None,
            "signal": "non misurato", "rule": "nessuna", "rule_label": "Dato non misurato",
            "reason": "non misurato: dati mancanti", "score": None, "components": {},
            "entry_status": "non misurato", "rule_history": None, "blocked_rule_label": None,
        }, {
            "asset": "BBB", "name": "Asset B", "kind": "crypto", "source": "fonte test",
            "price": 1.0, "currency": "USD", "price_at": NOW.isoformat(), "change_pct": 0.0,
            "signal": "rialzista", "rule": "R1_TREND_UP", "rule_label": "R1 test",
            "reason": "RSI 60", "score": 70.0, "components": {},
            "entry_status": "ingresso valido", "rule_history": None, "blocked_rule_label": None,
        }, {
            "asset": "CCC", "name": "Asset C", "kind": "crypto", "source": "fonte test",
            "price": 1.0, "currency": "USD", "price_at": NOW.isoformat(), "change_pct": 0.0,
            "signal": "rialzista", "rule": "R1_TREND_UP", "rule_label": "R1 test",
            "reason": "RSI 60", "score": 70.0, "components": {},
            "entry_status": "scartato", "rule_history": None, "blocked_rule_label": "Regola 4 - filtro di regime",
        }],
    }
    monkeypatch.setattr(site_generator, "_block51_report", lambda: synthetic)
    html = site_generator.render_block51_section()
    assert "non misurato" in html
    assert "AAA" in html and "BBB" in html and "CCC" in html
    assert "ingresso valido" in html and "scartato" in html
    assert "Regola 4 - filtro di regime" in html
    assert "https://" not in html


def test_cli_scan51_cached_and_json(tmp_path: Path, monkeypatch, capsys) -> None:
    fake = {
        "summary": {"mercati": 3, "ingressi_validi": 1, "scartati": 1, "nessun_segnale": 1,
                    "non_misurato": 0, "punteggio_medio": 50.0},
        "rows": [{"asset": "AAA", "signal": "rialzista", "rule": "R1_TREND_UP", "score": 70.0,
                  "entry_status": "ingresso valido", "price": 1.0, "price_at": "2026-12-15",
                  "reason": "RSI 60"}],
        "generated_at": NOW.isoformat(), "data_mode": "cache",
    }
    captured = {}
    def fake_run(**kwargs):
        captured.update(kwargs)
        return fake
    monkeypatch.setattr(scanner51, "run_and_store51", fake_run)
    args = SimpleNamespace(cached=True, no_refresh=False, config=None, json=False)
    cli.scan51_cmd(args)
    assert captured["cached_only"] is True and captured["refresh"] is False
    out = capsys.readouterr().out
    assert "scanner Block 51: 3 mercati" in out and "AAA" in out
    args_json = SimpleNamespace(cached=False, no_refresh=True, config=None, json=True)
    cli.scan51_cmd(args_json)
    assert json.loads(capsys.readouterr().out)["summary"]["mercati"] == 3
