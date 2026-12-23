# Blocco 65 - Favicon, meta description e dashboard mobile più leggera

Tre ritocchi piccoli, nessuna funzione nuova, nessun numero o calcolo cambiato.
Restano le 8 sezioni della dashboard, il video 3D della moneta, tutte le funzioni e
le animazioni del Blocco 64. Solo paper trading.

## Cosa è stato fatto

### 1. Favicon vera su sito e dashboard

- Nuovi file in `site/`: `favicon.ico` (16/32/48 px, 7.405 byte), `favicon.svg` (moneta oro con B, 389 byte), `apple-touch-icon.png` (180 px, 17.541 byte). Sono immagini vere, non vuote.
- Tutte le 22 pagine del sito (`site/*.html` e `site/en/*.html`, 11 IT + 11 EN) e la dashboard hanno nell'`<head>`:
  `<link rel="icon" href="/favicon.ico" sizes="any">`,
  `<link rel="icon" href="/favicon.svg" type="image/svg+xml">`,
  `<link rel="apple-touch-icon" href="/apple-touch-icon.png">`.
- `nottra_quant/dashboard.py`: nuove rotte `/favicon.ico`, `/favicon.svg`, `/apple-touch-icon.png` servite da `site/` con `Cache-Control: max-age=86400`.
- `nottra_quant/site_generator.py` e `nottra_quant/site_en.py`: costante `FAVICON_LINKS` usata da `_page` e `_en_page`, e inserita nelle 22 pagine statiche.

### 2. Meta description IT/EN per ogni pagina

- `nottra_quant/site_generator.py`: `PAGE_DESCRIPTIONS` con una descrizione italiana diversa per pagina (index, grafico, risultati, perche, trasparenza, come-funziona, limiti, qualita, confronto, robustezza, verifiche). `_page(..., description=None)` inserisce `<meta name="description">`.
- `nottra_quant/site_en.py`: `EN_DESCRIPTIONS` con le stesse 11 pagine in inglese, testi diversi dall'italiano; `_en_page(..., description=None)` inserisce il tag.
- Le 22 pagine statiche in `site/` e `site/en/` hanno il tag aggiornato (stesso testo dei generatori).
- Dashboard: meta description aggiunta nell'`<head>` della pagina (`nottra_quant/dashboard.py`), più `robots.txt` con `User-agent: *` / `Allow: /`. Il `Disallow: /` precedente faceva fallire il controllo Lighthouse `is-crawlable` (SEO 63); con `Allow: /` la SEO della dashboard arriva a 100. Il `robots.txt` è servito solo dalla dashboard locale (rotta `/robots.txt`), non dal sito statico.

### 3. Dashboard mobile più leggera (senza togliere funzioni né video 3D)

- `nottra_quant/dashboard_v63.py`: nuovo blocco `BLOCK65_BOOT_JS`, piccolo, attivo subito. Contiene: helper `esc`/`num`/`pct`, la funzione `__b65LoadLegacy()`, il listener UI con filtro sulle sezioni `.v63-sec`, la fetch di `/api/mode` per il banner e l'aggiornamento di `updated-at`.
- Lo script vecchio della dashboard (circa 148 KB) resta nella pagina dentro `<script type="text/plain" id="b65-legacy-src">` e **non viene eseguito all'avvio**. Viene iniettato come script solo quando si apre una sezione `v63-sec` (o quando serve `postJson` in `v63Act`).
- `v63WhenOpen`: i dati di Segnali (`segnali-oggi`) e Operazioni (`operazioni-paper`) si caricano solo quando si apre la sezione. L'intervallo da 5 s aggiorna Oggi sempre e Operazioni solo se la sezione è aperta.
- Dimensione dello script attivo all'avvio: 15.563 byte invece di circa 162 KB.
- All'avvio restano: documento, poster, `/api/mode`, `/api/price`, `/api/status-page`, `/api/activity?limit=1`, `/api/risk`, favicon (e il video mobile dopo l'inattività) = 11 richieste, 5 API.
- Bug trovato e corretto: il `<details class="scan51-runs" id="scan51-diff-details" open>` annidato faceva scattare il listener all'avvio; il filtro `t.classList.contains("v63-sec")` lo evita.
- Nota: Chromium/Edge ricorda lo stato `<details open>` tra ricariche nella stessa scheda; per le misure "prima apertura" serve un profilo nuovo.

