"""Block 58: pagina footprint (IT/EN) con auto-refresh."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_PATH = ROOT / "nottra_quant" / "footprint_template.html"

LABELS = {
    "it": {
        "title": "Footprint e volume profile - nottra-quant",
        "no_candles": "Nessuna candela disponibile.",
        "stale": "Dati non aggiornati: la fonte potrebbe essere ferma. Valori non misurati.",
        "zoom_out": "-",
        "zoom_in": "+",
        "reset": "Reset",
        "last_update": "Ultimo aggiornamento",
        "refresh": "Aggiornamento automatico ogni 60s",
        "how_title": "Come si legge",
        "how_lines": [
            "Delta = volume buy - volume sell della candela. Positivo = pressione acquirente.",
            "Squilibrio (imbalance): un livello con buy/sell >= 3:1 (o viceversa) mostra chi controlla quel prezzo.",
            "Stacked imbalance: due o piu' livelli consecutivi squilibrati nella stessa direzione.",
            "Assorbimento: volume alto su un livello con delta piccolo e prezzo che non passa = vendita/accettazione.",
            "Divergenza delta: prezzo sale ma delta negativo (o viceversa) = possibile debolezza.",
            "POC = prezzo con piu' volume; VAH/VAL delimitano la value area (70% del volume); HVN/LVN zone dense/rare.",
            "TPO: lettere A, B, C... per bracket di 30 minuti. Initial balance = range della prima ora.",
        ],
        "example": "Esempio dai dati mostrati: POC ",
        "legend_buy": "Buy",
        "legend_sell": "Sell",
        "legend_poc": "POC",
        "legend_vah": "VAH",
        "legend_val": "VAL",
        "legend_abs": "Assorbimento",
        "legend_div": "Divergenza",
    },
    "en": {
        "title": "Footprint and volume profile - nottra-quant",
        "no_candles": "No candles available.",
        "stale": "Data stale: source may be down. Values not measured.",
        "zoom_out": "-",
        "zoom_in": "+",
        "reset": "Reset",
        "last_update": "Last update",
        "refresh": "Auto-refresh every 60s",
        "how_title": "How to read",
        "how_lines": [
            "Delta = buy volume - sell volume of the candle. Positive = buying pressure.",
            "Imbalance: a level with buy/sell >= 3:1 (or vice versa) shows who controls that price.",
            "Stacked imbalance: two or more consecutive levels imbalanced in the same direction.",
            "Absorption: high volume on a level with small delta and price not passing = acceptance.",
            "Delta divergence: price up but delta negative (or vice versa) = possible weakness.",
            "POC = price with most volume; VAH/VAL bound the value area (70% of volume); HVN/LVN dense/rare zones.",
            "TPO: letters A, B, C... per 30-minute bracket. Initial balance = first hour range.",
        ],
        "example": "Example from shown data: POC ",
        "legend_buy": "Buy",
        "legend_sell": "Sell",
        "legend_poc": "POC",
        "legend_vah": "VAH",
        "legend_val": "VAL",
        "legend_abs": "Absorption",
        "legend_div": "Divergence",
    },
}


def render_html(data: dict, lang: str = "it") -> str:
    L = LABELS[lang]
    header = (
        f"Footprint 1m | {data.get('symbol','XBTUSD')} | "
        f"Fonte: {data.get('source','')} | "
        f"Trade: {data.get('trade_count','?')} | "
        f"Aggiornato: {data.get('generated_at_rome','')}"
    )
    meta = f"{L['last_update']}: {data.get('generated_at_utc','')}"
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    html = template
    html = html.replace("__LANG__", lang)
    html = html.replace("__TITLE__", L["title"])
    html = html.replace("__HDR__", header)
    html = html.replace("__META__", meta)
    html = html.replace("__DATA__", json.dumps(data))
    html = html.replace("__LABELS__", json.dumps(L))
    html = html.replace("__ZOOM_OUT__", L["zoom_out"])
    html = html.replace("__ZOOM_IN__", L["zoom_in"])
    html = html.replace("__RESET__", L["reset"])
    html = html.replace("__BUY__", L["legend_buy"])
    html = html.replace("__SELL__", L["legend_sell"])
    html = html.replace("__POC__", L["legend_poc"])
    html = html.replace("__VAH__/__VAL__", L["legend_vah"] + "/" + L["legend_val"])
    html = html.replace("__ABS__", L["legend_abs"])
    html = html.replace("__DIV__", L["legend_div"])
    html = html.replace("__HOW_TITLE__", L["how_title"])
    html = html.replace("__LEGEND_TITLE__", L["legend_buy"] + "/" + L["legend_sell"])
    return html
