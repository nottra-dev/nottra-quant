# Block 50 - Uscite, dati lunghi e verifica dentro/fuori campione

Solo dati reali Coinbase; se un numero manca e' scritto non misurato.

## Fonte e periodo dei dati

Fonte: Coinbase Exchange, candele pubbliche 1h, endpoint https://api.exchange.coinbase.com/products/{product}/candles?granularity=3600 (granularita' 3600 secondi). Ogni mercato: 8776 candele dal 2025-12-15 00:00:00+00:00 al 2026-12-15 15:00:00+00:00 UTC (365.62 giorni). candele pubbliche 1h reali Coinbase Exchange, lette il 2026-12-15; una candela parziale finale esclusa; nessun dato sintetico o inventato.

| Mercato | Coppia Coinbase | Candele | Primo | Ultimo | URL |
|---|---|---|---|---|---|
| BTC/USD | BTC-USD | 8776 | 2025-12-15 00:00:00+00:00 | 2026-12-15 15:00:00+00:00 | https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity=3600 |
| ETH/USD | ETH-USD | 8776 | 2025-12-15 00:00:00+00:00 | 2026-12-15 15:00:00+00:00 | https://api.exchange.coinbase.com/products/ETH-USD/candles?granularity=3600 |
| SOL/USD | SOL-USD | 8776 | 2025-12-15 00:00:00+00:00 | 2026-12-15 15:00:00+00:00 | https://api.exchange.coinbase.com/products/SOL-USD/candles?granularity=3600 |
| BNB/USD | BNB-USD | 8776 | 2025-12-15 00:00:00+00:00 | 2026-12-15 15:00:00+00:00 | https://api.exchange.coinbase.com/products/BNB-USD/candles?granularity=3600 |
| XRP/USD | XRP-USD | 8776 | 2025-12-15 00:00:00+00:00 | 2026-12-15 15:00:00+00:00 | https://api.exchange.coinbase.com/products/XRP-USD/candles?granularity=3600 |

## Divisione dei dati: primi 70% per scegliere, ultimo 30% solo per misurare

Primo 70% (scelta parametri): 6143 candele, 2025-12-15 00:00:00+00:00 .. 2026-08-27 22:00:00+00:00 UTC. Ultimo 30% (solo misura): 2633 candele, 2026-08-27 23:00:00+00:00 .. 2026-12-15 15:00:00+00:00 UTC. primi 70% solo per scegliere i parametri; ultimo 30% solo per misurare; nessuna posizione a cavallo del taglio; 200 candele di riscaldamento indicatori.

## Scelta della configurazione (solo primo 70%)

Griglia: 54 combinazioni; massimo rendimento netto del portafoglio a 5 mercati nel primo 70% con almeno 20 operazioni eseguite; a parita' calo massimo piu' basso e piu' operazioni.
Configurazione scelta: **stop mobile spento; prendita spenta; tempo massimo 20 candele; stop a pari spento**.
Motivo: scelta solo sul primo 70%: rendimento netto del portafoglio +8,3305% su 253 operazioni e calo massimo 9,5053% tra 54 combinazioni (almeno 20 operazioni); uscite scelte: stop mobile spento; prendita spenta; tempo massimo 20 candele; stop a pari spento.
Dentro campione (portafoglio, primo 70%): rendimento +8,3305%, operazioni 253, calo massimo 9,5053%.
Fuori campione (portafoglio, ultimo 30%): rendimento +0,7961%, operazioni 91, calo massimo 9,8965%.
Confronto dentro/fuori: molto diversi: dentro +8,3305%, fuori +0,7961% (differenza -7.5344 punti percentuali).

## Tabella per mercato (fuori campione, ultimo 30%)

| Mercato | Operazioni | Vincenti | Guadagno medio | Perdita media | Profit factor | Guadagno medio USD/op | Calo massimo | Rendimento | Rendimento dentro |
|---|---|---|---|---|---|---|---|---|---|
| BTC/USD | 18 | 33,33% | 1,7056% | -1,3145% | 0,6460 | -0,6178 USD | 1,9489% | -1,1121% | +2,3611% |
| ETH/USD | 21 | 52,38% | 2,1616% | -1,7635% | 1,3388 | 0,5785 USD | 2,4409% | +1,2148% | -1,8031% |
| SOL/USD | 21 | 52,38% | 2,4177% | -1,8839% | 1,3988 | 0,7332 USD | 3,0966% | +1,5398% | +1,4750% |
| BNB/USD | 15 | 46,67% | 1,4301% | -1,2974% | 0,9615 | -0,0536 USD | 1,4956% | -0,0803% | -1,7119% |
| XRP/USD | 23 | 47,83% | 2,4255% | -1,9008% | 1,1632 | 0,3251 USD | 1,4693% | +0,7478% | +3,8681% |

