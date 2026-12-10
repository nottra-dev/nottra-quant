"""Data pipeline: integrity checks and the public Coinbase reader."""

from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest

from nottra_quant.data import (
    buy_and_hold_return,
    check_integrity,
    coinbase_ohlc,
    coinbase_product,
)

START = datetime(2024, 1, 1, tzinfo=UTC)


def frame(hours: int = 5) -> pd.DataFrame:
    rows = []
    for i in range(hours):
        rows.append(
            {
                "date": START + timedelta(hours=i),
                "open": 100.0 + i,
                "high": 101.0 + i,
                "low": 99.0 + i,
                "close": 100.5 + i,
                "volume": 10.0,
            }
        )
    return pd.DataFrame(rows)


def test_clean_data_passes():
    report = check_integrity(frame(), "1h", source="test", pair="BTC/USDT")
    assert report.ok
    assert report.candles == 5
    assert report.expected_candles == 5
    assert report.missing_candles == 0
    assert report.issues == []


def test_duplicate_is_reported():
    df = pd.concat([frame(), frame().iloc[[2]]], ignore_index=True)
    report = check_integrity(df, "1h")
    assert not report.ok
    assert any(i.kind == "duplicate" for i in report.issues)


def test_gap_is_reported():
    df = frame().drop(index=2).reset_index(drop=True)
    report = check_integrity(df, "1h")
    assert not report.ok
    assert report.missing_candles == 1
    assert any(i.kind == "missing_candles" for i in report.issues)


def test_unordered_data_is_reported():
    df = frame().iloc[[1, 0, 2, 3, 4]].reset_index(drop=True)
    report = check_integrity(df, "1h")
    assert not report.ok
    assert any(i.kind == "order" for i in report.issues)


def test_invalid_prices_are_reported():
    df = frame()
    df.loc[1, "high"] = 1.0  # high below low
    df.loc[2, "close"] = -5.0
    df.loc[3, "volume"] = float("nan")
    report = check_integrity(df, "1h")
    kinds = {i.kind for i in report.issues}
    assert "invalid_range" in kinds
    assert "invalid_value" in kinds


def test_empty_data_fails():
    report = check_integrity(frame().iloc[0:0], "1h")
    assert not report.ok
    assert report.candles == 0


def test_coinbase_product_mapping():
    assert coinbase_product("BTC/USDT") == "BTC-USDT"
    assert coinbase_product("eth/usd") == "ETH-USD"


def _row(ts: datetime, price: float) -> list:
    return [int(ts.timestamp()), price - 1, price + 1, price, price + 0.5, 12.0]


def test_coinbase_reader_pages_and_orders_rows():
    class FakeResponse:
        def __init__(self, rows):
            self.rows = rows

        def raise_for_status(self):
            return None

        def json(self):
            return self.rows

    class FakeSession:
        def __init__(self):
            self.calls = []

        def get(self, url, params=None, timeout=None):
            self.calls.append((url, params))
            start = datetime.fromisoformat(params["start"])
            end = datetime.fromisoformat(params["end"])
            # One candle every hour, newest first, for the requested window.
            rows = []
            cursor = end - timedelta(hours=1)
            while cursor >= start:
                rows.append(_row(cursor, 100 + (cursor - START).total_seconds() / 3600))
                cursor -= timedelta(hours=1)
            rows.reverse()
            return FakeResponse(rows)

    session = FakeSession()
    start = datetime(2024, 1, 1, tzinfo=UTC)
    end = datetime(2024, 2, 15, tzinfo=UTC)  # 1080 hours -> 4 pages
    df = coinbase_ohlc("BTC/USDT", "1h", start, end, session=session, pause=0)
    assert len(session.calls) == 4
    assert session.calls[0][0].endswith("/products/BTC-USDT/candles")
    assert session.calls[0][1]["granularity"] == 3600
    assert df["date"].is_monotonic_increasing
    assert not df["date"].duplicated().any()
    assert len(df) > 1000


def test_coinbase_reader_with_no_rows_is_empty():
    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return []

    class FakeSession:
        def get(self, url, params=None, timeout=None):
            return FakeResponse()

    df = coinbase_ohlc(
        "ETH/USDT", "1h", START, START + timedelta(hours=5), session=FakeSession(), pause=0
    )
    assert df.empty


def test_buy_and_hold_return_applies_fees():
    df = pd.DataFrame(
        [
            {"date": START, "open": 100.0, "high": 101, "low": 99, "close": 100, "volume": 1},
            {
                "date": START + timedelta(hours=1),
                "open": 110.0,
                "high": 111,
                "low": 109,
                "close": 110.0,
                "volume": 1,
            },
        ]
    )
    expected = (110 * 0.999) / (100 * 1.001) - 1
    assert buy_and_hold_return(df) == pytest.approx(expected)
