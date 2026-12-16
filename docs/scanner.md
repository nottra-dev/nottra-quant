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

---

# Scanner Block 51 — 29 mercati, motivi con numeri, esito storico e punteggio

Il Blocco 51 aggiunge uno scanner largo e indipendente in
`nottra_quant/scanner51.py`, configurato in `configs/scanner51.json`.
Il vecchio `scan` (Block 30/31) resta invariato per i test e i comandi
storici; il nuovo comando è `scan51`, la sezione dashboard è `#scanner`
e l'API è `/api/scanner51`.

## Mercati e fonti (29, tutte gratuite, nessuna chiave)

I 17 già seguiti: BTC, ETH, SOL, BNB, XRP, GOLD, SILVER, OIL, SP500, SPY,
QQQ, IWM, EFA, TLT, GLD, AAPL, MSFT. Aggiunti 12 dalla fonte gratuita:
indici NASDAQ (^IXIC), DOW (^DJI), DAX (^GDAXI), FTSE (^FTSE) e azioni
NVDA, AMZN, GOOGL, META, TSLA, JPM, V, KO.

- Crypto (5): Coinbase Exchange, candele pubbliche giornaliere 1g.
- Azioni, indici, ETF, materie prime (24): Yahoo Finance chart API
  pubblica, candele 1g, senza chiave.
- Per ogni riga: prezzo live con orario ISO UTC (`price_at`), variazione
  percentuale rispetto alla chiusura precedente, segnale, regola, fonte
  citata e stato della fonte (`ok`, `degradata`, `cache`, `giu`).
- La cache locale è in `user_data/scanner51/*.csv` + `meta.json`
  (ignorata da git). L'aggiornamento è incrementale: riparte da 5 giorni
  prima dell'ultima candela in cache e unisce senza duplicati.

## Regole e motivi veri

Tutte le regole usano l'ultima candela giornaliera **chiusa** (la barra di
oggi in corso viene scartata da `closed_frame`).

| regola | direzione | condizioni misurate |
| --- | --- | --- |
| R1_TREND_UP | rialzista (long) | chiusura > SMA50 > SMA200, RSI 14 tra 50 e 70, volume ≥ 1,2× media 20 precedenti |
| R2_PULLBACK_UP | rialzista (long) | chiusura > SMA200, SMA50 > SMA200, chiusura ≤ SMA20, RSI 14 tra 35 e 55, volume ≥ 0,8× media 20 precedenti |
| R3_TREND_DOWN | ribassista (short) | chiusura < SMA50 < SMA200, RSI 14 tra 30 e 50, volume ≥ 1,2× media 20 precedenti |

Ogni segnale porta il motivo con i numeri reali e la regola che l'ha
generato. Esempio dalla scansione vera del 2026-12-15:

```
V · R1_TREND_UP: RSI 54,9; prezzo +3,8% rispetto alla media 50;
prezzo +20,0% rispetto alla media 200; media 50 sopra media 200;
volume 1,28 volte la media 20
KO · R2_PULLBACK_UP: RSI 41,4; prezzo -2,9% rispetto alla media 20;
prezzo +9,8% rispetto alla media 200; media 50 sopra media 200;
volume 1,00 volte la media 20
```

Mai un «buy» secco: anche quando nessuna regola scatta, il motivo elenca
RSI, distanza dalle medie e volume (o dichiara `non misurato`).

## Esito storico delle regole (ultimi 30, 60 e 100 segnali)

Per ogni regola si prendono tutti i segnali chiusi generati su tutti i 29
mercati (stessa regola, stesso calcolo) e si guardano solo i segnali con
esito già concluso. Ingresso alla chiusura del segnale; target +2% per i
long, −2% per gli short; il target è colpito se il massimo (long) o il
minimo (short) delle successive 20 candele giornaliere chiuse lo tocca;
altrimenti uscita alla chiusura della 20ª candela. Nessun costo, nessuna
leva. Per ogni finestra si pubblicano: quanti segnali hanno toccato il
target, percentuale, guadagno medio su tutti i segnali chiusi (non solo
vincenti), tempo medio in barre. Se una finestra ha meno di 30/60/100
segnali valutati, il valore è `non misurato` con il motivo. I segnali
troppo recenti per avere 20 barre future sono esclusi (nessun lookahead).

Misure reali del 2026-12-15 (segnale più recente 2026-11-23, 29/29
punteggi misurati, punteggio medio 57,4, 29/29 mercati che passano il
costo; fonti: Coinbase 5 ok/0 errori, Yahoo 24 ok/0 errori; giro di
aggiornamento dalla rete 25,7 s in CLI e 48,2 s nel refresh automatico
della dashboard):

