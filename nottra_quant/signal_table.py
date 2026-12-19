"""Block 56: tabella dei segnali (simbolo, stato, stop, TP1, TP2, esito).

I valori mancanti vengono scritti "non misurato"; nessun numero è inventato.
La tabella ha filtri per simbolo e stato (aperto, chiuso, scaduto).
"""
from __future__ import annotations

from typing import Any

NOT_MEASURED = "non misurato"


def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _fmt(value: Any) -> str:
    if value is None:
        return NOT_MEASURED
    if isinstance(value, float):
        return f"{value:.4f}".rstrip("0").rstrip(".")
    return str(value)


def render_signal_table(signals: list[dict[str, Any]]) -> str:
    """Render a simple HTML table with symbol/status filters."""
    rows: list[str] = []
    symbols: set[str] = set()
    for sig in signals:
        status = sig.get("status")
        if status not in ("aperto", "chiuso", "scaduto"):
            status = "aperto"
        cells = [
            _fmt(sig.get("symbol")),
            _fmt(sig.get("direction")),
            status,
            _fmt(sig.get("entry_price")),
            _fmt(sig.get("stop_price")),
            _fmt(sig.get("tp1_price")),
            _fmt(sig.get("tp2_price")),
            _fmt(sig.get("exit_price")),
            _fmt(sig.get("result_R")),
            _fmt(sig.get("result_eur")),
            _fmt(sig.get("reason")),
        ]
        sym = _esc(cells[0])
        row = f'<tr data-sym="{sym}" data-status="{status}">'
        row += "".join(f"<td>{_esc(c)}</td>" for c in cells)
        row += "</tr>"
        rows.append(row)
        symbols.add(sym)
    body = "\n".join(rows) if rows else '<tr><td colspan="11">nessun segnale</td></tr>'
    sym_opts = "".join(f'<option value="{s}">{s}</option>' for s in sorted(symbols))
    status_opts = "".join(
        f'<option value="{s}">{s}</option>' for s in ("aperto", "chiuso", "scaduto")
    )
    html = f"""<table class="signal-table">
<caption>Segnali: ingresso, stop, TP1, TP2, esito reale (R e euro) o "non misurato"</caption>
<select id="f-sym"><option value="">tutto</option>{sym_opts}</select>
<select id="f-status">{status_opts}</select>
<tbody>
{body}
</tbody>
</table>
<script>
(function() {{
  var sym = document.getElementById('f-sym');
  var st = document.getElementById('f-status');
  var rows = document.querySelectorAll('tr[data-sym]');
  function apply() {{
    rows.forEach(function(r) {{
      var show = (sym.value === '' || r.getAttribute('data-sym') === sym.value) &&
                 (st.value === '' || r.getAttribute('data-status') === st.value);
      r.style.display = show ? '' : 'none';
    }});
  }}
  sym.addEventListener('change', apply);
  st.addEventListener('change', apply);
}})();
</script>"""
    return html
