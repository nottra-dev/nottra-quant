# Guida alla dashboard (passo-passo)

Apri la dashboard con `nottra-quant dashboard`. La pagina è solo sul tuo PC (127.0.0.1).

## Le 7 sezioni, in ordine

1. **Stato adesso** — modalità (paper o live), patrimonio, perdita di oggi, protezioni attive. I numeri grandi sono quelli che contano.
2. **Fonti dati** — verde o rossa per ogni fonte prezzi, più la fonte usata adesso.
3. **Decisioni e posizioni** — proposte, registro decisioni, posizioni aperte, grafici.
4. **Laboratorio strategie** — le strategie provate con un solo motore, ordinate per Sharpe.
5. **Avvisi** — guasti, protezioni scattate, dati non disponibili.
6. **Collegamento exchange** — collega il tuo exchange in 3 passi (sotto).
7. **Aiuto** — cosa fa il sistema in parole semplici + errori comuni.

Screenshot veri: `docs/dashboard-block28.png` (schermo intero) e `docs/dashboard-block28-mobile.png` (larghezza telefono).

## Collegare un exchange (3 passi)

Pagina **6. Collegamento exchange**. Nessun ordine viene inviato: si legge solo il saldo.

1. **Scegli l'exchange** dall'elenco: Binance, Coinbase, Kraken, Bybit, OKX, KuCoin, Bitstamp, Gate.io, Bitget, MEXC.
2. **Incolla le chiavi**: chiave API e segreto. Consigliati permessi di sola lettura (niente prelievo, niente trading).
3. **Premi «Prova collegamento»**. Il pulsante dice l'esito in italiano: «collegato, saldo letto» oppure l'errore spiegato. I campi si svuotano subito dopo l'invio.

Le chiavi finiscono **solo** in `configs/live.local.json`, che è in `.gitignore`: mai nel repo, mai nei log, mai in questa pagina, mai nei messaggi di errore.

## Da paper a live (attenzione)

Paper resta il default. Per passare a live servono tutte queste cose:

- la frase di conferma scritta a mano in `paper/LIVE_CONFIRMATION.txt`: `I understand this uses real money`;
- le chiavi solo in `configs/live.local.json`;
- una sessione paper completata (`paper/dryrun_done.json`).

Live usa **soldi veri** e può perdere tutto. Nessun guadagno è promesso.

## Errori comuni e come risolverli

| Errore | Cosa significa | Cosa fare |
|---|---|---|
| dati non disponibili | tutte le fonti prezzi sono giù o in ritardo | controlla la connessione; riprova tra qualche minuto |
| chiave sbagliata | chiave o segreto non riconosciuti | ricopia chiave e segreto, senza spazi |
| permessi insufficienti | la chiave non può leggere il saldo | abilita la sola lettura del saldo sull'exchange |
| exchange non raggiungibile | rete o exchange giù | controlla internet e riprova |
| limite di richieste | troppe richieste (HTTP 429) | aspetta qualche minuto; il sistema passa da solo alla fonte successiva |
| token mancante (401) | i comandi richiedono il token locale | inserisci il token in «Session» e premi «Salva token» |

## Cosa NON è stato misurato

Nessuna connessione a un exchange reale è stata fatta in questo blocco: la prova di collegamento è stata verificata solo con risposte finte, dichiarate finte (`real_connection: false`). Vedi `docs/not-measured.md`.
