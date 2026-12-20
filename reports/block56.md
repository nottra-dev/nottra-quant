# Blocco 56 — Stop/target per segnale, tabella segnali, live.json con candele reali, grafico intraday

Generato dopo la CI (vedere `reports/last_ci.json`).

Tutto con prova accanto. Solo numeri misurati. Nessuna previsione e nessuna
promessa di rendimento (regola fissa del Blocco 54).

## 1. Stop/target per segnale

- `nottra_quant/signal_stop_target.py`: stop da ATR(14) con k=1,5 oppure da
  struttura (finestra 20), TP1=1R e TP2=2R sul prezzo di ingresso, arrotondamento
  al tick, campi `missing_reason` e `validity_hours` per i casi mancanti.
- Test: `tests/test_block56.py` (11 test, stop/target lunghi e corti, regole
  ATR e struttura, frame troppo corto, ATR nullo, segnale invalido, frame
  vuoto, arrotondamento al tick, `load_config`).

## 2. Tabella segnali

- `nottra_quant/signal_table.py`: tabella con filtri simbolo e stato
  (aperto/chiuso/scaduto), valori mancanti scritti come "non misurato".
- Test: 2 test aggiunti a `tests/test_block56.py`.

## 3. live.json con candele reali da Kraken

- `nottra_quant/live_intraday.py` + `scripts/gen_live_intraday.py`:
  fetch OHLC pubblico da Kraken (nessuna chiave), time frame 1m/5m/15m/1h,
  payload in `reports/live_intraday.json` con fonte, stato per simbolo e
  timeframe e `generated_at` in Europe/Rome.
- Dati reali: BTC, BNB, ETH, GOLD, SOL, XRP hanno candele per i 4 time frame
  (500 candele ciascuno, max `MAX_POINTS=500`). SILVER, GLD e le azioni e
  indici (AAPL, DAX, SPX, ...) sono "non raggiungibile": Kraken non ha quella
  coppia.
- Test: `tests/test_block56_live.py` (6 test, fetch finto).

## 4. Grafico intraday (sito IT/EN)

- `nottra_quant/intraday_chart.py` genera pagine standalone con canvas (nessuna
  libreria): intestazione (simbolo, timeframe, fonte, stato, ora ultima
  aggiornamento), avviso se il file dati è vecchio, zoom (−/+/Reset) e mirino
  (data/ora e O/H/L/C sotto il cursore), linee orizzontali per ingresso, stop,
  TP1, TP2 quando un segnale viene passato.
- Pagine: `site/grafico_intraday.html` (IT) e `site/en/grafico_intraday.html`
  (EN), generati da `scripts/gen_chart_pages.py`, simbolo BTC, timeframe 1h.
- Test: `tests/test_block56_chart.py` (10 test: simbolo sconosciuto, tempo
  frame mancante, candele vuote, troppo di candele, avviso file vecchio,
  linee segnale, messaggio senza segnale, `measure_draw`).
- Screenshot: `docs/block56/grafico_intraday_390.png`,
  `docs/block56/grafico_intraday_768.png`,
  `docs/block56/grafico_intraday_1440.png` (chrome-headless-shell reale).
- Correzione etichette a 390 px: le etichette dell'asse y sono ora disposte a sinistra del grafico (right-aligned) e le date sono limitate a circa 5 posizioni; lo screenshot a 390 px è stato rifatto.
- Verifica screenshot: larghezze 390/768/1440 rispettate, nessun overflow orizzontale osservato.

## 5. Prestazioni di preparazione dei dati

- `nottra_quant/intraday_chart.py::measure_draw`: preparazione di n candele
  per il disegno.
- 100 candele: 0,033 ms; 300 candele: 0,075 ms; 500 candele: 0,097 ms.
- Max candele per timeframe: 500 (`MAX_POINTS`).

## 6. Test e CI

- Test blocchi 56: 29 passati (13 in `tests/test_block56.py`, 6 in
  `tests/test_block56_live.py`, 10 in `tests/test_block56_chart.py`), 0 falliti.
- CI completa: 804 passati, 2 saltati, 0 falliti, coverage 82,39% (soglia 80%),
  ruff ok.

## 7. Casi bruti gestiti

- Simbolo sconosciuto, timeframe mancante, simbolo/timeframe non raggiungibile,
  frame senza candele, frame con più di 500 candele, payload vecchio (avviso
  nel grafico), segnale assente (messaggio "non selezionato"/"No signal
  selected").
- Nessun dato inventato: i simboli senza coppia Kraken su Kraken restano
  "non raggiungibile".

## 8. Cosa resta

- Dashboard (porta 8795): la dashboard ora serve la pagina su `/grafico_intraday` (route in `nottra_quant/dashboard.py`) e ha la voce di menu "Grafico intraday (Block 56)".
- Deploy Vercel e curl di verifica IT, EN e live.json.
- Push GitHub (token non valido).
