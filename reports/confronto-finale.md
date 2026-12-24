# Confronto finale — nottra-quant contro LuxAlgo/Vela e gli scanner di Yamin

Data: 2026-12-24. Blocco finale, nessun blocco nuovo.

Questo report confronta nottra-quant, funzione per funzione, con LuxAlgo/Vela e con gli
scanner di Yamin. Ogni cella contiene un numero misurato da noi oppure la scritta
"non misurato" / "non verificato". **Nessuna promessa di rendimento.** I numeri del
passato descrivono il passato misurato e non dicono cosa succederà.

Dati riproducibili: `scripts/confronto_finale_paper.py` → `reports/confronto-finale.json`
(generato il 2026-12-24 alle 12:35:54). Solo paper trading e dati reali in cache.

## 1. Metodo e fonti

| Chi | Fonte | Stato del dato |
| --- | --- | --- |
| nottra-quant | Misure locali di questo progetto: report Blocchi 40, 43, 52, 57, 58, 60, 61, 65; `paper/trades.sqlite`; `user_data/scanner51/*.csv` (29 mercati); `user_data/data/coinbase/*.feather`; `reports/confronto-finale.json` | Misurato su questo PC il 2026-12-24 |
| LuxAlgo / Vela | Pagine pubbliche lette il 2026-12-24: luxalgo.com/llms.txt, docs.luxalgo.com (FAQ, what-is-luxalgo, indicators, data), luxalgo.com/features/charts, /features/backtesting, /features/screeners, /library/indicator/luxalgo-signals-overlays, /library/indicator/smart-money-concepts-smc, vela.dev/pro, tradingview-alternatives.com/luxalgo-vela-review | Dichiarato dal venditore, **non verificato da noi** |
| Yamin | Nessuna fonte pubblica univoca trovata con più ricerche web (solo il profilo X @TraderYamin, senza prodotto scanner descritto) | **Non verificato / non misurato** |
| IGC (Infinity Gains Creators, SensAI) | igc.online/about, igc.online/pricing, igc.online/sensaiverse e il link MyFxBook indicato dal venditore, letti il 2026-12-24 | Dichiarato dal venditore, **non verificato da noi** |
| TradingView Supercharts | tradingview.com/chart/ e tradingview.com/support/solutions/43000746464-getting-started-with-supercharts, letti il 2026-12-24 | Dichiarato dal venditore, **non verificato da noi** |

## 2. Confronto funzione per funzione

Legenda esito: "vinciamo" / "perdiamo" / "pari" / "non misurato" si riferisce al numero
misurabile della colonna "Numero".