| regola | chiusi | finestra | target colpito | guadagno medio | tempo medio |
| --- | --- | --- | --- | --- | --- |
| R1_TREND_UP | 4082 | 30 | 20/30 (66,67%) | −0,579% | 9,80 barre |
| R1_TREND_UP | 4082 | 60 | 43/60 (71,67%) | −0,355% | 8,62 barre |
| R1_TREND_UP | 4082 | 100 | 81/100 (81,00%) | +0,499% | 7,54 barre |
| R2_PULLBACK_UP | 9847 | 30 | 9/30 (30,00%) | −8,008% | 14,47 barre |
| R2_PULLBACK_UP | 9847 | 60 | 28/60 (46,67%) | −5,747% | 11,32 barre |
| R2_PULLBACK_UP | 9847 | 100 | 47/100 (47,00%) | −6,158% | 11,66 barre |
| R3_TREND_DOWN | 1746 | 30 | 28/30 (93,33%) | +1,131% | 6,60 barre |
| R3_TREND_DOWN | 1746 | 60 | 44/60 (73,33%) | −1,522% | 9,53 barre |
| R3_TREND_DOWN | 1746 | 100 | 71/100 (71,00%) | −1,703% | 9,08 barre |

Il guadagno medio negativo di R2 è un dato vero: la maggior parte dei
segnali R2 non tocca il +2% e chiude in perdita dopo 20 barre. Non è
nascosto e non è aggiustato.

## Punteggio qualità 0–100 (5 componenti cliccabili)

Formula in una riga (anche nel report e nella scheda):

```
punteggio = 25% forza del trend + 20% volume + 20% volatilità
          + 20% regime + 15% costo
```

Ogni componente va da 0 a 100 ed è una funzione lineare con estremi
dichiarati; il punteggio è la somma pesata. Se una componente non è
misurata (dati mancanti, candele insufficienti, divisione per zero), il
punteggio totale è `non misurato` e le componenti mancanti sono elencate.

| componente | peso | come si calcola (0 → 100) |
| --- | --- | --- |
| Forza del trend | 25 | ADX 14: ≤10 → 0; 10–40 lineare; ≥40 → 100 |
| Volume | 20 | volume ultima candela / media 20 precedenti: ≤0,5 → 0; 0,5–2,0 lineare; ≥2,0 → 100 |
| Volatilità | 20 | volatilità annualizzata 20 sedute: ≤20% → 100; 20–80% lineare; ≥80% → 0 |
| Regime | 20 | `in movimento` → 100; `instabile` → 50; `piatto` → 0 |
| Costo | 15 | ATR 14% rispetto alla soglia costo 3× costo totale (0,2083% → 0,6250%): ≤1× soglia → 0; 1×–3× lineare; ≥3× → 100 |

In dashboard e nella scheda del mercato ogni componente ha una barra e si
apre al clic (o con Invio/Spazio): mostra valore 0–100, peso, formula,
numeri grezzi e stato. Nel sito pubblico la stessa scheda è in forma
compatta senza link esterni.

## Coerenza con il motore anti-perdita

Ogni segnale che scatta viene passato a `antiloss.evaluate_entry` con la
configurazione e lo stato reali del motore, su una copia. Se tutti i
controlli passano la riga è `ingresso valido`; se uno fallisce la riga è
`scartato` con `blocked_by` (es. `cost_filter`, `regime_filter`,
`portfolio_stop`, `loss_streak`, `sizing`) e il motivo leggibile della
regola che l'ha fermato. I controlli del costo sono visibili anche sui
mercati senza segnale (`cost_ok`, `cost_check`) e alimentano il filtro
«solo mercati che passano il costo». Un dato fermo (`stale_data`) forza
`scartato` anche se il segnale tecnico era valido. La scansione reale del
2026-12-15 ha prodotto: 2 ingressi validi (V, KO), 3 scartati (AAPL, DAX,
AMZN fermati da `regime_filter`), 24 senza segnale, 0 non misurati.

## Dashboard e aggiornamento live

Sezione `#scanner` della dashboard (`nottra_quant/dashboard.py` +
`design_css.py`):

- ricerca testuale, ordinamento, filtri: solo ingressi validi, solo mercati
  che passano il costo, direzione (tutte / rialzista / ribassista);
