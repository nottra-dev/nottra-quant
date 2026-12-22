# Blocco 64 - Animazioni leggere allo scroll e rifinitura del design

## Cosa è stato fatto

- Animazioni di comparsa graduale allo scroll su tutte le 22 pagine del sito pubblico collegate dalla nav (`site/*.html` e `site/en/*.html`: index, grafico, risultati, perche, trasparenza, come-funziona, limiti, qualita, confronto, robustezza, verifiche) e sulla dashboard locale.
- Un solo blocco condiviso in `nottra_quant/design_css.py`: `BLOCK64_SITE_CSS`, `BLOCK64_DASH_CSS`, `BLOCK64_REVEAL_CSS`, `BLOCK64_REVEAL_JS` e la funzione idempotente `inject_block64(html, css)`.
- `nottra_quant/site_generator.py` e `nottra_quant/site_en.py` aggiungono CSS e script a tutte le pagine generate; `nottra_quant/dashboard_v63.py` aggiunge CSS e script alla dashboard; le 22 pagine statiche hanno lo stesso `<style id="b64-style">` e `<script id="b64-reveal">`.
- Animazione: solo `opacity` e `transform: translate3d(0,14px,0)`, transizione 0,42 s, ritardo a scaletta 45 ms sulle card. Usa `IntersectionObserver` (`rootMargin: 0px 0px -6% 0px`, `threshold: 0.05`) e smette di osservare dopo la comparsa. Nessuna libreria esterna, nessuna richiesta di rete, nessuna animazione di layout.
- Lo script misura gli elementi prima di scrivere nel DOM e parte dopo `DOMContentLoaded` + doppio `requestAnimationFrame`: nessun reflow forzato in caricamento (Lighthouse `forced-reflow-insight` vuoto).
- Con `prefers-reduced-motion: reduce`: lo script esce subito, non mette `data-b64` né la classe `b64-reveal`, e il CSS forza `opacity:1`, `transform:none`, `transition:none`. Contenuto subito visibile.
- Design scuro con accento oro (`--gold:#d4a017`, `--gold-hi:#f2c94c`, `--gold-lo:#8a6d1f`): sito con barra oro sul titolo dell'intestazione, bordo intestazione, sezioni e card con bordo `#262e38` e raggio 10 px, barretta oro sui titoli di sezione, hover nav/tabelle, footer con bordo; dashboard con bordo inferiore nell'hero, card di Oggi con bordo superiore oro, etichette in maiuscolo, hover su summary/pulsanti/nav, numeri tabellari. `SHARED_CSS` non è stato toccato e non ci sono gradienti né `backdrop-filter`.
- Restano tutte le 8 sezioni della dashboard v63, il video 3D della moneta (poster, webm/mp4, `/assets/3d/`), le funzioni e la logica paper. Nessun numero o calcolo è cambiato.
- Correzioni necessarie per le verifiche (senza cambiare i numeri):
  - `aria-sort` spostato dal `button` al `th` nella tabella ordinabile di `risultati` (generatore e pagina statica) e script di ordinamento aggiornato.
  - Intestazione vuota della tabella correlazioni riempita con "Coppia" (IT) e prima riga di intestazione corretta.
  - Ordine dei titoli corretto in `en/index.html` (`h3`→`h2`, `h4`→`h3` nella sezione "Change vs the previous run") e in `en/qualita.html` (`h3`→`h2`).
  - Aree scorrevoli raggiungibili da tastiera: `tabindex="0"` su `.table-wrap` e `.table-wrap.table-wide`.
  - A zoom 200%: `overflow-wrap:break-word` sul testo del sito, `overflow-x:auto` su `.table-wrap`, pulsanti di ordinamento senza larghezza minima sotto 640 px; sulla dashboard, sotto 320 px, tabelle a larghezza fissa con testo che va a capo, filtro `#seg-q` flessibile e `#antiloss-host` scorrevole.
  - `.table-wrap` con `overflow-x:auto` invece di `overflow-x:hidden`: i testi non vengono più tagliati.

## Verifiche misurate

### Lighthouse 13 (Edge headless, `http://127.0.0.1`)

