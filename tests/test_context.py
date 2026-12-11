"""Context sources: parsers, fallbacks, statuses, honest 'non disponibile'."""


import pytest

from nottra_quant import context

NO_SLEEP = lambda seconds: None  # noqa: E731


def test_fear_greed_parses_the_newest_value():
    payload = {
        "data": [
            {"value": "42", "value_classification": "Fear", "timestamp": "1735689600"},
            {"value": "50", "value_classification": "Neutral", "timestamp": "1735603200"},
        ]
    }
    result = context.fear_greed(fetcher=lambda url, timeout=6.0: payload, sleep=NO_SLEEP)
    assert result["available"] is True
    assert result["status"] == "ok"
    assert result["value"]["value"] == 42
    assert result["value"]["classification"] == "Fear"
    assert result["fetched_at"]
    assert result["latency_ms"] >= 0


def test_fear_greed_down_stays_down_with_the_reason():
    def dead(url, timeout=6.0):
        raise TimeoutError("no network")

    result = context.fear_greed(fetcher=dead, sleep=NO_SLEEP)
    assert result["available"] is False
    assert result["status"] == "caduta"
    assert "TimeoutError" in result["errors"]["alternative.me"]
    assert result["attempts"] == 3


def test_slow_source_is_marked_in_ritardo():
    assert context.source_status(True, 100) == "ok"
    assert context.source_status(True, 9000) == "in ritardo"
    assert context.source_status(False, 1) == "caduta"


def test_global_market_reads_coingecko_fields():
    payload = {
        "data": {
            "market_cap_percentage": {"btc": 54.1, "eth": 10.2},
            "total_market_cap": {"usd": 1_735_000_000_000},
            "updated_at": 1735689600,
        }
    }
    result = context.global_market(fetcher=lambda url, timeout=6.0: payload, sleep=NO_SLEEP)
    assert result["available"] is True
    assert result["value"]["source"] == "coingecko"
    assert result["value"]["btc_dominance_pct"] == pytest.approx(54.1)
    assert result["value"]["total_market_cap_usd"] == 1_735_000_000_000


def test_global_market_falls_back_to_coinlore():
    def fetch(url, timeout=6.0):
        if "coingecko" in url:
            raise ConnectionError("coingecko down")
        return [{"btc_d": "55.09", "eth_d": "10.42", "total_mcap": 1_690_000_000_000}]

    result = context.global_market(fetcher=fetch, sleep=NO_SLEEP)
    assert result["available"] is True
    assert result["value"]["source"] == "coinlore (fallback)"
    assert result["value"]["btc_dominance_pct"] == pytest.approx(55.09)
    assert "coingecko" in result["errors"]


def test_global_market_both_down_says_non_disponibile():
    def dead(url, timeout=6.0):
        raise TimeoutError("down")

    result = context.global_market(fetcher=dead, sleep=NO_SLEEP)
    assert result["available"] is False
    assert result["status"] == "caduta"
    assert set(result["errors"]) == {"coingecko", "coinlore"}


def test_global_market_missing_fields_move_to_the_reserve():
    def fetch(url, timeout=6.0):
        if "coingecko" in url:
            return {"data": {"market_cap_percentage": {}, "total_market_cap": {}}}
        return [{"btc_d": "55.0", "eth_d": "10.0", "total_mcap": 100}]

    result = context.global_market(fetcher=fetch, sleep=NO_SLEEP)
    assert result["available"] is True
    assert result["value"]["source"] == "coinlore (fallback)"
    assert "fields missing" in result["errors"]["coingecko"]


def test_derivatives_reads_bybit_ticker():
    payload = {
        "retCode": 0,
        "result": {
            "list": [
                {
                    "symbol": "BTCUSDT",
                    "fundingRate": "0.0001",
                    "openInterest": "68804.356",
                    "openInterestValue": "3219795477.07",
                    "timestamp": "1797006000000",
                }
            ]
        },
    }
    result = context.derivatives(fetcher=lambda url, timeout=6.0: payload, sleep=NO_SLEEP)
    assert result["available"] is True
    assert result["value"]["source"] == "bybit"
    assert result["value"]["funding_rate"] == "0.0001"
    assert result["value"]["open_interest_usd"] == "3219795477.07"


def test_derivatives_fall_back_to_binance_without_inventing_usd():
    def fetch(url, timeout=6.0):
        if "bybit" in url:
            raise ConnectionError("bybit down")
        if "premiumIndex" in url:
            return {"symbol": "BTCUSDT", "lastFundingRate": "0.00000134", "time": 1797006130000}
        return {"symbol": "BTCUSDT", "openInterest": "109314.986", "time": 1797006128003}

    result = context.derivatives(fetcher=fetch, sleep=NO_SLEEP)
    assert result["available"] is True
    assert result["value"]["source"] == "binance futures (fallback)"
    assert result["value"]["funding_rate"] == "0.00000134"
    assert result["value"]["open_interest_contracts"] == "109314.986"
    # Binance does not expose a USD open-interest field: it stays empty.
    assert result["value"]["open_interest_usd"] is None


def test_derivatives_both_down_stays_visible():
    def dead(url, timeout=6.0):
        raise TimeoutError("down")

    result = context.derivatives(fetcher=dead, sleep=NO_SLEEP)
    assert result["available"] is False
    assert result["status"] == "caduta"
    assert "bybit" in result["errors"]
    assert "binance futures" in result["errors"]


def test_history_is_oldest_first_and_complete():
    payload = {
        "data": [
            {"value": "42", "value_classification": "Fear", "timestamp": "1735689600"},
            {"value": "50", "value_classification": "Neutral", "timestamp": "1735603200"},
        ]
    }
    rows = context.fear_greed_history(fetcher=lambda url, timeout=15.0: payload, sleep=NO_SLEEP)
    assert [row["value"] for row in rows] == [50, 42]
    assert rows[0]["date"].startswith("2024-12-31")


def test_context_overview_has_three_sources_with_status():
    payload = {
        "data": [{"value": "7", "value_classification": "Extreme Fear", "timestamp": "1735689600"}]
    }
    overview = context.context_overview(
        fetcher=lambda url, timeout=6.0: payload, sleep=NO_SLEEP
    )
    assert len(overview["sources"]) == 3
    first = overview["sources"][0]
    assert first["name"] == "Fear & Greed Index"
    for source in overview["sources"]:
        assert source["status"] in ("ok", "in ritardo", "caduta")
        assert "fetched_at" in source
        assert "latency_ms" in source


def test_net_retry_waits_longer_each_time():
    waits: list[float] = []
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise TimeoutError("try again")
        return "ok"

    from nottra_quant.net import fetch_with_retry

    assert fetch_with_retry(flaky, attempts=3, base_delay=0.5, sleep=waits.append) == "ok"
    assert waits == [0.5, 1.0]
    assert calls["n"] == 3


def test_net_retry_gives_up_after_the_cap():
    from nottra_quant.net import fetch_with_retry

    calls = {"n": 0}

    def dead():
        calls["n"] += 1
        raise TimeoutError("dead")

    with pytest.raises(TimeoutError):
        fetch_with_retry(dead, attempts=2, base_delay=0.1, sleep=lambda s: None)
    assert calls["n"] == 2
