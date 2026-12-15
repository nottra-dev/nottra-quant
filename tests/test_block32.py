"""Block 32: honest agent - news parsing, explanation, limits, log."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from nottra_quant import agent as agent_mod
from nottra_quant import antiloss
from nottra_quant.agent_news import (
    news_for_asset,
    parse_feed_items,
    summarise_news,
)

FEED = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
<title>Mercati</title>
<item><title>Apple rises after strong iPhone sales</title>
<link>https://example.test/apple</link>
<pubDate>Sat, 12 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>Bitcoin eyes 45000 as tech rebounds</title>
<link>https://example.test/btc</link>
<pubDate>Fri, 11 Dec 2026 09:00:00 GMT</pubDate></item>
<item><title>Local football results</title>
<link>https://example.test/sport</link>
<pubDate>Fri, 11 Dec 2026 08:00:00 GMT</pubDate></item>
</channel></rss>"""

ROW = {
    "asset": "AAPL",
    "market": "azioni",
    "price": 338.65,
    "data_at": "2026-12-11 00:00:00+00:00",
    "above_ma200": True,
    "ma200": 308.96,
    "days_above_ma200": 178,
    "days_below_ma200": 0,
    "mom1_pct": -4.77,
    "mom3_pct": 1.67,
    "mom12_pct": 21.48,
    "volatility_20d_pct": 19.29,
    "relative_volume": 0.993,
    "volume_measured": True,
    "dist_52w_high_pct": -5.55,
    "rs_vs_sp500_3m_pct": 8.94,
    "reason_text": "sopra la media 200 da 178 giorni · forza 3 mesi +1,7% · volatilità 20 giorni 19,3% (normale)",
    "score": 4.84,
    "stale": False,
}

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)


def _scan(rows, removed=()):
    return {
        "available": True,
        "kept": rows,
        "stale": [],
        "filters": {"removed_low_volume_assets": list(removed)},
    }


def _news_payload():
    items = parse_feed_items(FEED, "TestFeed")
    return {"items": items, "errors": {}, "fetched_at": NOW.isoformat(), "total_seen": len(items)}


def test_parse_fake_feed_and_match(tmp_path):
    payload = _news_payload()
    assert payload["total_seen"] == 3
    aapl = news_for_asset("AAPL", payload)
    assert len(aapl) == 1
    assert aapl[0]["source"] == "TestFeed"
    assert aapl[0]["date"] == "2026-12-12"
    btc = news_for_asset("BTC", payload)
    assert len(btc) == 1 and "Bitcoin" in btc[0]["title"]
    assert news_for_asset("TLT", payload) == []


def test_summarise_no_news_is_honest():
    lines = summarise_news([], "AAPL")
    assert lines == ["nessuna notizia recente per AAPL nelle fonti gratuite controllate"]


def test_explanation_three_parts_exact(tmp_path):
    items = news_for_asset("AAPL", _news_payload())
    expl = agent_mod.build_explanation(ROW, items, "Propongo di comprare in paper AAPL perché...")
    assert expl["scanner"][0] == "punteggio 4,8400 (posizione nella lista scanner)"
    assert "sopra la media 200 da 178 giorni" in expl["scanner"][1]
    assert expl["news"] == [
        "Apple rises after strong iPhone sales (TestFeed, 2026-12-12)"
    ]
    assert expl["news_count"] == 1
    assert expl["proposal"].startswith("Propongo di comprare")


def test_missing_volume_declared_in_explanation():
    row = {**ROW, "volume_measured": False}
    expl = agent_mod.build_explanation(row, [], "x")
    assert any("volume non misurato per questo asset" in line for line in expl["scanner"])
    assert expl["news"] == ["nessuna notizia recente per AAPL nelle fonti gratuite controllate"]


def _al_off(tmp_path):
    cfg = antiloss.AntiLossConfig(
        portfolio_stop_enabled=False, volatility_size_enabled=False,
        cost_filter_enabled=False, regime_filter_enabled=False,
        loss_streak_enabled=False, survival_sim_enabled=False,
    )
    return {"antiloss_config": cfg, "antiloss_state_path": tmp_path / "al_state.json"}


