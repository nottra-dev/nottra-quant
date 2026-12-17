# Blocco 54 — Migliorie per la categoria: dati aperti, variazione tra giri, verifiche, inglese

Generato: 2026-12-17T13:10:00+00:00 (dopo CI, deploy e controllo live)

Tutto con prova accanto. Solo numeri misurati. Nessuna previsione e nessuna
promessa di rendimento (regola scritta in `docs/roadmap.md` e verificata da test).

## 1. JSON leggero pubblico per scanner e risultati

- `site/scanner51.json`: **29 mercati**, **16.895 byte** (era 16.900 nella build
  intermedia), 16 campi per riga (`asset, name, kind, price, currency, price_at,
  change_pct, signal, rule, rule_label, entry_status, blocked_rule_label, score,
  source, reason`), più `available, generated_at, data_mode, data_period,
  sources, summary, rule`. Nessun `null`: i valori mancanti diventano
  `non misurato`. Data e fonte in testa (`reports/block51.json`).
- `site/risultati.json`: **496 byte**, 17 campi reali del registro paper
  (`total, closed, wins, losses, ..., net_pnl`), `generated_at`, `source`
  (`paper/trades.sqlite ...`), `rule: dove un dato manca è scritto non misurato`.
  Nessun `null`.
- Link nelle pagine: `/index` («Scarica JSON compatto (scanner)» e «(risultati)»),
  `/risultati` («Scarica i risultati in JSON compatto»).
- Prove: `tests/test_block54.py::test_scanner_json_compact_and_no_nulls`,
  `test_scanner_json_with_real_report_is_light_and_complete`,
  `test_risultati_json_compact_and_missing_values`,
  `test_build_site_writes_json_and_links`. Live: curl 200, 0 occorrenze di
  `null` in entrambi i file.

## 2. Variazione tra giri (sito + dashboard)

- Modulo `nottra_quant/scanner_diff.py::build_diff`: confronta per mercato due
  report salvati e restituisce nuovi entrati, usciti, cambi di punteggio
  (su/giù), cambi di segnale o regola (direzione), cambi di esito motore,
  invariati. Nessun dato inventato.
- Salvataggio automatico del giro precedente in `scanner51.run_and_store51`:
  prima di sovrascrivere, il vecchio report completo (se ha righe e data
  diversa) viene scritto in `reports/block51_previous.json` e in
  `paper/scanner51/previous.json`.
- Giro reale in questo blocco: corrente `2026-12-17T13:00:21+00:00` (modo rete,
  `reports/block51.json`) contro precedente `2026-12-17T12:58:37+00:00`
  (`reports/block51_previous.json`): **29 invariati**, 0 nuovi, 0 usciti,
  0 cambi di punteggio, 0 cambi di segnale, 0 cambi esito motore. È il dato
  vero: in 2 minuti i mercati non sono cambiati. Il conteggio degli altri casi
  è coperto dai test con report sintetici (nuovo, uscito, punteggio ±5,5/-5,0,
  segnale e esito cambiati).
- Se il giro precedente non c'è: il sito e la dashboard scrivono
  «nessun giro precedente completo nel repo (reports/block51_previous.json
  assente)» e non mostrano differenze inventate.
- Prove: `test_build_diff_detects_real_changes`,
  `test_build_diff_without_previous_says_so_clearly`,
  `test_load_scanner_diff_from_files_and_page_without_previous`,
  `test_run_and_store_saves_previous_full_scan`,
  `test_latest_payload_includes_diff_and_dashboard_renders_it`.
  Dashboard verificata con Chromium (Playwright): 0 errori JS, 29 righe,
  riquadro `#scan51-diff` con «Giro corrente: 2026-12-17 13:00 UTC ... giro
  precedente: 2026-12-17 12:58 UTC ... Invariati 29».

## 3. Pagina Verifiche (`/verifiche`)

- `nottra_quant/site_generator.py::render_verifiche` legge
  `reports/last_ci.json` e `reports/site_checks.json`; nessun numero è scritto
  a mano. Se un file manca o è illeggibile la pagina scrive «NON MISURATO» con
  il comando da lanciare.
