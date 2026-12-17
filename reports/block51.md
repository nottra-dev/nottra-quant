# Block 51 - Scanner largo: mercati, motivi, esito storico e punteggio

Generato: 2026-12-17T12:17:38.203418+00:00 (modo: cache).
Mercati: 29; ingressi validi: 2; scartati: 1; nessun segnale: 26; non misurato: 0; punteggio misurato per 29 mercati (medio 58.5).

Dati: Coinbase Exchange candele pubbliche 1g per le crypto; Yahoo Finance chart API (pubblica, senza chiave) candele 1g per indici, azioni, ETF e materie prime. Indicatori e regole usano l'ultima candela giornaliera chiusa; prezzo e ora sono l'ultima quotazione disponibile. Nessun segnale e' un consiglio: solo fatti.

## Regole e motivi

- **R1 - trend rialzista con volume** (R1_TREND_UP, rialzista): prezzo sopra media 50, media 50 sopra media 200, RSI 14 tra 50 e 70, volume almeno 1,2 volte la media 20 precedenti.
- **R2 - ritorno sulla media 20 in trend rialzista** (R2_PULLBACK_UP, rialzista): prezzo sopra media 200, media 50 sopra media 200, prezzo sotto o sulla media 20, RSI 14 tra 35 e 55, volume almeno 0,8 volte la media 20 precedenti.
- **R3 - trend ribassista con volume** (R3_TREND_DOWN, ribassista): prezzo sotto media 50, media 50 sotto media 200, RSI 14 tra 30 e 50, volume almeno 1,2 volte la media 20 precedenti.

## Punteggio qualita'

punteggio = 25% forza del trend + 20% volume + 20% volatilita + 20% regime + 15% costo; ogni componente va da 0 a 100; se una componente non e' misurata il punteggio e' non misurato

## Esito storico per regola (ultimi 30, 60, 100 segnali, target +2% / -2%, 20 sedute)

- R1 - trend rialzista con volume: 30: target 20/30 (66.67%), guadagno medio -0.579%, tempo medio 9.8 sedute; 60: target 43/60 (71.67%), guadagno medio -0.355%, tempo medio 8.62 sedute; 100: target 81/100 (81.0%), guadagno medio 0.4987%, tempo medio 7.54 sedute.
- R2 - ritorno sulla media 20 in trend rialzista: 30: target 5/30 (16.67%), guadagno medio -8.108%, tempo medio 17.37 sedute; 60: target 21/60 (35.0%), guadagno medio -6.8321%, tempo medio 13.7 sedute; 100: target 44/100 (44.0%), guadagno medio -6.3033%, tempo medio 12.24 sedute.
- R3 - trend ribassista con volume: 30: target 28/30 (93.33%), guadagno medio 1.1311%, tempo medio 6.47 sedute; 60: target 44/60 (73.33%), guadagno medio -1.5219%, tempo medio 9.4 sedute; 100: target 71/100 (71.0%), guadagno medio -1.7034%, tempo medio 9.06 sedute.

## Mercati

