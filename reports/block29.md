# Block 29 — portfolio engine (paper trading, no promises)

Generated: 2026-12-13T11:14:56Z. Out-of-sample 2023-05-07 -> 2026-12-12, monthly, cost 0.15%/side.
Admitted strategies combined (9): sp500_buy_hold, min_variance, trend_ma50_eq, breakout_55d, vol_target_15, vol_target_25, inv_vol, risk_parity_cap40, breakout_20d.
Inverse-volatility weights, per-strategy cap 25%.
Beat rule (declared before measuring): Sharpe fuori campione strettamente sopra risk parity attuale E sopra la migliore singola ammessa (SP500). Best reference Sharpe: 1.2066.
**Adopted: YES — 'base' variant beats both references (NOT the full stack, see table)**.

## Comparison (out-of-sample)

| variant | Sharpe | rendimento % | max DD % | turnover |
| --- | --- | --- | --- | --- |
| Portafoglio base (vol. inversa, cap 25%) | 1.3323 | 104.2565 | -16.6923 | 18.46 |
| base + regime | 1.1977 | 80.4993 | -14.6019 | 19.75 |
| base + volatilità target 15% | 1.2659 | 89.4650 | -16.3304 | 18.14 |
| base + prudenza (disaccordo) | 1.3323 | 104.2565 | -16.6923 | 18.46 |
| full (regime + vol target + prudenza) | 1.1275 | 70.0872 | -14.4204 | 19.37 |
| riferimento: risk_parity_current | 0.8915 | 69.9059 | -20.9117 | 20.25 |
| riferimento: sp500_buy_hold | 1.2066 | 69.0540 | -8.6111 | 1.00 |

## What each piece changed (full vs base, regime vs base)

- Regime alone vs base: Sharpe 1.1977 vs 1.3323; max DD -14.6019% vs -16.6923%.
- Full vs base: Sharpe 1.1275 vs 1.3323; rendimento 70.0872% vs 104.2565%; max DD -14.4204% vs -16.6923%. The full stack does NOT beat the base: regime/vol-target overlays cost return here.
- Volatilità target 15% (leva max 1.0x) sola: Sharpe 1.2659, max DD -16.3304%.
- Prudenza (disaccordo alle 9) sola: Sharpe 1.3323, max DD -16.6923%.

## Stress scenarios (real data)

Simulated -20% month on every risky asset (frozen last weights):
- base: -7.60% (investito 0.3802)
- with_regime: -2.85% (investito 0.1426)
- with_vol_target: -7.60% (investito 0.3802)
- with_disagreement: -7.60% (investito 0.3802)
- full: -2.85% (investito 0.1426)
Worst real month of the base variant: ending 2026-11-30, return -11.06%, realized vol 26.53%.
- base: worst real month -11.06%
- with_regime: worst real month -11.08%
- with_vol_target: worst real month -11.06%
- with_disagreement: worst real month -11.06%
- full: worst real month -11.08%
- risk_parity_current (reference): Sharpe 0.8915, max DD -20.9117%.

## Safety thresholds (declared before, tested)

- perdita massima giornaliera: 2.0 — ProtectionGuard.gate -> Block(daily_loss)
- perdita massima totale (drawdown kill switch): 15.0 — ProtectionGuard.gate -> halt(kill_switch) + breaker level 3
- tetto per asset: 40.0 — ProtectionGuard.concentration_block -> Block(single_asset)
- blocco dati vecchi: 90 — data_health + ProtectionGuard.gate -> Block(data)
- tetto esposizione totale / leva: 100.0 — ProtectionGuard.concentration_block (total_exposure, leverage)

Paper trading only. No return is promised, and a worse result is written above, not hidden.