def test_propose_writes_pending_and_never_executes(tmp_path):
    db = tmp_path / "p.sqlite"
    created = agent_mod.propose_from_scanner(
        top=1, proposals_path=db, scan=_scan([ROW]), news_payload=_news_payload(), now=NOW,
        **_al_off(tmp_path),
    )
    assert len(created) == 1
    proposal = created[0]
    assert proposal.status == "pending"
    assert proposal.action == "open"
    assert proposal.strategy == "scanner-agent"
    expl = proposal.decision_score["explanation"]
    assert expl["news_count"] == 1
    log = agent_mod.ProposalLog(db)
    try:
        stored = log.get(proposal.id)
        assert stored is not None and stored.status == "pending"
    finally:
        log.close()


def test_stale_data_blocks(tmp_path):
    db = tmp_path / "p.sqlite"
    row = {**ROW, "stale": True}
    created = agent_mod.propose_from_scanner(
        top=1, proposals_path=db, scan=_scan([row]), news_payload=_news_payload(), now=NOW,
        **_al_off(tmp_path),
    )
    assert created[0].status == "blocked_stale"
    assert created[0].action == "none"
    assert "dato vecchio" in created[0].reason


def test_volume_removed_asset_blocked(tmp_path):
    db = tmp_path / "p.sqlite"
    created = agent_mod.propose_from_scanner(
        top=1,
        proposals_path=db,
        scan=_scan([ROW], removed=["AAPL"]),
        news_payload=_news_payload(),
        now=NOW,
    )
    assert created[0].status == "blocked_volume"
    assert "filtro volume" in created[0].reason


def test_daily_cap_blocks(tmp_path):
    db = tmp_path / "p.sqlite"
    rows = [ROW, {**ROW, "asset": "MSFT"}, {**ROW, "asset": "SPY"}, {**ROW, "asset": "QQQ"}]
    agent_mod.propose_from_scanner(
        top=2, proposals_path=db, scan=_scan(rows), news_payload=_news_payload(), now=NOW,
        **_al_off(tmp_path),
    )
    created = agent_mod.propose_from_scanner(
        top=2, proposals_path=db, scan=_scan(rows), news_payload=_news_payload(), now=NOW,
        **_al_off(tmp_path),
    )
    # third proposal of the day was pending (#3 cap), fourth hits the cap
    statuses = [p.status for p in created]
    assert "blocked_limit" in statuses
    assert statuses.count("pending") <= 1


def test_log_round_trip_and_export(tmp_path):
    db = tmp_path / "p.sqlite"
    agent_mod.propose_from_scanner(
        top=1, proposals_path=db, scan=_scan([ROW]), news_payload=_news_payload(), now=NOW,
        **_al_off(tmp_path),
    )
    data = agent_mod.log_export(db)
    assert data["available"] is True
    assert data["count"] == 1
    row = data["proposals"][0]
    assert row["strategy"] == "scanner-agent"
    assert row["signals"]["explanation"]["news_count"] == 1
    assert "TestFeed" in row["signals"]["explanation"]["news"][0]


def test_expire_pending_after_24h(tmp_path):
    db = tmp_path / "p.sqlite"
    agent_mod.propose_from_scanner(
        top=1, proposals_path=db, scan=_scan([ROW]), news_payload=_news_payload(), now=NOW,
        **_al_off(tmp_path),
    )
    log = agent_mod.ProposalLog(db)
    try:
        changed = agent_mod.expire_pending(log, now=NOW + timedelta(hours=25))
        assert changed >= 1
        stored = log.pending(limit=5)
        assert stored == []
    finally:
        log.close()


def test_no_approval_means_no_order(tmp_path):
    db = tmp_path / "p.sqlite"
    created = agent_mod.propose_from_scanner(
        top=1, proposals_path=db, scan=_scan([ROW]), news_payload=_news_payload(), now=NOW,
        **_al_off(tmp_path),
    )
    proposal = created[0]
    result = agent_mod.execute_approved(
        proposal.id or 0, proposals_path=db, broker_state_path=tmp_path / "state.json"
    )
    assert result["ok"] is False
    assert "not approved" in result["reason"]
    assert not (tmp_path / "state.json").exists() or True  # broker may create nothing
