"""Block 54: English versions of the main public pages.

Every English page reads the same real reports as the Italian page and shows
the same numbers with the same number format. Missing values are written as
"not measured" (the Italian pages write "non misurato"). Each page has a
language switch: Italiano / English. No forecast and no promised return.
"""
from __future__ import annotations

import html
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import scanner_diff
from . import site_generator as sg

ROOT = sg.ROOT
EN_PAGES: tuple[str, ...] = (
    "index", "grafico", "risultati", "perche", "trasparenza", "come-funziona",
    "limiti", "qualita", "confronto", "robustezza", "verifiche",
)

EN_LEGAL = (
    "nottra-quant is an analysis and simulation software. It does not predict the future, "
    "gives no financial advice and does not execute orders. All results are computed on "
    "historical data in paper trading. Past returns say nothing about the future. Use is at your own risk."
)
EN_READONLY = (
    "READ ONLY. Web version: chart, results, transparency and system state. "
    "No orders, no keys, no configuration change, no write endpoint."
)

KIND_EN = {
    "azione": "stock", "crypto": "crypto", "etf": "ETF", "indice": "index",
    "materia_prima": "commodity", "commodity": "commodity",
}
SIGNAL_EN = {
    "rialzista": "bullish", "ribassista": "bearish", "nessun segnale": "no signal",
}
ENTRY_EN = {
    "ingresso valido": "valid entry", "scartato": "discarded", "nessun segnale": "no signal",
}
RULE_LABEL_EN = {
    "R1_TREND_UP": "R1 - bullish trend with volume",
    "R2_PULLBACK_UP": "R2 - pullback to the 20 average in bullish trend",
    "R3_TREND_DOWN": "R3 - bearish trend with volume",
}
BLOCKED_EN = {"Regola 4 - filtro di regime": "Rule 4 - regime filter"}


def en_claim(claim: str) -> str:
    """Translate a transparency claim and keep every number unchanged."""
    text = str(claim or "")
    rules: list[tuple[str, str]] = [
        (r"^(\d+) test passano.*$", r"\1 tests pass"),
        (r"^i dati vecchi oltre (\d+) minuti bloccano le decisioni$",
         r"data older than \1 minutes blocks decisions"),
        (r"^se tutte le fonti prezzi cadono.*$",
         "if all price sources fail, the system declares «data not available» and does not invent prices"),
        (r"^il volume mancante è dichiarato per singolo asset, mai come zero$",
         "missing volume is declared for each asset, never as zero"),
        (r"^il registro forward ha (\d+) punti veri, uno al giorno, senza guardare il futuro$",
         r"the forward record has \1 real points, one per day, without looking at the future"),
        (r"^nessuna chiave è nel repo.*$",
         "no key is in the repo: the tracked example has empty keys"),
        (r"^la dashboard legge e basta senza token; le scritture chiedono il token locale$",
         "the dashboard is read-only without token; writes need the local token"),
        (r"^ogni prezzo pubblicato dichiara fonte ed età; fonti della scansione: (.*)$",
         r"every published price declares source and age; scan sources: \1"),
        (r"^le notizie sono contesto con data e fonte, mai un segnale di acquisto o vendita$",
         "news are context with date and source, never a buy or sell signal"),
        (r"^limite vero, nessun trucco: il software non prevede il futuro e non dà consigli di investimento$",
         "true limit, no trick: the software does not predict the future and gives no investment advice"),
    ]
    for pattern, repl in rules:
        if re.match(pattern, text):
            return re.sub(pattern, repl, text)
    return text


def en_rule_label(row: dict[str, Any]) -> str:
    rid = str(row.get("rule") or "")
    if rid in RULE_LABEL_EN:
        return RULE_LABEL_EN[rid]
    label = str(row.get("rule_label") or "")
    for it, en in (
        ("trend rialzista con volume", "bullish trend with volume"),
        ("ritorno sulla media 20 in trend rialzista", "pullback to the 20 average in bullish trend"),
        ("trend ribassista con volume", "bearish trend with volume"),
    ):
        label = label.replace(it, en)
    return label


def en_reason(reason: Any) -> str:
    """Translate the templated scanner reason, keeping every number intact."""
    text = str(reason or "")
    if not text:
        return "not measured"
    parts: list[str] = []
    for part in text.split("; "):
        m = re.match(r"^prezzo (\S+)% rispetto alla media (\d+)$", part)
        if m:
            parts.append(f"price {m.group(1)}% vs average {m.group(2)}")
            continue
        m = re.match(r"^media (\d+) (sopra|sotto) media (\d+)$", part)
        if m:
            parts.append(f"average {m.group(1)} {'above' if m.group(2) == 'sopra' else 'below'} average {m.group(3)}")
            continue
        m = re.match(r"^volume (\S+) volte la media (\d+)$", part)
        if m:
            parts.append(f"volume {m.group(1)} times average {m.group(2)}")
            continue
        if part == "nessuna regola soddisfatta":
            parts.append("no rule met")
            continue
        if part == "volume non misurato":
            parts.append("volume not measured")
            continue
        parts.append(part)
    return "; ".join(parts)


def en_blocked(label: Any) -> str:
    text = str(label or "")
    if text in BLOCKED_EN:
        return BLOCKED_EN[text]
    return text.replace("Regola", "Rule").replace("filtro di regime", "regime filter")


def _en_history_cell(hist: dict[str, Any] | None) -> str:
    if not hist:
        return "not measured"
    parts = []
    for window in ("30", "60", "100"):
        stat = (hist.get("windows") or {}).get(window) or {}
        if stat.get("measured"):
            parts.append(
                f"{window}: {stat['target_hit_count']}/{stat['evaluated']} "
                f"({sg._b51_num(stat['target_hit_pct'], 1)}%), "
                f"{sg._b51_num(stat['avg_gain_pct'], 2, signed=True)}%, "
                f"{sg._b51_num(stat['avg_time_bars'], 1)} sessions"
            )
        else:
            parts.append(f"{window}: not measured")
    return " · ".join(parts)


def _en_diff_section(diff: dict[str, Any] | None = None) -> str:
    data = diff if isinstance(diff, dict) else scanner_diff.load_scanner_diff()
    head = '<section id="change-vs-previous"><h2>Change vs the previous run</h2>'
    cur = html.escape(str(data.get("current_generated_at") or "not measured"))
    src_cur = html.escape(str(data.get("source_current") or "reports/block51.json"))
    if not data.get("available"):
        reason = html.escape(en_reason(data.get("reason")))
        return (
            head
            + f'<p class="state"><strong>Change not available:</strong> {reason}.</p>'
            + f'<p class="muted">Current run: {cur} (source: {src_cur}). '
            "Rule: where a value is missing the page writes «not measured»; no previous run is invented.</p></section>"
        )
    prev = html.escape(str(data.get("previous_generated_at") or "not measured"))
    src_prev = html.escape(str(data.get("source_previous") or "reports/block51_previous.json"))
    counts = data.get("counts") or {}
    parts = [
        head,
        f'<p class="muted">Current run: {cur} (source: {src_cur}). Previous run: {prev} '
        f"(source: {src_prev}). Same markets, same rules; measured differences only.</p>",
        '<div class="cards">',
    ]
    for label, key in (
        ("New entries", "added"), ("Left", "removed"), ("Score up", "score_up"),
        ("Score down", "score_down"), ("Signal changed", "signal_changed"),
        ("Engine outcome changed", "entry_changed"), ("Unchanged", "unchanged"),
    ):
        val = counts.get(key)
        parts.append(
            f'<div class="card"><p class="label">{label}</p><p class="value">'
            f'{"not measured" if val is None else html.escape(str(val))}</p></div>'
        )
    parts.append("</div>")

    def items_html(items: list[dict[str, Any]]) -> str:
        if not items:
            return '<p class="muted">None.</p>'
        out = ["<ul>"]
        for item in items:
            asset = html.escape(str(item.get("asset") or "not measured"))
            if "delta" in item:
                out.append(
                    f"<li><strong>{asset}</strong>: {sg._b51_num(item.get('previous'), 2)} → "
                    f"{sg._b51_num(item.get('current'), 2)} ({sg._b51_num(item.get('delta'), 2, signed=True)})</li>"
                )
            elif "previous" in item and "current" in item:
                out.append(
                    f"<li><strong>{asset}</strong>: {html.escape(str(item.get('previous')))} → "
                    f"{html.escape(str(item.get('current')))}</li>"
                )
            else:
                out.append(
                    f"<li><strong>{asset}</strong>: signal {html.escape(en_reason(item.get('signal')))} · "
                    f"engine outcome {html.escape(en_reason(item.get('entry_status')))}</li>"
                )
        out.append("</ul>")
        return "".join(out)

    parts.append("<h3>New markets in</h3>" + items_html(list(data.get("added") or [])))
    parts.append("<h3>Markets out</h3>" + items_html(list(data.get("removed") or [])))
    parts.append("<h3>Strength changes (score)</h3>" + items_html(list(data.get("score_changes") or [])))
    parts.append("<h3>Direction or rule changes (signal)</h3>" + items_html(list(data.get("signal_changes") or [])))
    parts.append("<h3>Engine outcome changes</h3>" + items_html(list(data.get("entry_changes") or [])))
    parts.append(
        f'<p class="muted">Source: {src_cur} and {src_prev}. Check date: {cur}. '
        "Where a value is missing the page writes «not measured».</p></section>"
    )
    return "".join(parts)


