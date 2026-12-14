"""Block 34: one shared design system for site and dashboard."""

from __future__ import annotations

from datetime import UTC, datetime

from nottra_quant.dashboard import PAGE
from nottra_quant.design_css import DASHBOARD_ONLY_CSS, SHARED_CSS, SITE_ONLY_CSS
from nottra_quant.site_generator import render_index

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)
PAYLOAD = {
    "generated_at": "2026-12-13T11:46:30.026714+00:00",
    "kept": [
        {
            "asset": "AAPL",
            "market": "azioni",
            "price": 338.65,
            "data_at": "2026-12-11 00:00:00+00:00",
            "above_ma200": True,
            "mom1_pct": -4.77,
            "mom3_pct": 1.67,
            "mom12_pct": 21.48,
            "volatility_20d_pct": 19.29,
            "relative_volume": 0.993,
            "reason_text": "sopra la media 200 da 178 giorni",
            "score": 4.84,
        }
    ],
    "stale": [],
    "filters": {"removed_low_volume_assets": ["BTC"]},
}


def _lum(hexc: str) -> float:
    hexc = hexc.lstrip("#")
    parts = [int(hexc[i : i + 2], 16) / 255 for i in (0, 2, 4)]

    def f(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * f(parts[0]) + 0.7152 * f(parts[1]) + 0.0722 * f(parts[2])


def _ratio(fg: str, bg: str) -> float:
    hi, lo = max(_lum(fg), _lum(bg)), min(_lum(fg), _lum(bg))
    return (hi + 0.05) / (lo + 0.05)


def test_shared_css_is_one_source_for_both_surfaces():
    assert "--bg:#0d1117" in SHARED_CSS
    assert "--bg:#0d1117" in PAGE
    assert "tabular-nums" in SHARED_CSS and "tabular-nums" in PAGE
    assert ".badge" in SHARED_CSS and ".topnav" in SHARED_CSS
    assert "--t5:22px" in SHARED_CSS
    assert "linear-gradient" not in SHARED_CSS
    assert "backdrop-filter" not in SHARED_CSS
    assert "http://" not in SHARED_CSS and "https://" not in SHARED_CSS
    assert SITE_ONLY_CSS.strip() and DASHBOARD_ONLY_CSS.strip()


def test_all_text_pairs_pass_contrast():
    pairs = [
        ("#e6edf3", "#0d1117"),
        ("#c9d1d9", "#161b22"),
        ("#a7b3c0", "#161b22"),
        ("#a7b3c0", "#0d1117"),
        ("#58a6ff", "#0d1117"),
        ("#58a6ff", "#161b22"),
        ("#3fb950", "#161b22"),
        ("#ff7b72", "#161b22"),
        ("#e3b341", "#2a2110"),
        ("#3fb950", "#12291a"),
        ("#ff7b72", "#2d1414"),
    ]
    for fg, bg in pairs:
        assert _ratio(fg, bg) >= 4.5, (fg, bg, _ratio(fg, bg))


def test_site_rows_keyboard_and_sort_aria():
    index = render_index(PAYLOAD, now=NOW)
    assert 'aria-label="Ordina per punteggio"' in index
    assert 'aria-sort="none"' in index
    assert 'tabindex="0"' in index
    assert 'aria-expanded="false"' in index
    assert "Salta al contenuto" in index
    assert 'class="table-wrap"' in index
    assert ".badge" in index  # shared classes present in the same file
    assert "http://" not in index and "https://" not in index


def test_dashboard_header_and_skip_link():
    assert "nottra-quant — dashboard locale" in PAGE
    assert "Salta al contenuto" in PAGE
    assert 'id="contenuto"' in PAGE
    assert "data-scan-sort" in PAGE
    assert "aria-sort" in PAGE  # dashboard sortable headers get aria-sort
    assert "--accent:#58a6ff" in PAGE
