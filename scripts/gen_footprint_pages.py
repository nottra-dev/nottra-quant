"""Genera le pagine footprint IT/EN in site/ e site/en/."""
from __future__ import annotations

import json
from pathlib import Path

from nottra_quant.footprint_page import render_html

ROOT = Path(__file__).resolve().parents[1]
data = json.loads((ROOT / "site" / "footprint.json").read_text(encoding="utf-8"))
out_it = ROOT / "site" / "footprint.html"
out_en = ROOT / "site" / "en" / "footprint.html"
out_it.write_text(render_html(data, "it"), encoding="utf-8")
out_en.write_text(render_html(data, "en"), encoding="utf-8")
print(out_it)
print(out_en)
