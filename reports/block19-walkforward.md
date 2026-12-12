# Block 19: l'agente impara o ripete parametri fissi? (walk-forward onesto)

- generato: 2026-12-12T18:53:06.846935+00:00
- dichiarazione: reports/block19-preregistration.md
- metodo: Walk-forward 12 mesi stima / 3 mesi prova, passo 3 mesi; griglia MA (100,150,200,250) x tetto (nessuno, 40%); risk parity; costi 0,15% per lato; scelta solo sulla stima (Sharpe). Test mai usato per stimare. Nessuna promessa di rendimento.
- prova: 2020-12-31 -> 2026-11-30, 24 finestre da 3 mesi (stima 12 mesi, passo 3 mesi)
- costo per lato: 0.15% a ogni cambio pesi
- universo completo Block 18 (17): BTC, ETH, SOL, BNB, XRP, GOLD, SILVER, OIL, SP500, SPY, QQQ, IWM, EFA, TLT, GLD, AAPL, MSFT

| Riga | Rendimento | Drawdown max | Peggior mese | Sharpe | Operazioni |
|---|---|---|---|---|---|
| Parametri fissi (MA200, tetto 40%) | +49.92% | -20.68% | -7.92% | 0.85 | 766 |
| Walk-forward (ricalibrato) | +42.64% | -23.29% | -7.86% | 0.75 | 793 |
| Nessuna operazione (cassa) | +0.00% | +0.00% | +0.00% | non misurato | 0 |

- finestre vinte dal walk-forward: 0 su 24
- vantaggio Sharpe complessivo (walk-forward meno fissi): -0.1002
- walk-forward attivo in paper: False
- perché: Walk-forward NON attivo: resta con i parametri fissi. Vantaggio Sharpe complessivo: -0.1002, finestre vinte: 0 su 24 (serve più della metà).
- Registro per finestra: reports/block19-register.md
- Nessuna promessa di rendimento: questi numeri descrivono il passato misurato, non il futuro.
- Dati azionari giornalieri, non intraday: attenzione a fuso e chiusura dei mercati USA.