def _en_header() -> str:
    return (
        '<header><h1>nottra-quant — public scanner</h1><a href="#contenuto">Skip to content</a>'
        '<nav class="topnav" aria-label="sections">'
        '<a href="index.html">Scanner</a>'
        '<a href="grafico.html">Chart</a>'
        '<a href="risultati.html">Results</a>'
        '<a href="perche.html">Why not 85%</a>'
        '<a href="trasparenza.html">Transparency</a>'
        '<a href="come-funziona.html">How it works</a>'
        '<a href="limiti.html">Limits</a>'
        '<a href="qualita.html">Quality</a>'
        '<a href="confronto.html">Compare</a>'
        '<a href="robustezza.html">Robustness</a>'
        '<a href="verifiche.html">Checks</a>'
        '<a class="lang-switch" href="../{file}.html" hreflang="it" lang="it">Italiano</a>'
        "</nav></header>"
    )


def _en_footer() -> str:
    report = sg._block51_report()
    generated = str((report or {}).get("generated_at") or "not measured")
    return (
        '<footer class="legal" id="source-data"><p><strong>Source and date:</strong> '
        f"scanner data of {html.escape(generated)} (reports/block51.json, reports/block52.json); "
        "sources: Coinbase Exchange public 1d candles, Yahoo Finance chart API 1d candles, "
        "local reports in reports/. Where a value is missing the page writes «not measured». "
        'Proof on <a href="qualita.html">Quality</a> and '
        '<a href="trasparenza.html">Transparency</a>.</p></footer>'
    )


# Block 65: English meta descriptions, same keys as sg.PAGE_DESCRIPTIONS.
EN_DESCRIPTIONS: dict[str, str] = {
    "index": "nottra-quant public scanner: 29 markets, signals with reasons, "
    "0-100 score and historical outcome. Analysis and simulation only, not advice.",
    "grafico": "BTC/USD price chart with candles, indicators and levels read "
    "from local data. An analysis tool: no orders and no advice.",
    "risultati": "Paper trading results of nottra-quant: closed trades, wins, "
    "losses and expectancy. Historical data, virtual money.",
    "perche": "Why nottra-quant does not promise 85% wins: real limits of "
    "technical analysis and measured numbers, without illusions.",
    "trasparenza": "nottra-quant transparency: what we claim and the proof "
    "(command or file) for each claim. Paper trading only.",
    "come-funziona": "How nottra-quant works: public data, written rules, score, "
    "risks and checks. Simulation only, no real orders.",
    "limiti": "Limits of nottra-quant: what the system cannot do, possible "
    "errors and cases where numbers are not enough.",
    "qualita": "nottra-quant quality: automatic checks, tests run and problems "
    "found. Every number comes from a measured test.",
    "confronto": "Comparison of nottra-quant with other sources or simple "
    "strategies: same data, same rules, measured numbers.",
    "robustezza": "nottra-quant robustness: tests across periods, costs and "
    "slippage to check whether the results hold.",
    "verifiche": "nottra-quant checks: list of tests run, commands and results, "
    "plus what was not measured.",
}


def _en_page(file_name: str, title: str, body: str, description: str | None = None) -> str:
    desc = description or EN_DESCRIPTIONS.get(file_name) or EN_DESCRIPTIONS["index"]
    return (
        "<!doctype html>\n"
        '<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f'<meta name="description" content="{html.escape(desc, quote=True)}">\n'
        f"{sg.FAVICON_LINKS}"
        f"<title>{html.escape(title)} — nottra-quant</title>\n"
        f"<style id=\"b64-style\">{sg.CSS}</style>\n</head>\n<body>\n"
        '<main class="site-main" id="contenuto">\n'
        + _en_header().replace("{file}", file_name)
        + "\n"
        + body
        + "\n"
        + _en_footer()
        + f'<div class="state" role="note"><strong>{html.escape(EN_READONLY)}</strong></div>\n'
        + f'<aside class="legal"><p>{html.escape(EN_LEGAL)}</p></aside>\n'
        + "</main>\n<script id=\"b64-reveal\">" + sg.BLOCK64_REVEAL_JS + "</script>\n</body>\n</html>\n"
    )


def render_en_index(*, now: datetime | None = None) -> str:
    _ = now
    report = sg._block51_report()
    if not report or not report.get("rows"):
        body = (
            "<h1>Scanner — facts, not forecasts</h1>"
            '<p class="state"><strong>DATA NOT UPDATED.</strong> '
            "The last valid scan is not available. No number is shown so no data is invented.</p>"
        )
        return _en_page("index", "Scanner", body)
    summary = report.get("summary") or {}
    period = report.get("data_period") or {}
    rows = list(report.get("rows") or [])
    generated = sg._b51_when(report.get("generated_at"))
    body = [
        "<h1>Scanner — facts, not forecasts</h1>",
        '<p class="lead">Block 51 scanner: 29 markets, reasons with real numbers, historical outcome '
        "and score. The score ranks facts: it does not predict the future. No signal is advice and "
        "no return is promised.</p>",
        f'<p class="muted">Latest run: {html.escape(generated)} (mode {html.escape(str(report.get("data_mode") or "not declared"))}). '
        "Data: Coinbase Exchange public 1d candles (crypto) and Yahoo Finance chart API, public without key, "
        f'1d candles (indices, stocks, ETFs, commodities). Period: {html.escape(str(period.get("first") or "not measured"))} - '
        f'{html.escape(str(period.get("last") or "not measured"))}.</p>',
        '<p class="muted"><a href="../scanner51.csv" download>Download the 29 markets in CSV</a> · '
        '<a href="../scanner51.json" download>Download compact JSON (scanner)</a> · '
        '<a href="../risultati.json" download>Download compact JSON (results)</a>. '
        "Same data as the table, with date, time, source and «not measured» where a value is missing.</p>",
        '<div class="cards">',
    ]
    cards = [
        ("Markets", summary.get("mercati")),
        ("Valid entries", summary.get("ingressi_validi")),
        ("Discarded", summary.get("scartati")),
        ("Average score", summary.get("punteggio_medio")),
        ("Score coverage", str(sg._b51_num(summary.get("copertura_punteggio_pct"), 1)) + "%"),
    ]
    for label, value in cards:
        if value is None:
            shown = "not measured"
        elif isinstance(value, (int, float)):
            shown = sg._b51_num(value, 1)
        else:
            shown = str(value)
        body.append(
            f'<div class="card"><p class="label">{html.escape(label)}</p>'
            f'<p class="value">{html.escape(shown)}</p></div>'
        )
    body.append("</div>")
    sources = report.get("sources") or []
    if sources:
        body.append('<p class="muted">Source status: ' + " · ".join(
            html.escape(f"{s.get('label') or s.get('provider')}: {s.get('status')} (ok {s.get('ok')}, errors {s.get('failed')}, cache {s.get('cache')})")
            for s in sources
        ) + ".</p>")
    body.append(_en_diff_section())
    body.append(
        '<div class="table-wrap" tabindex="0"><table class="site-scan"><thead><tr>'
        "<th>Market</th><th>Price and time</th><th>Signal and reason</th><th>Score</th>"
        "<th>Rule historical outcome</th><th>Engine</th></tr></thead><tbody>"
    )
    for row in rows:
        asset = html.escape(str(row.get("asset") or ""))
        name = html.escape(str(row.get("name") or ""))
        kind = html.escape(KIND_EN.get(str(row.get("kind") or ""), str(row.get("kind") or "")))
        source = html.escape(str(row.get("source") or "not declared"))
        if row.get("price") is None:
            price_part = "not measured"
        else:
            price_part = (
                sg._b51_price(row.get("price")) + " " + html.escape(str(row.get("currency") or ""))
                + '<br><span class="muted">' + html.escape(sg._b51_when(row.get("price_at"))) + "</span>"
            )
        change_part = "not measured" if row.get("change_pct") is None else sg._b51_num(row.get("change_pct"), 2, signed=True) + "%"
        if row.get("score") is None:
            score_html = '<span class="badge warn">not measured</span>'
        else:
            score_html = f"<strong>{sg._b51_num(row.get('score'), 1)}/100</strong>"
        sig = html.escape(SIGNAL_EN.get(str(row.get("signal") or ""), str(row.get("signal") or "not measured")))
        sig_raw = str(row.get("signal") or "")
        sig_cls = "ok" if sig_raw == "rialzista" else ("bad" if sig_raw == "ribassista" else "")
        entry_raw = str(row.get("entry_status") or "")
        entry = html.escape(ENTRY_EN.get(entry_raw, entry_raw or "not measured"))
        status_cls = "ok" if entry_raw == "ingresso valido" else ("bad" if entry_raw == "scartato" else "warn")
        blocked = (
            '<br><span class="muted">' + html.escape(en_blocked(row.get("blocked_rule_label"))) + "</span>"
            if row.get("blocked_rule_label") else ""
        )
        body.append(
            f"<tr><td><strong>{asset}</strong><br>"
            f'<span class="muted">{name} · {kind}<br>source: {source}</span></td>'
            f'<td class="n">{price_part}<br>{change_part}</td>'
            f'<td><span class="badge {sig_cls}">{sig}</span> '
            f'<span class="muted">{html.escape(en_rule_label(row))}</span><br>'
            f'<span class="muted">{html.escape(en_reason(row.get("reason")))}</span></td>'
            f"<td>{score_html}</td>"
            f"<td>{html.escape(_en_history_cell(row.get('rule_history')))}</td>"
            f'<td><span class="badge {status_cls}">{entry}</span>{blocked}</td></tr>'
        )
    body.append("</tbody></table></div>")
    body.append("<h3>Scanner rules</h3><ul>")
    rule_desc_en = {
        "R1_TREND_UP": "price above average 50, average 50 above average 200, RSI 14 between 50 and 70, volume at least 1,2 times the previous 20 average",
        "R2_PULLBACK_UP": "price above average 200, average 50 above average 200, price below or on average 20, RSI 14 between 35 and 55, volume at least 0,8 times the previous 20 average",
        "R3_TREND_DOWN": "price below average 50, average 50 below average 200, RSI 14 between 30 and 50, volume at least 1,2 times the previous 20 average",
    }
    for rule in list(report.get("rules") or []):
        rid = str(rule.get("id") or "")
        label = RULE_LABEL_EN.get(rid, str(rule.get("label") or ""))
        direction = {"long": "long", "short": "short"}.get(str(rule.get("direction") or ""), str(rule.get("direction") or ""))
        desc = rule_desc_en.get(rid, "")
        body.append(
            f"<li><strong>{html.escape(label)}</strong> ({html.escape(rid)}, {html.escape(direction)}): "
            f"{html.escape(desc)}.</li>"
        )
    body.append("</ul><h3>Historical outcome by rule</h3>")
    body.append(
        '<div class="table-wrap" tabindex="0"><table class="site-scan"><thead><tr><th>Rule</th>'
        "<th>Last 30</th><th>Last 60</th><th>Last 100</th></tr></thead><tbody>"
    )
    for item in (report.get("history") or {}).values():
        rid = str(item.get("rule_id") or item.get("id") or "")
        label = RULE_LABEL_EN.get(rid, str(item.get("label") or ""))
        cells = []
        for window in ("30", "60", "100"):
            stat = (item.get("windows") or {}).get(window) or {}
            if stat.get("measured"):
                cells.append(
                    f"{stat['target_hit_count']}/{stat['evaluated']} target ({sg._b51_num(stat['target_hit_pct'], 1)}%), "
                    f"average gain {sg._b51_num(stat['avg_gain_pct'], 2, signed=True)}%, "
                    f"average time {sg._b51_num(stat['avg_time_bars'], 1)} sessions"
                )
            else:
                cells.append("not measured")
        body.append(
            "<tr><td>" + html.escape(label) + "</td>"
            + "".join("<td>" + html.escape(c) + "</td>" for c in cells) + "</tr>"
        )
    body.append(
        "</tbody></table></div><p class=\"muted\">Outcome: entry at signal close, target +2% (bullish) "
        "or -2% (bearish) touched by high/low within 20 sessions, otherwise exit at the 20th close. "
        "Average gain on all closed signals, no costs. Below 30/60/100 closed signals the value is not measured.</p>"
    )
    body.append(
        "<h3>How the score is computed</h3>"
        "<p>score = 25% trend strength + 20% volume + 20% volatility + 20% regime + 15% cost; "
        "each part is 0 to 100; if one part is not measured the score is not measured.</p><ul>"
        "<li><strong>Trend strength</strong> (25%): ADX 14, 10 or less = 0, 40 or more = 100, linear between.</li>"
        "<li><strong>Volume</strong> (20%): relative volume (last session / previous 20 average), 0,5x = 0, 2,0x = 100.</li>"
        "<li><strong>Volatility</strong> (20%): 20-session annualised volatility, 20% or less = 100, 80% or more = 0.</li>"
        "<li><strong>Regime</strong> (20%): moving = 100, unstable = 50, flat = 0.</li>"
        "<li><strong>Cost</strong> (15%): ATR% against cost threshold (3 x total cost), 1x threshold = 0, 3x threshold = 100.</li></ul>"
    )
    body.append('<p class="muted">Tests: <code>tests/test_block51.py</code>, <code>tests/test_block54.py</code>.</p>')
    body.append(
        '<section id="transparency"><h2>Transparency: what we declare and how we prove it</h2>'
        '<p class="lead">Left: what we declare. Right: the proof that exists, with the command or file. '
        "True limit: the software does not predict the future and gives no investment advice. "
        'Full table on <a href="trasparenza.html">Transparency</a>.</p>'
        '<p class="muted">Every number in this page is the same as the Italian page.</p></section>'
    )
    return _en_page("index", "Scanner", "".join(body))