| # | Funzione | nottra-quant | LuxAlgo / Vela | Yamin | Numero misurabile | Esito |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Prezzo e licenza | Gratis, codice locale, licenza in `NOTICE` | Piani Free/Essential/Premium/Ultimate/Ultra; da 24,99 $/mese annuale (recensione terza, dichiarato) | Non verificato | Costo 0 contro da 24,99 $/mese (non verificato da noi) | Vinciamo sul costo; il prezzo Vela non è misurato da noi |
| 2 | Indicatori | 818 record, 815 misurabili (trend 558, momentum 207, volatilità 26, volume 10, statistiche 14) + 3 orderflow non misurati; 405,759 ms per 815 indicatori su 500 candele; memoria 97.072 byte; 803 con grafico | "800+ indicatori" (dichiarato, non verificato) | Non verificato | 815 misurabili; 405,759 ms misurati | Pari sul numero dichiarato; velocità non confrontabile (Vela non misurato) |
| 3 | SMC (order block, BOS/CHoCH, FVG, liquidity sweep) | **Assenti** in `nottra_quant` (ricerca nel codice: 0 risultati) | Indicatore Smart Money Concepts pubblicato in libreria | Non verificato | 0 funzioni SMC in nottra | **Perdiamo** (funzione mancante) |
| 4 | Grafici | Grafico a candele su canvas nel sito (`site/grafico_intraday.html`, IT/EN), zoom e mirino; non collegato alla dashboard | 16 grafici per scheda, 66 strumenti di disegno (dichiarato) | Non verificato | 1 grafico per pagina contro 16 per scheda dichiarati | **Perdiamo** |
| 5 | Timeframe | Intraday 1m/5m/15m/1h da Kraken (`reports/live_intraday.json`, 29 simboli, alcuni non raggiungibili); backtest 1h/4h/1d | "Non misurato" (dichiara multi-timeframe) | Non verificato | Risultati interni 1h sotto: 0 su 15 combinazioni in positivo | Confronto non misurato; su 1h perdiamo contro i costi |
| 6 | Orderflow, footprint, volume profile | 1005 trade reali Kraken (~15 minuti), 15 candele 1m in 2,46 ms; POC/VAH/VAL value area 70%, HVN/LVN, TPO 30 minuti | Orderflow incluso in ogni piano, lookback 1/30/90 giorni (Free/Essential/Premium) | Non verificato | Copertura ~15 minuti contro 1/30/90 giorni dichiarati | Pari sulla funzione; **perdiamo** sulla copertura storica; vinciamo su tempo misurato (2,46 ms) e nessuna stima |
| 7 | Scanner | 29 mercati, 3 regole (R1/R2/R3), punteggio a 5 componenti (25/20/20/20/15); 107 giri dal 2026-12-15 al 2026-12-24, 101 con almeno 1 ingresso valido (max 6); ultimo giro 0 ingressi su 29 | Screener "100.000+ ticker"; avvisi 5/50/100/200/500 per piano; mercati 10/100/250/500/1000 (dichiarati) | Non verificato | 29 mercati contro 100.000+ dichiarati; ultimo giro 0 segnali, punteggio medio 53,3 | **Perdiamo** sulla copertura; vinciamo su motore e storico esiti misurabili |
| 8 | Storico esiti dei segnali | R1 a 30/60/100 minuti: target colpito 66,67% / 71,67% / 80,0%, guadagno medio -0,0122 / -0,4388 / +0,4352; R2: 60% / 45% / 54%, -2,5907 / -5,4836 / -4,0458; R3: 86,67% / 76,67% / 69%, +0,4145 / -0,9222 / -1,9184 | Non verificato | Non verificato | 9 misure pubblicate su 9 | Vinciamo su trasparenza; i guadagni medi R2 sono negativi |
| 9 | Avvisi e notifiche | Avviso ntfy sul telefono dai guardiani, una volta al giorno per guasto; registro `reports/notifications.jsonl` (2792 righe) | Avvisi personalizzati 5/50/100/200/500 per piano (dichiarato) | Non verificato | Solo ntfy contro fino a 500 avvisi dichiarati | **Perdiamo** su numero di avvisi; consegna ntfy non misurata oggi |
| 10 | Backtest | 125,18 ms per 10.000 candele; nessun look-ahead (test); fee e slippage a 3 livelli; 9 righe pubbliche | Backtest con 66 criteri in 6 gruppi e controllo prop firm (dichiarato) | Non verificato | 125,18 ms misurati; 9 righe pubbliche contro 66 criteri dichiarati | Vinciamo su velocità misurata; **perdiamo** su criteri e prop firm |
| 11 | Walk-forward | 8 mercati × 5 pieghe (Blocco 40); esiti out-of-sample: **SCARTARE / non promosso** (Blocco 52: fuori campione +0,7961% su 91 operazioni, DD 9,8965%, probabilità di risultato negativo 43,30%) | Non misurato | Non verificato | Funzione presente, vantaggio 0 | Funzione presente; nessun vantaggio dimostrato |
| 12 | Paper trading | 100.000 $, 5 posizioni, rischio 0,5%, fee 0,1%; 9 configurazioni testate; registro reale 44 operazioni chiuse | Paper 100.000 $ su ogni piano (dichiarato) | Non verificato | Paper reale: 44 operazioni, -7,16 $, win rate 11,36% | Pari sulla funzione; i nostri numeri sono negativi |
| 13 | Agente AI | Punteggio 0-100 con motivo, numeri usati e confidenza; al massimo 1 proposta; approvazione umana | "Quant coding agent" (dichiarato) | Non verificato | Non confrontabile | Non misurato |
| 14 | Dati | Candele pubbliche Coinbase/Kraken/Yahoo in cache; 29 mercati giornalieri; nessuna chiave | Dati e feed dichiarati dal venditore | Non verificato | 29 mercati locali | Non misurato il confronto |
| 15 | Risk / anti-loss | 9 protezioni: daily_loss, drawdown, data, single_asset, total_exposure, leverage, kill_switch, breaker_reduce, breaker_stop (`configs/antiloss.json`) | Non verificato | Non verificato | 9 protezioni verificate da test | Funzione presente; confronto non misurato |
| 16 | Broker e ordini veri | **Non collaudato**: nessun conto finanziato; il modo live richiede conferma scritta, chiavi locali e dry-run | Vela Pro dichiara collegamento broker | Non verificato | 0 ordini reali inviati da nottra | **Perdiamo** sulla funzione; nessun rischio di soldi veri |
| 17 | Dashboard, sito, accessibilità | Lighthouse mobile 92-96 (performance), SEO 100, best practices 100, accessibilità 100, 11 richieste (5 API), TBT 60-270 ms; axe 0 su 23 pagine; 0 overflow su 23 pagine × 390/768/1440 + zoom 200%; FPS 30,33-30,39 in ambiente a 30 Hz | Non misurato | Non verificato | 23 pagine, 0 errori axe, 0 overflow | Vinciamo su misure pubblicate; confronto non misurabile |
| 18 | Pine / API / MCP | Python locale; nessuna API Pine, nessun server MCP | Pine v5/v6 via PineTS; MCP `mcp.luxalgo.com` (dichiarati) | Non verificato | 0 integrazioni Pine/MCP in nottra | **Perdiamo** |
| 19 | Exchange multipli | 3 exchange su 3 serviti, 6 letture, scarto -0,013% .. +0,090%, tempi 601-1020 ms (Blocco 43) | Non misurato | Non verificato | 6 letture concordi entro 0,090% | Vinciamo su verifica pubblicata; confronto non misurato |
| 20 | Test e qualità | CI: 834 passati, 2 saltati, coverage 82,52%; test Blocchi 57/58/60/61/65 = 7/22/10/9/6 | Non misurato | Non verificato | 834 test passati | Non confrontabile |
| 21 | Lingua e trasparenza | Sito IT/EN (22 pagine) con fonte e data su ogni pagina, avviso "dato vecchio" oltre 24 ore; lingua della UI: italiano e inglese | Non misurato | Non verificato | 22 pagine bilingui | Vinciamo su trasparenza; confronto non misurato |

### Dove vinciamo (numeri misurati)

- **Costo**: 0 $ contro un piano Vela dichiarato da 24,99 $/mese (fonte terza) e contro il Gold Pass IGC da 99 $/mese; IGC Free Pass è 0 $ (pari).
- **Prezzo contro IGC**: Gold Pass 99 $/mese (SensAI, journal, leaderboard, streaming indicato da Ahsen, ATE su MT5/TradeLocker, dichiarati).
- **Velocità misurata**: 815 indicatori in 405,759 ms su 500 candele; footprint 15 candele 1m in 2,46 ms; backtest 125,18 ms per 10.000 candele. Vela non pubblica tempi misurati da noi.
- **Trasparenza**: 9 misure di esito dei segnali pubblicate, 22 pagine bilingui con fonte e data, ICC/CI a 834 test, nessun look-ahead nel motore backtest (test).
- **Verifica indipendente dei dati**: 3 exchange su 3, scarto massimo 0,090%.
- **Protezioni**: 9 protezioni anti-perdita verificate da test.
- **Sicurezza**: il sito è in sola lettura, nessuna chiave nel cloud, nessun ordine reale.

### Dove perdiamo

- **Funzioni mancanti**: SMC (order block, BOS/CHoCH, FVG, liquidity sweep) = 0 in nottra; grafici (1 per pagina contro 16 per scheda); Pine/MCP (0); broker/ordini veri (non collaudato); prop firm e 66 criteri di backtest; copertura dati (29 mercati contro 100.000+ ticker dichiarati; orderflow ~15 minuti contro 1/30/90 giorni).
- **Risultati sui dati**: nessuna strategia batte buy-and-hold dopo i costi; su 29 mercati R1 è positivo in 6 su 29 con media -10,15%; su 1h tutte le 15 combinazioni provate sono negative; il portafoglio paper multi-mercato perde in tutte le 9 configurazioni testate.
- **Avvisi**: un canale (ntfy) contro fino a 500 avvisi dichiarati per piano.
- **Contro IGC e Supercharts** (sezione 2 bis): grafici (1 per pagina contro layout multi-grafico e 20+ tipi di Supercharts), esecuzione su broker (IGC ATE su MT5/TradeLocker; TradingView broker integrati), leaderboard, community ed educazione (IGC: 0 funzioni in nottra).

