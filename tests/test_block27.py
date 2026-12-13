"""Block 27: data sources with fall-over — fake sources, no real keys.

A fake primary answering HTTP 429 must fall over to the second source;
a source that never answers (timeout) must fall over too; when every
source is down the result is DataUnavailable ("dati non disponibili")
and no price is invented. A missing key is probed as "chiave assente"
and skipped in the chain. No real key appears anywhere.
"""
from __future__ import annotations

import pandas as pd
import pytest
import requests

from nottra_quant import data_sources as ds


class FakeResp:
    def __init__(self, status_code: int = 200, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


class FakeSession:
    """Routes by URL fragment; a route value of 'raise' simulates a timeout."""

    def __init__(self, routes: dict[str, object]):
        self.routes = routes
        self.calls: list[str] = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append(url)
        for key, value in self.routes.items():
            if key in url:
                if value == "raise":
                    raise requests.Timeout("timed out")
                return value
        raise AssertionError(f"unexpected url {url}")


def _frame(n: int = 3) -> pd.DataFrame:
    return pd.DataFrame({
        "date": pd.date_range("2026-12-10", periods=n, tz="UTC", freq="D"),
        "close": [100.0 + i for i in range(n)],
    })


def test_429_primary_falls_over_to_second() -> None:
    def primary(asset, session=None, start=None, end=None):
        raise ds.DataUnavailable("HTTP 429 rate limit")

    def second(asset, session=None, start=None, end=None):
        return _frame()

    chain = [("twelve_data", primary), ("finnhub", second)]
    res = ds.fetch_daily_close("SP500", keys={}, chain=chain)
    assert res["source"] == "finnhub"
    assert len(res["frame"]) == 3
    assert res["attempts"][0]["source"] == "twelve_data"
    assert res["attempts"][0]["ok"] is False
    assert "429" in res["attempts"][0]["error"]


def test_silent_source_falls_over() -> None:
    def silent(asset, session=None, start=None, end=None):
        raise requests.Timeout("timed out")

    def ok(asset, session=None, start=None, end=None):
        return _frame(2)

    res = ds.fetch_daily_close("SP500", keys={}, chain=[("yahoo", silent), ("coingecko", ok)])
    assert res["source"] == "coingecko"


def test_all_sources_down_declares_unavailable() -> None:
    def down(asset, session=None, start=None, end=None):
        raise ds.DataUnavailable("HTTP 503")

    def empty(asset, session=None, start=None, end=None):
        return ds._empty()

    chain = [("twelve_data", down), ("yahoo", down), ("coingecko", empty)]
    with pytest.raises(ds.DataUnavailable) as excinfo:
        ds.fetch_daily_close("BTC", keys={}, chain=chain)
    assert "dati non disponibili" in str(excinfo.value)


def test_missing_key_skipped_and_probed() -> None:
    keys = ds.load_keys(path=ds.Path(__file__).parent / "no_such_keys.json")
    assert keys == {}
    rows = ds.probe_sources(keys={})
    by_name = {r["source"]: r for r in rows}
    assert by_name["twelve_data"]["status"] == ds.STATUS_NO_KEY
    assert by_name["finnhub"]["status"] == ds.STATUS_NO_KEY
    chain_names = [n for n, _ in ds.source_chain("SP500", {})]
    assert "twelve_data" not in chain_names and "finnhub" not in chain_names
    assert chain_names[-1] == "yahoo"
    crypto_chain = [n for n, _ in ds.source_chain("BTC", {})]
    assert crypto_chain[-1] == "coingecko"


def test_429_over_http_falls_over() -> None:
    # Real fetch_twelvedata code path with a fake HTTP 429 session.
    session = FakeSession({"twelvedata": FakeResp(429)})
    with pytest.raises(ds.DataUnavailable) as excinfo:
        ds.fetch_twelvedata("SP500", "FAKEKEY", session=session)
    assert "429" in str(excinfo.value)
    assert "FAKEKEY" not in str(excinfo.value)


def test_key_never_in_errors_or_logs() -> None:
    secret = "SUPERSECRETKEY123"
    session = FakeSession({"twelvedata": FakeResp(500, {"status": "error"})})
    keys = {"twelve_data": secret}
    chain = ds.source_chain("SP500", keys)
    res_frame = None
    try:
        res = ds.fetch_daily_close("SP500", keys=keys, session=session,
                                   chain=[chain[0], ("yahoo", lambda a, s=None, st=None, en=None: _frame())])
        res_frame = res
    except ds.DataUnavailable:
        res_frame = None
    assert res_frame is not None and res_frame["source"] == "yahoo"
    for attempt in res_frame["attempts"]:
        assert secret not in str(attempt["error"])
    assert secret not in "\n".join(str(a) for a in res_frame["attempts"])
