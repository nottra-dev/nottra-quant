# Agente autonomo in paper (Blocco 67)

L'agente autonomo apre e chiude operazioni **virtuali** senza chiedere
approvazione a una persona. Lavora solo in paper: non invia ordini, non usa
chiavi e non ha nessuna strada verso soldi veri. Il modo con approvazione
(agente propone, persona approva) resta disponibile come prima.

## Cosa fa

- Legge le candele giornaliere in cache (`user_data/scanner51/*.csv`, 29 mercati).
- Strategia: rottura del massimo delle ultime 20 sedute (nuovo massimo) con
  stop 8% e target 20%. Scelta con lo studio `scripts/strategia_block67.py`.
- Apre una posizione virtuale quando il prezzo chiude sopra il massimo delle
  20 sedute precedenti, se c'e' posto e il limite di rischio lo consente.
- Chiude da solo quando scatta lo stop, il target o la perdita giornaliera
  massima. Registra ogni scelta con motivo in italiano e numeri usati.
- Fa un giro ogni 300 secondi (configurabile) mentre la dashboard e' aperta, e
  anche su richiesta dal pulsante "Un giro adesso".

## Limiti di sicurezza (`configs/autonomous.json`)

| Limite | Chiave | Predefinito | Valori ammessi |
| --- | --- | --- | --- |
| Rischio massimo per operazione | `max_risk_per_trade` | 0,5% | 0,05% .. 2% (fuori range viene riportato dentro) |
| Numero massimo di posizioni aperte | `max_positions` | 3 | 1 .. 10 |
| Perdita massima giornaliera | `max_daily_loss_pct` | 2% | 0,5% .. 10% |
| Quota massima per operazione | `max_stake_pct` | 50% | 1% .. 100% |
| Fee per lato | `fee_rate` | 0,1% | 0 .. 1% |
| Slippage | `slippage_level` | medio (0,05%) | basso, medio, alto |
| Solo paper | `paper_only` | `true` | deve restare `true` |
| Intervallo tra giri | `interval_s` | 300 | 30 .. 86400 secondi |
| Stop / target | `strategy.stop_pct` / `take_profit_pct` | 8% / 20% | 0,5% .. 50% / 0,5% .. 200% |

Cosa succede quando un limite scatta:

- **Perdita giornaliera**: l'agente chiude tutte le posizioni virtuali, si ferma
  e resta fermo. Da solo non riparte: serve "Riavvia".
- **Massimo posizioni**: i segnali in eccesso vengono ignorati e scritti nel
  registro con il motivo ("gia' 3 posizioni aperte").
- **Rischio per operazione**: la quantita' si calcola in modo che la perdita a
  stop valga al massimo il rischio scelto.
- **Modo non paper**: l'agente rifiuta avvio, giro e riavvio e scrive
  "bloccato" nel registro. Non esiste un interruttore per attivarlo in live.

## Come si ferma

Dalla dashboard, sezione "1. Oggi → Agente autonomo (solo paper)":

- **Ferma agente**: ferma tutto subito (non chiude le posizioni gia' aperte;
  nessun nuovo ordine). Richiede il token locale.
- **Riavvia**: azzera lo stato fermo e riparte dal patrimonio di quel momento.
- **Avvia agente**: accende l'agente se non e' fermo.
- **Un giro adesso**: esegue subito un ciclo senza aspettare l'intervallo.

Da codice: `AutonomousAgent().stop()` e `AutonomousAgent().restart()`.

## Dove sono i dati

- Configurazione: `configs/autonomous.json`
- Stato e ultime scelte: `paper/autonomous_state.json`
- Registro completo delle scelte: `paper/autonomous_decisions.jsonl`
- Conto paper: `paper/autonomous_account.json` (100% virtuale)
- API dashboard: `GET /api/autonomous`, `POST /api/autonomous-action`
  (azioni: `start`, `stop`, `restart`, `cycle`; serve il token locale)

Tutti i file in `paper/` non sono versionati.

## Cosa non fa e limiti onesti

- Non promette rendimenti. I risultati dello studio sono storici e simulati;
  sui dati studiati la strategia e' positiva dopo i costi dentro e fuori
  campione in mediana, ma compra-e-tieni ha rendimenti mediani piu' alti e la
  strategia ha ancora perdite frequenti (win rate 43-54%).
- Non usa soldi veri e non e' collegata a un broker.
- Non e' un consiglio finanziario.
- Il risultato del conto paper dipende dai mercati e dal periodo; non e' una
  previsione.
