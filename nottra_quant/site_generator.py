"""Block 33: static public site from the real scanner report.

Reads a real scan (`reports/block31.json` by default) and writes a
small static site in `site/`: the scanner table, plus fixed legal
pages. If the scan file is missing or unreadable, the scanner page
shows a clear "dato non aggiornato" state with no invented numbers.

The user is 14: no accounts, no e-mail form, no analytics, no
cookies, no external fonts or images. Only local files. The site is
a software analysis/simulation tool, never investment advice and
never an order execution service.
"""

from __future__ import annotations

import html
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import scanner_diff
from .design_css import (
    BLOCK64_REVEAL_CSS,
    BLOCK64_REVEAL_JS,
    BLOCK64_SITE_CSS,
    SHARED_CSS,
    SITE_ONLY_CSS,
)
from .transparency import transparency_rows
from .web_export import (
    WEB_READONLY_TEXT,
    collect_web_payloads,
    scan_for_secrets,
    strip_secrets,
    web_json_stale,
)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SCAN = ROOT / "reports" / "block31.json"
DEFAULT_OUT = ROOT / "site"
MAX_STALE_DAYS = 4

LEGAL_TEXT = (
    "nottra-quant è un software di analisi e di simulazione. Non fornisce "
    "consulenza finanziaria e non esegue ordini. Tutti i risultati sono "
    "calcolati su dati storici in paper trading. I rendimenti passati non "
    "dicono nulla sul futuro. L'uso è a proprio rischio."
)

ASSET_NAMES: dict[str, str] = {
    "AAPL": "Apple",
    "BNB": "BNB (crypto)",
    "BTC": "Bitcoin (crypto)",
    "EFA": "ETF azioni fuori USA",
    "ETH": "Ethereum (crypto)",
    "GLD": "ETF oro",
    "GOLD": "Oro (futures)",
    "IWM": "ETF piccole aziende USA",
    "MSFT": "Microsoft",
    "OIL": "Petrolio (futures)",
    "QQQ": "ETF Nasdaq 100",
    "SILVER": "Argento (futures)",
    "SOL": "Solana (crypto)",
    "SP500": "Indice S&P 500",
    "SPY": "ETF S&P 500",
    "TLT": "ETF obbligazioni USA",
    "XRP": "XRP (crypto)",
}


def _fmt_pct(value: Any) -> str:
    if value is None:
        return "non misurato"
    number = float(value)
    sign = "+" if number > 0 else ""
    return f"{sign}{number:.1f}%".replace(".", ",")


def _fmt_num(value: Any, digits: int = 2) -> str:
    if value is None:
        return "non misurato"
    return f"{float(value):,.{digits}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _opt_pct(value: Any, digits: int = 2) -> str:
    if value is None:
        return "non misurato"
    return _fmt_num(value, digits) + "%"


def _fmt_score(value: Any) -> str:
    if value is None:
        return "non misurato"
    return f"{float(value):.4f}".replace(".", ",")


def _fmt_price(value: Any) -> str:
    if value is None:
        return "non misurato"
    return _fmt_num(value, 2)


def _data_day(row: dict[str, Any]) -> str:
    raw = str(row.get("data_at") or "")
    date_part = raw.split(" ")[0].split("T")[0]
    return date_part or "non misurato"


def _is_stale_payload(payload: dict[str, Any] | None, now: datetime) -> bool:
    if not payload:
        return True
    generated = str(payload.get("generated_at") or "")
    try:
        stamp = datetime.fromisoformat(generated.replace("Z", "+00:00"))
    except ValueError:
        return True
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=UTC)
    return (now - stamp).days > MAX_STALE_DAYS


def _source_of(payload: dict[str, Any], asset: str) -> str:
    refresh = payload.get("refresh") or {}
    if isinstance(refresh, dict):
        entry = refresh.get(asset) or {}
        if isinstance(entry, dict):
            return str(entry.get("source") or "")
    return ""


def _age_of(row: dict[str, Any], payload: dict[str, Any]) -> float | None:
    raw = row.get("age_minutes")
    if raw is not None:
        try:
            return float(raw)
        except (TypeError, ValueError):
            pass
    bar_at = _parse_dt(row.get("data_at"))
    generated = _parse_dt(payload.get("generated_at"))
    if bar_at is not None and generated is not None:
        return round((generated - bar_at).total_seconds(), 1) / 60.0
    return None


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


def _rows_from_payload(payload: dict[str, Any]) -> list[dict[str, Any]]:
    removed = set((payload.get("filters") or {}).get("removed_low_volume_assets") or [])
    kept = list(payload.get("kept") or [])
    stale = list(payload.get("stale") or [])
    rows = []
    kept_assets = {str(r.get("asset")) for r in kept}
    handled_assets = set(kept_assets)
    for row in kept:
        asset = str(row.get("asset") or "")
        rows.append(
            {
                "asset": asset,
                "name": ASSET_NAMES.get(asset, asset),
                "market": str(row.get("market") or ""),
                "price": row.get("price"),
                "score": row.get("score"),
                "above": bool(row.get("above_ma200")),
                "mom1": row.get("mom1_pct"),
                "mom3": row.get("mom3_pct"),
                "mom12": row.get("mom12_pct"),
                "vol": row.get("volatility_20d_pct"),
                "relvol": row.get("relative_volume"),
                "data_at": str(row.get("data_at") or ""),
                "data_day": _data_day(row),
                "source": _source_of(payload, asset),
                "age_minutes": _age_of(row, payload),
                "volume_measured": bool(row.get("volume_measured")),
                "reason_text": str(row.get("reason_text") or ""),
                "in_score": True,
                "note": "",
            }
        )
    for row in stale:
        asset = str(row.get("asset") or "")
        if asset in kept_assets:
            continue
        rows.append(
            {
                "asset": asset,
                "name": ASSET_NAMES.get(asset, asset),
                "market": str(row.get("market") or ""),
                "price": row.get("price"),
                "score": row.get("score"),
                "above": bool(row.get("above_ma200")),
                "mom1": row.get("mom1_pct"),
                "mom3": row.get("mom3_pct"),
                "mom12": row.get("mom12_pct"),
                "vol": row.get("volatility_20d_pct"),
                "relvol": row.get("relative_volume"),
                "data_at": str(row.get("data_at") or ""),
                "data_day": _data_day(row),
                "source": _source_of(payload, asset),
                "age_minutes": _age_of(row, payload),
                "volume_measured": bool(row.get("volume_measured")),
                "reason_text": str(row.get("reason_text") or ""),
                "in_score": False,
                "note": "dato non aggiornato: fuori dal punteggio",
            }
        )
        handled_assets.add(asset)
    unavailable = set((payload.get("filters") or {}).get("volume_unavailable_assets") or [])
    # OIL/SILVER style case: in volume_measured list but neither kept,
    # stale, missing, nor a named filter list - handled below.
    for asset in sorted(unavailable):
        if asset in {r["asset"] for r in rows}:
            continue
        rows.append(
            {
                "asset": asset,
                "name": ASSET_NAMES.get(asset, asset),
                "market": "",
                "price": None,
                "score": None,
                "above": False,
                "mom1": None,
                "mom3": None,
                "mom12": None,
                "vol": None,
                "relvol": None,
                "data_at": "",
                "data_day": "non misurato",
                "source": _source_of(payload, asset),
                "age_minutes": None,
                "volume_measured": False,
                "reason_text": "volume non disponibile per questo asset in questa scansione",
                "in_score": False,
                "note": "volume non disponibile: nessun punteggio in questa scansione",
            }
        )
    # Assets the scanner saw and measured but did not keep and did not
    # name in a filter list: show them as out of score, no numbers.
    seen_assets = set((payload.get("filters") or {}).get("volume_measured_assets") or [])
    seen_assets |= {str(r.get("asset")) for r in (payload.get("missing") or [])}
    for asset in sorted(seen_assets - handled_assets - removed):
        rows.append(
            {
                "asset": asset,
                "name": ASSET_NAMES.get(asset, asset),
                "market": "",
                "price": None,
                "score": None,
                "above": False,
                "mom1": None,
                "mom3": None,
                "mom12": None,
                "vol": None,
                "relvol": None,
                "data_at": "",
                "data_day": "non misurato",
                "source": _source_of(payload, asset),
                "age_minutes": None,
                "volume_measured": False,
                "reason_text": "fuori punteggio in questa scansione (filtro volatilità o dettaglio non nel report)",
                "in_score": False,
                "note": "fuori punteggio in questa scansione (filtro volatilità o dettaglio non nel report)",
            }
        )
        handled_assets.add(asset)
    for asset in sorted(removed):
        if asset in handled_assets:
            continue
        rows.append(
            {
                "asset": asset,
                "name": ASSET_NAMES.get(asset, asset),
                "market": "",
                "price": None,
                "score": None,
                "above": False,
                "mom1": None,
                "mom3": None,
                "mom12": None,
                "vol": None,
                "relvol": None,
                "data_at": "",
                "data_day": "non misurato",
                "source": _source_of(payload, asset),
                "age_minutes": None,
                "volume_measured": False,
                "reason_text": "",
                "in_score": False,
                "note": "tolto dal filtro volume: nessun punteggio in questa scansione",
            }
        )
    rows.sort(key=lambda r: (r["score"] is None, -(float(r["score"]) if r["score"] is not None else 0.0)))
    return rows


CSS = SHARED_CSS + SITE_ONLY_CSS + BLOCK64_SITE_CSS + BLOCK64_REVEAL_CSS


SCRIPT = """
const rows=()=>Array.from(document.querySelectorAll('tbody tr[data-asset]'));
function setReason(open){
  document.querySelectorAll('tr.reason-row').forEach(r=>r.classList.remove('open'));
  document.querySelectorAll('tr[data-asset]').forEach(tr=>tr.setAttribute('aria-expanded','false'));
  if(open){const t=document.querySelector('tr.reason-row[data-for="'+open+'"]'); if(t)t.classList.add('open'); const src=document.querySelector('tr[data-asset="'+open+'"]'); if(src)src.setAttribute('aria-expanded','true');}
}
document.querySelectorAll('tbody tr[data-asset]').forEach(tr=>{
  tr.addEventListener('click',()=>{const a=tr.getAttribute('data-asset'); const t=document.querySelector('tr.reason-row[data-for="'+a+'"]'); setReason(t&&t.classList.contains('open')?null:a);});
  tr.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault(); tr.click();}});
});
const q=document.getElementById('q');
if(q){q.addEventListener('input',()=>{const v=q.value.toLowerCase(); rows().forEach(tr=>{tr.style.display=tr.innerText.toLowerCase().includes(v)?'':'none';});});}
let sortKey=null, sortDir=1;
document.querySelectorAll('th button[data-sort]').forEach(btn=>{
  btn.addEventListener('click',()=>{
    const key=btn.getAttribute('data-sort');
    if(sortKey===key){sortDir=-sortDir;}else{sortKey=key;sortDir=1;}
    const tbody=document.querySelector('tbody'); if(!tbody)return;
    const list=rows().map(tr=>({tr:tr, reason:document.querySelector('tr.reason-row[data-for="'+tr.getAttribute('data-asset')+'"]')}));
    list.sort((a,b)=>{
      const av=a.tr.getAttribute('data-'+key)||'', bv=b.tr.getAttribute('data-'+key)||'';
      const an=parseFloat(av), bn=parseFloat(bv);
      let c;
      if(!isNaN(an)&&!isNaN(bn))c=an-bn; else c=av.localeCompare(bv);
      return c*sortDir;
    });
    list.forEach(item=>{tbody.appendChild(item.tr); if(item.reason)tbody.appendChild(item.reason);});
    document.querySelectorAll('th button[data-sort]').forEach(b=>{if(b.parentNode&&b.parentNode.tagName==='TH')b.parentNode.setAttribute('aria-sort','none');});
    if(btn.parentNode&&btn.parentNode.tagName==='TH')btn.parentNode.setAttribute('aria-sort', sortDir>0?'ascending':'descending');
  });
});
"""



CHART_CORE_JS = Path(__file__).with_name("chart_core.js").read_text(encoding="utf-8")
CHART_WEB_SCRIPT = Path(__file__).with_name("chart_web.js").read_text(encoding="utf-8")

SORT_SCRIPT = r"""
(function(){
  "use strict";
  var sortKey=null, sortDir=1;
  var tbody=document.querySelector("tbody"); if(!tbody) return;
  function rows(){ return Array.from(tbody.querySelectorAll("tr")); }
  document.querySelectorAll("th button[data-sort]").forEach(function(btn){
    btn.addEventListener("click", function(){
      var key=btn.getAttribute("data-sort");
      if(sortKey===key){ sortDir=-sortDir; } else { sortKey=key; sortDir=1; }
      var list=rows().map(function(tr){ return {tr:tr, v:tr.getAttribute("data-"+key)||""}; });
      list.sort(function(a,b){
        var an=parseFloat(a.v), bn=parseFloat(b.v); var c;
        if(!isNaN(an)&&!isNaN(bn)) c=an-bn; else c=String(a.v).localeCompare(String(b.v));
        return c*sortDir;
      });
      list.forEach(function(it){ tbody.appendChild(it.tr); });
      document.querySelectorAll("th button[data-sort]").forEach(function(b){ if(b.parentNode&&b.parentNode.tagName==="TH") b.parentNode.setAttribute("aria-sort","none"); });
      if(btn.parentNode&&btn.parentNode.tagName==="TH") btn.parentNode.setAttribute("aria-sort", sortDir>0?"ascending":"descending");
    });
  });
})();
"""

def _transparency_section() -> str:
    rows = transparency_rows()
    if not rows:
        return ""
    items = "".join(
        f"<tr><td>{html.escape(r['claim'])}</td><td><code>{html.escape(r['proof'])}</code></td></tr>"
        for r in rows
    )
    return (
        '<section id="trasparenza"><h2>Trasparenza: cosa dichiariamo e come lo dimostriamo</h2>'
        '<p class="lead">Sinistra: cosa dichiariamo. Destra: la prova che esiste davvero, '
        "con il comando o il file. Limite vero: il software non prevede il futuro e "
        "non dà consigli di investimento.</p>"
        "<table><thead><tr><th>Cosa dichiariamo</th><th>Come lo dimostriamo</th></tr></thead>"
        f"<tbody>{items}</tbody></table></section>"
    )


def _legal_block() -> str:
    return f'<aside class="legal"><p>{LEGAL_TEXT}</p></aside>'


WEB_RULE_HTML = (
    '<div class="state" role="note"><strong>SOLA LETTURA.</strong> '
    + f"{WEB_READONLY_TEXT}</div>"
)


def _site_source_footer() -> str:
    report = _block51_report()
    generated = str((report or {}).get("generated_at") or "non misurato")
    return (
        '<footer class="legal" id="fonte-dati"><p><strong>Fonte e data:</strong> '
        f'dati scanner del {html.escape(generated)} (reports/block51.json, reports/block52.json); '
        'fonti: Coinbase Exchange candele pubbliche 1g, Yahoo Finance chart API candele 1g, '
        'report locali in reports/. Dove un dato manca è scritto «non misurato». '
        'Prove in <a href="qualita.html">/qualita</a> e <a href="trasparenza.html">/trasparenza</a>. '
        'Pagine in inglese: <a href="en/index.html" hreflang="en">English</a>.</p></footer>'
    )


# Block 65: real meta descriptions (Italian) for each site page, keyed by
# page name (the same key used for the English twin). Keep in sync with
# EN_DESCRIPTIONS in site_en.py and with the static pages in site/.
PAGE_DESCRIPTIONS: dict[str, str] = {
    "index": "Scanner pubblico di nottra-quant: 29 mercati, segnali con motivi, "
    "punteggio 0-100 ed esito storico. Solo analisi e simulazione, non consigli.",
    "grafico": "Grafico del prezzo BTC/USD con candele, indicatori e livelli letti "
    "dai dati locali. Strumento di analisi: nessun ordine e nessun consiglio.",
    "risultati": "Risultati del paper trading di nottra-quant: operazioni chiuse, "
    "vincenti, perdenti e guadagno atteso. Dati storici, soldi virtuali.",
    "perche": "Perché nottra-quant non promette l'85% di vincite: limiti veri "
    "dell'analisi tecnica e numeri misurati, senza illusioni.",
    "trasparenza": "Trasparenza di nottra-quant: cosa dichiariamo e la prova con "
    "comando o file per ogni dichiarazione. Solo paper trading.",
    "come-funziona": "Come funziona nottra-quant: dati pubblici, regole scritte, "
    "punteggio, rischi e controlli. Solo simulazione, nessun ordine reale.",
    "limiti": "Limiti di nottra-quant: cosa il sistema non può fare, errori "
    "possibili e casi in cui i numeri non bastano.",
    "qualita": "Qualità di nottra-quant: controlli automatici, prove eseguite e "
    "problemi trovati. Ogni numero viene da un test misurato.",
    "confronto": "Confronto tra nottra-quant e altre fonti o strategie semplici: "
    "stessi dati, stesse regole, numeri misurati.",
    "robustezza": "Robustezza di nottra-quant: prova su più periodi, costi e "
    "slippage per vedere se i risultati tengono.",
    "verifiche": "Verifiche di nottra-quant: elenco dei controlli eseguiti, "
    "comandi e risultati, con ciò che non è stato misurato.",
}

