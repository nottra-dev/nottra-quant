# Blocco 55 — Traduzione EN delle quattro pagine rimanenti e testo del grafico

Generato: 2026-12-19T12:38:38.395410+00:00 (dopo CI, rebuild, deploy e verifica live)

Tutto con prova accanto. Solo numeri misurati. Nessuna previsione e nessuna
promessa di rendimento (regola scritta in `docs/roadmap.md`).

## 1. Quattro pagine EN (Grafico, Qualità, Confronto, Verifiche)

- `site/en/grafico.html`, `site/en/qualita.html`, `site/en/confronto.html`, `site/en/verifiche.html`: le quattro pagine italiane rimanenti sono tradotte in inglese, con menu e footer bilingue e link alle versioni inglesi.
- Stesse numeri: ogni numero visibile nella pagina inglese esiste anche nella pagina italiana corrispondente, con lo stesso formato (virgola italiana).
- Dati mancanti in inglese: `not measured`.
- Prove: `tests/test_block55.py` (9 test).

## 2. Testo dinamico del grafico EN (enText)

- `nottra_quant/site_en.py::_chart_js_en`: estesa la catena `enText` per tradurre le stringhe italiane che arrivano dal payload (`web-data.json`): `prezzo di mercato`, `scarto oltre la soglia: i due mondi non coincidono`, `scarto dentro la soglia dichiarata`, `nessun prezzo`, `non misurato: manca un dato`, `exchange pubblico, sola lettura, nessuna chiave`, `nessun exchange collegato`, `volume misurato da`, `dato oltre la soglia`, `punti di prezzo`, `X non disponibile`, `X aggregati dalle candele Y reali`, `X candele Y reali`, `soglia` dove indicata.
- Verificato con i dati reali: nessuna stringa italiana residua nel meta e nella legenda del grafico EN (script `check_en_meta.mjs`).

## 3. Screenshot

- 12 PNG in `docs/block55/`: grafico, qualità, confronto, verifiche × 390, 768, 1440.
- 0 overflow orizzontale, 0 errori JS (script `shots55.mjs`).

## 4. CI, rebuild, audit, scan51, block52

- CI: **770 passati, 3 saltati, 0 falliti**, coverage **82,07%** (soglia 80%), ruff ok.
- scan51: **29 mercati**, 5 ingressi validi, 5 scartati, 19 senza segnale, 0 non misurati, punteggio medio 62,7.
- block52: scartato / non promosso.
- audit: ok (13 file).
- site-build: 26 file, circa 7.316.000 byte.

## 5. Deploy e verifica live

- Deploy: https://site-jade-eight-50.vercel.app
- Verifiche live (`python -m nottra_quant.verifiche --base https://site-jade-eight-50.vercel.app`): 25/25 (ok=25/25 failed=0), salvate in `reports/site_checks.json`.
- curl: 25 URL (11 pagine italiane, 11 pagine inglesi, `/scanner51.csv`, `/scanner51.json`, `/risultati.json`) tutti 200.

## 6. Bug trovato e corretto

1. `tests/test_block9.py::test_multiasset_cmd_prints` chiamava la CLI vera, che riscriveva `reports/block9_multiasset.json` con i dati correnti (multi > btc) e rompeva il test del report. Ora il test usa uno stub via monkeypatch (stesso pattern di `tests/test_block47.py`). Il report block9 resta al valore committato.

## 7. Cosa resta

- Push GitHub: il token va messo solo nella riga di comando del push.
- Report block9: resta al valore committato (multi 395,9039 < btc 471,912); rigenerarlo con i dati correnti cambierebbe i numeri del Blocco 9.
- Variazione reale diversa da zero: i due giri reali salvati hanno gli stessi 29 mercati invariati.