| Mercato | Prezzo e ora | Variazione | Segnale | Regola | Punteggio | Esito motore | Fonte |
|---|---|---|---|---|---|---|---|
| V | 418.96 @ 2026-12-16T21:00:02+00:00 | 0.0% | rialzista | R2_PULLBACK_UP | 77.0 | ingresso valido | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| JPM | 292.01 @ 2026-12-16T21:00:02+00:00 | -0.0% | nessun segnale | nessuna | 76.2 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| SP500 | 6974.08 @ 2026-12-16T21:36:38+00:00 | -0.0% | nessun segnale | nessuna | 74.7 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| IWM | 258.54 @ 2026-12-16T21:00:00+00:00 | -0.0% | nessun segnale | nessuna | 73.7 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| NASDAQ | 23448.498 @ 2026-12-16T22:15:59+00:00 | -0.0% | nessun segnale | nessuna | 73.6 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| SPY | 696.15 @ 2026-12-16T21:00:00+00:00 | -0.0% | nessun segnale | nessuna | 72.1 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| GLD | 335.09 @ 2026-12-16T21:00:00+00:00 | 0.0% | nessun segnale | nessuna | 71.6 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| QQQ | 638.94 @ 2026-12-16T21:00:00+00:00 | -0.0% | nessun segnale | nessuna | 71.4 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| KO | 93.14 @ 2026-12-16T21:00:02+00:00 | 0.0% | rialzista | R2_PULLBACK_UP | 71.1 | ingresso valido | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| DOW | 47916.42 @ 2026-12-16T21:36:46+00:00 | -0.0% | nessun segnale | nessuna | 69.6 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| EFA | 95.67 @ 2026-12-16T21:00:00+00:00 | 0.0% | nessun segnale | nessuna | 68.3 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| GOLD | 3693.8 @ 2026-12-17T11:12:46+00:00 | 1.5115% | nessun segnale | nessuna | 64.3 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| ETH | 1437.25 @ 2026-12-17T11:22:44.673009+00:00 | 5.7813% | nessun segnale | nessuna | 63.6 | nessun segnale | Coinbase Exchange candele pubbliche 1g |
| OIL | 79.78 @ 2026-12-17T11:12:51+00:00 | 1.8381% | nessun segnale | nessuna | 58.8 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| SILVER | 43.37 @ 2026-12-17T11:12:38+00:00 | 4.8066% | nessun segnale | nessuna | 56.5 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| BTC | 45721.88 @ 2026-12-17T11:22:43.017527+00:00 | 3.9551% | nessun segnale | nessuna | 55.7 | nessun segnale | Coinbase Exchange candele pubbliche 1g |
| NVDA | 123.28 @ 2026-12-16T21:00:00+00:00 | 0.0% | nessun segnale | nessuna | 55.7 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| SOL | 56.92 @ 2026-12-17T11:22:45.574620+00:00 | 5.1154% | nessun segnale | nessuna | 54.6 | nessun segnale | Coinbase Exchange candele pubbliche 1g |
| META | 677.91 @ 2026-12-16T21:00:01+00:00 | 0.0% | nessun segnale | nessuna | 53.1 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| XRP | 0.764 @ 2026-12-17T11:22:45.906873+00:00 | 4.2719% | nessun segnale | nessuna | 52.2 | nessun segnale | Coinbase Exchange candele pubbliche 1g |
| GOOGL | 266.0 @ 2026-12-16T21:00:01+00:00 | 0.0% | nessun segnale | nessuna | 52.1 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| BNB | 436.11 @ 2026-12-17T11:22:45.377277+00:00 | 1.4209% | nessun segnale | nessuna | 51.6 | nessun segnale | Coinbase Exchange candele pubbliche 1g |
| AAPL | 326.57 @ 2026-12-16T21:00:01+00:00 | -0.0% | nessun segnale | nessuna | 48.7 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| MSFT | 422.29 @ 2026-12-16T21:00:00+00:00 | -0.0% | nessun segnale | nessuna | 46.6 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| DAX | 25110.87 @ 2026-12-17T11:07:55+00:00 | 1.1582% | nessun segnale | nessuna | 44.7 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| FTSE | 10537.79 @ 2026-12-17T11:07:55+00:00 | 0.3924% | nessun segnale | nessuna | 39.9 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| TLT | 81.64 @ 2026-12-16T21:00:00+00:00 | 0.0% | nessun segnale | nessuna | 38.9 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| AMZN | 250.29 @ 2026-12-16T21:00:00+00:00 | 0.0% | rialzista | R2_PULLBACK_UP | 37.8 | scartato: Regola 4 - filtro di regime | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| TSLA | 363.56 @ 2026-12-16T21:00:01+00:00 | 0.0% | nessun segnale | nessuna | 21.6 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |

## Motivi con numeri veri (tutti i mercati)

