"""Blocco 68: modello offline, AI online per le spiegazioni, consenso nell'agente."""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import nottra_quant.ai_model as ai_model
import nottra_quant.ai_online as ai_online
import nottra_quant.autonomous as auto
from nottra_quant.autonomous import (
    AutonomousAgent,
    AutonomousConfig,
    consensus_decision,
    daily_signals,
)

TS = "2026-12-24T10:00:00+00:00"
FAKE_KEY = "fake-key-block68-1234567890"


def _write(path: Path, payload: dict) -> Path:
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _make_agent(tmp_path: Path, cfg: dict, mode: str = "paper") -> AutonomousAgent:
    config_path = tmp_path / "config.json"
    _write(config_path, {"paper_only": True, "starting_capital": 10000.0, **cfg})
    mode_path = tmp_path / "paper.json"
    _write(mode_path, {"mode": mode, "dry_run": mode != "live"})
    return AutonomousAgent(
        config_path=config_path,
        state_path=tmp_path / "state.json",
        account_path=tmp_path / "account.json",
        decisions_path=tmp_path / "decisions.jsonl",
        mode_config_path=mode_path,
    )


# ---------- AI online (Gemini, piano gratuito) ----------


def test_ai_online_without_key_works_and_says_unavailable(tmp_path, monkeypatch):
    monkeypatch.delenv(ai_online.ENV_KEY, raising=False)
    cfg = tmp_path / "ai.local.json"
    _write(cfg, {"provider": "gemini", "api_key": ""})
    out = ai_online.explain_proposal({"asset": "BTC"}, [{"title": "t", "source": "Fonte", "date": "2026-12-24"}],
                                     config_path=cfg)
    assert out["available"] is False
    assert out["text"].startswith("Spiegazione non disponibile")
    assert out["sources"][0]["source"] == "Fonte"
    assert "chiave" in out["reason"]


def test_ai_online_never_leaks_key(tmp_path):
    cfg = _write(tmp_path / "ai.local.json", {"provider": "gemini", "api_key": FAKE_KEY})
    st = ai_online.status(cfg)
    assert st["key_present"] is True
    assert FAKE_KEY not in json.dumps(st)

    def fake_post(url, key, payload, timeout):
        assert key == FAKE_KEY
        assert FAKE_KEY not in url
        return {"candidates": [{"content": {"parts": [{"text": "Spiegazione con fonte e data."}]}}]}

    out = ai_online.explain_proposal(
        {"asset": "BTC"}, [{"title": "Titolo", "source": "Reuters", "date": "2026-12-24"}],
        config_path=cfg, post_fn=fake_post,
    )
    assert out["available"] is True
    assert "Spiegazione con fonte" in out["text"]
    assert any("Reuters" in c and "2026-12-24" in c for c in out["citations"])
    assert FAKE_KEY not in json.dumps(out)


def test_ai_online_error_is_declared_not_invented(tmp_path):
    cfg = _write(tmp_path / "ai.local.json", {"provider": "gemini", "api_key": FAKE_KEY})

    def failing_post(url, key, payload, timeout):
        raise OSError("rete assente")

    out = ai_online.explain_proposal({"asset": "BTC"}, [], config_path=cfg, post_fn=failing_post)
    assert out["available"] is False
    assert out["text"].startswith("Spiegazione non disponibile")
    assert FAKE_KEY not in json.dumps(out)


# ---------- Modello offline: nessun dato futuro ----------


def _synthetic_df(rows: int = 420, seed: int = 0) -> pd.DataFrame:
    rng = np.random.RandomState(seed)
    start = date(2020, 1, 1)
    close = 100 * np.cumprod(1 + rng.normal(0.0005, 0.02, rows))
    high = close * (1 + rng.uniform(0.001, 0.02, rows))
    low = close * (1 - rng.uniform(0.001, 0.02, rows))
    open_ = close * (1 + rng.normal(0, 0.005, rows))
    vol = rng.uniform(1e5, 1e6, rows)
    dates = [(start + timedelta(days=i)).isoformat() for i in range(rows)]
    return pd.DataFrame({
        "date": dates, "d": dates, "open": open_, "high": high, "low": low,
        "close": close, "volume": vol,
    })


def test_features_do_not_use_future_rows():
    df = _synthetic_df()
    base = ai_model.features_for_df(df)
    changed = df.copy()
    cut = 300
    changed.loc[cut:, ["open", "high", "low", "close"]] = changed.loc[cut:, ["open", "high", "low", "close"]] * 3.0
    other = ai_model.features_for_df(changed)
    cols = list(ai_model.FEATURES)
    pd.testing.assert_frame_equal(base.iloc[:cut][cols], other.iloc[:cut][cols])


