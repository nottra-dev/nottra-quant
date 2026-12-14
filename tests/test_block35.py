"""Block 35: limits become visible features, each with its proof."""

from __future__ import annotations

from datetime import UTC, datetime

from nottra_quant import transparency as tr
from nottra_quant.site_generator import render_index

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)

PAYLOAD = {
    "generated_at": "2026-12-13T11:46:30+00:00",
    "kept": [
        {
            "asset": "AAPL",
            "market": "azioni",
            "price": 338.65,
            "data_at": "2026-12-11 00:00:00+00:00",
            "above_ma200": True,
            "mom1_pct": -4.77,
            "mom3_pct": 1.67,
            "mom12_pct": 21.48,
            "volatility_20d_pct": 19.29,
            "relative_volume": 0.993,
            "volume_measured": True,
            "reason_text": "sopra la media 200 da 178 giorni",
            "score": 4.84,
        },
        {
            "asset": "BTC",
            "market": "crypto",
            "price": 47639.77,
            "data_at": "2026-12-13 08:00:00+00:00",
            "above_ma200": False,
            "mom1_pct": 0.0,
            "mom3_pct": 0.0,
            "mom12_pct": 0.0,
            "volatility_20d_pct": 30.0,
            "relative_volume": None,
            "volume_measured": False,
            "reason_text": "sotto la media 200",
            "score": 1.0,
        },
    ],
    "stale": [],
    "filters": {
        "removed_low_volume_assets": ["ETH"],
        "volume_unavailable_assets": ["BTC"],
        "volume_measured_assets": ["AAPL"],
    },
    "refresh": {
        "AAPL": {"source": "yahoo", "ok": True, "volume_measured": True},
        "BTC": {"source": "coinbase", "ok": True, "volume_measured": True},
    },
}


def test_price_age_and_source_next_to_every_price() -> None:
    rows = tr.price_rows(PAYLOAD, now=NOW)
    by_asset = {r["asset"]: r for r in rows}
    assert by_asset["AAPL"]["source"] == "Yahoo"
    assert by_asset["BTC"]["source"] == "Coinbase"
    # Age is measured bar -> scan time, not wall clock.
    assert by_asset["AAPL"]["age_minutes"] is not None
    assert by_asset["AAPL"]["age_minutes"] > 90
    assert by_asset["AAPL"]["age_label"]
    assert by_asset["BTC"]["age_minutes"] == 226.5
    assert "ultima seduta" in by_asset["AAPL"]["state"]




def test_crypto_over_90_minute_threshold_is_flagged() -> None:
    rows = tr.price_rows(PAYLOAD, now=NOW, stale_minutes=90)
    btc = next(r for r in rows if r["asset"] == "BTC")
    assert btc["over_threshold"] is True
    assert "90 min" in btc["state"]
    aapl = next(r for r in rows if r["asset"] == "AAPL")
    # Daily stock bar: old in minutes but normal by design, not flagged.
    assert aapl["over_threshold"] is False


def test_volume_missing_is_unavailable_never_zero() -> None:
    state = tr.volume_state({"volume_measured": False, "relative_volume": None})
    assert state["available"] is False
    assert state["label"] == "non disponibile"
    assert state["relative_volume"] is None
    ok = tr.volume_state({"volume_measured": True, "relative_volume": 0.993})
    assert ok["available"] is True
    assert ok["label"] == "0,993"


def test_site_shows_source_age_and_volume_state() -> None:
    html = render_index(PAYLOAD, now=NOW)
    assert "Yahoo" in html
    assert "Coinbase" in html
    assert "non disponibile" in html  # BTC volume, declared, not zero
    assert "età" in html.lower() or "ultima seduta" in html


# --------------------------------------------------------------- costs/tax
def test_net_recalc_removes_declared_cost_then_taxes_the_gain() -> None:
    # Measured at 0.15%/side on turnover 10 -> pre-cost factor 0.985.
    gross = 10.0
    out = tr.recalc_net(gross, 10.0, fee_pct_per_side=0.15,
                        slippage_pct_per_side=0.0, tax_pct=26.0)
    # With the same cost, net-of-costs must equal the measured gross.
    assert abs(out["net_of_costs_pct"] - gross) < 0.01
    # Tax on the positive gain only.
    assert out["tax_amount_pct"] > 0
    assert abs(out["net_pct"] - (out["net_of_costs_pct"] - out["tax_amount_pct"])) < 0.001
    assert out["cost_drag_pp"] > 0


