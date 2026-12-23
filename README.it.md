# Nottra Quant

[English](README.md) · **Italiano**

Un simulatore locale di ricerca e paper trading su cripto. Scarica candele
pubbliche, studia le strategie con onestà (walk-forward, fee, slippage),
fa girare un bot dry-run che non tocca mai soldi veri e mostra tutto su una
dashboard locale. Un agente propone operazioni; una persona le approva.

> **Questo progetto non promette profitti.** Sui dati studiati finora,
> nessuna strategia testata batte buy-and-hold dopo i costi. Il punto è
> misurare con onestà, non vendere una strategia.

## Cosa fa / cosa non fa

- **Fa:** scarica candele pubbliche Coinbase (nessuna chiave), fa backtest e
  walk-forward con fee e slippage, fa girare un bot Freqtrade dry-run
  (paper), protegge il capitale paper con limiti su perdita giornaliera,
  drawdown e stake, propone operazioni con un agente a 3 filtri che una
  persona approva, e mostra numeri misurati su una dashboard a
  `127.0.0.1`.
- **Non fa:** non piazza ordini reali da solo, non promette rendimenti e
  non gira se non sulla tua macchina. Il Block 14 aggiunge un interruttore
  esplicito `mode: paper | live` (paper di default): stesse protezioni,
  stessi limiti e stesso registro in entrambi i modi, e il live rifiuta di
  partire senza conferma scritta a mano, chiavi locali non vuote e dry-run
  completato. L'invio di ordini reali **non** è stato collaudato: qui non
  c'è un conto finanziato.

## Salute sistema e report settimanale (Block 16)

Il pannello dashboard “Salute sistema” elenca sette controlli con stato
(verde/giallo/rosso) e prova: feed prezzi (età ultimo tick e fonte),
registro forward (ultimo punto e giorni di ritardo), protezioni accese,
task pianificato di Windows (letto con `Get-ScheduledTask`), ultimo run
CI, spazio disco libero, versione e commit. Ogni riga gialla/rossa dice
cosa fare in una riga. Stessi controlli da riga di comando:
`nottra-quant doctor --json` e `nottra-quant doctor`. Output vero
(2026-12-12):

```text
Salute sistema — 2026-12-12T17:06:53+00:00 — esito: FAIL
[FAIL] Feed prezzi: nessun tick ricevuto (tick=0, fonte: nessuna fonte)
       -> feed mai partito: avvia la dashboard con il feed live e controlla la rete
[OK  ] Registro forward: ultimo punto 2026-12-12, ritardo 0 giorni (1 punti)
[OK  ] Protezioni: accese: daily_loss, drawdown, data, single_asset, total_exposure, leverage, kill_switch, breaker_reduce, breaker_stop; tutte accese
[OK  ] Task pianificato: task NottraQuant-ForwardDaily esiste, stato Ready, prossima esecuzione domenica 13 dicembre 2026 08:05:00
[OK  ] Ultimo CI: CI success il 2026-12-12T22:42:36Z (https://github.com/nottra-dev/nottra-quant/actions/runs/49035689914)
[OK  ] Spazio disco: 23.1 GB liberi di 235.5 GB
[OK  ] Versione e commit: versione 0.1.0, commit 32ba0fa, Python 3.13.5
6 ok, 0 gialli, 1 rossi, 0 non misurabili
```

La riga rossa del feed era vera in quel momento: `doctor` gira senza
dashboard, quindi nessun tick live esiste lì. Con la dashboard e il feed
live il controllo diventa verde. Screenshot del pannello:
[Salute](docs/dashboard-health.png).

