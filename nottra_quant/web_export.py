"""Block 37: collect the local dashboard data as public JSON.

Read-only by construction: this module only reads the existing payload
builders (chart candles, honest results register, transparency rows)
and strips anything that looks like a secret before anything is
written. It never reads the exchange key files, never opens a write
endpoint, and never copies a config file: only the named payload
fields below leave the machine.

Security rule, non-negotiable: the web version is read-only. Exchange
keys and order execution stay on the user's PC only, because anyone
who can read a key stored on a server can move the money. Remote
control, if ever needed, goes through a private tunnel to the PC
switched on - never keys in the cloud.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any

WEB_STALE_HOURS = 24.0

WEB_READONLY_TEXT = (
    "Versione web in SOLA LETTURA: grafico, risultati, trasparenza e stato "
    "del sistema. Nessun ordine, nessuna chiave, nessuna modifica di "
    "configurazione, nessun endpoint che scrive. Le chiavi dell'exchange e "
    "l'esecuzione restano solo sul PC dell'utente: una chiave su un server "
    "la può leggere chiunque entri nel server, e chi la legge può muovere "
    "i soldi. Se servirà controllare da remoto si farà col PC acceso "
    "tramite tunnel privato, mai mettendo chiavi nel cloud."
)

REQUIRED_SYMBOLS = ("EUR/USD", "GBP/USD", "USD/JPY", "XAU/USD", "BTC/USD")
WEB_TIMEFRAMES = ("15m", "1h", "1d", "1w")
WEB_CHART_LIMIT = 300

_SECRET_KEY_HINTS = ("api_key", "apikey", "api-key", "secret", "token",
                     "password", "passwd", "private_key")
_SECRET_WORD = r"(api[_-]?key|apikey|secret|token|password|passwd|private[_-]?key)"
# JSON / JS forms: "api_key": "value", 'api_key': "value", api_key = "value",
# api_key: "value" and escaped-quote variants inside a JSON string value.
_SECRET_QUOTED = re.compile(
    r"(?i)\"?" + _SECRET_WORD + r"\"?\s*[:=]\s*\\?'?\"?([^\"'\s,<}\]]{8,})"
)
_SECRET_ASSIGN = re.compile(
    r"(?i)" + _SECRET_WORD + r"\s*[:=]\s*['\"]([^'\"]{8,})['\"]"
)
_BEARER = re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{12,}")


def strip_secrets(value: Any) -> Any:
    """Drop secret-looking keys recursively. Values in prose are left
    alone here; scan_for_secrets catches those and the build refuses."""
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            lowered = str(key).lower()
            if any(hint in lowered for hint in _SECRET_KEY_HINTS):
                continue
            out[key] = strip_secrets(item)
        return out
    if isinstance(value, list):
        return [strip_secrets(item) for item in value]
    return value


def scan_for_secrets(text: str, *, extra_secrets: tuple[str, ...] = ()) -> list[str]:
    """Findings in one file's text: empty list means clean."""
    findings: list[str] = []

    def _report(match: Any) -> None:
        name = match.group(1)
        val = match.group(2).strip().strip(",")
        if val.lower() in ("", "vuota", "vuote", "empty", "...", "xxxxxxxx"):
            return
        findings.append(f"chiave in chiaro ({name.lower()})")

    for match in _SECRET_QUOTED.finditer(text):
        _report(match)
    if not findings:
        for match in _SECRET_ASSIGN.finditer(text):
            _report(match)
    if _BEARER.search(text):
        findings.append("token bearer in chiaro")
    for secret in extra_secrets:
        if secret and len(secret) >= 8 and secret in text:
            findings.append("valore da file di configurazione locale presente nei file pubblici")
    return findings


def web_json_stale(generated_at: Any, *, now: datetime | None = None) -> bool:
    """True when the JSON bundle is older than the declared 24 hours."""
    ref = now or datetime.now(UTC)
    try:
        stamp = datetime.fromisoformat(str(generated_at).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return True
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=UTC)
    return (ref - stamp).total_seconds() > WEB_STALE_HOURS * 3600.0


