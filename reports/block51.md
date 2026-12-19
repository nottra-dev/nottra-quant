# Block 51 - Scanner largo: mercati, motivi, esito storico e punteggio

Generato: 2026-12-19T12:43:56.322014+00:00 (modo: rete).
Mercati: 29; ingressi validi: 5; scartati: 5; nessun segnale: 19; non misurato: 0; punteggio misurato per 29 mercati (medio 62.7).

Dati: Coinbase Exchange candele pubbliche 1g per le crypto; Yahoo Finance chart API (pubblica, senza chiave) candele 1g per indici, azioni, ETF e materie prime. Indicatori e regole usano l'ultima candela giornaliera chiusa; prezzo e ora sono l'ultima quotazione disponibile. Nessun segnale e' un consiglio: solo fatti.

## Regole e motivi

- **R1 - trend rialzista con volume** (R1_TREND_UP, rialzista): prezzo sopra media 50, media 50 sopra media 200, RSI 14 tra 50 e 70, volume almeno 1,2 volte la media 20 precedenti.
- **R2 - ritorno sulla media 20 in trend rialzista** (R2_PULLBACK_UP, rialzista): prezzo sopra media 200, media 50 sopra media 200, prezzo sotto o sulla media 20, RSI 14 tra 35 e 55, volume almeno 0,8 volte la media 20 precedenti.
- **R3 - trend ribassista con volume** (R3_TREND_DOWN, ribassista): prezzo sotto media 50, media 50 sotto media 200, RSI 14 tra 30 e 50, volume almeno 1,2 volte la media 20 precedenti.

## Punteggio qualita'

punteggio = 25% forza del trend + 20% volume + 20% volatilita + 20% regime + 15% costo; ogni componente va da 0 a 100; se una componente non e' misurata il punteggio e' non misurato

## Esito storico per regola (ultimi 30, 60, 100 segnali, target +2% / -2%, 20 sedute)

- R1 - trend rialzista con volume: 30: target 21/30 (70.0%), guadagno medio 0.1992%, tempo medio 9.23 sedute; 60: target 43/60 (71.67%), guadagno medio -0.355%, tempo medio 8.52 sedute; 100: target 81/100 (81.0%), guadagno medio 0.4987%, tempo medio 7.5 sedute.
- R2 - ritorno sulla media 20 in trend rialzista: 30: target 9/30 (30.0%), guadagno medio -6.746%, tempo medio 15.57 sedute; 60: target 22/60 (36.67%), guadagno medio -6.6409%, tempo medio 13.75 sedute; 100: target 49/100 (49.0%), guadagno medio -5.3478%, tempo medio 11.46 sedute.
- R3 - trend ribassista con volume: 30: target 28/30 (93.33%), guadagno medio 1.1311%, tempo medio 6.37 sedute; 60: target 45/60 (75.0%), guadagno medio -1.2179%, tempo medio 9.07 sedute; 100: target 71/100 (71.0%), guadagno medio -1.7034%, tempo medio 9.07 sedute.

## Mercati