Dentro/fuori per mercato, molto diversi: BTC/USD: molto diversi: dentro +2,3611%, fuori -1,1121% (differenza -3.4732 punti percentuali); ETH/USD: molto diversi: dentro -1,8031%, fuori +1,2148% (differenza +3.0179 punti percentuali); BNB/USD: molto diversi: dentro -1,7119%, fuori -0,0803% (differenza +1.6316 punti percentuali); XRP/USD: molto diversi: dentro +3,8681%, fuori +0,7478% (differenza -3.1203 punti percentuali).

## Versione portafoglio contro singolo mercato (fuori campione)

| Misura | Portafoglio 5 mercati | Miglior singolo mercato |
|---|---|---|
| Mercato | 5 mercati insieme | SOL/USD |
| Operazioni | 91 | 21 |
| Vincenti | 46,15% | 52,38% |
| Guadagno medio | 2,0526% | 2,4177% |
| Perdita media | -1,6554% | -1,8839% |
| Profit factor | 1,0476 | 1,3988 |
| Guadagno medio USD/op | 0,0875 | 0,7332 |
| Calo massimo | 9,8965% | 3,0966% |
| Rendimento | +0,7961% | +1,5398% |

Risposta: no: il singolo mercato migliore batte il portafoglio a 5 mercati per rendimento netto fuori campione.

## Prima / dopo (portafoglio, ultimo 30%, 1000 USD condivisi)

| Misura | Prima (nessuna regola, uscite vecchie) | Dopo (configurazione scelta) |
|---|---|---|
| Operazioni | 182 | 91 |
| Vincenti | 39,01% | 46,15% |
| Guadagno medio | 2,1250% | 2,0526% |
| Perdita media | -1,9938% | -1,6554% |
| Profit factor | 0,6794 | 1,0476 |
| Guadagno medio USD/op | -0,7632 | 0,0875 |
| Calo massimo | 24,8602% | 9,8965% |
| Rendimento | -13,8898% | +0,7961% |
| Serie perdite peggiore | 21 | 11 |

Ambito: portafoglio 5 mercati, ultimo 30% (solo misura), 1000 USD condivisi; prima = strategia senza regole anti-perdita ne' nuove uscite (stake fisso 20%, stop 5%, target 10%, chiusura a 20 candele); dopo = configurazione scelta con sei regole e quattro uscite.

## Uscite: interruttori e valori scelti

- Uscita 1 - stop mobile (ATR): SPENTA - stop mobile = 1,5 x ATR%; si alza solo, mai si abbassa
- Uscita 2 - prendita parziale: SPENTA - chiude 50% della posizione a 1,0R (guadagno pari a 1,0 volte il rischio)
- Uscita 3 - chiusura a tempo massimo: attiva - chiude la posizione rimasta al close dopo 20 candele
- Uscita 4 - stop a pari dopo il primo guadagno pari al rischio: SPENTA - porta lo stop a pari (prezzo di ingresso) dopo un guadagno di 1,0R

## Serie di perdite peggiore

Portafoglio fuori campione: 11; per mercato: BTC/USD 4, ETH/USD 4, SOL/USD 7, BNB/USD 3, XRP/USD 3.

## Simulazione di sopravvivenza

Conti: 10000; probabilita' di finire sotto il limite 0,0000%; serie di perdite peggiore 15; conto finale peggiore 938,29 USD; mediano 1031,24 USD; migliore 1202,50 USD; ingressi eseguiti 555725 su 2170000 valutazioni.

bootstrap sui 217 candidati reali fuori campione (ultimo 30%, 5 mercati) con uscite della configurazione scelta e sei regole; periodo 2026-08-27 23:00:00+00:00 .. 2026-12-15 15:00:00+00:00; fee Brasile, India e altri mercati internazionali

## Le sei regole anti-perdita

- Regola 1 - stop di portafoglio: attiva - calo 10,00% dal massimo; ripresa dopo 24,0 h o comando risk-resume
- Regola 2 - dimensione per volatilita: attiva - rischio 1,00% per operazione; stop = max(1,00%, 2,0 x ATR%) fino a 10,00%; tetto posizione 20%
- Regola 3 - filtro sul costo: attiva - atteso >= 3 x costo 0,2083% = 0,6250% (commissioni 0,2000% + slippage 0,0083% + spread 0,000022%)
- Regola 4 - filtro di regime: attiva - blocca se ADX < 20,00 o range < 0,1000%
- Regola 5 - blocco dopo perdite consecutive: attiva - blocca dopo 3 perdite di fila per 24,0 h o fino a risk-resume
- Regola 6 - simulazione di sopravvivenza: attiva - 10000 conti da 1000,00 USD; limite calo 10,00%
