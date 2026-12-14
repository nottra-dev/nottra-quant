"""Block 35: declared limits turned into visible features, with proof.

Every number here comes from a file that already exists (the Block 29
portfolio report, the Block 31 scanner report, the universe manifest)
or from the local config. Nothing is invented: a missing file says
"non disponibile" with the command that produces it.

- Price age: every scanner row already carries `data_at`; the age is
  measured against the scan time, not against the wall clock. The
  90-minute threshold is the existing protection limit
  (``configs/protection.json`` ``max_data_age_minutes``). Daily bars
  are judged in sessions by the scanner (Block 30): a stock close is
  one session old by design, so the panel says "ultima seduta" and
  only marks rows the scanner itself excluded as stale.
- Volume: the scanner already declares per asset whether the volume
  was measured. Missing volume is printed as "non disponibile",
  never as zero.
- Costs and tax: the Block 29 report was measured at a declared cost
  of 0.15% per side (``oos.cost_per_side``) on a declared turnover.
  The panel re-runs that arithmetic with the operator's fee,
  slippage and capital-gains tax, gross next to net. No new engine:
  the same formula the lab used, with the cost swapped.
- News: the Block 32 RSS agent already matches headlines to assets.
  The panel shows them as context only, with source and date, and
  never as a buy/sell signal.
- Transparency: two columns, claim and proof. A row is written only
  when the proof file or test exists on disk; the builder checks.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
SCANNER_JSON = REPORTS / "block31.json"
PORTFOLIO_JSON = REPORTS / "block29.json"
FORWARD_JSONL = REPORTS / "block11_forward.jsonl"
MANIFEST_JSON = ROOT / "user_data" / "universe" / "manifest.json"
PROTECTION_CONFIG = ROOT / "configs" / "protection.json"
PAPER_CONFIG = ROOT / "configs" / "paper.json"

SOURCE_LABELS = {
    "yahoo": "Yahoo",
    "twelve_data": "Twelve Data",
    "finnhub": "Finnhub",
    "coingecko": "CoinGecko",
    "coinbase": "Coinbase",
}

DEFAULT_FEE_PCT_PER_SIDE = 0.15
DEFAULT_SLIPPAGE_PCT_PER_SIDE = 0.0
DEFAULT_TAX_PCT = 26.0
VOLUME_UNAVAILABLE = "non disponibile"


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _parse_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def source_label(source: Any) -> str:
    """Human source name. An unknown source is declared, not hidden."""
    if not source:
        return "fonte non dichiarata"
    text = str(source).strip()
    return SOURCE_LABELS.get(text.lower(), text)


def max_data_age_minutes(config_path: Path | None = None) -> float:
    """The existing protection threshold, read from the real config."""
    path = Path(config_path) if config_path is not None else PROTECTION_CONFIG
    data = _read_json(path)
    if data:
        try:
            value = float(data.get("max_data_age_minutes"))
        except (TypeError, ValueError):
            value = 0.0
        if value > 0:
            return value
    return 90.0


def age_label(age_minutes: float | None) -> str:
    """Age in plain Italian: seconds, minutes, hours or days."""
    if age_minutes is None:
        return "età non disponibile"
    age_s = age_minutes * 60.0
    if age_s < 90:
        return f"{age_s:.0f} s"
    if age_minutes < 90:
        return f"{age_minutes:.0f} min"
    if age_minutes < 48 * 60:
        return f"{age_minutes / 60.0:.1f} h".replace(".", ",")
    return f"{age_minutes / (24 * 60):.1f} giorni".replace(".", ",")


def price_rows(
    payload: dict[str, Any],
    *,
    now: datetime | None = None,
    stale_minutes: float | None = None,
) -> list[dict[str, Any]]:
    """One row per asset actually in the scan: price, source, age.

    Age is measured from the bar time (`data_at`) to the scan time
    (`generated_at`), because the scan itself states when it ran.
    `now` only fills rows that carry no scan time. A row is flagged
    stale only when the scanner excluded it (`stale` list) or when
    its bar is older than the 90-minute threshold AND the asset is a
    crypto: daily stock closes are one session old by design, so the
    label says which session, not "old".
    """
    threshold = stale_minutes if stale_minutes is not None else max_data_age_minutes()
    generated = _parse_dt(payload.get("generated_at"))
    refresh = payload.get("refresh") or {}
    ref = now or generated or datetime.now(UTC)
    rows: list[dict[str, Any]] = []
    stale_assets = {str(r.get("asset")) for r in payload.get("stale") or []}
    for group in ("kept", "stale"):
        for row in payload.get(group) or []:
            asset = str(row.get("asset") or "")
            if not asset:
                continue
            bar_at = _parse_dt(row.get("data_at"))
            age_min = None
            if bar_at is not None:
                age_min = round(((generated or ref) - bar_at).total_seconds() / 60.0, 1)
                age_min = round(age_min, 1)
            source = (refresh.get(asset) or {}).get("source") if isinstance(refresh, dict) else None
            is_crypto = str(row.get("market") or "") == "crypto"
            scanner_stale = asset in stale_assets or bool(row.get("stale"))
            over_threshold = bool(
                is_crypto and age_min is not None and age_min > threshold
            )
            rows.append(
                {
                    "asset": asset,
                    "market": str(row.get("market") or ""),
                    "price": row.get("price"),
                    "source": source_label(source),
                    "source_raw": source,
                    "data_at": str(row.get("data_at") or ""),
                    "age_minutes": age_min,
                    "age_label": age_label(age_min),
                    "stale": bool(scanner_stale),
                    "over_threshold": over_threshold,
                    "state": (
                        "dato non aggiornato: escluso dal punteggio"
                        if scanner_stale
                        else (
                            f"crypto: dato oltre la soglia di {threshold:.0f} min"
                            if over_threshold
                            else "ultima seduta nella scansione"
                        )
                    ),
                }
            )
    rows.sort(key=lambda r: r["asset"])
    return rows


def volume_state(row: dict[str, Any]) -> dict[str, Any]:
    """Measured volume, or the declared unavailable state. Never zero."""
    measured = bool(row.get("volume_measured"))
    rel = row.get("relative_volume")
    if measured and rel is not None:
        return {
            "available": True,
            "relative_volume": rel,
            "label": f"{float(rel):.3f}".replace(".", ","),
            "note": "volume misurato dalla fonte della scansione",
        }
    return {
        "available": False,
        "relative_volume": None,
        "label": VOLUME_UNAVAILABLE,
        "note": "volume non disponibile: la fonte gratuita non lo ha dato per questo asset",
    }


def recalc_net(
    gross_return_pct: float,
    turnover: float,
    *,
    fee_pct_per_side: float = DEFAULT_FEE_PCT_PER_SIDE,
    slippage_pct_per_side: float = DEFAULT_SLIPPAGE_PCT_PER_SIDE,
    tax_pct: float = DEFAULT_TAX_PCT,
) -> dict[str, Any]:
    """Re-price one measured result at the operator's own costs.

    The Block 29 report was measured at 0.15% per side on the declared
    turnover (``run_strategy`` multiplies the equity by
    ``1 - turnover * cost_per_side`` at every rebalance). To change
    the cost honestly we undo that declared cost and apply the new
    one. Compounding at monthly rebalances is approximated by the
    same total-turnover formula the report declares; the panel says
    so in words.

    Tax: Italian capital-gains tax (default 26%) applies to the
    positive gain only, on the net-of-costs result. A loss pays no
    tax and the panel does not invent a tax credit.
    """
    fee = max(0.0, float(fee_pct_per_side or 0.0))
    slip = max(0.0, float(slippage_pct_per_side or 0.0))
    tax = min(100.0, max(0.0, float(tax_pct or 0.0)))
    turn = max(0.0, float(turnover or 0.0))
    gross = float(gross_return_pct)
    # Undo the declared 0.15%/side already inside the measured gross:
    # measured = pre_cost * (1 - turnover*0.0015) approx. per the engine.
    declared_factor = 1.0 - turn * (DEFAULT_FEE_PCT_PER_SIDE / 100.0)
    if declared_factor <= 0:
        declared_factor = 0.001  # degenerate declared input: do not divide by zero
    pre_cost_pct = ((100.0 + gross) / declared_factor - 100.0)
    new_cost_per_side = (fee + slip) / 100.0
    new_factor = 1.0 - turn * new_cost_per_side
    if new_factor < 0:
        new_factor = 0.0
    pre_tax_pct = (100.0 + pre_cost_pct) * new_factor - 100.0
    tax_amount_pct = pre_tax_pct * tax / 100.0 if pre_tax_pct > 0 else 0.0
    net_pct = pre_tax_pct - tax_amount_pct
    return {
        "gross_measured_pct": round(gross, 4),
        "pre_cost_reconstructed_pct": round(pre_cost_pct, 4),
        "declared_cost_pct_per_side": DEFAULT_FEE_PCT_PER_SIDE,
        "turnover": round(turn, 4),
        "fee_pct_per_side": fee,
        "slippage_pct_per_side": slip,
        "tax_pct": tax,
        "net_of_costs_pct": round(pre_tax_pct, 4),
        "tax_amount_pct": round(tax_amount_pct, 4),
        "net_pct": round(net_pct, 4),
        "cost_drag_pp": round(gross - net_pct, 4),
        "tax_note": (
            "imposta del 26% (Italia, modificabile) solo sulla plusvalenza netta positiva"
            if tax_amount_pct > 0
            else "nessuna imposta: il risultato netto non è una plusvalenza"
        ),
        "method_note": (
            "ricalcolo: si toglie il costo dichiarato 0,15%/lato del report Block 29 "
            "e si applica commissione+slippage sul turnover dichiarato; "
            "approssimazione sul totale, non un nuovo motore di backtest"
        ),
    }


def portfolio_costs(
    payload: dict[str, Any] | None = None,
    *,
    fee_pct_per_side: float = DEFAULT_FEE_PCT_PER_SIDE,
    slippage_pct_per_side: float = DEFAULT_SLIPPAGE_PCT_PER_SIDE,
    tax_pct: float = DEFAULT_TAX_PCT,
) -> dict[str, Any]:
    """Gross next to net for the adopted Block 29 portfolio."""
    data = payload if payload is not None else _read_json(PORTFOLIO_JSON)
    if data is None:
        return {
            "available": False,
            "reason": "non disponibile: manca reports/block29.json — esegui `nottra-quant lab`",
            "rows": [],
        }
    variants = data.get("variants") or {}
    adopted = str((data.get("declared") or {}).get("adopted_variant") or "base")
    base = variants.get(adopted) or {}
    if base.get("total_return_pct") is None:
        return {
            "available": False,
            "reason": "non disponibile: il report Block 29 non dichiara il rendimento della variante adottata",
            "rows": [],
        }
    oos = data.get("oos") or {}
    declared_cost = oos.get("cost_per_side")
    rows: list[dict[str, Any]] = []
    for name, variant in variants.items():
        if not isinstance(variant, dict) or variant.get("total_return_pct") is None:
            continue
        rows.append(
            {
                "variant": name,
                "label": str(variant.get("label") or name),
                "adopted": name == adopted,
                **recalc_net(
                    float(variant["total_return_pct"]),
                    float(variant.get("turnover") or 0.0),
                    fee_pct_per_side=fee_pct_per_side,
                    slippage_pct_per_side=slippage_pct_per_side,
                    tax_pct=tax_pct,
                ),
            }
        )
    rows.sort(key=lambda r: (not r["adopted"], r["variant"]))
    ref = next((r for r in rows if r["adopted"]), rows[0] if rows else None)
    return {
        "available": True,
        "source_file": "reports/block29.json",
        "generated_at": data.get("generated_at"),
        "oos_start": oos.get("start"),
        "oos_end": oos.get("end"),
        "declared_cost_pct_per_side": (
            round(float(declared_cost) * 100.0, 4) if declared_cost is not None else None
        ),
        "inputs": {
            "fee_pct_per_side": fee_pct_per_side,
            "slippage_pct_per_side": slippage_pct_per_side,
            "tax_pct": tax_pct,
        },
        "rows": rows,
        "adopted": ref,
        "note": "paper trading: questi numeri descrivono il passato misurato, non promettono rendimenti.",
    }


def news_context(
    payload: dict[str, Any] | None = None,
    *,
    assets: list[str] | None = None,
) -> dict[str, Any]:
    """RSS headlines next to each asset. Context only, never a signal.

    Uses the Block 32 fetcher (MarketWatch, CNBC, Cointelegraph). The
    payload is cached for ten minutes inside that module. When a feed
    fails, the error is shown per source; when nothing matches an
    asset, the panel says so instead of inventing a story.
    """
    from .agent_news import fetch_all, news_for_asset

    data = payload if payload is not None else fetch_all()
    wanted = assets or sorted({str(i.get("asset") or "") for i in (data.get("items") or [])})
    rows: list[dict[str, Any]] = []
    for asset in [a for a in wanted if a]:
        matched = news_for_asset(asset, data)
        rows.append(
            {
                "asset": asset,
                "items": [
                    {
                        "title": str(item.get("title") or ""),
                        "source": str(item.get("source") or ""),
                        "date": str(item.get("date") or "data non dichiarata"),
                        "link": str(item.get("link") or ""),
                    }
                    for item in matched
                ],
                "note": (
                    "nessuna notizia recente per questo asset nelle fonti controllate"
                    if not matched
                    else "contesto: titoli recenti che nominano questo asset"
                ),
            }
        )
    return {
        "available": True,
        "fetched_at": data.get("fetched_at"),
        "total_seen": data.get("total_seen"),
        "errors": data.get("errors") or {},
        "rows": rows,
        "label": "Contesto, non un consiglio: le notizie non danno un punteggio di acquisto o vendita.",
    }


def _proof_exists(relative: str) -> bool:
    return (ROOT / relative).exists()


def _count_forward_points(path: Path | None = None) -> int | None:
    target = Path(path) if path is not None else FORWARD_JSONL
    if not target.exists():
        return None
    try:
        return sum(1 for line in target.read_text(encoding="utf-8").splitlines() if line.strip())
    except OSError:
        return None


def last_ci_count(path: Path | None = None) -> int | None:
    """Passed count from the last real `ci` run, or None if never run."""
    target = Path(path) if path is not None else REPORTS / "last_ci.json"
    data = _read_json(target)
    if data and data.get("ok"):
        try:
            return int(data.get("passed"))
        except (TypeError, ValueError):
            return None
    return None


def transparency_rows(*, test_count: int | None = None) -> list[dict[str, Any]]:
    """Claim -> proof. A row exists only if its proof exists on disk.

    The test count is read from the last local `ci` result when the
    caller measured it; it is never guessed here. When the caller
    does not pass it, the row says the command, not a number.
    """
    if test_count is None:
        test_count = last_ci_count()
    rows: list[dict[str, Any]] = []

    def add(claim: str, proof: str, check_path: str | None = None) -> None:
        if check_path is not None and not _proof_exists(check_path):
            return
        rows.append({"claim": claim, "proof": proof})

    if test_count is not None:
        add(
            f"{test_count} test passano (ultimo `ci` locale misurato)",
            "`nottra-quant ci` + `reports/last_ci.json` con il conteggio vero",
            "tests/test_block34.py",
        )
    else:
        add(
            "la suite di test è la prova, non una promessa (conteggio non ancora misurato: esegui `nottra-quant ci`)",
            "`nottra-quant ci` — ruff + suite completa con copertura",
            "tests/test_block34.py",
        )
    add(
        "i dati vecchi oltre 90 minuti bloccano le decisioni",
        "`tests/test_protection.py::test_stale_candle_blocks_the_decision` + `configs/protection.json` (`max_data_age_minutes: 90`)",
        "tests/test_protection.py",
    )
    add(
        "se tutte le fonti prezzi cadono, il sistema dichiara «dati non disponibili» e non inventa prezzi",
        "`tests/test_block27.py::test_all_sources_down_declares_unavailable`",
        "tests/test_block27.py",
    )
    add(
        "il volume mancante è dichiarato per singolo asset, mai come zero",
        "`tests/test_block31.py::test_volume_unavailable_is_per_asset_not_all`",
        "tests/test_block31.py",
    )
    points = _count_forward_points()
    if points:
        add(
            f"il registro forward ha {points} punti veri, uno al giorno, senza guardare il futuro",
            "`reports/block11_forward.jsonl` + comando `nottra-quant forward-paper`",
            "reports/block11_forward.jsonl",
        )
    add(
        "nessuna chiave è nel repo: l'esempio tracciato ha chiavi vuote",
        "`.gitignore` (`configs/live.local.json`, `configs/data_keys.local.json`) + `configs/config.example.json` con chiave e segreto vuoti",
        "configs/config.example.json",
    )
    add(
        "la dashboard legge e basta senza token; le scritture chiedono il token locale",
        "`nottra_quant/dashboard.py` — bind `127.0.0.1` solo, token in `paper/dashboard_token.txt` (mai committato)",
        "nottra_quant/dashboard.py",
    )
    scan = _read_json(SCANNER_JSON)
    if scan is not None and scan.get("kept"):
        refresh = scan.get("refresh") or {}
        sources = sorted(
            {str(v.get("source")) for v in refresh.values() if isinstance(v, dict) and v.get("source")}
        )
        add(
            f"ogni prezzo pubblicato dichiara fonte ed età; fonti della scansione: {', '.join(sources) or 'non dichiarate'}",
            "`reports/block31.json` (campo `refresh` per asset) + `docs/design-system.md`",
            "docs/design-system.md",
        )
    add(
        "le notizie sono contesto con data e fonte, mai un segnale di acquisto o vendita",
        "`tests/test_block32.py::test_parse_fake_feed_and_match` + `nottra_quant/agent_news.py`",
        "nottra_quant/agent_news.py",
    )
    add(
        "limite vero, nessun trucco: il software non prevede il futuro e non dà consigli di investimento",
        "`site/limiti.html` generato da `nottra_quant/site_generator.py` (testo legale fisso nei test)",
        "nottra_quant/site_generator.py",
    )
    return rows


def overview(scan_payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """Everything the Block 35 dashboard panels need, from real files."""
    scan = scan_payload if scan_payload is not None else _read_json(SCANNER_JSON)
    if scan is None:
        return {
            "available": False,
            "reason": "non disponibile: manca reports/block31.json — esegui `nottra-quant scan`",
        }
    rows = price_rows(scan)
    costs = portfolio_costs()
    kept = list(scan.get("kept") or [])
    volume = {
        str(r.get("asset")): volume_state(r)
        for r in kept
        if r.get("asset")
    }
    return {
        "available": True,
        "generated_at": scan.get("generated_at"),
        "threshold_minutes": max_data_age_minutes(),
        "prices": rows,
        "volume": volume,
        "volume_measured_count": sum(1 for v in volume.values() if v["available"]),
        "volume_unavailable_assets": [a for a, v in volume.items() if not v["available"]],
        "costs": costs,
        "label": "Età e fonte accanto a ogni prezzo; volume dichiarato, mai inventato. Contesto, non consigli.",
    }
