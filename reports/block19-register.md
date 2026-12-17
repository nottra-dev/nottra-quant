# Block 19: registro dell'apprendimento (walk-forward)

- generato: 2026-12-12T18:53:06.846935+00:00
- dichiarazione: reports/block19-preregistration.md
- metodo: Walk-forward 12 mesi stima / 3 mesi prova, passo 3 mesi; griglia MA (100,150,200,250) x tetto (nessuno, 40%); risk parity; costi 0,15% per lato; scelta solo sulla stima (Sharpe). Test mai usato per stimare. Nessuna promessa di rendimento.
- prova complessiva: 2020-12-31 -> 2026-11-30 (24 finestre da 3 mesi)
- esito: Walk-forward NON attivo: resta con i parametri fissi. Vantaggio Sharpe complessivo: -0.1002, finestre vinte: 0 su 24 (serve più della metà).

| Finestra | Stima | Prova | MA scelto | Tetto scelto | Motivo (italiano semplice) | Risultato prova walk-forward | Prova fissi |
|---|---|---|---|---|---|---|---|
| 0 | 2019-12-31 -> 2020-11-30 | 2020-12-31 -> 2021-02-28 | 200 | 40% | Nella stima nessuno batte i parametri fissi (MA 200 giorni, tetto 40%): restano quelli. | rend. 7.2708% Sharpe non misurato DD non misurato | rend. 7.2708% Sharpe non misurato |
| 1 | 2020-03-31 -> 2021-02-28 | 2021-03-31 -> 2021-05-31 | 150 | nessuno | Sharpe più alto nella stima (12 mesi prima della prova); scelti MA 150 giorni, tetto nessun tetto | rend. 5.3966% Sharpe non misurato DD non misurato | rend. 5.5616% Sharpe non misurato |
| 2 | 2020-06-30 -> 2021-05-31 | 2021-06-30 -> 2021-08-31 | 150 | nessuno | Sharpe più alto nella stima (12 mesi prima della prova); scelti MA 150 giorni, tetto nessun tetto | rend. 4.3715% Sharpe non misurato DD non misurato | rend. 4.6357% Sharpe non misurato |
| 3 | 2020-09-30 -> 2021-08-31 | 2021-09-30 -> 2021-11-30 | 250 | nessuno | Sharpe più alto nella stima (12 mesi prima della prova); scelti MA 250 giorni, tetto nessun tetto | rend. 7.183% Sharpe non misurato DD non misurato | rend. 7.5938% Sharpe non misurato |
| 4 | 2020-12-31 -> 2021-11-30 | 2021-12-31 -> 2022-02-28 | 200 | 40% | Nella stima nessuno batte i parametri fissi (MA 200 giorni, tetto 40%): restano quelli. | rend. -6.5103% Sharpe non misurato DD non misurato | rend. -6.5103% Sharpe non misurato |
| 5 | 2021-03-31 -> 2022-02-28 | 2022-03-31 -> 2022-05-31 | 100 | nessuno | Sharpe più alto nella stima (12 mesi prima della prova); scelti MA 100 giorni, tetto nessun tetto | rend. -8.5564% Sharpe non misurato DD non misurato | rend. -6.7888% Sharpe non misurato |
| 6 | 2021-06-30 -> 2022-05-31 | 2022-06-30 -> 2022-08-31 | 100 | 40% | Sharpe più alto nella stima (12 mesi prima della prova); scelti MA 100 giorni, tetto 40% | rend. -4.6865% Sharpe non misurato DD non misurato | rend. -7.8239% Sharpe non misurato |
| 7 | 2021-09-30 -> 2022-08-31 | 2022-09-30 -> 2022-11-30 | 100 | 40% | Sharpe più alto nella stima (12 mesi prima della prova); scelti MA 100 giorni, tetto 40% | rend. -4.8109% Sharpe non misurato DD non misurato | rend. -0.15% Sharpe non misurato |
| 8 | 2021-12-31 -> 2022-11-30 | 2022-12-31 -> 2023-02-28 | 150 | 40% | Sharpe più alto nella stima (12 mesi prima della prova); scelti MA 150 giorni, tetto 40% | rend. 1.3505% Sharpe non misurato DD non misurato | rend. 1.6581% Sharpe non misurato |
| 9 | 2022-03-31 -> 2023-02-28 | 2023-03-31 -> 2023-05-31 | 200 | 40% | Nella stima nessuno batte i parametri fissi (MA 200 giorni, tetto 40%): restano quelli. | rend. 1.4857% Sharpe non misurato DD non misurato | rend. 1.4857% Sharpe non misurato |
| 10 | 2022-06-30 -> 2023-05-31 | 2023-06-30 -> 2023-08-31 | 250 | 40% | Sharpe più alto nella stima (12 mesi prima della prova); scelti MA 250 giorni, tetto 40% | rend. -0.8929% Sharpe non misurato DD non misurato | rend. -0.8929% Sharpe non misurato |
| 11 | 2022-09-30 -> 2023-08-31 | 2023-09-30 -> 2023-11-30 | 250 | nessuno | Sharpe più alto nella stima (12 mesi prima della prova); scelti MA 250 giorni, tetto nessun tetto | rend. 10.2586% Sharpe non misurato DD non misurato | rend. 9.336% Sharpe non misurato |
| 12 | 2022-12-31 -> 2023-11-30 | 2023-12-31 -> 2024-02-29 | 200 | 40% | Nella stima nessuno batte i parametri fissi (MA 200 giorni, tetto 40%): restano quelli. | rend. 4.7404% Sharpe non misurato DD non misurato | rend. 4.7404% Sharpe non misurato |
| 13 | 2023-03-31 -> 2024-02-29 | 2024-03-31 -> 2024-05-31 | 250 | nessuno | Sharpe più alto nella stima (12 mesi prima della prova); scelti MA 250 giorni, tetto nessun tetto | rend. 1.5205% Sharpe non misurato DD non misurato | rend. 1.2842% Sharpe non misurato |
| 14 | 2023-06-30 -> 2024-05-31 | 2024-06-30 -> 2024-08-31 | 250 | nessuno | Sharpe più alto nella stima (12 mesi prima della prova); scelti MA 250 giorni, tetto nessun tetto | rend. 1.9106% Sharpe non misurato DD non misurato | rend. 1.9106% Sharpe non misurato |
| 15 | 2023-09-30 -> 2024-08-31 | 2024-09-30 -> 2024-11-30 | 150 | nessuno | Sharpe più alto nella stima (12 mesi prima della prova); scelti MA 150 giorni, tetto nessun tetto | rend. 4.6231% Sharpe non misurato DD non misurato | rend. 3.8032% Sharpe non misurato |
| 16 | 2023-12-31 -> 2024-11-30 | 2024-12-31 -> 2025-02-28 | 150 | nessuno | Sharpe più alto nella stima (12 mesi prima della prova); scelti MA 150 giorni, tetto nessun tetto | rend. 0.1836% Sharpe non misurato DD non misurato | rend. 0.1912% Sharpe non misurato |
| 17 | 2024-03-31 -> 2025-02-28 | 2025-03-31 -> 2025-05-31 | 250 | nessuno | Sharpe più alto nella stima (12 mesi prima della prova); scelti MA 250 giorni, tetto nessun tetto | rend. 5.3172% Sharpe non misurato DD non misurato | rend. 5.5452% Sharpe non misurato |
| 18 | 2024-06-30 -> 2025-05-31 | 2025-06-30 -> 2025-08-31 | 250 | nessuno | Sharpe più alto nella stima (12 mesi prima della prova); scelti MA 250 giorni, tetto nessun tetto | rend. 5.2991% Sharpe non misurato DD non misurato | rend. 4.7161% Sharpe non misurato |
| 19 | 2024-09-30 -> 2025-08-31 | 2025-09-30 -> 2025-11-30 | 250 | nessuno | Sharpe più alto nella stima (12 mesi prima della prova); scelti MA 250 giorni, tetto nessun tetto | rend. 0.2191% Sharpe non misurato DD non misurato | rend. 0.2191% Sharpe non misurato |
| 20 | 2024-12-31 -> 2025-11-30 | 2025-12-31 -> 2026-02-28 | 250 | nessuno | Sharpe più alto nella stima (12 mesi prima della prova); scelti MA 250 giorni, tetto nessun tetto | rend. 4.8091% Sharpe non misurato DD non misurato | rend. 4.8091% Sharpe non misurato |
| 21 | 2025-03-31 -> 2026-02-28 | 2026-03-31 -> 2026-05-31 | 150 | nessuno | Sharpe più alto nella stima (12 mesi prima della prova); scelti MA 150 giorni, tetto nessun tetto | rend. 6.6953% Sharpe non misurato DD non misurato | rend. 9.759% Sharpe non misurato |
| 22 | 2025-06-30 -> 2026-05-31 | 2026-06-30 -> 2026-08-31 | 100 | nessuno | Sharpe più alto nella stima (12 mesi prima della prova); scelti MA 100 giorni, tetto nessun tetto | rend. 2.4355% Sharpe non misurato DD non misurato | rend. 2.391% Sharpe non misurato |
| 23 | 2025-09-30 -> 2026-08-31 | 2026-09-30 -> 2026-11-30 | 250 | nessuno | Sharpe più alto nella stima (12 mesi prima della prova); scelti MA 250 giorni, tetto nessun tetto | rend. -10.5357% Sharpe non misurato DD non misurato | rend. -10.5951% Sharpe non misurato |

- Nessuna promessa di rendimento: numeri del passato misurato.