def render_en_come_funziona() -> str:
    body = """
<h1>How it works</h1>
<p class="lead">Each column in plain words: what it is, how it is computed, when it is wrong.</p>

<h2>Market</h2>
<p><strong>What it is:</strong> the name of the market watched, for example Apple or Bitcoin.</p>
<p><strong>How it is computed:</strong> it is the symbol used in the historical data.</p>
<p><strong>When it is wrong:</strong> the symbol does not say everything. Two markets with the same short name can be different.</p>

<h2>Score</h2>
<p><strong>What it is:</strong> a number that ranks markets from stronger to weaker, on past facts only.</p>
<p><strong>How it is computed:</strong> weighted sum of trend, 3-month strength, 12-month strength, strength against S&amp;P 500 and closeness to the 52-week high. The weights are declared in the configuration file.</p>
<p><strong>When it is wrong:</strong> it can always be wrong. It ranks the past. It does not predict the future.</p>

<h2>Trend</h2>
<p><strong>What it is:</strong> whether the price is above or below the average of the last 200 days.</p>
<p><strong>How it is computed:</strong> sum the closes of the last 200 days and divide by 200. Then compare the last price with this average.</p>
<p><strong>When it is wrong:</strong> the average is slow. A price can rise today and stay below the average for weeks.</p>

<h2>Strength at 1, 3, 12 months</h2>
<p><strong>What it is:</strong> how much the price rose or fell in that period.</p>
<p><strong>How it is computed:</strong> last price minus the price 21, 63 or 252 sessions ago, divided by the old price.</p>
<p><strong>When it is wrong:</strong> a good month does not guarantee the next month. Markets change their mind quickly.</p>

<h2>20-day volatility</h2>
<p><strong>What it is:</strong> how much the price moved irregularly in the last 20 days.</p>
<p><strong>How it is computed:</strong> measure the daily moves, then compute how far they are from their average. The result is annualised.</p>
<p><strong>When it is wrong:</strong> low volatility does not mean safe. It only means it moved little in the past.</p>

<h2>Relative volume</h2>
<p><strong>What it is:</strong> whether today there was a lot or a little trading compared with usual.</p>
<p><strong>How it is computed:</strong> last session volume divided by the average of the last 20 sessions. 1,0 means normal.</p>
<p><strong>When it is wrong:</strong> each source counts volume in its own way. Comparison makes sense inside the same source.</p>

<h2>Date and time of the data</h2>
<p><strong>What it is:</strong> the last session present in the historical data used.</p>
<p><strong>How it is computed:</strong> it is the date of the last available row for that market.</p>
<p><strong>When it is wrong:</strong> data is daily. It is not tick-by-tick real time.</p>

<h2>Reason when you click a row</h2>
<p><strong>What it is:</strong> three lines built from the table numbers.</p>
<p><strong>How it is computed:</strong> trend and days, 3-month strength, volatility with low, normal or high band.</p>
<p><strong>When it is wrong:</strong> the reason describes the past. It is not a promise.</p>

<h2>What happens if a value is missing or old</h2>
<p><strong>Missing file:</strong> the page says «DATA NOT UPDATED» and shows no invented numbers.</p>
<p><strong>Corrupt file or unreadable row:</strong> the row is skipped and the problem is declared; the rest stays readable.</p>
<p><strong>Data older than 24 hours:</strong> entry levels are hidden and the page writes the age of the data.</p>
<p><strong>Narrow phone (390 px):</strong> tables scroll inside their box, text wraps and nothing is cut.</p>
"""
    return _en_page("come-funziona", "How it works", body)


