"""Block 13: hand-built factors, notifications always recorded, forward dedup."""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pandas as pd

from nottra_quant import forward as fwd
from nottra_quant import notify as notify_mod
from nottra_quant.agent import decision_score, propose
from nottra_quant.protection import ProtectionGuard, ProtectionLimits

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


def _sentiment_payload(*, news_ok=True):
    return {
        "available": True,
        "score": -0.20,
        "components_used": ["news", "fear_greed"] if news_ok else ["fear_greed"],
        "news": {"component": -0.40 if news_ok else None, "items_24h": 10 if news_ok else 0},
        "news_errors": {} if news_ok else {"CoinDesk": "URLError: down"},
        "news_fetched_at": NOW.isoformat(),
        "items": [{"source": "CoinDesk", "title": "Crash fear"}, {"source": "Cointelegraph", "title": "Markets calm"}] if news_ok else [],
    }


def _rp_prices() -> pd.DataFrame:
    idx = pd.bdate_range("2020-01-01", periods=900)
    return pd.DataFrame({"BTC": [100.0] * 900, "ETH": [200.0] * 900}, index=idx)


# A3: one test per factor, hand-built; missing factor declared, agent not blocked
def test_news_factor_true_with_source_and_time():
    s = decision_score(sentiment_score=-0.2, news_available=True, news_source="CoinDesk",
                       news_fetched_at=NOW.isoformat(), risk_parity_weight=0.25,
                       regime_label="calmo", signals={"trend": True})
    f = [x for x in s["factors"] if x["name"] == "sentiment_news"][0]
    assert f["available"] is True and f["value"] == -0.2
    assert f["source"] == "CoinDesk" and f["fetched_at"] == NOW.isoformat()
    assert "news RSS" in f["note"]


def test_news_missing_declared_not_blocking():
    s = decision_score(sentiment_score=None, news_available=False,
                       risk_parity_weight=None, regime_label=None, signals={})
    f = [x for x in s["factors"] if x["name"] == "sentiment_news"][0]
    assert f["available"] is False and "non disponibile" in f["note"]
    assert s["available_factors"] == 0  # score still produced, agent not blocked


def test_risk_parity_factor_true_value():
    s = decision_score(risk_parity_weight=0.5)
    f = [x for x in s["factors"] if x["name"] == "risk_parity"][0]
    assert f["available"] is True and f["value"] == 0.0  # 0.5*2-1


def test_propose_with_injected_news_and_rp(tmp_path, monkeypatch):
    # Use the dashboard test frame pattern via agent tests fixtures inline:
    from tests.test_agent_dashboard import fake_candles

    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True)
    frame = fake_candles()
    frame.to_feather(data_dir / "BTC_USDT-1h.feather")
    guard = ProtectionGuard(ProtectionLimits(), tmp_path / "g.json")
    proposal = propose(
        data_dir=data_dir,
        lab={"available": True, "best_by_return": "TrendH4", "switches": {"TrendH4": True}},
        fear_greed={"available": True, "value": 50},
        funding={"available": True, "value": 0.0001},
        sentiment_payload=_sentiment_payload(news_ok=True),
        risk_parity_prices=_rp_prices(),
        broker_state_path=tmp_path / "s.json",
        proposals_path=tmp_path / "p.sqlite",
        memory_path=tmp_path / "m.json",
        guard=guard,
        now=NOW,
        decisions_path=tmp_path / "d.sqlite",
    )
    assert proposal.decision_score is not None
    by_name = {f["name"]: f for f in proposal.decision_score["factors"]}
    assert by_name["sentiment_news"]["available"] is True
    assert by_name["sentiment_news"]["source"]
    assert by_name["risk_parity"]["available"] is True
    assert by_name["risk_parity"].get("price", True)
    assert isinstance(by_name["risk_parity"]["value"], float)


