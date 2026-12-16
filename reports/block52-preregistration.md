# Blocco 52 — Pre-registrazione (scritta prima di misurare)

Data: 2026-12-16. Questo file è fisso: i criteri qui sotto non cambiano dopo la misurazione.

## Criterio di accettazione (dichiarato prima)
Una configurazione entra in uso solo se, fuori campione, con costi veri Coinbase, in almeno 6 pieghe walk-forward:
- batte buy & hold sullo stesso asset (rendimento netto),
- ha drawdown massimo non peggiore del 50% di quello di buy & hold,
- almeno 100 operazioni fuori campione (altrimenti "campione insufficiente", non si promuove),
- il risultato resta positivo con slippage aggiuntivo 0,05%/lato.
Altrimenti si scarta e si scrive perché.

## Griglia di test (fissa)
- Mercati: BTC/USD, ETH/USD, SOL/USD, BNB/USD, XRP/USD (stessi del blocco 50).
- Dati: candele Coinbase 1h reali, allineate.
- Split: 70% in campione / 30% fuori campione (come blocco 50) per il confronto; walk-forward a 6 pieghe mobili per la robustezza.
- Costi: fee Coinbase Advanced 0,09% maker / 0,10% taker (lette 15/12/2026); slippage aggiuntivo 0,00%, 0,05%, 0,10% per lato.
- Parametri griglia: variazione +/-20% su stop, tempo massimo, moltiplicatore ATR, RSI.
- Bootstrap: 1000 risempi sulle operazioni fuori campione, intervallo di confidenza 90%, probabilità di risultato negativo.
- Significatività: t-test sul risultato medio per operazione; deflated Sharpe per correzione dei molti test.
- Regimi: trend rialzista/ribassista, range, volatilità alta/bassa, ADX sopra/sotto 20.
- Eventi storici: COVID marzo 2020, LUNA maggio 2022, FTX novembre 2022.
- Stabilità: spostamento finestra di una settimana, ultimi 90 e 30 giorni.

## Strategie candidate (parte L)
1. Donchian Channel Breakout 20/55 con stop ATR.
2. Keltner Channel Breakout con filtro ATR e volume.
3. Supertrend Flip (ATR 10, fattore 3).
4. Bollinger Band Breakout solo con filtro volume/regime.
5. Stochastic RSI Cross solo come contrappeso mean-reversion nei range.

Tutte allo stesso banco di prova. Chi non passa viene scartato e scritto.

## Regola d'oro
Solo paper trading. Solo numeri misurati, altrimenti "non misurato". Nessuna nuova strategia inventata su misura dei dati. Nessun numero inventato.