### Non misurato / non verificato

- Prezzi, prestazioni e funzioni reali di LuxAlgo/Vela: tutto ciò che arriva dal venditore è "dichiarato, non verificato". Non abbiamo fatto un testa a testa sullo stesso dato.
- Scanner di Yamin: nessuna fonte pubblica univoca; tutte le celle sono "non verificato / non misurato".
- Ordini reali, conto finanziato, funding, short nel motore backtest, test su telefono fisico.
- FPS e Lighthouse di Vela; test di carico.
- IGC e TradingView Supercharts: prezzo Supercharts, copertura mercati e scanner, numero indicatori e alert, funzioni reali; il +673,6% dichiarato da IGC per Sensaiverse (con drawdown massimo dichiarato 67,9%) non è verificato da noi.

## 2 bis. Confronto con IGC (SensAI) e TradingView Supercharts

Concorrenti indicati da Ahsen. Fonti lette il 2026-12-24: https://igc.online/about,
https://igc.online/pricing, https://igc.online/sensaiverse e
https://www.tradingview.com/support/solutions/43000746464-getting-started-with-supercharts
(più https://www.tradingview.com/chart/). Le celle IGC e Supercharts sono cose dichiarate dal
venditore, **non verificate da noi**. I numeri del venditore non sono nostri risultati.

### Chi sono (come si presentano)

- **IGC**: si presenta come "trading technology infrastructure and education company", non come
  broker. Nel piano Gold c'è l'agente SensAI, con streaming, journal e leaderboard (lo streaming
  è indicato da Ahsen: non compare nella pagina pricing letta oggi). Scrive che i fondi restano
  sul conto broker dell'utente e che IGC non tocca il denaro. Pagina About: "We do not promise
  profits".
- **TradingView Supercharts**: è la piattaforma grafica di TradingView (grafici, indicatori,
  alert); il broker resta esterno e si collega tramite TradingView (broker integrati o Paper
  Trading).

### Tabella funzione per funzione

| # | Funzione | nottra-quant | IGC (SensAI) | TradingView Supercharts | Numero misurabile | Esito |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Prezzo | 0 $, codice locale | Free Pass 0 $/mese; Gold Pass 99 $/mese (SensAI, streaming, journal, leaderboard, ATE su MT5/TradeLocker) | Non misurato (prezzo non letto oggi) | 0 $ contro 0 $ (Free) e 99 $/mese (Gold) | Pari con IGC Free; vinciamo sul prezzo contro IGC Gold; Supercharts non misurato |
| 2 | Chi tocca il denaro | Sito in sola lettura, nessuna chiave nel cloud, 0 ordini reali inviati | Non è broker: fondi sul conto broker dell'utente, "IGC never touches your money" | Broker esterno collegato tramite TradingView | 0 ordini reali in nottra | Pari sul principio con IGC; confronto con Supercharts non misurato |
| 3 | Grafici | 1 grafico a candele per pagina (canvas, zoom, mirino), 1m/5m/15m/1h da Kraken; non collegato alla dashboard | Non misurato (la pagina pricing non descrive grafici) | Layout con più grafici, intervalli da 1 secondo a mesi, 20+ tipi di grafico, confronto simboli, bar replay | 1 grafico per pagina contro più grafici per layout e 20+ tipi dichiarati | **Perdiamo** |
| 4 | Indicatori | 815 misurabili + 3 orderflow non misurati; 405,759 ms per 815 su 500 candele | Non misurato | Indicatori, strategie e Pine Script con Pine Editor (numero non misurato) | 815 misurabili; numero Supercharts non misurato | Vinciamo su numero misurato; confronto non misurato |
| 5 | Alert | Avviso ntfy dai guardiani, una volta al giorno per guasto; `notifications.jsonl` 2792 righe | Non misurato (non elencato nella pagina pricing letta) | Alert su prezzo, indicatori, strategie e disegni, con scadenza e messaggio | 1 canale nottra (ntfy); numero alert Supercharts non misurato | Funzione presente in nottra e Supercharts; confronto non misurato |
| 6 | Agente AI ed esecuzione | Punteggio 0-100 con motivo, numeri e confidenza; al massimo 1 proposta; approvazione umana | SensAI Trading Agent, MIRROR EXECUTE e ATE (Approve to Execute) su MT5 e TradeLocker nel Gold (dichiarati) | Non ha un agente AI descritto nella pagina letta | 1 proposta per volta in nottra; 0 ordini reali | Pari sull'agente; **perdiamo** sull'esecuzione collegata al broker |
| 7 | Paper trading | 100.000 $, 5 posizioni, rischio 0,5%, 9 configurazioni; paper reale 44 operazioni, -7,16 $, win rate 11,36% | Non descritto; dichiara un conto live, non un paper | Paper Trading collegato al grafico (importo non misurato) | 9 configurazioni testate in nottra; importo Paper Trading non misurato | Confronto non misurato; i nostri numeri paper sono misurati e negativi |
| 8 | Segnali e scanner | 29 mercati, 3 regole; 107 giri dal 2026-12-15 al 2026-12-24 (101 con almeno 1 ingresso, max 6); ultimo giro 0 ingressi | PrimeTime trade ideas e scanner Cozmos/IVT (dichiarati; copertura non misurata) | Screeners e ricerca simboli (copertura non misurata da noi) | 29 mercati con storico esiti pubblicato (9 misure) | Vinciamo su storico esiti riproducibile; **perdiamo** su copertura dichiarata |
| 9 | Risultato dichiarato dal venditore | Nessun risultato positivo: out-of-sample SCARTARE (Blocco 52), portafoglio paper 9 configurazioni tutte negative | Sensaiverse: dichiara +673,6% su conto live "MyFxBook-verified" dal 3 gennaio 2026, 4.854 operazioni, win rate 73,2%, profit factor 1,65, 7/7 mesi positivi, drawdown massimo 67,9% | Non misurato | Noi: 44 operazioni reali paper -7,16 $. Loro: numeri dichiarati, non verificati da noi | **Non confrontabile**: il loro dato è dichiarato e non verificato; il nostro è misurato e negativo. Non è un nostro risultato |
| 10 | Broker e ordini veri | Non collaudato: 0 ordini reali, il modo live richiede conferma scritta e chiavi locali | Allocazione su PAMM/broker collegato, ATE su MT5/TradeLocker, fondi sul conto broker | Broker integrati e Paper Trading tramite TradingView | 0 ordini reali nottra | **Perdiamo** sulla funzione; vinciamo sul rischio zero di soldi veri |
| 11 | Journal | Registro locale `paper/trades.sqlite` (44 operazioni chiuse) e `notifications.jsonl` | Trading Journal nel piano Gold (dichiarato) | Portafoglio e watchlist nel pannello (non misurato) | 44 operazioni registrate in nottra | Confronto non misurato |
| 12 | Leaderboard, community, educazione | 0 file con "leaderboard" nel progetto (ricerca nel codice e nei documenti) | Leaderboard, Scholar (Base/Intermedio/Avanzato), sessioni live NexLive (dichiarati) | Idee pubblicate dalla community, notizie e dati (non misurati) | 0 leaderboard in nottra | **Perdiamo** (funzione mancante) |
| 13 | Test e trasparenza | 834 test passati, coverage 82,52%; 22 pagine IT/EN con fonte e data; ogni numero di questo report è rigenerabile in meno di 25 s | Link MyFxBook pubblico (non verificato da noi); dichiara di non promettere profitti | Non misurato | 834 test passati; 9 misure di esito pubblicate | Vinciamo su misure nostre verificabili; il dato IGC non è verificato da noi |
| 14 | Dati e mercati | 29 mercati giornalieri (Coinbase/Yahoo) + crypto 1h/4h/1d; nessuna chiave | Accesso ai mercati tramite broker e partner; copertura non misurata | Dati di mercato e ricerca simboli; copertura non misurata da noi | 29 mercati locali | Non misurato |

### Lettura di questa sezione

- **Vinciamo**: prezzo (0 $ contro 99 $/mese di IGC Gold; IGC Free è 0 $, pari), numero di
  indicatori misurato (815 in 405,759 ms), storico esiti dei segnali pubblicato e riproducibile,
  trasparenza (834 test, 22 pagine bilingui), rischio zero di soldi veri (0 ordini reali).
  Con IGC siamo pari sul principio "i fondi restano sul conto broker".
- **Perdiamo**: grafici (1 per pagina contro layout multi-grafico, 20+ tipi, intervalli da 1
  secondo a mesi di Supercharts), esecuzione collegata al broker (IGC ATE su MT5/TradeLocker;
  TradingView broker integrati), leaderboard, community, educazione (IGC).
- **Non misurato**: copertura di mercati e scanner di IGC e Supercharts; prezzo Supercharts;
  numero indicatori Supercharts; alert IGC; il +673,6% di Sensaiverse è un numero dichiarato
  dal venditore e non verificato da noi, con drawdown massimo dichiarato del 67,9%.

## 3. Test guadagno/rischio in paper trading

Motore: `nottra_quant.backtest_fast.run_backtest` (nessun look-ahead, entrata e uscita
all'apertura della candela, fee e slippage su entrambi i lati, long-only, stop e target
controllati all'apertura della candela). Segnali R1/R2 calcolati con le stesse condizioni
di `nottra_quant/scanner51.py`. Capitale di partenza 10.000 $ nei backtest, 100.000 $ nel
portafoglio paper. **Nessuna promessa di rendimento: questi sono risultati storici
simulati.**

### 3.1 Paper reale registrato (`paper/trades.sqlite`)

| Voce | Valore |
| --- | --- |
| Operazioni chiuse / aperte | 44 / 0 |
| Win rate | 11,36% |
| Risultato totale | -7,16 $ (guadagni +0,73 $, perdite -7,89 $) |
| PnL medio per operazione | -0,16 $ |
| Stake medio | 61,58 $ |
| Periodo | 2026-12-10 18:42 → 2026-12-22 16:11 |
| Mercato | solo BTC/USD |
| Uscita | segnale 40, ROI 4 |

### 3.2 BTC giornaliero 2018-01-01 → 2026-12-23: effetto dei costi

3279 candele. Fee 0,1% e slippage medio se non indicato diversamente.

| Strategia | Costi | Rendimento | Drawdown max | Operazioni | Win rate | Profit factor |
| --- | --- | --- | --- | --- | --- | --- |
| Compra e tieni | fee 0,1%, slippage medio | +249,28% | 81,38% | 1 | 100% | inf |
| SMA 20/50 | fee 0,1%, slippage medio | +549,69% | 59,26% | 36 | 36,11% | 1,803 |
| Momentum 10 | fee 0,1%, slippage medio | +401,74% | 62,32% | 248 | 29,03% | 1,209 |
| Scanner R1 | fee 0, slippage basso | +65,50% | 25,10% | 117 | 56,41% | 1,343 |
| Scanner R1 | fee 0, slippage medio | +47,23% | 26,76% | 117 | 54,70% | 1,252 |
| Scanner R1 | fee 0, slippage alto | +3,65% | 33,81% | 117 | 47,01% | 1,021 |
| Scanner R1 | fee 0,1%, slippage basso | +30,97% | 28,39% | 117 | 54,70% | 1,265 |
| Scanner R1 | fee 0,1%, slippage medio | +16,51% | 29,98% | 117 | 52,14% | 1,181 |
| Scanner R1 | fee 0,1%, slippage alto | -17,98% | 41,13% | 117 | 44,44% | 0,966 |
| Scanner R1 | fee 0,15%, slippage medio | +3,65% | 33,81% | 117 | 52,14% | 1,148 |
| Scanner R1 | fee 0,15%, slippage alto | -27,04% | 44,65% | 117 | 44,44% | 0,940 |

Lettura: R1 passa da +65,50% senza costi a +16,51% con fee 0,1% e a -17,98% con
slippage alto. I costi decidono l'esito.

### 3.3 Stop e target sul BTC giornaliero

| Strategia | Stop / target | Rendimento | Drawdown max | Operazioni | Win rate |
| --- | --- | --- | --- | --- | --- |
| SMA 20/50 | nessuno | +549,69% | 59,26% | 36 | 36,11% |
| SMA 20/50 | 2% / 4% | +66,42% | 67,57% | 490 | 45,71% |
| SMA 20/50 | 3% / 6% | +161,78% | 64,73% | 339 | 44,54% |
| SMA 20/50 | 5% / 10% | +279,74% | 62,55% | 215 | 45,58% |
| Scanner R1 | nessuno | +16,51% | 29,98% | 117 | 52,14% |
| Scanner R1 | 2% / 4% | +10,72% | 30,79% | 134 | 49,25% |
| Scanner R1 | 3% / 6% | +12,73% | 30,59% | 128 | 50,78% |
| Scanner R1 | 5% / 10% | +14,43% | 29,98% | 123 | 52,03% |

Lettura: lo stop stretto riduce il rendimento e aumenta le operazioni. Su R1 lo stop
non migliora né rendimento né drawdown.

### 3.4 29 mercati giornalieri (fee 0,1%, slippage medio)

Stessi CSV dello scanner (Coinbase/Yahoo), 2016..2026-12-23/24.

| Strategia | Mercati in positivo | Rendimento medio | Drawdown medio | Operazioni medie | Win rate medio |
| --- | --- | --- | --- | --- | --- |
| Compra e tieni | 27 / 29 | +954,36% | 55,05% | 1 | 93,1% |
| SMA 20/50 | 26 / 29 | +315,17% | 40,82% | 27,8 | 48,9% |
| Momentum 10 | 17 / 29 | +188,37% | 46,74% | 184,6 | 36,8% |
| Scanner R1 | 6 / 29 | -10,15% | 30,44% | 97,7 | 44,8% |

R1: migliore SOL +141,86%, peggiore AMZN -56,39%.

Mercati selezionati (rendimento / drawdown max / operazioni / win rate):

| Mercato | Compra e tieni | SMA 20/50 | Scanner R1 |
| --- | --- | --- | --- |
| BTC | +249,28% / 81,38% / 1 / 100% | +549,69% / 59,26% / 36 / 36,11% | +16,51% / 29,98% / 117 / 52,14% |
| ETH | +105,19% / 94,01% / 1 / 100% | +1418,78% / 62,03% / 29 / 55,17% | +102,07% / 23,68% / 103 / 50,49% |
| SOL | +53,22% / 96,27% / 1 / 100% | +322,50% / 78,70% / 20 / 40,00% | +141,86% / 24,46% / 40 / 62,50% |
| GOLD | +239,51% / 33,90% / 1 / 100% | +98,49% / 22,50% / 28 / 57,14% | -46,11% / 47,15% / 115 / 36,52% |
| SPY | +263,57% / 34,10% / 1 / 100% | +106,57% / 30,78% / 23 / 69,57% | -37,75% / 38,39% / 138 / 45,65% |
| QQQ | +513,62% / 35,62% / 1 / 100% | +159,37% / 30,99% / 25 / 60,00% | -23,25% / 31,22% / 134 / 49,25% |
| NVDA | +16927,07% / 66,36% / 1 / 100% | +3764,78% / 65,11% / 28 / 57,14% | -26,82% / 45,13% / 122 / 49,18% |
| TSLA | +2503,20% / 73,63% / 1 / 100% | +396,65% / 60,63% / 33 / 54,55% | +31,18% / 22,78% / 65 / 55,38% |
| AAPL | +1191,36% / 38,73% / 1 / 100% | +287,39% / 28,63% / 32 / 43,75% | -6,63% / 26,13% / 122 / 53,28% |
| KO | +120,54% / 37,54% / 1 / 100% | -10,97% / 32,46% / 37 / 45,95% | -26,50% / 28,61% / 116 / 45,69% |

### 3.5 Timeframe Coinbase reali (2025-12-15 → 2026-12-15, fee 0,1%, slippage medio)

| Mercato | Strategia | Candele | Rendimento | Drawdown max | Operazioni | Win rate |
| --- | --- | --- | --- | --- | --- | --- |
| BTC 1h | SMA 20/50 | 8776 | -27,38% | 31,08% | 97 | 31,96% |
| BTC 1h | Momentum 10 | 8776 | -91,47% | 91,47% | 684 | 20,76% |
| BTC 1h | Scanner R1 | 8776 | -46,30% | 46,30% | 204 | 27,45% |
| BTC 4h | SMA 20/50 | 2190 | -5,93% | 23,69% | 25 | 36,00% |
| BTC 4h | Momentum 10 | 2190 | -37,42% | 37,49% | 155 | 25,16% |
| BTC 4h | Scanner R1 | 2190 | -20,84% | 20,86% | 53 | 30,19% |
| BTC 1d | SMA 20/50 | 365 | +15,34% | 13,88% | 4 | 25,00% |
| BTC 1d | Momentum 10 | 365 | -20,38% | 25,23% | 28 | 17,86% |
| BTC 1d | Scanner R1 | 365 | -5,83% | 6,08% | 6 | 50,00% |
| ETH 1h | SMA 20/50 | 8776 | -46,26% | 50,79% | 105 | 28,57% |
| ETH 1h | Momentum 10 | 8776 | -90,97% | 91,17% | 703 | 23,19% |
| ETH 1h | Scanner R1 | 8776 | -48,65% | 48,75% | 202 | 24,75% |
| SOL 1h | SMA 20/50 | 8776 | -41,47% | 48,58% | 100 | 34,00% |
| SOL 1h | Momentum 10 | 8776 | -88,06% | 88,06% | 657 | 24,35% |
| SOL 1h | Scanner R1 | 8776 | -43,68% | 43,89% | 213 | 33,80% |
| XRP 1h | SMA 20/50 | 8776 | -42,87% | 49,77% | 107 | 19,63% |
| XRP 1h | Momentum 10 | 8776 | -88,96% | 88,96% | 651 | 22,89% |
| XRP 1h | Scanner R1 | 8776 | -37,26% | 38,47% | 131 | 30,53% |
| BNB 1h | SMA 20/50 | 8776 | -29,88% | 32,19% | 96 | 33,33% |
| BNB 1h | Momentum 10 | 8776 | -88,47% | 88,60% | 651 | 22,73% |
| BNB 1h | Scanner R1 | 8776 | -70,62% | 70,62% | 303 | 21,78% |

Lettura: 20 righe su 21 sono negative; l'unica positiva è BTC 1d con SMA 20/50,
solo su 4 operazioni.

### 3.6 Portafoglio paper multi-mercato: 9 configurazioni

`PaperAccount` con 100.000 $, segnali R1/R2 giornalieri sui 29 mercati, stop sul minimo
del giorno, uscita su segnale contrario, ingresso all'apertura. Salvataggio su disco
disattivato durante la simulazione (nessun effetto sui numeri).

| Configurazione | Operazioni | Win rate | Rendimento | Drawdown max | Patrimonio finale | PnL medio |
| --- | --- | --- | --- | --- | --- | --- |
| Base: rischio 0,5%, stop 2%, max 5, fee 0,1%, slippage medio | 4928 | 40,14% | -99,44% | 99,47% | 560,27 $ | -20,18 $ |
| Rischio 1,0%, stop 2%, max 5 | 4928 | 40,14% | -99,89% | 99,90% | 110,84 $ | -20,27 $ |
| Stop 3%, max 5 | 4485 | 43,03% | -96,70% | 96,90% | 3300,56 $ | -21,56 $ |
| Max 3 posizioni | 3420 | 40,61% | -98,24% | 98,30% | 1763,02 $ | -28,72 $ |
| Fee 0,15%, slippage alto | 4928 | 31,15% | -99,99% | 99,99% | 10,84 $ | -20,29 $ |
| Senza costi (fee 0, slippage basso) | 4925 | 47,23% | -87,29% | 89,34% | 12708,95 $ | -17,72 $ |
| Solo cambio segnale, fee 0,1%, slippage medio | 4146 | 41,90% | -96,40% | 96,65% | 3597,04 $ | -23,25 $ |
| Solo cambio segnale, senza costi | 4146 | 50,17% | -46,70% | 59,21% | 53300,02 $ | -11,26 $ |
| Max 1 posizione | 1337 | 40,61% | -81,84% | 82,23% | 18156,93 $ | -61,21 $ |

Lettura onesta: **tutte e 9 le configurazioni perdono denaro virtuale.** La meno
negativa è "max 1 posizione" (-81,84%, patrimonio 18.156,93 $ da 100.000 $), che fa
1337 operazioni con un PnL medio di -61,21 $. Anche senza costi il portafoglio perde
(-87,29% con ingresso a ogni segnale, -46,70% solo al cambio di segnale): la causa è
l'eccesso di operazioni su segnali R1/R2 che, sui 29 mercati, sono negativi in media
(vedi 3.4). I costi peggiorano il risultato ma non sono l'unica causa.

## 4. Limiti

- I backtest usano dati in cache e prezzi di chiusura/apertura; non modellano funding,
  short, liquidità reale né ordini parziali.
- Il portafoglio paper usa un prezzo di chiusura uguale per tutti i mercati alla stessa
  data; per i mercati con borse chiuse il prezzo resta l'ultimo disponibile (dichiarato
  nel codice).
- I risultati dei test out-of-sample precedenti (Blocchi 40, 41, 52) sono SCARTARE /
  non promosso; questi nuovi numeri vanno nella stessa direzione.
- Non c'è testa a testa con LuxAlgo/Vela né con Yamin.
- **Nessun numero di questo report è una previsione.**

## 5. Come riprodurre

```bash
PYTHONPATH=. .venv/Scripts/python.exe scripts/confronto_finale_paper.py
```

Scrive `reports/confronto-finale.json` in meno di 25 secondi. Script verificato con
`ruff check`: nessun errore.

## 6. Commit e push

- Commit locale: fatto sul ramo `main` con i soli file di questo blocco
  (`reports/confronto-finale.md`, `reports/confronto-finale.json`,
  `scripts/confronto_finale_paper.py`). I 39 file preesistenti modificati/non correlati
  non sono stati toccati.
- Push a `https://github.com/nottra-dev/nottra-quant.git` ramo `main`: **fallito** con errore di token (codice di uscita 128). Errore esatto:

```text
remote: Invalid username or token. Password authentication is not supported for Git operations.
fatal: Authentication failed for 'https://github.com/nottra-dev/nottra-quant.git/'
```

Serve un token GitHub nuovo da Ahsen. Il commit locale resta salvato e si potrà
inviare appena il token funziona.

## 7. Blocco 67 — agente autonomo in paper e nuova strategia

Data: 2026-12-24. Solo paper trading, **nessuna promessa di rendimento**.
Script: `scripts/strategia_block67.py` → `reports/block67-strategia.json`.
Guida della modalità autonoma: `docs/agente-autonomo.md`.

### 7.1 Metodo dello studio

- Dati: 29 mercati giornalieri reali in cache (`user_data/scanner51/*.csv`,
  Coinbase/Yahoo), incluso BTC giornaliero dal 2018-01-01 al 2026-12-23.
- Divisione dichiarata prima di guardare i risultati: **dentro campione** le
  candele con data < 2023-01-01, **fuori campione** le candele con data >=
  2023-01-01 (periodo non usato per scegliere i parametri).
- Griglia sistematica di 240 configurazioni: 4 filtri di trend (nessuno,
  sopra media 200, media 50 > media 200, impilato) × 4 entrate (nessuna, RSI
  <= 45, rottura del massimo 20 sedute, momentum 20) × 3 filtri di volatilità
  (nessuno, ATR <= 6%, ATR >= 2%) × 5 uscite (segnale di trend, sotto media
  50, stop 8%/target 20%, stop mobile 3 ATR, orizzonte 20 sedute).
- Costi su ogni lato: fee 0,1% + slippage 0,05% (livello medio). Segnale alla
  chiusura, ingresso all'apertura della seduta dopo, stop controllato prima
  del target (prudente), nessun look-ahead.
- Regola di selezione dichiarata: candidata se dentro campione ha almeno 20
  operazioni, BTC giornaliero positivo, almeno il 60% dei mercati positivi e
  profit factor mediano > 1,0.
- Limite noto: il filtro "orari" non è stato testato in questo studio; i dati
  sono giornalieri. Il filtro di volatilità e i filtri di trend sono nella
  griglia.

**Risultato: 113 configurazioni candidate su 240** (di cui 1 è compra-e-tieni,
usata come riferimento). **Tutte le 113 hanno mediana fuori campione positiva**;
in 46 su 113 il fuori campione è peggiore del dentro campione. Le 127 scartate
lo sono perché: BTC dentro campione non positivo (33 + 27 combinazioni), meno
del 60% dei mercati positivi (51 + 14), profit factor mediano <= 1 (2).

### 7.2 Configurazioni che restano positive (numeri veri)

Costi inclusi (fee 0,1% + slippage 0,05% per lato). "Mediana" = mediana del
profitto netto % tra i mercati; "pooled" = su tutte le operazioni insieme.

| Configurazione | Periodo | Mercati positivi | Operazioni | Win rate (pooled) | Profitto netto mediano | Profitto medio per operazione | Drawdown max mediano (peggiore) | Profit factor (pooled) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **Scelta per l'agente**: rottura max 20 sedute + stop 8% / target 20%, nessun filtro | dentro (< 2023) | 25 / 28 | 546 | 42,86% | +50,02% | +3,649% | 38,30% (54,77%) | 1,780 |
| Stessa configurazione | fuori (>= 2023) | 26 / 29 | 387 | 47,80% | +69,10% | +5,578% | 23,38% (56,05%) | 2,308 |
| Rottura max 20 + stop 8%/target 20%, volatilità calma (ATR <= 6%) | dentro | 24 / 28 | 498 | 42,97% | +45,50% | +3,664% | 36,87% (52,38%) | 1,786 |
| Stessa configurazione | fuori | 26 / 29 | 357 | 47,62% | +56,56% | +5,553% | 23,38% (53,75%) | 2,308 |
| Trend sopra media 200 + rottura max 20 + volatilità calma + stop 8%/target 20% | dentro | 20 / 28 | 374 | 44,92% | +47,13% | +4,215% | 30,64% (48,25%) | 1,938 |
| Stessa configurazione | fuori | 24 / 29 | 316 | 47,15% | +57,23% | +4,870% | 23,67% (44,41%) | 2,128 |
| Momentum 20 + uscita a 20 sedute | dentro | 21 / 28 | 1863 | 58,94% | +47,07% | +1,597% | 36,60% (88,98%) | 1,668 |
| Stessa configurazione | fuori | 26 / 29 | 1186 | 59,02% | +59,50% | +2,134% | 23,88% (63,15%) | 1,915 |
| Riferimento: compra e tieni | dentro | 25 / 28 | 28 | 89,29% | +80,11% | +171,904% | 40,52% | 49,414 |
| Riferimento: compra e tieni | fuori | 27 / 29 | 29 | 93,10% | +97,53% | +152,717% | 33,43% | 54,540 |

BTC giornaliero, configurazione scelta per l'agente:

| Periodo | Operazioni | Win rate | Profitto netto | Profitto medio per operazione | Drawdown max | Profit factor |
| --- | --- | --- | --- | --- | --- | --- |
| Dentro campione 2018-2022 | 43 | 37,21% | +71,00% | +2,321% | 51,00% | 1,455 |
| Fuori campione 2023-2026 | 26 | 50,00% | +239,13% | +5,947% | 41,52% | 2,478 |
| Differenza fuori - dentro | -17 | +12,79 pp | +168,13 pp | +3,626 pp | -9,48 pp | +1,023 |

### 7.3 Configurazioni scartate e perché (esempi)

| Configurazione | Dentro (mediana) | Fuori (mediana) | Perché è scartata o meno attraente |
| --- | --- | --- | --- |
| Rottura max 20 + stop 8%/target 20% con volatilità alta (ATR >= 2%) | +40,14% | +19,88% | Positiva, ma il fuori campione perde 20,26 pp di mediana: fragile |
| Trend sopra media 200 + momentum 20 + stop 8%/target 20% | +45,20% | +43,82% | Positiva, ma su BTC fuori campione solo +29,75% (31 operazioni, win rate 35,48%) e drawdown peggiore 72,68% |
| Media 50 > media 200, senza uscita fino al cambio di trend | +42,84% | +37,78% | Su BTC fuori campione +6,89% con 5 operazioni: campione troppo piccolo |
| Tutte le altre candidate | positive | positive | Restano positive ma hanno mediana dentro campione più bassa o meno operazioni |
| 127 configurazioni non candidate | — | — | Scartate per regola dichiarata: BTC dentro campione non positivo (62 configurazioni in totale tra soli e combinati), meno del 60% dei mercati positivi (94 in totale tra soli e combinati), profit factor mediano <= 1 (16 in totale tra soli e combinati) |

**Lettura onesta:** la strategia scelta è positiva dopo i costi dentro e fuori
campione, e il fuori campione è migliore del dentro (+19,08 pp di mediana;
+168,13 pp su BTC). Attenzione: il periodo fuori campione 2023-2026 è in gran
parte rialzista, e compra-e-tieni ha rendimenti mediani più alti sia dentro
(+80,11% contro +50,02%) sia fuori (+97,53% contro +69,10%). La strategia ha
ancora perdite frequenti (win rate 37-54%) e drawdown del 41-51% su BTC:
**non è un "minor numero di perdite possibile"**. Il traguardo da 100 € a 300
e poi 600 non è supportato da nessun numero misurato; chi lo promette non ha
questi conti.

### 7.4 Agente autonomo in paper

- Modalità paper autonoma: apre e chiude operazioni virtuali senza approvazione,
  spiega ogni scelta con motivo e numeri in dashboard (`1. Oggi → Agente
  autonomo (solo paper)`) e in `paper/autonomous_decisions.jsonl`.
- Limiti configurabili (`configs/autonomous.json`): rischio massimo 0,5% per
  operazione, massimo 3 posizioni, perdita massima giornaliera 2% che chiude
  tutto e ferma l'agente, fee 0,1%, slippage medio. Valori fuori range vengono
  riportati dentro il range sicuro.
- Stop e riavvio dalla dashboard; l'agente fermo non riparte da solo.
- Solo paper: in modo live l'agente rifiuta ogni azione (nessun ordine vero,
  nessuna chiave). La modalità con approvazione resta quella di prima.