| Mercato | Prezzo e ora | Variazione | Segnale | Regola | Punteggio | Esito motore | Fonte |
|---|---|---|---|---|---|---|---|
| V | 428.21 @ 2026-12-18T21:00:03+00:00 | 0.0% | rialzista | R1_TREND_UP | 89.5 | ingresso valido | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| KO | 93.38 @ 2026-12-18T21:00:02+00:00 | 0.0% | rialzista | R2_PULLBACK_UP | 82.7 | ingresso valido | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| SP500 | 7301.33 @ 2026-12-18T21:40:32+00:00 | -0.0% | nessun segnale | nessuna | 80.6 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| JPM | 304.23 @ 2026-12-18T21:00:03+00:00 | -0.0% | nessun segnale | nessuna | 79.7 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| SPY | 727.39 @ 2026-12-18T21:00:00+00:00 | -0.0% | nessun segnale | nessuna | 79.4 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| DOW | 49574.63 @ 2026-12-18T21:40:41+00:00 | 0.0% | nessun segnale | nessuna | 79.3 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| IWM | 266.81 @ 2026-12-18T21:00:00+00:00 | 0.0% | ribassista | R3_TREND_DOWN | 76.4 | ingresso valido | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| NASDAQ | 24888.18 @ 2026-12-18T22:15:59+00:00 | 0.0% | nessun segnale | nessuna | 76.2 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| GOLD | 3677.9 @ 2026-12-18T21:59:56+00:00 | 0.0% | nessun segnale | nessuna | 75.5 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| GLD | 333.99 @ 2026-12-18T21:00:00+00:00 | 0.0% | nessun segnale | nessuna | 75.2 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| QQQ | 677.9 @ 2026-12-18T21:00:01+00:00 | -0.0% | nessun segnale | nessuna | 72.5 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| MSFT | 452.15 @ 2026-12-18T21:00:01+00:00 | 0.0% | rialzista | R2_PULLBACK_UP | 67.2 | ingresso valido | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| EFA | 97.66 @ 2026-12-18T21:00:00+00:00 | -0.0% | nessun segnale | nessuna | 65.8 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| NVDA | 141.22 @ 2026-12-18T21:00:01+00:00 | -0.0% | nessun segnale | nessuna | 58.5 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| META | 712.46 @ 2026-12-18T21:00:00+00:00 | -0.0% | rialzista | R1_TREND_UP | 57.0 | ingresso valido | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| ETH | 1558.8 @ 2026-12-19T12:43:57.010437+00:00 | 2.8992% | nessun segnale | nessuna | 56.7 | nessun segnale | Coinbase Exchange candele pubbliche 1g |
| SILVER | 43.139 @ 2026-12-18T21:59:56+00:00 | 0.9194% | nessun segnale | nessuna | 56.3 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| DAX | 25464.88 @ 2026-12-18T17:00:00+00:00 | -0.0% | nessun segnale | nessuna | 56.1 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| AAPL | 337.76 @ 2026-12-18T21:00:00+00:00 | -0.0% | rialzista | R2_PULLBACK_UP | 55.8 | scartato: Regola 4 - filtro di regime | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| SOL | 60.15 @ 2026-12-19T12:43:59.418825+00:00 | 4.2822% | nessun segnale | nessuna | 55.8 | nessun segnale | Coinbase Exchange candele pubbliche 1g |
| XRP | 0.7947 @ 2026-12-19T12:44:00.837535+00:00 | 3.1944% | nessun segnale | nessuna | 53.8 | nessun segnale | Coinbase Exchange candele pubbliche 1g |
| BNB | 454.25 @ 2026-12-19T12:43:11.199972+00:00 | 2.5464% | nessun segnale | nessuna | 52.7 | nessun segnale | Coinbase Exchange candele pubbliche 1g |
| OIL | 80.69 @ 2026-12-18T21:59:53+00:00 | -0.6892% | nessun segnale | nessuna | 51.2 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| BTC | 47082.57 @ 2026-12-19T12:43:55.813329+00:00 | 3.0329% | nessun segnale | nessuna | 51.1 | nessun segnale | Coinbase Exchange candele pubbliche 1g |
| FTSE | 10684.84 @ 2026-12-18T16:35:29+00:00 | 0.0004% | rialzista | R2_PULLBACK_UP | 49.9 | scartato: Regola 4 - filtro di regime | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| AMZN | 264.38 @ 2026-12-18T21:00:01+00:00 | -0.0% | rialzista | R1_TREND_UP | 49.7 | scartato: Regola 4 - filtro di regime | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| GOOGL | 282.49 @ 2026-12-18T21:00:02+00:00 | 0.0% | ribassista | R3_TREND_DOWN | 48.2 | scartato: Regola 4 - filtro di regime | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| TLT | 80.34 @ 2026-12-18T21:00:00+00:00 | 0.0% | nessun segnale | nessuna | 32.4 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| TSLA | 393.33 @ 2026-12-18T21:00:00+00:00 | 0.0% | rialzista | R1_TREND_UP | 31.7 | scartato: Regola 4 - filtro di regime | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |

## Motivi con numeri veri (tutti i mercati)