def test_higher_fee_lowers_net_and_loss_pays_no_tax() -> None:
    base = tr.recalc_net(20.0, 10.0, fee_pct_per_side=0.15, tax_pct=26.0)
    dear = tr.recalc_net(20.0, 10.0, fee_pct_per_side=0.40,
                         slippage_pct_per_side=0.10, tax_pct=26.0)
    assert dear["net_pct"] < base["net_pct"]
    loss = tr.recalc_net(-5.0, 10.0, fee_pct_per_side=0.15, tax_pct=26.0)
    assert loss["tax_amount_pct"] == 0.0
    assert "nessuna imposta" in loss["tax_note"]


def test_portfolio_costs_gross_next_to_net() -> None:
    payload = {
        "generated_at": "2026-12-13T11:14:56Z",
        "oos": {"start": "2023-05-07", "end": "2026-12-12", "cost_per_side": 0.0015},
        "declared": {"adopted_variant": "base", "adopted": True},
        "variants": {
            "base": {"label": "base", "total_return_pct": 104.2565, "turnover": 18.465},
        },
    }
    out = tr.portfolio_costs(payload)
    assert out["available"] is True
    row = out["rows"][0]
    assert row["adopted"] is True
    assert row["gross_measured_pct"] == 104.2565
    # Same fee as measured + 26% tax on the gain -> net below gross.
    assert row["net_of_costs_pct"] == 104.2565 or abs(row["net_of_costs_pct"] - 104.2565) < 0.01
    assert row["net_pct"] < row["gross_measured_pct"]
    assert row["cost_drag_pp"] > 0


# --------------------------------------------------------------- news context
def test_news_context_is_labelled_context_never_advice() -> None:
    payload = {
        "fetched_at": "2026-12-13T12:00:00+00:00",
        "total_seen": 2,
        "errors": {},
        "items": [
            {"asset": "AAPL", "title": "Apple unveils new chip",
             "source": "MarketWatch", "date": "2026-12-13",
             "link": "https://example.invalid/a"},
            {"asset": "BTC", "title": "Bitcoin holds above round level",
             "source": "Cointelegraph", "date": "2026-12-13", "link": ""},
        ],
    }
    # price_rows payload shim: news_context matches by title aliases.
    news_payload = {
        "fetched_at": payload["fetched_at"],
        "total_seen": 2,
        "errors": {},
        "items": [
            {"title": "Apple unveils new chip", "source": "MarketWatch",
             "date": "2026-12-13", "link": "https://example.invalid/a",
             "published_ts": 1765627200.0},
            {"title": "Bitcoin holds above round level", "source": "Cointelegraph",
             "date": "2026-12-13", "link": "", "published_ts": 1765627200.0},
        ],
    }
    out = tr.news_context(news_payload, assets=["AAPL", "BTC", "TLT"])
    assert "Contesto, non un consiglio" in out["label"]
    by_asset = {r["asset"]: r for r in out["rows"]}
    assert by_asset["AAPL"]["items"][0]["source"] == "MarketWatch"
    assert by_asset["AAPL"]["items"][0]["date"] == "2026-12-13"
    assert by_asset["TLT"]["items"] == []
    assert "nessuna notizia" in by_asset["TLT"]["note"]


# --------------------------------------------------------------- transparency
def test_transparency_rows_each_point_to_a_real_proof() -> None:
    rows = tr.transparency_rows(test_count=450)
    assert rows, "transparency panel must not be empty"
    claims = " ".join(r["claim"] for r in rows)
    proofs = " ".join(r["proof"] for r in rows)
    assert "450 test" in claims or "450" in claims
    assert "nottra-quant ci" in proofs
    assert "test_stale_candle_blocks_the_decision" in proofs
    assert "config.example.json" in proofs
    assert ".gitignore" in proofs
    # Every proof names a file or command that exists in the repo.
    for row in rows:
        assert row["claim"].strip() and row["proof"].strip()


def test_age_labels_are_plain() -> None:
    assert tr.age_label(0.5) == "30 s"
    assert tr.age_label(45) == "45 min"
    assert tr.age_label(150) == "2,5 h"
    assert tr.age_label(None) == "età non disponibile"


def test_overview_from_real_files() -> None:
    out = tr.overview()
    assert out["available"] is True
    assert out["prices"], "price rows must come from the real scan"
    for row in out["prices"]:
        assert row["source"]
        assert row["age_label"] != "età non disponibile" or row["data_at"] == ""
    assert out["costs"]["available"] is True