- conteggi e ultimo giro (`#scan51-updated`), stato delle fonti con
  conteggi ok/falliti/cache, storico degli ultimi giri (`#scan51-runs`);
- scheda per mercato con grafico SVG delle ultime 60 candele chiuse,
  prezzo con orario, variazione, candela chiusa, fonte, motivo, controlli
  anti-perdita, punteggio con componenti cliccabili ed esito storico
  30/60/100 della regola;
- pulsante «Aggiorna ora» e polling automatico: `GET /api/scanner51`
  restituisce l'ultimo giro; `?auto=1` aggiorna se il report ha più di
  `refresh_max_age_s` (300 s); `?force=1` forza il giro. Il refresh usa un
  lock: se un altro giro è in corso restituisce l'ultimo risultato buono
  senza sovrapporsi. Se la rete cade, l'ultimo risultato buono resta
  visibile con `refresh_error` dichiarato.

File runtime (ignorati da git):

- `paper/scanner51/latest.json`: ultimo giro completo, sempre aggiornato;
- `paper/scanner51/history.jsonl`: storico compatto degli ultimi 200 giri
  (orario, modalità, conteggi, stato fonti, durata).

`load_latest51` preferisce `latest.json`, poi `reports/block51.json`; se
mancano entrambi la dashboard risponde con `available=false` e il motivo.

## Comandi Block 51

```bash
nottra-quant scan51                  # aggiorna dalla rete e scrive report/runtime
nottra-quant scan51 --cached         # solo cache locale, nessuna rete
nottra-quant scan51 --no-refresh     # alias di --cached
nottra-quant scan51 --json           # report JSON completo su stdout
nottra-quant scan51 --config FILE    # configurazione alternativa
```

Report: `reports/block51.json` e `reports/block51.md`. Runtime:
`paper/scanner51/latest.json` e `history.jsonl`. Sito pubblico:
`site/index.html`, sezione «Scanner Block 51» generata da
`site_generator.render_block51_section()` con gli stessi numeri veri,
senza URL esterni e mantenendo l'indice sotto 100 KB (vincolo Block 33).

## Casi limite e test

`tests/test_block51.py` copre con dati sintetici e finti, senza rete:

- ogni componente del punteggio (valori esatti, estremi, pesi, somma,
  componente mancante → `non misurato`, soglia costo zero);
- motivi con numeri per R1/R2/R3 e assenza di «buy» secco;
- esito storico: target long/short, uscita a scadenza, storico corto →
  `non misurato`, nessun lookahead (mutare barre future recenti non cambia
  i segnali chiusi);
- casi limite: dati mancanti, dati incompleti, fonte giù con e senza
  cache, candele insufficienti, mercato fermo (crypto e non), volume zero
  e divisione per zero, prezzi piatti;
- coerenza motore: blocco costo, blocco regime, stop di portafoglio,
  ingresso valido con controlli disattivati;
- cache corrotta, meta corrotta, refresh incrementale, fallback cache;
- runtime: scrittura latest/history, limite storico, file corrotto,
  fallback al report, `ensure_fresh51` automatico/forzato/errore/lock;
- dashboard e sito: controlli presenti, sezione pubblica con report vero
  e sintetico `non misurato`, nessun URL esterno.

## Verifica a occhio a 390 px (chiusura del buco del Block 47)

Controllo in browser vero (Playwright, Chromium) sulla dashboard locale a
390 × 844 px: apertura della sezione Scanner, ricerca (`KO` con filtro
«solo ingressi validi» → 1 riga), filtro direzione `rialzista` → 5 righe
(V, KO, AAPL, DAX, AMZN), filtro costo → 29 righe, ordinamento per prezzo
(DOW, BTC, DAX in testa), clic sulla scheda V e sulla componente Volume
(aria-expanded=true, dettaglio con formula e valore grezzo).
Misure a 390 px: `window.innerWidth` 390, `document.documentElement.scrollWidth`
375 (nessuno scorrimento orizzontale della pagina), contenitore tabella
`clientWidth` 320 e `scrollWidth` 320, nessun elemento della scheda oltre il
bordo destro. Sotto 640 px la tabella diventa elenco di schede compatte
con motivo, punteggio, stato e pulsante Scheda. Screenshot: 
`docs/block51-scanner-390.png` (vista alta) e
`docs/block51-scanner-390-scheda.png` (scheda V a 390 px), insieme a
`docs/block51-scanner-dashboard.png` e `docs/block51-scanner-scheda.png`
(desktop 1440 px).
