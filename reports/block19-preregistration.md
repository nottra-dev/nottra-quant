# Block 19: walk-forward onesto — dichiarazione prima della misura

Scritta prima di eseguire la misura. Griglia, finestre e regola di scelta
sono fissate qui. Se la misura separa i candidati, la regola resta questa.

## Domanda

Su dati storici giornalieri già in cache (stesso universo completo Block 18:
crypto + SPY, QQQ, IWM, EFA, TLT, GLD, AAPL, MSFT), l'agente impara davvero
ricalibrando i parametri, o ripete parametri fissi?

## Strategia misurata (stessa per tutti i candidati)

Trend mensile multi-asset: a ogni fine mese si tiene un asset solo se il
prezzo è sopra la sua media mobile; pesi risk parity (inverso della
volatilità recente, 126 giorni); costo 0,15% per lato a ogni cambio pesi.

## Parametri che il walk-forward può ricalibrare

Griglia dichiarata (12 combinazioni):

- lunghezza media mobile: 100, 150, 200, 250 giorni;
- tetto per strumento: nessun tetto, 40% (il tetto prudente Block 12);
- modecolo: solo risk parity (mode scelto Block 10, non ricalibrato).

La leva resta 1,0 in questa misura: il parametro testato è la regola di
segnale e il tetto, non la leva.

Parametri fissi di riferimento: media mobile 200 giorni, tetto 40%
(profilo prudente Block 12/18 sull'universo completo).

## Finestre

- Stima: 12 mesi subito prima della finestra di prova.
- Prova: 3 mesi, poi la finestra avanza di 3 mesi (finestre di prova
  consecutive, senza buchi).
- La prima finestra di prova parte 12 mesi dopo il primo fine mese in
  cui gli asset principali della finestra comune Block 18 (BTC, ETH, XRP,
  GOLD, SILVER, OIL, SP500) hanno almeno 250 giorni di storia. Gli asset
  con storia corta (per esempio BNB) entrano nei pesi solo quando la
  storia basta, come nel motore Block 18; non vengono inventati prezzi.
- La prova copre quasi tutta la finestra comune Block 18, in blocchi
  consecutivi da 3 mesi; l'eventuale resto finale sotto i 3 mesi si scarta
  e si dichiara nel numero di finestre.
- La media mobile a ogni fine mese usa solo prezzi fino a quel giorno
  (motore `_monthly_returns` esistente, nessun lookahead).

## Regola di scelta (un solo criterio, dichiarato)

In ogni finestra di stima si calcolano, per i 12 candidati, rendimento
totale e Sharpe sui 12 mesi di stima. Vince il candidato con Sharpe più
alto; a parità (differenza < 1e-9) vince il rendimento più alto; a
ulteriore parità resta il candidato fissi (200 giorni, tetto 40%).
Motivo semplice in italiano per il registro: «Sharpe più alto nella stima».

Nessun candidato viene scartato in base alla prova.

## Confronto (stessi dati, stessi costi, stesso universo completo)

Tre righe:

1. parametri fissi (200g, tetto 40%);
2. walk-forward (parametro scelto con la regola sopra);
3. nessuna operazione: sola cassa, rendimento 0, nessuna operazione.

Per riga: rendimento, drawdown massimo, peggior mese, Sharpe, numero di
operazioni (cambi di posizione: ogni asset entrato o uscito a un fine
mese conta 1).

## Regola di stabilità (decisa ora)

«Il walk-forward batte i parametri fissi in modo stabile» significa:
Sharpe complessivo walk-forward maggiore di quello fissi **e** vantaggio
Sharpe positivo in più della metà delle finestre di prova. Altrimenti:
walk-forward non attivo. Questa è l'unica regola di attivazione.

## Cosa NON si dichiara

- Nessuna promessa di rendimento.
- Il campione è storico; il futuro può dare risultati diversi.
- Dati azionari giornalieri: fuso e chiusura mercati contano (Block 18).

## Output attesi

- `reports/block19_walkforward.json`: numeri e registro per finestra.
- `reports/block19-register.md`: registro leggibile per finestra
  (parametri scelti, motivo in italiano semplice, risultato).
- Dashboard: sezione «Apprendimento walk-forward» da `/api/block19`.
- Se la regola di stabilità passa: il parametro walk-forward diventa
  attivo in paper con interruttore `configs/walkforward_switch.json`
  (True/False, letto a ogni ciclo); altrimenti resta spento e dichiarato.