def collect_web_payloads(*, now: datetime | None = None,
                         symbols: tuple[str, ...] = REQUIRED_SYMBOLS,
                         timeframes: tuple[str, ...] = WEB_TIMEFRAMES,
                         limit: int = WEB_CHART_LIMIT) -> dict[str, Any]:
    """Same data as the local dashboard, for the static web pages.

    Chart failures stay honest: chart_payload already returns
    available=False with the reason, and that is what gets published.
    """
    from .chart import load_levels
    from .transparency import transparency_rows

    ref = now or datetime.now(UTC)
    levels_all = load_levels()
    charts: dict[str, Any] = {}
    for symbol in symbols:
        charts[symbol] = _collect_symbol(
            symbol, timeframes, ref, limit=limit,
            levels=levels_all.get(symbol) or {})

    from .chart import register_diagnosis, results_register
    from .config_search import REPORT_JSON, declaration_payload

    config_study: dict[str, Any] = {"available": False,
                                     "reason": "studio di configurazione non eseguito"}
    if REPORT_JSON.exists():
        try:
            import json as _json
            raw = _json.loads(REPORT_JSON.read_text(encoding="utf-8"))
            config_study = {
                "available": True,
                "selection_rule": raw.get("selection_rule"),
                "best_selection": raw.get("best_selection"),
                "best_verification": raw.get("best_verification"),
                "euro_table_verification": raw.get("euro_table_verification"),
                "grid_selection": raw.get("grid_selection"),
                "selection_period": raw.get("selection_period"),
                "verification_period": raw.get("verification_period"),
                "entry_rule": raw.get("entry_rule"),
                "round_trip_cost_pct": raw.get("round_trip_cost_pct"),
                "targets_declared": raw.get("targets_declared"),
                "note": raw.get("note"),
            }
        except (OSError, ValueError):
            config_study = {"available": False,
                            "reason": "report di configurazione illeggibile"}

    from .scaling_search import REPORT_JSON as SCALING_JSON

    scaling_study: dict[str, Any] = {"available": False,
                                     "reason": "studio uscita a pezzi non eseguito"}
    if SCALING_JSON.exists():
        try:
            import json as _json2
            raw39 = _json2.loads(SCALING_JSON.read_text(encoding="utf-8"))
            scaling_study = {
                "available": True,
                "selection_period": raw39.get("selection_period"),
                "verification_period": raw39.get("verification_period"),
                "scaling_rule": raw39.get("scaling_rule"),
                "per_symbol": raw39.get("per_symbol"),
                "objective_85_reached": raw39.get("objective_85_reached"),
                "objective_85_reached_before": raw39.get("objective_85_reached_before"),
                "note": raw39.get("note"),
            }
        except (OSError, ValueError):
            scaling_study = {"available": False,
                             "reason": "report uscita a pezzi illeggibile"}

    from .walkforward40 import REPORT_JSON as WF40_JSON

    walkforward40: dict[str, Any] = {"available": False,
                                     "reason": "studio walk-forward non eseguito"}
    if WF40_JSON.exists():
        try:
            import json as _json40
            raw40 = _json40.loads(WF40_JSON.read_text(encoding="utf-8"))
            walkforward40 = {
                "available": True,
                "per_symbol": raw40.get("per_symbol"),
                "objective_85_reached_big_sample": raw40.get(
                    "objective_85_reached_big_sample"),
                "note": raw40.get("note"),
            }
        except (OSError, ValueError):
            walkforward40 = {"available": False,
                             "reason": "report walk-forward illeggibile"}

    from .portfolio41 import REPORT_JSON as PF41_JSON

    portfolio41: dict[str, Any] = {"available": False,
                                   "reason": "report portafoglio non eseguito"}
    if PF41_JSON.exists():
        try:
            import json as _json41
            raw41 = _json41.loads(PF41_JSON.read_text(encoding="utf-8"))
            bench41 = dict(raw41.get("benchmark_5050") or {})
            bench41.pop("curve", None)
            portfolio41 = {
                "available": bool(raw41.get("portfolio")),
                "symbols": raw41.get("symbols"),
                "rules": raw41.get("rules"),
                "correlation_full_period": raw41.get("correlation_full_period"),
                "correlation_grouped_pairs_full_period": raw41.get(
                    "correlation_grouped_pairs_full_period"),
                "candidates_pre_rules": raw41.get("candidates_pre_rules"),
                "portfolio": raw41.get("portfolio"),
                "accepted_by_symbol": raw41.get("accepted_by_symbol"),
                "rejected_counts": raw41.get("rejected_counts"),
                "benchmark_5050": bench41,
                "equity_curve": raw41.get("equity_curve"),
                "euro_100": raw41.get("euro_100"),
                "note": raw41.get("note"),
            }
        except (OSError, ValueError):
            portfolio41 = {"available": False,
                           "reason": "report portafoglio illeggibile"}
    return {
        "generated_at": ref.isoformat(),
        "readonly": True,
        "stale_after_hours": WEB_STALE_HOURS,
        "notice": WEB_READONLY_TEXT,
        "charts": charts,
        "results": results_register(now=ref),
        "diagnosis": register_diagnosis(),
        "config_study": config_study,
        "scaling_study": scaling_study,
        "walkforward40": walkforward40,
        "portfolio41": portfolio41,
        "block42_feed": _block42_payload(ref),
        "block43_feeds": _block43_payload(),
        "declaration": declaration_payload(),
        "declaration39": {},
        "transparency": transparency_rows(),
        "collected_in_s": None,
    }