- Test: `tests/test_block67_autonomous.py` (12 test) copre rifiuto in live,
  limiti di rischio e posizioni, stop per perdita giornaliera, stop/riavvio,
  registro delle scelte e API della dashboard.

## 8. Blocco 68: modello AI offline, AI online per le spiegazioni, fix test

Tutto in paper. Dati reali in cache (29 mercati giornalieri, 78.148 righe),
stessi costi del Blocco 67 (fee 0,1% + slippage 0,05% per lato), stesso split
(dentro < 2023-01-01, fuori >= 2023-01-01). Modello: gradient boosting di
scikit-learn addestrato in locale (`HistGradientBoostingRegressor`, gratis),
target rendimento delle prossime 5 sedute, 10 feature (trend vs media 200,
momentum 1/3/12 mesi, volatilità 20 giorni, volume relativo, distanza da
massimo/minimo 52 settimane, RSI 14, ATR in %). Walk-forward: si riaddestra
ogni 126 sedute solo su righe il cui rendimento futuro era gia' chiuso prima
della data di previsione (`target_end_date < data`). Soglie provate 0,0 e
0,005, scelta solo dentro campione.

Definizione di "batte" dichiarata prima di guardare i numeri: il modello batte
le regole se, dentro campione, la mediana su 100 EUR tra i mercati E il BTC
sono almeno pari alla configurazione a regole (rottura max 20 sedute, stop 8%,
target 20%). Esito: **non batte**, quindi il modello resta spento di default
(`configs/autonomous.json`, `ai_model.enabled: false`). L'integrazione del
consenso e' comunque pronta e la dashboard scrive chi ha pesato.

