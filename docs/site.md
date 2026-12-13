# Sito pubblico (Block 33)

Il primo pezzo pubblico e gratis: una pagina statica con i dati veri
dello scanner. Niente account, niente modulo email (verra' dopo),
niente analytics, niente cookie, niente font o immagini esterni.
Solo file locali in `site/`.

## Pagine

- `site/index.html` — tabella scanner: 17 mercati con nome,
  punteggio, trend, forza a 1/3/12 mesi, volatilita', volume relativo
  e data/ora del dato. Ricerca e ordinamento per colonna in
  JavaScript semplice, senza framework e senza CDN. Clic su una riga:
  motivo in italiano gia' prodotto dallo scanner.
- `site/come-funziona.html` — per ogni colonna: cosa e', come si
  calcola, quando sbaglia. Italiano semplice.
- `site/limiti.html` — cosa il software non sa fare.

Ogni pagina porta lo stesso testo legale fisso:

> nottra-quant è un software di analisi e di simulazione. Non fornisce
> consulenza finanziaria e non esegue ordini. Tutti i risultati sono
> calcolati su dati storici in paper trading. I rendimenti passati non
> dicono nulla sul futuro. L'uso è a proprio rischio.

## Comandi (copiabili)

```bash
nottra-quant site-build
nottra-quant site-build --json
nottra-quant scan --top 17
```

- `site-build`: rigenera `site/` da `reports/block31.json` (scansione
  vera). Se il file manca o la scansione e' piu' vecchia di 4 giorni,
  la pagina mostra "DATO NON AGGIORNATO" e nessun numero: mai dati
  inventati.
- Peso: indice 14.051 byte, totale sito 22.095 byte (misurato il
  2026-12-13), sotto il tetto di 100 KB.

## Aggiornamento automatico

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\rebuild_site.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\register_site_task.ps1
```

- `rebuild_site.ps1`: fa una scansione vera, poi rigenera il sito.
  Se la scansione fallisce, si ferma e `site/` resta coi dati vecchi
  e la loro data in chiaro.
- `register_site_task.ps1`: crea il task pianificato
  `NottraQuant-SiteDaily` (ogni giorno alle 19:00). Il task rigenera
  solo in locale. La pubblicazione resta manuale: nessun token
  dell'account vive nel task.

## Pubblicazione

```bash
cd site
npx vercel --prod --yes
```

Progetto Vercel separato `site` (alias pubblico
`site-jade-eight-50.vercel.app`); `nottra.is-a.dev` non e' toccato.
Nota misurata il 2026-12-13: Vercel ha creato il progetto col nome
cartella (`site`) anche con `--name`; l'indirizzo
`nottra-quant-web.vercel.app` risponde 302 alla pagina di accesso
Vercel (protezione deploy attiva), quindi il link pubblico pulito e'
l'alias del progetto. Per un nome pulito serve aggiungere il dominio
al progetto da dashboard (`vercel domains add`).

## Limiti dichiarati

- Dati giornalieri storici, non prezzi in tempo reale.
- Il punteggio ordina il passato. Non prevede il futuro.
- Nessun dato personale e' raccolto: nessun cookie, nessun analytics.
- Se una scansione fallisce, il sito mostra lo stato di dato non
  aggiornato invece di numeri vecchi spacciati per nuovi.