FAVICON_LINKS = (
    '<link rel="icon" href="/favicon.ico" sizes="any">\n'
    '<link rel="icon" href="/favicon.svg" type="image/svg+xml">\n'
    '<link rel="apple-touch-icon" href="/apple-touch-icon.png">\n'
)


def _page(
    title: str, body: str, *, en: str | None = None, description: str | None = None
) -> str:
    lang_link = (
        f'<a class="lang-switch" href="en/{en}.html" hreflang="en" lang="en">English</a>'
        if en else ""
    )
    desc = description or PAGE_DESCRIPTIONS.get(en or "index") or PAGE_DESCRIPTIONS["index"]
    return (
        "<!doctype html>\n"
        '<html lang="it">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f'<meta name="description" content="{html.escape(desc, quote=True)}">\n'
        f"{FAVICON_LINKS}"
        f"<title>{html.escape(title)} — nottra-quant</title>\n"
        f"<style id=\"b64-style\">{CSS}</style>\n</head>\n<body>\n<main class=\"site-main\" id=\"contenuto\">\n"
        "<header><h1>nottra-quant — scanner pubblico</h1><a href=\"#contenuto\">Salta al contenuto</a>"
        '<nav class="topnav" aria-label="sezioni">'
        '<a href="index.html">Scanner</a>'
        '<a href="grafico.html">Grafico</a>'
        '<a href="risultati.html">Risultati</a>'
        '<a href="perche.html">Perché non l\'85%</a>'
        '<a href="trasparenza.html">Trasparenza</a>'
        '<a href="come-funziona.html">Come funziona</a>'
        '<a href="limiti.html">Limiti</a>'
        '<a href="qualita.html">Qualità</a>'
        '<a href="confronto.html">Confronto</a>'
        '<a href="robustezza.html">Robustezza</a>'
        '<a href="verifiche.html">Verifiche</a>'
        f"{lang_link}</nav></header>\n"
        f"{body}\n{_site_source_footer()}\n{WEB_RULE_HTML}\n{_legal_block()}\n</main>\n"
        f"<script id=\"b64-reveal\">{BLOCK64_REVEAL_JS}</script>\n</body>\n</html>\n"
    )


ENGLISH_PAGE_LINKS: tuple[tuple[str, str], ...] = (
    ("index", "Scanner"), ("grafico", "Chart"), ("risultati", "Results"),
    ("perche", "Why not 85%"), ("trasparenza", "Transparency"),
    ("come-funziona", "How it works"), ("limiti", "Limits"), ("qualita", "Quality"),
    ("confronto", "Compare"), ("robustezza", "Robustness"), ("verifiche", "Checks"),
)


def _english_links_section() -> str:
    links = " · ".join(
        f'<a href="en/{name}.html" hreflang="en" lang="en">{label}</a>'
        for name, label in ENGLISH_PAGE_LINKS
    )
    return (
        '<section id="english"><h2>Read in English</h2>'
        '<p class="lead">Tutte le pagine del sito sono disponibili anche in inglese, con gli stessi numeri: '
        f"{links}.</p>"
        '<p class="muted">Ogni pagina ha il selettore Italiano / English nella barra di navigazione.</p></section>'
    )


def render_index(payload: dict[str, Any] | None, *, now: datetime | None = None) -> str:
    stamp = now or datetime.now(UTC)
    if payload is None or _is_stale_payload(payload, stamp):
        body = (
            "<h1>Scanner — fatti, non previsioni</h1>"
            '<p class="lead">Mercati guardati dai dati storici. Il punteggio ordina i fatti: non prevede il futuro.</p>'
            '<p class="state"><strong>DATO NON AGGIORNATO.</strong> '
            "L'ultima scansione valida non è disponibile o è troppo vecchia. "
            "Nessun numero viene mostrato per non inventare dati. "
            "Riprova più tardi oppure esegui una nuova scansione.</p>"
        )
        return _page("Scanner", body, en="index")
    body = (
        "<h1>Scanner — fatti, non previsioni</h1>"
        '<p class="lead">Scanner Block 51: 29 mercati, motivi con numeri veri, esito storico e punteggio. '
        "Il punteggio ordina i fatti: non prevede il futuro.</p>"
    )
    body += render_block51_section(now=stamp)
    report = _block51_report()
    if report and report.get("rows"):
        body += (
            f'<p class="muted"><a href="scanner51.csv" download>Scarica i {len(report["rows"])} mercati in CSV</a> '
            "(prezzo, ora, variazione, segnale, regola, punteggio, esito, fonte: stessi dati della tabella). "
            '<a href="scanner51.json" download>Scarica JSON compatto (scanner)</a>: stessi campi, con data, ora, '
            'fonte e «non misurato» dove manca un dato. '
            '<a href="risultati.json" download>Scarica JSON compatto (risultati)</a>.</p>'
        )
    body += _english_links_section()
    body += _transparency_section()
    return _page("Scanner", body, en="index")


def _block51_report() -> dict[str, Any] | None:
    path = ROOT / "reports" / "block51.json"
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("available") else None


def render_scanner_csv() -> str:
    """Open data export of the scanner table: same rows as the page, with time and source."""
    import csv
    import io

    report = _block51_report()
    headers = [
        "generated_at", "asset", "name", "kind", "price", "currency", "price_at",
        "change_pct", "signal", "rule", "rule_label", "entry_status", "blocked_rule_label",
        "score", "source", "reason",
    ]
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(headers)
    if not report:
        writer.writerow(["non misurato"] + ["non misurato"] * (len(headers) - 1))
        return out.getvalue()
    generated = str(report.get("generated_at") or "non misurato")

    def cell(value: Any) -> str:
        if value is None or value == "":
            return "non misurato"
        return str(value)

    for row in report.get("rows") or []:
        writer.writerow([
            generated, cell(row.get("asset")), cell(row.get("name")), cell(row.get("kind")),
            cell(row.get("price")), cell(row.get("currency")), cell(row.get("price_at")),
            cell(row.get("change_pct")), cell(row.get("signal")), cell(row.get("rule")),
            cell(row.get("rule_label")), cell(row.get("entry_status")),
            cell(row.get("blocked_rule_label")), cell(row.get("score")), cell(row.get("source")),
            cell(row.get("reason")),
        ])
    return out.getvalue()


def _json_light(value: Any) -> Any:
    """Replace missing values with 'non misurato' so compact JSON never has nulls."""
    if value is None or value == "":
        return "non misurato"
    if isinstance(value, dict):
        return {str(k): _json_light(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_light(v) for v in value]
    return value


SCANNER_JSON_FIELDS: tuple[str, ...] = (
    "asset", "name", "kind", "price", "currency", "price_at", "change_pct", "signal",
    "rule", "rule_label", "entry_status", "blocked_rule_label", "score", "source", "reason",
)
RISULTATI_JSON_FIELDS: tuple[str, ...] = (
    "total", "closed", "wins", "losses", "invalidations", "expired_open", "unknown", "open",
    "win_pct_all", "loss_pct_all", "invalidation_pct_all", "unknown_pct_all", "avg_gain",
    "avg_loss", "gain_loss_ratio", "expectancy", "net_pnl",
)


def render_scanner_json() -> str:
    """Block 54: compact public JSON of the scanner rows, same numbers as the page."""
    report = _block51_report()
    if not report:
        payload = {
            "available": False,
            "generated_at": "non misurato",
            "source": "reports/block51.json",
            "rule": "dove un dato manca è scritto non misurato",
            "rows": [],
        }
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str)
    rows = []
    for row in report.get("rows") or []:
        item = {field: _json_light(row.get(field)) for field in SCANNER_JSON_FIELDS}
        rows.append(item)
    payload = {
        "available": True,
        "generated_at": _json_light(report.get("generated_at")),
        "source": "reports/block51.json",
        "data_mode": _json_light(report.get("data_mode")),
        "data_period": _json_light(report.get("data_period") or {}),
        "sources": _json_light(report.get("sources") or []),
        "summary": _json_light(report.get("summary") or {}),
        "rule": "dove un dato manca è scritto non misurato",
        "rows": rows,
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str)


def render_risultati_json(web: dict[str, Any] | None = None) -> str:
    """Block 54: compact public JSON of the paper results summary."""
    res = (web or {}).get("results") or {}
    if not res.get("available"):
        payload = {
            "available": False,
            "generated_at": _json_light((web or {}).get("generated_at")),
            "source": "reports/paper_results.json",
            "rule": "dove un dato manca è scritto non misurato",
            "results": dict.fromkeys(RISULTATI_JSON_FIELDS, "non misurato"),
        }
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str)
    payload = {
        "available": True,
        "generated_at": _json_light(res.get("generated_at") or (web or {}).get("generated_at")),
        "source": _json_light(res.get("source")),
        "rule": "dove un dato manca è scritto non misurato",
        "results": {field: _json_light(res.get(field)) for field in RISULTATI_JSON_FIELDS},
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str)


def _b51_num(value: Any, digits: int = 2, signed: bool = False) -> str:
    if value is None:
        return "non misurato"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "non misurato"
    sign = "+" if signed and number > 0 else ""
    return f"{sign}{number:.{digits}f}".replace(".", ",")


def _b51_price(value: Any) -> str:
    if value is None:
        return "non misurato"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "non misurato"
    digits = 2 if abs(number) >= 1000 else (4 if abs(number) >= 1 else 6)
    return _b51_num(number, digits)


def _b51_when(value: Any) -> str:
    text = str(value or "")
    if not text:
        return "non misurato"
    return text.replace("T", " ")[:16] + " UTC" if "+" in text or "Z" in text else text[:16]


def _b51_history_cell(hist: dict[str, Any] | None) -> str:
    if not hist:
        return "non misurato"
    parts = []
    for window in ("30", "60", "100"):
        stat = (hist.get("windows") or {}).get(window) or {}
        if stat.get("measured"):
            parts.append(
                f"{window}: {stat['target_hit_count']}/{stat['evaluated']} "
                f"({_b51_num(stat['target_hit_pct'], 1)}%), "
                f"{_b51_num(stat['avg_gain_pct'], 2, signed=True)}%, "
                f"{_b51_num(stat['avg_time_bars'], 1)} sedute"
            )
        else:
            parts.append(f"{window}: non misurato")
    return " · ".join(parts)


def render_diff_section(diff: dict[str, Any] | None = None) -> str:
    """Block 54: real change vs the previous saved scan, or a clear no-previous note."""
    data = diff if isinstance(diff, dict) else scanner_diff.load_scanner_diff()
    head = '<section id="variazione-giro"><h3>Variazione rispetto al giro precedente</h3>'
    cur = html.escape(str(data.get("current_generated_at") or "non misurato"))
    src_cur = html.escape(str(data.get("source_current") or "reports/block51.json"))
    if not data.get("available"):
        reason = html.escape(str(data.get("reason") or scanner_diff.NO_PREVIOUS_REASON))
        return (
            head
            + f'<p class="state"><strong>Variazione non disponibile:</strong> {reason}.</p>'
            + f'<p class="muted">Giro corrente: {cur} (fonte: {src_cur}). '
            "Regola: dove un dato manca è scritto «non misurato»; nessun giro precedente viene inventato.</p></section>"
        )
    prev = html.escape(str(data.get("previous_generated_at") or "non misurato"))
    src_prev = html.escape(str(data.get("source_previous") or "reports/block51_previous.json"))
    counts = data.get("counts") or {}
    parts = [
        head,
        f'<p class="muted">Giro corrente: {cur} (fonte: {src_cur}). Giro precedente: {prev} '
        f"(fonte: {src_prev}). Stessi mercati, stesse regole; solo differenze misurate.</p>",
        '<div class="cards">',
    ]
    for label, key in (
        ("Nuovi entrati", "added"), ("Usciti", "removed"), ("Punteggio salito", "score_up"),
        ("Punteggio sceso", "score_down"), ("Segnale cambiato", "signal_changed"),
        ("Esito motore cambiato", "entry_changed"), ("Invariati", "unchanged"),
    ):
        val = counts.get(key)
        parts.append(
            f'<div class="card"><p class="label">{label}</p><p class="value">'
            f'{"non misurato" if val is None else html.escape(str(val))}</p></div>'
        )
    parts.append("</div>")

    def items_html(items: list[dict[str, Any]]) -> str:
        if not items:
            return "<p class=\"muted\">Nessuna.</p>"
        out = ["<ul>"]
        for item in items:
            asset = html.escape(str(item.get("asset") or "non misurato"))
            if "delta" in item:
                out.append(
                    f"<li><strong>{asset}</strong>: {_b51_num(item.get('previous'), 2)} → "
                    f"{_b51_num(item.get('current'), 2)} ({_b51_num(item.get('delta'), 2, signed=True)})</li>"
                )
            elif "previous" in item and "current" in item:
                out.append(
                    f"<li><strong>{asset}</strong>: {html.escape(str(item.get('previous')))} → "
                    f"{html.escape(str(item.get('current')))}</li>"
                )
            else:
                sig = html.escape(str(item.get("signal") or "non misurato"))
                entry = html.escape(str(item.get("entry_status") or "non misurato"))
                out.append(f"<li><strong>{asset}</strong>: segnale {sig} · esito motore {entry}</li>")
        out.append("</ul>")
        return "".join(out)

    parts.append("<h4>Nuovi mercati entrati</h4>" + items_html(list(data.get("added") or [])))
    parts.append("<h4>Mercati usciti</h4>" + items_html(list(data.get("removed") or [])))
    parts.append("<h4>Cambi di forza (punteggio)</h4>" + items_html(list(data.get("score_changes") or [])))
    parts.append("<h4>Cambi di direzione o regola (segnale)</h4>" + items_html(list(data.get("signal_changes") or [])))
    parts.append("<h4>Cambi dell'esito motore</h4>" + items_html(list(data.get("entry_changes") or [])))
    parts.append(
        f'<p class="muted">Fonte: {src_cur} e {src_prev}. Data controllo: {cur}. '
        "Dove un valore manca è scritto «non misurato».</p></section>"
    )
    return "".join(parts)


