# Blocco 63 - Dashboard semplice e ordinata

## Cosa è stato fatto

- Nuovo modulo additivo `nottra_quant/dashboard_v63.py` con `build_v63_page(PAGE)`: riordina la dashboard esistente in 8 sezioni fisse senza rimuovere funzioni.
- Ordine sezioni: 1) Oggi, 2) Grafico, 3) Segnali di oggi, 4) Le operazioni paper, 5) Le strategie provate, 6) Avvisi, 7) Dettagli tecnici, 8) Aiuto.
- Sezione Oggi aperta con 4 riquadri (prezzo BTC con ora/fonte/"aggiornato N secondi fa", patrimonio paper con variazione di oggi, ultima decisione in frase semplice, stato Simulazione attiva/Pausa/Fermo), pulsanti grandi Avvia/Ferma, due righe su token non salvato.
- Tutte le altre sezioni sono `<details class="v63-sec">` chiuse di default, titolo su una riga, numero blocco in piccolo sotto, nessun "Block" nei titoli visibili.
- Segnali di oggi: elenco compatto (simbolo, prezzo, direzione in parole, punteggio/100, motivo), filtro "Solo ingressi validi", ricerca, tap apre dettaglio.
- Le operazioni paper: tabella data/cosa/risultato USD/motivo, riepilogo Guadagni · Perdite · Totale in soldi virtuali, "Nessuna operazione aperta" se vuoto. Nuova API `/api/paper-ops` e funzione `paper_ops()` che leggono `paper/trades.sqlite`.
- Guida in 3 passi, avviso "Questo è un simulatore. Nessun soldo vero." e "Solo paper trading. Nessun consiglio finanziario.".
- Video 3D moneta ₿: solo spazio predisposto con poster SVG e `prefers-reduced-motion`, nessun video generato.
- Correzioni tecniche: escape JS rotto in `runLab` e "Spiega"; `getJson` ritenta una volta su errore di rete; `v63Get` con timeout 12s; server con backlog 128 (prima 5) per evitare "Failed to fetch" con ~25 richieste in parallelo.

## Verifiche

- `ruff check` pulito su `nottra_quant/dashboard.py`, `nottra_quant/dashboard_v63.py`, `tests/test_block63.py`, `tests/test_block28.py`.
- `tests/test_block63.py`: 8 test (pagina senza traceback, ordine 8 sezioni, nessun "Block" nei titoli visibili, sezioni chiuse, 4 card + 2 pulsanti, guida/video, `paper_ops`, server HTTP 200 + `/api/paper-ops`).
- `tests/test_block28.py` aggiornato all'ordine del Blocco 63: 18 test verdi insieme a test_block63.
- Verifica browser (Edge headless via CDP) a 390, 768, 1440 px e zoom 200%: `scrollWidth == clientWidth`, 0 pulsanti/sezioni visibili sotto 44px, nessun titolo tagliato.
- Dati mostrati: prezzo BTC ~44757 USD (fonte coinbase, aggiornato 0 secondi fa), patrimonio paper 992.46 USD (oggi +0.00%), ultima decisione "venduto: close below EMA3 on a 1m candle", stato Fermo, ops "Guadagni: 0.36 · Perdite: -7.89 · Totale: -7.53 (soldi virtuali, 43 operazioni)".
- Prova con token: `POST /api/action` con `X-Nottra-Token` da `paper/dashboard_token.txt` risponde `code: 0` ("session resumed (no new process)"); senza token risponde `unauthorized`. Click su Avvia senza token mostra "Token non salvato: segui le due righe sopra." e le due righe di aiuto.
- Interazioni: apertura sezione Segnali, tap su un segnale apre il dettaglio, filtro ricerca + "Solo ingressi validi" filtra l'elenco.

## Screenshot

- `docs/block63/oggi-390.png`
- `docs/block63/oggi-768.png`
- `docs/block63/oggi-1440.png`
- `docs/block63/oggi-zoom200-390.png`
- `docs/block63/oggi-zoom200-768.png`

## Cose non misurate / limiti

- Solo paper trading. Nessun soldo vero. Nessun consiglio finanziario.
- Il video 3D della moneta non è stato generato: c'è solo lo spazio con poster.
- I test di click sono stati fatti via DOM/CDP headless, non con un mouse fisico.
- Push GitHub non eseguito: il token git attuale è scaduto (`Invalid username or token`); serve un token nuovo.

## File prodotti

- `nottra_quant/dashboard_v63.py`
- `nottra_quant/dashboard.py` (import, `paper_ops`, rotta `/api/paper-ops`, fix JS, backlog server)
- `tests/test_block63.py`
- `tests/test_block28.py` (ordine sezioni aggiornato)
- `docs/block63/*.png`
- `reports/block63.md`
