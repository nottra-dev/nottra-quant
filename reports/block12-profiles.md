# Block 12: tre profili, fuori campione, costi inclusi

- generato: 2026-12-12T14:34:51.941168+00:00
- finestra: 2023-05-07 -> 2026-12-12 (second half of common window (fuori campione))
- costo per lato: 0.15% a ogni cambio pesi
- profili e soglie dichiarati prima della misura in reports/block12-preregistration.md
- pausa forzata = episodio con drawdown di fine mese >= 10% (livello 2 del breaker)

| Profilo | Rendimento | Drawdown max | Peggior mese | Sharpe | Pause forzate | Mesi |
|---|---|---|---|---|---|---|
| prudente (risk parity congelata, tetto 40%) | +81.11% | -24.27% | -15.46% | 0.93 | 2 | 43 |
| equilibrato (risk parity senza tetto 40%) | +70.16% | -20.79% | -15.46% | 0.90 | 1 | 43 |
| aggressivo (risk parity, leva 1.5x, tetto 50%) | +116.37% | -32.71% | -23.19% | 0.90 | 4 | 43 |

## B14: aggressivo con e senza protezioni (misurato)

- con breaker: rendimento 114.349%, drawdown max -19.2185%
- senza breaker: rendimento 116.3737%, drawdown max -32.7123%
- drawdown evitato: 13.4938 punti percentuali
- metodo: monthly replay: drawdown >=10% -> flat next month; >=15% -> flat until drawdown > -13% (isteresi 2pp)

- Nessuna promessa di rendimento: questi numeri descrivono il passato misurato, non il futuro.