Prova live Block 17 (2026-12-12, questo PC, websocket vero): riga feed Salute verde, 40301 tick ricevuti, età tick 0 s; prezzo BTC-USD 47537.38 USD alle 17:47:52Z. Sessione paper + agente per 30 min con feed live (6 cicli, tutti azione none; 19 enter + 13 exit in finestra). Registro forward ancora 1 punto (2026-12-12): una seconda esecuzione lo stesso giorno è duplicato dichiarato, nessun punto nuovo oggi. Task domenicale avviato a mano: LastTaskResult 0, report riscritto. NON misurato: una latenza pulita (i timestamp exchange anticipano di ~5 h 43 m l orologio di questo PC), copertura 7 giorni, lo scatto naturale domenica 20:00. Screenshot: [Salute live](docs/dashboard-health-live.png). Dettaglio: .
`nottra-quant weekly --auto` scrive `reports/weekly-YYYY-WW.md`: patrimonio
di inizio e fine settimana dal registro forward, variazione, drawdown
massimo della settimana, decisioni, protezioni scattate e perché, stato
dei profili e una riga onesta su cosa non si può ancora dire. Con meno di
7 punti il report dice “dati insufficienti: X giorni su 7” e salta la
variazione invece di inventarla. Su Windows,
`scripts/register_weekly_task.ps1` aggiunge il report al task
`NottraQuant-WeeklySunday` (domenica 20:00) e verifica che esista.

## Universo esteso Block 18 (ETF/azioni, dati giornalieri)

La config leggibile `configs/extended_universe.json` dichiara 8 strumenti
liquidI accanto agli asset crypto: SPY, QQQ, IWM, EFA, TLT, GLD (ETF USA),
AAPL e MSFT (azioni USA), ognuno con mercato e valuta (USD). Fonte dati
gratuita, nessuna chiave: Yahoo Finance chart API pubblica (chiusure
giornaliere); storico vero in cache `user_data/universe/<SIMBOLO>.csv` con
data di scaricamento nel `manifest.json`. Se un simbolo non si scarica, è
dichiarato nel manifest e nella dashboard: si continua con gli altri, mai
prezzi inventati. Stesse protezioni Block 12 (tetto strumento 40%,leva,
perdita giornaliera 2%, kill switch drawdown 15%, freschezza) verificate
da `tests/test_block18.py` anche sul nuovo universo. **Limite scritto:**
attenzione al fuso e alla chiusura dei mercati USA; i dati azionari sono
giornalieri e non intraday (l ultimo dato può avere 1 giorno; oltre 7
giorni la dashboard lo marca «dato vecchio»).

Misura fuori campione, stessa finestra Block 12 (seconda metà finestra
comune, 2023-05-07 → 2026-12-12, costi 0,15%/lato inclusi). Dettaglio:
`reports/block18-extended.md`. Nessuna promessa di rendimento: numeri
descrittivi del passato misurato.

| Profilo | Crypto da sole (9) | Universo completo (17) | Differenza (pp) |
| --- | --- | --- | --- |
| Prudente: rend./DD/peggior mese/Sharpe | +80,69% / -24,44% / -15,46% / 0,92 | +52,93% / -15,69% / -7,92% / 1,00 | -27,76 / +8,75 / +7,53 / +0,07 |
| Equilibrato | +70,16% / -20,79% / -15,46% / 0,90 | +51,21% / -16,64% / -7,95% / 0,96 | -18,95 / +4,15 / +7,51 / +0,07 |
| Aggressivo | +116,80% / -32,58% / -23,19% / 0,90 | +80,58% / -24,72% / -11,93% / 0,95 | -36,22 / +7,86 / +11,26 / +0,05 |

Dashboard: sezione «Universo esteso (ETF e azioni)» con prezzo ultima
chiusura, data ultimo dato e stato (aggiornato/vecchio/non disponibile);
API `/api/extended-universe`. Comando: `nottra-quant extended-universe`.

## Apprendimento Block 19 (walk-forward: l'agente impara davvero?)