- **V**: RSI 46,9; prezzo -1,2% rispetto alla media 20; prezzo +16,9% rispetto alla media 200; media 50 sopra media 200; volume 1,13 volte la media 20
- **JPM**: RSI 26,0; prezzo -10,9% rispetto alla media 50; prezzo -10,3% rispetto alla media 200; volume 1,35 volte la media 20; nessuna regola soddisfatta
- **SP500**: RSI 36,2; prezzo -6,5% rispetto alla media 50; prezzo -5,4% rispetto alla media 200; volume 1,12 volte la media 20; nessuna regola soddisfatta
- **IWM**: RSI 35,7; prezzo -5,5% rispetto alla media 50; prezzo -7,7% rispetto alla media 200; volume 1,08 volte la media 20; nessuna regola soddisfatta
- **NASDAQ**: RSI 41,7; prezzo -6,7% rispetto alla media 50; prezzo -7,1% rispetto alla media 200; volume 1,01 volte la media 20; nessuna regola soddisfatta
- **SPY**: RSI 36,1; prezzo -6,4% rispetto alla media 50; prezzo -5,3% rispetto alla media 200; volume 1,06 volte la media 20; nessuna regola soddisfatta
- **GLD**: RSI 42,6; prezzo -6,2% rispetto alla media 50; prezzo -15,1% rispetto alla media 200; volume 0,76 volte la media 20; nessuna regola soddisfatta
- **QQQ**: RSI 44,1; prezzo -6,2% rispetto alla media 50; prezzo -6,9% rispetto alla media 200; volume 0,89 volte la media 20; nessuna regola soddisfatta
- **KO**: RSI 40,3; prezzo -2,6% rispetto alla media 20; prezzo +9,3% rispetto alla media 200; media 50 sopra media 200; volume 0,97 volte la media 20
- **DOW**: RSI 31,4; prezzo -6,4% rispetto alla media 50; prezzo -5,7% rispetto alla media 200; volume 1,08 volte la media 20; nessuna regola soddisfatta
- **EFA**: RSI 29,8; prezzo -6,1% rispetto alla media 50; prezzo -7,1% rispetto alla media 200; volume 1,17 volte la media 20; nessuna regola soddisfatta
- **GOLD**: RSI 39,2; prezzo -7,0% rispetto alla media 50; prezzo -15,9% rispetto alla media 200; volume 0,57 volte la media 20; nessuna regola soddisfatta
- **ETH**: RSI 29,6; prezzo -24,5% rispetto alla media 50; prezzo -33,6% rispetto alla media 200; volume 1,16 volte la media 20; nessuna regola soddisfatta
- **OIL**: RSI 37,9; prezzo -12,6% rispetto alla media 50; prezzo -12,6% rispetto alla media 200; volume 0,90 volte la media 20; nessuna regola soddisfatta
- **SILVER**: RSI 36,7; prezzo -16,7% rispetto alla media 50; prezzo -35,5% rispetto alla media 200; volume 0,12 volte la media 20; nessuna regola soddisfatta
- **BTC**: RSI 27,3; prezzo -29,3% rispetto alla media 50; prezzo -36,5% rispetto alla media 200; volume 0,92 volte la media 20; nessuna regola soddisfatta
- **NVDA**: RSI 33,0; prezzo -30,7% rispetto alla media 50; prezzo -38,2% rispetto alla media 200; volume 0,93 volte la media 20; nessuna regola soddisfatta
- **SOL**: RSI 28,0; prezzo -27,0% rispetto alla media 50; prezzo -36,6% rispetto alla media 200; volume 0,74 volte la media 20; nessuna regola soddisfatta
- **META**: RSI 58,5; prezzo +4,3% rispetto alla media 50; prezzo +8,0% rispetto alla media 200; volume 0,87 volte la media 20; nessuna regola soddisfatta
- **XRP**: RSI 27,7; prezzo -24,9% rispetto alla media 50; prezzo -37,6% rispetto alla media 200; volume 0,68 volte la media 20; nessuna regola soddisfatta
- **GOOGL**: RSI 37,1; prezzo -11,4% rispetto alla media 50; prezzo -20,5% rispetto alla media 200; volume 0,92 volte la media 20; nessuna regola soddisfatta
- **BNB**: RSI 27,5; prezzo -25,3% rispetto alla media 50; prezzo -32,4% rispetto alla media 200; volume 0,44 volte la media 20; nessuna regola soddisfatta
- **AAPL**: RSI 32,4; prezzo -5,5% rispetto alla media 50; prezzo +5,4% rispetto alla media 200; volume 1,32 volte la media 20; nessuna regola soddisfatta
- **MSFT**: RSI 27,8; prezzo -16,4% rispetto alla media 50; prezzo -6,0% rispetto alla media 200; volume 1,12 volte la media 20; nessuna regola soddisfatta
- **DAX**: RSI 37,8; prezzo -3,2% rispetto alla media 50; prezzo -0,9% rispetto alla media 200; volume 1,03 volte la media 20; nessuna regola soddisfatta
- **FTSE**: RSI 37,2; prezzo -2,1% rispetto alla media 50; prezzo -0,7% rispetto alla media 200; volume 1,10 volte la media 20; nessuna regola soddisfatta
- **TLT**: RSI 55,0; prezzo +1,3% rispetto alla media 50; prezzo -2,1% rispetto alla media 200; volume 1,20 volte la media 20; nessuna regola soddisfatta
- **AMZN**: RSI 45,1; prezzo -1,9% rispetto alla media 20; prezzo +0,4% rispetto alla media 200; media 50 sopra media 200; volume 1,16 volte la media 20
- **TSLA**: RSI 44,5; prezzo -4,6% rispetto alla media 50; prezzo -4,1% rispetto alla media 200; volume 0,76 volte la media 20; nessuna regola soddisfatta

## Come si calcola il punteggio

```
punteggio = 25% forza del trend + 20% volume + 20% volatilita + 20% regime + 15% costo; ogni componente va da 0 a 100; se una componente non e' misurata il punteggio e' non misurato
```

- forza del trend (trend, peso 25): ADX 14: 10 o meno = 0, 40 o piu' = 100, lineare in mezzo.
- volume (volume, peso 20): volume relativo: 0,5x = 0, 2,0x = 100, lineare in mezzo.
- volatilita' (volatility, peso 20): volatilita' annualizzata 20 sedute: 20% o meno = 100, 80% o piu' = 0.
- regime (regime, peso 20): in movimento = 100, instabile = 50, piatto = 0.
- costo (cost, peso 15): ATR% contro soglia costo: 1x soglia = 0, 3x soglia = 100.