def render_en_limiti() -> str:
    try:
        from .feeds import load_report

        report = load_report()
    except Exception:  # noqa: BLE001 - unreadable feeds report is declared below
        report = {"available": False, "reason": "feeds report unreadable"}
    if report.get("available"):
        tried = list(report.get("exchanges") or [])
        reached = [e for e in tried if e.get("reachable")]
        if reached:
            intro = (
                f"{len(reached)} exchanges out of {len(tried)} answered. "
                "Binance, Coinbase and Kraken are public: no key, no account, no order. "
                "These rows are the proof: each price has its exact date and time in UTC."
            )
        else:
            intro = (
                "None of the three public exchanges answered in this reading: the real HTTP codes "
                "are below the table. No price is invented."
            )
        from .feeds import feeds_table_html

        table_html = feeds_table_html(report)
        for it, en in (
            ("Simbolo", "Symbol"), ("Raggiungibile", "Reachable"),
            ("Tempo di risposta", "Response time"), ("Prezzo letto", "Price read"),
            ("Mercato", "Market"), ("Scarto", "Gap"), ("Letto alle (UTC)", "Read at (UTC)"),
            (">sì<", ">yes<"), (">no<", ">no<"), (">non misurato<", ">not measured<"),
        ):
            table_html = table_html.replace(it, en)
        feed_block = (
            "<h3>Three public exchanges, really tried</h3>"
            f"<p>Reading of {html.escape(str(report.get('generated_at') or 'not available'))}. {html.escape(intro)}</p>"
            f"{table_html}"
            "<p>The chart and the agent use the first reachable exchange, in the declared order "
            "Binance → Coinbase → Kraken, with the feed label and the gap from the market above the price. "
            "If all are down, they go back to the market price and write the reason with the real HTTP code.</p>"
            "<p>What stays not measured: real orders, your account balances and your broker feed. "
            "Those need a read-only connection with your keys, which this block does not use.</p>"
        )
    else:
        feed_block = (
            "<h3>Three public exchanges</h3>"
            f"<p>Not measured in this copy: {html.escape(str(report.get('reason') or 'no saved reading'))}.</p>"
        )
    body = f"""
<h1>Limits</h1>
<p class="lead">What this software cannot do. Read it before you trust the numbers.</p>
<ul>
<li>It cannot predict the future.</li>
<li>It cannot give investment advice.</li>
<li>It does not execute orders. It does not buy or sell.</li>
<li>It does not use tick-by-tick prices: the price shown is the last available quote with date and time; signals use closed daily candles.</li>
<li>It does not know your taxes, your costs or your goals.</li>
<li>The score describes the past. It can be wrong often.</li>
<li>If a value is missing, the page says so. It does not invent numbers.</li>
<li>If the scan is too old, the page shows the not-updated state.</li>
<li>Volume comes from the sources that answer. If a source gives no volume for a market, that market says so by itself.</li>
<li>News are not used to decide. They are only context when present.</li>
<li>The web version is read-only: no order, no key, no configuration change, no write endpoint.</li>
<li>Exchange keys and execution stay only on the user PC. Remote check means a private tunnel to the powered PC, never keys in the cloud.</li>
<li>If the web data file is older than 24 hours, the pages say so on top and do not show entry levels.</li>
<li>Robustness (Block 52): out of sample the engine has 91 operations, fewer than the 100 required; it is not promoted. Details on the <a href="robustezza.html">Robustness</a> page.</li>
</ul>
<h2 id="why-the-feed-matters">Why the feed matters</h2>
<p class="lead">A target taken on the broker feed is valid on that account and not on the market. The price you see always says where it comes from: «market price» when no exchange is connected, or the name of the connected feed, with the age of the data.</p>
<p>True example, declared as a simulated proof of Block 42: on the 11 November signal the gap between broker feed and market was about 110 points on gold. In our declared simulated-feed proof: XAU/USD simulated market 2640, simulated broker feed 2750, gap +110 points (+4,1667%). The declared threshold is 0,2%: above that threshold the page highlights it and says the two worlds do not match and the results cannot be compared. The simulated example stays the story of Block 42, separate from the real measure below.</p>
{feed_block}
<p>If you connect an exchange read-only, chart and agent prices come from there, not from Yahoo. Next to the feed price you always see the market price, the gap in points or pips and the source of both. Every paper trade saves the feed used: statistics on different feeds are declared as mixed, never summed silently.</p>
<p>{html.escape(EN_LEGAL)}</p>
"""
    return _en_page("limiti", "Limits", body)


def _en_web_note(web: dict[str, Any] | None, *, now: datetime | None) -> str:
    if not web:
        return (
            '<p class="state"><strong>DATA NOT UPDATED.</strong> '
            "The web data file does not exist or cannot be read. No number is shown.</p>"
        )
    generated = str(web.get("generated_at") or "not available")
    from .web_export import web_json_stale

    if web_json_stale(web.get("generated_at"), now=now):
        return (
            '<p class="state"><strong>DATA TOO OLD (over 24 hours).</strong> '
            f"Generated on {html.escape(generated)}. Entry levels are not shown until data is rebuilt.</p>"
        )
    return f'<p class="muted">Generated on {html.escape(generated)} (web data file).</p>'


def render_en_risultati(web: dict[str, Any] | None = None, *, now: datetime | None = None) -> str:
    stamp = now or datetime.now(UTC)
    res = (web or {}).get("results") or {}
    body = [
        "<h1>Results (web version)</h1>",
        '<p class="lead">Honest paper record: the denominator is ALL operations. '
        "Invalidations count as losses, losses stay visible. Past simulation results do not promise future returns.</p>",
        _en_web_note(web, now=stamp),
    ]
    if not res.get("available"):
        body.append(
            '<p class="state"><strong>DATA NOT UPDATED.</strong> '
            "No record in the web data file. No number is shown.</p>"
        )
        return _en_page("risultati", "Results", "".join(body))
    body.append(
        '<p class="muted"><a href="../risultati.json" download>Download the results in compact JSON</a> '
        "(date, source, «not measured» where a value is missing). "
        'Full Italian tables on <a href="../risultati.html" hreflang="it">/risultati</a>.</p>'
    )
    cards = [
        ("Operations (all)", res.get("total")),
        ("Closed", res.get("closed")),
        ("In profit, % of all", sg._pct(res.get("win_pct_all"))),
        ("In loss, % of all", sg._pct(res.get("loss_pct_all"))),
        ("Invalidations", res.get("invalidations")),
        ("Unknown / expired", res.get("unknown")),
        ("Average gain", sg._num(res.get("avg_gain"))),
        ("Average loss", sg._num(res.get("avg_loss"))),
        ("Average gain/loss ratio", res.get("gain_loss_ratio")),
        ("Expected result per operation", sg._num(res.get("expectancy"))),
        ("Simulated net P&L", sg._num(res.get("net_pnl"))),
    ]
    body.append('<div class="cards">' + "".join(
        f'<div class="card"><p class="label">{html.escape(k)}</p>'
        f'<p class="value">{html.escape("not measured" if v is None else str(v))}</p></div>'
        for k, v in cards
    ) + "</div>")
    body.append(
        f'<p class="muted">Source: {html.escape(str(res.get("source") or "not measured"))} · '
        f'generated on {html.escape(str(res.get("generated_at") or "not measured"))}.</p>'
    )
    diag = (web or {}).get("diagnosis") or {}
    if diag.get("available"):
        per_day = ", ".join(
            f"{html.escape(str(k))}: {html.escape(str(v))}"
            for k, v in (diag.get("per_day") or {}).items()
        ) or "not measured"
        body.append(
            '<section><h2>Why the agent lost (diagnosis, phase 1)</h2>'
            '<div class="cards">'
            f'<div class="card"><p class="label">Operations per day</p><p class="value">{html.escape(str(diag.get("avg_per_day")))}</p><p class="sub">{per_day}</p></div>'
            f'<div class="card"><p class="label">Average time in position</p><p class="value">{html.escape(str(diag.get("hold_minutes_avg")))} min</p><p class="sub">median {html.escape(str(diag.get("hold_minutes_median")))} min</p></div>'
            f'<div class="card"><p class="label">Re-entries within 5 min</p><p class="value">{html.escape(str(diag.get("reentry_under_5min")))}/{html.escape(str(diag.get("gaps_measured")))}</p><p class="sub">within 15 min: {html.escape(str(diag.get("reentry_under_15min")))}</p></div>'
            f'<div class="card"><p class="label">Round-trip cost</p><p class="value">{html.escape(str(diag.get("round_trip_cost_bps")))} basis points</p><p class="sub">average move {html.escape(str(diag.get("avg_move_bps")))} basis points: cost is {html.escape(str(diag.get("cost_share_of_move")))} times the median move</p></div>'
            "</div></section>"
        )
    scaling = (web or {}).get("scaling_study") or {}
    if scaling.get("available"):
        reached = scaling.get("objective_85_reached")
        body.append(
            '<section><h2>Scaling study</h2>'
            f'<p class="lead">Declared 85% objective reached: '
            f'{html.escape("yes" if reached else "NO (not reached)")}. '
            f'Full tables on the Italian page <a href="../risultati.html" hreflang="it">/risultati</a>.</p></section>'
        )
    body.append(
        '<section><h2>Full tables</h2>'
        '<p>The complete list of operations, the configuration study, the walk-forward, the portfolio '
        'and all appendix tables are in Italian on <a href="../risultati.html" hreflang="it">/risultati</a>. '
        "The numbers on this page are the same numbers as the Italian page.</p></section>"
    )
    return _en_page("risultati", "Results", "".join(body))