### 8.1 Numeri su 100 EUR (paper, dentro e fuori campione)

"Mediana" = mediana del capitale finale partendo da 100 EUR tra i mercati
del periodo; "BTC" = capitale finale su 100 EUR sul solo BTC; DD = drawdown
massimo; PF = profit factor pooled (tutte le operazioni insieme); win rate =
percentuale di operazioni vincenti pooled.

| Configurazione | Periodo | Mercati positivi | Operazioni | Win rate | Mediana 100 EUR | BTC 100 EUR | DD max mediano (peggiore) | Profit factor |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Solo regole (configurazione Blocco 67) | dentro | 25 / 28 | 546 | 42,86% | 150,01 EUR | 171,00 EUR | 38,30% (54,77%) | 1,780 |
| Solo regole | fuori | 26 / 29 | 387 | 47,80% | 169,10 EUR | 339,13 EUR | 23,38% (56,05%) | 2,308 |
| Solo modello (soglia 0,0) | dentro | 21 / 28 | 974 | 36,45% | 137,43 EUR | 111,55 EUR | 45,83% (152,19%) | 1,283 |
| Solo modello (soglia 0,0) | fuori | 23 / 29 | 857 | 40,02% | 175,51 EUR | 175,51 EUR | 34,47% (88,66%) | 1,544 |
| Consenso regole + modello (soglia 0,0) | dentro | 20 / 28 | 395 | 39,24% | 115,19 EUR | 215,97 EUR | 36,70% (54,88%) | 1,557 |
| Consenso regole + modello (soglia 0,0) | fuori | 28 / 29 | 372 | 47,31% | 154,97 EUR | 339,13 EUR | 22,81% (56,05%) | 2,147 |
| Solo modello (soglia 0,005) | dentro | 19 / 28 | 689 | 35,56% | 121,98 EUR | 19,18 EUR | 37,86% (191,12%) | 1,210 |
| Solo modello (soglia 0,005) | fuori | 24 / 29 | 662 | 40,33% | 127,75 EUR | 306,92 EUR | 28,38% (88,56%) | 1,545 |
| Consenso (soglia 0,005) | dentro | 19 / 28 | 211 | 38,86% | 114,04 EUR | 135,02 EUR | 23,98% (50,52%) | 1,568 |
| Consenso (soglia 0,005) | fuori | 14 / 29 | 231 | 41,56% | 100,00 EUR | 236,69 EUR | 18,80% (50,67%) | 1,747 |
| Riferimento: compra e tieni | dentro | 25 / 28 | 28 | 89,29% | 180,11 EUR | — | 40,52% | 49,414 |
| Riferimento: compra e tieni | fuori | 27 / 29 | 29 | 93,10% | 197,53 EUR | — | 33,43% | 54,540 |