## Verifiche misurate

### Lighthouse 13 (Edge headless, `http://127.0.0.1`)

Comando: `lighthouse <URL> --only-categories=performance,accessibility,best-practices,seo --output=json` con `CHROME_PATH` su Microsoft Edge headless; per desktop `--preset=desktop`. 23 pagine toccate (22 sito + dashboard) × 2 modalità = 46 run "prima" e 46 run "dopo", in sequenza. Il "prima" è stato misurato sulla copia del sito e sulla dashboard precedenti, prima delle modifiche.

**Dashboard (la pagina che doveva dimagrire)**

| Dashboard | Prima | Dopo |
| --- | --- | --- |
| Performance mobile | 64 | 92 / 96 / 96 (3 run) |
| Performance desktop | 99 | 99 |
| Accessibility | 100 / 100 | 100 / 100 |
| Best-practices | 96 / 96 | 100 / 100 |
| SEO | 82 / 90 | 100 / 100 |
| LCP mobile / desktop | 2,0 s / 0,5 s | 2,3 s / 0,8 s |
| TBT mobile / desktop | 1.580 ms / 0 ms | 270 / 110 / 60 ms / 0 ms |
| Richieste mobile / desktop | 422 / 474 | 11 / 19 |
| Chiamate API mobile / desktop | 417 / 469 | 5 / 13 |

- Il TBT mobile scende da 1.580 ms a 60-270 ms. Le richieste scendono da 422 a 11 (5 API) e da 474 a 19 (13 API).
- Nel run "dopo" del completo la dashboard aveva SEO 63 perché c'era ancora `Disallow: /` in `robots.txt`. Dopo la correzione a `Allow: /`, i 3 run successivi danno SEO 100, best-practices 100 e performance 92/96/96.
- I controlli performance ancora segnalati sono `cache-insight` (nessuna cache), `unminified-javascript`, `unused-css-rules`, `bf-cache`: CSS/JS inline della dashboard, non toccati oltre al caricamento differito.

**Sito (22 pagine)**

| Voce | Prima | Dopo |
| --- | --- | --- |
| SEO (tutte le 22 pagine, mobile/desktop) | 90 / 90 | 100 / 100 |
| Best-practices (tutte, mobile/desktop) | 96 / 96 | 100 / 100 |
| Accessibility (tutte, mobile/desktop) | 100 / 100 | 100 / 100 |
| Performance mobile | 100 tranne it-index 85, it-grafico 96, en-grafico 98 | 100 su 20 pagine; it-grafico 87, en-grafico 86 |
| Performance desktop | 100 su tutte | 100 su tutte |

Numeri veri e motivi dei valori sotto 100:

- Le uniche pagine del sito sotto 100 di performance sono `grafico` IT ed EN su mobile: 87 (IT) e 86 (EN) nel run finale, con TBT 520 ms e 540 ms; prima 96 (IT, TBT 230 ms) e 98 (EN, TBT 170 ms). La causa è lo script inline non minificato del grafico (`unminified-javascript`, `total-byte-weight`, `total-blocking-time`), codice precedente al Blocco 65 e non toccato. La macchina in questa fase usa Edge headless a 30 Hz (vedi FPS) e i punteggi mobile di questa pagina variano di più tra run: nei run precedenti del "dopo" erano IT 76/87 e EN 86/91, e lo script del grafico non è cambiato. Anche il "prima" aveva la stessa pagina come unica sotto 100 su mobile (it-index 85 in un run isolato, poi 100 nel redo).
- `it-index` mobile: 99 nel run completo, 100 nel redo successivo (LCP 1,2 s, TBT 0 ms); `en-index` mobile 100; `it-qualita` desktop 99 nel run completo (speed-index) e 100 nel redo.
- Lighthouse avvisa che la CPU del dispositivo è più lenta di quanto il test si aspetti; questo può abbassare il punteggio di performance mobile.

