# Block 51 - Scanner largo: mercati, motivi, esito storico e punteggio

Generato: 2026-12-15T17:39:21.372372+00:00 (modo: rete).
Mercati: 29; ingressi validi: 2; scartati: 3; nessun segnale: 24; non misurato: 0; punteggio misurato per 29 mercati (medio 57.4).

Dati: Coinbase Exchange candele pubbliche 1g per le crypto; Yahoo Finance chart API (pubblica, senza chiave) candele 1g per indici, azioni, ETF e materie prime. Indicatori e regole usano l'ultima candela giornaliera chiusa; prezzo e ora sono l'ultima quotazione disponibile. Nessun segnale e' un consiglio: solo fatti.

## Regole e motivi

- **R1 - trend rialzista con volume** (R1_TREND_UP, rialzista): prezzo sopra media 50, media 50 sopra media 200, RSI 14 tra 50 e 70, volume almeno 1,2 volte la media 20 precedenti.
- **R2 - ritorno sulla media 20 in trend rialzista** (R2_PULLBACK_UP, rialzista): prezzo sopra media 200, media 50 sopra media 200, prezzo sotto o sulla media 20, RSI 14 tra 35 e 55, volume almeno 0,8 volte la media 20 precedenti.
- **R3 - trend ribassista con volume** (R3_TREND_DOWN, ribassista): prezzo sotto media 50, media 50 sotto media 200, RSI 14 tra 30 e 50, volume almeno 1,2 volte la media 20 precedenti.

## Punteggio qualita'

punteggio = 25% forza del trend + 20% volume + 20% volatilita + 20% regime + 15% costo; ogni componente va da 0 a 100; se una componente non e' misurata il punteggio e' non misurato

## Esito storico per regola (ultimi 30, 60, 100 segnali, target +2% / -2%, 20 sedute)

- R1 - trend rialzista con volume: 30: target 20/30 (66.67%), guadagno medio -0.579%, tempo medio 9.8 sedute; 60: target 43/60 (71.67%), guadagno medio -0.355%, tempo medio 8.62 sedute; 100: target 81/100 (81.0%), guadagno medio 0.4987%, tempo medio 7.54 sedute.
- R2 - ritorno sulla media 20 in trend rialzista: 30: target 9/30 (30.0%), guadagno medio -8.0077%, tempo medio 14.47 sedute; 60: target 28/60 (46.67%), guadagno medio -5.7474%, tempo medio 11.32 sedute; 100: target 47/100 (47.0%), guadagno medio -6.1581%, tempo medio 11.66 sedute.
- R3 - trend ribassista con volume: 30: target 28/30 (93.33%), guadagno medio 1.1311%, tempo medio 6.6 sedute; 60: target 44/60 (73.33%), guadagno medio -1.5219%, tempo medio 9.53 sedute; 100: target 71/100 (71.0%), guadagno medio -1.7034%, tempo medio 9.08 sedute.

## Mercati