def render_block51_section(*, now: datetime | None = None) -> str:
    """Public Block 51 scanner section, compact and without external links."""
    report = _block51_report()
    if not report:
        return ""
    _ = now
    summary = report.get("summary") or {}
    period = report.get("data_period") or {}
    rows = list(report.get("rows") or [])
    rules = list(report.get("rules") or [])
    generated = _b51_when(report.get("generated_at"))
    html_parts = [
        '<div id="scanner51">',
        "<h2>Scanner Block 51: scanner largo, motivi e punteggio</h2>",
        '<p class="lead">29 mercati: i 17 gia\' seguiti piu\' indici e azioni dalla fonte gratuita. '
        "Ogni segnale mostra il motivo con i numeri veri, la regola che l\'ha generato, l\'esito storico "
        "sugli ultimi 30/60/100 segnali e il punteggio qualita\' 0-100 con cinque componenti. "
        "Un segnale che non passa le regole anti-perdita compare come scartato con la regola che l\'ha fermato. "
        "Nessun segnale e' un consiglio e nessun rendimento e' promesso.</p>",
        '<p class="muted">Ultimo giro: ' + html.escape(generated) + " (modo " + html.escape(str(report.get("data_mode") or "non dichiarato")) + "). ",
        "Dati: Coinbase Exchange candele pubbliche 1g (crypto) e Yahoo Finance chart API, pubblica senza chiave, "
        "candele 1g (indici, azioni, ETF, materie prime). Periodo: "
        + html.escape(str(period.get("first") or "non misurato")) + " - "
        + html.escape(str(period.get("last") or "non misurato")) + ".</p>",
        '<div class="cards">',
    ]
    cards = [
        ("Mercati", summary.get("mercati")),
        ("Ingressi validi", summary.get("ingressi_validi")),
        ("Scartati", summary.get("scartati")),
        ("Punteggio medio", summary.get("punteggio_medio")),
        ("Copertura punteggio", str(_b51_num(summary.get("copertura_punteggio_pct"), 1)) + "%"),
    ]
    for label, value in cards:
        shown = "non misurato" if value is None else (_b51_num(value, 1) if isinstance(value, (int, float)) else str(value))
        html_parts.append(
            f'<div class="card"><p class="label">{html.escape(label)}</p>'
            f'<p class="value">{html.escape(shown)}</p></div>'
        )
    html_parts.append("</div>")
    sources = report.get("sources") or []
    if sources:
        html_parts.append('<p class="muted">Stato fonti: ' + " · ".join(
            html.escape(f"{s.get('label') or s.get('provider')}: {s.get('status')} (ok {s.get('ok')}, errori {s.get('failed')}, cache {s.get('cache')})")
            for s in sources
        ) + ".</p>")
    html_parts.append(render_diff_section())
    html_parts.append(
        '<div class="table-wrap" tabindex="0"><table class="site-scan"><thead><tr>'
        "<th>Mercato</th><th>Prezzo e ora</th><th>Segnale e motivo</th><th>Punteggio</th>"
        "<th>Esito storico regola</th><th>Motore</th></tr></thead><tbody>"
    )
    for row in rows:
        comps = row.get("components") or {}
        if row.get("score") is None:
            score_html = '<span class="badge warn">non misurato</span>'
        else:
            score_html = (
                f"<strong>{_b51_num(row.get('score'), 1)}/100</strong>"
                + "<br><span class=\"muted\">T " + _b51_num((comps.get("trend") or {}).get("value"), 0)
                + " · V " + _b51_num((comps.get("volume") or {}).get("value"), 0)
                + " · Vol " + _b51_num((comps.get("volatility") or {}).get("value"), 0)
                + " · R " + _b51_num((comps.get("regime") or {}).get("value"), 0)
                + " · C " + _b51_num((comps.get("cost") or {}).get("value"), 0) + "</span>"
            )
        sig_cls = "ok" if row.get("signal") == "rialzista" else ("bad" if row.get("signal") == "ribassista" else "")
        status_cls = "ok" if row.get("entry_status") == "ingresso valido" else ("bad" if row.get("entry_status") == "scartato" else "warn")
        blocked = ("<br><span class=\"muted\">" + html.escape(str(row.get("blocked_rule_label") or "")) + "</span>") if row.get("blocked_rule_label") else ""
        price_part = "non misurato" if row.get("price") is None else (
            _b51_price(row.get("price")) + " " + html.escape(str(row.get("currency") or ""))
            + "<br><span class=\"muted\">" + html.escape(_b51_when(row.get("price_at"))) + "</span>"
        )
        change_part = "non misurato" if row.get("change_pct") is None else _b51_num(row.get("change_pct"), 2, signed=True) + "%"
        html_parts.append(
            "<tr><td><strong>" + html.escape(str(row.get("asset") or "")) + "</strong><br>"
            "<span class=\"muted\">" + html.escape(str(row.get("name") or "")) + " · " + html.escape(str(row.get("kind") or ""))
            + "<br>fonte: " + html.escape(str(row.get("source") or "non dichiarata")) + "</span></td>"
            "<td class=\"n\">" + price_part + "<br>" + change_part + "</td>"
            "<td><span class=\"badge " + sig_cls + "\">" + html.escape(str(row.get("signal") or "non misurato")) + "</span> "
            "<span class=\"muted\">" + html.escape(str(row.get("rule_label") or "")) + "</span><br>"
            "<span class=\"muted\">" + html.escape(str(row.get("reason") or "non misurato")) + "</span></td>"
            "<td>" + score_html + "</td>"
            "<td>" + html.escape(_b51_history_cell(row.get("rule_history"))) + "</td>"
            "<td><span class=\"badge " + status_cls + "\">" + html.escape(str(row.get("entry_status") or "non misurato")) + "</span>" + blocked + "</td></tr>"
        )
    html_parts.append("</tbody></table></div>")
    html_parts.append("<h3>Regole dello scanner</h3><ul>")
    for rule in rules:
        html_parts.append("<li><strong>" + html.escape(str(rule.get("label") or "")) + "</strong> (" + html.escape(str(rule.get("id") or "")) + ", " + html.escape(str(rule.get("direction_label") or "")) + "): " + html.escape(str(rule.get("description") or "")) + ".</li>")
    html_parts.append("</ul><h3>Esito storico per regola</h3><div class=\"table-wrap\" tabindex=\"0\"><table class=\"site-scan\"><thead><tr><th>Regola</th><th>Ultimi 30</th><th>Ultimi 60</th><th>Ultimi 100</th></tr></thead><tbody>")
    for item in (report.get("history") or {}).values():
        cells = []
        for window in ("30", "60", "100"):
            stat = (item.get("windows") or {}).get(window) or {}
            if stat.get("measured"):
                cells.append(f"{stat['target_hit_count']}/{stat['evaluated']} target ({_b51_num(stat['target_hit_pct'], 1)}%), guadagno medio {_b51_num(stat['avg_gain_pct'], 2, signed=True)}%, tempo medio {_b51_num(stat['avg_time_bars'], 1)} sedute")
            else:
                cells.append(str(stat.get("reason") or "non misurato"))
        html_parts.append("<tr><td>" + html.escape(str(item.get("label") or "")) + "</td>" + "".join("<td>" + html.escape(c) + "</td>" for c in cells) + "</tr>")
    html_parts.append("</tbody></table></div><p class=\"muted\">Esito: ingresso alla chiusura del segnale, target +2% (rialzista) o -2% (ribassista) toccato da massimo/minimo entro 20 sedute, altrimenti uscita alla chiusura della 20a seduta. Guadagno medio su tutti i segnali chiusi, senza costi. Sotto 30/60/100 segnali chiusi il valore e' non misurato.</p>")
    html_parts.append("<h3>Come si calcola il punteggio</h3><p>" + html.escape(str((report.get("config") or {}).get("score_formula") or "")) + ".</p><ul>"
        "<li><strong>Forza del trend</strong> (25%): ADX 14, 10 o meno = 0, 40 o piu' = 100, lineare in mezzo.</li>"
        "<li><strong>Volume</strong> (20%): volume relativo (ultima seduta / media 20 precedenti), 0,5x = 0, 2,0x = 100.</li>"
        "<li><strong>Volatilita'</strong> (20%): volatilita' annualizzata 20 sedute, 20% o meno = 100, 80% o piu' = 0.</li>"
        "<li><strong>Regime</strong> (20%): in movimento = 100, instabile = 50, piatto = 0.</li>"
        "<li><strong>Costo</strong> (15%): ATR% contro soglia costo (3 x costo totale), 1x soglia = 0, 3x soglia = 100.</li></ul>")
    html_parts.append("<p class=\"muted\">Test aggiunti: <code>tests/test_block51.py</code>; stato delle fonti e storico giri in <code>paper/scanner51/</code>.</p></div>")
    return "".join(html_parts)


def render_come_funziona() -> str:
    body = """
<h1>Come funziona</h1>
<p class="lead">Ogni colonna in parole semplici: cosa è, come si calcola, quando sbaglia.</p>

<h2>Mercato</h2>
<p><strong>Cosa è:</strong> il nome del mercato guardato, per esempio Apple o Bitcoin.</p>
<p><strong>Come si calcola:</strong> è il simbolo usato nei dati storici.</p>
<p><strong>Quando sbaglia:</strong> il simbolo non dice tutto. Due mercati con lo stesso nome corto possono essere diversi.</p>

<h2>Punteggio</h2>
<p><strong>Cosa è:</strong> un numero che ordina i mercati da sembrare più forti a più deboli, solo sui fatti passati.</p>
<p><strong>Come si calcola:</strong> somma pesata di trend, forza a 3 mesi, forza a 12 mesi, forza contro S&amp;P 500 e vicinanza al massimo a 52 settimane. I pesi sono dichiarati nel file di configurazione.</p>
<p><strong>Quando sbaglia:</strong> sempre può sbagliare. Ordina il passato. Non prevede il futuro.</p>

<h2>Trend</h2>
<p><strong>Cosa è:</strong> se il prezzo è sopra o sotto la media degli ultimi 200 giorni.</p>
<p><strong>Come si calcola:</strong> si sommano le chiusure degli ultimi 200 giorni e si divide per 200. Poi si confronta l'ultimo prezzo con questa media.</p>
<p><strong>Quando sbaglia:</strong> la media è lenta. Un prezzo può salire oggi e restare sotto la media per settimane.</p>

<h2>Forza a 1, 3, 12 mesi</h2>
<p><strong>Cosa è:</strong> quanto il prezzo è salito o sceso in quel periodo.</p>
<p><strong>Come si calcola:</strong> ultimo prezzo meno prezzo di 21, 63 o 252 sedute fa, diviso il prezzo vecchio.</p>
<p><strong>Quando sbaglia:</strong> un mese buono non garantisce il mese dopo. I mercati cambiano idea in fretta.</p>

<h2>Volatilità 20 giorni</h2>
<p><strong>Cosa è:</strong> quanto il prezzo si è mosso in modo irregolare negli ultimi 20 giorni.</p>
<p><strong>Come si calcola:</strong> si misurano i movimenti giornalieri, poi si calcola quanto sono lontani dalla loro media. Il risultato è reso annuo.</p>
<p><strong>Quando sbaglia:</strong> bassa volatilità non vuol dire sicuro. Vuol dire solo che in passato si è mosso poco.</p>

<h2>Volume relativo</h2>
<p><strong>Cosa è:</strong> se oggi si è scambiato tanto o poco rispetto al solito.</p>
<p><strong>Come si calcola:</strong> volume dell'ultima seduta diviso la media delle ultime 20 sedute. 1,0 vuol dire normale.</p>
<p><strong>Quando sbaglia:</strong> ogni fonte conta il volume a modo suo. Il confronto ha senso dentro la stessa fonte.</p>

<h2>Data e ora del dato</h2>
<p><strong>Cosa è:</strong> l'ultima seduta presente nei dati storici usati.</p>
<p><strong>Come si calcola:</strong> è la data dell'ultima riga disponibile per quel mercato.</p>
<p><strong>Quando sbaglia:</strong> i dati sono giornalieri. Non sono prezzi in tempo reale.</p>

<h2>Motivo cliccando una riga</h2>
<p><strong>Cosa è:</strong> tre righe costruite dai numeri della tabella.</p>
<p><strong>Come si calcola:</strong> trend e giorni, forza a 3 mesi, volatilità con banda bassa, normale o alta.</p>
<p><strong>Quando sbaglia:</strong> il motivo descrive il passato. Non è una promessa.</p>

<h2>Cosa succede se un dato manca o e' vecchio</h2>
<p><strong>File mancante:</strong> la pagina lo dice con «DATO NON AGGIORNATO» e non mostra numeri inventati.</p>
<p><strong>File corrotto o riga illeggibile:</strong> la riga viene saltata e il problema viene dichiarato; il resto resta leggibile.</p>
<p><strong>Dato vecchio oltre 24 ore:</strong> i livelli di ingresso vengono nascosti e la pagina scrive l'eta' del dato.</p>
<p><strong>Telefono stretto (390 px):</strong> le tabelle scorrono dentro il loro riquadro, il testo va a capo e niente viene tagliato.</p>
"""
    return _page("Come funziona", body, en="come-funziona")


def render_limiti() -> str:
    from .feeds import feeds_table_html, load_report

    report = load_report()
    if report.get("available"):
        tried = list(report.get("exchanges") or [])
        reached = [e for e in tried if e.get("reachable")]
        if reached:
            intro = (
                f"{len(reached)} exchange su {len(tried)} hanno risposto. "
                "Binance, Coinbase e Kraken sono pubblici: nessuna chiave, "
                "nessun account, nessun ordine. Queste righe sono la prova: "
                "ogni prezzo ha la sua data e ora esatta in UTC."
            )
        else:
            intro = (
                "Nessuno dei tre exchange pubblici ha risposto in questa "
                "lettura: i codici HTTP veri stanno sotto la tabella. "
                "Nessun prezzo è inventato."
            )
        feed_block = (
            "<h3>Tre exchange pubblici, provati davvero</h3>"
            f"<p>Lettura del {html.escape(str(report.get('generated_at') or 'non disponibile'))}. "
            f"{intro}</p>"
            f"{feeds_table_html(report)}"
            "<p>Il grafico e l'agente usano il primo exchange raggiungibile, "
            "nell'ordine dichiarato Binance → Coinbase → Kraken, con l'etichetta "
            "del feed e lo scarto dal mercato sopra il prezzo. Se tutti sono giù, "
            "tornano al prezzo di mercato e scrivono il motivo con il codice "
            "HTTP vero.</p>"
            "<p>Cosa resta non misurato: gli ordini veri, i saldi del tuo conto "
            "e il feed del tuo broker. Per quelli serve un collegamento in sola "
            "lettura con le tue chiavi, che questo blocco non usa.</p>"
        )
    else:
        feed_block = (
            "<h3>Tre exchange pubblici</h3>"
            f"<p>Non misurato in questa copia: {html.escape(str(report.get('reason') or 'nessuna lettura salvata'))}.</p>"
        )
    body = f"""
<h1>Limiti</h1>
<p class="lead">Cosa questo software non sa fare. Leggilo prima di credere ai numeri.</p>
<ul>
<li>Non sa prevedere il futuro.</li>
<li>Non sa dare consigli di investimento.</li>
<li>Non esegue ordini. Non compra e non vende.</li>
<li>Non usa prezzi tick per tick: il prezzo mostrato è l'ultima quotazione disponibile con data e ora; i segnali usano candele giornaliere chiuse.</li>
<li>Non conosce le tue tasse, i tuoi costi, i tuoi obiettivi.</li>
<li>Il punteggio descrive il passato. Può sbagliare spesso.</li>
<li>Se un dato manca, la pagina lo dice. Non inventa numeri.</li>
<li>Se la scansione è troppo vecchia, la pagina mostra lo stato di dato non aggiornato.</li>
<li>Il volume arriva dalle fonti che rispondono. Se una fonte non dà volume per un mercato, quel mercato lo dichiara da solo.</li>
<li>Le notizie non sono usate per decidere. Servono solo come contesto quando sono presenti.</li>
<li>La versione web è in sola lettura: nessun ordine, nessuna chiave, nessuna modifica di configurazione, nessun endpoint che scrive.</li>
<li>Le chiavi dell'exchange e l'esecuzione restano solo sul PC dell'utente. Controllare da remoto significa tunnel privato al PC acceso, mai chiavi nel cloud.</li>
<li>Se il file dati web ha più di 24 ore, le pagine lo scrivono in cima e non mostrano i livelli di ingresso.</li>
<li>Robustezza (Blocco 52): fuori campione il motore ha 91 operazioni, meno delle 100 richieste; non è promosso. Dettagli in /robustezza.</li>
</ul>
<h2 id="perche-il-feed-conta">Perché il feed conta</h2>
<p class="lead">Un target preso sul feed del broker è valido su quel conto e non sul mercato. Il prezzo che vedi dice sempre da dove viene: «prezzo di mercato» quando non c'è nessun exchange collegato, oppure il nome del feed collegato, con l'età del dato.</p>
<p>Esempio vero, dichiarato come prova simulata del Blocco 42: sul segnale dell'11 novembre lo scarto tra feed broker e mercato era di circa 110 punti sull'oro. Nella nostra prova con feed simulato dichiarato: XAU/USD mercato simulato 2640, feed broker simulato 2750, scarto +110 punti (+4,1667%). La soglia dichiarata è 0,2%: oltre quella soglia la pagina lo evidenzia e dice che i due mondi non coincidono e i risultati non sono confrontabili. L'esempio simulato resta la storia del Blocco 42, separata dalla misura vera qui sotto.</p>
{feed_block}
<p>Se colleghi un exchange in sola lettura, i prezzi del grafico e dell'agente vengono da lì, non da Yahoo. Accanto al prezzo del feed vedi sempre il prezzo di mercato, lo scarto in punti o pip e la fonte di entrambi. Ogni operazione paper salva il feed usato: statistiche su feed diversi sono dichiarate come miste, mai sommate in silenzio.</p>
<p>{LEGAL_TEXT}</p>
"""
    return _page("Limiti", body, en="limiti")


def _web_header(web: dict[str, Any] | None, *, now: datetime | None) -> str:
    """Generation stamp on top of every web page; stale is loud."""
    if not web:
        return (
            '<p class="state"><strong>DATO NON AGGIORNATO.</strong> '
            "Il file dati web non esiste o non è leggibile. "
            "Nessun numero viene mostrato.</p>"
        )
    generated = str(web.get("generated_at") or "non disponibile")
    if web_json_stale(web.get("generated_at"), now=now):
        return (
            '<p class="state"><strong>DATO TROPPO VECCHIO (oltre 24 ore).</strong> '
            f"Generato il {html.escape(generated)}. I livelli di ingresso "
            "non vengono mostrati finché i dati non sono rigenerati.</p>"
        )
    return f'<p class="muted">Generato il {html.escape(generated)} (file dati web).</p>'


def _web_age_note(web: dict[str, Any] | None, *, now: datetime | None) -> str:
    return _web_header(web, now=now)