### Comportamento della dashboard (Edge headless via CDP, profilo pulito)

- All'apertura: `legacy: false`, 2 tag script (attivo 15.563 byte + sorgente leggera 148.142 byte in `text/plain`), prezzo leggibile, modalità `PAPER — simulazione, nessun ordine reale`, 11 richieste, 5 API.
- Dopo l'apertura di una sezione: `legacy: true`, 3 tag script, testo di stato 404 caratteri, 30 righe nella tabella scanner.
- Apertura di Segnali: 29 righe dopo circa 3 secondi (screenshot `dashboard-390-segnali-open.png`).
- Errori in console: 0 su tutte le 23 pagine.
- Reduced motion: su `it/index`, `en/index` e dashboard classe reveal assente, `data-b64` = 0, `opacity` 1, `transform: none`, `transition` 0 s.

### Schermi 390/768/1440 e zoom 200% (Edge headless via CDP)

- 23 pagine (22 sito + dashboard) × 6 configurazioni (390×844, 768×1024, 1440×900, più zoom 200% simulato a 195/384/720 px CSS a DPR 2): 0 overflow orizzontale della pagina, 0 elementi fuori schermo, 0 testi tagliati. 138 configurazioni controllate.
- I contenitori interni che scorrono sono voluti e già del Blocco 64 (es. tabella di `risultati` a 390, `table-wide` di `robustezza`, tabelle della dashboard).

### axe-core 4.14.1

- 23 pagine × 2 viewport (390×844 e 1440×900): 0 violazioni su tutte (46 esecuzioni).

### Frame rate allo scroll (Edge headless via CDP, 4 s di scroll continuo)

| Prova | Frame | FPS medio | p50 / p95 | Frame max | Frame >33 ms | Long task |
| --- | --- | --- | --- | --- | --- | --- |
| Sito index 390×844 | 122 | 30,35 | 33,3 / 33,4 ms | 33,4 ms | 120 | 0 |
| Sito index 1440×900 | 122 | 30,33 | 33,3 / 33,4 ms | 33,4 ms | 120 | 0 |
| Dashboard 1440×900 | 122 | 30,39 | 33,3 / 33,4 ms | 33,5 ms | 120 | 0 |
| Dashboard 390×844 | 122 | 30,33 | 33,3 / 33,4 ms | 33,5 ms | 120 | 0 |

- In questa fase Edge headless su questo PC gira a 30 Hz anche su una pagina vuota (rAF p50 33,3 ms, verificato con `cdp65raf.mjs`): quindi 30 FPS è il tetto dell'ambiente, non un calo della pagina. I frame sono stabili (p50 33,3 ms, max 33,5 ms) e i long task sono 0. Il riferimento 60 FPS del Blocco 64 resta valido per quel periodo.
- Elementi rivelati allo scroll: index 17/17, en/index 17/17, dashboard 13/13, risultati 24/26 (i 2 restanti sono fuori dalla finestra di scroll di 4 s), qualita 6/6; nessun elemento invisibile dentro lo schermo (`hiddenVisible` 0).

### Test

- Nuovi test `tests/test_block65.py` (6 test): favicon reali (magic bytes ICO/SVG/PNG), meta description + link favicon su tutte le 22 pagine IT/EN (IT diverso da EN), generatori con descrizioni e favicon, pagina della dashboard leggera con legacy inattivo in `text/plain` e filtro `v63-sec`, server che serve favicon, `robots.txt` con `Allow: /` e descrizione.
- Test esistenti delle aree toccate: `pytest tests/test_block65.py tests/test_block64.py tests/test_block63.py tests/test_block33.py tests/test_block28.py tests/test_block34.py tests/test_block14.py tests/test_block47.py -q --no-cov` → 71 passed.
- Senza `--no-cov` il sottogruppo non passa il gate di copertura 80% (solo perché è un sottoinsieme: 25%); il gate si applica alla suite completa.
- `ruff check` pulito su `nottra_quant/site_generator.py`, `nottra_quant/site_en.py`, `nottra_quant/dashboard.py`, `nottra_quant/dashboard_v63.py`, `tests/test_block65.py`.