def _block43_payload() -> dict[str, Any]:
    from .feeds import load_report

    report = load_report()
    if not report.get("available"):
        return {"available": False,
                "reason": report.get("reason") or "report Blocco 43 assente",
                "rows": [], "exchanges": []}
    return {
        "available": True,
        "generated_at": report.get("generated_at"),
        "threshold_pct": report.get("threshold_pct"),
        "exchange_order": report.get("exchange_order"),
        "symbols": report.get("symbols"),
        "exchanges": report.get("exchanges"),
        "rows": report.get("rows"),
        "chosen": report.get("chosen"),
        "chosen_note": report.get("chosen_note"),
        "real_exchange_measured": report.get("real_exchange_measured"),
        "measured_note": report.get("measured_note"),
        "not_measured": report.get("not_measured"),
        "note": report.get("note"),
    }


def _block42_payload(ref: datetime) -> dict[str, Any]:
    from .feed_labels import REPORT_JSON as B42_JSON
    from .feed_labels import connected_exchange

    out: dict[str, Any] = {"available": False, "connected_exchange": connected_exchange(), "note": "non misurato con exchange reale: prova con feed simulato dichiarato"}
    if B42_JSON.exists():
        try:
            import json as _json42

            raw = _json42.loads(B42_JSON.read_text(encoding="utf-8"))
            out.update({"available": True, "real_exchange_measured": raw.get("real_exchange_measured"), "real_exchange_note": raw.get("real_exchange_note"), "threshold_pct": raw.get("threshold_pct"), "simulated_feed": raw.get("simulated_feed"), "market": raw.get("market"), "gap": raw.get("gap"), "gap_line": raw.get("gap_line"), "header": raw.get("header"), "note": raw.get("note")})
        except (OSError, ValueError):
            out["reason"] = "report Blocco 42 illeggibile"
    return out