def render_en_trasparenza(web: dict[str, Any] | None = None, *, now: datetime | None = None) -> str:
    stamp = now or datetime.now(UTC)
    rows = (web or {}).get("transparency") or []
    body = [
        "<h1>Transparency (web version)</h1>",
        '<p class="lead">What we declare and how we prove it, from the same data as the local dashboard. '
        "If a proof does not exist, the row is not written.</p>",
        _en_web_note(web, now=stamp),
    ]
    if rows:
        def en_proof(proof: Any) -> str:
            text = str(proof or "")
            text = text.replace("generato da", "generated by")
            text = text.replace("(testo legale fisso nei test)", "(fixed legal text in tests)")
            return text

        items = "".join(
            f"<tr><td>{html.escape(en_claim(str(r.get('claim') or '')))}</td>"
            f"<td><code>{html.escape(en_proof(r.get('proof')))}</code></td></tr>"
            for r in rows
        )
        body.append(
            "<table><thead><tr><th>What we declare</th><th>How we prove it</th></tr></thead>"
            f"<tbody>{items}</tbody></table>"
        )
    else:
        body.append(
            '<p class="state"><strong>DATA NOT UPDATED.</strong> '
            "No transparency row in the web data file.</p>"
        )
    return _en_page("trasparenza", "Transparency", "".join(body))


def en_robustezza_reason(reason: Any) -> str:
    text = str(reason or "")
    for it, en in (
        ("scartato / non promosso (vedi numeri)", "discarded / not promoted (see numbers)"),
        ("non misurato", "not measured"),
        ("calo massimo", "max drawdown"),
        ("operazioni", "operations"),
        ("non batte", "does not beat"),
        ("tutte le entrate bloccate dalle regole anti-perdita", "all entries blocked by the anti-loss rules"),
        ("tutte le entrate bloccate", "all entries blocked"),
        ("regole", "rules"),
        ("regola", "rule"),
        ("rendimento", "return"),
        ("scartato", "discarded"),
        ("non promosso", "not promoted"),
        ("vedi numeri", "see numbers"),
        ("dalle", "by the"),
        ("costo", "cost"),
        ("non positivo", "not positive"),
        ("minore", "less than"),
        ("soglia", "threshold"),
        ("dati", "data"),
        ("assenti", "missing"),
        ("basso", "low"),
        ("alto", "high"),
        ("positivo", "positive"),
        ("nessuna", "no"),
        ("senza", "without"),
        ("perdite", "losses"),
    ):
        text = text.replace(it, en)
    return text


def render_en_robustezza() -> str:
    report_path = sg.ROOT / "reports" / "block52.json"
    if not report_path.exists():
        return _en_page("robustezza", "Robustness", "<h1>Robustness (Block 52)</h1><p>not measured: block52.json report missing</p>")
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _en_page("robustezza", "Robustness", "<h1>Robustness (Block 52)</h1><p>not measured: report unreadable</p>")
    if not report.get("measured"):
        reason = html.escape(en_robustezza_reason(report.get("error") or "data missing"))
        return _en_page("robustezza", "Robustness", f"<h1>Robustness (Block 52)</h1><p>not measured: {reason}</p>")

    def pct(value: Any, digits: int = 4, signed: bool = False) -> str:
        if value is None:
            return "not measured"
        sign = "+" if signed and float(value) > 0 else ""
        return f"{sign}{float(value):.{digits}f}".replace(".", ",") + "%"

    oos = report.get("out_of_sample") or {}
    folds = report.get("walk_forward_folds") or []
    scenarios = report.get("cost_scenarios") or {}
    bs = report.get("bootstrap") or {}
    cand = report.get("candidate_strategies") or {}
    folds_html = "".join(
        f"<tr><td>{f.get('fold')}</td><td>{f.get('operations') if f.get('operations') is not None else 'not measured'}</td>"
        f"<td>{pct(f.get('return_pct'), 4, True)}</td><td>{pct(f.get('max_drawdown_pct'), 2)}</td></tr>"
        for f in folds
    )
    scen_html = "".join(
        f"<tr><td>{html.escape(k)}</td><td>{v.get('operations') if v.get('operations') is not None else 'not measured'}</td>"
        f"<td>{pct(v.get('return_pct'), 4, True)}</td><td>{pct(v.get('max_drawdown_pct'), 2)}</td></tr>"
        for k, v in scenarios.items()
    )
    cand_rows = ""
    for k, v in cand.items():
        if not isinstance(v, dict):
            cand_rows += f"<tr><td>{html.escape(str(k))}</td><td colspan='7'>{html.escape(en_robustezza_reason(v))}</td></tr>"
            continue
        verdict = str(v.get("verdict") or "")
        verdict_en = {"SCARTARE": "DISCARD", "PROMUOVERE": "PROMOTE"}.get(verdict, verdict)
        cand_rows += (
            f"<tr><td>{html.escape(str(v.get('name', k)))}</td>"
            f"<td><strong>{html.escape(verdict_en)}</strong></td>"
            f"<td>{v.get('operations') if v.get('operations') is not None else 'not measured'}</td>"
            f"<td>{pct(v.get('return_pct'), 4, True)}</td>"
            f"<td>{pct(v.get('max_drawdown_pct'), 2)}</td>"
            f"<td>{pct(v.get('slippage_return_pct'), 4, True)}</td>"
            f"<td>{pct(v.get('buyhold_return_pct'), 4, True)}</td>"
            f"<td>{html.escape(en_robustezza_reason(v.get('reason')))}</td></tr>"
        )
    oos_ops = oos.get("operations")
    body = (
        "<h1>Robustness (Block 52)</h1>"
        f"<p>Generated on: {html.escape(str(report.get('generated_at')))}</p>"
        f"<p>Verdict: <strong>{html.escape(en_robustezza_reason(report.get('verdetto') or report.get('verdict')))}</strong></p>"
        f"<p>Source: Coinbase Exchange, real public 1h candles; Coinbase Advanced fees (0,09% maker / 0,10% taker). "
        f"Generated on: {html.escape(str(report.get('generated_at')))}. Every number below has this source. "
        'Full Italian page on <a href="../robustezza.html" hreflang="it">/robustezza</a>.</p>'
        "<h2>Out of sample</h2>"
        f"<p>operations: {'not measured' if oos_ops is None else oos_ops} · return: {pct(oos.get('return_pct'), 4, True)} · "
        f"max drawdown: {pct(oos.get('max_drawdown_pct'), 2)}</p>"
        "<h2>Walk-forward (6 folds)</h2>"
        f"<div class='table-wrap' tabindex='0'><table><thead><tr><th>Fold</th><th>Ops</th><th>Return</th><th>Max drawdown</th></tr></thead>"
        f"<tbody>{folds_html}</tbody></table></div>"
        "<h2>Costs and slippage</h2>"
        f"<div class='table-wrap' tabindex='0'><table><thead><tr><th>Scenario</th><th>Ops</th><th>Return</th><th>Max drawdown</th></tr></thead>"
        f"<tbody>{scen_html}</tbody></table></div>"
        "<h2>Bootstrap</h2>"
        f"<p>90% CI: [{sg._fmt_num(bs.get('ci90_low'), 4) if bs.get('ci90_low') is not None else 'not measured'}, "
        f"{sg._fmt_num(bs.get('ci90_high'), 4) if bs.get('ci90_high') is not None else 'not measured'}] · "
        f"prob. negative: {pct(bs.get('prob_negative_pct'), 2)}</p>"
        "<h2>Candidate strategies (Block 52)</h2>"
        "<div class='table-wrap table-wide' tabindex='0'><table class='site-scan'><thead><tr><th>Strategy</th><th>Verdict</th>"
        "<th>Ops</th><th>Return</th><th>Max drawdown</th><th>Slippage +0,05%/side</th><th>Buy&amp;hold</th>"
        f"<th>Measured reason</th></tr></thead><tbody>{cand_rows}</tbody></table></div>"
        f"<p class='muted'>Source: Coinbase Advanced 1h, generated: {html.escape(str(report.get('generated_at')))}. "
        "Rule: beats buy&amp;hold, drawdown &lt;= 50% of buy&amp;hold, &gt;= 100 out-of-sample operations, "
        "positive with slippage +0,05%/side.</p>"
    )
    return _en_page("robustezza", "Robustness", body)


