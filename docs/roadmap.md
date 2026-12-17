# Roadmap — cosa è misurato, cosa manca, cosa viene dopo

Regola: ogni voce dice se è **fatta e misurata**, **proposta da misurare** o
**scartata**. Nessuna promessa di rendimento. I numeri vengono dai file in
`reports/` e dai test in `tests/`. Data ultimo aggiornamento: 2026-12-17.

## Fatto e misurato (Blocco 53)

| Voce | Prova | Numero |
| --- | --- | --- |
| Review completa: CI, bug, mobile, dati e fonti | `reports/block53.md` | vedi `reports/last_ci.json` |
| CSV pubblico dello scanner (29 mercati) | `site/scanner51.csv`, test `test_block53.py` | 29 righe, colonne `generated_at`, `source`, `reason` |
| API Robustezza della dashboard veloce | `block52_measure.load_cached_report`, test `test_block53.py` | da 32,6 s (ricalcolo a ogni richiesta) a 0,011 s (lettura file salvato) |
| Fonte e data su tutte le pagine | piè di pagina `_site_source_footer`, test `test_all_pages_have_source_date_and_csv` | 10 pagine su 10 |
| Telefono: zero overflow orizzontale | script Playwright su 10 pagine + dashboard | prima: 1 pagina (`/risultati`) e tabella robustezza tagliata; dopo: 0 |
| Pulsanti ordinamento tabella toccabili | CSS `th button` | da 11×18 px a minimo 28×28 px |
| Porta dashboard unica | `AVVIA-DASHBOARD.cmd`, README, docs, esempi | 8795 (8787 su questo PC è usata da un'altra applicazione) |

## Proposte per la categoria (scanner a pagamento e open source simili)

Le proposte qui sotto sono **idee**, non promesse. Ognuna dice come si misura
e cosa serve. Solo la prima è stata realizzata in questo blocco.

1. **Dati aperti scaricabili (fatto, Blocco 53).** Un CSV con gli stessi numeri
   della pagina, con data, ora e fonte per riga. Si misura con: righe = 29,
   colonne fonte/data presenti, test ripetibile. Rende i numeri verificabili
   senza account, cosa che gli scanner a pagamento di solito non fanno.
2. **API pubblica in sola lettura per lo scanner (da valutare).** Oggi c'è
   `site/web-data.json` (4,6 MB) e `site/scanner51.csv`. Una pagina JSON
   leggera con i soli 29 mercati (circa 15 KB) renderebbe l'integrazione
   semplice. Misura: dimensione file e test di schema.
3. **Variazione rispetto al giro precedente (da valutare).** "Cosa è cambiato
   dall'ultima scansione": segnali comparsi/spariti, punteggio salito/sceso.
   Misura: confronto tra due file `reports/block51.json` reali consecutivi,
   numero di righe cambiate; nessun dato inventato se manca il giorno prima.
4. **Registro delle prove sul telefono (da valutare).** Oggi le schermate stanno
   in `docs/block53/`; una pagina pubblica "Ultime verifiche" con data, esito
   e link ai file renderebbe visibile la manutenzione. Misura: numero di
   verifiche con data e link funzionante (curl 200).
5. **Più lingue (da valutare).** Il sito è in italiano, la documentazione ha
   anche l'inglese. Misura: pagine tradotte / totali; nessun numero tradotto
   a mano senza controllo.
6. **Scartate per ora: previsioni, segnali "AI", rendimento promesso.** I test
   misurati finora non mostrano strategie che battono buy&hold dopo i costi
   (Blocco 40, 41, 52: tutte SCARTARE o non promosse). Promettere rendimento
   sarebbe un numero non misurato.

## Cosa resta non misurato

- Ordini veri e saldi del conto (serve un collegamento in sola lettura).
- Rendimento futuro (non misurabile).
- Disco pieno reale: il messaggio è coperto da test con errore simulato
  (`OSError 28`), non da un disco fisicamente pieno.
- Rete assente durante un giro reale: coperta da test con errori simulati e
  dal comportamento "dato non aggiornato" quando il file manca.
