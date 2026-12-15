# Block 48 - Motore anti-perdita

Regole misurate sui dati reali. Nessun numero stimato. Solo paper.

## Fonti

- Trade reali: `C:\Users\anelk\Desktop\nottra-quant\paper\trades.sqlite` (42 operazioni chiuse)
- Candele 1m reali: `C:\Users\anelk\Desktop\nottra-quant\user_data\data\coinbase\BTC_USD-1m.feather` (9501 righe, 2026-12-09 00:00:00+00:00 -> 2026-12-15 14:20:00+00:00)
- Spread misurato: 0.000022% - letto 2026-12-15T14:22:02Z - Coinbase BTC-USD ticker bid=45223.25 ask=45223.26 (https://api.exchange.coinbase.com/products/BTC-USD/ticker)
- Commissioni registrate: 0.2000% andata e ritorno (42 trade reali)
- Slippage misurato (richiesto -> eseguito): 0.0083% andata e ritorno
- Costo totale: 0.208322% andata e ritorno; soglia 3x = 0.624966%

## Le sei regole (valori scelti)

| Regola | Interruttore | Valore attuale | Perche |
|---|---|---|---|
| Regola 1 - stop di portafoglio | attiva | calo 10,00% dal massimo; ripresa dopo 24,0 h o comando risk-resume | ferma il conto prima di una perdita lunga; riparte solo in modo esplicito o dopo la finestra |
| Regola 2 - dimensione per volatilita | attiva | rischio 1,00% per operazione; stop = max(1,00%, 2,0 x ATR%) fino a 10,00%; tetto posizione 20% | rischio fisso in dollari: su mercato agitato lo stop e' piu' largo e le unita' sono meno |
| Regola 3 - filtro sul costo | attiva | atteso >= 3 x costo 0,2083% = 0,6250% (commissioni 0,2000% + slippage 0,0083% + spread 0,000022%) | il costo di andata e ritorno mangia i movimenti piccoli: senza margine di 3 volte non si entra |
| Regola 4 - filtro di regime | attiva | blocca se ADX < 20,00 o range < 0,1000% | in un mercato piatto il prezzo non paga ne' il costo ne' lo stop |
| Regola 5 - blocco dopo perdite consecutive | attiva | blocca dopo 3 perdite di fila per 24,0 h o fino a risk-resume | dopo N perdite di fila il mercato o il segnale non stanno funzionando: si ferma e si rivede |
| Regola 6 - simulazione di sopravvivenza | attiva | 10000 conti da 1000,00 USD; limite calo 10,00% | misura su dati reali quanto e' fragile il conto, senza stimare rendimenti futuri |

## Prima / dopo sullo stesso periodo e sugli stessi dati

| Misura | Prima (nessuna regola) | Dopo (sei regole) |
|---|---|---|
| Operazioni | 42 | 0 |
| Vincenti | 7,14% | non misurato (0 operazioni) |
| Calo massimo | 0,7765% | 0,0000% |
| Rendimento | -0,7765% | 0,0000% |

Conto iniziale 1000 USD: prima finisce a 992.23 USD, dopo a 1000.00 USD.

Operazioni rifiutate per regola (prima regola che ferma): cost_filter 42. Controlli falliti in totale (anche piu' regole insieme): cost_filter 42, regime_filter 23.

## Simulazione di sopravvivenza (10.000 conti, stesse regole)

- Conti simulati: 10000 da 1000.00 USD ciascuno
- Probabilita' di finire sotto il limite (10.00%): 0,00%
- Serie di perdite peggiore: 0
- Conto finale peggiore: 1000.00 USD
- Conto finale mediano: 1000.00 USD
- Ingressi eseguiti: 0 su 420000 valutazioni; bloccati: cost_filter 420000.
- Nota: bootstrap sui candidati reali registrati; ogni conto parte da 1000,00 USD, limita il calo al 10,00% e applica le stesse regole; orologio simulato di 1 ora per passo.

## Perche' il dopo non ha operazioni

Il movimento atteso misurato (ATR14 della candela chiusa prima dell'ingresso) e' al massimo 0,2083% sui 42 candidati reali; la soglia del filtro costo e' 0,6250%. Ogni ingresso viene rifiutato con i due numeri nel registro. Se il filtro costo viene spento dalla dashboard, entrano in gioco regime, dimensione, perdite consecutive e stop di portafoglio.

## Esempi di rifiuto reale

- trade #1 2026-12-10T18:42:02: non entro: costo troppo alto - movimento atteso 0,1116% < 3 x costo totale 0,2083% (commissioni 0,2000% + slippage misurato 0,0083% + spread misurato 0,000022%) = 0,6250% (regola: Regola 3 - filtro sul costo)
- trade #2 2026-12-10T18:50:04: non entro: costo troppo alto - movimento atteso 0,1202% < 3 x costo totale 0,2083% (commissioni 0,2000% + slippage misurato 0,0083% + spread misurato 0,000022%) = 0,6250% (regola: Regola 3 - filtro sul costo)
- trade #3 2026-12-10T18:54:02: non entro: costo troppo alto - movimento atteso 0,1176% < 3 x costo totale 0,2083% (commissioni 0,2000% + slippage misurato 0,0083% + spread misurato 0,000022%) = 0,6250% (regola: Regola 3 - filtro sul costo)

Ultimo rifiuto: trade #42 - non entro: costo troppo alto - movimento atteso 0,0969% < 3 x costo totale 0,2083% (commissioni 0,2000% + slippage misurato 0,0083% + spread misurato 0,000022%) = 0,6250%

