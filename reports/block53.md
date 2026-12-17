# Blocco 53 — Review completa finale

Generato: 2026-12-17T12:20:00+00:00 (dopo l'ultimo `ci` e prima del deploy)

Tutto con prova accanto. Solo numeri misurati. Nessuna promessa di rendimento.

## 1. CI completa (unico comando `nottra-quant ci`, ordine uguale a GitHub CI)

- ruff: **All checks passed!** (0 errori)
- pytest: **740 passati, 3 saltati, 0 falliti** (437,85 s)
- copertura: **82,04%** (soglia 80% raggiunta; 16.573 righe, 2.977 non coperte)
- `reports/last_ci.json`: `{"ok": true, "passed": 740, "skipped": 3, "checked_at": "2026-12-17T12:18:37.796095+00:00", "command": "nottra-quant ci"}`
- Nota: i primi due giri sono stati rossi per due motivi trovati e corretti in questo blocco (report audit da rigenerare dopo lo spostamento di righe in `cli.py`; una asserzione del nuovo test sul numero di porta). Il terzo giro è verde.

## 2. Bug trovati e corretti (con prova)

| # | Bug | Correzione | Prova |
|---|---|---|---|
| 1 | `reports/block52.md`: motivo con `None`, `non misurato%`, data fissa `16/12/2026`, titolo `Parte L` | helper `_pct_opt`/`_date_it`; motivi leggibili; titolo `Strategie candidate (Block 52)` | `tests/test_block53.py::test_block52_markdown_has_no_placeholders_and_uses_generated_date`; report rigenerato 2026-12-17 |
| 2 | `/robustezza`: `non misurato%` nelle tabelle pieghe/scenari/candidati | helper `_opt_pct`; celle `None` -> `non misurato` | `test_saved_report_and_robustezza_page_have_no_none_or_double_percent`; `test_robustezza_page_renders_null_fields_as_non_misurato` |
| 3 | Dashboard: `/api/robustness` ricalcolava tutto (32,6 s a richiesta) | `block52_measure.load_cached_report` legge `reports/block52.json`; ricalcolo solo se manca o è rotto | misura curl: prima 32,645 s, dopo 0,010950 s; `test_dashboard_robustness_uses_cached_report`, `test_dashboard_api_robustness_is_fast_and_has_source` |
| 4 | `site-build` con disco pieno: traceback non leggibile | messaggio `site-build: FAIL disco pieno o cartella non scrivibile (...)` + exit 1; `FileNotFoundError` resta il messaggio `FILE NON TROVATO` | `test_site_build_on_disk_full_exits_with_plain_message`; `test_network_and_local_commands_fail_cleanly` |
| 5 | Porta dashboard incoerente: launcher e docs dicevano 8787, codice 8795; su questo PC 8787 è occupata da un'altra applicazione (Segretaria Digitale) | launcher, README, README.it, docs/index, esempi e quality_audit allineati a 8795 | `test_docs_and_launchers_use_the_same_dashboard_port`; `doctor`: porta occupata mostra processo e PID veri |
| 6 | `/limiti` diceva «Non usa prezzi in tempo reale» contro lo scanner che mostra l'ultima quotazione con ora | frase corretta: non tick per tick, ultima quotazione con data e ora; segnali su candele chiuse | `test_limiti_has_no_contradiction_about_live_prices` |
| 7 | `reports/block19-register.md`: `Sharpe None`, `DD None%` | `render_register` scrive `non misurato` | `test_block19_register_has_no_none_placeholders` |
| 8 | Pagine sito: `n/d` per valori mancanti | tutto `non misurato` in `site_generator.py` | `test_site_pages_do_not_use_n_d_for_missing_values` |
| 9 | `/confronto` e `/perche` senza fonte né data | piè di pagina comune `_site_source_footer` su tutte le pagine + fonte specifica | `test_all_pages_have_source_date_and_csv` (10 pagine su 10) |
| 10 | Telefono: `/risultati` scroll orizzontale pagina (scrollWidth 532 su 390); tabella candidati `/robustezza` tagliata (overflow-x hidden a <=640 vinceva su table-wide); pulsanti ordinamento 11×18 px | `main code{overflow-wrap:anywhere}`; `.table-wrap.table-wide{overflow-x:auto}` a <=640; `th button{min-height:28px;min-width:28px}` | `test_mobile_css_keeps_wide_table_scrollable_and_wraps_code`; Playwright: prima 1 pagina con overflow + 8 elementi fuori; dopo 0 su 33 viste |
| 11 | Audit qualità non includeva le nuove funzioni | 3 righe aggiunte (CSV scanner, fonte e data, API robustezza veloce) | audit: 108 funzioni, 17 con tutti 5, media 18,59/20; voci sotto 4: 0 |

## 3. Controllo visivo (schermate vere)

Cartella `docs/block53/`: **33 PNG** = 10 pagine pubbliche × 390/768/1440 px + dashboard locale × 390/768/1440 px.
Misura Playwright (Chromium headless) su ogni vista:
- overflow orizzontale della pagina: **0** su 33 viste (prima: `/risultati` a 390 px, scrollWidth 532 su 390)
- elementi fuori viewport non dentro un contenitore scorrevole: **0** su 33 viste (prima: 8 su `/robustezza` a 390 px)
- errori JavaScript di pagina: **0** su 33 viste
- contrasto testo/sfondo: nessuna voce sotto 3,0 rilevata su 390/1440 px
- bersagli piccoli: restano solo link di testo e caselle dentro etichette grandi (≥32 px); i pulsanti di ordinamento sono passati da 11×18 a ≥28×28 px

## 4. Dati, fonte e «non misurato»

- Tutte le 10 pagine pubbliche hanno il riquadro `Fonte e data`: data da `reports/block51.json`, fonti Coinbase Exchange 1g e Yahoo Finance 1g, e la regola «dove un dato manca è scritto non misurato».
- `/robustezza`: fonte Coinbase Exchange candele 1h reali + fee Coinbase Advanced, data di generazione; celle mancanti `non misurato` senza `%`.
- Report: `block52.md` con data reale e fonte; `block19-register.md` senza `None`; `audit-block46.md` allineato al generatore.
- Nessun numero inventato: se il file dati manca, le pagine dicono «DATO NON AGGIORNATO» o «non misurato».

## 5. Migliorie per la categoria

Fatte e misurate in questo blocco:
- **CSV pubblico dello scanner** (`site/scanner51.csv`): 29 mercati, colonne `generated_at, asset, ..., rule, score, source, reason`; 11.577 byte; 30 righe (intestazione + 29); link in home. Rende i numeri verificabili senza account.
- **API Robustezza veloce**: da 32,645 s a 0,010950 s (circa 3.000 volte più rapida) leggendo il report salvato.
- **Fonte e data su ogni pagina** + **zero overflow su telefono** + **pulsanti toccabili**.
- **Roadmap** in `docs/roadmap.md`: proposte misurate (JSON leggero, variazione tra giri, pagina verifiche, lingue) e scartate (previsioni/rendimento promesso, perché i test misurati non li sostengono).

## 6. Deploy e verifica live

- `site-build`: 12 file, 4.989.256 byte, dati reali (web-data 4.620.509 byte; scansione 2026-12-17 12:17 UTC, 29 mercati).
- Pubblicato su Vercel: https://site-jade-eight-50.vercel.app (deployment `site-m20x1f79q-axsenxzcs-projects.vercel.app`).
- curl (seguendo i redirect): **200** su `/`, `/robustezza`, `/confronto`, `/grafico`, `/risultati`, `/trasparenza`, `/limiti`, `/come-funziona`, `/perche`, `/qualita` e su `/scanner51.csv` (11.577 byte, 30 righe).
- Home live: «29 mercati», scansione di oggi 2026-12-17 12:17 UTC, link CSV presente.
- `/robustezza` live: `Strategie candidate (Block 52)`, `SCARTARE`, fonte Coinbase, zero `non misurato%`.
- `/confronto` e `/perche` live: riquadro `Fonte e data` presente.

## 7. Cosa resta

- **Push GitHub**: fatto il commit locale; il push resta impossibile senza un token GitHub nuovo (`Authentication failed` su `git push`).
- **Porta 8787**: su questo PC è occupata da un'altra applicazione (Segretaria Digitale, non toccata). nottra-quant usa 8795 ovunque.
- **Idee della roadmap** non ancora realizzate: JSON leggero, variazione tra giri, pagina verifiche, traduzioni. Sono proposte, non promesse.
- **Disco pieno e rete assente reali**: coperti da test con errore simulato (`OSError 28`, rete giù) e dal comportamento «dato non aggiornato»; non c'è stata una prova su un disco fisicamente pieno o con cavo staccato.