def _payload_from_frame(symbol: str, timeframe: str, frame: Any, source_raw: str,
                        *, now: datetime, limit: int) -> dict[str, Any]:
    """Same payload shape as chart_payload, from an already loaded frame."""
    import math as _math

    import pandas as pd

    from .indicators import atr_series, rsi_series, sma_series
    from .transparency import age_label, max_data_age_minutes, source_label

    work = frame.tail(max(2, int(limit))).reset_index(drop=True)
    ma200 = sma_series(work["close"], 200)
    atr = atr_series(work, 14)
    rsi = rsi_series(work["close"], 14)
    threshold = max_data_age_minutes()
    last_at = pd.Timestamp(work["date"].iloc[-1]).to_pydatetime()
    raw_age = (now - last_at).total_seconds() / 60.0
    # A bar can be stamped a few minutes ahead of this PC's clock (the
    # measured clock skew is already documented in this project):
    # clamp the sign, keep the number honest.
    age_minutes = round(max(0.0, raw_age), 1)
    intraday = timeframe in ("15m", "1h")
    over = bool(intraday and age_minutes > threshold)
    session_label = "ultima seduta" if timeframe in ("1d", "1w") else ""
    vol_ok = False
    if "volume" in work.columns and len(work):
        vals = pd.to_numeric(work["volume"], errors="coerce").dropna()
        vol_ok = bool(len(vals) and (vals > 0).any())
    candles: list[dict[str, Any]] = []
    for pos in range(len(work)):
        row = work.iloc[pos]
        m200 = ma200.iloc[pos]
        vol = row["volume"] if "volume" in work.columns else float("nan")
        candles.append({
            "t": str(row["date"]),
            "o": float(row["open"]), "h": float(row["high"]),
            "l": float(row["low"]), "c": float(row["close"]),
            "v": (float(vol) if vol_ok and vol is not None
                  and not (isinstance(vol, float) and _math.isnan(vol)) else None),
            "ma200": (None if pd.isna(m200) else round(float(m200), 6)),
            "atr": (None if pd.isna(atr.iloc[pos]) else round(float(atr.iloc[pos]), 6)),
            "rsi": (None if pd.isna(rsi.iloc[pos]) else round(float(rsi.iloc[pos]), 2)),
            "dist_ma200_pct": (None if pd.isna(m200) else round(
                (float(row["close"]) / float(m200) - 1.0) * 100.0, 4)),
        })
    source = source_label(source_raw)
    from .feed_labels import broker_ticker, connected_exchange, feed_label, price_header

    last_close = float(work["close"].iloc[-1]) if len(work) else None
    conn = connected_exchange()
    if conn["connected"]:
        tick = broker_ticker(symbol, conn["exchange"], now=now)
        broker_price = tick.get("price") if tick.get("available") else None
        hdr = price_header(symbol, feed_price=broker_price, feed_source=conn["exchange"], feed_kind="broker", market_price=last_close, market_source=source_raw, quoted_at=tick.get("quoted_at"), now=now)
        feed_info = {"feed_id": hdr["feed_id"], "feed_kind": "broker", "feed_label": hdr["feed_label"], "feed_price": broker_price, "market_price": last_close, "market_label": hdr["market_label"], "gap": hdr["gap"], "header": hdr["header"], "feed_age_s": hdr["feed_age_s"], "connected_exchange": conn, "broker_quote": {"available": bool(tick.get("available")), "reason": tick.get("reason", "")}}
    else:
        lbl = feed_label(source_raw, kind="market")
        hdr = price_header(symbol, feed_price=last_close, feed_source=source_raw, feed_kind="market", quoted_at=last_at, now=now)
        feed_info = {"feed_id": lbl["feed_id"], "feed_kind": "market", "feed_label": lbl["feed_label"], "feed_price": last_close, "market_price": last_close, "market_label": lbl["feed_label"], "gap": hdr["gap"], "header": hdr["header"], "feed_age_s": hdr["feed_age_s"], "connected_exchange": conn}
        # Block 43: public exchange price when reachable, market + reason otherwise.
        from .feeds import apply_public_feed

        feed_info = apply_public_feed(feed_info, symbol, last_close=last_close,
                                      source_raw=source_raw, now=now)
    return {
        "available": True,
        "symbol": symbol,
        "timeframe": timeframe,
        "source": source,
        "source_raw": source_raw,
        **feed_info,
        "data_at": str(last_at),
        "generated_at": now.isoformat(),
        "age_minutes": age_minutes,
        "age_label": age_label(age_minutes),
        "threshold_minutes": threshold,
        "stale": over,
        "show_levels": not over,
        "state": (f"dato oltre la soglia di {threshold:.0f} min: livelli non disegnati"
                  if over else session_label or "dato dentro la soglia"),
        "session_label": session_label,
        "volume_available": vol_ok,
        "volume_note": ("volume misurato da " + source if vol_ok
                        else f"non disponibile (fonte: {source})"),
        "candles": candles,
        "notes": chart_mod_notes(),
    }


def chart_mod_notes() -> dict[str, Any]:
    from .chart import INDICATOR_NOTES

    return dict(INDICATOR_NOTES)


def _crypto_frame(symbol: str, tf: str, ref: datetime):
    """Real public candles from the same cache the local chart uses.

    15m has no cache file of its own in this project, so the 1h base is
    resampled honestly (declared resample, never invented minutes).
    """
    from . import chart as chart_mod

    frame = chart_mod._coinbase_cache(symbol, tf)
    if len(frame) == 0 and tf == "15m":
        hourly = chart_mod._coinbase_cache(symbol, "1h")
        if len(hourly):
            frame = chart_mod._resample(hourly, "15m") if hasattr(chart_mod, "_resample") else hourly
    return frame


def _declared_unavailable(symbol: str, tf: str, reason: str) -> dict[str, Any]:
    from .chart import INDICATOR_NOTES
    from .feed_labels import UNKNOWN_FEED, feed_label

    lbl = feed_label("", kind="market")
    return {
        "available": False, "reason": reason, "symbol": symbol, "timeframe": tf,
        "source": "non disponibile", "stale": True, "show_levels": False,
        "feed_id": lbl["feed_id"], "feed_kind": "market", "feed_label": lbl["feed_label"],
        "feed_price": None, "market_price": None, "market_label": lbl["feed_label"],
        "gap": {"available": False, "state": "non misurato: manca un prezzo", "threshold_pct": 0.2}, "header": f"{symbol} \u00b7 prezzo di mercato \u00b7 non disponibile",
        "feed_age_s": None, "connected_exchange": {"connected": False, "exchange": "", "note": "nessun exchange collegato: prezzi di mercato"},
        "unknown_feed_marker": UNKNOWN_FEED,
        "candles": [], "notes": dict(INDICATOR_NOTES),
    }


