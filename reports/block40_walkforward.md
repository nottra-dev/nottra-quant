# Block 40: big samples and walk-forward (paper)

Every percentage carries its trade count. Winner = positive expectancy out of sample, never win rate alone.

| symbol | cost % | n ver | win % | win % on n | avg win % | avg loss % | ratio | expectancy % | max DD % |
|---|---|---|---|---|---|---|---|---|---|
| BTC/USD | 0.3 | 79 | 63.29% su 79 | 63.29% | 6.8016 | -7.5271 | 0.9036 | 1.5417 | 5.09 |
| EUR/USD | 0.02 | 54 | 68.52% su 54 | 68.52% | 0.6181 | -1.0177 | 0.6074 | 0.1032 | 5.53 |
| GBP/USD | 0.03 | 60 | 51.67% su 60 | 51.67% | 0.6724 | -0.7891 | 0.852 | -0.034 | 8.19 |
| USD/JPY | 0.02 | 48 | 64.58% su 48 | 64.58% | 1.5593 | -1.8811 | 0.8289 | 0.3408 | 2.08 |
| XAU/USD | 0.04 | 79 | 73.42% su 79 | 73.42% | 1.9815 | -3.1828 | 0.6226 | 0.6087 | 4.0 |
| SPY | 0.03 | 121 | 55.37% su 121 | 55.37% | 0.7375 | -0.9034 | 0.8164 | 0.0052 | 8.34 |
| QQQ | 0.03 | 92 | 63.04% su 92 | 63.04% | 1.7721 | -2.4153 | 0.7337 | 0.2246 | 4.87 |
| GLD | 0.03 | 57 | 66.67% su 57 | 66.67% | 2.3466 | -3.0271 | 0.7752 | 0.5554 | 4.98 |

## Walk-forward folds (scaled exit)

