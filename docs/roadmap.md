# Roadmap — cosa è misurato, cosa manca, cosa viene dopo

Regola: ogni voce dice se è **fatta e misurata**, **proposta da misurare** o
**scartata**. Nessuna promessa di rendimento. I numeri vengono dai file in
`reports/` e dai test in `tests/`. Data ultimo aggiornamento: 2026-12-20.

Regola fissa del Blocco 54: **nessuna proposta di previsione o promessa di
rendimento** è ammessa in questo progetto. Se una proposta chiede di prevedere
il futuro o di promettere un rendimento, viene **scartata** e scritta tra le
voci scartate. I test misurati non sostengono previsioni né rendimenti
promessi (Blocchi 40, 41, 52: tutte SCARTARE o non promosse).

## Fatto e misurato (Blocco 58)

| Voce | Prova | Numero |
| --- | --- | --- |
| Trade reali (Kraken public Trades) | `nottra_quant/trades.py`, `reports/block58_trades.json`, `scripts/gen_trades.py`, test `tests/test_block58_trades.py` | 1005 trade XBTUSD, copertura ~15 minuti (limite della fonte pubblica Kraken); lato aggressore presente (b/s), nessuna stima |
| Footprint per candela | `nottra_quant/footprint.py`, test `tests/test_block58_footprint.py` | 8 test: volume buy/sell, delta, squilibri (>=3:1), stacked, assorbimento, divergenza, delta cumulativo e delta a chiusura; 15 candele 1m in 2.46 ms su 1005 trade |
| Volume profile e TPO | `nottra_quant/volume_profile.py`, test `tests/test_block58_volume_profile.py` | POC/VAH/VAL, HVN/LVN, value area 70%; TPO a lettere (30 min), initial balance, estensione, doppia distribuzione; parametri in un solo posto |
| Pagine IT/EN | `site/footprint.html`, `site/en/footprint.html`, `scripts/gen_footprint_pages.py`, `nottra_quant/footprint_page.py` | canvas footprint + volume profile + TPO, legenda, pannello "come si legge" con esempio dai dati; auto-refresh 60s, avviso stale; nessun overflow a 390/768/1440 px (screenshot `screenshots/`) |
| Dati pubblici | `site/footprint.json` | schema `footprint/v1`, 15 candele, POC/VAH/VAL, TPO; fonte e ora Europe/Rome dichiarate |
| Test | `tests/test_block58_trades.py`, `tests/test_block58_footprint.py`, `tests/test_block58_volume_profile.py` | 22 passed, 0 failed |
| CI | `ci` | 834 passed, 2 skipped, 0 failed, coverage 82.52% (gate 80%), ruff clean |
| Paper trading | tutto il blocco | nessuna promessa di rendimento; nessun numero inventato; valori non misurati scritti come "non misurato" |

## Fatto e misurato (Blocco 57)



| Voce | Prova | Numero |
| --- | --- | --- |
| Catalogo indicatori | `nottra_quant/indicator_catalog.py`, `docs/indicatori.md`, test `tests/test_block57_indicators.py` | 818 record: 815 indicatori misurabili (trend 558, momentum 207, volatilità 26, volume 10, statistiche 14), 3 orderflow "non misurato" (OrderFlowDelta, NetVolume, VolumeDelta) |
| Motore indicatori | `nottra_quant/indicators.py` | funzioni pure su `Series`, nessuna dipendenza nuova; funzioni pandas/numpy del Block 36 ripristinate; fix adx/dmi |
| Test indicatori | `tests/test_block57_indicators.py` | 7 passed: valori noti a mano per trend/momentum/volatilità/volume/statistiche + struttura su BTC 1h reale |
| Prestazioni | `scripts/measure_indicators.py`, `reports/block57_perf.json` | 500 candele BTC 1h: 815 indicatori in 405.759 ms, catalogo intero 410.259 ms, memoria di picco 97072 byte |
| Pagine IT/EN | `site/indicazioni.html`, `site/en/indicazioni.html`, `scripts/gen_indicator_pages.py` | 818 record ricercabili e filtrabili per categoria, testa con 815/3 veri, grafico canvas per 803 indicatori; nessun overflow a 390/768/1440 px (screenshot `docs/block57/`) |
| Dashboard locale | `nottra_quant/dashboard.py` | rotte `/indicazioni` e `/en/indicazioni` (200), link nel menu |
| Report | `reports/block57.md` | cosa fatto, numeri misurati, cosa resta "non misurato" |
| Deploy Vercel | https://site-jade-eight-50.vercel.app/indicazioni, /en/indicazioni | 200; testa con 815 indicatori misurabili / 3 non misurati; push GitHub non eseguito (token non valido) |

