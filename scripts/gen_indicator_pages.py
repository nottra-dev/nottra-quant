"""Genera site/indicazioni.html e site/en/indicazioni.html dal catalogo."""
import json
from pathlib import Path

from nottra_quant.indicator_catalog import CATALOG
from nottra_quant.indicators import series_from_candles

ROOT = Path(__file__).resolve().parents[1]

STYLE = """
body{margin:0;font:400 15px system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;background:#0d1117;color:#e6edf3}
main{padding:16px;max-width:980px;margin:0 auto;display:flex;flex-direction:column;gap:10px}
#hdr{background:#161b22;border:1px solid #30363d;border-radius:8px;padding:10px 14px;font-size:14px}
#controls{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
input,select,button{background:#1c232e;color:#e6edf3;border:1px solid #30363d;border-radius:6px;padding:6px 10px;font-size:14px}
#list{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:6px}
#list li{background:#161b22;border:1px solid #30363d;border-radius:8px;padding:8px 12px}
#list li .name{font-weight:700}
#list li .cat{color:#a7b3c0;font-size:12px}
#list li .formula{color:#c9d1d9;font-size:13px}
#list li .params{color:#a7b3c0;font-size:12px}
#chartbox{background:#161b22;border:1px solid #30363d;border-radius:8px;padding:10px 14px}
canvas{border:1px solid #30363d;border-radius:8px;background:#0b0f14;width:100%;max-height:320px}
.muted{color:#a7b3c0;font-size:13px}
@media (max-width:390px){ main{padding:8px} #controls,.chartbox > div{display:flex;flex-direction:column;gap:6px} }
"""

JS = """
let filterCat = 'all';
let query = '';
function renderList() {
  const list = document.getElementById('list');
  list.innerHTML = '';
  for (const r of REC) {
    if (filterCat !== 'all' && r.category !== filterCat) { continue; }
    const hay = (r.name + ' ' + r.category + ' ' + r.formula + ' ' + JSON.stringify(r.params || {})).toLowerCase();
    if (query && !hay.includes(query.toLowerCase())) { continue; }
    const li = document.createElement('li');
    const name = document.createElement('div');
    name.className = 'name';
    name.textContent = r.name;
    const cat = document.createElement('div');
    cat.className = 'cat';
    cat.textContent = r.category;
    const formula = document.createElement('div');
    formula.className = 'formula';
    formula.textContent = r.formula;
    const params = document.createElement('div');
    params.className = 'params';
    params.textContent = r.params ? 'Parametri: ' + Object.entries(r.params).map((kv) => kv[0] + '=' + kv[1]).join(', ') : 'Parametri: nessuno';
    li.appendChild(name); li.appendChild(cat); li.appendChild(formula); li.appendChild(params);
    list.appendChild(li);
  }
}
function onFilter(cat) { filterCat = cat; renderList(); }
function plot() {
  const sel = document.getElementById('sel');
  const info = document.getElementById('cinfo');
  const cv = document.getElementById('cv');
  const name = sel.value;
  const data = VALS[name];
  if (!data) { info.textContent = 'Nessun dato numerico per questo indicatore.'; return; }
  const ctx = cv.getContext('2d');
  const W = cv.width;
  const H = cv.height;
  ctx.clearRect(0, 0, W, H);
  let min = Infinity;
  let max = -Infinity;
  for (const v of data) { if (v < min) { min = v; } if (v > max) { max = v; } }
  if (!isFinite(min) || !isFinite(max) || max - min < 1e-12) { info.textContent = 'Dati senza varianza.'; return; }
  ctx.strokeStyle = '#58a6ff';
  ctx.beginPath();
  const step = W / Math.max(1, data.length - 1);
  for (let i = 0; i < data.length; i++) {
    const x = i * step;
    const y = H - ((data[i] - min) / (max - min)) * (H - 8) - 4;
    if (i === 0) { ctx.moveTo(x, y); } else { ctx.lineTo(x, y); }
  }
  ctx.stroke();
  info.textContent = name + ' | ' + data.length + ' valori';
}
const sel = document.getElementById('sel');
for (const r of REC) {
  if (r.name in VALS) {
    const o = document.createElement('option');
    o.value = r.name;
    o.textContent = r.name;
    sel.appendChild(o);
  }
}
document.getElementById('sel').addEventListener('change', plot);
document.getElementById('q').addEventListener('input', function () { query = this.value; renderList(); });
renderList();
"""