- **V**: RSI 54,3; prezzo +2,7% rispetto alla media 50; prezzo +19,2% rispetto alla media 200; media 50 sopra media 200; volume 2,05 volte la media 20
- **KO**: RSI 42,5; prezzo -2,0% rispetto alla media 20; prezzo +9,4% rispetto alla media 200; media 50 sopra media 200; volume 1,99 volte la media 20
- **SP500**: RSI 52,0; prezzo -1,9% rispetto alla media 50; prezzo -1,1% rispetto alla media 200; volume 1,61 volte la media 20; nessuna regola soddisfatta
- **JPM**: RSI 40,8; prezzo -6,8% rispetto alla media 50; prezzo -6,6% rispetto alla media 200; volume 1,71 volte la media 20; nessuna regola soddisfatta
- **SPY**: RSI 51,5; prezzo -2,0% rispetto alla media 50; prezzo -1,2% rispetto alla media 200; volume 1,64 volte la media 20; nessuna regola soddisfatta
- **DOW**: RSI 46,4; prezzo -3,0% rispetto alla media 50; prezzo -2,5% rispetto alla media 200; volume 1,80 volte la media 20; nessuna regola soddisfatta
- **IWM**: RSI 47,2; prezzo -2,3% rispetto alla media 50; prezzo -4,7% rispetto alla media 200; media 50 sotto media 200; volume 1,36 volte la media 20
- **NASDAQ**: RSI 55,7; prezzo -0,6% rispetto alla media 50; prezzo -1,5% rispetto alla media 200; volume 1,37 volte la media 20; nessuna regola soddisfatta
- **GOLD**: RSI 43,4; prezzo -5,5% rispetto alla media 50; prezzo -14,7% rispetto alla media 200; volume 0,68 volte la media 20; nessuna regola soddisfatta
- **GLD**: RSI 42,5; prezzo -6,1% rispetto alla media 50; prezzo -15,1% rispetto alla media 200; volume 0,91 volte la media 20; nessuna regola soddisfatta
- **QQQ**: RSI 56,2; prezzo -0,0% rispetto alla media 50; prezzo -1,3% rispetto alla media 200; volume 1,14 volte la media 20; nessuna regola soddisfatta
- **MSFT**: RSI 43,2; prezzo -2,3% rispetto alla media 20; prezzo +0,6% rispetto alla media 200; media 50 sopra media 200; volume 2,20 volte la media 20
- **EFA**: RSI 40,4; prezzo -3,9% rispetto alla media 50; prezzo -5,2% rispetto alla media 200; volume 1,00 volte la media 20; nessuna regola soddisfatta
- **NVDA**: RSI 46,1; prezzo -18,9% rispetto alla media 50; prezzo -29,0% rispetto alla media 200; volume 1,14 volte la media 20; nessuna regola soddisfatta
- **META**: RSI 64,8; prezzo +9,7% rispetto alla media 50; prezzo +13,4% rispetto alla media 200; media 50 sopra media 200; volume 1,25 volte la media 20
- **ETH**: RSI 46,4; prezzo -14,2% rispetto alla media 50; prezzo -25,8% rispetto alla media 200; volume 0,83 volte la media 20; nessuna regola soddisfatta
- **SILVER**: RSI 42,2; prezzo -12,8% rispetto alla media 50; prezzo -33,0% rispetto alla media 200; volume 0,03 volte la media 20; nessuna regola soddisfatta
- **DAX**: RSI 49,1; prezzo -0,7% rispetto alla media 50; prezzo +1,6% rispetto alla media 200; volume 2,29 volte la media 20; nessuna regola soddisfatta
- **AAPL**: RSI 45,4; prezzo -2,1% rispetto alla media 20; prezzo +8,7% rispetto alla media 200; media 50 sopra media 200; volume 3,31 volte la media 20
- **SOL**: RSI 37,7; prezzo -20,4% rispetto alla media 50; prezzo -32,3% rispetto alla media 200; volume 0,87 volte la media 20; nessuna regola soddisfatta
- **XRP**: RSI 36,7; prezzo -19,3% rispetto alla media 50; prezzo -34,1% rispetto alla media 200; volume 0,62 volte la media 20; nessuna regola soddisfatta
- **BNB**: RSI 33,5; prezzo -21,4% rispetto alla media 50; prezzo -30,1% rispetto alla media 200; volume 0,60 volte la media 20; nessuna regola soddisfatta
- **OIL**: RSI 45,2; prezzo -9,0% rispetto alla media 50; prezzo -9,4% rispetto alla media 200; volume 0,36 volte la media 20; nessuna regola soddisfatta
- **BTC**: RSI 33,4; prezzo -24,9% rispetto alla media 50; prezzo -33,8% rispetto alla media 200; volume 0,58 volte la media 20; nessuna regola soddisfatta
- **FTSE**: RSI 47,8; prezzo -0,5% rispetto alla media 20; prezzo +1,0% rispetto alla media 200; media 50 sopra media 200; volume 2,11 volte la media 20
- **AMZN**: RSI 57,1; prezzo +3,0% rispetto alla media 50; prezzo +5,9% rispetto alla media 200; media 50 sopra media 200; volume 2,06 volte la media 20
- **GOOGL**: RSI 49,4; prezzo -5,0% rispetto alla media 50; prezzo -15,5% rispetto alla media 200; media 50 sotto media 200; volume 1,56 volte la media 20
- **TLT**: RSI 44,8; prezzo -0,5% rispetto alla media 50; prezzo -3,6% rispetto alla media 200; volume 0,79 volte la media 20; nessuna regola soddisfatta
- **TSLA**: RSI 55,3; prezzo +3,1% rispetto alla media 50; prezzo +3,8% rispetto alla media 200; media 50 sopra media 200; volume 1,59 volte la media 20

## Come si calcola il punteggio

```
punteggio = 25% forza del trend + 20% volume + 20% volatilita + 20% regime + 15% costo; ogni componente va da 0 a 100; se una componente non e' misurata il punteggio e' non misurato
```

- forza del trend (trend, peso 25): ADX 14: 10 o meno = 0, 40 o piu' = 100, lineare in mezzo.
- volume (volume, peso 20): volume relativo: 0,5x = 0, 2,0x = 100, lineare in mezzo.
- volatilita' (volatility, peso 20): volatilita' annualizzata 20 sedute: 20% o meno = 100, 80% o piu' = 0.
- regime (regime, peso 20): in movimento = 100, instabile = 50, piatto = 0.
- costo (cost, peso 15): ATR% contro soglia costo: 1x soglia = 0, 3x soglia = 100.