def render_grafico(web: dict[str, Any] | None, *, now: datetime | None = None) -> str:
    """Block 44 chart page: real candles, declared feed, declared time zone."""
    stamp = now or datetime.now(UTC)
    body = (
        "<h1>Grafico</h1>"
        '<p class="lead">Candele vere dalla catena dichiarata (Binance → Coinbase → '
        "Kraken → mercato), niente candele inventate. Feed, età del dato e fuso "
        "orario sono scritti sul grafico: nessuna ora nascosta.</p>"
        f"{_web_age_note(web, now=stamp)}"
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
        '<label>Strumento<select id="web-sym" aria-label="Strumento"></select></label>'
        '<label>Periodo<select id="web-tf" aria-label="Periodo"></select></label>'
        '<label>Fuso orario<select id="web-tz" aria-label="Fuso orario"></select></label>'
        '<fieldset class="chart-ind"><legend>Indicatori</legend>'
        '<label><input type="checkbox" id="web-sma20"> SMA 20</label>'
        '<label><input type="checkbox" id="web-sma50" checked> SMA 50</label>'
        '<label><input type="checkbox" id="web-sma200"> SMA 200</label>'
        '<label><input type="checkbox" id="web-rsi"> RSI 14</label>'
        "</fieldset>"
        '<button id="web-reset" type="button">Vista iniziale</button>'
        "</div>"
        '<p id="web-chart-meta" aria-live="polite">Caricamento…</p>'
        '<div id="web-chart-wrap" class="chart-wrap">'
        '<canvas id="web-chart" role="img" tabindex="0" '
        'aria-label="Grafico a candele con prezzi, feed e fuso dichiarati"></canvas>'
        '<div id="web-chart-tip" class="chart-tip" style="display:none"></div>'
        "</div>"
        '<p id="web-chart-cross" class="muted" aria-live="polite">'
        "Mirino: passa il mouse sul grafico per prezzo e ora sotto il cursore. "
        "Trascina per spostare, rotella o pinch per lo zoom, doppio clic per la vista iniziale.</p>"
        '<div id="web-chart-legend" class="chart-legend"></div>'
        f"<script>{CHART_CORE_JS}</script>"
        f"<script>{CHART_WEB_SCRIPT}</script>"
    )
    return _page("Grafico", body, en="grafico")



def _held_text(diag: dict[str, Any]) -> str:
    held = diag.get("held_longer") or {}
    if held.get("would_win") is not None:
        return (
            f"{held.get('would_win')} su {held.get('checked_with_data')} perdite controllate "
            f"({held.get('would_win_pct')}%, granularità {held.get('granularity')}, "
            f"fonte {held.get('source')})"
        )
    return str(diag.get("would_win_if_held_longer") or "non misurato")