## Fatto e misurato (Blocco 56)

| Voce | Prova | Numero |
| --- | --- | --- |
| Stop/target per signal | `nottra_quant/signal_stop_target.py`, test `tests/test_block56.py` | ATR(14) k=1,5 or structure; TP1=1R, TP2=2R; missing -> "not misurato" |
| Signal table with filters | `nottra_quant/signal_table.py`, test `tests/test_block56.py` | filters simbolo/stato; missing -> "not misurato" |
| live.json with real Kraken candles | `nottra_quant/live_intraday.py`, `reports/live_intraday.json`, `scripts/gen_live_intraday.py`, test `tests/test_block56_live.py` | Kraken public; BTC/BNB/ETH/GOLD/SOL/XRP with 1m/5m/15m/1h (500 candles each); SILVER/GLD and stocks "not reachable" |
| Intraday chart (IT/EN) | `nottra_quant/intraday_chart.py`, `site/grafico_intraday.html`, `site/en/grafico_intraday.html`, test `tests/test_block56_chart.py` | canvas chart, zoom, mirino, entry/stop/TP1/TP2 lines when a signal is passed, stale-file warning; dashboard (porta 8795) serves /grafico_intraday via route in dashboard.py |
| Draw prep performance | `nottra_quant/intraday_chart.py::measure_draw` | 100 -> 0.033 ms; 300 -> 0.075 ms; 500 -> 0.097 ms; max 500 candles |
| Block 56 tests | `tests/test_block56.py`, `tests/test_block56_live.py`, `tests/test_block56_chart.py` | 29 passed, 0 failed |
| CI | `ci` | 804 passed, 2 skipped, 0 failed, coverage 82.39% (gate 80%) |
| Block 56 screenshots | `docs/block56/`, `site/grafico_intraday.html`, `site/en/grafico_intraday.html` | 3 PNG (390/768/1440); no horizontal overflow observed; y-axis labels right-aligned and date labels limited to ~5 positions |
| Deploy and live checks | https://site-jade-eight-50.vercel.app, `nottra_quant.verifici` | not measured (not executed in this block) |

## Fatto e misurato (Blocco 55)

| Voce | Prova | Numero |
| --- | --- | --- |
| Quattro pagine EN (Grafico, Qualità, Confronto, Verifiche) | `site/en/grafico.html`, `site/en/qualita.html`, `site/en/confronto.html`, `site/en/verifici.html`, test `test_block55.py` | 11 pagine EN totali (4 nuove); stesso formato numerico; `not measured` per dati mancanti |
| Testo dinamico del grafico EN (enText) | `nottra_quant/site_en.py::_chart_js_en`, test `test_block55.py`, `check_en_meta.mjs` | nessuna stringa italiana residua nei meta/legenda del grafico EN |
| Screenshot 12 PNG | `docs/block55/`, script `shots55.mjs` | grafico/qualità/confronto/verifici × 390/768/1440; 0 overflow, 0 errori JS |
| CI verde | `nottra-quant ci` | 770 passati, 3 saltati, 0 falliti, coverage 82,07% (soglia 80%) |
| scan51 | `reports/block51.json` | 29 mercati, 5 ingressi validi, 5 scartati, 19 senza segnale, 0 non misurati, punteggio medio 62,7 |
| block52 | `reports/block52.md` | scartato / non promosso |
| audit | `reports/data_integrity.json` | ok, 13 file, 0 buchi |
| site-build | comando `site-build` | 26 file, circa 7.316.000 byte |
| Deploy e verifiche live | https://site-jade-eight-50.vercel.app, `nottra_quant.verifiche` | 25/25; 25 URL curl 200 |