- `nottra_quant/verifiche.py`: `python -m nottra_quant.verifiche --base URL`
  fa richieste HTTP reali (stessi 21 URL controllati) e salva
  `reports/site_checks.json`. Controllo live: **21/21 risposte 200**, 0 diverse,
  file `reports/site_checks.json` con data, comando, stato, byte e tempo per riga.
- CI: `nottra_quant/cli.py::parse_pytest_output` legge dal log vero test passati,
  saltati, falliti e copertura e li salva in `reports/last_ci.json` (ora con
  `failed`, `coverage_pct`, `ruff_ok`). Ultimo file:
  `{"ok": true, "passed": 761, "skipped": 3, "failed": 0, "coverage_pct": 82.3,
  "ruff_ok": true, "checked_at": "2026-12-17T12:59:38.432897+00:00",
  "command": "nottra-quant ci"}`.
- Live `/verifiche`: mostra 761 passati, 3 saltati, 0 falliti, 82,30%,
  «21/21 risposte 200», fonte `reports/site_checks.json`.
- Prove: `test_parse_pytest_output_reads_real_numbers`,
  `test_run_site_checks_with_fake_fetcher`,
  `test_run_site_checks_real_http` (server HTTP locale: 200 e 404 veri),
  `test_verifiche_page_reads_real_ci_and_checks`,
  `test_verifiche_page_without_files_says_non_misurato`,
  `test_verifiche_page_real_repo_matches_last_ci_file`.

## 4. Pagine in inglese

- 7 pagine sotto `site/en/`: `index.html` (Scanner), `come-funziona.html`
  (How it works), `risultati.html` (Results), `trasparenza.html`
  (Transparency), `limiti.html` (Limits), `robustezza.html` (Robustness),
  `perche.html` (Why not 85%).
- Selettore lingua: le 7 pagine italiane hanno «English» nella barra di
  navigazione; le 7 inglesi hanno «Italiano». I link del menu puntano alle
  pagine inglesi corrispondenti o, per le pagine non tradotte (Grafico,
  Qualità, Confronto, Verifiche), alle pagine italiane marcate `(IT)`.
- Stessi numeri: ogni numero visibile nella pagina inglese esiste anche nella
  pagina italiana corrispondente, con lo stesso formato (`29,0`, `+1,25%`,
  `0,6226`). Test: `test_english_pages_exist_have_switch_and_same_numbers`.
  Dati mancanti in inglese: `not measured`. Motivi dello scanner tradotti da
  modello con numeri intatti (`test_en_reason_and_rule_keep_all_numbers`).
- Report mancante: `DATA NOT UPDATED` senza numeri (`test_english_index_without_report_shows_data_not_updated`).
- Tangibile in più: footer e legale in inglese, inclusa la frase «It does not
  predict the future».
- `site-build`: **22 file**, **5.150.472 byte** (11 pagine italiane + 7 inglesi
  + CSV + 2 JSON + web-data.json).

## 5. Previsioni e promesse di rendimento: fuori dal progetto

- In `docs/roadmap.md` c'è la regola fissa: nessuna proposta di previsione o
  promessa di rendimento è ammessa; se una proposta la chiede, viene scartata
  e scritta tra le scartate. Voci scartate: previsioni del futuro, rendimento
  promesso, segnali «AI» usati per decidere.
- Prove: `test_roadmap_excludes_forecasts_and_return_promises` e
  `test_english_pages_no_forecast_or_promises` (0 frasi proibite in tutte le
  18 pagine HTML). Le 4 proposte della Block 53 (JSON, variazione, verifiche,
  lingue) rispettano la regola e sono state realizzate.

## 6. Schermate vere e controlli visivi (Playwright Chromium)

- Cartella `docs/block54/`: **57 PNG** = (11 pagine italiane + 7 pagine
  inglesi + dashboard) × 390 / 768 / 1440 px.
- Su 57 viste: **0 overflow orizzontale di pagina, 0 elementi fuori viewport,
  0 errori JavaScript**.