def _collect_symbol(symbol: str, timeframes: tuple[str, ...], ref: datetime,
                    *, limit: int, levels: dict[str, Any]) -> dict[str, Any]:
    """One base fetch per symbol, then resample. Reason in words on failure.

    BTC/USD: one live Coinbase 1h fetch of the last 40 days (960 real
    candles). 15m cannot be derived from 1h bars, so it comes from its
    own live 15m fetch of the last 4 days; 1d and 1w are resamples of
    the 1h base. Non-crypto: Yahoo daily and weekly fetches from the
    existing fetcher; 15m/1h are declared unavailable in this bundle
    (Yahoo intraday here is slow and can fail) - the local dashboard
    still shows them live.
    """
    from . import chart as chart_mod

    out: dict[str, Any] = {}
    try:
        if symbol in chart_mod.CRYPTO_SYMBOLS:
            from .data import coinbase_ohlc

            end = ref
            start_hourly = end - timedelta(days=40)
            base = coinbase_ohlc(chart_mod.CRYPTO_SYMBOLS[symbol], "1h",
                                 start_hourly, end, pause=0.05)
            base = chart_mod._norm_frame(base) if len(base) else base
            daily = base
            if "1d" in timeframes or "1w" in timeframes:
                # Long daily base so the 200-day mean is measured, not
                # invented: 900 daily bars, Coinbase pages of 300.
                raw_d = coinbase_ohlc(chart_mod.CRYPTO_SYMBOLS[symbol], "1d",
                                      end - timedelta(days=910), end, pause=0.05)
                if len(raw_d):
                    daily = chart_mod._norm_frame(raw_d)
            frame_15m = None
            if "15m" in timeframes:
                raw15 = coinbase_ohlc(chart_mod.CRYPTO_SYMBOLS[symbol], "15m",
                                      end - timedelta(days=4), end, pause=0.05)
                frame_15m = chart_mod._norm_frame(raw15) if len(raw15) else None
            for tf in timeframes:
                if tf == "1h":
                    frame = base
                elif tf == "15m":
                    frame = frame_15m
                elif tf == "1d":
                    frame = daily
                elif tf == "1w":
                    frame = chart_mod._resample(daily, tf) if len(daily) else daily
                else:
                    frame = base
                if frame is None or len(frame) == 0:
                    out[tf] = _declared_unavailable(
                        symbol, tf,
                        "Coinbase non ha dato candele reali in questa raccolta; "
                        "nessun numero inventato")
                    continue
                entry = _payload_from_frame(symbol, tf, frame, "coinbase",
                                            now=ref, limit=limit)
                if entry.get("show_levels"):
                    entry = {**entry, "levels": levels}
                out[tf] = entry
        elif symbol in chart_mod.YAHOO_SYMBOLS:
            for tf in timeframes:
                if tf in ("1d", "1w"):
                    try:
                        frame, source_raw = chart_mod._yahoo_candles(symbol, tf)
                    except Exception as exc:  # noqa: BLE001 - declared, not hidden
                        out[tf] = _declared_unavailable(
                            symbol, tf,
                            f"Yahoo non disponibile ora: {exc.__class__.__name__}")
                        continue
                    entry = _payload_from_frame(symbol, tf, frame, source_raw,
                                                now=ref, limit=limit)
                    if entry.get("show_levels"):
                        entry = {**entry, "levels": levels}
                    out[tf] = entry
                else:
                    out[tf] = _declared_unavailable(
                        symbol, tf,
                        "non raccolto nel file web: il grafico locale mostra "
                        "questo periodo in diretta; il file web pubblica 1D e 1W")
        else:
            for tf in timeframes:
                out[tf] = _declared_unavailable(
                    symbol, tf, "simbolo non dichiarato nella lista del progetto")
    except Exception as exc:  # noqa: BLE001 - one symbol must not kill the bundle
        for tf in timeframes:
            out.setdefault(tf, _declared_unavailable(
                symbol, tf,
                f"raccolta non riuscita: {exc.__class__.__name__}: {exc}"[:300]))
    return out
