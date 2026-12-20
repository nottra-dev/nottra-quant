# Block 57 - Libreria indicatori (815 indicatori misurabili)

Regole: open source MIT, nessuna promessa di rendimento, nessun numero
inventato. Tutto quello che non e' stato misurato e' scritto come
"non misurato".

## Cosa e' stato fatto

- `nottra_quant/indicators.py`: motore a funzioni pure su `Series`
  (nessuna dipendenza nuova). Le funzioni pandas/numpy del Block 36
  (`sma_series`, `atr_series`, `rsi_series`, `adx_series`, `bbands_series`,
  `_wilder_smooth`, ...) sono state ripristinate e restano al loro posto;
  corretto un bug in `adx`/`dmi` (argomento doppio a `_adx_dmi`).
- `nottra_quant/indicator_catalog.py`: catalogo di 818 record.
  - 815 indicatori misurabili, contati davvero:
    - trend: 558
    - momentum: 207
    - volatilita: 26
    - volume: 10
    - statistiche: 14
  - 3 record che richiedono dati orderflow, elencati ma esclusi dal conteggio
    e marcati "non misurato": `OrderFlowDelta`, `NetVolume`, `VolumeDelta`.
- `tests/test_block57_indicators.py`: 7 test con valori noti calcolati a mano
  (SMA, RSI, ATR, OBV, mean, median, std) piu' un test di struttura su tutti
  gli indicatori con dati reali (BTC 1h): lunghezza corretta, nessun NaN.
- `scripts/measure_indicators.py`: misura le prestazioni e scrive
  `reports/block57_perf.json`.
- `scripts/gen_indicator_docs.py`: genera `docs/indicatori.md` (815 voci).
- `scripts/gen_indicator_pages.py`: genera `site/indicazioni.html` e
  `site/en/indicazioni.html`.
- `nottra_quant/dashboard.py`: rotte `/indicazioni` e `/en/indicazioni`
  (solo locale, come il resto della dashboard) e link nel menu.

## Numeri misurati

Prestazioni (`reports/block57_perf.json`), misurate su 500 candele reali
BTC 1h da `reports/live_intraday.json` (il file non ha il volume: il volume
derivato e' `|close[i] - close[i-1]|`, con `v[0] = 0`):

| Voce | Valore |
| --- | --- |
| Candele | 500 |
| Indicatori calcolati | 815 |
| Tempo totale dei 815 indicatori | 405.759 ms |
| Tempo intero catalogo (818 record) | 410.259 ms |
| Memoria di picco (tracemalloc) | 97072 byte |

Gli 803 indicatori che restituiscono una serie hanno anche il grafico
nella pagina; i 12 statistici (`RV`, `mean`, `median`, `std`, `var`,
`sum_`, `min_`, `max_`, `range_`, `count`, `skew`, `kurtosis`) restituiscono
un numero singolo e sono elencati senza grafico.

Pagine IT/EN (verificate con browser Playwright a 390, 768 e 1440 px):

| Controllo | Valore |
| --- | --- |
| Record elencati | 818 |
| Testa pagina | "815 indicatori misurabili - 3 record non misurati (richiedono dati orderflow) - Ultimo aggiornamento: 2026-12-20" |
| Filtro Tutti / Trend / Momentum / Volatilita / Volume / Statistiche / Orderflow | 818 / 558 / 207 / 26 / 10 / 14 / 3 |
| Ricerca "ATR" | 91 risultati |
| Grafico SMA(20) | "SMA(20) - 500 valori" |
| Overflow orizzontale a 390/768/1440 px | nessuno (scrollWidth - innerWidth = -15) |
| Errori console | 1 solo: favicon.ico 404 (server locale di prova) |

Screenshot: `docs/block57/indicazioni_390.png`,
`indicazioni_768.png`, `indicazioni_1440.png`, `indicazioni_en_390.png`.

Dashboard locale: GET `/indicazioni` -> 200 (7584650 byte),
GET `/en/indicazioni` -> 200 (7584635 byte), GET `/` -> 200.

CI completa (`ci`): ruff ok; pytest 812 passed, 2 skipped, 0 failed; coverage 82.56% (gate 80%).

Nota: il test `tests/test_block48.py::test_cli_risk_resume_clears_antiloss_stops`
usava una data fissa (15/12/2026 + 5 giorni) ed e' scaduto il 20/12/2026;
corretto usando l'ora corrente, cosi' il test non dipende piu' dal calendario.

## Cosa resta non misurato

- I 3 indicatori orderflow (`OrderFlowDelta`, `NetVolume`, `VolumeDelta`):
  richiedono dati orderflow che il progetto non ha.
- Il volume reale scambiato: `reports/live_intraday.json` non lo contiene,
  quindi il volume usato nelle prove e' derivato dalla variazione di chiusura.
- Prestazioni su altri simboli, time frame o numero di candele: misurate
  solo su BTC 1h con 500 candele.
- Push su GitHub: non eseguito, il token in riga di comando non e' valido
  ("Invalid username or token").
- Deploy Vercel: eseguito in produzione (deployment
  site-nc5emfvxy-axsenxzcs-projects.vercel.app). curl dopo il deploy:
  /indicazioni -> 200, /en/indicazioni -> 200, /indicazioni.html -> 200
  (redirect 308 da cleanUrls). Nelle pagine live si legge "815 indicatori
  misurabili | 3 record non misurati" (IT) e "815 measurable indicators |
  3 records not measured" (EN).
