# Block 58 - Orderflow, footprint e volume profile/TPO con trade veri

Regole: paper trading soltanto, nessuna promessa di rendimento, nessun numero
inventato. Tutto quello che non e' stato misurato e' scritto come
"non misurato".

## Cosa e' stato fatto

- `nottra_quant/trades.py`: trade reali pubblici da Kraken (Trades), lato
  aggressore presente (b/s), nessuna stima. Fetch paginato, parsing, save.
  `scripts/gen_trades.py` scarica e salva `reports/block58_trades.json`.
- `nottra_quant/footprint.py`: footprint per candela (volume buy/sell per
  livello, delta, cumulative delta, delta a chiusura, squilibri >=3:1,
  stacked, assorbimento, divergenza). Regole in un solo posto.
- `nottra_quant/volume_profile.py`: volume profile (POC, VAH, VAL, HVN, LVN,
  value area 70%) e TPO a lettere (30 min, initial balance, estensione,
  doppia distribuzione). Parametri in un solo posto. Sessioni in
  Europe/Rome, weekend crypto incluso.
- `nottra_quant/footprint_page.py` + `footprint_template.html`: pagine
  IT/EN con canvas footprint, volume profile, TPO, legenda e pannello
  "come si legge" con esempio dai dati. Auto-refresh 60s, avviso stale.
- `scripts/gen_footprint_data.py`: genera `site/footprint.json` (schema
  `footprint/v1`).
- `scripts/gen_footprint_pages.py`: genera `site/footprint.html` e
  `site/en/footprint.html`.

## Numeri misurati

Fonte trade: Kraken pubblico (Trades), XBTUSD, 1005 trade, copertura ~15
minuti (limite della fonte pubblica: Kraken restituisce solo gli ultimi
~1000 trade). ccxt 4.5.97 disponibile ma si usa urllib per coerenza con
`live_intraday.py`. Binance bloccato dalla posizione (non usato).

| Voce | Valore |
| --- | --- |
| Trade scaricati | 1005 |
| Candele 1m | 15 |
| Tempo footprint su 1005 trade | 2.46 ms |
| Test nuovi | 22 (7 trades + 8 footprint + 7 volume_profile) |
| CI totale | 834 passed, 2 skipped, 0 failed, coverage 82.52% |

Pagine IT/EN verificate con browser a 390, 768 e 1440 px: nessun overflow
orizzontale, console senza errori. Screenshot in `screenshots/`.

## Cosa resta "non misurato"

- I 3 record orderflow del Blocco 57 (`OrderFlowDelta`, `NetVolume`,
  `VolumeDelta`) restano "non misurato" per dati storici derivati; ora i
  trade reali permettono il calcolo su dati recenti, ma la copertura e'
  limitata a ~15 minuti.
- Nessuna promessa di rendimento. Paper trading soltanto.
