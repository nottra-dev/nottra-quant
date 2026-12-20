"""Generate the intraday chart pages (IT/EN) in site/ and site/en/."""
from pathlib import Path

from nottra_quant.intraday_chart import load_payload, render_html

ROOT = Path(__file__).resolve().parents[1]
payload = load_payload()
out_it = ROOT / "site" / "grafico_intraday.html"
out_en = ROOT / "site" / "en" / "grafico_intraday.html"
out_it.write_text(render_html(payload, "BTC", "1h", None, "it"), encoding="utf-8")
out_en.write_text(render_html(payload, "BTC", "1h", None, "en"), encoding="utf-8")
print(out_it)
print(out_en)