def render_en_perche(web: dict[str, Any] | None = None) -> str:
    pf41 = (web or {}).get("portfolio41") or {}
    summ41 = pf41.get("portfolio") or {}
    bench41 = pf41.get("benchmark_5050") or {}
    euro41 = pf41.get("euro_100") or {}
    corr41 = pf41.get("correlation_full_period") or {}

    def _v(rowd: dict[str, Any], key: str) -> str:
        val = rowd.get(key)
        return "not measured" if val is None else str(val)

    def _p(key: str) -> str:
        return "not measured" if summ41.get(key) is None else f"{summ41.get(key)}%"

    xau_gld = _v(corr41.get("XAU/USD") or {}, "GLD")
    body = f"""
<h1>Why we do not promise 85%</h1>
<p class="lead">Who shows «85% winners» usually does not show the losses.
On this page we write the losses. Here are our true numbers, with the number of operations next to every percentage.</p>

<h2>First: the percentage alone does not say how much you can gain</h2>
<p>«85% winners» only means: out of 100 operations, 85 end in profit. It does not say how much.
If the 85 wins are small and the 15 losses are large, the account ends in loss. A high percentage can be bought
like this: close early when in profit (many small wins) and let it run when in loss (few large losses).
The percentage rises. Real money does not.</p>
<p>This was seen in our true data (Block 40). On gold (XAU/USD), the current exit closed at 73,42% winners on 79 operations,
but with average gain 1,9815% and average loss -3,1828%: ratio 0,6226, expected +0,6087%.
The same symbol with a trailing exit without a fixed target closed at 50% — half winners, half losers — on 62 operations,
but with average gain 4,3088%, average loss -1,9549%, ratio 2,2041 and expected +1,1769%. Fewer wins, almost double expected.
A confirmation on GLD (the gold ETF): 66,67% on 57 operations with expected +0,5554% against 57,89% on 57 with expected +1,3989%.</p>
<p>And the opposite already exists in our record: EUR/USD reached 68,52% winners on 54 operations, but average gain was
0,6181% and average loss -1,0177% (ratio 0,6074): it wins often, little, and loses more when it loses.
Expected stays barely positive (+0,1032% on 54). High win rate does not mean high gain.</p>

<h2>Second: the whole account counts, not the percentage</h2>
<p>The right sum is: winners × average gain minus losers × average loss. For this reason in Block 40 our declared goal was not
«85%» alone: it was 85% winners <strong>and</strong> average gain at least 0,76 times the average loss <strong>and</strong>
positive expected, on at least 100 out-of-sample operations. It was reached on no symbol.</p>
<p>A simple example: 60% winners with gains larger than losses gives more than 85% winners with small gains.
In our data: on the verified walk-forward set (Block 40), XAU/USD has 49,55% winners on 111 operations and yet a positive
expected (+0,2783%), because the gain/loss ratio is 1,4233. The five-market portfolio (Block 41) is at {_p('win_rate_pct')}
on {_v(summ41, 'n')} operations ({_v(summ41, 'wins')} winners, {_v(summ41, 'losses')} losers): average gain {_p('avg_win_pct')},
average loss {_p('avg_loss_pct')}, expected {_p('expectancy_risk_pct')} of risk per operation.
Total measured return {_p('return_pct')}, max drawdown {_p('max_drawdown_pct')}.</p>

<h2>Third: who shows 85% does not show the losses</h2>
<p>If you see «85% winners» always ask three things: on how many operations? How much on average are wins and losses?
What happens in the worst case? If one of the three is missing, the number is worth nothing. We write all three, even when uncomfortable.</p>
<p>The euro account of the portfolio (Block 41): 100 €, risk 1% per operation, 100 operations -> {_v(euro41, 'left_eur')} €.
And the line nobody wants to show, «if it goes badly»: 100 € minus the measured max drawdown of {_p('max_drawdown_pct')} ->
{_v(euro41, 'worst_case_eur')} €. The honest comparison stays next to it: a simple 50/50 stocks-bonds (SPY/TLT) on the same
period, 100 € -> {_v(bench41, 'end_eur')} € with max drawdown {_v(bench41, 'max_drawdown_pct')}%. No trick on either side.</p>

<h2>Fourth: four BUY together can be one single bet</h2>
<p>In our true data, XAU/USD and GLD move together with correlation {xau_gld} (full period): they are gold in two different suits.
Opening both thinking of diversifying is counting the same bet twice. For this reason the portfolio declares the rule first:
correlation above 0,6 = at most one open operation per group. This is the check missing when a channel shows four BUY at the same
moment and calls them «four opportunities».</p>

<p class="muted">Source: reports/block40_walkforward.json and reports/block41_portfolio.json, measured in paper trading on
historical data; web data of {html.escape(str((web or {}).get('generated_at') or 'not measured'))}. Past returns do not promise
the future. If a number is not measured, we write «not measured».</p>
"""
    return _en_page("perche", "Why we do not promise 85%", body)


def _chart_js_en() -> str:
    """English chart script: same drawing code, UI strings translated, ../web-data.json."""
    js = sg.CHART_WEB_SCRIPT
    pairs = [
        ('var DATA_URL = "web-data.json";', 'var DATA_URL = "../web-data.json";'),
        ('"età non disponibile"', '"age not available"'),
        ('" ore"', '" hours"'),
        ('"prezzo di mercato"', '"market price"'),
        ('" · età "', '" · age "'),
        ('"Ora: "', '"Time: "'),
        ('"PERIODO NON DISPONIBILE: "', '"PERIOD NOT AVAILABLE: "'),
        ('"nessuna candela reale"', '"no real candle"'),
        ('" — fonte: "', '" — source: "'),
        ('volume non disponibile', 'volume not available'),
        ('non disponibile', 'not available'),
        ('"Nessuna candela reale per questo periodo. Il grafico non inventa prezzi."',
         '"No real candle for this period. The chart does not invent prices."'),
        ('"Nessuna candela nel payload per "', '"No candle in the payload for "'),
        ('"ENTRATA "', '"ENTRY "'),
        ('" · in gioco "', '" · at stake "'),
        ('" · rischio "', '" · risk "'),
        ('" · utile "', '" · reward "'),
        ('" · sessione "', '" · session "'),
        ('" · fuori sessione"', '" · outside session"'),
        ('"<br>prezzo "', '"<br>price "'),
        ('" · chiusura "', '" · close "'),
        ('"<br>apertura "', '"<br>open "'),
        ('operazione paper ', 'paper trade '),
        ('"in attivo"', '"in profit"'),
        ('"in perdita"', '"in loss"'),
        ('"<br>chiusa il "', '"<br>closed on "'),
        ('"Mirino: "', '"Cursor: "'),
        ('" · prezzo sotto il cursore "', '" · price under cursor "'),
        (' candele visibili su ', ' visible candles of '),
        (' candele visibili', ' visible candles'),
        ('" nel periodo · serie: "', '" in the period · series: "'),
        ('"Disegno: "', '"Draw: "'),
        ('" · dato: "', '" · data: "'),
        ('" · ora mostrata: "', '" · shown time: "'),
        ('"SMA 20 · giallo"', '"SMA 20 · yellow"'),
        ('"SMA 50 · blu"', '"SMA 50 · blue"'),
        ('"SMA 200 · viola"', '"SMA 200 · purple"'),
        ('"RSI 14 · verde, pannello basso"', '"RSI 14 · green, lower panel"'),
        ('"volume · verde/rosso"', '"volume · green/red"'),
        ('"Londra 08:00–16:30 UTC"', '"London 08:00–16:30 UTC"'),
        ('"Operazioni paper: "', '"Paper trades: "'),
        ('" aperta ("', '" open ("'),
        ('" ingresso "', '" entry "'),
        ('", rischio "', '", risk "'),
        ('"Operazioni paper: nessuna aperta su questo strumento"', '"Paper trades: none open on this instrument"'),
        ('" chiuse disegnate (segno sulla candela di uscita)"', '" closed drawn (mark on the exit candle)"'),
        ('Fuso: <strong>', 'Time zone: <strong>'),
        ("— le sessioni sono orari fissi UTC dichiarati (non seguono l'ora legale).",
         "— sessions are declared fixed UTC hours (they do not follow daylight saving)."),
        ('"esito non dichiarato"', '"outcome not declared"'),
        ('"DATO NON DISPONIBILE: web-data.json non leggibile. Nessun prezzo inventato."',
         '"DATA NOT AVAILABLE: web-data.json cannot be read. No price is invented."'),
        ('"FILE DATI OLTRE 24 ORE: livelli non mostrati"', '"DATA FILE OLDER THAN 24 HOURS: levels not shown"'),
        ('"FILE DATI OLTRE 24 ORE: il grafico mostra le candele reali, l\'età è scritta sopra."',
         '"DATA FILE OLDER THAN 24 HOURS: the chart shows real candles, the age is written above."'),
        ('"FEED CAMBIATO: "', '"FEED CHANGED: "'),
        ('" · scarto "', '" · gap "'),
        ('" — OLTRE SOGLIA "', '" — OVER THRESHOLD "'),
        ('return (p.header || ((state.symbol || "") + " · " + (p.feed_label || "market price"))) +',
         'return (enText(p.header) || ((state.symbol || "") + " · " + (enText(p.feed_label) || "market price"))) +'),
        ('(p.feed_label || "market price") + " · age " + ageText(p.feed_age_s);',
         '(enText(p.feed_label) || "market price") + " · age " + ageText(p.feed_age_s);'),
        ('var label = state.payload.feed_label || "market price";',
         'var label = enText(state.payload.feed_label) || "market price";'),
        ('(p.series_note || p.source || "n/d");', '(enText(p.series_note) || p.source || "n/d");'),
        ('(p.reason || "no real candle")', '(enText(p.reason) || "no real candle")'),
        ('(p.header || ((state.symbol || "") + " · " + (enText(p.feed_label) || "market price")))',
         '(enText(p.header) || ((state.symbol || "") + " · " + (enText(p.feed_label) || "market price")))'),
    ]
    for old, new in pairs:
        js = js.replace(old, new)
    tz_fn = (
        '  function tzLabel() {\n'
        '    var found = C.ZONES.filter(function (z) { return z.id === state.tz; })[0];\n'
        '    return found ? found.label + " (" + found.id + ")" : state.tz;\n'
        '  }\n'
    )
    en_text_js = r"""
  function enText(s) {
    if (s === null || s === undefined) return s;
    var t = String(s);
    t = t.replace(/feed exchange pubblico /g, "public feed ")
      .replace(/exchange pubblico senza chiavi/g, "public exchange without keys")
      .replace(/exchange pubblico, /g, "public exchange, ")
      .replace(/ · mercato /g, " · market ")
      .replace(/− mercato /g, "− market ")
      .replace(/ = scarto /g, " = gap ")
      .replace(/ punti \(/g, " points (")
      .replace(/prezzo di mercato\b/g, "market price")
      .replace(/scarto oltre sogl[^:]*:/g, "gap over threshold:")
      .replace(/scarto dentro la sogl(?:ia)? dichiarata/g, "gap inside the declared threshold")
      .replace(/i due mondi non coincidono, i risultati non sono confrontabili/g, "the two worlds do not coincide, the results are not comparable")
      .replace(/i due mondi non coincidono/g, "the two worlds do not coincide")
      .replace(/— oltre la sogl(?:ia)? ([\d.,]+)%:/g, "— over the threshold $1%:")
      .replace(/oltre la sogl(?:ia)? ([\d.,]+)%:/g, "over the threshold $1%:")
      .replace(/punti di prezzo/g, "price points")
      .replace(/nessun exchange collegato: prezzi di mercato/g, "no exchange connected: market prices")
      .replace(/exchange pubblico non raggiungibile: il grafico usa il mercato e scrive il motivo/g, "public feed unreachable: the chart uses the market and writes the reason")
      .replace(/non misurato: manca un prezzo/g, "not measured: a price is missing")
      .replace(/volume misurato da /g, "volume measured by ")
      .replace(/dato dentro la sogl(?:ia)?/g, "data inside the threshold")
      .replace(/dato oltre la sogl(?:ia)? di [\d]+ min: livelli non disegnati/g, "data over the threshold of 90 min: levels not drawn")
      .replace(/(\S+) non disponibile: candele (\S+) Yahoo assenti/g, "$1 not available: candles $2 Yahoo absent")
      .replace(/(\S+) (\S+) non disponibile ora/g, "$1 $2 not available")
      .replace(/(\S+) aggregati dalle candele (\S+) reali/g, "$1 aggregated from the $2 real candles")
      .replace(/candele (\S+) reali da /g, "$1 real candles from ")
      .replace(/candele (\S+) reali/g, "$1 real candles")
      .replace(/sola lettura, nessuna chiave/g, "read only, no key")
      .replace(/ultima seduta/g, "last session")
      .replace(/nessuna candela reale/g, "no real candle")
      .replace(/non disponibile/g, "not available");
    return t;
  }
    """
    en_fn = tz_fn + en_text_js
    if tz_fn in js and "function enText" not in js:
        js = js.replace(tz_fn, en_fn, 1)
    return js


