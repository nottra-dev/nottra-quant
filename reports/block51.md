# Block 51 - Scanner largo: mercati, motivi, esito storico e punteggio

Generato: 2026-12-16T17:39:50.717035+00:00 (modo: rete).
Mercati: 29; ingressi validi: 1; scartati: 3; nessun segnale: 25; non misurato: 0; punteggio misurato per 29 mercati (medio 58.7).

Dati: Coinbase Exchange candele pubbliche 1g per le crypto; Yahoo Finance chart API (pubblica, senza chiave) candele 1g per indici, azioni, ETF e materie prime. Indicatori e regole usano l'ultima candela giornaliera chiusa; prezzo e ora sono l'ultima quotazione disponibile. Nessun segnale e' un consiglio: solo fatti.

## Regole e motivi

- **R1 - trend rialzista con volume** (R1_TREND_UP, rialzista): prezzo sopra media 50, media 50 sopra media 200, RSI 14 tra 50 e 70, volume almeno 1,2 volte la media 20 precedenti.
- **R2 - ritorno sulla media 20 in trend rialzista** (R2_PULLBACK_UP, rialzista): prezzo sopra media 200, media 50 sopra media 200, prezzo sotto o sulla media 20, RSI 14 tra 35 e 55, volume almeno 0,8 volte la media 20 precedenti.
- **R3 - trend ribassista con volume** (R3_TREND_DOWN, ribassista): prezzo sotto media 50, media 50 sotto media 200, RSI 14 tra 30 e 50, volume almeno 1,2 volte la media 20 precedenti.

## Punteggio qualita'

punteggio = 25% forza del trend + 20% volume + 20% volatilita + 20% regime + 15% costo; ogni componente va da 0 a 100; se una componente non e' misurata il punteggio e' non misurato

## Esito storico per regola (ultimi 30, 60, 100 segnali, target +2% / -2%, 20 sedute)

- R1 - trend rialzista con volume: 30: target 20/30 (66.67%), guadagno medio -0.579%, tempo medio 9.8 sedute; 60: target 43/60 (71.67%), guadagno medio -0.355%, tempo medio 8.62 sedute; 100: target 81/100 (81.0%), guadagno medio 0.4987%, tempo medio 7.54 sedute.
- R2 - ritorno sulla media 20 in trend rialzista: 30: target 8/30 (26.67%), guadagno medio -7.2412%, tempo medio 15.4 sedute; 60: target 24/60 (40.0%), guadagno medio -6.3987%, tempo medio 12.7 sedute; 100: target 42/100 (42.0%), guadagno medio -6.7996%, tempo medio 12.56 sedute.
- R3 - trend ribassista con volume: 30: target 28/30 (93.33%), guadagno medio 1.1311%, tempo medio 6.6 sedute; 60: target 44/60 (73.33%), guadagno medio -1.5219%, tempo medio 9.53 sedute; 100: target 71/100 (71.0%), guadagno medio -1.7034%, tempo medio 9.08 sedute.

## Mercati

