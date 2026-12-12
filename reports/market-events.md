# Market events: what happened, measured on the downloaded candles

- pair: BTC/USD 1d (Coinbase, public candles)
- candles: 2709 from 2019-01-01 00:00:00+00:00 to 2026-06-01 00:00:00+00:00
- generated: 2026-12-12T11:16:22.371943+00:00
- extreme rule: max drawdown <= -30.0% or 30d-after volatility >= 4.0%/day; exposure x0.5 for 30 days after an extreme event

| Event | Date | Type | Source | Max fall | Days to trough | Days to recovery | Volatility 30d before | Volatility 30d after | Extreme |
|---|---|---|---|---|---|---|---|---|---|
| COVID crash (Black Thursday) | 2020-03-12 | macro | https://www.coindesk.com/markets/2020/03/12/down-26-bitcoin-sees-worst-sell-off-in-7-years-as-coronavirus-spurs-flight-to-safety | 0.0 | 0 | 1 | 3.221 | 5.9184 | yes |
| Terra/LUNA collapse | 2022-05-09 | crash | https://en.wikipedia.org/wiki/Terra_(blockchain) | -38.618 | 135 | 1 | 3.0328 | 3.5511 | yes |
| FTX collapse | 2022-11-08 | crash | https://en.wikipedia.org/wiki/Bankruptcy_of_FTX | -15.0408 | 13 | 65 | 1.7082 | 3.8898 | no |
| SEC approves spot Bitcoin ETFs | 2024-01-10 | regolatore | https://www.sec.gov/newsroom/speeches-statements/gensler-statement-spot-bitcoin-011023 | -15.3041 | 12 | 30 | 2.4359 | 2.434 | no |
| Bitcoin halving (block 840,000) | 2024-04-20 | halving | https://bitcoin.org/en/halving | -16.9602 | 139 | 2 | 2.9234 | 2.7795 | no |

Measured means computed from the daily candles above. `non misurato` means the candles do not cover the measurement. The trough is looked for in the 180 days after the event day; recovery means a close back at or above the event-day close.
