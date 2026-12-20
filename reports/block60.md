# Blocco 60 - Backtest veloce e laboratorio strategie

## Test eseguiti

- tests/test_block60_backtest.py: 10 test, tutti verdi.
  - nessuna operazione -> 0% rendimento
  - compra e tiene -> rendimento uguale al prezzo (entro costi)
  - trade noto calcolato a mano (20% con prezzo 100->120)
  - dati costanti non esplodono
  - profit factor con solo perdite gestito (0.0)
  - nessun look-ahead: equity curve su dati troncati coincide con il prefisso
  - i costi riducono il rendimento
  - slippage a 3 livelli presente
  - serializzazione result_to_dict

## Numeri misurati

- Prestazioni motore: 125.18 ms per 10.000 candele (strategia alternata, nessun costo) su questo PC.
- Backtest reali su candele giornaliere BTC (Coinbase, 365 barre):
  - buy_hold, sma_cross 20/50, momentum 10, 3 livelli di slippage = 9 righe in site/backtest_results.json.

## Cose non misurato

- Funding futures, contesto ordini multi-livello, liquidita' intraday: non presenti.
- Walk-forward sui parametri: modulo presente (walkforward.py) ma non applicato ai parametri del laboratorio in questo blocco.
- Strategie diverse da buy_hold/sma_cross/momentum: non testate qui.

## Limiti

- Solo candele giornaliere BTC cached; nessun download automatico.
- Il laboratorio della dashboard usa solo 3 strategie predefinite.
- Il confronto pubblico mostra solo BTC 1d.

## File prodotti

- nottra_quant/backtest_fast.py (motore)
- scripts/gen_backtest_results.py (generatore JSON)
- site/backtest_results.json (dati pubblici, schema fisso)
- site/confronto.html e site/en/confronto.html aggiornati con tabella backtest
- reports/block60.md
EOF