### 8.2 Lettura onesta

- Dentro campione il modello e il consenso stanno **sotto** le regole su 100
  EUR mediani (137,43 e 115,19 contro 150,01). Il solo modello fa meglio su BTC
  fuori campione? No: 175,51 EUR contro 339,13 EUR delle regole.
- Fuori campione il solo modello (soglia 0,0) ha mediana 175,51 EUR, poco sopra
  le regole (169,10 EUR), ma su BTC sta molto sotto (175,51 contro 339,13) e ha
  il doppio delle operazioni con drawdown peggiore 88,66%. Con una soglia piu'
  alta (0,005) peggiora. Non basta per accenderlo.
- Il consenso (soglia 0,0) fuori campione fa 154,97 EUR mediani e 339,13 EUR su
  BTC, con 28 mercati positivi su 29 e drawdown mediano 22,81%: e' il piu'
  prudente, ma dentro campione resta sotto le regole (115,19 EUR) e non supera
  la regola dichiarata, quindi resta spento di default.
- Tutte le configurazioni restano **sotto compra-e-tieni** (180,11 EUR dentro,
  197,53 EUR fuori in mediana). Restano perdite frequenti: win rate 36-48% per
  modello e consenso, 43-48% per le regole, drawdown peggiori tra 51% e 191%.
  Nessuna promessa di rendimento: numeri storici simulati, solo paper.

