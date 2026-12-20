# Blocco 61 - Agente Quant, paper trading 100.000$, confronto pubblico

## Test eseguiti

- tests/test_block61.py: 9 test verdi (score completo, dati mancanti, trend forte long, range hold, apertura/chiusura, persistenza senza duplicazione, pausa/stop/restart, limite posizioni, save_public).
- ruff pulito sui file toccati.

## Numeri misurati

- Capitale virtuale iniziale: 100.000$.
- Rischio per trade default: 0.5% del capitale.
- Slippage e commissioni: come blocco 60 (fee 0.1%, slippage low/medium/high).
- Motore backtest blocco 60: 125.18 ms / 10.000 candele.

## Cose non misurato

- Dati live reali: solo scenari costruiti a mano nei test.
- Walk-forward sui parametri dell'agente: non applicato.
- Fonti concorrenti (LuxAlgo, Vela): prezzi e funzioni non verificati, scritti "non verificato".

## Limiti

- Paper trading soltanto. Nessun soldo vero. Nessun consiglio finanziario.
- Pagina pubblica legge paper_account.json generato localmente.
- Verifica visiva a 390/768/1440 px e zoom 200% non eseguita con screenshot (da fare).

## File prodotti

- nottra_quant/agent_score.py
- nottra_quant/paper_account.py
- tests/test_block61.py
- site/paper.html, site/en/paper.html
- site/paper_account.json
- site/comparison.json, site/confronto-vendori.html
- docs/launch-drafts.md
- reports/block61.md