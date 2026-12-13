# Scanner (Block 30) — solo fatti, nessuna previsione

Lo scanner guarda tutti i mercati presenti nella cache locale
(`user_data/universe/`, 17 asset scaricati con la catena Block 27:
Twelve Data → Finnhub → Yahoo, più CoinGecko e Coinbase per le crypto)
e calcola, per ogni asset, solo fatti passati:

- trend rispetto alla media mobile a 200 giorni e da quanti giorni è sopra;
- forza a 1, 3 e 12 mesi (variazione di prezzo sul periodo);
- volatilità realizzata a 20 sedute (deviazione standard dei rendimenti, annualizzata);
- volume relativo (volume dell'ultima seduta / media delle ultime 20);
- distanza dai massimi e dai minimi a 52 settimane;
- forza relativa contro S&P 500 a 3 mesi.

Nessun punteggio prevede il futuro: ordina solo questi fatti.

## Formula del punteggio (pesi in `configs/scanner.json`)

```
score = w_trend * trend_flag + w_mom3 * z(mom3) + w_mom12 * z(mom12)
      + w_rs * z(rs3) + w_near_high * near_high
trend_flag = +1 se sopra la media 200, -1 se sotto
z(x)       = (x - media degli asset) / deviazione standard degli asset
near_high  = 1 + distanza dal massimo a 52 settimane (0 = al massimo... -0.20 = 20% sotto)
```

Pesi di partenza: trend 1.0, mom3 1.0, mom12 0.5, rs3 1.0, near_high 0.5.

## Filtri (con conteggio dichiarato)

- volume relativo sotto `min_relative_volume` (default 0.5): tolto;
- volatilità a 20 giorni sopra `max_volatility_20d` (default 0.80): tolto;
- volume non misurato (`volume non misurato`): l'asset resta, ma la riga lo dichiara. La cache storica non ha i volumi, quindi questo è il caso normale finché non arriva una fonte con volumi.

## Dato vecchio

Se l'ultima seduta in cache è più vecchia di 3 sedute rispetto alla data più recente nella scansione, l'asset va in «dato non aggiornato» e **non** entra nel punteggio. I dati sono giornalieri: una chiusura azionaria ha già un giorno di vita per costruzione, quindi la freschezza si misura in sedute, non in minuti.

## Comandi (copiabili)

```bash
nottra-quant scan
nottra-quant scan --top 5
nottra-quant scan --market crypto
nottra-quant scan --market azioni
nottra-quant scan --min-volume 0.8
nottra-quant scan --no-refresh
nottra-quant scan --json
```

- `scan` aggiorna la cache con la catena fonti (pausa minima 0,35 s fra richieste) e scrive `reports/block30.md` + `.json`;
- `--no-refresh` usa solo la cache locale (niente rete);
- `--json` stampa il risultato completo in JSON.

Ogni riga mostra l'ora del dato (`data_at`). Il report dichiara quanto
tempo ha impiegato la scansione.
