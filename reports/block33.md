# Block 33 — primo pezzo pubblico e gratis (paper trading, no promises)

Sito statico generato da una scansione vera (`reports/block31.json`). Nessun account, nessun modulo email, nessun analytics, nessun cookie, nessun font/immagine esterno. Solo file locali.

- Indirizzo pubblico: https://site-jade-eight-50.vercel.app/ (progetto Vercel separato `site`; `nottra.is-a.dev` non toccato)
- Risposte misurate: `/` 200 (14051 B), `/limiti` 200 (3021 B), `/come-funziona` 200 (5023 B).
- `nottra-quant-web.vercel.app` risponde 302 alla protezione deploy di Vercel: Vercel ha chiamato il progetto col nome cartella (`site`) nonostante `--name`; il dominio pulito va aggiunto al progetto da dashboard.
- Peso pagina: indice 13984 byte; totale sito 22095 byte (sotto 100 KB).
- Mercati in tabella: 17 righe (AAPL, TLT, EFA, SP500, SPY, IWM, QQQ, MSFT, GLD, GOLD, OIL, SILVER, BNB, BTC, ETH, SOL, XRP). In punteggio: 10 (AAPL, TLT, EFA, SP500, SPY, IWM, QQQ, MSFT, GLD, GOLD); tolti dal filtro volume: BNB, ETH, BTC, XRP, SOL; OIL/SILVER fuori punteggio dichiarati senza numeri.
- Scansione: generata 2026-12-13T12:25:07.455472+00:00, ultimo dato in tabella 2026-12-11 (sedute giornaliere), rete 98,97 s, calcolo 0,09 s.
- Testo legale identico in ogni pagina: si' (verificato byte per byte nei test).

Prova in Edge (clic veri, locale e online):

- Titolo «Scanner — nottra-quant», 17 righe, prima riga AAPL.
- Click riga AAPL: motivo aperto «sopra la media 200 da 178 giorni · forza 3 mesi +1,7% · volatilità 20 giorni 19,3% (normale)».
- Click ordinamento Punteggio: prima riga diventa QQQ (l'ordinamento riordina davvero le righe nel DOM).
- Ricerca «BTC»: resta visibile solo BTC.
- Console: pulita (nessun errore), sia in locale sia su Vercel.
- Testo legale visibile in pagina: si'.

Aggiornamento automatico:

- `scripts/rebuild_site.ps1`: scansione vera poi rigenerazione; se la scansione fallisce si ferma e il sito resta coi dati vecchi.
- `scripts/register_site_task.ps1`: task `NottraQuant-SiteDaily` creato e verificato (State=Ready), ogni giorno alle 19:00. La pubblicazione resta manuale (`npx vercel --prod --yes`): nessun token nel task.

Paper trading only. No return is promised. Software di analisi e simulazione, mai consiglio di investimento.