Walk-forward onesto sull'universo completo Block 18 (17 strumenti),
stessi dati, stessi costi 0,15% per lato. Dichiarato prima della misura
in `reports/block19-preregistration.md`: 12 candidati (MA 100/150/200/250
x tetto nessuno/40%), stima 12 mesi, prova 3 mesi, passo 3 mesi. I
parametri si scelgono solo sul passato (Sharpe di stima più alto); i dati
di prova non entrano mai nella stima (verificato da
`tests/test_block19.py`). **Risultato: il walk-forward NON batte i
parametri fissi, quindi non è attivo** — l'agente resta a MA200 con tetto
40%. L'interruttore paper `configs/walkforward_switch.json` ha
`enabled: false` con il motivo; la regola di stabilità (Sharpe
complessivo sopra i fissi E maggioranza di finestre vinte) non è
passata: 0 finestre vinte su 24, vantaggio Sharpe complessivo -0,1002.
Dettaglio: `reports/block19-walkforward.md`; registro per finestra:
`reports/block19-register.md` (parametri scelti, motivo in italiano
semplice, risultato della prova). Dashboard: sezione «Apprendimento
walk-forward», API `/api/block19`, screenshot
`docs/dashboard-apprendimento.png`. Comando:
`nottra-quant walkforward19`. Nessuna promessa di rendimento.

| Riga | Rendimento | Drawdown max | Peggior mese | Sharpe | Operazioni |
| --- | --- | --- | --- | --- | --- |
| Parametri fissi (MA200, tetto 40%) | +49,92% | -20,68% | -7,92% | 0,85 | 766 |
| Walk-forward (ricalibrato) | +42,64% | -23,29% | -7,86% | 0,75 | 793 |
| Nessuna operazione (cassa) | 0,00% | 0,00% | 0,00% | non misurato | 0 |

## Guardiani Block 20 (nessun guasto silenzioso)

`nottra-quant guardians` controlla sei cose e stampa una riga per
controllo (ok / attenzione / guasto) più l'esito finale; se trova guasti,
manda un avviso ntfy sul telefono, una volta al giorno per lo stesso
guasto (registro `reports/guardian_alerts.json`; l'evento resta sempre
in `reports/notifications.jsonl`). Con `--json` stampa lo stesso
rapporto per la dashboard: sezione «Guardiani», API `/api/guardians`,
screenshot `docs/dashboard-guardiani.png`.

1. Task `NottraQuant-ForwardDaily`: guasto se esito diverso da 0, mai
eseguito, o ultima esecuzione più di 26 ore fa.
2. Task `NottraQuant-WeeklySunday`: stessa regola, limite 8 giorni.
3. Registro forward `reports/block11_forward.jsonl`: punto di oggi e buchi
   dall'inizio, con i numeri.
4. Prezzo live (Coinbase, riserva Kraken): mancante o fonte in errore è
   dichiarato «non disponibile», mai inventato.
5. Dati giornalieri in cache: mancanti o più vecchi dei 7 giorni dichiarati.
6. Disco: percentuale libera mostrata; guasto sotto 1 GB libero.

Prima esecuzione vera su questo PC (2026-12-12): il task giornaliero non
era mai partito (esito 267011, prossima esecuzione 2026-12-13 07:05 UTC)
— guasto dichiarato e un avviso sul telefono inviato; gli altri cinque
controlli erano a posto. Verificato da `tests/test_block20.py` (task
scaduto, punto forward mancante, disco sotto 1 GB, dato vecchio, fonte in
errore, avviso non ripetuto lo stesso giorno).

## Block 21: i due guasti dei guardiani chiusi su questo PC

