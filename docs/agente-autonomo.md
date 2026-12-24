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

## Modello AI offline (Blocco 68)

L'agente puo' usare un modello addestrato in locale (gradient boosting di
scikit-learn, gratis, nessun dato esce dal computer). Il modello legge le stesse
candele in cache e stima il rendimento delle prossime 5 sedute. Si riaddestra
solo su dati passati (walk-forward, nessun dato futuro) e usa lo stesso periodo
dentro/fuori campione del Blocco 67 (< 2023-01-01 e >= 2023-01-01) e gli stessi
costi (fee 0,1% + slippage 0,05% per lato).

- **Spento di default** (`configs/autonomous.json`, sezione `ai_model`: `enabled: false`).
  Motivo misurato su 100 EUR: dentro campione le regole fanno 150,01 EUR mediani
  e BTC 171,00 EUR; il solo modello 137,43 EUR e BTC 111,55 EUR; il consenso
  115,19 EUR e BTC 215,97 EUR. Il modello non batte le regole dentro campione,
  quindi resta spento. Fuori campione: regole 169,10 EUR, solo modello 175,51 EUR
  (ma BTC 175,51 contro 339,13), consenso 154,97 EUR.
- **Se attivato** (`enabled: true`), l'agente apre solo se regole e modello sono
  d'accordo (punteggio del modello sopra `threshold`); se il file del modello
  manca, l'agente non apre e scrive il motivo.
- Ogni segnale e ogni scelta scrive chi ha pesato: `pesato` vale `regole`,
  `modello AI`, `regole e modello` o `nessuno`. La dashboard mostra lo stato del
  modello e il motivo.
- Il modello salvato e' in `paper/ai_model.joblib` (non versionato). Studio:
  `scripts/ai_model_block68.py` -> `reports/block68-ai.json`.

## AI online gratuita per le spiegazioni (Blocco 68)

Le spiegazioni delle proposte possono usare l'AI online di Google Gemini,
piano gratuito senza carta di credito. Legge i titoli RSS che il progetto gia'
prende e risponde in italiano, citando fonte e data; non fa previsioni e non
promette rendimenti.

- La chiave sta **solo** in `configs/ai.local.json` (file locale git-ignored,
  copia di `configs/ai.example.json`) oppure nella variabile d'ambiente
  `GEMINI_API_KEY`. Non viene mai scritta nel repository, nei log, nei report o
  nelle risposte.
- Se la chiave manca, non c'e' rete o il servizio risponde male, tutto
  continua a funzionare con le regole e la spiegazione dice
  `Spiegazione non disponibile: <motivo>`. Nessun errore e nessun dato inventato.
- La chiave non compare nell'indirizzo della richiesta: viaggia nell'header
  `x-goog-api-key`.

## Cosa non fa e limiti onesti

- Non promette rendimenti. I risultati dello studio sono storici e simulati;
  sui dati studiati la strategia e' positiva dopo i costi dentro e fuori
  campione in mediana, ma compra-e-tieni ha rendimenti mediani piu' alti e la
  strategia ha ancora perdite frequenti (win rate 43-54%).
- Il modello AI offline e il consenso restano sotto le regole dentro campione:
  per ora sono spenti di default.
- Non usa soldi veri e non e' collegata a un broker.
- Non e' un consiglio finanziario.
- Il risultato del conto paper dipende dai mercati e dal periodo; non e' una
  previsione.
