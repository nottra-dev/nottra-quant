# Block 49 - Costo vero per mercato e motore su piu' orizzonti

Solo dati reali e fonti ufficiali. Se un numero non e' misurato, e' scritto non misurato.

## Fee ufficiali per mercato (Coinbase Advanced, livello base)

Fonte: https://www.coinbase.com/blog/were-lowering-fees-for-many-active-traders-on-coinbase-advanced (16 settembre 2026); definizioni maker/taker: https://help.coinbase.com/en/coinbase/trading-and-funding/advanced-trade/advanced-trade-fees; regole: https://www.coinbase.com/legal/trading_rules.
Queste sono le fee spot del livello base di Coinbase Advanced (volume 30 giorni sotto 10.000 USD) pubblicate il 16 settembre 2026; il livello effettivo si vede solo nell'account acceduto. Trading azioni USA resta senza commissione (stessa fonte). Ordini a mercato = taker su entrambi i lati; commissione andata/ritorno = 2 x taker.

| Mercato | Maker | Taker | Commissione andata/ritorno (taker) | Fonte |
|---|---|---|---|---|
| Stati Uniti | 0,50% | 0,90% | 1,80% | https://www.coinbase.com/blog/were-lowering-fees-for-many-active-traders-on-coinbase-advanced |
| EU e Regno Unito | 0,25% | 0,50% | 1,00% | https://www.coinbase.com/blog/were-lowering-fees-for-many-active-traders-on-coinbase-advanced |
| Brasile, India e altri mercati internazionali | 0,09% | 0,10% | 0,20% | https://www.coinbase.com/blog/were-lowering-fees-for-many-active-traders-on-coinbase-advanced |