def render_risultati(web: dict[str, Any] | None, *, now: datetime | None = None) -> str:
    stamp = now or datetime.now(UTC)
    res = (web or {}).get("results") or {}
    body = ["<h1>Risultati (versione web)</h1>"]
    body.append(
        '<p class="lead">Registro paper onesto: il denominatore è TUTTE le '
        "operazioni. Invalidazioni contate come perdite, le perdite restano "
        "in vista. I risultati passati di simulazione non promettono "
        "rendimenti futuri.</p>"
    )
    body.append(_web_age_note(web, now=stamp))
    if not res.get("available"):
        body.append(
            '<p class="state"><strong>DATO NON AGGIORNATO.</strong> '
            "Nessun registro disponibile nel file dati web. "
            "Nessun numero viene mostrato.</p>"
        )
        body.append(render_block50_section())
        return _page("Risultati", "".join(body), en="risultati")
    body.append(
        '<p class="muted"><a href="risultati.json" download>Scarica i risultati in JSON compatto</a> '
        "(data, fonte, «non misurato» dove manca un dato).</p>"
    )
    cards = [
        ("Operazioni (tutte)", res.get("total")),
        ("Chiuse", res.get("closed")),
        ("In attivo, % su tutte", _pct(res.get("win_pct_all"))),
        ("In perdita, % su tutte", _pct(res.get("loss_pct_all"))),
        ("Invalidazioni", res.get("invalidations")),
        ("Ignote / scadute", res.get("unknown")),
        ("Guadagno medio", _num(res.get("avg_gain"))),
        ("Perdita media", _num(res.get("avg_loss"))),
        ("Rapporto guadagno/perdita medi", res.get("gain_loss_ratio")),
        ("Risultato atteso per operazione", _num(res.get("expectancy"))),
        ("P&L netto simulato", _num(res.get("net_pnl"))),
    ]
    body.append('<div class="cards">' + "".join(
        f'<div class="card"><p class="label">{html.escape(k)}</p>'
        f'<p class="value">{html.escape(str(v))}</p></div>' for k, v in cards
    ) + "</div>")
    body.append(f'<p class="muted">{html.escape(str(res.get("label") or ""))} '
                f"{html.escape(str(res.get("source") or ""))} · "
                f"{html.escape(str(res.get("note") or ""))}</p>")


    diag = (web or {}).get("diagnosis") or {}
    if diag.get("available"):
        per_day = ", ".join(
            f"{html.escape(str(k))}: {html.escape(str(v))}"
            for k, v in (diag.get("per_day") or {}).items()
        ) or "non misurato"
        body.append(
            '<section><h2>Perché agente perdeva (diagnosi, fase 1)</h2>'
            f'<p class="lead">{html.escape(str(diag.get("label") or ""))}</p>'
            '<div class="cards">'
            + "".join([
                f'<div class="card"><p class="label">Operazioni al giorno</p><p class="value">{html.escape(str(diag.get("avg_per_day")))}</p><p class="sub">{per_day}</p></div>',
                f'<div class="card"><p class="label">Durata media in posizione</p><p class="value">{html.escape(str(diag.get("hold_minutes_avg")))} min</p><p class="sub">mediana {html.escape(str(diag.get("hold_minutes_median")))} min</p></div>',
                f'<div class="card"><p class="label">Rientri entro 5 min</p><p class="value">{html.escape(str(diag.get("reentry_under_5min")))}/{html.escape(str(diag.get("gaps_measured")))}</p><p class="sub">entro 15 min: {html.escape(str(diag.get("reentry_under_15min")))}</p></div>',
                f'<div class="card"><p class="label">Costo di andata e ritorno</p><p class="value">{html.escape(str(diag.get("round_trip_cost_bps")))} punti base</p><p class="sub">movimento medio {html.escape(str(diag.get("avg_move_bps")))} punti base: il costo è {html.escape(str(diag.get("cost_share_of_move")))} volte il movimento mediano</p></div>',
            ])
            + "</div>"
            f'<p class="muted">Perdite che sarebbero diventate vincenti restando aperte più a lungo: {html.escape(_held_text(diag))}.</p>'
            "</section>"
        )

    study = (web or {}).get("config_study") or {}
    if study.get("available"):
        bv = study.get("best_verification") or {}
        bs = study.get("best_selection") or {}
        targets = study.get("targets_declared") or {}
        body.append(
            '<section><h2>Studio di configurazione (fase 3): certificato paper, non un consiglio</h2>'
            f'<p class="lead">Periodo di scelta: {html.escape(str((study.get("selection_period") or {}).get("from")))} .. {html.escape(str((study.get("selection_period") or {}).get("to")))} — griglia: target {html.escape(str(bs.get("target_atr")))} × ATR, invalidazione {html.escape(str(bs.get("stop_atr")))} × ATR, '
            f'{html.escape(str(bs.get("n")))} operazioni, vincenti {html.escape(str(bs.get("win_rate_pct")))}%, guadagno medio {html.escape(str(bs.get("avg_win_pct")))}%, perdita media {html.escape(str(bs.get("avg_loss_pct")))}%, rapporto {html.escape(str(bs.get("win_loss_ratio")))}, risultato atteso {html.escape(str(bs.get("expectancy_pct")))}%.</p>'
            f'<p>Verifica mai vista ({html.escape(str((study.get("verification_period") or {}).get("from")))} .. {html.escape(str((study.get("verification_period") or {}).get("to")))}): '
            f'{html.escape(str(bv.get("n")))} operazioni, vincenti {html.escape(str(bv.get("win_rate_pct")))}%, guadagno medio {html.escape(str(bv.get("avg_win_pct")))}%, perdita media {html.escape(str(bv.get("avg_loss_pct")))}%, rapporto {html.escape(str(bv.get("win_loss_ratio")))}, risultato atteso {html.escape(str(bv.get("expectancy_pct")))}%, drawdown massimo {html.escape(str(bv.get("max_drawdown_pct")))}%.</p>'
            f'<p class="muted">Obiettivo dichiarato (85% vincenti, rapporto almeno {html.escape(str(targets.get("win_loss_ratio_min")))}, risultato atteso positivo): <strong>NON raggiunto</strong> sulla verifica. Il miglior numero vero è sopra, scritto com e. Nessun periodo è stato cambiato per farlo uscire.</p>'
            "</section>"
        )
        euro = study.get("euro_table_verification") or []
        if euro:
            rows_e = "".join(
                f"<tr><td>{html.escape(str(r.get('balance_eur')))} €</td>"
                f'<td class="n">{html.escape(str(r.get("left_eur")))} €</td></tr>'
                for r in euro
            )
            body.append(
                '<section><h2>Il conto in euro (fase 4)</h2>'
                '<p class="lead">Rischio 1% per operazione, 100 operazioni, con le operazioni di verifica ripetute in ordine. Simulazione paper: non è una promessa.</p>'
                "<table><thead><tr><th>Capitale di partenza</th><th>Soldi in mano dopo 100 operazioni</th></tr></thead>"
                f"<tbody>{rows_e}</tbody></table></section>"
            )

    scaling = (web or {}).get("scaling_study") or {}
    if scaling.get("available"):
        def _fmt_cell(rowd: dict[str, Any] | None, key: str) -> str:
            if not rowd:
                return "non misurato"
            v = rowd.get(key)
            return "non misurato" if v is None else str(v)

        rows39 = []
        for sym, ent in (scaling.get("per_symbol") or {}).items():
            if not ent.get("available"):
                rows39.append(
                    f"<tr><td>{html.escape(sym)}</td><td>{html.escape(str(ent.get('round_trip_pct')))}%</td>"
                    "<td>non misurato</td><td colspan=\"6\">"
                    f"{html.escape(str(ent.get('reason') or 'dati non disponibili'))}</td></tr>"
                )
                continue
            for when, label in (("before", "prima"), ("after", "dopo")):
                blk = ent.get(when) or {}
                sel = blk.get("best_selection") or {}
                ver = blk.get("best_verification") or {}
                rows39.append(
                    f"<tr><td>{html.escape(sym)}</td><td>{html.escape(str(ent.get('round_trip_pct')))}%</td>"
                    f"<td>{label}</td>"
                    f"<td>{html.escape(str(sel.get('n')))} opr. scelta, vincenti {html.escape(_fmt_cell(sel, 'win_rate_pct'))}%, atteso {html.escape(_fmt_cell(sel, 'expectancy_pct'))}%</td>"
                    f"<td>{html.escape(str(ver.get('n')))} opr. verifica, vincenti {html.escape(_fmt_cell(ver, 'win_rate_pct'))}%</td>"
                    f"<td>guadagno medio {html.escape(_fmt_cell(ver, 'avg_win_pct'))}%</td>"
                    f"<td>perdita media {html.escape(_fmt_cell(ver, 'avg_loss_pct'))}%</td>"
                    f"<td>rapporto {html.escape(_fmt_cell(ver, 'win_loss_ratio'))}</td>"
                    f"<td>atteso {html.escape(_fmt_cell(ver, 'expectancy_pct'))}%</td></tr>"
                )
        reached = scaling.get("objective_85_reached")
        reached_text = "raggiunto" if reached else "NON raggiunto"
        btc_after = ((scaling.get("per_symbol") or {}).get("BTC/USD") or {}).get("after") or {}
        euro39 = btc_after.get("euro_table_verification") or []
        euro39_html = ""
        if euro39:
            cells = "".join(
                f"<tr><td>{html.escape(str(r.get('balance_eur')))} €</td>"
                f'<td class="n">{html.escape(str(r.get("left_eur")))} €</td></tr>'
                for r in euro39
            )
            euro39_html = (
                "<h3>Il conto in euro (Blocco 39, BTC dopo uscita a pezzi)</h3>"
                "<p class=\"lead\">Rischio 1% per operazione, 100 operazioni, con le operazioni di "
                "verifica ripetute in ordine. Simulazione paper: non è una promessa.</p>"
                "<table><thead><tr><th>Capitale di partenza</th><th>Soldi in mano dopo 100 operazioni</th></tr></thead>"
                f"<tbody>{cells}</tbody></table>"
            )
        body.append(
            "<section><h2>Uscita a pezzi per simbolo (Blocco 39): certificato paper, non un consiglio</h2>"
            "<p class=\"lead\">Metà posizione al primo target, il resto con stop in trailing dal "
            "pareggio o al secondo target (doppia distanza). Prima e dopo sullo stesso periodo di "
            "scelta e sullo stesso periodo di verifica mai visto. Il vincitore è scelto per atteso "
            "positivo fuori campione, mai per il solo win rate alto in prova: un win rate alto con "
            "atteso negativo non è una vittoria.</p>"
            "<table><thead><tr><th>Simbolo</th><th>Costo di giro usato</th><th>Fase</th>"
            "<th>Scelta</th><th>Verifica: vincenti</th><th>Guadagno medio verifica</th>"
            "<th>Perdita media verifica</th><th>Rapporto verifica</th><th>Atteso verifica</th></tr></thead>"
            f"<tbody>{''.join(rows39)}</tbody></table>"
            f'<p class="muted">Obiettivo dichiarato (85% vincenti, rapporto almeno 0,76, atteso positivo) sulla verifica BTC dopo uscita a pezzi: <strong>{reached_text}</strong>. I costi FX ed ETF sono ipotesi dichiarate nel report, non misure di mercato. I numeri veri sono sopra, scritti come sono.</p>'
            f"{euro39_html}"
            "</section>"
        )

    wf40 = (web or {}).get("walkforward40") or {}
    if wf40.get("available"):
        def _c40(rowd: dict[str, Any] | None, key: str) -> str:
            if not rowd:
                return "non misurato"
            v = rowd.get(key)
            return "non misurato" if v is None else str(v)

        rows40 = []
        for sym40, ent40 in (wf40.get("per_symbol") or {}).items():
            if not ent40.get("available"):
                rows40.append(
                    f"<tr><td>{html.escape(sym40)}</td><td>{html.escape(str(ent40.get('round_trip_pct')))}%</td>"
                    "<td>non misurato</td><td colspan=\"8\">"
                    f"{html.escape(str(ent40.get('reason') or 'dati non disponibili'))}</td></tr>"
                )
                continue
            big40 = ent40.get("big_verification") or {}
            res40 = big40.get("result") or {}
            oos40 = res40.get("oos_from_2024") or {}
            enough40 = "campione sufficiente (&gt;=100)" if big40.get("enough_trades") else "campione non sufficiente (&lt;100)"
            rows40.append(
                f"<tr><td>{html.escape(sym40)}</td><td>{html.escape(str(ent40.get('round_trip_pct')))}%</td>"
                f"<td>{html.escape(str(big40.get('trades')))} opr. dal {html.escape(str(big40.get('start_used')))} ({enough40})</td>"
                f"<td>{html.escape(_c40(res40, 'win_rate_pct'))}% su {html.escape(str(big40.get('trades')))}</td>"
                f"<td>{html.escape(_c40(res40, 'avg_win_pct'))}%</td>"
                f"<td>{html.escape(_c40(res40, 'avg_loss_pct'))}%</td>"
                f"<td>{html.escape(_c40(res40, 'win_loss_ratio'))}</td>"
                f"<td>{html.escape(_c40(res40, 'expectancy_pct'))}%</td>"
                f"<td>{html.escape(_c40(oos40, 'win_rate_pct'))}% su {html.escape(str(res40.get('oos_trades_2024')))} (solo fuori campione 2024+)</td>"
                f"<td>atteso fuori campione {html.escape(_c40(oos40, 'expectancy_pct'))}%</td></tr>"
            )
        folds40_html = []
        for sym40, ent40 in (wf40.get("per_symbol") or {}).items():
            if not ent40.get("available"):
                continue
            wf = ent40.get("walk_forward") or {}
            lines40 = []
            for fold in wf.get("folds") or []:
                ver = fold.get("verification_result") or {}
                win40 = fold.get("winner") or {}
                lines40.append(
                    f"<li>piega {html.escape(str(fold.get('fold')))}: scelta {html.escape(str(fold.get('selection')))} "
                    f"→ verifica {html.escape(str(fold.get('verification')))}, vincitore "
                    f"T{html.escape(str(win40.get('target_atr')))}×ATR/S{html.escape(str(win40.get('stop_atr')))}×ATR, "
                    f"verifica {_c40(ver, 'win_rate_pct')}% su {html.escape(str(ver.get('n')))} opr., "
                    f"atteso {_c40(ver, 'expectancy_pct')}%</li>"
                )
            agg = wf.get("aggregate_verification") or {}
            lines40.append(
                f"<li><strong>aggregato</strong>: {_c40(agg, 'win_rate_pct')}% su "
                f"{html.escape(str(wf.get('aggregate_trades')))} opr., atteso {_c40(agg, 'expectancy_pct')}%</li>"
            )
            folds40_html.append(
                f"<h3>{html.escape(sym40)} — pieghe walk-forward</h3><ul>{''.join(lines40)}</ul>"
            )
        exits40_html = []
        euro40_html = []
        for sym40 in ("XAU/USD", "GLD", "QQQ", "EUR/USD"):
            ent40 = (wf40.get("per_symbol") or {}).get(sym40) or {}
            if not ent40.get("available"):
                continue
            comp = ent40.get("exit_comparison") or {}
            cells = []
            for lab40, row40 in comp.items():
                cells.append(
                    f"<li>{html.escape(lab40)}: {_c40(row40, 'win_rate_pct')}% su "
                    f"{html.escape(str(row40.get('n')))} opr., guadagno medio "
                    f"{_c40(row40, 'avg_win_pct')}%, perdita media {_c40(row40, 'avg_loss_pct')}%, "
                    f"atteso {_c40(row40, 'expectancy_pct')}%, drawdown {_c40(row40, 'max_drawdown_pct')}%</li>"
                )
            exits40_html.append(f"<h3>{html.escape(sym40)} — uscite a confronto</h3><ul>{''.join(cells)}</ul>")
            euro = ent40.get("euro_100") or {}
            euro40_html.append(
                f"<tr><td>{html.escape(sym40)}</td><td>100 €</td>"
                f'<td class="n">{html.escape(str(euro.get("left_eur")))} €</td>'
                f"<td>{html.escape(str(euro.get('trades_used')))} opr.</td></tr>"
            )
        reached40 = wf40.get("objective_85_reached_big_sample")
        reached40_text = "raggiunto" if reached40 else "NON raggiunto"
        body.append(
            "<section><h2>Campioni grandi e walk-forward (Blocco 40): certificato paper, non un consiglio</h2>"
            "<p class=\"lead\">Serie lunghe 2015–2026, verifica dal 2019 con il vincitore del Blocco 39. "
            "Ogni percentuale è scritta con il suo numero di operazioni: un 86,67% su 15 operazioni non "
            "dice niente. Uscite a confronto sullo stesso periodo: attuale a pezzi, trailing senza "
            "target fisso, target singolo a 1,5 ATR e a 2 ATR. Il vincitore si sceglie per atteso "
            "positivo fuori campione, mai per il solo win rate.</p>"
            "<table><thead><tr><th>Simbolo</th><th>Costo di giro</th><th>Campione</th>"
            "<th>Vincenti (2019+)</th><th>Guadagno medio</th><th>Perdita media</th>"
            "<th>Rapporto</th><th>Atteso</th><th>Vincenti fuori campione</th>"
            "<th>Atteso fuori campione</th></tr></thead>"
            f"<tbody>{''.join(rows40)}</tbody></table>"
            f'<p class="muted">Obiettivo 85% (vincenti, rapporto almeno 0,76, atteso positivo) con campione '
            f"sufficiente (almeno 100 operazioni): <strong>{reached40_text}</strong> su nessun simbolo. "
            "Se il campione è sotto 100 operazioni, il numero resta piccolo e non si riempie.</p>"
            f"{''.join(folds40_html)}"
            f"{''.join(exits40_html)}"
            "<h3>Il conto in euro (Blocco 40, campione grande)</h3>"
            "<p class=\"lead\">100 € di partenza, rischio 1% per operazione, 100 operazioni, sequenza "
            "misurata ripetuta in ordine. Se l’atteso è negativo, il numero resta negativo.</p>"
            "<table><thead><tr><th>Simbolo</th><th>Partenza</th><th>Dopo 100 operazioni</th>"
            "<th>Operazioni usate</th></tr></thead>"
            f"<tbody>{''.join(euro40_html)}</tbody></table>"
            "</section>"
        )


    pf41 = (web or {}).get("portfolio41") or {}
    if pf41.get("available"):
        def _c41(rowd: dict[str, Any] | None, key: str) -> str:
            if not rowd:
                return "non misurato"
            v = rowd.get(key)
            return "non misurato" if v is None else str(v)

        summ41 = pf41.get("portfolio") or {}
        rules41 = pf41.get("rules") or {}
        bench41 = pf41.get("benchmark_5050") or {}
        euro41 = pf41.get("euro_100") or {}
        syms41 = pf41.get("symbols") or []
        acc41 = pf41.get("accepted_by_symbol") or {}
        corr41 = pf41.get("correlation_full_period") or {}
        corr_head41 = "".join(f"<th>{html.escape(str(s))}</th>" for s in syms41)
        corr_rows41 = []
        for a41 in syms41:
            cells41 = "".join(
                f"<td class=\"n\">{html.escape(_c41(corr41.get(a41), str(b41)))}</td>"
                for b41 in syms41
            )
            corr_rows41.append(f"<tr><td><strong>{html.escape(str(a41))}</strong></td>{cells41}</tr>")
        rej41 = pf41.get("rejected_counts") or {}
        rej41_text = ", ".join(f"{html.escape(str(k))}: {html.escape(str(v))}" for k, v in rej41.items()) or "non misurato"
        by_sym41 = " · ".join(
            f"{html.escape(str(s))}: {html.escape(str(acc41.get(s)))} opr."
            for s in syms41
        ) or "non misurato"
        body.append(
            "<section><h2>Il portafoglio dei cinque (Blocco 41): certificato paper, non un consiglio</h2>"
            "<p class=\"lead\">BTC/USD, XAU/USD, QQQ, EUR/USD e GLD insieme, con le regole che "
            "erano scritte prima della misura: rischio 1% per operazione, al massimo 1 operazione "
            "aperta per simbolo, al massimo 3 aperte in totale, al massimo 1 per gruppo di simboli "
            "che si muovono insieme, e niente nuove entrate se la caduta dal massimo supera il 10%. "
            "Solo le operazioni di verifica del walk-forward entrano qui.</p>"
            "<table><thead><tr><th>Portafoglio Blocco 41</th><th>Numero vero</th></tr></thead><tbody>"
            f"<tr><td>Operazioni accettate su {html.escape(str(pf41.get('candidates_pre_rules')))} candidate</td>"
            f"<td>{html.escape(str(summ41.get('n')))} opr. ({html.escape(by_sym41)})</td></tr>"
            f"<tr><td>Vincenti</td><td>{html.escape(_c41(summ41, 'win_rate_pct'))}% su {html.escape(str(summ41.get('n')))} opr. "
            f"({html.escape(str(summ41.get('wins')))} vincenti, {html.escape(str(summ41.get('losses')))} perdenti)</td></tr>"
            f"<tr><td>Guadagno medio / perdita media</td><td>{html.escape(_c41(summ41, 'avg_win_pct'))}% / "
            f"{html.escape(_c41(summ41, 'avg_loss_pct'))}% (rapporto {html.escape(_c41(summ41, 'win_loss_ratio_risk_units'))})</td></tr>"
            f"<tr><td>Rendimento totale della curva</td><td>{html.escape(_c41(summ41, 'return_pct'))}%</td></tr>"
            f"<tr><td>Caduta massima (drawdown)</td><td>{html.escape(_c41(summ41, 'max_drawdown_pct'))}%</td></tr>"
            f"<tr><td>Accettate / rifiutate dalle regole</td><td>{html.escape(str(summ41.get('n')))} opr. accettate; "
            f"rifiutate: {rej41_text}</td></tr>"
            "</tbody></table>"
            "<h3>Correlazioni vere: chi si muove insieme conta come una posizione sola</h3>"
            "<p class=\"lead\">Ogni numero è la misura sui dati veri: quanto due simboli si sono "
            "mossi insieme giorno per giorno (rendimenti giornalieri). 1,0 vuol dire si muovono "
            "identici; 0 vuol dire niente legame misurato. La regola dichiara: se la misura è "
            "almeno 0,6, i due simboli contano come una posizione sola e si apre al massimo "
            "una operazione del gruppo per volta.</p>"
            f"<table><thead><tr><th>Coppia</th>{corr_head41}</tr></thead><tbody>{''.join(corr_rows41)}</tbody></table>"
            f"<p class=\"muted\">Gruppo sopra soglia sul periodo intero (solo descrittivo): "
            f"{html.escape(str(pf41.get('correlation_grouped_pairs_full_period')))}. "
            "Durante le pieghe la correlazione si misura solo sulla finestra di selezione, "
            "mai coi dati della verifica.</p>"
            "<h3>Il confronto onesto: il semplice 50/50 azioni-obbligazioni</h3>"
            "<p class=\"lead\">Metà azioni (SPY), metà obbligazioni USA (TLT), riequilibrio una "
            "volta al mese, nessun costo modellato (dichiarato). Stesso periodo della verifica "
            "del portafoglio. I numeri di entrambi sono qui, senza trucco.</p>"
            "<table><thead><tr><th>Confronto</th><th>Portafoglio Blocco 41</th><th>50/50 SPY/TLT</th></tr></thead><tbody>"
            f"<tr><td>Da 100 €</td><td>{html.escape(_c41(summ41, 'return_pct'))}% di rendimento su {html.escape(str(summ41.get('n')))} opr.</td>"
            f"<td>{html.escape(_c41(bench41, 'end_eur'))} € ({html.escape(_c41(bench41, 'return_pct'))}%, "
            f"dal {html.escape(str(bench41.get('start')))} al {html.escape(str(bench41.get('end')))}, {html.escape(str(bench41.get('days')))} giorni comuni)</td></tr>"
            f"<tr><td>Caduta massima</td><td>{html.escape(_c41(summ41, 'max_drawdown_pct'))}%</td>"
            f"<td>{html.escape(_c41(bench41, 'max_drawdown_pct'))}%</td></tr>"
            "</tbody></table>"
            "<h3>Il conto in euro col caso peggiore (Blocco 41)</h3>"
            "<p class=\"lead\">100 €, rischio 1% per operazione, 100 operazioni, con le operazioni "
            "accettate del portafoglio ripetute in ordine. Accanto al caso buono c'è sempre la "
            "riga «se va male»: il caso peggiore misurato, cioè 100 € meno la caduta massima.</p>"
            "<table><thead><tr><th>Il conto in euro</th><th>Soldi</th></tr></thead><tbody>"
            f"<tr><td>Dopo 100 operazioni (su {html.escape(str(euro41.get('trades_used')))} opr. usate, "
            f"sequenza misurata di {html.escape(str(euro41.get('measured_trades')))} opr.)</td>"
            f"<td class=\"n\">{html.escape(str(euro41.get('left_eur')))} €</td></tr>"
            f"<tr><td><strong>Se va male</strong> (100 € meno la caduta massima misurata del "
            f"{html.escape(_c41(summ41, 'max_drawdown_pct'))}%)</td>"
            f"<td class=\"n\">{html.escape(str(euro41.get('worst_case_eur')))} €</td></tr>"
            "</tbody></table>"
            f'<p class="muted">Regole usate: rischio {html.escape(str(rules41.get("risk_per_trade_pct")))}% per operazione, '
            f"tetto {html.escape(str(rules41.get('max_open_per_symbol')))} operazione aperta per simbolo, "
            f"tetto {html.escape(str(rules41.get('max_open_total')))} aperte in totale, "
            f"soglia correlazione {html.escape(str(rules41.get('correlation_threshold')))}, "
            f"stop nuove entrate a caduta {html.escape(str(rules41.get('drawdown_stop_pct')))}%. "
            "Simulazione paper: i rendimenti passati non promettono il futuro.</p>"
            "</section>"
        )
    rows = res.get("rows") or []
    split42 = res.get("feed_split") or {}
    if split42.get("feeds"):
        fd_rows = "".join(f"<tr><td>{html.escape(str(g.get('feed_id')))}</td><td class='n'>{html.escape(str(g.get('trades')))}</td><td class='n'>{html.escape(str(g.get('closed')))}</td><td class='n'>{html.escape(str(g.get('wins')))}</td><td class='n'>{html.escape(str(g.get('losses')))}</td><td class='n'>{html.escape(str(g.get('pnl_abs_sum')))}</td></tr>" for g in split42.get("feeds") or [])
        mix_note = ""
        if split42.get("mixed"):
            comb = split42.get("combined") or {}
            mix_note = f"<p class='state'>Statistica su più feed insieme, dichiarata come tale: {html.escape(str(comb.get('note') or ''))} Composizione: {html.escape(str(comb.get('composition') or ''))}. Chiuse insieme dichiarate: {html.escape(str(comb.get('closed')))}.</p>"
        else:
            mix_note = "<p class='muted'>Un solo feed nel registro: nessuna mescolanza.</p>"
        body.append(f"<section><h2>Feed delle operazioni (Blocco 42)</h2><p class='lead'>Ogni operazione paper salva il feed usato. Le righe vecchie senza feed restano «non dichiarata», mai assegnate in silenzio.</p><table><thead><tr><th>Feed</th><th>Operazioni</th><th>Chiuse</th><th>In attivo</th><th>In perdita</th><th>P&amp;L somma</th></tr></thead><tbody>{fd_rows}</tbody></table>{mix_note}</section>")
    head = "".join(
        f'<th aria-sort="none"><button type="button" aria-label="Ordina per {label}" '
        f'data-sort="{key}"> {label}</button></th>'
        for key, label in (
            ("id", "id"), ("symbol", "Simbolo"), ("outcome", "Esito"),
            ("pnl_abs", "P&L"), ("feed_label", "Feed usato"),
            ("exit_reason", "Motivo uscita"),
            ("close_date", "Chiusura"),
        )
    )
    body_rows = []
    for row in rows:
        klass = "pos" if (row.get("pnl_abs") or 0) > 0 else ("neg" if (row.get("pnl_abs") or 0) < 0 else "")
        body_rows.append(
            f'<tr data-id="{html.escape(str(row.get("id")))}" '
            f'data-symbol="{html.escape(str(row.get("symbol") or ""))}" '
            f'data-outcome="{html.escape(str(row.get("outcome") or ""))}" '
            f'data-pnl_abs="{html.escape(str(row.get("pnl_abs")))}" '
            f'data-exit_reason="{html.escape(str(row.get("exit_reason") or ""))}" '
            f'data-feed_label="{html.escape(str(row.get("feed_label") or "non dichiarata"))}" '
            f'data-close_date="{html.escape(str(row.get("close_date") or ""))}">'
            f"<td>{html.escape(str(row.get('id')))}</td>"
            f"<td>{html.escape(str(row.get('symbol') or ''))}</td>"
            f'<td class="{klass}">{html.escape(str(row.get("outcome") or ""))}</td>'
            f'<td class="n {klass}">{html.escape(_num(row.get("pnl_abs")))}</td>'
            f"<td>{html.escape(str(row.get('feed_label') or row.get('feed_id') or 'non dichiarata'))}</td>"
            f"<td>{html.escape(str(row.get('exit_reason') or ''))}</td>"
            f"<td>{html.escape(str(row.get('close_date') or ''))}</td></tr>"
        )
    body.append(
        '<div class="table-wrap" tabindex="0"><table class="site-scan"><thead><tr>'
        + head
        + "</tr></thead><tbody>"
        + "".join(body_rows)
        + "</tbody></table></div>"
        + f"<script>{SORT_SCRIPT}</script>"
    )
    body.append(render_block50_section())
    body.append('<p><a href="robustezza.html">Robustezza (Blocco 52): dettagli walk-forward, costi, bootstrap</a></p>')
    return _page("Risultati", "".join(body), en="risultati")


def render_block48_section() -> str:
    """Backward-compatible name: now renders the Block 49 report."""
    return render_block49_section()


