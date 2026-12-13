"""Block 26: strategy lab — catalog complete, gate works, numbers real."""
from __future__ import annotations

from nottra_quant import strategy_lab as lab


def test_catalog_complete_and_declared() -> None:
    assert len(lab.CATALOG) >= 20
    ids = [s.sid for s in lab.CATALOG]
    assert len(set(ids)) == len(ids), "duplicate strategy ids"
    for s in lab.CATALOG:
        assert s.description and len(s.description) >= 20
        assert callable(s.fn)
    assert lab.REFERENCE_ID in ids


def test_gate_rejects_invented_loser() -> None:
    # Sharpe below the reference -> rejected on gate (a).
    assert "sharpe_non_batte_riferimento" in lab.gate_reasons(0.10, 0.50, 5.0, 5.0)
    # None Sharpe -> rejected.
    assert "sharpe_non_batte_riferimento" in lab.gate_reasons(None, 0.50, 5.0, 5.0)
    # Negative at 0.30%/side -> rejected on gate (b).
    assert "negativa_a_costi_030" in lab.gate_reasons(0.90, 0.50, -1.0, 5.0)
    # Collapse in the prior window -> rejected on gate (c).
    assert "crollo_periodo_prova" in lab.gate_reasons(0.90, 0.50, 5.0, -45.0)
    # A winner on all three gates passes.
    assert lab.gate_reasons(0.90, 0.50, 5.0, 5.0) == []


def test_every_strategy_produces_results() -> None:
    prices = lab.load_prices()
    rows = lab.evaluate(prices)
    assert len(rows) == len(lab.CATALOG)
    for r in rows:
        assert r["oos"]["total_return_pct"] is not None, r["id"]
        assert r["prior"]["total_return_pct"] is not None, r["id"]
        assert r["oos_turnover"] >= 0
        assert r["verdict"] in ("ammessa", "scartata")
        if r["admitted"]:
            assert not r["reasons"]
        else:
            assert r["reasons"], r["id"]
    # Sorted by out-of-sample Sharpe, best first (None last).
    sharpes = [r["oos"]["sharpe"] for r in rows if r["oos"]["sharpe"] is not None]
    assert sharpes == sorted(sharpes, reverse=True)
    # The reference is measured like the others and never admitted as a winner.
    ref = next(r for r in rows if r["id"] == lab.REFERENCE_ID)
    assert ref["oos"]["sharpe"] is not None
    assert not ref["admitted"]
    # Cash stays flat and is discarded by the gate (no Sharpe, no return).
    cash = next(r for r in rows if r["id"] == "cash")
    assert cash["oos"]["total_return_pct"] == 0.0
    assert not cash["admitted"]


def test_lab_writes_table(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(lab, "LAB_MD", tmp_path / "block26-lab.md")
    monkeypatch.setattr(lab, "LAB_JSON", tmp_path / "block26-lab.json")
    payload = lab.run_lab()
    assert (tmp_path / "block26-lab.md").exists()
    assert (tmp_path / "block26-lab.json").exists()
    assert payload["strategies"]
    text = (tmp_path / "block26-lab.md").read_text(encoding="utf-8")
    assert "ammessa" in text and "scartata" in text