### BTC/USD
- fold 1 sel 2015-01-01..2016-12-28 -> ver 2016-12-28..2018-12-26: winner T0.75/S1.0, verifica n=35, vincenti 57.14% su 35, atteso 1.1675%
- fold 2 sel 2016-12-28..2018-12-26 -> ver 2018-12-26..2020-12-22: winner T0.5/S1.0, verifica n=35, vincenti 62.86% su 35, atteso 0.4564%
- fold 3 sel 2018-12-26..2020-12-22 -> ver 2020-12-22..2022-12-20: winner T1.0/S2.0, verifica n=19, vincenti 68.42% su 19, atteso 1.2297%
- fold 4 sel 2020-12-22..2022-12-20 -> ver 2022-12-20..2024-12-16: winner T1.0/S1.5, verifica n=36, vincenti 63.89% su 36, atteso 0.5119%
- fold 5 sel 2022-12-20..2024-12-16 -> ver 2024-12-16..2026-12-14: winner T1.5/S2.0, verifica n=16, vincenti 37.5% su 16, atteso -1.3517%
- aggregato: n=141, vincenti 59.57% su 141, atteso 0.5461%
### EUR/USD
- fold 1 sel 2015-01-01..2016-12-28 -> ver 2016-12-28..2018-12-26: winner T1.0/S2.0, verifica n=16, vincenti 87.5% su 16, atteso 0.493%
- fold 2 sel 2016-12-28..2018-12-26 -> ver 2018-12-26..2020-12-22: winner T1.0/S1.5, verifica n=10, vincenti 70.0% su 10, atteso 0.1736%
- fold 3 sel 2018-12-26..2020-12-22 -> ver 2020-12-22..2022-12-20: winner T0.75/S1.5, verifica n=6, vincenti 50.0% su 6, atteso -0.1351%
- fold 4 sel 2020-12-22..2022-12-20 -> ver 2022-12-20..2024-12-17: winner T0.5/S0.5, verifica n=21, vincenti 47.62% su 21, atteso 0.0198%
- fold 5 sel 2022-12-20..2024-12-17 -> ver 2024-12-17..2026-12-14: winner T1.5/S2.0, verifica n=11, vincenti 63.64% su 11, atteso 0.2271%
- aggregato: n=64, vincenti 64.06% su 64, atteso 0.1832%
### GBP/USD
- fold 1 sel 2015-01-01..2016-12-28 -> ver 2016-12-28..2018-12-26: winner T0.5/S0.75, verifica n=20, vincenti 55.0% su 20, atteso -0.0253%
- fold 2 sel 2016-12-28..2018-12-26 -> ver 2018-12-26..2020-12-22: winner T1.5/S2.0, verifica n=10, vincenti 70.0% su 10, atteso 0.3263%
- fold 3 sel 2018-12-26..2020-12-22 -> ver 2020-12-22..2022-12-20: winner T2.0/S2.0, verifica n=3, vincenti 33.33% su 3, atteso -0.8038%
- fold 4 sel 2020-12-22..2022-12-20 -> ver 2022-12-20..2024-12-17: winner T0.25/S1.0, verifica n=19, vincenti 63.16% su 19, atteso -0.1637%
- fold 5 sel 2022-12-20..2024-12-17 -> ver 2024-12-17..2026-12-14: winner T1.5/S2.0, verifica n=14, vincenti 42.86% su 14, atteso -0.3934%
- aggregato: n=66, vincenti 56.06% su 66, atteso -0.1253%
### USD/JPY
- fold 1 sel 2015-01-01..2016-12-28 -> ver 2016-12-28..2018-12-26: winner T1.5/S2.0, verifica n=11, vincenti 45.45% su 11, atteso -0.4115%
- fold 2 sel 2016-12-28..2018-12-26 -> ver 2018-12-26..2020-12-22: winner T1.0/S1.5, verifica n=6, vincenti 66.67% su 6, atteso -0.1775%
- fold 3 sel 2018-12-26..2020-12-22 -> ver 2020-12-22..2022-12-20: winner T1.0/S1.0, verifica n=30, vincenti 50.0% su 30, atteso 0.0936%
- fold 4 sel 2020-12-22..2022-12-20 -> ver 2022-12-20..2024-12-17: winner T1.0/S1.5, verifica n=19, vincenti 63.16% su 19, atteso 0.0926%
- fold 5 sel 2022-12-20..2024-12-17 -> ver 2024-12-17..2026-12-14: winner T1.0/S1.5, verifica n=12, vincenti 41.67% su 12, atteso -0.4758%
- aggregato: n=78, vincenti 52.56% su 78, atteso -0.0864%
### XAU/USD
- fold 1 sel 2015-01-02..2016-12-29 -> ver 2016-12-29..2018-12-26: winner T0.75/S1.5, verifica n=22, vincenti 50.0% su 22, atteso -0.2588%
- fold 2 sel 2016-12-29..2018-12-26 -> ver 2018-12-26..2020-12-23: winner T1.0/S0.75, verifica n=26, vincenti 46.15% su 26, atteso 0.2096%
- fold 3 sel 2018-12-26..2020-12-23 -> ver 2020-12-23..2022-12-20: winner T1.5/S2.0, verifica n=7, vincenti 42.86% su 7, atteso -0.966%
- fold 4 sel 2020-12-23..2022-12-20 -> ver 2022-12-20..2024-12-16: winner T0.5/S0.5, verifica n=41, vincenti 41.46% su 41, atteso -0.0371%
- fold 5 sel 2022-12-20..2024-12-16 -> ver 2024-12-16..2026-12-14: winner T1.5/S2.0, verifica n=15, vincenti 80.0% su 15, atteso 2.6276%
- aggregato: n=111, vincenti 49.55% su 111, atteso 0.2783%
### SPY
- fold 1 sel 2015-01-02..2016-12-29 -> ver 2016-12-29..2018-12-27: winner T0.5/S1.0, verifica n=19, vincenti 42.11% su 19, atteso -0.2265%
- fold 2 sel 2016-12-29..2018-12-27 -> ver 2018-12-27..2020-12-23: winner T1.5/S1.5, verifica n=24, vincenti 58.33% su 24, atteso 0.3619%
- fold 3 sel 2018-12-27..2020-12-23 -> ver 2020-12-23..2022-12-20: winner T0.75/S1.0, verifica n=21, vincenti 52.38% su 21, atteso 0.0132%
- fold 4 sel 2020-12-23..2022-12-20 -> ver 2022-12-20..2024-12-17: winner T0.75/S1.0, verifica n=32, vincenti 62.5% su 32, atteso 0.1835%
- fold 5 sel 2022-12-20..2024-12-17 -> ver 2024-12-17..2026-12-14: winner T1.0/S2.0, verifica n=21, vincenti 52.38% su 21, atteso -0.2109%
- aggregato: n=117, vincenti 54.7% su 117, atteso 0.0522%
### QQQ
- fold 1 sel 2015-01-02..2016-12-29 -> ver 2016-12-29..2018-12-27: winner T0.75/S1.5, verifica n=22, vincenti 68.18% su 22, atteso 0.2924%
- fold 2 sel 2016-12-29..2018-12-27 -> ver 2018-12-27..2020-12-23: winner T1.5/S2.0, verifica n=21, vincenti 61.9% su 21, atteso 1.209%
- fold 3 sel 2018-12-27..2020-12-23 -> ver 2020-12-23..2022-12-20: winner T1.0/S2.0, verifica n=15, vincenti 66.67% su 15, atteso -0.2084%
- fold 4 sel 2020-12-23..2022-12-20 -> ver 2022-12-20..2024-12-17: winner T1.5/S1.5, verifica n=26, vincenti 50.0% su 26, atteso -0.0679%
- fold 5 sel 2022-12-20..2024-12-17 -> ver 2024-12-17..2026-12-14: winner T1.0/S1.5, verifica n=21, vincenti 57.14% su 21, atteso 0.0765%
- aggregato: n=105, vincenti 60.0% su 105, atteso 0.2718%
### GLD
- fold 1 sel 2015-01-02..2016-12-29 -> ver 2016-12-29..2018-12-27: winner T1.0/S1.5, verifica n=17, vincenti 52.94% su 17, atteso -0.065%
- fold 2 sel 2016-12-29..2018-12-27 -> ver 2018-12-27..2020-12-23: winner T1.5/S2.0, verifica n=16, vincenti 68.75% su 16, atteso 0.538%
- fold 3 sel 2018-12-27..2020-12-23 -> ver 2020-12-23..2022-12-20: winner T1.0/S2.0, verifica n=6, vincenti 50.0% su 6, atteso -0.5445%
- fold 4 sel 2020-12-23..2022-12-20 -> ver 2022-12-20..2024-12-17: winner TNone/SNone, verifica n=None, vincenti n/d% su None, atteso n/d%
- fold 5 sel 2022-12-20..2024-12-17 -> ver 2024-12-17..2026-12-14: winner T1.5/S2.0, verifica n=16, vincenti 56.25% su 16, atteso 0.2548%
- aggregato: n=55, vincenti 58.18% su 55, atteso 0.1511%