## Fatto e misurato (Blocco 54)

| Voce | Prova | Numero |
| --- | --- | --- |
| JSON compatto pubblico dello scanner | `site/scanner51.json`, `render_scanner_json`, test `test_block54.py` | 29 righe, 16.900 byte circa, nessun `null`, «non misurato» dove manca |
| JSON compatto pubblico dei risultati | `site/risultati.json`, `render_risultati_json`, test `test_block54.py` | 17 campi reali del registro paper, data, fonte, «non misurato» |
| Variazione rispetto al giro precedente | `nottra_quant/scanner_diff.py`, `reports/block51_previous.json`, test `test_block54.py` | salvataggio automatico del giro vecchio; confronto reale al giro dopo; senza giro precedente la pagina scrive «nessun giro precedente completo nel repo» |
| Pagina Verifiche | `/verifiche`, `render_verifiche`, `nottra_quant/verifiche.py`, test `test_block54.py` | legge `reports/last_ci.json` e `reports/site_checks.json`; nessun numero scritto a mano; file assente -> «non misurato» |
| Sette pagine in inglese | `nottra_quant/site_en.py`, `site/en/*.html`, test `test_block54.py` | 7 pagine: Scanner, How it works, Results, Transparency, Limits, Robustness, Why not 85%; stessi numeri delle italiane; selettore Italiano/English |
| Regola «niente previsioni né rendimento promesso» | `tests/test_block54.py::test_english_pages_no_forecast_or_promises`, `test_roadmap_excludes_forecasts_and_return_promises` | 0 promesse nelle pagine; proposta di previsioni scartata e scritta qui |

## Fatto e misurato (Blocco 53)