Fee usata per la misura principale: **Brasile, India e altri mercati internazionali**, 0,10% per lato taker = 0,20% andata/ritorno. Slippage misurato 0,0083% + spread misurato 0,000022% (Coinbase BTC-USD ticker bid=45223.25 ask=45223.26 letto 2026-12-15T14:22:02Z (https://api.exchange.coinbase.com/products/BTC-USD/ticker)).

## Dati reali e strategia

Rottura Donchian su BTC/USD: entra long all'apertura della candela dopo un close sopra il massimo delle 20 candele precedenti e sopra SMA50; esce a stop, a target 2R (due volte la distanza dello stop) o dopo 20 candele al close. Stessa strategia, stessi 1000 USD iniziali, stesse sei regole su tutti gli orizzonti; 200 candele di riscaldamento. Prima = senza regole anti-perdita (stake fisso 20% del conto, stop 5%); dopo = sei regole attive (stake da rischio 1%, stop 2 x ATR clamp 1-10%).

| Orizzonte | Candele | Da | A | Fonte |
|---|---|---|---|---|
| 15 minuti | 35040 | 2025-12-15 15:30 | 2026-12-15 15:15 | https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity=900 |
| 1 ora | 8760 | 2025-12-15 16:00 | 2026-12-15 15:00 | https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity=3600 |
| 4 ore | 2190 | 2025-12-15 16:00 | 2026-12-15 12:00 | https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity=14400 |
| giornaliero | 365 | 2025-12-16 00:00 | 2026-12-15 00:00 | https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity=86400 |

## Motore per mercato e orizzonte (solo operazioni eseguite davvero)

| Mercato | Orizzonte | ATR% medio | Costo totale | Soglia 3x | Passa filtro (media) | Candele sopra soglia | Operazioni | Vincenti | Calo massimo | Rendimento |
|---|---|---|---|---|---|---|---|---|---|---|
| EU_UK | 4 ore | 1,3794% | 1,0083% | 3,0250% | no | 2,71% | 1 | 0,00% | 1,1617% | -1,1617% |
| EU_UK | giornaliero | 3,5613% | 1,0083% | 3,0250% | si | 51,70% | 1 | 0,00% | 0,3854% | -0,3854% |
| INTERNATIONAL | 15 minuti | 0,3212% | 0,2083% | 0,6250% | no | 5,72% | 28 | 28,57% | 4,4907% | -4,2401% |
| INTERNATIONAL | 1 ora | 0,6643% | 0,2083% | 0,6250% | si | 44,74% | 57 | 43,86% | 2,1656% | +1,2228% |
| INTERNATIONAL | 4 ore | 1,3794% | 0,2083% | 0,6250% | si | 98,76% | 29 | 37,93% | 3,4562% | -3,3767% |
| INTERNATIONAL | giornaliero | 3,5613% | 0,2083% | 0,6250% | si | 100,00% | 2 | 0,00% | 1,2925% | -1,2925% |

### Righe non misurate (0 operazioni eseguite, niente numeri inventati)

- US (Stati Uniti), 15 minuti: non misurato (0 operazioni)
- US (Stati Uniti), 1 ora: non misurato (0 operazioni)
- US (Stati Uniti), 4 ore: non misurato (0 operazioni)
- US (Stati Uniti), giornaliero: non misurato (0 operazioni)
- EU_UK (EU e Regno Unito), 15 minuti: non misurato (0 operazioni)
- EU_UK (EU e Regno Unito), 1 ora: non misurato (0 operazioni)

### Costo massimo perche' almeno un orizzonte passi il filtro

- Orizzonte con ATR% medio piu' alto: 1d (3,5613%).
- Costo totale massimo: **1,1871%** (= ATR% medio / 3).
- Commissione andata/ritorno massima: **1,1788%**; per lato: **0,5894%**.
- Per l'orizzonte scelto 1h (ATR medio 0,6643%): costo totale massimo 0,2214%, commissione andata/ritorno massima 0,2131%, per lato massimo 0,1066%.

Confronto con le fee ufficiali: US 0,90%/lato = 1,80% andata/ritorno (sopra il massimo 0,5894%/lato: nessun orizzonte passa, non misurato); EU/UK 0,50%/lato = 1,00% (sotto il massimo per il daily, che passa il filtro ma perde); internazionale 0,10%/lato = 0,20% (sotto il massimo; 1h passa e rende).

## Orizzonte predefinito dell'agente

**1h** (1 ora)

unico orizzonte con operazioni reali che passa il filtro costo (ATR medio 0,6643% >= 3 x costo 0,2083% = 0,6250%) e rende netto positivo (+1,2228% su 57 operazioni, fee Coinbase internazionale 0,10%/lato)

## Prima / dopo sull'orizzonte scelto (1h, BTC/USD, Brasile, India e altri mercati internazionali, fee 0,10%/lato)

| Misura | Prima (nessuna regola) | Dopo (sei regole) |
|---|---|---|
| Operazioni | 144 | 57 |
| Vincenti | 41,67% | 43,86% |
| Calo massimo | 5,2567% | 2,1656% |
| Rendimento | +0,3369% | +1,2228% |

Conto iniziale 1000,00 USD: prima finisce a 1003,37 USD, dopo a 1012,23 USD. ATR% medio 0,6643%, costo totale 0,2083%, soglia 3x 0,6250%.

## Simulazione di sopravvivenza (10.000 conti, stesse regole)

- Conti: 10000 da 1000,00 USD; limite calo 10,00%.
- Probabilita' di finire sotto il limite: 0,00%.
- Serie di perdite peggiore: 15.
- Conto finale peggiore: 961,95 USD; mediano: 1018,19 USD; migliore: 1126,24 USD.
- Ingressi eseguiti: 280345 su 1440000 valutazioni; bloccati: cost_filter 539777, loss_streak 525314, regime_filter 94564.
- Fonte: bootstrap sui 144 candidati reali BTC/USD 1h del periodo 2025-12-15 16:00:00+00:00 .. 2026-12-15 15:00:00+00:00; fee Brasile, India e altri mercati internazionali.

