# Piano animazione 3D (Blocco 59)

## Soggetto

Moneta d'oro fotorealistica con il ₿ inciso/estruso sulla
faccia. La moneta e' l'elemento visivo della landing del sito pubblico.
Non e' un logo: e' un oggetto 3D con materiale oro, luci e ombre.

## Strumento

Blender (versione stabile LTS). Nessun altro software. Il risultato
finale e' un video MP4 (H.264) + poster PNG, non un canvas WebGL:
il mobile non deve scaricare un motore 3D.

## Scena (da costruire in Blender)

- Oggetto: cilindro basso (moneta), diametro 1 unita', spessore 0.06.
- Faccia: disco con il ₿ estruso di 0.005, bordo smussato
  (bevel 0.002).
- Materiale: principled BSDF, base color oro (#d4a017), metallic 1.0,
  roughness 0.25, specular 0.5. Aggiungere una mappa di usura leggera
  (graffi) opzionale, solo se il render lo regge.
- Illuminazione: 3 luci (key warm 3200K, fill freddo 6500K, rim).
- Sfondo: HDRI studio neutro (grigio) per riflessi controllati, oppure
  sfondo trasparente (alpha) per composizione sul sito.
- Camera: 50 mm, leggera prospettiva, inquadratura 3/4.

## Animazione

- Durata: 6 secondi, 30 fps (180 frame).
- Movimento: rotazione continua della moneta sull'asse verticale
  (360 gradi in 6 s) + leggero dondolio sull'asse orizzontale
  (±5 gradi, seno).
- Il ₿ resta leggibile per almeno 2 secondi consecutivi
  (fermare la rotazione per 30 frame al centro).

## Output

- Video: `videos/moneta-btc.mp4`, H.264, 1920x1080, 30 fps, < 8 MB.
- Poster: `videos/moneta-btc-poster.png`, 1920x1080, usato come
  `poster` dell'elemento `<video>` e come fallback.
- Versione mobile: `videos/moneta-btc-720.mp4`, 720p, < 3 MB.

## Integrazione nel sito

- Elemento `<video autoplay muted loop playsinline poster="...">`.
- `prefers-reduced-motion: reduce`: non autoplay, mostra il poster.
- Caricamento lazy (`loading="lazy"`), nessun JS per il player.

## Piano di lavoro (blocchi)

- Blocco 64: modellazione della moneta e materiale oro in Blender,
  render di prova (PNG singolo).
- Blocco 65: animazione e render del video a 1080p.
- Blocco 66: poster + versione 720p + integrazione HTML/CSS.
- Blocco 67: verifica a 390/768/1440 px, peso file, autoplay mobile.

## Criteri di accettazione

- Il file video esiste e pesa meno di 8 MB.
- Il poster esiste.
- A 390 px il video non parte se `prefers-reduced-motion` e' attivo.
- Nessun numero inventato: il peso reale va misurato e riportato in
  `reports/block67.md` (futuro).
