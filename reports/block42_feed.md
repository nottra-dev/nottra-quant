# Block 42: il prezzo dice da dove viene (paper)

- exchange reale misurato: no (non misurato con exchange reale: nessun collegamento reale su questo PC oggi; prova con feed broker simulato dichiarato)
- soglia scarto dichiarata: 0.2%
- feed simulato: feed simulato: broker simulato XAU/USD 2750.0 (broker simulato), età 4.0 s
- mercato simulato: 2640.0 (mercato simulato)
- scarto: feed 2750.0 (broker simulato) − mercato 2640.0 (mercato simulato) = scarto +11000.0 pip (+4.1667%) — oltre la soglia 0,2%: i due mondi non coincidono
- stato: scarto oltre soglia: i due mondi non coincidono, i risultati non sono confrontabili

## Controllo separato: stesso broker simulato contro la chiusura vera

- mercato vero: 3696.699951171875 (Yahoo GC=F (serie storica locale)) al 2026-12-14 05:00:00+00:00
- scarto: feed 2750.0 (broker simulato) − mercato 3696.699951171875 (Yahoo GC=F (serie storica locale)) = scarto -94670.0 pip (-25.6093%) — oltre la soglia 0,2%: i due mondi non coincidono

Esempio simulato dichiarato, non un exchange reale. Su questo feed simulato i conti tornano; sul mercato no: lo scarto è scritto sopra, mai nascosto.