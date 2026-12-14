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
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .design_css import SHARED_CSS, SITE_ONLY_CSS
from .transparency import age_label, source_label, transparency_rows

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
        return "n/d"
    number = float(value)
    sign = "+" if number > 0 else ""
    return f"{sign}{number:.1f}%".replace(".", ",")


def _fmt_num(value: Any, digits: int = 2) -> str:
    if value is None:
        return "n/d"
    return f"{float(value):,.{digits}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _fmt_score(value: Any) -> str:
    if value is None:
        return "n/d"
    return f"{float(value):.4f}".replace(".", ",")


def _fmt_price(value: Any) -> str:
    if value is None:
        return "n/d"
    return _fmt_num(value, 2)


def _data_day(row: dict[str, Any]) -> str:
    raw = str(row.get("data_at") or "")
    date_part = raw.split(" ")[0].split("T")[0]
    return date_part or "n/d"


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
                "data_day": "n/d",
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
                "data_day": "n/d",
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
                "data_day": "n/d",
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


CSS = SHARED_CSS + SITE_ONLY_CSS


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
    document.querySelectorAll('th button[data-sort]').forEach(b=>b.setAttribute('aria-sort','none'));
    btn.setAttribute('aria-sort', sortDir>0?'ascending':'descending');
  });
});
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