def render_block49_section() -> str:
    """Block 49: official fees, horizon table, default horizon and before/after."""
    report_path = ROOT / "reports" / "block49.json"
    if not report_path.exists():
        return '<section><h2>Motore anti-perdita (Block 48-49)</h2><p>non misurato: report block49.json assente</p></section>'
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return '<section><h2>Motore anti-perdita (Block 48-49)</h2><p>non misurato: report block49.json illeggibile</p></section>'
    if not report.get("measured"):
        reason = html.escape(str(report.get("reason") or "dati assenti"))
        return f'<section><h2>Motore anti-perdita (Block 48-49)</h2><p>non misurato: {reason}</p></section>'

    def exact_pct(value: Any, signed: bool = False) -> str:
        if value is None:
            return "non misurato"
        sign = "+" if signed and float(value) > 0 else ""
        return f"{sign}{float(value):.4f}".replace(".", ",") + "%"

    fees = report.get("fees") or {}
    fee_rows = "".join(
        f"<tr><td>{html.escape(str(item.get('label')))}</td>"
        f"<td class='n'>{_fmt_num(item.get('maker_pct'))}%</td>"
        f"<td class='n'>{_fmt_num(item.get('taker_pct'))}%</td>"
        f"<td class='n'>{_fmt_num(item.get('roundtrip_taker_pct'))}%</td>"
        f"<td><a href=\"{html.escape(str(item.get('source_url')))}\" rel=\"noopener\" target=\"_blank\">"
        "fonte ufficiale Coinbase</a></td></tr>"
        for item in fees.get("markets", [])
    )
    fee_table = (
        '<h3>Fee ufficiali per mercato (Coinbase Advanced, livello base)</h3>'
        '<div class="table-wrap" tabindex="0"><table class="site-scan"><thead><tr><th>Mercato</th>'
        '<th>Maker</th><th>Taker</th><th>Andata/ritorno taker</th><th>Fonte</th></tr></thead><tbody>'
        + fee_rows + "</tbody></table></div>"
        f'<p class="muted">Fonte: <a href="{html.escape(str(fees.get("source_blog_url")))}" target="_blank" rel="noopener">'
        f'Coinbase Advanced, 16 settembre 2026</a>; definizioni: '
        f'<a href="{html.escape(str(fees.get("source_help_url")))}" target="_blank" rel="noopener">Coinbase Help</a>. '
        f'{html.escape(str(fees.get("note") or ""))}</p>'
    )

    horizon_rows = "".join(
        f"<tr><td>{html.escape(str(row.get('market')))}</td>"
        f"<td>{html.escape(str(row.get('horizon_label')))}</td>"
        f"<td class='n'>{exact_pct(row.get('atr_mean_pct'))}</td>"
        f"<td class='n'>{exact_pct(row.get('total_cost_pct'))}</td>"
        f"<td class='n'>{exact_pct(row.get('threshold_pct'))}</td>"
        f"<td>{'si' if row.get('passes_filter_mean') else 'no'}</td>"
        f"<td class='n'>{html.escape(str(row.get('operations')))}</td>"
        f"<td class='n'>{html.escape(str(row.get('win_rate_text')))}</td>"
        f"<td class='n'>{exact_pct(row.get('max_drawdown_pct'))}</td>"
        f"<td class='n'>{exact_pct(row.get('return_pct'), True)}</td></tr>"
        for row in report.get("final_table", [])
    )
    horizon_table = (
        '<h3>Motore per mercato e orizzonte (solo operazioni eseguite davvero)</h3>'
        '<div class="table-wrap" tabindex="0"><table class="site-scan"><thead><tr><th>Mercato</th>'
        '<th>Orizzonte</th><th>ATR% medio</th><th>Costo totale</th><th>Soglia 3x</th>'
        '<th>Passa filtro (media)</th><th>Operazioni</th><th>Vincenti</th>'
        '<th>Calo massimo</th><th>Rendimento</th></tr></thead><tbody>'
        + horizon_rows + "</tbody></table></div>"
    )
    non_measured = report.get("non_measured") or []
    if non_measured:
        names = ", ".join(
            f"{item.get('market')} {item.get('horizon_label')}" for item in non_measured
        )
        horizon_table += (
            f'<p class="muted">Non misurato (0 operazioni eseguite, niente numeri inventati): '
            f'{html.escape(names)}.</p>'
        )

    max_cost = report.get("max_cost") or {}
    max_cost_html = (
        '<p><strong>Costo massimo perche almeno un orizzonte passi il filtro:</strong> '
        f"totale {exact_pct(max_cost.get('max_total_cost_pct'))} "
        f"(ATR% medio {exact_pct(max_cost.get('best_atr_mean_pct'))} / 3, orizzonte "
        f"{html.escape(str(max_cost.get('best_horizon') or ''))}); commissione andata/ritorno "
        f"massima {exact_pct(max_cost.get('max_commission_roundtrip_pct'))}; per lato massimo "
        f"{exact_pct(max_cost.get('max_fee_per_side_pct'))}.</p>"
    )
    chosen = report.get("chosen") or {}
    default_html = (
        '<div class="state"><strong>Orizzonte predefinito agente: '
        f"{html.escape(str(report.get('default_horizon') or 'nessuno'))}</strong> - "
        f"{html.escape(str(report.get('default_horizon_reason') or 'non misurato'))}</div>"
    )

    before = chosen.get("before") or {}
    after = chosen.get("after") or {}
    ba_rows = [
        ("Operazioni", str(before.get("operations")), str(after.get("operations"))),
        ("Vincenti", str(before.get("win_rate_text")), str(after.get("win_rate_text"))),
        ("Calo massimo", exact_pct(before.get("max_drawdown_pct")), exact_pct(after.get("max_drawdown_pct"))),
        ("Rendimento", exact_pct(before.get("return_pct"), True), exact_pct(after.get("return_pct"), True)),
    ]
    ba_table = "".join(
        f"<tr><td>{html.escape(a)}</td><td class='n'>{html.escape(b)}</td><td class='n'>{html.escape(c)}</td></tr>"
        for a, b, c in ba_rows
    )
    chosen_html = (
        f'<h3>Prima / dopo sull\'orizzonte scelto ({html.escape(str(chosen.get("horizon") or ""))}, '
        f'{html.escape(str(chosen.get("market_label") or ""))}, stessi 1000 USD e stessi dati reali)</h3>'
        '<div class="table-wrap" tabindex="0"><table class="site-scan"><thead><tr><th>Misura</th>'
        '<th>Prima (nessuna regola)</th><th>Dopo (sei regole)</th></tr></thead><tbody>'
        + ba_table + "</tbody></table></div>"
        f'<p class="muted">{html.escape(str(report.get("strategy") or ""))}</p>'
    )

    rules = "".join(
        f"<tr><td>{html.escape(str(r.get('label')))}</td><td>{'attiva' if r.get('on') else 'SPENTA'}</td>"
        f"<td>{html.escape(str(r.get('value')))}</td></tr>"
        for r in report.get("rules", [])
    )
    surv = report.get("survival") or {}
    if surv.get("measured") and surv.get("enabled") is not False:
        survival = (
            f"probabilita di finire sotto il limite {_fmt_num(surv.get('probability_below_limit_pct'))}%, "
            f"serie di perdite peggiore {html.escape(str(surv.get('worst_losing_streak')))}, "
            f"conto finale peggiore {_fmt_num(surv.get('worst_final_equity'))} USD, "
            f"mediano {_fmt_num(surv.get('median_final_equity'))} USD, "
            f"ingressi eseguiti {html.escape(str(surv.get('executed_trades_total')))}."
            f" {html.escape(str(surv.get('source') or surv.get('note') or ''))}"
        )
    else:
        survival = "non misurato: " + html.escape(str(surv.get("reason") or surv.get("status") or "dati assenti"))
    return (
        '<section><h2>Motore anti-perdita (Block 48-49): costo vero, orizzonti e prima/dopo</h2>'
        '<p class="lead">Fee ufficiali Coinbase per mercato, misura su candele reali BTC/USD '
        '15m/1h/4h/1d, solo righe con operazioni eseguite davvero. I numeri nuovi sostituiscono '
        'il dopo a 0 operazioni del Block 48.</p>'
        + default_html + fee_table + horizon_table + max_cost_html + chosen_html
        + '<h3>Le sei regole e il valore scelto</h3>'
        '<div class="table-wrap" tabindex="0"><table class="site-scan"><thead><tr><th>Regola</th><th>Stato</th><th>Valore</th>'
        "</tr></thead><tbody>" + rules + "</tbody></table></div>"
        f'<p><strong>Simulazione di sopravvivenza</strong> (10.000 conti, stesse regole, orizzonte scelto): {survival}</p>'
        "</section>"
    )


def render_block50_section() -> str:
    """Block 50: long real data, switchable exits, 70/30 test, portfolio."""
    report_path = ROOT / "reports" / "block50.json"
    heading = "Motore anti-perdita (Block 48-50)"
    if not report_path.exists():
        return f'<section><h2>{heading}</h2><p>non misurato: report block50.json assente</p></section>'
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return f'<section><h2>{heading}</h2><p>non misurato: report block50.json illeggibile</p></section>'
    if not report.get("measured"):
        reason = html.escape(str(report.get("reason") or "dati assenti"))
        return f'<section><h2>{heading}</h2><p>non misurato: {reason}</p></section>'

    def pct(value: Any, digits: int = 4, signed: bool = False) -> str:
        if value is None:
            return "non misurato"
        sign = "+" if signed and float(value) > 0 else ""
        return f"{sign}{float(value):.{digits}f}".replace(".", ",") + "%"

    def usd(value: Any) -> str:
        if value is None:
            return "non misurato"
        return _fmt_num(value, 4) + " USD"

    def txt(value: Any) -> str:
        return html.escape(str(value)) if value not in (None, "") else "non misurato"

    source = report.get("source") or {}
    period = source.get("period") or {}
    split = report.get("split") or {}
    grid = report.get("grid") or {}
    chosen = report.get("chosen") or {}
    before_after = report.get("before_after") or {}
    before = before_after.get("before") or {}
    after = before_after.get("after") or {}
    portfolio = report.get("portfolio") or {}
    best = portfolio.get("best_single_market_out_of_sample")
    pm = portfolio.get("out_of_sample") or {}
    worst = report.get("worst_losing_streak") or {}
    fees = report.get("fees") or {}
    fee_line = (
        f'<p class="muted">Fee usata: {html.escape(str(fees.get("chosen_market_label") or ""))}, '
        f'{_fmt_num(fees.get("chosen_fee_taker_pct"), 2)}% taker per lato = '
        f'{_fmt_num(fees.get("chosen_fee_roundtrip_pct"), 2)}% andata/ritorno. Fonte ufficiale: '
        f'<a href="{html.escape(str(fees.get("source_blog_url") or ""))}" target="_blank" rel="noopener">'
        "Coinbase Advanced, 16 settembre 2026</a>; spread e slippage misurati restano inclusi.</p>"
    )
    source_html = (
        f'<p><strong>Fonte e periodo dei dati:</strong> {html.escape(str(source.get("exchange") or ""))}, '
        f'candele pubbliche 1h, endpoint <code>{html.escape(str(source.get("endpoint") or ""))}</code>. '
        f'{html.escape(str(period.get("rows_per_market") or ""))} candele per mercato dal '
        f'{html.escape(str(period.get("first") or ""))} al {html.escape(str(period.get("last") or ""))} '
        f'({html.escape(str(period.get("days") or ""))} giorni), 5 mercati: BTC/USD, ETH/USD, SOL/USD, '
        f'BNB/USD, XRP/USD.</p>'
    )
    split_html = (
        f'<p><strong>Divisione 70/30:</strong> primi 70% = {html.escape(str(split.get("train_rows") or ""))} '
        f'candele ({html.escape(str((split.get("train_period") or {}).get("first") or ""))} .. '
        f'{html.escape(str((split.get("train_period") or {}).get("last") or ""))}) usati solo per '
        f'scegliere i parametri; ultimo 30% = {html.escape(str(split.get("test_rows") or ""))} candele '
        f'({html.escape(str((split.get("test_period") or {}).get("first") or ""))} .. '
        f'{html.escape(str((split.get("test_period") or {}).get("last") or ""))}) usati solo per misurare. '
        f'{html.escape(str(split.get("note") or ""))}.</p>'
    )
    chosen_html = (
        f'<div class="state"><strong>Configurazione uscite scelta: {txt(chosen.get("label"))}</strong> - '
        f'{txt(chosen.get("reason"))}<br><span class="muted">Griglia: '
        f'{html.escape(str(grid.get("combinations") or ""))} combinazioni; '
        f'{html.escape(str(grid.get("criterion") or ""))}. Dentro campione (portafoglio): '
        f'{pct((chosen.get("in_sample") or {}).get("return_pct"), 4, True)} su '
        f'{html.escape(str((chosen.get("in_sample") or {}).get("operations") or "non misurato"))} operazioni, '
        f'calo {pct((chosen.get("in_sample") or {}).get("max_drawdown_pct"))}; fuori campione: '
        f'{pct((chosen.get("out_of_sample") or {}).get("return_pct"), 4, True)} su '
        f'{html.escape(str((chosen.get("out_of_sample") or {}).get("operations") or "non misurato"))} operazioni, '
        f'calo {pct((chosen.get("out_of_sample") or {}).get("max_drawdown_pct"))}. '
        f'Confronto: {txt((chosen.get("difference") or {}).get("difference_note"))}.</span></div>'
    )

    market_rows = []
    for row in report.get("final_table") or []:
        if not row.get("measured"):
            market_rows.append(
                f"<tr><td>{txt(row.get('market'))}</td>"
                f"<td class='n'>{pct(row.get('in_sample_return_pct'), 4, True)}</td>"
                "<td class='n'>0</td><td colspan='7'>non misurato (0 operazioni)</td></tr>"
            )
            continue
        market_rows.append(
            f"<tr><td>{txt(row.get('market'))}</td>"
            f"<td class='n'>{pct(row.get('in_sample_return_pct'), 4, True)}</td>"
            f"<td class='n'>{html.escape(str(row.get('operations')))}</td>"
            f"<td class='n'>{txt(row.get('win_rate_text'))}</td>"
            f"<td class='n'>{pct(row.get('avg_win_pct'))}</td>"
            f"<td class='n'>{pct(row.get('avg_loss_pct'))}</td>"
            f"<td class='n'>{txt(row.get('profit_factor_text'))}</td>"
            f"<td class='n'>{usd(row.get('avg_trade_usd'))}</td>"
            f"<td class='n'>{pct(row.get('max_drawdown_pct'))}</td>"
            f"<td class='n'>{pct(row.get('return_pct'), 4, True)}</td></tr>"
        )
    markets_html = (
        '<h3>Tabella per mercato (fuori campione, ultimo 30%; dentro = rendimento primo 70%)</h3>'
        '<div class="table-wrap" tabindex="0"><table class="site-scan"><thead><tr><th>Mercato</th>'
        '<th>Dentro 70%</th><th>Operazioni</th><th>Vincenti</th><th>Guadagno medio</th>'
        '<th>Perdita media</th><th>Profit factor</th><th>Guadagno medio USD/op</th>'
        '<th>Calo massimo</th><th>Rendimento</th></tr></thead><tbody>'
        + "".join(market_rows) + "</tbody></table></div>"
    )
    non_measured = report.get("non_measured") or []
    if non_measured:
        markets_html += (
            '<p class="muted">Non misurato (0 operazioni fuori campione): '
            + html.escape(", ".join(str(item.get("market")) for item in non_measured)) + ".</p>"
        )
    market_details = report.get("markets") or {}
    diff_parts = [
        f"{symbol}: {market_details[symbol]['difference']['difference_note']}"
        for symbol in ("BTC/USD", "ETH/USD", "SOL/USD", "BNB/USD", "XRP/USD")
        if (market_details.get(symbol) or {}).get("difference", {}).get("very_different")
    ]
    if diff_parts:
        markets_html += (
            '<p class="muted">Dentro/fuori per mercato, molto diversi: '
            + html.escape("; ".join(diff_parts)) + ".</p>"
        )

    if best:
        bm = best.get("metrics") or {}
        portfolio_rows = [
            ("Mercato", "5 mercati insieme", str(best.get("market"))),
            ("Operazioni", str(pm.get("operations")), str(bm.get("operations"))),
            ("Vincenti", txt(pm.get("win_rate_text")), txt(bm.get("win_rate_text"))),
            ("Guadagno medio", pct(pm.get("avg_win_pct")), pct(bm.get("avg_win_pct"))),
            ("Perdita media", pct(pm.get("avg_loss_pct")), pct(bm.get("avg_loss_pct"))),
            ("Profit factor", txt(pm.get("profit_factor_text")), txt(bm.get("profit_factor_text"))),
            ("Guadagno medio USD/op", usd(pm.get("avg_trade_usd")), usd(bm.get("avg_trade_usd"))),
            ("Calo massimo", pct(pm.get("max_drawdown_pct")), pct(bm.get("max_drawdown_pct"))),
            ("Rendimento", pct(pm.get("return_pct"), 4, True), pct(bm.get("return_pct"), 4, True)),
        ]
    else:
        portfolio_rows = [("Tutte le misure", "non misurato", "non misurato")]
    portfolio_table = "".join(
        f"<tr><td>{html.escape(a)}</td><td class='n'>{html.escape(str(b))}</td>"
        f"<td class='n'>{html.escape(str(c))}</td></tr>"
        for a, b, c in portfolio_rows
    )
    portfolio_html = (
        '<h3>Portafoglio 5 mercati contro singolo mercato migliore (fuori campione)</h3>'
        '<div class="table-wrap" tabindex="0"><table class="site-scan"><thead><tr><th>Misura</th>'
        '<th>Portafoglio 5 mercati</th><th>Miglior singolo mercato</th></tr></thead><tbody>'
        + portfolio_table + "</tbody></table></div>"
        f'<p><strong>Risposta:</strong> {txt(portfolio.get("note"))}.</p>'
    )
    vs_in = portfolio.get("vs_best_single_in_sample") or {}
    if vs_in:
        portfolio_html += (
            f'<p class="muted">Dentro campione: {txt(vs_in.get("note"))} '
            f'({pct(vs_in.get("portfolio_return_pct"), 4, True)} contro '
            f'{txt(vs_in.get("best_market"))} {pct(vs_in.get("best_return_pct"), 4, True)}).</p>'
        )

    ba_rows = [
        ("Operazioni", str(before.get("operations")), str(after.get("operations"))),
        ("Vincenti", txt(before.get("win_rate_text")), txt(after.get("win_rate_text"))),
        ("Guadagno medio", pct(before.get("avg_win_pct")), pct(after.get("avg_win_pct"))),
        ("Perdita media", pct(before.get("avg_loss_pct")), pct(after.get("avg_loss_pct"))),
        ("Profit factor", txt(before.get("profit_factor_text")), txt(after.get("profit_factor_text"))),
        ("Guadagno medio USD/op", usd(before.get("avg_trade_usd")), usd(after.get("avg_trade_usd"))),
        ("Calo massimo", pct(before.get("max_drawdown_pct")), pct(after.get("max_drawdown_pct"))),
        ("Rendimento", pct(before.get("return_pct"), 4, True), pct(after.get("return_pct"), 4, True)),
        ("Serie perdite peggiore", str(before.get("worst_losing_streak")), str(after.get("worst_losing_streak"))),
    ]
    ba_html = (
        '<h3>Prima / dopo (portafoglio 5 mercati, ultimo 30%, 1000 USD condivisi)</h3>'
        '<div class="table-wrap" tabindex="0"><table class="site-scan"><thead><tr><th>Misura</th>'
        '<th>Prima (nessuna regola, uscite vecchie)</th><th>Dopo (configurazione scelta)</th>'
        "</tr></thead><tbody>"
        + "".join(
            f"<tr><td>{html.escape(a)}</td><td class='n'>{html.escape(str(b))}</td>"
            f"<td class='n'>{html.escape(str(c))}</td></tr>"
            for a, b, c in ba_rows
        )
        + "</tbody></table></div>"
        f'<p class="muted">{txt(before_after.get("scope"))}.</p>'
    )

    exits_rows = "".join(
        f"<tr><td>{txt(item.get('label'))}</td><td>{'attiva' if item.get('on') else 'SPENTA'}</td>"
        f"<td>{txt(item.get('value'))}</td></tr>"
        for item in report.get("exits", [])
    )
    exits_html = (
        '<h3>Uscite: ognuna con il suo interruttore</h3>'
        '<div class="table-wrap" tabindex="0"><table class="site-scan"><thead><tr><th>Uscita</th>'
        '<th>Stato</th><th>Valore</th></tr></thead><tbody>' + exits_rows + "</tbody></table></div>"
    )
    rules_rows = "".join(
        f"<tr><td>{txt(item.get('label'))}</td><td>{'attiva' if item.get('on') else 'SPENTA'}</td>"
        f"<td>{txt(item.get('value'))}</td></tr>"
        for item in report.get("rules", [])
    )
    rules_html = (
        '<h3>Le sei regole anti-perdita</h3>'
        '<div class="table-wrap" tabindex="0"><table class="site-scan"><thead><tr><th>Regola</th>'
        '<th>Stato</th><th>Valore</th></tr></thead><tbody>' + rules_rows + "</tbody></table></div>"
    )
    worst_by_market = worst.get("by_market_out_of_sample") or {}
    worst_html = (
        '<p><strong>Serie di perdite peggiore (fuori campione):</strong> portafoglio '
        f"{txt(worst.get('portfolio_out_of_sample'))}; per mercato "
        + html.escape(", ".join(
            f"{symbol} {worst_by_market.get(symbol) if worst_by_market.get(symbol) is not None else 'non misurato'}"
            for symbol in ("BTC/USD", "ETH/USD", "SOL/USD", "BNB/USD", "XRP/USD")
        ))
        + ".</p>"
    )
    surv = report.get("survival") or {}
    if surv.get("measured") and surv.get("enabled") is not False:
        survival = (
            f"probabilita di finire sotto il limite {_fmt_num(surv.get('probability_below_limit_pct'), 4)}%, "
            f"serie di perdite peggiore {html.escape(str(surv.get('worst_losing_streak')))}, "
            f"conto finale peggiore {_fmt_num(surv.get('worst_final_equity'))} USD, "
            f"mediano {_fmt_num(surv.get('median_final_equity'))} USD, "
            f"migliore {_fmt_num(surv.get('best_final_equity'))} USD, "
            f"ingressi eseguiti {html.escape(str(surv.get('executed_trades_total')))} su "
            f"{html.escape(str(surv.get('evaluations_total')))} valutazioni. "
            f"{html.escape(str(surv.get('source') or surv.get('note') or ''))}"
        )
    else:
        survival = "non misurato: " + html.escape(str(surv.get("reason") or surv.get("status") or "dati assenti"))
    return (
        f'<section><h2>{heading}: dati lunghi, uscite e verifica dentro/fuori campione</h2>'
        '<p class="lead">Dati reali Coinbase 1h su cinque mercati, 70% per scegliere e '
        '30% solo per misurare, quattro uscite con interruttore, tabella per mercato e '
        'confronto portafoglio contro singolo mercato. Nessun numero inventato: se un dato '
        'manca e\' scritto non misurato.</p>'
        + source_html + fee_line + split_html + chosen_html + markets_html
        + portfolio_html + ba_html + exits_html + worst_html + rules_html
        + f'<p><strong>Simulazione di sopravvivenza</strong> (10.000 conti, stesse regole, configurazione scelta): {survival}</p>'
        + "</section>"
    )