TEMPLATE = """<!doctype html>
<html lang="__LANG__">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__ - nottra-quant</title>
<style>__STYLE__</style>
</head>
<body>
<main>
<div id="hdr">__HDR__</div>
<div id="controls"><input id="q" type="text" placeholder="__PH__">__BUTTONS__</div>
<ul id="list"></ul>
<section id="chartbox"><h2>Grafico</h2><div><label>Indicatore:</label><select id="sel"></select></div><canvas id="cv" width="600" height="220"></canvas><div id="cinfo" class="muted"></div></section>
</main>
<script>
const REC = __REC__;
const VALS = __VALS__;
__JS__
</script>
</body>
</html>
"""


def load_data():
    data = json.loads((ROOT / "reports" / "live_intraday.json").read_text(encoding="utf-8"))
    series = series_from_candles(data["symbols"]["BTC"]["timeframes"]["1h"]["candles"])
    records = []
    vals = {}
    for r in CATALOG:
        records.append({"name": r["name"], "category": r["category"], "formula": r["formula"], "params": r["params"]})
        if r["func"] is not None:
            out = r["func"](series, **r["params"])
            if isinstance(out, list):
                vals[r["name"]] = out
    return records, vals


def render_page(lang, title, hdr, placeholder, buttons, records, vals):
    html = TEMPLATE
    html = html.replace("__LANG__", lang)
    html = html.replace("__TITLE__", title)
    html = html.replace("__HDR__", hdr)
    html = html.replace("__STYLE__", STYLE)
    html = html.replace("__PH__", placeholder)
    html = html.replace("__BUTTONS__", buttons)
    html = html.replace("__REC__", json.dumps(records, ensure_ascii=False))
    html = html.replace("__VALS__", json.dumps(vals, ensure_ascii=False))
    html = html.replace("__JS__", JS)
    return html


def main():
    records, vals = load_data()
    counted = [r for r in CATALOG if r["func"] is not None]
    non_measured = [r for r in CATALOG if r["func"] is None]
    hdr_it = f"{len(counted)} indicatori misurabili | {len(non_measured)} record non misurati (richiedono dati orderflow) | Ultimo aggiornamento: 2026-12-20"
    hdr_en = f"{len(counted)} measurable indicators | {len(non_measured)} records not measured (require orderflow data) | Last update: 2026-12-20"
    it_buttons = " ".join(
        f"<button onclick=\"onFilter('{c}')\">{t}</button>"
        for c, t in (("all", "Tutti"), ("trend", "Trend"), ("momentum", "Momentum"),
                      ("volatilità", "Volatilità"), ("volume", "Volume"),
                      ("statistiche", "Statistiche"), ("orderflow-ready", "Orderflow"))
    )
    en_buttons = " ".join(
        f"<button onclick=\"onFilter('{c}')\">{t}</button>"
        for c, t in (("all", "All"), ("trend", "Trend"), ("momentum", "Momentum"),
                      ("volatilità", "Volatility"), ("volume", "Volume"),
                      ("statistiche", "Statistics"), ("orderflow-ready", "Orderflow"))
    )
    html_it = render_page("it", "Indicatori", hdr_it, "Cerca per nome...", it_buttons, records, vals)
    html_en = render_page("en", "Indicators", hdr_en, "Search by name...", en_buttons, records, vals)
    (ROOT / "site" / "indicazioni.html").write_text(html_it, encoding="utf-8")
    (ROOT / "site" / "en" / "indicazioni.html").write_text(html_en, encoding="utf-8")
    print("written")


if __name__ == "__main__":
    main()