Comando: `lighthouse <URL> --only-categories=performance,accessibility,best-practices,seo --output=json` con `CHROME_PATH` su Microsoft Edge headless; per desktop `--preset=desktop`. Una esecuzione per pagina e modalità, in sequenza (nessun'altra esecuzione in parallelo). 23 pagine toccate × 2 modalità = 46 run.

| Pagina | Perf mobile | Perf desktop | A11y (mobile/desktop) | Best-practices (mob/desk) | SEO (mob/desk) |
| --- | --- | --- | --- | --- | --- |
| IT index | 100 | 100 | 100 / 100 | 96 / 96 | 90 / 90 |
| IT grafico | 91 | 100 | 100 / 100 | 96 / 96 | 90 / 90 |
| IT risultati | 100 | 100 | 100 / 100 | 96 / 96 | 90 / 90 |
| IT perche | 100 | 100 | 100 / 100 | 96 / 96 | 90 / 90 |
| IT trasparenza | 100 | 100 | 100 / 100 | 96 / 96 | 90 / 90 |
| IT come-funziona | 100 | 100 | 100 / 100 | 96 / 96 | 90 / 90 |
| IT limiti | 100 | 100 | 100 / 100 | 96 / 96 | 90 / 90 |
| IT qualita | 100 | 100 | 100 / 100 | 96 / 96 | 90 / 90 |
| IT confronto | 100 | 100 | 100 / 100 | 96 / 96 | 90 / 90 |
| IT robustezza | 100 | 100 | 100 / 100 | 96 / 96 | 90 / 90 |
| IT verifiche | 100 | 100 | 100 / 100 | 96 / 96 | 90 / 90 |
| EN index | 100 | 100 | 100 / 100 | 96 / 96 | 90 / 90 |
| EN grafico | 95 | 100 | 100 / 100 | 96 / 96 | 90 / 90 |
| EN risultati | 100 | 100 | 100 / 100 | 96 / 96 | 90 / 90 |
| EN perche | 100 | 100 | 100 / 100 | 96 / 96 | 90 / 90 |
| EN trasparenza | 100 | 100 | 100 / 100 | 96 / 96 | 90 / 90 |
| EN come-funziona | 100 | 100 | 100 / 100 | 96 / 96 | 90 / 90 |
| EN limiti | 100 | 100 | 100 / 100 | 96 / 96 | 90 / 90 |
| EN qualita | 100 | 100 | 100 / 100 | 96 / 96 | 90 / 90 |
| EN confronto | 100 | 100 | 100 / 100 | 96 / 96 | 90 / 90 |
| EN robustezza | 100 | 100 | 100 / 100 | 96 / 96 | 90 / 90 |
| EN verifiche | 100 | 100 | 100 / 100 | 96 / 96 | 90 / 90 |
| dashboard | 62 | 98 | 100 / 100 | 96 / 96 | 82 / 82 |

Misura di partenza (prima del Blocco 64, solo IT index mobile): performance 100, accessibility 100, best-practices 96, seo 90, LCP 0,9 s, CLS 0. Dopo il Blocco 64: IT index mobile 100/100/96/90, LCP 1,2 s, TBT 20 ms, CLS 0; desktop 100/100/96/90, LCP 0,3 s, TBT 0 ms. Quindi il 100 di performance su IT index mobile è rimasto 100.

Numeri veri e motivi dei valori sotto 100:

- Performance mobile IT grafico 91 e EN grafico 95 (desktop 100): lo script inline del grafico (non minificato) pesa sull'elaborazione JS in CPU rallentata 4×: TBT 390 ms (IT) / 270 ms (EN), Script Evaluation 251 ms, long task da 61-304 ms. `forced-reflow-insight` è vuoto (nessun reflow forzato). È codice del grafico precedente al Blocco 64; non è stato toccato perché il Blocco 64 non cambia la logica.
- Accessibility: 100 su tutte le 23 pagine, mobile e desktop.
- Best-practices 96 su tutte le pagine: unico controllo rosso `errors-in-console` = 404 di `/favicon.ico` sul server statico locale. Già presente nella misura di partenza (96).
- SEO 90 sulle 22 pagine del sito: unico controllo rosso `meta-description` (le pagine non hanno `<meta name="description">`). Già presente nella misura di partenza (90).
- Dashboard: performance mobile 62 (LCP 3,2 s, TBT 1.310 ms, FCP/Speed Index bassi), desktop 98 (LCP 0,5 s, TBT 40 ms). Motivi: pagina unica della dashboard con CSS e JS inline grandi e non minificati (`unused-css-rules`, `unused-javascript`, `unminified-javascript`, `bootup-time`, `mainthread-work-breakdown`), più chiamate API all'avvio, nessuna cache (`cache-insight`), nessun `robots.txt` e nessuna `meta description` (SEO 82), 404 del favicon (best-practices 96). `forced-reflow-insight` non è tra i controlli falliti: l'animazione non aggiunge reflow forzato. Non esisteva una misura Lighthouse precedente della dashboard: il numero è reale, non un confronto.

### Frame rate allo scroll (Edge headless via CDP, 4 s di scroll continuo con requestAnimationFrame)

| Prova | Frame | FPS medio | p50 / p95 | Frame max | Frame >33 ms | Long task |
| --- | --- | --- | --- | --- | --- | --- |
| Sito index 390×844 | 242 | 60,27 | 16,7 / 16,8 ms | 16,8 ms | 0 | 0 |
| Sito index 1440×900 | 242 | 60,25 | 16,7 / 16,8 ms | 16,8 ms | 0 | 0 |
| Dashboard 1440×900 | 241 | 60,25 | 16,7 / 16,8 ms | 16,8 ms | 0 | 0 |
| Dashboard 390×844 | 242 | 60,26 | 16,7 / 16,8 ms | 16,8 ms | 0 | 0 |

Durante lo scroll gli elementi rivelati sono passati da 5 a 17 (index 390), da 4 a 13 (dashboard 390): tutti comparsi, nessun elemento ancora invisibile dentro lo schermo (`hiddenVisible` 0). In una esecuzione precedente la dashboard a 1440 aveva 1 frame a 49,9 ms (FPS medio 59,98, 0 long task); in questa esecuzione 0 frame sopra 33 ms.

### Schermi 390/768/1440 e zoom 200% (Edge headless via CDP)

- 23 pagine (22 sito + dashboard) × 6 configurazioni: 390×844, 768×1024, 1440×900, più zoom 200% simulato a larghezza dimezzata (195, 384, 720 px CSS a DPR 2).
- Tutte le 23 pagine: 0 overflow orizzontale della pagina (`scrollWidth == clientWidth`), 0 elementi fuori schermo, 0 testi tagliati da contenitori `overflow:hidden`.
- Contenitori interni scorrevoli (voluti, dentro la pagina): tabella ordinabile di `risultati` a 390 (+26 px, `tabindex="0"`), tabella larga di `robustezza` (`table-wide`, 631 px a 390, `tabindex="0"`), dashboard `robust-table`, `cmd-audit`, `scan51-tablewrap`, `#antiloss-host`.

### axe-core 4.14.1

- 23 pagine × 2 viewport (390×844 e 1440×900), dopo aver fatto scorrere la pagina e atteso la fine delle transizioni: 0 violazioni su tutte (46 esecuzioni).
- Violazioni trovate e chiuse durante il lavoro: `aria-allowed-attr` (7 nodi, `aria-sort` su button in risultati), `empty-table-header` (1, results), `scrollable-region-focusable` (1, robustezza), `heading-order` (en/index, en/qualita), `color-contrast` transitorio durante la transizione di comparsa (sparito eseguendo axe a transizione finita).

### Test

- Nuovi test `tests/test_block64.py`: 6 test su CSS (solo opacity/transform, niente gradienti/http, regola reduced-motion), JS (IntersectionObserver, controllo reduced-motion prima della classe, nessuna fetch/rete), 22 pagine con blocco unico, generatori senza asset esterni, dashboard con 8 sezioni + video 3D + reveal, idempotenza di `inject_block64`.
- Test esistenti legati alle aree toccate: `tests/test_block28.py tests/test_block56.py tests/test_block64.py tests/test_block63.py tests/test_block34.py tests/test_block33.py tests/test_block47.py tests/test_block53.py tests/test_block55.py tests/test_block37.py` → 101 passed.
- `ruff check` pulito su `nottra_quant/design_css.py`, `nottra_quant/site_generator.py`, `nottra_quant/site_en.py`, `nottra_quant/dashboard_v63.py`, `tests/test_block64.py`.

### Comportamento reduced-motion (Edge headless)

Con `prefers-reduced-motion: reduce` su IT index, EN index e dashboard: classe `b64-reveal` assente, `data-b64` = 0, `opacity` = 1, `transform` = none, `transition-duration` = 0 s. Contenuto subito visibile.

## Screenshot (`docs/block64/`)

- `site-index-1440.png`, `site-index-1440-scroll.png`
- `site-index-390.png`, `site-index-390-scroll.png`, `site-index-390-reduced-motion.png`
- `site-qualita-1440.png`, `site-en-index-1440.png`
- `dashboard-1440.png`, `dashboard-390.png`, `dashboard-390-reduced-motion.png`, `dashboard-zoom200-390.png`

Le schermate sono state guardate: barra oro su titolo, bordi e card coerenti, dashboard con 8 sezioni e video, zoom 200% leggibile senza tagli.

## Deploy e GitHub

- Deploy Vercel produzione eseguito da `site/`: `vercel deploy --prod --yes`. Alias `https://site-jade-eight-50.vercel.app`.
- Verifica HTTP con `curl -L` (redirect clean URL seguiti): `/`, `/index`, `/grafico`, `/risultati`, `/qualita`, `/en`, `/en/index`, `/en/qualita`, `/robustezza`, `/assets/3d/moneta-mobile.webm` → 200. Sulle pagine online è presente il blocco `b64-style` + `b64-reveal` e il token `--gold:#d4a017`.
- Push GitHub non eseguito: il token git attuale dà `Invalid username or token` da prima del Blocco 64; serve un token nuovo. Il commit locale è fatto.

## Cose non misurate / limiti

- FPS misurato in Edge headless via CDP con rendering software (`--disable-gpu`) su questo PC, non su un telefono fisico né con GPU vera; nessuna profilazione del compositor.
- Lighthouse eseguito in locale su `127.0.0.1` (non sul dominio Vercel), Edge headless, una run per pagina/modalità: i punteggi di performance mobile possono variare di qualche punto tra esecuzioni (es. grafico mobile 91-96 in run diverse).
- Lo zoom 200% è simulato dimezzando la larghezza CSS del viewport (195/384/720 px a DPR 2), non con il comando zoom del browser.
- axe eseguito a 390 e 1440 px dopo lo scorrimento, non a 768 px né a zoom 200%.
- Non è stata fatta una misura Lighthouse della dashboard prima del Blocco 64, quindi per la dashboard non c'è un "prima/dopo".
- Il 404 `/favicon.ico` e la mancanza di `meta description`/`robots.txt` sono preesistenti e non sono stati corretti (fuori dal Blocco 64).
- La suite pytest completa non è stata portata a termine (molto lunga, oltre 1.100 test con parti lente): sono stati eseguiti i 101 test delle aree toccate, tutti verdi.
- Solo paper trading. Nessun soldo vero. Nessun consiglio finanziario.

## File prodotti

- `nottra_quant/design_css.py` (BLOCK64_SITE_CSS, BLOCK64_DASH_CSS, BLOCK64_REVEAL_CSS, BLOCK64_REVEAL_JS, inject_block64)
- `nottra_quant/site_generator.py`, `nottra_quant/site_en.py` (CSS/script reveal, correzioni aria-sort/titoli/tabindex)
- `nottra_quant/dashboard_v63.py` (CSS/script reveal)
- `site/*.html`, `site/en/*.html` (22 pagine nav con blocco 64 e correzioni)
- `tests/test_block64.py`
- `docs/block64/*.png`
- `reports/block64.md`
- `README.it.md`, `docs/index.md`, `docs/roadmap.md` (aggiornati)
