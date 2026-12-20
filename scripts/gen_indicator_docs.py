"""Genera docs/indicatori.md dal catalogo di indicatori."""
from pathlib import Path

from nottra_quant.indicator_catalog import CATALOG

ROOT = Path(__file__).resolve().parents[1]

EXAMPLES = {
    "SMA(3)": "Serie con chiusura [1, 2, 3, 4, 5] -> valori [1.0, 1.5, 2.0, 3.0, 4.0]",
    "RSI(2)": "Serie [10, 12, 11, 13, 12, 14], n=2 -> RSI approx [100.0, 100.0, 66.67, 66.67, 66.67, 66.67]",
    "ATR(2)": "Serie [10, 12, 11, 13, 12, 14], n=2 -> ATR approx [1.0, 1.75, 2.0, 2.0, 2.0, 2.0]",
    "OBV": "Volume costante 1, chiusura [10, 12, 11, 13, 12, 14] -> OBV approx [20, 32, 43, 56, 68, 82]",
    "mean": "Chiusure [1, 2, 3] -> 2.0",
    "median": "Chiusure [1, 2, 3] -> 2.0",
    "std": "Chiusure [1, 2, 3] -> approx 0.8165",
}


def param_str(params):
    if not params:
        return "nessun parametro"
    return ", ".join(f"{k}={v}" for k, v in params.items())


def main():
    lines = [
        "# Indicatori",
        "",
        "3 record richiedono dati orderflow e sono \"non misurato\": OrderFlowDelta, NetVolume, VolumeDelta.",
        "Totale di indicatori misurabili: 815.",
        "",
    ]
    for cat in ("trend", "momentum", "volatilità", "volume", "statistiche", "orderflow"):
        lines.append(f"## {cat}")
        lines.append("")
        for r in CATALOG:
            if r["category"] != cat:
                continue
            lines.append(f"### {r['name']}")
            lines.append("")
            lines.append(f"- Formula: {r['formula']}")
            lines.append(f"- Parametri: {param_str(r['params'])}")
            example = EXAMPLES.get(r["name"])
            if example is None:
                lines.append("- Esempio: non disponibile")
            else:
                lines.append(f"- Esempio: {example}")
            lines.append("")
    out = "\n".join(lines)
    (ROOT / "docs" / "indicatori.md").write_text(out, encoding="utf-8")


if __name__ == "__main__":
    main()