| Mercato | Prezzo e ora | Variazione | Segnale | Regola | Punteggio | Esito motore | Fonte |
|---|---|---|---|---|---|---|---|
| JPM | 290.03 @ 2026-12-16T17:40:06+00:00 | -0.1309% | nessun segnale | nessuna | 82.4 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| V | 420.725 @ 2026-12-16T17:40:06+00:00 | 0.8788% | rialzista | R2_PULLBACK_UP | 81.1 | ingresso valido | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| SPY | 693.01 @ 2026-12-16T17:40:01+00:00 | 0.6448% | nessun segnale | nessuna | 74.3 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| GOLD | 3642.3 @ 2026-12-16T17:29:55+00:00 | -2.5628% | nessun segnale | nessuna | 74.1 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| SP500 | 6938.62 @ 2026-12-16T17:39:57+00:00 | 0.6551% | nessun segnale | nessuna | 73.9 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| NASDAQ | 23263.01 @ 2026-12-16T17:39:55+00:00 | 0.6776% | nessun segnale | nessuna | 73.7 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| IWM | 257.455 @ 2026-12-16T17:40:03+00:00 | 0.3449% | nessun segnale | nessuna | 71.9 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| QQQ | 633.4 @ 2026-12-16T17:40:02+00:00 | 1.0965% | nessun segnale | nessuna | 70.1 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| KO | 93.31 @ 2026-12-16T17:40:07+00:00 | -0.0214% | nessun segnale | nessuna | 69.5 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| GLD | 332.01 @ 2026-12-16T17:40:04+00:00 | -2.0995% | nessun segnale | nessuna | 68.9 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| DOW | 47864.86 @ 2026-12-16T17:39:59+00:00 | 0.3172% | nessun segnale | nessuna | 67.8 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| EFA | 95.33 @ 2026-12-16T17:40:02+00:00 | -0.5114% | nessun segnale | nessuna | 67.5 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| OIL | 78.13 @ 2026-12-16T17:29:57+00:00 | 2.6945% | nessun segnale | nessuna | 60.0 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| BNB | 418.35 @ 2026-12-16T17:39:50.118233+00:00 | -2.7523% | nessun segnale | nessuna | 59.3 | nessun segnale | Coinbase Exchange candele pubbliche 1g |
| ETH | 1314.07 @ 2026-12-16T17:39:52.381399+00:00 | -4.7112% | nessun segnale | nessuna | 58.2 | nessun segnale | Coinbase Exchange candele pubbliche 1g |
| SILVER | 41.865 @ 2026-12-16T17:29:55+00:00 | -2.499% | nessun segnale | nessuna | 56.8 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| BTC | 42834.05 @ 2026-12-16T17:39:51.588768+00:00 | -3.1732% | nessun segnale | nessuna | 55.8 | nessun segnale | Coinbase Exchange candele pubbliche 1g |
| NVDA | 120.0 @ 2026-12-16T17:40:06+00:00 | 0.6543% | nessun segnale | nessuna | 55.2 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| SOL | 53.36 @ 2026-12-16T17:39:53.424619+00:00 | -2.681% | nessun segnale | nessuna | 53.6 | nessun segnale | Coinbase Exchange candele pubbliche 1g |
| META | 667.44 @ 2026-12-16T17:40:08+00:00 | 1.4778% | nessun segnale | nessuna | 52.5 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| XRP | 0.7167 @ 2026-12-16T17:39:54.475182+00:00 | -3.2271% | nessun segnale | nessuna | 51.9 | nessun segnale | Coinbase Exchange candele pubbliche 1g |
| GOOGL | 263.03 @ 2026-12-16T17:40:07+00:00 | 0.1752% | nessun segnale | nessuna | 50.8 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| FTSE | 10496.61 @ 2026-12-16T16:35:30+00:00 | -1.0211% | rialzista | R2_PULLBACK_UP | 46.8 | scartato: Regola 4 - filtro di regime | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| MSFT | 424.41 @ 2026-12-16T17:40:04+00:00 | 0.5044% | nessun segnale | nessuna | 46.5 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| DAX | 24823.37 @ 2026-12-16T17:00:00+00:00 | -1.2664% | rialzista | R2_PULLBACK_UP | 45.3 | scartato: Regola 4 - filtro di regime | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| AAPL | 325.15 @ 2026-12-16T17:40:05+00:00 | -0.7721% | nessun segnale | nessuna | 44.0 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| TLT | 81.355 @ 2026-12-16T17:40:03+00:00 | -1.1843% | nessun segnale | nessuna | 34.1 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| AMZN | 248.73 @ 2026-12-16T17:40:06+00:00 | -0.853% | rialzista | R2_PULLBACK_UP | 34.0 | scartato: Regola 4 - filtro di regime | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| TSLA | 361.75 @ 2026-12-16T17:40:08+00:00 | -1.2098% | nessun segnale | nessuna | 23.5 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |

## Motivi con numeri veri (tutti i mercati)