## Screenshot (`docs/block65/`)

13 PNG: `dashboard-1440.png`, `dashboard-390.png`, `dashboard-390-segnali-open.png` (29 righe), `dashboard-390-dettagli-open.png`, `dashboard-zoom200-390.png`, `dashboard-390-reduced-motion.png`, `site-index-1440.png`, `site-index-1440-scroll.png`, `site-index-390.png`, `site-index-390-scroll.png`, `site-index-390-reduced-motion.png`, `site-qualita-1440.png`, `site-en-index-1440.png`.

Sono state guardate `dashboard-390.png`, `dashboard-390-dettagli-open.png`, `dashboard-390-segnali-open.png`, `site-index-1440.png`: favicon presente, 8 sezioni, video e poster al loro posto, testo leggibile.

## Deploy e GitHub

- Deploy Vercel produzione da `site/`: `vercel deploy --prod --yes`. Alias `https://site-jade-eight-50.vercel.app`.
- Verifica HTTP con `curl -L`: `/`, `/index`, `/grafico`, `/en/index`, `/favicon.ico`, `/favicon.svg`, `/apple-touch-icon.png` → 200; sulle pagine online sono presenti `<meta name="description">` e i `<link rel="icon">`.
- La dashboard non è su Vercel: è locale (porta 8011 in queste misure).
- Push GitHub: non riuscito. `git push origin main` risponde `remote: Invalid username or token. Password authentication is not supported for Git operations.` Il commit locale `083266f` è fatto; serve un token GitHub nuovo per il push.

## Cose non misurate / limiti

- Lighthouse eseguito in locale su `127.0.0.1` (non sul dominio Vercel), Edge headless, in sequenza; i punteggi di performance mobile variano di qualche punto tra run (grafico IT 76-87-96, EN 86-91-98).
- L'avviso Lighthouse sulla CPU più lenta del previsto: la macchina e Edge headless in questa fase sono a 30 Hz; il confronto col Blocco 64 (60 Hz) non è un confronto a pari ambiente.
- Zoom 200% simulato dimezzando la larghezza CSS del viewport (195/384/720 px a DPR 2), non col comando zoom del browser.
- axe eseguito a 390 e 1440 px, non a 768 px né a zoom 200%.
- Nessuna prova su un telefono fisico.
- La suite pytest completa non è stata eseguita (solo i 71 test delle aree toccate).
- Solo paper trading. Nessun soldo vero. Nessun consiglio finanziario.

## File prodotti

- `nottra_quant/site_generator.py` (`PAGE_DESCRIPTIONS`, `FAVICON_LINKS`, meta description + favicon in `_page`)
- `nottra_quant/site_en.py` (`EN_DESCRIPTIONS`, meta description + favicon in `_en_page`)
- `nottra_quant/dashboard.py` (meta description, rotte `/robots.txt`, `/favicon.ico`, `/favicon.svg`, `/apple-touch-icon.png`)
- `nottra_quant/dashboard_v63.py` (`BLOCK65_BOOT_JS`, caricamento differito dello script legacy e dei dati Segnali/Operazioni, filtro `v63-sec`)
- `site/*.html`, `site/en/*.html` (22 pagine con meta description e link favicon)
- `site/favicon.ico`, `site/favicon.svg`, `site/apple-touch-icon.png`
- `tests/test_block65.py`
- `docs/block65/*.png` (13 screenshot)
- `reports/block65.md`
- `README.it.md`, `docs/index.md`, `docs/roadmap.md` (aggiornati)
