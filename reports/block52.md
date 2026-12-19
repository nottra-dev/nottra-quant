# Blocco 52 — Robustezza

Generato: 2026-12-19T12:46:00.565043+00:00

## Verdetto
scartato / non promosso (vedi numeri)

## Fuori campione
- operazioni: 91
- rendimento: +0,7961%
- calo massimo: 9,8965%

## Scenari costi
- fee_sole: ops=91 rend=+0,7961% calo=9,8965%
- fee_plus_0_05: ops=44 rend=+2,3187% calo=3,8215%
- fee_plus_0_10: ops=15 rend=+1,4532% calo=1,6985%

## Walk-forward (pieghe)
- piega 1: ops=56 rend=-4,5219% calo=6,3817%
- piega 2: ops=86 rend=+0,3172% calo=5,3160%
- piega 3: ops=44 rend=+0,7226% calo=4,1268%
- piega 4: ops=39 rend=+1,0198% calo=1,7474%
- piega 5: ops=79 rend=+17,4067% calo=2,9236%
- piega 6: ops=42 rend=-4,6993% calo=7,8661%

## Bootstrap
- IC90: [-61,1391, 76,5377]
- prob. negativo: 43,3000%

## Strategie candidate (Block 52)

| Strategia | Verdetto | Ops fuori campione | Rendimento | Calo max | Slippage +0,05%/lato | Buy&hold | Motivo |
|---|---|---|---|---|---|---|---|
| Donchian 20/55 con stop ATR | SCARTARE | 46 | -1,6825% | 5,2332% | -4,2658% | -45,3493% | operazioni 46 < 100; slippage non positivo (-4.2658) |
| Keltner Breakout con filtro ATR e volume | SCARTARE | 68 | -1,8253% | 5,9850% | -3,1184% | -45,3493% | operazioni 68 < 100; slippage non positivo (-3.1184) |
| Supertrend Flip ATR10 x3 | SCARTARE | 0 | non misurato | non misurato | non misurato | -45,3493% | rendimento non misurato: non batte buy&hold (-45.35); calo massimo non misurato; operazioni 0 < 100; slippage non misurato |
| Bollinger Breakout con filtro volume/regime | SCARTARE | 77 | -0,4298% | 7,2414% | +0,7686% | -45,3493% | operazioni 77 < 100 |
| Stochastic RSI Cross nei range | SCARTARE | 0 | non misurato | non misurato | non misurato | -45,3493% | rendimento non misurato: non batte buy&hold (-45.35); calo massimo non misurato; operazioni 0 < 100; slippage non misurato; tutte le entrate bloccate dalle regole anti-perdita: cost_filter=63, regime_filter=120 |

Fonte: Coinbase Advanced 1h, candele pubbliche reali; fee 0,09% maker / 0,10% taker; generato il 19/12/2026 (2026-12-19T12:46:00.565043+00:00). Criterio: batte buy&hold, drawdown <= 50% di buy&hold, >=100 ops fuori campione, positivo con slippage +0,05%/lato.