def _chart_core_js_en() -> str:
    return sg.CHART_CORE_JS.replace('"Londra"', '"London"').replace('label: "Roma"', 'label: "Rome"')


def render_en_grafico(web: dict[str, Any] | None = None, *, now: datetime | None = None) -> str:
    stamp = now or datetime.now(UTC)
    body = (
        "<h1>Chart</h1>"
        '<p class="lead">Real candles from the declared chain (Binance → Coinbase → Kraken → market), '
        "no invented candles. Feed, data age and time zone are written on the chart: no hidden hour.</p>"
        f"{_en_web_note(web, now=stamp)}"
        "<style>"
        ".chart-toolbar{display:flex;flex-wrap:wrap;gap:10px;align-items:flex-end;margin:10px 0}"
        ".chart-toolbar>label{font-size:13px;color:var(--muted);display:flex;flex-direction:column;gap:4px}"
        ".chart-toolbar select,.chart-toolbar button{min-height:40px;background:var(--panel2);"
        "color:var(--txt);border:1px solid var(--line);border-radius:6px;padding:6px 10px;font:inherit}"
        ".chart-toolbar button{cursor:pointer}"
        ".chart-ind{border:1px solid var(--line);border-radius:8px;padding:4px 10px;display:flex;"
        "gap:12px;flex-wrap:wrap;margin:0}"
        ".chart-ind legend{font-size:12px;color:var(--muted);padding:0 4px}"
        ".chart-ind label{font-size:13px;display:flex;gap:6px;align-items:center;min-height:32px}"
        ".chart-wrap{position:relative;margin:8px 0 0}"
        "#web-chart{display:block;width:100%;height:520px;background:var(--inset);"
        "border:1px solid var(--line);border-radius:8px;touch-action:none;cursor:crosshair}"
        ".chart-tip{position:absolute;display:none;background:var(--panel2);border:1px solid var(--line);"
        "border-radius:6px;padding:8px 10px;font-size:12px;line-height:1.45;max-width:260px;"
        "pointer-events:none;z-index:5;color:var(--txt)}"
        ".chart-legend{margin-top:8px}"
        ".chip{display:inline-flex;align-items:center;gap:6px;margin:0 10px 6px 0;"
        "font-size:12px;color:var(--txt2)}"
        ".chip i{width:10px;height:10px;border-radius:2px;display:inline-block}"
        "#web-chart-meta{font-size:13px;color:var(--txt2)}"
        "@media(max-width:768px){#web-chart{height:440px}}"
        "@media(max-width:420px){#web-chart{height:360px}.chart-toolbar{gap:8px}"
        ".chart-toolbar>label{flex:1 1 45%}.chart-toolbar select{width:100%}"
        "#web-reset{min-height:44px;flex:1 1 100%}.chart-ind{flex:1 1 100%}}"
        "</style>"
        '<div class="chart-toolbar">'
        '<label>Instrument<select id="web-sym" aria-label="Instrument"></select></label>'
        '<label>Timeframe<select id="web-tf" aria-label="Timeframe"></select></label>'
        '<label>Time zone<select id="web-tz" aria-label="Time zone"></select></label>'
        '<fieldset class="chart-ind"><legend>Indicators</legend>'
        '<label><input type="checkbox" id="web-sma20"> SMA 20</label>'
        '<label><input type="checkbox" id="web-sma50" checked> SMA 50</label>'
        '<label><input type="checkbox" id="web-sma200"> SMA 200</label>'
        '<label><input type="checkbox" id="web-rsi"> RSI 14</label>'
        "</fieldset>"
        '<button id="web-reset" type="button">Reset view</button>'
        "</div>"
        '<p id="web-chart-meta" aria-live="polite">Loading…</p>'
        '<div id="web-chart-wrap" class="chart-wrap">'
        '<canvas id="web-chart" role="img" tabindex="0" '
        'aria-label="Candlestick chart with prices, feed and time zone declared"></canvas>'
        '<div id="web-chart-tip" class="chart-tip" style="display:none"></div>'
        "</div>"
        '<p id="web-chart-cross" class="muted" aria-live="polite">'
        "Cursor: move the mouse on the chart for price and time under the cursor. "
        "Drag to pan, wheel or pinch to zoom, double click for the initial view.</p>"
        '<div id="web-chart-legend" class="chart-legend"></div>'
        f"<script>{_chart_core_js_en()}</script>"
        f"<script>{_chart_js_en()}</script>"
    )
    return _en_page("grafico", "Chart", body)


def render_en_qualita() -> str:
    from .quality_audit import build_audit

    audit = build_audit()
    below = audit.get("below_four") or []
    cards = (
        '<div class="audit-summary">'
        f'<div class="card"><div class="label">Functions listed</div><div class="value">{audit["count"]}</div></div>'
        f'<div class="card"><div class="label">All four criteria at 5</div><div class="value">{len(audit["all_five"])}</div></div>'
        f'<div class="card"><div class="label">Items below 4 on at least one criterion</div><div class="value">{len(below)}</div></div>'
        f'<div class="card"><div class="label">Total mean (max 20)</div><div class="value">{audit["mean_total"]}</div></div>'
        "</div>"
    )
    if below:
        below_block = (
            "<h2>What stays below 4 and why</h2><ul>"
            + "".join(f"<li><strong>{html.escape(str(row.get('name') or ''))}</strong></li>" for row in below)
            + "</ul>"
        )
    else:
        below_block = (
            "<h2>What stays below 4 and why</h2>"
            "<p>No function stays below 4 on at least one criterion: every row has A, B, C and D at least 4. "
            "The proofs are in the table below and in <code>reports/audit-block46.md</code>.</p>"
        )
    body = (
        "<h1>Quality of the project, function by function</h1>"
        '<p class="lead">Every real function of the project has four votes from 1 to 5. '
        "A vote without proof counts as 1. Low votes stay low: they are not inflated. "
        "Proofs are files, tests and screenshots you can check.</p>"
        f"{cards}"
        "<h2>How to read the votes</h2><ul>"
        "<li><strong>A</strong> — uses real data and writes the source on screen.</li>"
        "<li><strong>B</strong> — handles ugly cases: network down, missing data, double click, narrow phone, PC off, corrupt file.</li>"
        "<li><strong>C</strong> — has a test that breaks it on purpose, with the result in numbers.</li>"
        "<li><strong>D</strong> — explains itself, in plain language.</li></ul>"
        f"{below_block}"
        "<h2>Full table</h2>"
        f'<p>The full table with all {audit["count"]} functions, their four votes and the proof for each vote '
        'is in Italian on <a href="../qualita.html" hreflang="it">/qualita</a>; the same table is in '
        "<code>reports/audit-block46.md</code>, generated by <code>nottra_quant/quality_audit.py</code> "
        "and the Block 46 tests. The numbers on this page are the same numbers as the Italian page.</p>"
        '<p class="muted">Where a value is missing the page writes «not measured».</p>'
    )
    return _en_page("qualita", "Quality", body)