| Voce | Prova | Numero |
| --- | --- | --- |
| Review completa: CI, bug, mobile, dati e fonti | `reports/block53.md` | vedi `reports/last_ci.json` |
| CSV pubblico dello scanner (29 mercati) | `site/scanner51.csv`, test `test_block53.py` | 29 righe, colonne `generated_at`, `source`, `reason` |
| API Robustezza della dashboard veloce | `block52_measure.load_cached_report`, test `test_block53.py` | da 32,6 s (ricalcolo a ogni richiesta) a 0,011 s (lettura file salvato) |
| Fonte e data su tutte le pagine | piè di pagina `_site_source_footer`, test `test_all_pages_have_source_date_and_csv` | 11 pagine italiane + 7 inglesi |
| Telefono: zero overflow orizzontale | script Playwright su pagine + dashboard | prima: 1 pagina (`/risultati`) e tabella robustezza tagliata; dopo: 0 |
| Pulsanti ordinamento tabella toccabili | CSS `th button` | da 11×18 px a minimo 28×28 px |
| Porta dashboard unica | `AVVIA-DASHBOARD.cmd`, README, docs, esempi | 8795 (8787 su questo PC è usata da un'altra applicazione) |

## Proposte della Block 53 realizzate nella Block 54

Erano idee nella Block 53. Ora sono fatte e misurate, ognuna con test:

1. **JSON leggero (fatto, Blocco 54).** `site/scanner51.json` e
   `site/risultati.json`: dati compatti con data, ora, fonte e «non misurato»
   dove manca un dato. Misura: 29 righe, nessun `null`, test di schema.
2. **Variazione tra giri (fatto, Blocco 54).** Dashboard e sito mostrano nuovi
   mercati, usciti, cambi di punteggio, direzione ed esito motore rispetto al
   giro precedente salvato. Se il giro precedente non c'è, la pagina lo scrive.
   Misura: confronto tra due file reali consecutivi, test sul salvataggio.
3. **Pagina Verifiche (fatto, Blocco 54).** `/verifiche` legge i report veri
   (`reports/last_ci.json`, `reports/site_checks.json`) e mostra data, comando,
   esito numerico e curl delle pagine; file assente -> «non misurato».
4. **Più lingue (fatto, Blocco 54).** 7 pagine principali in inglese
   (`site/en/`), selettore Italiano/English, stessi numeri delle italiane.
   Test: ogni numero inglese esiste nella pagina italiana corrispondente.

## Scartate: previsioni, segnali «AI», rendimento promesso

Scartate per regola, non solo per ora:

- **Previsioni del futuro**: il software non prevede il futuro e non dà
  consigli di investimento. Una previsione non è misurabile e non rispetta la
  regola del progetto. Scartata.
- **Rendimento promesso**: i test misurati finora non mostrano strategie che
  battono buy&hold dopo i costi (Blocchi 40, 41, 52: tutte SCARTARE o non
  promosse). Promettere rendimento sarebbe un numero non misurato. Scartata.
- **Segnali «AI» usati per decidere**: le notizie restano solo contesto con
  data e fonte, mai un segnale di acquisto o vendita. Scartata.

## Cosa resta non misurato

- Ordini veri e saldi del conto (serve un collegamento in sola lettura).
- Rendimento futuro (non misurabile).
- Disco pieno reale: il messaggio è coperto da test con errore simulato
  (`OSError 28`), non da un disco fisicamente pieno.
- Rete assente durante un giro reale: coperta da test con errori simulati e
  dal comportamento "dato non aggiornato" quando il file manca.
- Traduzioni delle pagine non elencate (Grafico, Qualità, Confronto, Verifiche):
  restano in italiano con link marcate `(IT)` dalle pagine inglesi.

## Fatto e misurato (Blocco 60)

| Voce | Prova | Numero |
| --- | --- | --- |
| Motore backtest veloce | `nottra_quant/backtest_fast.py`, `tests/test_block60_backtest.py` | 125.18 ms per 10.000 candele; 10 test verdi |
| Confronto strategie pubblico | `site/backtest_results.json`, `site/confronto.html`, `site/en/confronto.html` | 9 righe (3 strategie x 3 livelli slippage), schema fisso, data e fonte dichiarate |
| Laboratorio strategie (dashboard) | `nottra_quant/dashboard.py` (`/api/backtest`, sezione "Laboratorio strategie") | backtest su BTC 1d cached, 3 strategie, 3 livelli slippage |
| Paper trading | tutto il blocco | nessuna promessa di rendimento; costi sempre mostrati |

## Fatto e misurato (Blocco 61)

| Voce | Prova | Numero |
| --- | --- | --- |
| Agente score | `nottra_quant/agent_score.py`, `tests/test_block61.py` | punteggio 0-100, direzione, motivo, numeri usati, confidenza bassa/media/alta; 4 test |
| Paper account 100.000$ | `nottra_quant/paper_account.py`, `tests/test_block61.py` | capitale virtuale 100.000$, multi-posizione, fee 0.1% + slippage, 5 test |
| Pagina pubblica paper | `site/paper.html`, `site/en/paper.html`, `site/paper_account.json` | schema paper_account/v1 |
| Confronto vendori | `site/comparison.json`, `site/confronto-vendori.html` | 7 righe con fonte/data, "non verificato" dove non verificabile |
| Bozze lancio | `docs/launch-drafts.md` | 3 post X + 1 Reddit, non pubblicati |

## Fatto e misurato (Blocco 65)

| Voce | Prova | Numero |
| --- | --- | --- |
| Favicon | `site/favicon.ico`, `site/favicon.svg`, `site/apple-touch-icon.png`, `tests/test_block65.py` | 7.405 / 389 / 17.541 byte; link su 22 pagine + dashboard; rotte nel server locale |
| Meta description IT/EN | `PAGE_DESCRIPTIONS`, `EN_DESCRIPTIONS`, `tests/test_block65.py` | 11 pagine IT + 11 EN + dashboard, testi IT diversi da EN; SEO sito 90 → 100 |
| Dashboard leggera | `nottra_quant/dashboard_v63.py` | script attivo 15.563 byte vs circa 162 KB; legacy caricato solo all'apertura sezione; 8 sezioni e video 3D invariati |
| Lighthouse dashboard | 127.0.0.1, Edge headless | mobile perf 64 → 92-96, TBT 1.580 → 60-270 ms, richieste 422 → 11 (API 417 → 5), SEO 82 → 100, bp 96 → 100; desktop 99 |
| Verifiche layout/axe | CDP, 23 pagine × 390/768/1440 + zoom 200% | 0 overflow, 0 testi tagliati, axe 0 (390/1440), 0 errori console |
| Test | `tests/test_block65.py` + test aree toccate | 6 test nuovi; 71 passed |

## Fatto e misurato (Blocco 64)

| Voce | Prova | Numero |
| --- | --- | --- |
| Animazioni allo scroll | `nottra_quant/design_css.py`, `tests/test_block64.py` | 22 pagine sito + dashboard; solo `opacity` + `transform`; `IntersectionObserver`; 0 librerie esterne; 6 test nuovi |
| Reduced motion | Edge headless, `prefers-reduced-motion: reduce` | 0 elementi `data-b64`, nessuna classe `b64-reveal`, opacity 1, transition 0s |
| FPS allo scroll (rAF) | Edge headless, 4 s di scroll | sito 60,35 / 60,48 fps (0 frame >33 ms, 0 long task); dashboard 60,28 / 59,98 fps (0 long task) |
| Schermi e zoom 200% | `docs/block64/`, verifica CDP | 23 pagine a 390/768/1440 e zoom 200%: 0 overflow pagina, 0 testi tagliati |
| axe-core 4.14.1 | 23 pagine × 390/1440 | 0 violazioni |
| Lighthouse | 23 pagine × mobile/desktop | vedi `reports/block64.md` |

## Fatto e misurato (Blocco 63)

| Voce | Prova | Numero |
| --- | --- | --- |
| Dashboard in 8 sezioni | `nottra_quant/dashboard_v63.py`, `tests/test_block63.py` | ordine fisso, sezioni chiuse tranne Oggi; 8 test |
| Operazioni paper | `paper_ops()` + `/api/paper-ops` | Guadagni 0.36, Perdite -7.89, Totale -7.53, 43 operazioni |
| Verifica schermi | `docs/block63/` | 390/768/1440 + zoom 200%: nessun overflow, 0 target <44px |
| Token | `POST /api/action` | con token `code: 0`; senza token `unauthorized` |

## Fatto e misurato (Blocco 62)

| Voce | Prova | Numero |
| --- | --- | --- |
| Scena 3D moneta ₿ | `scripts/blender/animazione.py`, Blender 5.2.3 LTS | oro PBR, 3 luci, DOF f/4, motion blur, AgX, loop 48 frame a 12 fps, 12 campioni |
| Render PC 1920x1080 | log render | ≈ 3150 s (52 min 30 s), ≈ 65 s/frame |
| Render telefono 720x1280 | log render | 2753,8 s (45 min 54 s), 57,37 s/frame |
| Video e poster | `site/assets/3d/`, ffprobe | WebM/MP4 0,62-0,96 MB (limiti 1 MB / 1,5 MB); `poster.webp` 51,4 KB (limite 200 KB) |
| Integrazione dashboard | `nottra_quant/dashboard_v63.py`, `/assets/` HTTP/1.1 | lazy, pausa fuori vista, `prefers-reduced-motion` solo poster, fallback poster |
| Verifica schermi | `docs/block62/` | 390/768/1440 + zoom 200%: nessun overflow, video in riproduzione, 0 frame scartati, rAF 60,11 fps |
