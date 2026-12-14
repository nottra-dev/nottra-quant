# Block 43: tre exchange pubblici, letti davvero (paper, sola lettura)

- lettura: 2026-12-14T19:52:16.187928+00:00
- esito: 3 exchange pubblici su 3 hanno risposto (Binance, Coinbase, Kraken); nessuna chiave, nessun ordine, sola lettura
- soglia scarto dichiarata: 0.2%
- ordine di scelta: Binance → Coinbase → Kraken

```
Exchange  Simbolo  Raggiungibile  Tempo    Prezzo letto  Mercato              Scarto                    Letto alle (UTC)                
--------  -------  -------------  -------  ------------  -------------------  ------------------------  --------------------------------
Binance   BTC/USD  sì             1006 ms  46753.46      46711.43 (Coinbase)  +42.030000 pt (+0.0900%)  2026-12-14T19:52:18.045797+00:00
Binance   XRP/USD  sì             1020 ms  0.7671        0.7666 (Coinbase)    +0.000500 pt (+0.0652%)   2026-12-14T19:52:19.052793+00:00
Coinbase  BTC/USD  sì             857 ms   46707.21      46711.43 (Coinbase)  -4.220000 pt (-0.0090%)   2026-12-14T19:52:20.073796+00:00
Coinbase  XRP/USD  sì             744 ms   0.7665        0.7666 (Coinbase)    -0.000100 pt (-0.0130%)   2026-12-14T19:52:20.931767+00:00
Kraken    BTC/USD  sì             845 ms   46710.8       46711.43 (Coinbase)  -0.630000 pt (-0.0013%)   2026-12-14T19:52:21.676839+00:00
Kraken    XRP/USD  sì             601 ms   0.76652       0.7666 (Coinbase)    -0.000080 pt (-0.0104%)   2026-12-14T19:52:22.523718+00:00

soglia scarto dichiarata: 0.2% (oltre soglia i due mondi non coincidono)
feed scelto: BTC/USD da Binance a 46753.46; XRP/USD da Binance a 0.7671
```

## Cosa resta non misurato

- nessun ordine vero: i connettori leggono solo il prezzo pubblico
- nessun saldo o conto privato: nessuna chiave è usata
- lo scarto tra exchange non dice quale prezzo sia il tuo: per quello serve il feed del tuo broker

Prezzi pubblici veri, letti una volta per exchange e simbolo. Lo scarto è calcolato contro il prezzo di mercato del progetto nello stesso momento; due letture non sono la stessa asta, quindi un piccolo scarto è normale ed è scritto, mai nascosto.