### 8.3 AI online gratuita (Gemini) per le spiegazioni

- `nottra_quant/ai_online.py`: legge i titoli RSS gia' presi dal progetto e
  chiede a Gemini (piano gratuito, nessuna carta di credito) una spiegazione in
  italiano della proposta, con fonte e data; il prompt vieta previsioni e
  promesse di rendimento.
- Chiave solo in `configs/ai.local.json` (git-ignored, copia di
  `configs/ai.example.json`) o in `GEMINI_API_KEY`; mai nel repository, nei log,
  nei report o nelle risposte. Viaggia nell'header `x-goog-api-key`.
- Senza chiave, senza rete o con risposta vuota: tutto funziona con le regole e
  il testo diventa `Spiegazione non disponibile: <motivo>`. Nessun errore,
  nessun dato inventato. `build_explanation` in `agent.py` include `ai_online`.
- Test: `tests/test_block68_ai.py` (12 test) copre chiave assente, chiave mai
  nella risposta, errore di rete dichiarato, nessun dato futuro nelle feature e
  nel walk-forward, consenso spento/attivo/modello mancante e stato in dashboard.

### 8.4 Test preesistenti sistemati

I 7 test preesistenti falliti (`test_block48`, `test_block50`, `test_block51`,
`test_block54`, `test_block55`) sono stati aggiornati al comportamento vero
(titoli puliti della dashboard v63, testo JS reale, badge renderizzati da
sorgente sintetica, link root-absolute risolti contro `site/`, meta description
esclusa dal controllo sul corpo, raw string per il warning di sintassi) senza
indebolire i controlli. La suite completa passa con 0 falliti e ruff e' pulito.