def render_qualita() -> str:
    """Block 46: the audit table in plain Italian, with a proof per vote."""
    from .quality_audit import build_audit

    audit = build_audit()

    def score_badge(value: int) -> str:
        return f'<span class="audit-score s{value}">{value}</span>'

    cards = (
        '<div class="audit-summary">'
        f'<div class="card"><div class="label">Funzioni elencate</div><div class="value">{audit["count"]}</div></div>'
        f'<div class="card"><div class="label">Tutti e quattro i criteri a 5</div><div class="value">{len(audit["all_five"])}</div></div>'
        f'<div class="card"><div class="label">Voci sotto 4 su almeno un criterio</div><div class="value">{len(audit.get("below_four") or [])}</div></div>'
        f'<div class="card"><div class="label">Media totale (massimo 20)</div><div class="value">{audit["mean_total"]}</div></div>'
        '</div>'
    )
    weakest = "".join(
        f"<li><strong>{html.escape(row['name'])}</strong> (totale {row['total']}): "
        f"{html.escape(row['what'])}</li>"
        for row in audit["worst"][:5]
    )
    below = audit.get("below_four") or []
    if below:
        below_html = (
            "<h3>Cosa resta sotto 4 e perché</h3><ul>"
            + "".join(
                f"<li><strong>{html.escape(row['name'])}</strong>: "
                f"{html.escape(row.get('below_reason') or row.get('fix') or 'manca una prova completa.')}</li>"
                for row in below
            )
            + "</ul>"
        )
    else:
        below_html = (
            "<h3>Cosa resta sotto 4 e perché</h3>"
            "<p>Nessuna funzione resta sotto 4 su almeno un criterio: tutte le righe hanno A, B, C e D almeno 4. "
            "Le prove sono nella tabella qui sotto e in <code>reports/audit-block46.md</code>.</p>"
        )
    sections = []
    for area, rows in audit["by_area"].items():
        body = []
        for row in rows:
            proofs = "".join(
                f"<li><strong>{key}:</strong> {html.escape(row['proofs'][key])}</li>"
                for key in CRITERIA_KEYS
            )
            body.append(
                "<tr>"
                f"<td><strong>{html.escape(row['name'])}</strong><br><span class=\"muted\">{html.escape(row['what'])}</span></td>"
                f"<td class=\"n\">{''.join(score_badge(row['scores'][k]) for k in CRITERIA_KEYS)}</td>"
                f"<td class=\"audit-proof\"><details><summary>prove</summary><ul>{proofs}</ul></details></td>"
                "</tr>"
            )
        sections.append(
            f"<h3>{html.escape(area)}</h3>"
            "<div class=\"table-wrap\" tabindex=\"0\"><table class=\"audit-table\"><thead><tr>"
            "<th>Funzione</th><th class=\"n\">A B C D</th><th>Prove</th>"
            "</tr></thead><tbody>" + "".join(body) + "</tbody></table></div>"
        )
    body = (
        "<h2>Qualità del progetto, funzione per funzione</h2>"
        "<p class=\"lead\">Qui ogni funzione vera del progetto ha quattro voti da 1 a 5. "
        "Un voto senza prova vale 1. I voti bassi restano bassi: non sono gonfiati. "
        "Le prove sono file, test e schermate che puoi controllare.</p>"
        f"{cards}"
        "<h3>Come leggere i voti</h3><ul>"
        "<li><strong>A</strong> — usa dati veri e scrive la fonte a schermo.</li>"
        "<li><strong>B</strong> — gestisce i casi brutti: rete giù, dati mancanti, doppio clic, telefono stretto, PC spento, file corrotto.</li>"
        "<li><strong>C</strong> — ha un test che la rompe apposta, con il risultato in numeri.</li>"
        "<li><strong>D</strong> — si spiega da sola, in italiano semplice.</li></ul>"
        f"<h3>Le voci più deboli</h3><ul>{weakest}</ul>"
        + below_html
        + "".join(sections)
        + '<p class="muted">La stessa tabella è nel repository: <code>reports/audit-block46.md</code>. '
        "La generano <code>nottra_quant/quality_audit.py</code> e i test del Blocco 46.</p>"
    )
    return _page("Qualità", body, en="qualita")


CRITERIA_KEYS = ("A", "B", "C", "D")


def render_perche(web: dict[str, Any] | None = None) -> str:
    """Block 41 page: why we do not promise 85% wins, with our true numbers."""
    pf41 = (web or {}).get("portfolio41") or {}
    summ41 = pf41.get("portfolio") or {}
    bench41 = pf41.get("benchmark_5050") or {}
    euro41 = pf41.get("euro_100") or {}
    corr41 = pf41.get("correlation_full_period") or {}

    def _v(rowd: dict[str, Any], key: str) -> str:
        val = rowd.get(key)
        return "non misurato" if val is None else str(val)

    def _p(key: str) -> str:
        return "non misurato" if summ41.get(key) is None else f"{summ41.get(key)}%"

    xau_gld = _v(corr41.get("XAU/USD") or {}, "GLD")
    body = f"""
<h1>Perché non promettiamo l'85%</h1>
<p class="lead">Chi mostra «85% di vincenti» di solito non mostra le perdite.
Noi in questa pagina le perdite le scriviamo. Qui ci sono i nostri numeri
veri, con il numero di operazioni accanto a ogni percentuale.</p>

<h2>Primo: la percentuale da sola non dice quanto guadagni</h2>
<p>«85% di vincenti» vuol dire solo: su 100 operazioni, 85 finiscono in
attivo. Non dice di quanto. Se le 85 vittorie sono piccole e le 15 perdite
sono grandi, il conto alla fine è in perdita. Una percentuale alta si può
comprare così: si chiude presto quando si è in attivo (tante piccole
vittorie) e si lascia correre quando si è in perdita (poche perdite grandi).
La percentuale sale. I soldi veri no.</p>
<p>Si è visto nei nostri dati veri (Blocco 40). Sull'oro (XAU/USD), l'uscita
attuale ha chiuso al 73,42% di vincenti su 79 operazioni, ma con guadagno
medio 1,9815% e perdita media -3,1828%: rapporto 0,6226, atteso +0,6087%.
Lo stesso simbolo con uscita «trailing» senza target fisso ha chiuso al 50%
— metà vincenti, metà perdenti — su 62 operazioni, ma con guadagno medio
4,3088%, perdita media -1,9549%, rapporto 2,2041 e atteso +1,1769%. Meno
vittorie, atteso quasi doppio. Una conferma sul GLD (l'ETF sull'oro):
66,67% su 57 operazioni con atteso +0,5554% contro 57,89% su 57 con atteso
+1,3989%.</p>
<p>E il contrario esiste già nel nostro registro: EUR/USD è arrivato al
68,52% di vincenti su 54 operazioni, ma il guadagno medio era 0,6181% e la
perdita media -1,0177% (rapporto 0,6074): vince spesso, poco, e perde di più
quando perde. L'atteso resta appena positivo (+0,1032% su 54). Alto win
rate non vuol dire alto guadagno.</p>

<h2>Secondo: conta il conto intero, non la percentuale</h2>
<p>Il conto giusto è: vincenti × guadagno medio meno perdenti × perdita
media. Per questo nel Blocco 40 il nostro obiettivo dichiarato non era
«85%» da solo: era 85% di vincenti <strong>e</strong> guadagno medio almeno
0,76 volte la perdita media <strong>e</strong> atteso positivo, su almeno
100 operazioni fuori campione. Su nessun simbolo è stato raggiunto.
</p>
<p>Un esempio semplice: 60% di vincenti con guadagni più grandi delle
perdite rende più di 85% di vincenti con guadagni piccoli. Nei nostri dati:
sull'insieme verificato del walk-forward (Blocco 40), XAU/USD ha il 49,55%
di vincenti su 111 operazioni eppure un atteso positivo (+0,2783%), perché
il rapporto guadagno/perdita è 1,4233. Il portafoglio dei cinque (Blocco
41) sta al {_p('win_rate_pct')} su {_v(summ41, 'n')} operazioni "
            f"({ _v(summ41, 'wins')} vincenti, {_v(summ41, 'losses')} perdenti): guadagno medio {_p('avg_win_pct')}, "
            f"perdita media {_p('avg_loss_pct')}, atteso {_p('expectancy_risk_pct')} di rischio per operazione. "
            f"Rendimento totale misurato {_p('return_pct')}, caduta massima {_p('max_drawdown_pct')}.</p>

<h2>Terzo: chi mostra 85% non mostra le perdite</h2>
<p>Se vedi «85% di vincenti» chiedi sempre tre cose: su quante operazioni?
Quanto in media le vittorie e quanto le perdite? Che cosa succede nel caso
peggiore? Se una delle tre manca, il numero non vale. Noi le scriviamo
tutte, anche quando sono scomode.</p>
<p>Il conto in euro del portafoglio (Blocco 41): 100 €, rischio 1% per
operazione, 100 operazioni -> {_v(euro41, 'left_eur')} €. E la riga che
nessuno vuole mostrare, «se va male»: 100 € meno la caduta massima misurata
del {_p('max_drawdown_pct')} -> {_v(euro41, 'worst_case_eur')} €. Il
confronto onesto resta accanto: un semplice 50/50 azioni-obbligazioni
(SPY/TLT) sullo stesso periodo, 100 € -> {_v(bench41, 'end_eur')} € con
caduta massima {_v(bench41, 'max_drawdown_pct')}%. Nessun trucco da nessuna
delle due parti.</p>

<h2>Quarto: quattro BUY insieme possono essere una scommessa sola</h2>
<p>Sui nostri dati veri, XAU/USD e GLD si muovono insieme con correlazione
{xau_gld} (periodo intero): sono oro in due vestiti diversi. Aprire
entrambe pensando di diversificare è contare due volte la stessa scommessa.
Per questo il portafoglio dichiara prima la regola: correlazione sopra 0,6
= al massimo una operazione aperta per gruppo. È il controllo che manca
quando un canale mostra quattro BUY nello stesso momento e li chiama
«quattro opportunità».</p>

<p class="muted">Fonte: reports/block40_walkforward.json e reports/block41_portfolio.json, misurati in paper trading su dati storici; dati web del {html.escape(str((web or {}).get('generated_at') or 'non misurato'))}. I rendimenti passati non promettono il futuro. Se un numero non è misurato, scriviamo «non misurato».</p>
"""
    return _page("Perché non promettiamo l'85%", body, en="perche")


def _pct(value: Any) -> str:
    return "non misurato" if value is None else f"{float(value):.2f}%".replace(".", ",")


def _num(value: Any) -> str:
    if value is None:
        return "non misurato"
    return f"{float(value):.4f}".replace(".", ",")


def render_trasparenza(web: dict[str, Any] | None, *, now: datetime | None = None) -> str:
    stamp = now or datetime.now(UTC)
    rows = (web or {}).get("transparency") or []
    body = [
        "<h1>Trasparenza (versione web)</h1>",
        '<p class="lead">Cosa dichiariamo e come lo dimostriamo, dagli '
        "stessi dati della dashboard locale. Se una prova non esiste, "
        "la riga non viene scritta.</p>",
        _web_age_note(web, now=stamp),
    ]
    if rows:
        items = "".join(
            f"<tr><td>{html.escape(str(r.get('claim') or ''))}</td>"
            f"<td><code>{html.escape(str(r.get('proof') or ''))}</code></td></tr>"
            for r in rows
        )
        body.append(
            "<table><thead><tr><th>Cosa dichiariamo</th>"
            "<th>Come lo dimostriamo</th></tr></thead>"
            f"<tbody>{items}</tbody></table>"
        )
    else:
        body.append(
            '<p class="state"><strong>DATO NON AGGIORNATO.</strong> '
            "Nessuna riga di trasparenza nel file dati web.</p>"
        )
    return _page("Trasparenza", "".join(body), en="trasparenza")


