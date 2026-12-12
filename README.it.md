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

## Numeri veri misurati (2026-12-12, costi inclusi)

| Studio | Risultato |
| --- | --- |
| BTC buy & hold, finestra comune (riferimento) | +471,91%, Sharpe 0,68, drawdown massimo -73,05% |
| Trend multi-asset MA200 (Block 9) | +395,90%, Sharpe 0,80, drawdown -32,70% |
| Risk parity, volatilità inversa (Block 10) | +267,01%, Sharpe 0,92, drawdown -28,38% — sotto il pavimento di rendimento dell'80%, resta in laboratorio |
| Profili fuori campione, seconda metà (`reports/block12-profiles.md`) | Prudente +81,11% / Sharpe 0,93 / DD -24,27%; Equilibrato +70,16% / 0,90 / -20,79%; Aggressivo +116,37% / 0,90 / -32,71% |
| Aggressivo con circuit breaker | Perdita massima 19,22% invece di 32,71% nello stesso tratto peggiore — misurato, non promesso |

Nessuna strategia supera buy-and-hold sul rendimento lordo dopo i costi.
Suite di test all'ultima `ci` locale: 314 passati, 2 saltati, coverage
80,55% (soglia 80%).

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

Poi apri <http://127.0.0.1:8787/> e prova `nottra-quant agent`: scrive al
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
{"date": "2026-12-12", "recorded_at": "2026-12-12T12:47:31.761098+00:00", "weights": {}, "portfolio_value": 10000.0, "equity": 10000.0, "cash_weight": 1.0, "rebalance": true, "config": {"ma_days": 200, "mode": "risk_parity", "cost_per_side": 0.0015}}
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