def _page(title: str, body: str) -> str:
    return (
        "<!doctype html>\n"
        '<html lang="it">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{html.escape(title)} — nottra-quant</title>\n"
        f"<style>{CSS}</style>\n</head>\n<body>\n<main class=\"site-main\" id=\"contenuto\">\n"
        "<header><h1>nottra-quant — scanner pubblico</h1><a href=\"#contenuto\">Salta al contenuto</a>"
        '<nav class="topnav" aria-label="sezioni">'
        '<a href="index.html">Scanner</a>'
        '<a href="come-funziona.html">Come funziona</a>'
        '<a href="limiti.html">Limiti</a>'
        "</nav></header>\n"
        f"{body}\n{_legal_block()}\n</main>\n</body>\n</html>\n"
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
        return _page("Scanner", body)
    rows = _rows_from_payload(payload)
    generated = str(payload.get("generated_at") or "")
    newest = max((r["data_at"] for r in rows if r["data_at"]), default="")
    head = "".join(
        [
            "<tr>",
            '<th><button aria-sort="none" aria-label="Ordina per mercato" data-sort="asset" type="button">Mercato</button></th>',
            '<th><button aria-sort="none" aria-label="Ordina per punteggio" data-sort="score" type="button">Punteggio</button></th>',
            '<th><button aria-sort="none" aria-label="Ordina per trend" data-sort="trend" type="button">Trend</button></th>',
            '<th><button aria-sort="none" aria-label="Ordina per forza a 1 mese" data-sort="mom1" type="button">Forza 1 mese</button></th>',
            '<th><button aria-sort="none" aria-label="Ordina per forza a 3 mesi" data-sort="mom3" type="button">Forza 3 mesi</button></th>',
            '<th><button aria-sort="none" aria-label="Ordina per forza a 12 mesi" data-sort="mom12" type="button">Forza 12 mesi</button></th>',
            '<th><button aria-sort="none" aria-label="Ordina per volatilità 20 giorni" data-sort="vol" type="button">Volatilità 20 giorni</button></th>',
            '<th><button aria-sort="none" aria-label="Ordina per volume relativo" data-sort="relvol" type="button">Volume relativo</button></th>',
            '<th><button aria-sort="none" aria-label="Ordina per data e ora del dato" data-sort="data" type="button">Data e ora del dato</button></th>',
            '<th><button aria-sort="none" aria-label="Ordina per fonte ed età del dato" data-sort="source" type="button">Fonte e età</button></th>',
            "</tr>",
        ]
    )
    body_rows = []
    for row in rows:
        trend = "sopra media 200" if row["above"] else "sotto media 200"
        if row["score"] is None and not row["in_score"]:
            trend = "n/d"
        reason = row["reason_text"] or row["note"] or "Motivo non disponibile in questa scansione."
        if row["note"]:
            reason = f"{row['note']}. {reason}" if row["reason_text"] else row["note"]
        src_label = source_label(row.get("source"))
        age_txt = age_label(row.get("age_minutes"))
        if row.get("market") != "crypto":
            # Daily bars: one session old is the design, say so in plain words.
            age_txt = f"{age_txt} (ultima seduta)"
        if row.get("relvol") is None:
            vol_decl = f"volume non disponibile (fonte: {src_label})"
        else:
            vol_decl = f"volume misurato (fonte: {src_label})"
        reason = f"{reason} · {vol_decl}"
        src_cell = f"{html.escape(src_label)} · età {html.escape(age_txt)}"
        body_rows.append(
            "<tr tabindex=\"0\" role=\"button\" aria-expanded=\"false\" aria-controls=\"reason-{key}\" data-asset=\"{a}\" data-score=\"{s}\" data-trend=\"{t}\" data-mom1=\"{m1}\" "
            "data-mom3=\"{m3}\" data-mom12=\"{m12}\" data-vol=\"{v}\" data-relvol=\"{r}\" data-data=\"{d}\">"
            "<td><strong>{a}</strong><br><span class=\"muted\">{n}</span></td>"
            "<td class=\"n\">{s}</td><td>{t}</td><td class=\"n\">{m1}</td><td class=\"n\">{m3}</td><td class=\"n\">{m12}</td><td class=\"n\">{v}</td><td class=\"n\">{r}</td>"
            "<td>{d}</td><td>{src}</td></tr>"
            "<tr class=\"reason-row\" id=\"reason-{key}\" data-for=\"{key}\"><td colspan=\"10\">{reason}</td></tr>".format(
                a=html.escape(row["asset"]),
                s=_fmt_score(row["score"]),
                t=html.escape(trend),
                m1=_fmt_pct(row["mom1"]),
                m3=_fmt_pct(row["mom3"]),
                m12=_fmt_pct(row["mom12"]),
                v=_fmt_pct(row["vol"]),
                r=("n/d" if row["relvol"] is None else _fmt_num(row["relvol"], 3)),
                d=html.escape(row["data_at"] or "n/d"),
                src=src_cell,
                n=html.escape(row["name"]),
                key=html.escape(row["asset"]),
                reason=html.escape(reason),
            )
        )
    body = (
        "<h1>Scanner — fatti, non previsioni</h1>"
        '<p class="lead">17 mercati guardati dai dati storici. Tocca una riga per vedere il motivo. '
        "Il punteggio ordina i fatti: non prevede il futuro.</p>"
        f'<p class="muted">Scansione generata: {html.escape(generated)}. '
        f"Ultimo dato in tabella: {html.escape(newest)}. "
        "I dati sono giornalieri: l'ora è l'inizio della seduta.</p>"
        '<div class="controls"><label>Cerca <input id="q" type="search" placeholder="simbolo, es. BTC"></label></div>'
        f"<div class=\"table-wrap\"><table class=\"site-scan\"><thead>{head}</thead><tbody>{''.join(body_rows)}</tbody></table></div>"
        f"<script>{SCRIPT}</script>"
    )
    body += _transparency_section()
    return _page("Scanner", body)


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
"""
    return _page("Come funziona", body)


def render_limiti() -> str:
    body = f"""
<h1>Limiti</h1>
<p class="lead">Cosa questo software non sa fare. Leggilo prima di credere ai numeri.</p>
<ul>
<li>Non sa prevedere il futuro.</li>
<li>Non sa dare consigli di investimento.</li>
<li>Non esegue ordini. Non compra e non vende.</li>
<li>Non usa prezzi in tempo reale. Usa dati giornalieri storici.</li>
<li>Non conosce le tue tasse, i tuoi costi, i tuoi obiettivi.</li>
<li>Il punteggio descrive il passato. Può sbagliare spesso.</li>
<li>Se un dato manca, la pagina lo dice. Non inventa numeri.</li>
<li>Se la scansione è troppo vecchia, la pagina mostra lo stato di dato non aggiornato.</li>
<li>Il volume arriva dalle fonti che rispondono. Se una fonte non dà volume per un mercato, quel mercato lo dichiara da solo.</li>
<li>Le notizie non sono usate per decidere. Servono solo come contesto quando sono presenti.</li>
</ul>
<p>{LEGAL_TEXT}</p>
"""
    return _page("Limiti", body)


def load_payload(scan_path: Path | None = None) -> dict[str, Any] | None:
    path = Path(scan_path) if scan_path is not None else DEFAULT_SCAN
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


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
    pages = {
        "index.html": render_index(payload, now=now),
        "come-funziona.html": render_come_funziona(),
        "limiti.html": render_limiti(),
    }
    written = []
    for name, text in pages.items():
        target = out / name
        target.write_text(text, encoding="utf-8")
        written.append({"file": name, "bytes": target.stat().st_size})
    total = sum(item["bytes"] for item in written)
    return {
        "available": payload is not None,
        "stale": payload is None or _is_stale_payload(payload, now or datetime.now(UTC)),
        "out_dir": str(out),
        "files": written,
        "total_bytes": total,
        "index_bytes": next((i["bytes"] for i in written if i["file"] == "index.html"), 0),
        "generated_at": (payload or {}).get("generated_at"),
    }
