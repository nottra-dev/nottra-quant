# Scanner — solo fatti, nessuna previsione (Block 30, chiuso nel Block 31)

Lo scanner guarda i 17 mercati della cache locale
(`user_data/universe/*.csv`, una riga al giorno, colonne `date,close,volume`)
e calcola, per ogni asset, solo fatti passati:

- trend rispetto alla media mobile a 200 giorni e da quanti giorni è sopra o sotto;
- forza a 1, 3 e 12 mesi (variazione di prezzo sul periodo);
- volatilità realizzata a 20 sedute (deviazione standard dei rendimenti, annualizzata);
- volume relativo: volume dell'ultima seduta diviso la media delle ultime 20 (1,0 = normale);
- distanza dai massimi e dai minimi a 52 settimane;
- forza relativa contro S&P 500 a 3 mesi.

Nessun punteggio prevede il futuro: ordina solo questi fatti.

## Comandi (copiabili)

```bash
nottra-quant scan
nottra-quant scan --top 5
nottra-quant scan --market crypto
nottra-quant scan --market azioni
nottra-quant scan --min-volume 0.8
nottra-quant scan --cached
nottra-quant scan --no-refresh
nottra-quant scan --json
```

- `scan` senza opzioni: se il timbro cache (`user_data/universe/scanner_cache_stamp.txt`)
  è più giovane di `cache_max_age_s` (default 3600 s in `configs/scanner.json`)
  usa la cache locale; altrimenti aggiorna dai dati e riscrive il timbro.
- `--cached` (alias `--no-refresh`): solo cache locale, niente rete, sempre.
- I report vanno in `reports/block31.md` + `.json` (Block 31). Il vecchio
  `reports/block30.json` resta come riserva per la dashboard.

## Fonti e volume vero (Block 31)

La catena fonti è quella del Block 27: Twelve Data (con chiave) → Finnhub
(con chiave) → Coinbase (crypto) → Yahoo → CoinGecko (crypto).
Ogni fonte ora restituisce anche il `volume` per barra quando lo ha:
Coinbase e Yahoo lo danno; Twelve Data e Finnhub pure, se la chiave c'è.
Lo scanner chiede volume a tutta la catena (`prefer_volume=True`): una
fonte che dà solo chiusure non ferma la ricerca del volume. Se nessuna
fonte dà volume per un asset, quell'asset da solo dichiara
`volume non disponibile` nella sua riga e nel report; gli altri asset
non sono toccati. La pausa minima fra richieste è 0,35 s.

## Significato di ogni colonna

| colonna | significato |
| --- | --- |
| asset | simbolo del mercato |
| punteggio | somma pesata dichiarata (vedi sotto); ordina, non prevede |
| trend | «sopra MA200» / «sotto MA200» rispetto alla media 200 giorni |
| forza 1m% / 3m% / 12m% | variazione di prezzo a 21 / 63 / 252 sedute |
| volatilità 20g% | volatilità realizzata annualizzata su 20 sedute; bande dichiarate: bassa <15, normale 15–40, alta >40 |
| volume rel. | ultima seduta / media ultime 20; `n/d` in dashboard se non misurato per quell'asset |
| ora dato | ultima seduta in cache per l'asset |

## Formula del punteggio (pesi in `configs/scanner.json`)

```
score = w_trend * trend_flag + w_mom3 * z(mom3) + w_mom12 * z(mom12)
      + w_rs * z(rs3) + w_near_high * near_high
trend_flag = +1 se sopra la media 200, -1 se sotto
z(x)       = (x - media degli asset) / deviazione standard degli asset
near_high  = 1 + distanza dal massimo a 52 settimane (-0,20 = 20% sotto il massimo)
```

Pesi di partenza: trend 1.0, mom3 1.0, mom12 0.5, rs3 1.0, near_high 0.5.

## Filtri (con conteggio dichiarato)

- volume relativo sotto `min_relative_volume` (default 0.5): tolto dal punteggio, nome dichiarato nel report;
- volatilità a 20 giorni sopra `max_volatility_20d` (default 0.80): tolto, conteggiato;
- volume non disponibile per un asset: l'asset resta, la riga dichiara `volumenon disponibile` per quel solo asset.

## Motivo in italiano (tre pezzi, dai numeri)

Ogni riga si apre in dashboard e nel report con tre pezzi costruiti dai
valori calcolati, mai frasi fisse:

```
sopra la media 200 da 45 giorni · forza 3 mesi +18,2% · volatilità 20 giorni 14,1% (bassa)
```

Il primo pezzo usa i giorni consecutivi sopra/sotto la media 200; il
secondo la forza a 3 mesi con segno e virgola italiana; il terzo la
volatilità a 20 giorni con la banda dichiarata.

## Dato vecchio

Se l'ultima seduta in cache è più vecchia di 3 sedute rispetto alla data
più recente nella scansione, l'asset va in «dato non aggiornato» e **non**
entra nel punteggio. I dati sono giornalieri: la freschezza si misura in
sedute, non in minuti.

## Limiti dichiarati

- Il volume è quello della fonte che ha risposto (Coinbase per le crypto,
  Yahoo per gli altri); unità diverse fra fonti, ma il rapporto
  ultima/media 20 è dentro la stessa fonte.
- La cache è giornaliera: niente dati intraday, niente «ora» più fine del giorno.
- Il punteggio è descrittivo: non è una previsione e non è un consiglio.
- Paper trading: nessun rendimento è promesso.

## Misure reali (Block 31, 2026-12-13)

- Scansione con rete: 60,1 s per aggiornare i 17 asset; calcolo 0,08 s.
- Scansione da cache (`--cached`): 0,04 s di calcolo, 0 s di rete.
- Volume misurato per 17/17 asset. Il filtro volume ha tolto 5 asset
  (BNB, ETH, BTC, XRP, SOL). Il filtro volatilità ne ha tolti 0.
- Dashboard a 320 px e a zoom 200% (640 px CSS a 2x): `scrollWidth`
  uguale alla larghezza, zero trabocco orizzontale, 10 righe e 9 colonne.