def load_payload(scan_path: Path | None = None) -> dict[str, Any] | None:
    path = Path(scan_path) if scan_path is not None else DEFAULT_SCAN
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def render_confronto() -> str:
    """Public comparison page: popular scanner features vs ours, only real ones."""
    body = """
<h1>Confronto con gli scanner di moda</h1>
<p class="lead">Cosa hanno gli scanner che vanno di moda (prezzo live, rischio/profitto, grafici, segnali) e cosa abbiamo noi. Solo cose che esistono davvero: dove manchiamo, lo diciamo.</p>

<h2>Tabella</h2>
<div class="table-wrap" tabindex="0"><table class="site-scan"><thead><tr><th>Funzione</th><th>Scanner di moda</th><th>nottra-quant</th><th>Dove</th></tr></thead><tbody>
<tr><td>Prezzo con orario</td><td>si'</td><td>si' (ultima quotazione live con ora, su ogni mercato)</td><td><a href="index.html#scanner51">Scanner</a></td></tr>
<tr><td>Variazione del giorno</td><td>si'</td><td>si'</td><td><a href="index.html#scanner51">Scanner</a></td></tr>
<tr><td>Segnale buy/sell</td><td>si'</td><td>si', ma solo se passa le regole; altrimenti scartato con il motivo</td><td><a href="index.html#scanner51">Scanner</a></td></tr>
<tr><td>Motivo con numeri veri</td><td>raro</td><td>si' (RSI, medie, volume, motivo completo)</td><td><a href="index.html#scanner51">Scanner</a></td></tr>
<tr><td>Regola che genera il segnale</td><td>raro</td><td>si' (R1, R2, R3 con etichetta)</td><td><a href="index.html#scanner51">Scanner</a></td></tr>
<tr><td>Esito storico della regola</td><td>no</td><td>si' (ultimi 30/60/100 segnali, target colpiti, guadagno medio, tempo medio)</td><td><a href="index.html#scanner51">Scanner</a></td></tr>
<tr><td>Punteggio qualita' 0-100</td><td>raro</td><td>si' (cinque componenti cliccabili in dashboard)</td><td><a href="index.html#scanner51">Scanner</a> e dashboard</td></tr>
<tr><td>Coerenza anti-perdita</td><td>no</td><td>si' (costo, regime, stop di portafoglio; segnale scartato se non passa)</td><td>dashboard</td></tr>
<tr><td>Grafici</td><td>si'</td><td>parziale: grafico del punteggio e delle prove, non grafico dei prezzi intraday</td><td><a href="grafico.html">Grafico</a></td></tr>
<tr><td>Rischio/profitto esplicito</td><td>si'</td><td>no: c'e' un target fisso del 2% e nessun prezzo di stop o rapporto rischio/profitto</td><td><a href="limiti.html">Limiti</a></td></tr>
<tr><td>Prezzo intraday live</td><td>si'</td><td>no: usiamo candele giornaliere; il prezzo mostrato e' l'ultima quotazione, non tick per tick</td><td><a href="limiti.html">Limiti</a></td></tr>
<tr><td>Aggiornamento automatico</td><td>si'</td><td>si' (scan --auto, dashboard ogni 15 s, file runtime)</td><td><a href="index.html#scanner51">Scanner</a></td></tr>
<tr><td>Fonti citate</td><td>raro</td><td>si' (Coinbase Exchange, Yahoo Finance, stato fonti)</td><td><a href="index.html#scanner51">Scanner</a></td></tr>
<tr><td>Mobile a 390 px</td><td>varia</td><td>si' (schede compatte, nessun overflow)</td><td><a href="index.html#scanner51">Scanner</a></td></tr>
</tbody></table></div>

<h2>Cosa manca davvero</h2>
<p>Grafico dei prezzi intraday, rapporto rischio/profitto esplicito, stop price e prezzo target per singolo segnale. Se servono, vanno aggiunti in un blocco futuro. Non li abbiamo oggi.</p>
<p class="muted">Riferimenti: <a href="come-funziona.html">Come funziona</a>, <a href="limiti.html">Limiti</a>, <a href="qualita.html">Qualita'</a>.</p>
"""
    report = _block51_report()
    generated = str((report or {}).get("generated_at") or "non misurato")
    body += (
        f'<p class="muted">Fonte: test del repository e pagina <a href="qualita.html">/qualita</a>; '
        f"ultimo controllo dei dati: {html.escape(generated)} (reports/block51.json). "
        "Le funzioni non presenti sono dichiarate come mancanti.</p>"
    )
    return _page("Confronto", body, en="confronto")


def render_robustezza() -> str:
    """Block 52: robustness report page."""
    report_path = ROOT / "reports" / "block52.json"
    if not report_path.exists():
        body = "<h1>Robustezza (Block 52)</h1><p>non misurato: report block52.json assente</p>"
        return _page("Robustezza", body, en="robustezza")
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        body = "<h1>Robustezza (Block 52)</h1><p>non misurato: report illeggibile</p>"
        return _page("Robustezza", body, en="robustezza")
    if not report.get("measured"):
        reason = html.escape(str(report.get("error") or "dati assenti"))
        body = f"<h1>Robustezza (Block 52)</h1><p>non misurato: {reason}</p>"
        return _page("Robustezza", body, en="robustezza")

    def pct(value, digits=4, signed=False):
        if value is None:
            return "non misurato"
        sign = "+" if signed and float(value) > 0 else ""
        return f"{sign}{float(value):.{digits}f}".replace(".", ",") + "%"

    oos = report.get("out_of_sample") or {}
    folds = report.get("walk_forward_folds") or []
    scenarios = report.get("cost_scenarios") or {}
    bs = report.get("bootstrap") or {}
    cand = report.get("candidate_strategies") or {}
    folds_html = "".join(
        f"<tr><td>{f.get('fold')}</td><td>{f.get('operations') if f.get('operations') is not None else 'non misurato'}</td><td>{pct(f.get('return_pct'), 4, True)}</td><td>{_opt_pct(f.get('max_drawdown_pct'), 2)}</td></tr>"
        for f in folds
    )
    scen_html = "".join(
        f"<tr><td>{html.escape(k)}</td><td>{v.get('operations') if v.get('operations') is not None else 'non misurato'}</td><td>{pct(v.get('return_pct'), 4, True)}</td><td>{_opt_pct(v.get('max_drawdown_pct'), 2)}</td></tr>"
        for k, v in scenarios.items()
    )
    cand_rows = ""
    for k, v in cand.items():
        if not isinstance(v, dict):
            cand_rows += f"<tr><td>{html.escape(str(k))}</td><td colspan='7'>{html.escape(str(v))}</td></tr>"
            continue
        cand_rows += (
            f"<tr><td>{html.escape(str(v.get('name', k)))}</td>"
            f"<td><strong>{html.escape(str(v.get('verdict')))}</strong></td>"
            f"<td>{v.get('operations') if v.get('operations') is not None else 'non misurato'}</td>"
            f"<td>{pct(v.get('return_pct'), 4, True)}</td>"
            f"<td>{_opt_pct(v.get('max_drawdown_pct'), 2)}</td>"
            f"<td>{pct(v.get('slippage_return_pct'), 4, True)}</td>"
            f"<td>{pct(v.get('buyhold_return_pct'), 4, True)}</td>"
            f"<td>{html.escape(str(v.get('reason')))}</td></tr>"
        )
    cand_html = cand_rows
    oos_ops = oos.get('operations')
    body = (
        "<h1>Robustezza (Block 52)</h1>"
        f"<p>Generato: {html.escape(str(report.get('generated_at')))}</p>"
        f"<p>Verdetto: <strong>{html.escape(str(report.get('verdetto') or report.get('verdict')))}</strong></p>"
        f"<p>Fonte: Coinbase Exchange, candele pubbliche 1h reali; fee Coinbase Advanced (0,09% maker / 0,10% taker). Generato: {html.escape(str(report.get('generated_at')))}. Tutti i numeri qui sotto hanno questa provenienza.</p>"
        "<h2>Fuori campione</h2>"
        f"<p>operazioni: {'non misurato' if oos_ops is None else oos_ops} · rendimento: {pct(oos.get('return_pct'), 4, True)} · calo massimo: {pct(oos.get('max_drawdown_pct'), 2)}</p>"
        "<h2>Walk-forward (6 pieghe)</h2>"
        f"<div class='table-wrap' tabindex='0'><table><thead><tr><th>Piega</th><th>Ops</th><th>Rendimento</th><th>Calo max</th></tr></thead><tbody>{folds_html}</tbody></table></div>"
        "<h2>Costi e slippage</h2>"
        f"<div class='table-wrap' tabindex='0'><table><thead><tr><th>Scenario</th><th>Ops</th><th>Rendimento</th><th>Calo max</th></tr></thead><tbody>{scen_html}</tbody></table></div>"
        "<h2>Bootstrap</h2>"
        f"<p>IC 90%: [{_fmt_num(bs.get('ci90_low'), 4) if bs.get('ci90_low') is not None else 'non misurato'}, {_fmt_num(bs.get('ci90_high'), 4) if bs.get('ci90_high') is not None else 'non misurato'}] · prob. negativo: {pct(bs.get('prob_negative_pct'), 2)}</p>"
        "<h2>Strategie candidate (Block 52)</h2>"
        f"<div class='table-wrap table-wide' tabindex='0'><table class='site-scan'><thead><tr><th>Strategia</th><th>Verdetto</th><th>Ops</th><th>Rendimento</th><th>Calo max</th><th>Slippage +0,05%/lato</th><th>Buy&amp;hold</th><th>Motivo misurato</th></tr></thead><tbody>{cand_html}</tbody></table></div>"
        f"<p class='muted'>Fonte: Coinbase Advanced 1h, generato: {html.escape(str(report.get('generated_at')))}. Criterio: batte buy&amp;hold, drawdown &lt;= 50% di buy&amp;hold, &gt;= 100 operazioni fuori campione, positivo con slippage +0,05%/lato.</p>"
    )
    body += _transparency_section()
    return _page("Robustezza", body, en="robustezza")


def render_verifiche() -> str:
    """Block 54: real checks from reports/last_ci.json and reports/site_checks.json."""
    ci_path = ROOT / "reports" / "last_ci.json"
    checks_path = ROOT / "reports" / "site_checks.json"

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
            return "non misurato"
        return html.escape(str(value))

    ci = _read(ci_path)
    checks = _read(checks_path)
    body = [
        "<h1>Verifiche</h1>",
        '<p class="lead">Le verifiche fatte, con data, comando ed esito numerico reale. '
        "Questa pagina legge i file <code>reports/last_ci.json</code> e <code>reports/site_checks.json</code>: "
        "nessun numero è scritto a mano. Dove un controllo manca è scritto «non misurato».</p>",
    ]
    body.append("<section id=\"ci\"><h2>Ultima CI completa</h2>")
    if not ci:
        body.append('<p class="state"><strong>NON MISURATO:</strong> reports/last_ci.json assente o illeggibile. '
                    "Esegui <code>nottra-quant ci</code>.</p>")
    else:
        cov = ci.get("coverage_pct")
        cov_text = "non misurato" if cov is None else f"{float(cov):.2f}%".replace(".", ",")
        rows_ci = [
            ("Data controllo", ci.get("checked_at")),
            ("Comando", ci.get("command")),
            ("Esito", "ok" if ci.get("ok") else "FALLITA"),
            ("Ruff", "ok" if ci.get("ruff_ok") else "non misurato"),
            ("Test passati", ci.get("passed")),
            ("Test saltati", ci.get("skipped")),
            ("Test falliti", ci.get("failed")),
            ("Copertura", cov_text),
        ]
        body.append("<table><thead><tr><th>Voce</th><th>Valore reale</th></tr></thead><tbody>")
        body.extend(f"<tr><td>{html.escape(k)}</td><td>{_cell(v)}</td></tr>" for k, v in rows_ci)
        body.append("</tbody></table>")
        body.append('<p class="muted">Fonte: reports/last_ci.json, letto al momento della build.</p>')
    body.append("</section>")
    body.append("<section id=\"curl\"><h2>Controllo pagine pubbliche (curl)</h2>")
    if not checks:
        body.append('<p class="state"><strong>NON MISURATO:</strong> reports/site_checks.json assente o illeggibile. '
                    "Il controllo HTTP reale non è ancora stato eseguito. Comando: "
                    "<code>python -m nottra_quant.verifiche --base URL</code>.</p>")
    else:
        body.append(
            f'<p class="muted">Data controllo: {_cell(checks.get("generated_at"))} · '
            f'URL base: <code>{_cell(checks.get("base_url"))}</code> · comando: '
            f'<code>{_cell(checks.get("command"))}</code>. Risultato: {_cell(checks.get("ok"))}/'
            f'{_cell(checks.get("total"))} risposte 200, {_cell(checks.get("failed"))} diverse.</p>'
        )
        body.append(
            '<div class="table-wrap" tabindex="0"><table><thead><tr><th>Pagina</th><th>URL</th><th>Stato HTTP</th>'
            "<th>Esito</th><th>Byte</th><th>Tempo ms</th></tr></thead><tbody>"
        )
        for item in checks.get("checks") or []:
            ok = item.get("ok")
            body.append(
                f"<tr><td><code>{_cell(item.get('path'))}</code></td>"
                f'<td><code>{_cell(item.get("url"))}</code></td>'
                f'<td class="n">{_cell(item.get("status"))}</td>'
                f'<td>{"200 ok" if ok else "diverso da 200"}</td>'
                f'<td class="n">{_cell(item.get("bytes"))}</td>'
                f'<td class="n">{_cell(item.get("elapsed_ms"))}</td></tr>'
            )
        body.append("</tbody></table></div>")
        body.append('<p class="muted">Fonte: reports/site_checks.json. Ogni riga è una richiesta HTTP reale.</p>')
    body.append("</section>")
    body.append(
        "<section id=\"regola\"><h2>Regola e altre verifiche</h2>"
        '<p class="lead">Regola: se un dato manca, la pagina scrive «non misurato». '
        "Nessun esito è inventato o stimato.</p>"
        "<ul>"
        '<li><a href="qualita.html">Qualità del progetto</a>: funzione per funzione.</li>'
        '<li><a href="trasparenza.html">Trasparenza</a>: ogni dichiarazione con la sua prova.</li>'
        '<li><a href="limiti.html">Limiti</a>: cosa il sistema non sa fare.</li>'
        "</ul>"
        '<p class="muted">File letti: <code>reports/last_ci.json</code>, '
        "<code>reports/site_checks.json</code>, <code>reports/audit-block46.md</code>.</p></section>"
    )
    return _page("Verifiche", "".join(body), en="verifiche")


def build_site(
    scan_path: Path | None = None,
    out_dir: Path | None = None,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Write index.html, come-funziona.html and limiti.html. Returns paths/sizes."""
    out = Path(out_dir) if out_dir is not None else DEFAULT_OUT
    out.mkdir(parents=True, exist_ok=True)
    payload = load_payload(scan_path)
    stamp = now or datetime.now(UTC)
    started = time.perf_counter()
    web = strip_secrets(collect_web_payloads(now=stamp))
    web["collected_in_s"] = round(time.perf_counter() - started, 3)
    web["stale"] = web_json_stale(web.get("generated_at"), now=stamp)
    pages = {
        "index.html": render_index(payload, now=now),
        "grafico.html": render_grafico(web, now=stamp),
        "risultati.html": render_risultati(web, now=stamp),
        "perche.html": render_perche(web),
        "trasparenza.html": render_trasparenza(web, now=stamp),
        "come-funziona.html": render_come_funziona(),
        "limiti.html": render_limiti(),
        "qualita.html": render_qualita(),
        "confronto.html": render_confronto(),
        "robustezza.html": render_robustezza(),
        "verifiche.html": render_verifiche(),
        "scanner51.csv": render_scanner_csv(),
        "scanner51.json": render_scanner_json(),
        "risultati.json": render_risultati_json(web),
    }
    from .site_en import render_en_pages

    for en_name, en_text in render_en_pages(web=web, now=stamp).items():
        pages[f"en/{en_name}"] = en_text
    bundle_text = json.dumps(web, ensure_ascii=False, indent=1, default=str)
    pages["web-data.json"] = bundle_text
    # Automatic key check: refuse a build that would publish a secret.
    for name, text in pages.items():
        findings = scan_for_secrets(text)
        if findings:
            raise ValueError(f"refused build: {name}: {'; '.join(findings)}")
    written = []
    for name, text in pages.items():
        target = out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        written.append({"file": name, "bytes": target.stat().st_size})
    total = sum(item["bytes"] for item in written)
    return {
        "available": payload is not None,
        "stale": (payload is None or _is_stale_payload(payload, stamp)) or bool(web.get("stale")),
        "web_stale": bool(web.get("stale")),
        "out_dir": str(out),
        "files": written,
        "total_bytes": total,
        "index_bytes": next((i["bytes"] for i in written if i["file"] == "index.html"), 0),
        "web_bytes": next((i["bytes"] for i in written if i["file"] == "web-data.json"), 0),
        "generated_at": (payload or {}).get("generated_at"),
        "web_generated_at": web.get("generated_at"),
    }