| Mercato | Prezzo e ora | Variazione | Segnale | Regola | Punteggio | Esito motore | Fonte |
|---|---|---|---|---|---|---|---|
| V | 419.48 @ 2026-12-15T17:39:55+00:00 | -2.1484% | rialzista | R1_TREND_UP | 79.7 | ingresso valido | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| KO | 93.11 @ 2026-12-15T17:39:59+00:00 | -0.3425% | rialzista | R2_PULLBACK_UP | 74.2 | ingresso valido | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| IWM | 258.43 @ 2026-12-15T17:39:46+00:00 | -0.9543% | nessun segnale | nessuna | 73.8 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| JPM | 289.72 @ 2026-12-15T17:40:00+00:00 | -1.4859% | nessun segnale | nessuna | 71.9 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| SP500 | 6933.25 @ 2026-12-15T17:39:43+00:00 | -0.7349% | nessun segnale | nessuna | 71.7 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| NASDAQ | 23285.281 @ 2026-12-15T17:39:42+00:00 | -0.1007% | nessun segnale | nessuna | 71.2 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| QQQ | 632.05 @ 2026-12-15T17:39:46+00:00 | 0.0396% | nessun segnale | nessuna | 68.2 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| GLD | 339.725 @ 2026-12-15T17:39:33+00:00 | 1.3016% | nessun segnale | nessuna | 67.4 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| SPY | 692.485 @ 2026-12-15T17:39:46+00:00 | -0.709% | nessun segnale | nessuna | 67.4 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| OIL | 75.78 @ 2026-12-15T17:29:40+00:00 | -2.2446% | nessun segnale | nessuna | 66.1 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| GOLD | 3725.1 @ 2026-12-15T17:29:30+00:00 | 0.9622% | nessun segnale | nessuna | 65.0 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| EFA | 96.22 @ 2026-12-15T17:39:23+00:00 | -1.3432% | nessun segnale | nessuna | 64.8 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| DOW | 47843.47 @ 2026-12-15T17:39:44+00:00 | -1.3528% | nessun segnale | nessuna | 64.5 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| ETH | 1388.46 @ 2026-12-15T17:39:23.044758+00:00 | 0.3629% | nessun segnale | nessuna | 59.8 | nessun segnale | Coinbase Exchange candele pubbliche 1g |
| SILVER | 43.145 @ 2026-12-15T17:29:27+00:00 | 3.3908% | nessun segnale | nessuna | 56.6 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| SOL | 55.45 @ 2026-12-15T17:39:26.521790+00:00 | -0.6806% | nessun segnale | nessuna | 55.7 | nessun segnale | Coinbase Exchange candele pubbliche 1g |
| META | 668.56 @ 2026-12-15T17:39:54+00:00 | 1.4291% | nessun segnale | nessuna | 55.4 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| BNB | 432.15 @ 2026-12-15T17:39:07.423475+00:00 | -0.6118% | nessun segnale | nessuna | 54.0 | nessun segnale | Coinbase Exchange candele pubbliche 1g |
| XRP | 0.7443 @ 2026-12-15T17:39:33.363467+00:00 | -0.161% | nessun segnale | nessuna | 51.8 | nessun segnale | Coinbase Exchange candele pubbliche 1g |
| NVDA | 120.578 @ 2026-12-15T17:39:54+00:00 | -2.4608% | nessun segnale | nessuna | 51.6 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| GOOGL | 264.51 @ 2026-12-15T17:39:55+00:00 | -0.7802% | nessun segnale | nessuna | 51.3 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| BTC | 44878.43 @ 2026-12-15T17:39:21.758333+00:00 | -1.8032% | nessun segnale | nessuna | 50.8 | nessun segnale | Coinbase Exchange candele pubbliche 1g |
| AAPL | 328.81 @ 2026-12-15T17:39:52+00:00 | -1.1603% | rialzista | R2_PULLBACK_UP | 47.1 | scartato: Regola 4 - filtro di regime | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| MSFT | 423.38 @ 2026-12-15T17:39:52+00:00 | -1.1233% | nessun segnale | nessuna | 44.0 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| DAX | 25141.77 @ 2026-12-15T17:00:00+00:00 | -0.854% | rialzista | R2_PULLBACK_UP | 43.6 | scartato: Regola 4 - filtro di regime | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| FTSE | 10604.86 @ 2026-12-15T16:35:30+00:00 | -1.4208% | nessun segnale | nessuna | 39.0 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| TLT | 82.245 @ 2026-12-15T17:39:43+00:00 | -0.1154% | nessun segnale | nessuna | 34.9 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| AMZN | 253.65 @ 2026-12-15T17:39:55+00:00 | 0.1461% | rialzista | R2_PULLBACK_UP | 33.7 | scartato: Regola 4 - filtro di regime | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |
| TSLA | 368.93 @ 2026-12-15T17:39:58+00:00 | 1.7541% | nessun segnale | nessuna | 28.1 | nessun segnale | Yahoo Finance chart API (pubblica, senza chiave) candele 1g |

## Motivi con numeri veri (tutti i mercati)