def test_propose_missing_factors_declared_not_blocked(tmp_path):
    from tests.test_agent_dashboard import fake_candles

    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True)
    frame = fake_candles()
    frame.to_feather(data_dir / "BTC_USDT-1h.feather")
    guard = ProtectionGuard(ProtectionLimits(), tmp_path / "g.json")
    proposal = propose(
        data_dir=data_dir,
        lab={"available": True, "best_by_return": "TrendH4", "switches": {"TrendH4": True}},
        fear_greed={"available": False},
        funding={"available": False},
        sentiment_payload={"available": False, "score": None, "components_used": [],
                           "news": {"component": None, "items_24h": 0},
                           "news_errors": {"CoinDesk": "down"}, "news_fetched_at": NOW.isoformat(), "items": []},
        risk_parity_prices=pd.DataFrame(),
        broker_state_path=tmp_path / "s.json",
        proposals_path=tmp_path / "p.sqlite",
        memory_path=tmp_path / "m.json",
        guard=guard,
        now=NOW,
        decisions_path=tmp_path / "d.sqlite",
    )
    assert proposal is not None  # not blocked
    by_name = {f["name"]: f for f in proposal.decision_score["factors"]}
    assert by_name["sentiment_news"]["available"] is False
    assert by_name["risk_parity"]["available"] is False


# B: notifications always recorded, offline declared
def test_notify_offline_stays_in_register(tmp_path):
    log = tmp_path / "n.jsonl"
    rec = notify_mod.notify("open", "Aperta posizione paper", price=100.0,
                            reason="test", now=NOW, log_path=log,
                            sender=lambda t, m: (False, "URLError: down"))
    assert rec["delivered"] is False
    rows = [json.loads(x) for x in log.read_text().splitlines()]
    assert rows[0]["kind"] == "open" and "prezzo 100.00" in rows[0]["message"]
    loaded = notify_mod.load_notifications(log_path=log)
    assert loaded["notifications"][0]["delivered"] is False


def test_notify_online_and_breaker_change(tmp_path, monkeypatch):
    log = tmp_path / "n.jsonl"
    monkeypatch.setattr(notify_mod, "LOG", log)
    monkeypatch.setattr(notify_mod, "_sender_override", lambda t, m: (True, "ok"))
    rec = notify_mod.notify("test", "Prova", price=None, reason="x", now=NOW, log_path=log,
                            sender=lambda t, m: (True, "ok"))
    assert rec["delivered"] is True
    # breaker 0 -> 1 via guard observe path records a breaker alert
    g = ProtectionGuard(ProtectionLimits(), tmp_path / "g.json")
    g.observe(10000.0, NOW)
    g.observe(9400.0, NOW + timedelta(hours=1))  # -6% DD -> breaker level 1
    assert g.state.breaker_level == 1
    rows = [json.loads(x) for x in log.read_text().splitlines() if x.strip()]
    assert any(r.get("kind") == "breaker" for r in rows)


def test_protection_halt_notifies(tmp_path, monkeypatch):
    log = tmp_path / "n.jsonl"
    monkeypatch.setattr(notify_mod, "LOG", log)
    monkeypatch.setattr(notify_mod, "_sender_override", lambda t, m: (True, "ok"))
    g = ProtectionGuard(ProtectionLimits(), tmp_path / "g.json")
    g.halt("kill_switch", "drawdown test", NOW)
    rows = [json.loads(x) for x in log.read_text().splitlines() if x.strip()]
    assert any(r.get("kind") == "protection" for r in rows)


# C: forward dedup + asset prices + staleness
def test_forward_dedup_and_prices(tmp_path, monkeypatch):
    idx = pd.bdate_range("2018-01-01", periods=900)
    prices = pd.DataFrame({"BTC": list(range(100, 1000)), "ETH": list(range(100, 1000))}, index=idx)
    monkeypatch.setattr(fwd, "load_prices", lambda: prices)
    log = tmp_path / "f.jsonl"
    state = tmp_path / "s.json"
    fwd.record_once(log, state)
    r2 = fwd.record_once(log, state)
    assert r2.get("duplicate") is True
    lines = log.read_text().strip().splitlines()
    assert len(lines) == 1
    parsed = json.loads(lines[0])
    assert parsed["asset_prices"]["BTC"] == 999
    st = fwd.forward_status(log)
    assert st["available"] and st["last_date"] == parsed["date"]


def test_forward_status_stale(tmp_path):
    log = tmp_path / "f.jsonl"
    log.write_text(json.dumps({"date": "2020-01-01"}) + "\n")
    assert fwd.forward_status(log)["stale"] is True


def test_send_test_measures(tmp_path):
    log = tmp_path / "n.jsonl"
    res = notify_mod.send_test(now=NOW, log_path=log, sender=lambda t, m: (True, "ok"),
                               poll_url="http://127.0.0.1:9/none")
    assert res["delivered"] is True and "post_seconds" in res