def test_walk_forward_past_scores_unchanged_by_future_data():
    parts = []
    for m in range(8):
        df = _synthetic_df(rows=320, seed=m)
        f = ai_model.features_for_df(df)
        f["market"] = f"M{m}"
        parts.append(f)
    dataset = pd.concat(parts, ignore_index=True)
    scores_a = ai_model.walk_forward_scores(dataset, retrain_every=20, min_train_rows=300)
    scored_dates = sorted(scores_a["date"].unique().tolist())
    assert len(scored_dates) > 10
    cut_date = scored_dates[len(scored_dates) // 2]
    future = dataset["date"] > cut_date
    changed = dataset.copy()
    changed.loc[future, "close"] = changed.loc[future, "close"] * 4.0
    changed.loc[future, "fwd_ret"] = changed.loc[future, "fwd_ret"] + 0.5
    scores_b = ai_model.walk_forward_scores(changed, retrain_every=20, min_train_rows=300)
    a = scores_a[scores_a["date"] <= cut_date].sort_values(["market", "date"]).reset_index(drop=True)
    b = scores_b[scores_b["date"] <= cut_date].sort_values(["market", "date"]).reset_index(drop=True)
    assert len(a) > 0
    assert np.allclose(a["score"].to_numpy(), b["score"].to_numpy())


# ---------- Consenso nell'agente autonomo ----------


def test_consensus_decision_cases():
    action, reason, weighed = consensus_decision(True, None, 0.0, enabled=False)
    assert action == "buy" and weighed == "regole" and "spento" in reason

    action, reason, weighed = consensus_decision(True, 0.02, 0.0, enabled=True)
    assert action == "buy" and weighed == "regole e modello"

    action, reason, weighed = consensus_decision(True, -0.02, 0.0, enabled=True)
    assert action == "hold" and weighed == "modello AI" and "contrario" in reason

    action, reason, weighed = consensus_decision(True, None, 0.0, enabled=True)
    assert action == "hold" and weighed == "nessuno" and "non disponibile" in reason

    action, reason, weighed = consensus_decision(False, 0.05, 0.0, enabled=True)
    assert action == "hold" and weighed == "regole"


def test_project_config_keeps_model_off_by_default():
    cfg = auto.load_config(Path("configs/autonomous.json"))
    assert cfg.ai_enabled is False
    assert cfg.ai_threshold == 0.0
    assert cfg.ai_model_path == "paper/ai_model.joblib"
    assert "NON batte" in cfg.ai_reason


def _breakout_csv(tmp_path: Path, name: str = "AAA") -> Path:
    rows = ["date,open,high,low,close,volume"]
    start = date.today() - timedelta(days=39)
    close = 100.0
    for i in range(39):
        d = (start + timedelta(days=i)).isoformat() + "T00:00:00Z"
        rows.append(f"{d},{close},{close + 1},{close - 1},{close},1000")
    d = (start + timedelta(days=39)).isoformat() + "T00:00:00Z"
    rows.append(f"{d},105,121,104,120,1000")
    path = tmp_path / f"{name}.csv"
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return path


def test_daily_signals_model_off_uses_rules_only(tmp_path):
    _breakout_csv(tmp_path)
    cfg = AutonomousConfig(ai_enabled=False)
    sig, _ = daily_signals(tmp_path, cfg)
    assert sig["AAA"]["action"] == "buy"
    assert sig["AAA"]["numbers"]["pesato"] == "regole"
    assert sig["AAA"]["numbers"]["modello_ai"] == "spento"
    assert "modello AI spento" in sig["AAA"]["reason"]


def test_daily_signals_model_on_needs_consensus(tmp_path, monkeypatch):
    _breakout_csv(tmp_path)
    monkeypatch.setattr(ai_model, "load_model", lambda path=None: {"model": object()})
    cfg = AutonomousConfig(ai_enabled=True, ai_threshold=0.0,
                           ai_model_path="paper/ai_model.joblib")

    monkeypatch.setattr(ai_model, "score_latest", lambda df, model: 0.03)
    sig, _ = daily_signals(tmp_path, cfg)
    assert sig["AAA"]["action"] == "buy"
    assert sig["AAA"]["numbers"]["pesato"] == "regole e modello"
    assert sig["AAA"]["numbers"]["modello_ai"] == pytest.approx(0.03)

    monkeypatch.setattr(ai_model, "score_latest", lambda df, model: -0.01)
    sig2, _ = daily_signals(tmp_path, cfg)
    assert sig2["AAA"]["action"] == "hold"
    assert sig2["AAA"]["numbers"]["pesato"] == "modello AI"
    assert "contrario" in sig2["AAA"]["reason"]


def test_daily_signals_model_on_but_missing_blocks_new_entries(tmp_path, monkeypatch):
    _breakout_csv(tmp_path)
    monkeypatch.setattr(ai_model, "load_model", lambda path=None: None)
    cfg = AutonomousConfig(ai_enabled=True, ai_model_path="paper/missing.joblib")
    sig, _ = daily_signals(tmp_path, cfg)
    assert sig["AAA"]["action"] == "hold"
    assert sig["AAA"]["numbers"]["pesato"] == "nessuno"
    assert "modello AI non disponibile" in sig["AAA"]["reason"]


def test_status_and_dashboard_report_ai_model(tmp_path):
    agent = _make_agent(tmp_path, {"ai_model": {"enabled": False, "threshold": 0.0,
                                               "path": "paper/missing-test.joblib", "reason": "test"}})
    st = agent.status()
    assert st["ai_model"]["enabled"] is False
    assert st["ai_model"]["threshold"] == 0.0
    assert st["ai_model"]["available"] is False
    assert "spento" in st["ai_model"]["note"].lower()
    html = (Path("nottra_quant") / "dashboard_v63.py").read_text(encoding="utf-8")
    assert "modello AI" in html
    assert "ai_model" in html


def test_enabled_agent_records_who_weighed(tmp_path):
    agent = _make_agent(tmp_path, {"max_positions": 2, "ai_model": {"enabled": False}})
    agent.start(TS)
    signals = {"AAA": {"action": "buy", "reason": "rottura; modello AI spento (nessun consenso richiesto): decide la regola",
                       "numbers": {"pesato": "regole", "modello_ai": "spento"}}}
    agent.cycle(signals, {"AAA": 100.0}, TS)
    opened = [d for d in agent.state["decisions"] if d["action"] == "apri"]
    assert opened
    assert opened[0]["numbers"]["pesato"] == "regole"
    assert "modello AI spento" in opened[0]["reason"]