- **V**: RSI 54,9; prezzo +3,8% rispetto alla media 50; prezzo +20,0% rispetto alla media 200; media 50 sopra media 200; volume 1,28 volte la media 20
- **KO**: RSI 41,4; prezzo -2,9% rispetto alla media 20; prezzo +9,8% rispetto alla media 200; media 50 sopra media 200; volume 1,00 volte la media 20
- **IWM**: RSI 36,2; prezzo -5,0% rispetto alla media 50; prezzo -6,8% rispetto alla media 200; volume 1,17 volte la media 20; nessuna regola soddisfatta
- **JPM**: RSI 25,4; prezzo -10,7% rispetto alla media 50; prezzo -9,7% rispetto alla media 200; volume 1,90 volte la media 20; nessuna regola soddisfatta
- **SP500**: RSI 34,0; prezzo -6,8% rispetto alla media 50; prezzo -5,3% rispetto alla media 200; volume 1,04 volte la media 20; nessuna regola soddisfatta
- **NASDAQ**: RSI 39,0; prezzo -7,9% rispetto alla media 50; prezzo -7,7% rispetto alla media 200; volume 0,90 volte la media 20; nessuna regola soddisfatta
- **QQQ**: RSI 40,7; prezzo -7,9% rispetto alla media 50; prezzo -7,9% rispetto alla media 200; volume 0,69 volte la media 20; nessuna regola soddisfatta
- **GLD**: RSI 42,1; prezzo -6,6% rispetto alla media 50; prezzo -15,4% rispetto alla media 200; volume 0,58 volte la media 20; nessuna regola soddisfatta
- **SPY**: RSI 34,1; prezzo -6,7% rispetto alla media 50; prezzo -5,2% rispetto alla media 200; volume 0,85 volte la media 20; nessuna regola soddisfatta
- **OIL**: RSI 33,5; prezzo -14,0% rispetto alla media 50; prezzo -13,5% rispetto alla media 200; volume 1,38 volte la media 20; nessuna regola soddisfatta
- **GOLD**: RSI 41,3; prezzo -6,1% rispetto alla media 50; prezzo -15,0% rispetto alla media 200; volume 0,71 volte la media 20; nessuna regola soddisfatta
- **EFA**: RSI 34,8; prezzo -4,6% rispetto alla media 50; prezzo -5,4% rispetto alla media 200; volume 1,10 volte la media 20; nessuna regola soddisfatta
- **DOW**: RSI 33,0; prezzo -5,5% rispetto alla media 50; prezzo -4,6% rispetto alla media 200; volume 0,83 volte la media 20; nessuna regola soddisfatta
- **ETH**: RSI 31,0; prezzo -24,7% rispetto alla media 50; prezzo -32,6% rispetto alla media 200; volume 0,88 volte la media 20; nessuna regola soddisfatta
- **SILVER**: RSI 35,7; prezzo -17,3% rispetto alla media 50; prezzo -35,4% rispetto alla media 200; volume 0,10 volte la media 20; nessuna regola soddisfatta
- **SOL**: RSI 29,9; prezzo -26,6% rispetto alla media 50; prezzo -34,9% rispetto alla media 200; volume 0,81 volte la media 20; nessuna regola soddisfatta
- **META**: RSI 54,5; prezzo +0,9% rispetto alla media 50; prezzo +5,0% rispetto alla media 200; volume 1,07 volte la media 20; nessuna regola soddisfatta
- **BNB**: RSI 28,3; prezzo -26,0% rispetto alla media 50; prezzo -31,9% rispetto alla media 200; volume 0,68 volte la media 20; nessuna regola soddisfatta
- **XRP**: RSI 29,0; prezzo -25,3% rispetto alla media 50; prezzo -36,8% rispetto alla media 200; volume 0,64 volte la media 20; nessuna regola soddisfatta
- **NVDA**: RSI 31,1; prezzo -32,3% rispetto alla media 50; prezzo -38,2% rispetto alla media 200; volume 0,62 volte la media 20; nessuna regola soddisfatta
- **GOOGL**: RSI 36,0; prezzo -12,2% rispetto alla media 50; prezzo -20,4% rispetto alla media 200; volume 0,89 volte la media 20; nessuna regola soddisfatta
- **BTC**: RSI 29,6; prezzo -28,2% rispetto alla media 50; prezzo -34,3% rispetto alla media 200; volume 0,56 volte la media 20; nessuna regola soddisfatta
- **AAPL**: RSI 36,3; prezzo -4,7% rispetto alla media 20; prezzo +7,6% rispetto alla media 200; media 50 sopra media 200; volume 1,11 volte la media 20
- **MSFT**: RSI 29,1; prezzo -15,9% rispetto alla media 50; prezzo -4,6% rispetto alla media 200; volume 0,98 volte la media 20; nessuna regola soddisfatta
- **DAX**: RSI 45,1; prezzo -0,6% rispetto alla media 20; prezzo +1,3% rispetto alla media 200; media 50 sopra media 200; volume 0,96 volte la media 20
- **FTSE**: RSI 49,0; prezzo +0,3% rispetto alla media 50; prezzo +1,8% rispetto alla media 200; volume 1,03 volte la media 20; nessuna regola soddisfatta
- **TLT**: RSI 61,9; prezzo +2,4% rispetto alla media 50; prezzo -1,4% rispetto alla media 200; volume 0,91 volte la media 20; nessuna regola soddisfatta
- **AMZN**: RSI 47,5; prezzo -1,0% rispetto alla media 20; prezzo +1,8% rispetto alla media 200; media 50 sopra media 200; volume 0,89 volte la media 20
- **TSLA**: RSI 44,0; prezzo -5,1% rispetto alla media 50; prezzo -4,5% rispetto alla media 200; volume 1,25 volte la media 20; nessuna regola soddisfatta

## Come si calcola il punteggio

```
punteggio = 25% forza del trend + 20% volume + 20% volatilita + 20% regime + 15% costo; ogni componente va da 0 a 100; se una componente non e' misurata il punteggio e' non misurato
```

- forza del trend (trend, peso 25): ADX 14: 10 o meno = 0, 40 o piu' = 100, lineare in mezzo.
- volume (volume, peso 20): volume relativo: 0,5x = 0, 2,0x = 100, lineare in mezzo.
- volatilita' (volatility, peso 20): volatilita' annualizzata 20 sedute: 20% o meno = 100, 80% o piu' = 0.
- regime (regime, peso 20): in movimento = 100, instabile = 50, piatto = 0.
- costo (cost, peso 15): ATR% contro soglia costo: 1x soglia = 0, 3x soglia = 100.