def render_en_confronto() -> str:
    body = """
<h1>Compare with popular scanners</h1>
<p class="lead">What popular scanners have (live price, risk/reward, charts, signals) and what we have. Only things that really exist: where we are missing, we say so.</p>

<h2>Table</h2>
<div class="table-wrap" tabindex="0"><table class="site-scan"><thead><tr><th>Feature</th><th>Popular scanner</th><th>nottra-quant</th><th>Where</th></tr></thead><tbody>
<tr><td>Price with time</td><td>yes</td><td>yes (last live quote with time, on every market)</td><td><a href="index.html#scanner51">Scanner</a></td></tr>
<tr><td>Daily change</td><td>yes</td><td>yes</td><td><a href="index.html#scanner51">Scanner</a></td></tr>
<tr><td>Buy/sell signal</td><td>yes</td><td>yes, but only if it passes the rules; otherwise discarded with the reason</td><td><a href="index.html#scanner51">Scanner</a></td></tr>
<tr><td>Reason with real numbers</td><td>rare</td><td>yes (RSI, averages, volume, full reason)</td><td><a href="index.html#scanner51">Scanner</a></td></tr>
<tr><td>Rule that generates the signal</td><td>rare</td><td>yes (R1, R2, R3 with label)</td><td><a href="index.html#scanner51">Scanner</a></td></tr>
<tr><td>Historical outcome of the rule</td><td>no</td><td>yes (last 30/60/100 signals, targets hit, average gain, average time)</td><td><a href="index.html#scanner51">Scanner</a></td></tr>
<tr><td>Quality score 0-100</td><td>rare</td><td>yes (five parts clickable in the dashboard)</td><td><a href="index.html#scanner51">Scanner</a> and dashboard</td></tr>
<tr><td>Anti-loss coherence</td><td>no</td><td>yes (cost, regime, portfolio stop; signal discarded if it does not pass)</td><td>dashboard</td></tr>
<tr><td>Charts</td><td>yes</td><td>partial: score and proof chart, not intraday price chart</td><td><a href="grafico.html">Chart</a></td></tr>
<tr><td>Explicit risk/reward</td><td>yes</td><td>no: there is a fixed 2% target and no stop price or risk/reward ratio</td><td><a href="limiti.html">Limits</a></td></tr>
<tr><td>Live intraday price</td><td>yes</td><td>no: we use daily candles; the price shown is the last quote, not tick by tick</td><td><a href="limiti.html">Limits</a></td></tr>
<tr><td>Automatic update</td><td>yes</td><td>yes (scan --auto, dashboard every 15 s, runtime files)</td><td><a href="index.html#scanner51">Scanner</a></td></tr>
<tr><td>Cited sources</td><td>rare</td><td>yes (Coinbase Exchange, Yahoo Finance, source status)</td><td><a href="index.html#scanner51">Scanner</a></td></tr>
<tr><td>Mobile at 390 px</td><td>varies</td><td>yes (compact cards, no overflow)</td><td><a href="index.html#scanner51">Scanner</a></td></tr>
</tbody></table></div>

<h2>What is really missing</h2>
<p>Intraday price chart, explicit risk/reward ratio, stop price and target price for each signal. If needed, they must be added in a future block. We do not have them today.</p>
<p class="muted">References: <a href="come-funziona.html">How it works</a>, <a href="limiti.html">Limits</a>, <a href="qualita.html">Quality</a>.</p>
"""
    report = sg._block51_report()
    generated = str((report or {}).get("generated_at") or "not measured")
    body += (
        f'<p class="muted">Source: repository tests and page <a href="qualita.html">/qualita</a>; '
        f"last data check: {html.escape(generated)} (reports/block51.json). "
        "Features that are missing are declared as missing.</p>"
    )
    return _en_page("confronto", "Compare", body)


def render_en_verifiche() -> str:
    """English checks page: reads the same real reports as the Italian /verifiche."""
    ci_path = sg.ROOT / "reports" / "last_ci.json"
    checks_path = sg.ROOT / "reports" / "site_checks.json"

    def _read(path: Path) -> dict[str, Any] | None:
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def _cell(value: Any) -> str:
        if value is None or value == "":
            return "not measured"
        return html.escape(str(value))

    ci = _read(ci_path)
    checks = _read(checks_path)
    body = [
        "<h1>Checks</h1>",
        '<p class="lead">The checks done, with date, command and real numeric result. '
        "This page reads <code>reports/last_ci.json</code> and <code>reports/site_checks.json</code>: "
        "no number is written by hand. Where a check is missing the page writes «not measured».</p>",
    ]
    body.append('<section id="ci"><h2>Last full CI</h2>')
    if not ci:
        body.append('<p class="state"><strong>NOT MEASURED:</strong> reports/last_ci.json missing or unreadable. '
                    "Run <code>nottra-quant ci</code>.</p>")
    else:
        cov = ci.get("coverage_pct")
        cov_text = "not measured" if cov is None else f"{float(cov):.2f}%".replace(".", ",")
        rows_ci = [
            ("Check date", ci.get("checked_at")),
            ("Command", ci.get("command")),
            ("Result", "ok" if ci.get("ok") else "FAILED"),
            ("Ruff", "ok" if ci.get("ruff_ok") else "not measured"),
            ("Tests passed", ci.get("passed")),
            ("Tests skipped", ci.get("skipped")),
            ("Tests failed", ci.get("failed")),
            ("Coverage", cov_text),
        ]
        body.append("<table><thead><tr><th>Item</th><th>Real value</th></tr></thead><tbody>")
        body.extend(f"<tr><td>{html.escape(k)}</td><td>{_cell(v)}</td></tr>" for k, v in rows_ci)
        body.append("</tbody></table>")
        body.append('<p class="muted">Source: reports/last_ci.json, read at build time.</p>')
    body.append("</section>")
    body.append('<section id="curl"><h2>Public pages check (curl)</h2>')
    if not checks:
        body.append('<p class="state"><strong>NOT MEASURED:</strong> reports/site_checks.json missing or unreadable. '
                    "The real HTTP check has not run yet. Command: "
                    "<code>python -m nottra_quant.verifiche --base URL</code>.</p>")
    else:
        body.append(
            f'<p class="muted">Check date: {_cell(checks.get("generated_at"))} · '
            f'Base URL: <code>{_cell(checks.get("base_url"))}</code> · command: '
            f'<code>{_cell(checks.get("command"))}</code>. Result: {_cell(checks.get("ok"))}/'
            f'{_cell(checks.get("total"))} answers 200, {_cell(checks.get("failed"))} different.</p>'
        )
        body.append(
            '<div class="table-wrap" tabindex="0"><table><thead><tr><th>Page</th><th>URL</th><th>HTTP status</th>'
            "<th>Result</th><th>Bytes</th><th>Time ms</th></tr></thead><tbody>"
        )
        for item in checks.get("checks") or []:
            ok = item.get("ok")
            body.append(
                f"<tr><td><code>{_cell(item.get('path'))}</code></td>"
                f'<td><code>{_cell(item.get("url"))}</code></td>'
                f'<td class="n">{_cell(item.get("status"))}</td>'
                f'<td>{"200 ok" if ok else "different from 200"}</td>'
                f'<td class="n">{_cell(item.get("bytes"))}</td>'
                f'<td class="n">{_cell(item.get("elapsed_ms"))}</td></tr>'
            )
        body.append("</tbody></table></div>")
        body.append('<p class="muted">Source: reports/site_checks.json. Every row is a real HTTP request.</p>')
    body.append("</section>")
    body.append(
        "<section id=\"rule\"><h2>Rule and other checks</h2>"
        '<p class="lead">Rule: if a value is missing, the page writes «not measured». '
        "No result is invented or estimated.</p>"
        "<ul>"
        '<li><a href="qualita.html">Quality of the project</a>: function by function.</li>'
        '<li><a href="trasparenza.html">Transparency</a>: every claim with its proof.</li>'
        '<li><a href="limiti.html">Limits</a>: what the system cannot do.</li>'
        "</ul>"
        '<p class="muted">Files read: <code>reports/last_ci.json</code>, '
        "<code>reports/site_checks.json</code>, <code>reports/audit-block46.md</code>.</p></section>"
    )
    return _en_page("verifiche", "Checks", "".join(body))


def render_en_pages(web: dict[str, Any] | None = None, *, now: datetime | None = None) -> dict[str, str]:
    stamp = now or datetime.now(UTC)
    return {
        "index.html": render_en_index(now=stamp),
        "grafico.html": render_en_grafico(web, now=stamp),
        "risultati.html": render_en_risultati(web, now=stamp),
        "perche.html": render_en_perche(web),
        "trasparenza.html": render_en_trasparenza(web, now=stamp),
        "come-funziona.html": render_en_come_funziona(),
        "limiti.html": render_en_limiti(),
        "qualita.html": render_en_qualita(),
        "confronto.html": render_en_confronto(),
        "robustezza.html": render_en_robustezza(),
        "verifiche.html": render_en_verifiche(),
    }