- **JPM**: RSI 23,7; prezzo -11,6% rispetto alla media 50; prezzo -10,8% rispetto alla media 200; volume 1,83 volte la media 20; nessuna regola soddisfatta
- **V**: RSI 45,2; prezzo -1,6% rispetto alla media 20; prezzo +16,6% rispetto alla media 200; media 50 sopra media 200; volume 1,46 volte la media 20
- **SPY**: RSI 31,3; prezzo -7,7% rispetto alla media 50; prezzo -6,4% rispetto alla media 200; volume 1,24 volte la media 20; nessuna regola soddisfatta
- **GOLD**: RSI 45,6; prezzo -4,7% rispetto alla media 50; prezzo -13,7% rispetto alla media 200; volume 0,54 volte la media 20; nessuna regola soddisfatta
- **SP500**: RSI 31,1; prezzo -7,8% rispetto alla media 50; prezzo -6,5% rispetto alla media 200; volume 1,07 volte la media 20; nessuna regola soddisfatta
- **NASDAQ**: RSI 37,4; prezzo -8,4% rispetto alla media 50; prezzo -8,5% rispetto alla media 200; volume 1,01 volte la media 20; nessuna regola soddisfatta
- **IWM**: RSI 32,5; prezzo -6,4% rispetto alla media 50; prezzo -8,4% rispetto alla media 200; volume 0,96 volte la media 20; nessuna regola soddisfatta
- **QQQ**: RSI 39,3; prezzo -8,4% rispetto alla media 50; prezzo -8,7% rispetto alla media 200; volume 0,76 volte la media 20; nessuna regola soddisfatta
- **KO**: RSI 41,0; prezzo -1,1% rispetto alla media 50; prezzo +9,6% rispetto alla media 200; volume 0,77 volte la media 20; nessuna regola soddisfatta
- **GLD**: RSI 45,0; prezzo -5,3% rispetto alla media 50; prezzo -14,2% rispetto alla media 200; volume 0,60 volte la media 20; nessuna regola soddisfatta
- **DOW**: RSI 29,3; prezzo -6,9% rispetto alla media 50; prezzo -6,1% rispetto alla media 200; volume 0,95 volte la media 20; nessuna regola soddisfatta
- **EFA**: RSI 30,2; prezzo -6,1% rispetto alla media 50; prezzo -7,0% rispetto alla media 200; volume 1,14 volte la media 20; nessuna regola soddisfatta
- **OIL**: RSI 31,4; prezzo -15,3% rispetto alla media 50; prezzo -15,1% rispetto alla media 200; volume 0,90 volte la media 20; nessuna regola soddisfatta
- **BNB**: RSI 27,6; prezzo -26,0% rispetto alla media 50; prezzo -32,5% rispetto alla media 200; volume 1,07 volte la media 20; nessuna regola soddisfatta
- **ETH**: RSI 30,8; prezzo -24,2% rispetto alla media 50; prezzo -32,7% rispetto alla media 200; volume 0,76 volte la media 20; nessuna regola soddisfatta
- **SILVER**: RSI 40,4; prezzo -14,3% rispetto alla media 50; prezzo -33,3% rispetto alla media 200; volume 0,07 volte la media 20; nessuna regola soddisfatta
- **BTC**: RSI 27,7; prezzo -29,7% rispetto alla media 50; prezzo -36,3% rispetto alla media 200; volume 0,93 volte la media 20; nessuna regola soddisfatta
- **NVDA**: RSI 29,4; prezzo -33,9% rispetto alla media 50; prezzo -40,3% rispetto alla media 200; volume 0,89 volte la media 20; nessuna regola soddisfatta
- **SOL**: RSI 28,7; prezzo -27,0% rispetto alla media 50; prezzo -36,0% rispetto alla media 200; volume 0,70 volte la media 20; nessuna regola soddisfatta
- **META**: RSI 54,1; prezzo +1,0% rispetto alla media 50; prezzo +4,8% rispetto alla media 200; volume 0,78 volte la media 20; nessuna regola soddisfatta
- **XRP**: RSI 28,5; prezzo -25,0% rispetto alla media 50; prezzo -37,1% rispetto alla media 200; volume 0,70 volte la media 20; nessuna regola soddisfatta
- **GOOGL**: RSI 34,1; prezzo -13,0% rispetto alla media 50; prezzo -21,5% rispetto alla media 200; volume 0,79 volte la media 20; nessuna regola soddisfatta
- **FTSE**: RSI 41,5; prezzo -1,0% rispetto alla media 20; prezzo +0,3% rispetto alla media 200; media 50 sopra media 200; volume 1,58 volte la media 20
- **MSFT**: RSI 27,8; prezzo -16,7% rispetto alla media 50; prezzo -5,9% rispetto alla media 200; volume 1,13 volte la media 20; nessuna regola soddisfatta
- **DAX**: RSI 41,9; prezzo -1,2% rispetto alla media 20; prezzo +0,4% rispetto alla media 200; media 50 sopra media 200; volume 1,07 volte la media 20
- **AAPL**: RSI 33,1; prezzo -5,3% rispetto alla media 50; prezzo +5,8% rispetto alla media 200; volume 0,94 volte la media 20; nessuna regola soddisfatta
- **TLT**: RSI 61,8; prezzo +2,2% rispetto alla media 50; prezzo -1,4% rispetto alla media 200; volume 0,84 volte la media 20; nessuna regola soddisfatta
- **AMZN**: RSI 45,5; prezzo -1,8% rispetto alla media 20; prezzo +0,7% rispetto alla media 200; media 50 sopra media 200; volume 0,86 volte la media 20
- **TSLA**: RSI 45,4; prezzo -4,0% rispetto alla media 50; prezzo -3,5% rispetto alla media 200; volume 0,87 volte la media 20; nessuna regola soddisfatta

## Come si calcola il punteggio

```
punteggio = 25% forza del trend + 20% volume + 20% volatilita + 20% regime + 15% costo; ogni componente va da 0 a 100; se una componente non e' misurata il punteggio e' non misurato
```

- forza del trend (trend, peso 25): ADX 14: 10 o meno = 0, 40 o piu' = 100, lineare in mezzo.
- volume (volume, peso 20): volume relativo: 0,5x = 0, 2,0x = 100, lineare in mezzo.
- volatilita' (volatility, peso 20): volatilita' annualizzata 20 sedute: 20% o meno = 100, 80% o piu' = 0.
- regime (regime, peso 20): in movimento = 100, instabile = 50, piatto = 0.
- costo (cost, peso 15): ATR% contro soglia costo: 1x soglia = 0, 3x soglia = 100.
