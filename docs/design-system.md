# Design system (Block 34)

Un solo file CSS condiviso: `nottra_quant/design_css.py`
(`SHARED_CSS` + helper sito/dashboard). Stessa testata, stessa
tabella, stessi badge su sito pubblico e dashboard. Il dashboard
31/32 aveva gia' questa direzione (strumento di lavoro scuro): il
sito ora la segue, non il contrario.

## Token

### Colori

| token | valore | uso |
| --- | --- | --- |
| `--bg` | `#0d1117` | fondo pagina |
| `--panel` | `#161b22` | pannello/sezione |
| `--panel2` | `#1c232e` | campi, bottoni, hover |
| `--inset` | `#0b0f14` | riquadri interni, card, tabella dettaglio |
| `--line` | `#30363d` | bordi pannelli e campi |
| `--line2` | `#21262d` | righe tabella |
| `--txt` | `#e6edf3` | testo principale |
| `--txt2` | `#c9d1d9` | testo secondario |
| `--muted` | `#a7b3c0` | testo attenuato |
| `--accent` | `#58a6ff` | unico accento: link, focus, intestazioni ordinabili |
| `--accent-in` | `#0b1e33` | accento su sfondo accento |
| `--pos` | `#3fb950` | solo numeri positivi / stato ok |
| `--neg` | `#ff7b72` | solo numeri negativi / stato errore |
| `--warn` | `#e3b341` | avvisi |
| `--warn-bg` / `--warn-line` | `#2a2110` / `#8a6d1f` | riquadro avviso |
| `--bad-bg` / `--bad-line` | `#2d1414` / `#6e2320` | riquadro errore/live |
| `--ok-bg` / `--ok-line` | `#12291a` / `#238636` | riquadro ok/paper |

Verde e rosso solo per i numeri e per lo stato, mai decorativi.

### Tipografia

Carattere di sistema (`system-ui, -apple-system, "Segoe UI", Roboto,
Arial, sans-serif`), nessun font esterno, nessuna richiesta di rete.
Due soli pesi: 400 e 700.

| token | valore |
| --- | --- |
| `--t1` | `12px` (etichette, note) |
| `--t2` | `13px` (tabella, testi secondari) |
| `--t3` | `15px` (corpo) |
| `--t4` | `18px` (titoli di sezione) |
| `--t5` | `22px` (titolo pagina, valori grandi) |

Numeri: `font-variant-numeric: tabular-nums`, allineati a destra
(`td.n` nel sito, colonne numeriche nella dashboard appena generate
con la classe condivisa). Le colonne non ballano al cambio valori.

### Spaziatura, raggi, ombre

Base 4 px: `--s1: 4px; --s2: 8px; --s3: 12px; --s4: 16px; --s5: 24px`.
Raggi: `--r: 8px` (pannelli), `--r-sm: 6px` (bottoni, campi, badge).
Ombre: nessuna. La gerarchia la fanno bordi e fondi, non effetti.

## Componenti

- **Testata**: `header` con bordo inferiore; titolo `nottra-quant — …`,
  link di salto «Salta al contenuto», navigazione `.topnav`
  (pulsanti-panel2 con bordo).
- **Tabella**: `table` 100%, righe con bordo `--line2`, intestazioni
  `--muted` 12px; intestazioni ordinabili = bottoni senza sfondo con
  `aria-label="Ordina per …"` e `aria-sort`. Riga cliccabile con
  `tabindex="0"`, `role="button"`, `aria-expanded`/`aria-controls`,
  apertura anche da tastiera (Invio/Spazio).
- **Badge**: `.badge` (neutro), `.badge.ok`, `.badge.bad`,
  `.badge.warn` — pillola con bordo, mai colorata oltre lo stato.
- **Bottone**: sfondo `--panel2`, bordo `--line`, raggio `--r-sm`;
  `.danger` = solo bordo/testo `--neg`.
- **Campo**: `input`/`select` su `--inset`, bordo `--line`;
  `.field` = etichetta sopra, campo sotto a larghezza piena (max 420px).
- **Pannello**: `section` su `--panel` con bordo e raggio `--r`.
- **Righe di stato**: `.banner` / `.mode-paper` / `.mode-live`
  (testata dashboard), `.warnbox`, `.state` (dato non aggiornato),
  barre `.bar` (verde/giallo/rosso solo stato).

## Regole vietate

- Niente gradienti decorativi.
- Niente emoji nell'interfaccia.
- Niente vetro sfocato (`backdrop-filter`).
- Niente ombre colorate (nessuna ombra).
- Niente animazioni superflue; `prefers-reduced-motion` le spegne.
- Niente testo generico tipo «potenzia la tua esperienza».
- Massimo due pesi di carattere (400, 700).
- Nessun font esterno, nessun CDN, nessuna richiesta di rete per gli stili.

## Accessibilita' misurata (2026-12-13)

Contrasto calcolato con la formula WCAG (luminanza relativa), non
dichiarato. Tutti i testi normali sopra 4,5:1:

| coppia | rapporto |
| --- | --- |
| testo `#e6edf3` su `#0d1117` | 16,02:1 |
| secondario `#c9d1d9` su `#161b22` | 11,21:1 |
| attenuato `#a7b3c0` su `#161b22` | 8,12:1 |
| attenuato `#a7b3c0` su `#0d1117` | 8,88:1 |
| accento `#58a6ff` su `#0d1117` | 7,49:1 |
| accento `#58a6ff` su `#161b22` | 6,85:1 |
| positivo `#3fb950` su `#161b22` | 6,81:1 |
| negativo `#ff7b72` su `#161b22` | 6,86:1 |
| avviso `#e3b341` su `#2a2110` | 8,15:1 |
| badge ok `#3fb950` su `#12291a` | 6,09:1 |
| badge ko `#ff7b72` su `#2d1414` | 6,82:1 |

Il vecchio attenuato `#8b949e` (5,62:1) e' stato sostituito.
Focus da tastiera: contorno `2px solid #58a6ff` con offset 2px su
link, bottoni, campi e righe espandibili; verificato in Edge con
Tab (ogni stop mostra `outline=solid/2px`). Colonne ordinabili con
`aria-label` e `aria-sort`; righe espandibili con
`aria-expanded` sincronizzato.

## Responsive misurato (Edge headless, CDP)

`document.documentElement.scrollWidth` contro `clientWidth`
(305 px a viewport 320 per la scrollbar):

| formato | sito | dashboard |
| --- | --- | --- |
| 320 px | 305 / 305 | 305 / 305 |
| 768 px | 753 / 753 | 753 / 753 |
| 1440 px | 1425 / 1425 | 1425 / 1425 |
| zoom 200% (640 px @2x) | 625 / 625 | 625 / 625 |

Zero trabocco orizzontale su entrambi. Il trucco che mancava: la
tabella del sito era fuori da un contenitore; ora sta in
`.table-wrap` con `overflow-x:hidden` e, sotto 640 px,
`table-layout:fixed` con celle che spezzano il testo.

## Prestazioni misurate

- Sito pubblico: 42.150 byte totali (indice 23.102) — sotto 100 KB.
- Dashboard: navigazione misurata in Edge 354,1 ms (prima del
  restyling la pagina era la stessa struttura; il CSS condiviso
  non aggiunge richieste di rete: zero http esterni in entrambe).
- Screenshot veri: `docs/design-site.png`, `docs/design-dashboard.png`.
