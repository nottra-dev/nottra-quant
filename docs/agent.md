# Agente onesto (Block 32)

L'agente legge il contesto, spiega, propone. Non decide da solo e non
esegue mai senza approvazione. Niente promesse sul futuro, niente
numeri inventati: ogni frase punta a un numero dello scanner o a una
notizia con fonte e data. Se un dato manca, lo dichiara.

## Comandi (copiabili)

```bash
nottra-quant agent propose --top 3
nottra-quant agent propose --top 3 --json
nottra-quant agent list
nottra-quant agent list --limit 20 --json
nottra-quant agent approve <id>
nottra-quant agent reject <id> --reason "non mi convince"
nottra-quant agent log --json
```

- `agent propose --top 3`: legge la classifica scanner
  (`reports/block31.json`), e per ogni asset in cima raccoglie notizie
  recenti da RSS gratuiti senza chiavi e senza carta (MarketWatch,
  CNBC, Cointelegraph), poi scrive una proposta paper in
  `paper/proposals.sqlite`. Non parte nessun ordine.
- `agent approve <id>`: approva e, solo in paper, esegue nel broker
  paper dell'agente (`paper/agent_state.json`).
- `agent reject <id>`: rifiuta con motivo; finisce nel registro.
- `agent log --json`: esporta il registro completo delle decisioni.

Il vecchio `nottra-quant agent` (un ciclo BTC) resta: senza
sottocomando e senza `--top` fa ancora un ciclo.

## Cosa produce una proposta

Tre parti, sempre:

1. **Cosa dice lo scanner (numeri)**: punteggio, trend e giorni sopra o
   sotto la media 200, forza a 1/3/12 mesi, volatilità 20 giorni con
   banda, volume relativo, distanza dal massimo a 52 settimane, forza
   contro S&P 500, ultima seduta in cache.
2. **Cosa dicono le notizie (con fonte)**: massimo 3 titoli recenti
   (ultimi 7 giorni) che nominano l'asset, con fonte e data. Se non ne
   trova, scrive «nessuna notizia recente» e va avanti: non inventa.
3. **Cosa farebbe e perché**: una frase con i numeri chiave. L'esecuzione
   parte solo dopo approvazione esplicita.

## Limiti dichiarati (bloccano davvero)

- **Tetto di proposte al giorno: 3.** Oltre, le richieste sono
  registrate come `blocked_limit` e non diventano proposte.
- **Niente proposta su dati vecchi.** Se l'ultima seduta è oltre 3
  sedute indietro (regola scanner), l'asset è `blocked_stale`.
- **Niente proposta su asset tolti dal filtro volume.** Chi è in
  `removed_low_volume_assets` è `blocked_volume`.
- **Scadenza 24 ore.** Una proposta pending più vecchia di 24 ore è
  marcata `expired` al giro successivo.
- Le proposte bloccate restano nel registro con il motivo: il limite
  si vede, non si nasconde.

## Registro delle decisioni

Ogni proposta salvata in `paper/proposals.sqlite` con data, asset,
numeri usati, fonti notizie, esito (`pending`, `approved`, `rejected`,
`expired`, `blocked_*`, `executed`, `failed`) e, dopo l'esecuzione
paper, esito e risultato misurati. `agent log --json` lo esporta.

## Dashboard «Agente»

Sezione «Agente — proposte con spiegazione (Block 32)»: lista con ora,
azione, stato, motivo scanner e notizie; pulsanti **Approva** e
**Rifiuta** (servono il token locale in `paper/dashboard_token.txt`);
clic sulla riga apre il dettaglio a tre parti con numeri e fonti.
Misurata in Edge headless (Block 32): 320 px → `scrollWidth` 320;
zoom 200% (640 px CSS a 2x) → 640; zero trabocco. Clic veri in Edge:
riga aperta, una proposta rifiutata, una approvata ed eseguita in
paper (vedi `reports/block32.md`).

## Limiti noti

- Le notizie sono titoli RSS: il confronto è sul titolo, non sul testo
  completo. Un titolo senza il nome dell'asset non conta.
- Fonti gratuite dal vivo: se un feed non risponde, l'errore per fonte
  è dichiarato nel payload e la proposta resta valida con «nessuna
  notizia» o con le fonti che hanno risposto.
- Paper trading: nessun rendimento è promesso.