- Dashboard: 29 righe scanner, riquadro variazione popolato, 0 errori JS.
- Ho guardato direttamente 3 schermate: `/verifiche` a 390 px (tabella CI
  leggibile con 761/82,30%), `/en/index` a 390 px (menu inglese + Italiano,
  download JSON visibili), dashboard a 1440 px.

## 7. CI completa finale

- Comando: `nottra-quant ci` (stesso ordine di GitHub CI).
- ruff: **All checks passed!**
- pytest: **761 passati, 3 saltati, 0 falliti** in 460,74 s.
- copertura: **82,30%** (soglia 80%; 17.185 righe, 3.042 non coperte).
- exit code 0. `reports/last_ci.json` aggiornato dal comando.

## 8. Bug trovati e corretti in questo blocco (con prova)

1. Inglese con decimali a punto (`0.5x`, `1.0`) contro virgola italiana
   (`0,5x`, `1,0`): numeri non identici tra lingue. Corretto in `site_en.py`
   (formato con virgola come l'italiano); prova:
   `test_english_pages_exist_have_switch_and_same_numbers` falliva con
   `['0.5', '0.8', '1.2', '2.0']`, ora verde.
2. Tabella feed in `/en/limiti` mostrava un codice `200` che la pagina italiana
   non mostrava: sostituita con la stessa tabella vera tradotta; prova: stesso
   test falliva con `['200']`, ora verde.
3. Testo legale inglese senza la frase esplicita «does not predict the future»:
   aggiunta in `EN_LEGAL`; prova: `test_english_pages_no_forecast_or_promises`
   falliva su `limiti.html` e `robustezza.html`, ora verde.
4. `tests/test_block37.py` leggeva solo file piatti in `site/`: la nuova
   cartella `site/en/` faceva fallire il test (`PermissionError` su directory).
   Corretto con `rglob` sui soli file; test verde.
5. Report audit qualità non allineato dopo 4 nuove righe: rigenerato
   `reports/audit-block46.md`; `test_block46.py::test_report_matches_the_generator`
   verde. Conteggio 108 -> **112** funzioni; aggiornato `test_block47.py`.
6. Ruff: 5 importi da sistemare in `site_en.py`/`verifiche.py` -> corretti,
   `ruff check .` pulito.

Nota operativa: durante la CI i test scrivono `site/` e alcuni report con dati
finti; dopo la CI ho rigenerato il report reale block52 e rieseguito una
scansione reale `scan51` (rete), poi `site-build` reale prima del deploy.

## 9. Deploy e verifica live

- Pubblicato su Vercel (due deploy: il secondo include la tabella `site_checks`
  nella pagina `/verifiche`): https://site-jade-eight-50.vercel.app.
- curl (con redirect): **200** su tutte le 21 URL:
  `/`, `/grafico`, `/risultati`, `/perche`, `/trasparenza`, `/come-funziona`,
  `/limiti`, `/qualita`, `/confronto`, `/robustezza`, `/verifiche`,
  `/en/`, `/en/risultati`, `/en/perche`, `/en/trasparenza`,
  `/en/come-funziona`, `/en/limiti`, `/en/robustezza`, `/scanner51.csv`
  (11.572 byte), `/scanner51.json` (16.895 byte, 0 `null`), `/risultati.json`
  (496 byte, 0 `null`).
- `/verifiche` live: 761, 82,30%, 21/21 risposte 200, fonte
  `reports/site_checks.json`.
- `/en/index.html` live: «Change vs the previous run», «Unchanged», «not
  measured», 29,0 mercati.

## 10. Cosa resta

- **Push GitHub**: impossibile senza un token GitHub nuovo; fatto solo il commit
  locale.
- **Variazione reale diversa da zero**: i due giri reali salvati (12:58 e 13:00)
  hanno gli stessi 29 mercati invariati. La funzione è provata con test su dati
  sintetici; la prima variazione vera apparirà al prossimo giro con mercati o
  segnali cambiati.
- **Traduzioni**: restano in italiano Grafico, Qualità, Confronto e Verifiche
  (collegate come `(IT)` dalle pagine inglesi).
- **Disco pieno e rete assente reali**: solo test con errore simulato; nessuna
  prova fisica.
- **Rendimento futuro e previsioni**: non misurabili, esclusi per regola.