Il lancio a mano di `NottraQuant-ForwardDaily` (2026-12-12 20:59:47 locali,
21:01:32 locali dopo la correzione) è finito con esito 0. Il primo lancio
non ha scritto un punto nuovo: la causa era in `forward.py` — la data del
punto veniva dall'ultima chiusura in cache, quindi un lancio in un giorno
successivo veniva scartato come duplicato. Corretto: la data del punto è
il giorno del lancio (UTC), la data del segnale e `price_as_of` per asset
sono dichiarate, il patrimonio prosegue con i pesi precedenti (costo
0,15%/lato sul cambio), mai un reset silenzioso a 10000
(`tests/test_block21.py`). Punto di oggi: data 2026-12-12, segnale
2026-12-12, patrimonio 10000.0, pesi {} (cassa 1.0) — tutti e 9 gli asset
del segnale congelato sono sotto la media a 200 giorni, quindi la cassa
è la posizione onesta.
Controllo fuso: il trigger dichiara `2026-12-12T08:05:00+01:00` (Europa
dell'ovest, UTC+1 in inverno); prossima esecuzione 2026-12-13 08:05 locali
= 07:05 UTC. Nessuno scarto di un'ora, nessuna modifica necessaria.

Tre task pianificati ora girano su questo PC (controllo con
`Get-ScheduledTaskInfo -TaskName <nome>` in PowerShell):

| Task | Quando (ora locale) | Cosa fa | Crearlo con |
| --- | --- | --- | --- |
| `NottraQuant-ForwardDaily` | ogni giorno 08:05 | `forward-paper`: un punto al giorno in `reports/block11_forward.jsonl` | `scripts/register_forward_task.ps1` |
| `NottraQuant-WeeklySunday` | domenica 20:00 | `weekly --auto`: `reports/weekly-*.md` | `scripts/register_weekly_task.ps1` |
| `NottraQuant-GuardiansDaily` | ogni giorno 08:10 e 20:10 | `guardians`: i sei controlli; un avviso sul telefono per guasto al giorno | `scripts/register_guardians_task.ps1` |

Primo lancio a mano di `NottraQuant-GuardiansDaily` (2026-12-12 21:01:57
locali): stato Ready, esito 0, prossima esecuzione 2026-12-13 08:10 locali.
Dopo, `nottra-quant guardians` ha stampato sei righe ok, esito finale ok,
codice di uscita 0. Dashboard: la sezione «Guardiani» elenca i tre task;
l API `/api/guardians` include `scheduled_tasks`.

## Numeri veri misurati (2026-12-12, costi inclusi)

| Studio | Risultato |
| --- | --- |
| BTC buy & hold, finestra comune (riferimento) | +471,91%, Sharpe 0,68, drawdown massimo -73,05% |
| Trend multi-asset MA200 (Block 9) | +395,90%, Sharpe 0,80, drawdown -32,70% |
| Risk parity, volatilità inversa (Block 10) | +267,01%, Sharpe 0,92, drawdown -28,38% — sotto il pavimento di rendimento dell'80%, resta in laboratorio |
| Profili fuori campione, seconda metà (`reports/block12-profiles.md`) | Prudente +81,11% / Sharpe 0,93 / DD -24,27%; Equilibrato +70,16% / 0,90 / -20,79%; Aggressivo +116,37% / 0,90 / -32,71% |
| Aggressivo con circuit breaker | Perdita massima 19,22% invece di 32,71% nello stesso tratto peggiore — misurato, non promesso |

Nessuna strategia supera buy-and-hold sul rendimento lordo dopo i costi.
Suite di test all'ultima `ci` locale: 770 passati, 3 saltati, 0 falliti,
coverage 82,07% (soglia 80%).

Blocco 53 (review finale): CSV pubblico dei 29 mercati (`site/scanner51.csv`),
fonte e data su tutte le pagine, API Robustezza della dashboard da 32,6 s a
0,011 s, zero overflow su telefono, porta dashboard unica 8795. Dettagli in
`reports/block53.md` e [Roadmap](docs/roadmap.md).

Blocco 54: JSON compatto pubblico (`site/scanner51.json` e `site/risultati.json`),
variazione rispetto al giro precedente su sito e dashboard, pagina `/verifiche`
che legge i report veri, 7 pagine in inglese con selettore lingua e gli stessi
numeri. Previsioni e promesse di rendimento restano fuori dal progetto.
Dettagli in `reports/block54.md` e [Roadmap](docs/roadmap.md).

Blocco 55: traduzione EN delle quattro pagine rimanenti (Grafico, Qualità, Confronto, Verifici),
testo dinamico del grafico EN tradotto (nessuna stringa italiana residua), 12 screenshot
in `docs/block55/`, CI verde (770 passati, 0 falliti, coverage 82,07%). Dettagli in
`reports/block55.md` e [Roadmap](docs/roadmap.md).

## Installazione in tre righe

Linux / macOS:

```bash
git clone https://github.com/nottra-dev/nottra-quant.git && cd nottra-quant
./start.sh
```

Windows (PowerShell):

```powershell
git clone https://github.com/nottra-dev/nottra-quant.git; cd nottra-quant
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

`start.sh` / `start.ps1` controllano Python (3.12–3.14), creano `.venv`,
installano le dipendenze, eseguono `doctor`, scaricano le candele,
lanciano i test e aprono la dashboard. Sono idempotenti: rilanciali quando
vuoi. Opzioni: `--skip-tests`, `--skip-data`, `--port=8900`, `--no-open`.

Poi apri <http://127.0.0.1:8795/> e prova `nottra-quant agent`: scrive al
massimo una proposta; niente tradisce da solo.

## Esempio di output vero

```text
$ nottra-quant risk
protection config: C:\Users\anelk\Desktop\nottra-quant\configs\protection.json
  limit max_daily_loss_pct: 0.02
  limit max_drawdown_pct: 0.15
  limit max_open_positions: 1
  limit max_stake_pct: 0.2
  limit max_leverage: 1.0
peak equity 198.66, last equity 198.26, day 2026-12-12
daily loss 0.20%, drawdown 0.20%
entries allowed
```

Ultimo punto del registro forward giornaliero
(`reports/block11_forward.jsonl`):

```json
{"date": "2026-12-12", "recorded_at": "2026-12-12T12:47:31.761098+00:00", "weights": {}, "portfolio_value": 10000.0, "equity": 10000.0, "cash_weight": 1.0, "rebalance": true, "config": {"ma_days": 200, "mode": "risk_parity", "cost_per_side": 0.0015}, "signal_date": "2026-12-12", "asset_prices": {"AAPL": 338.6499939, "BNB": 449.66, "BTC": 47639.77, "EFA": 98.44000244, "ETH": 1463.66, "GLD": 340.79000854, "GOLD": 3743.69995117, "IWM": 263.25, "MSFT": 439.91000366, "OIL": 77.19999695, "QQQ": 640.57000732, "SILVER": 43.29199982, "SOL": 57.93, "SP500": 7066.16992188, "SPY": 705.28997803, "TLT": 81.77999878, "XRP": 0.7825}, "price_as_of": {"AAPL": "2026-12-11", "BNB": "2026-12-12", "BTC": "2026-12-12", "EFA": "2026-12-11", "ETH": "2026-12-12", "GLD": "2026-12-11", "GOLD": "2026-12-11", "IWM": "2026-12-11", "MSFT": "2026-12-11", "OIL": "2026-12-11", "QQQ": "2026-12-11", "SILVER": "2026-12-11", "SOL": "2026-12-12", "SP500": "2026-12-11", "SPY": "2026-12-11", "TLT": "2026-12-11", "XRP": "2026-12-12"}}
```

## Documentazione

- [Architettura](docs/architecture.md)
- [Come funziona il punteggio di decisione](docs/decision-score.md)
- [Rischi](docs/risks.md)
- [Cosa non è misurato](docs/not-measured.md)
- [Pagina di presentazione](docs/index.md)
- Screenshot veri: [panoramica](docs/dashboard-overview.png),
  [decisioni e sentiment](docs/dashboard-decision.png),
  [avvisi](docs/dashboard-block13-avvisi.png),
  [stato Block 12](docs/dashboard-block12.png)

Il README completo in inglese ([README.md](README.md)) contiene tabelle
complete, comandi, modi paper/live e la sezione “Prima di usare soldi
veri”. Vedi anche [CONTRIBUTING.md](CONTRIBUTING.md),
[SECURITY.md](SECURITY.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) e
[NOTICE](NOTICE) per licenze e regole.


## Versione web: sola lettura, per regola (Blocco 37)

Il sito pubblico è servito da `site/` (un solo progetto Vercel, una
sola casa). È in **sola lettura**: grafico, risultati, trasparenza e
stato del sistema. Nessun ordine, nessuna chiave, nessuna modifica
di configurazione, nessun endpoint che scrive.

Le chiavi dell'exchange e l'esecuzione restano solo sul PC
dell'utente. Motivo: una chiave su un server la può leggere chiunque
entri nel server, e chi la legge può muovere i soldi. Se servirà
controllare da remoto si farà col PC acceso tramite tunnel privato,
mai mettendo chiavi nel cloud.

Aggiornamento dati: ogni pagina web mostra in cima data e ora di
generazione di `web-data.json`. Se il file ha più di 24 ore, la
pagina lo dice in evidenza e non mostra i livelli di ingresso. I
dati si rigenerano con `scripts/rebuild_site.ps1` (scansione vera,
poi `site-build`); se la scansione fallisce, il sito vecchio resta
con la sua data vecchia in vista.


## Blocco 56: stop/target, tabella segnali, live.json con candele reali, grafico intraday

- `nottra_quant/signal_stop_target.py`: stop da ATR(14) con k=1,5 oppure da struttura; TP1=1R e TP2=2R; casi mancanti "non misurato".
- `nottra_quant/signal_table.py`: tabella con filtri simbolo/stato; valori mancanti "non misurato".
- `nottra_quant/live_intraday.py` e `scripts/gen_live_intraday.py`: `reports/live_intraday.json` con candele reali da Kraken (BTC, BNB, ETH, GOLD, SOL, XRP; time frame 1m/5m/15m/1h; SILVER, GLD e azioni "non raggiungibile").
- `nottra_quant/intraday_chart.py` e `scripts/gen_chart_pages.py`: pagine `site/grafico_intraday.html` (IT) e `site/en/grafico_intraday.html` (EN) con grafico a candele su canvas, zoom, mirino e linee segnale quando un segnale è passato.
- Report: `reports/block56.md`.
- Il grafico non è ancora collegato alla dashboard (porta 8795).


## Blocco 58: orderflow, footprint e volume profile/TPO con trade veri

- `nottra_quant/trades.py`: trade reali pubblici da Kraken (Trades), 1005 trade XBTUSD, copertura ~15 minuti, lato aggressore presente, nessuna stima.
- `nottra_quant/footprint.py`: footprint per candela (volume buy/sell, delta, cumulative delta, delta a chiusura, squilibri, stacked, assorbimento, divergenza). 15 candele 1m in 2.46 ms.
- `nottra_quant/volume_profile.py`: volume profile (POC/VAH/VAL/HVN/LVN, value area 70%) e TPO a lettere (30 min). Parametri in un solo posto.
- `site/footprint.html` e `site/en/footprint.html`: canvas footprint + volume profile + TPO, legenda, pannello "come si legge", auto-refresh 60s, avviso stale. Dati in `site/footprint.json` (schema `footprint/v1`).
- Test: `tests/test_block58_trades.py`, `tests/test_block58_footprint.py`, `tests/test_block58_volume_profile.py` (22 passed).
- CI: 834 passed, 2 skipped, 0 failed, coverage 82.52%.
- Report: `reports/block58.md`.

## Blocco 57: libreria indicatori (815 indicatori misurabili)

- `nottra_quant/indicators.py`: motore a funzioni pure su `Series`; funzioni pandas/numpy del Block 36 ripristinate; fix `adx`/`dmi`.
- `nottra_quant/indicator_catalog.py`: 818 record, 815 indicatori misurabili (trend 558, momentum 207, volatilita 26, volume 10, statistiche 14) e 3 record orderflow (OrderFlowDelta, NetVolume, VolumeDelta) "non misurato".
- `tests/test_block57_indicators.py`: 7 test verdi con valori noti e dati reali BTC 1h.
- Prestazioni su 500 candele BTC 1h: 815 indicatori in 405.759 ms, catalogo intero 410.259 ms, memoria di picco 97072 byte (`reports/block57_perf.json`).
- `docs/indicatori.md` generato dal catalogo; pagine `site/indicazioni.html` e `site/en/indicazioni.html` con ricerca, filtri e grafico; rotte `/indicazioni` e `/en/indicazioni` nella dashboard locale.
- Report: `reports/block57.md`.

## Blocco 60: backtest veloce e laboratorio strategie

- `nottra_quant/backtest_fast.py`: motore con commissioni, slippage a 3 livelli, equity curve, drawdown, profit factor, Sharpe. Nessun look-ahead (test che lo verifica). 125.18 ms per 10.000 candele.
- `tests/test_block60_backtest.py`: 10 test verdi (trade noto a mano, compra e tiene, nessuna operazione, dati costanti, divisione per zero, no look-ahead, costi riducono il rendimento).
- `scripts/gen_backtest_results.py`: genera `site/backtest_results.json` (9 righe: 3 strategie x 3 livelli slippage) da candele BTC reali (Coinbase).
- Dashboard: sezione "Laboratorio strategie" e API `/api/backtest`.
- Pagine pubbliche: `site/confronto.html` e `site/en/confronto.html` con tabella backtest.
- Report: `reports/block60.md`.

## Blocco 61: agente Quant, paper trading 100.000$, confronto pubblico

- `nottra_quant/agent_score.py`: punteggio 0-100, direzione, motivo, numeri usati, confidenza classe.
- `nottra_quant/paper_account.py`: paper account 100.000$ multi-posizione, fee + slippage, pausa/stop/restart.
- `site/paper.html`, `site/en/paper.html`, `site/paper_account.json`: pagina pubblica.
- `site/comparison.json`, `site/confronto-vendori.html`: confronto con LuxAlgo e Vela.
- `docs/launch-drafts.md`: bozze X/Reddit (non pubblicate).
- `reports/block61.md`.

## Blocco 62: animazione 3D della moneta d'oro ₿

- Scena Blender 5.2.3 LTS (`scripts/blender/animazione.py`): moneta d'oro con ₿ in rilievo, oro PBR con micro graffi, 3 luci, ombre morbide, DOF e motion blur, AgX, loop perfetto di 4 s (48 frame, 12 fps, 12 campioni).
- Render PC 1920x1080 e telefono 720x1280; tempi: PC ≈ 52 min 30 s (≈ 65 s/frame), telefono 45 min 54 s (57,37 s/frame).
- Video WebM (VP9) e MP4 (H.264) con ffmpeg 8.0.1 in `site/assets/3d/`: `moneta-pc.webm` 990.057 byte, `moneta-pc.mp4` 1.001.816 byte, `moneta-mobile.webm` 674.171 byte, `moneta-mobile.mp4` 655.214 byte; poster `poster.webp` 52.650 byte.
- Intestazione dashboard: video sotto i testi (opacity .22), lazy in requestIdleCallback, sorgente mobile sotto 640 px, pausa fuori vista e a scheda nascosta, `prefers-reduced-motion` mostra solo il poster, fallback col poster se i video mancano. Rotta `/assets/` della dashboard servita HTTP/1.1 (Chromium bloccava il video con HTTP/1.0).
- Guide: `docs/animazione-3d.md`. Screenshot 390/768/1440, zoom 200%, reduced-motion e senza video in `docs/block62/`.
- Report: `reports/block62.md`.

## Blocco 63: dashboard semplice e ordinata

- Nuova dashboard in 8 sezioni fisse: Oggi, Grafico, Segnali di oggi, Le operazioni paper, Le strategie provate, Avvisi, Dettagli tecnici, Aiuto.
- Sezione Oggi con prezzo BTC, patrimonio paper, ultima decisione e stato (Simulazione attiva / Pausa / Fermo), pulsanti Avvia e Ferma.
- Operazioni paper da `/api/paper-ops` con riepilogo Guadagni · Perdite · Totale in soldi virtuali.
- Video 3D moneta: solo spazio con poster e `prefers-reduced-motion`.
- Screenshot di verifica 390/768/1440 e zoom 200% in `docs/block63/`.
- Report: `reports/block63.md`.

## Blocco 64: animazioni leggere allo scroll e rifinitura del design

- Animazioni di comparsa graduale (solo `opacity` e `transform`) su 22 pagine del sito IT/EN collegate dalla nav e sulla dashboard, con `IntersectionObserver`, senza librerie esterne. Con `prefers-reduced-motion: reduce` niente animazioni e contenuto subito visibile.
- Design scuro con accento oro (bordo testata, barra oro sui titoli, bordi dei riquadri, hover): sito, dashboard e 8 sezioni della dashboard v63 restano invariati.
- Verifiche misurate: Lighthouse mobile/desktop su 23 pagine, FPS allo scroll, 390/768/1440 e zoom 200% senza overflow né testi tagliati, axe 0, `tests/test_block64.py` (6 test) più test esistenti verdi.
- Screenshot in `docs/block64/`; report: `reports/block64.md`.

## Blocco 65: favicon, meta description e dashboard mobile più leggera

- Favicon vera su sito e dashboard: `site/favicon.ico` (7.405 byte), `site/favicon.svg` (389 byte), `site/apple-touch-icon.png` (180 px), con `<link rel="icon">` e `<link rel="apple-touch-icon">` in tutte le 22 pagine IT/EN e nella dashboard; rotte `/favicon.ico`, `/favicon.svg`, `/apple-touch-icon.png` nel server locale.
- Meta description IT/EN diversa per ognuna delle 11 pagine (22 pagine totali) e per la dashboard; `robots.txt` della dashboard con `Allow: /`. SEO del sito 90 → 100, best-practices 96 → 100 su tutte le pagine.
- Dashboard mobile più leggera: all'avvio parte uno script da 15.563 byte invece di circa 162 KB; lo script vecchio (circa 148 KB) e i dati di Segnali/Operazioni si caricano solo all'apertura della sezione. Funzioni, 8 sezioni, video 3D e modalità paper invariati.
- Lighthouse dashboard mobile: performance 64 → 92-96, TBT 1.580 → 60-270 ms, richieste 422 → 11 (API 417 → 5), SEO 82 → 100; desktop 99, SEO 100.
- Verifiche: 23 pagine × 390/768/1440 e zoom 200% senza overflow né testi tagliati, axe 0, 0 errori console, `tests/test_block65.py` (6 test) più test esistenti (71 passed).
- Screenshot in `docs/block65/`; report: `reports/block65.md`.

## Installazione e avvio (senza Docker)

Requisiti: Python 3.11+, git. Opzionale: Node per Vercel CLI.

```bash
git clone https://github.com/nottra-dev/nottra-quant.git
cd nottra-quant
python -m venv .venv
# Windows
.venv/Scripts/pip install -r requirements.txt
# Linux/macOS
.venv/bin/pip install -r requirements.txt
```

Avvio dashboard locale:
```bash
PYTHONPATH=. .venv/Scripts/python -m nottra_quant.dashboard
# oppure
.venv/Scripts/python -m nottra_quant.cli dashboard
```
Apri http://127.0.0.1:8000

Test:
```bash
.venv/Scripts/ruff check .
.venv/Scripts/pytest -q
```

Errori comuni:
- "ModuleNotFoundError: nottra_quant": imposta `PYTHONPATH=.` prima del comando.
- Porta 8000 occupata: chiudi il processo precedente o cambia porta con `--port`.
- DB decisioni corrotto: la dashboard mostra "Registro decisioni non disponibile" e il pulsante "Spiega".
- Token GitHub scaduto: il push fallisce con "Invalid username or token"; serve un token nuovo.