## Longer exits vs current (same big slice)

### BTC/USD (start 2019-01-01)
- current_scaled: n=79, vincenti 63.29% su 79, guadagno medio 6.8016%, perdita media -7.5271%, atteso 1.5417%, DD 5.09%
- trailing_no_target: n=82, vincenti 43.9% su 82, guadagno medio 13.0328%, perdita media -3.957%, atteso 3.502%, DD 11.47%
- target_15_atr: n=90, vincenti 61.11% su 90, guadagno medio 6.2165%, perdita media -7.6154%, atteso 0.8374%, DD 6.61%
- target_20_atr: n=85, vincenti 55.29% su 85, guadagno medio 8.2078%, perdita media -8.2994%, atteso 0.8281%, DD 5.75%
### EUR/USD (start 2019-01-01)
- current_scaled: n=54, vincenti 68.52% su 54, guadagno medio 0.6181%, perdita media -1.0177%, atteso 0.1032%, DD 5.53%
- trailing_no_target: n=47, vincenti 48.94% su 47, guadagno medio 0.9779%, perdita media -0.6063%, atteso 0.1689%, DD 4.95%
- target_15_atr: n=50, vincenti 50.0% su 50, guadagno medio 1.1543%, perdita media -1.0863%, atteso 0.034%, DD 4.37%
- target_20_atr: n=45, vincenti 42.22% su 45, guadagno medio 1.5185%, perdita media -1.0544%, atteso 0.0319%, DD 5.61%
### GBP/USD (start 2019-01-01)
- current_scaled: n=60, vincenti 51.67% su 60, guadagno medio 0.6724%, perdita media -0.7891%, atteso -0.034%, DD 8.19%
- trailing_no_target: n=68, vincenti 33.82% su 68, guadagno medio 1.0419%, perdita media -0.5356%, atteso -0.002%, DD 14.32%
- target_15_atr: n=55, vincenti 40.0% su 55, guadagno medio 1.3155%, perdita media -0.8192%, atteso 0.0347%, DD 9.84%
- target_20_atr: n=53, vincenti 35.85% su 53, guadagno medio 1.7077%, perdita media -0.8484%, atteso 0.0679%, DD 7.11%
### USD/JPY (start 2019-01-01)
- current_scaled: n=48, vincenti 64.58% su 48, guadagno medio 1.5593%, perdita media -1.8811%, atteso 0.3408%, DD 2.08%
- trailing_no_target: n=44, vincenti 40.91% su 44, guadagno medio 2.3017%, perdita media -0.9871%, atteso 0.3583%, DD 6.06%
- target_15_atr: n=62, vincenti 62.9% su 62, guadagno medio 1.3058%, perdita media -1.8439%, atteso 0.1373%, DD 3.02%
- target_20_atr: n=50, vincenti 64.0% su 50, guadagno medio 1.8048%, perdita media -1.927%, atteso 0.4614%, DD 2.45%
### XAU/USD (start 2019-01-01)
- current_scaled: n=79, vincenti 73.42% su 79, guadagno medio 1.9815%, perdita media -3.1828%, atteso 0.6087%, DD 4.0%
- trailing_no_target: n=62, vincenti 50.0% su 62, guadagno medio 4.3088%, perdita media -1.9549%, atteso 1.1769%, DD 7.18%
- target_15_atr: n=75, vincenti 69.33% su 75, guadagno medio 2.5537%, perdita media -3.1574%, atteso 0.8023%, DD 3.38%
- target_20_atr: n=67, vincenti 62.69% su 67, guadagno medio 3.3187%, perdita media -3.4144%, atteso 0.8063%, DD 3.99%
### SPY (start 2019-01-01)
- current_scaled: n=121, vincenti 55.37% su 121, guadagno medio 0.7375%, perdita media -0.9034%, atteso 0.0052%, DD 8.34%
- trailing_no_target: n=115, vincenti 46.96% su 115, guadagno medio 1.1363%, perdita media -0.6239%, atteso 0.2026%, DD 7.4%
- target_15_atr: n=113, vincenti 42.48% su 113, guadagno medio 1.7239%, perdita media -0.8748%, atteso 0.2291%, DD 6.64%
- target_20_atr: n=106, vincenti 41.51% su 106, guadagno medio 2.3305%, perdita media -0.882%, atteso 0.4515%, DD 6.48%
### QQQ (start 2019-01-01)
- current_scaled: n=92, vincenti 63.04% su 92, guadagno medio 1.7721%, perdita media -2.4153%, atteso 0.2246%, DD 4.87%
- trailing_no_target: n=78, vincenti 48.72% su 78, guadagno medio 2.9381%, perdita media -1.4634%, atteso 0.6809%, DD 8.78%
- target_15_atr: n=94, vincenti 55.32% su 94, guadagno medio 2.3919%, perdita media -2.3851%, atteso 0.2575%, DD 4.93%
- target_20_atr: n=86, vincenti 51.16% su 86, guadagno medio 3.1774%, perdita media -2.4572%, atteso 0.4256%, DD 9.73%
### GLD (start 2019-01-01)
- current_scaled: n=57, vincenti 66.67% su 57, guadagno medio 2.3466%, perdita media -3.0271%, atteso 0.5554%, DD 4.98%
- trailing_no_target: n=57, vincenti 57.89% su 57, guadagno medio 3.6732%, perdita media -1.7283%, atteso 1.3989%, DD 4.91%
- target_15_atr: n=75, vincenti 65.33% su 75, guadagno medio 2.1069%, perdita media -2.5411%, atteso 0.4956%, DD 4.25%
- target_20_atr: n=65, vincenti 60.0% su 65, guadagno medio 2.8043%, perdita media -2.8108%, atteso 0.5582%, DD 5.36%

## Euro table (100 euro, 1% risk, 100 trades, big verification)

- XAU/USD: 100 -> 118.56 euro (100 trades)
- GLD: 100 -> 121.2 euro (100 trades)
- QQQ: 100 -> 108.97 euro (100 trades)
- EUR/USD: 100 -> 116.41 euro (100 trades)

Objective 85% / ratio 0.76 / positive expectancy with at least 100 trades: NOT reached.

Paper study on real long candles. Every percentage is written with its trade count. Costs are the Block 39 declared assumptions.