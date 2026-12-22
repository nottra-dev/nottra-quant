# Animazione 3D della moneta d'oro ₿ (Blocco 62)

Video di intestazione per la dashboard locale `nottra-quant`: moneta d'oro
con il simbolo ₿ in rilievo, rotazione di 360° con sosta frontale, loop
perfetto di 4 secondi. Solo asset grafici: nessun calcolo di trading
toccato, solo paper trading.

## Strumenti e versioni

- Blender **5.2.3 LTS** (build 2026-10-22), portabile in
  `user_data/blender/blender-5.2.3-windows-x64/blender.exe` (non
  committato, aggiunto a `.gitignore`).
- ffmpeg **8.0.1-full** (build gyan.dev), presente nel PATH di Windows.
- Python 3.13.5 (`.venv`), numpy incluso in Blender per la mappa graffi.
- Script scena e render: `scripts/blender/animazione.py`.

## Scena (`scripts/blender/animazione.py`)

- Moneta: cilindro raggio 0.5, spessore 0.06, bevel 0.004 (4 segmenti),
  in verticale su un rig vuoto che ruota attorno all'asse Z.
- Simbolo ₿: testo con font `C:/Windows/Fonts/segoeuib.ttf` (contiene
  U+20BF), taglia 1.18, estrusione 0.008, bevel 0.002, materiale oro
  più chiaro (#E0AC1E).
- Materiale oro PBR: metallic 1.0, base #D4A017, roughness pilotata da
  una mappa procedurale di micro graffi 1024x1024 generata con numpy
  (colorspace Non-Color) + bump (strength 0.02, distance 0.0006).
- Luci a 3 punti (area): Key 520 W calda (1.0, 0.82, 0.62) 1.8 m,
  Fill 130 W fredda (0.68, 0.82, 1.0) 2.6 m, Rim 650 W 1.2 m.
- Pavimento scuro opaco 300 unità a z = -0.505; world quasi nero.
- Camera 50 mm (sensor 36), vista 3/4, DOF f/4 (fuoco 3.15 PC / 2.34
  mobile); motion blur shutter 0.25.
- Colore: AgX, look "AgX - Medium High Contrast", esposizione 0.45.
- Qualità: Cycles CPU, 12 campioni, adaptive sampling threshold 0.1 /
  minimo 4, denoise OpenImageDenoise; max bounces 3 (glossy 2).
- Animazione: 12 fps x 4 s = 48 frame. Rotazione 360° con smoothstep,
  sosta frontale per 0.25 del ciclo all'inizio e 0.25 alla fine (2 s
  continui attraverso la giunzione del loop), dondolio ±2° sull'asse X,
  camera ±3° con leggero respiro; keyframe veri su rig, camera e luci
  così il motion blur agisce. Frame 1 e frame 49 coincidono (loop).

## Comandi esatti

Da `C:\Users\anelk\Desktop\nottra-quant` (Git Bash):

```bash
# Render completo PC 1920x1080 (48 frame, 12 campioni)
user_data/blender/blender-5.2.3-windows-x64/blender.exe -b \
  -P scripts/blender/animazione.py -- \
  --profile pc --samples 12 --fps 12 --duration 4 --keep-frames

# Render completo telefono 720x1280 (48 frame, 12 campioni)
user_data/blender/blender-5.2.3-windows-x64/blender.exe -b \
  -P scripts/blender/animazione.py -- \
  --profile mobile --samples 12 --fps 12 --duration 4 --keep-frames

# Anteprima veloce (480x270, 8 campioni, un frame)
user_data/blender/blender-5.2.3-windows-x64/blender.exe -b \
  -P scripts/blender/animazione.py -- \
  --profile test --still 1 --outdir C:/Users/anelk/AppData/Local/Temp/bl_preview
```

Lo script salta i frame già presenti in `frames_pc/` o `frames_mobile/`
(riprende un render interrotto), poi codifica con ffmpeg (2 passate):

- WebM: `libvpx-vp9`, deadline good, cpu-used 2, row-mt 1, threads 8,
  pix_fmt yuv420p, bitrate 2000k (PC) / 1350k (mobile), maxrate 1.25x,
  bufsize 2x.
- MP4: `libx264`, preset slow, profile high, yuv420p, bitrate
  2000k / 1350k, maxrate 1.25x, bufsize 2x, `+faststart`.
- Se il file supera il limite (1,5 MB PC / 1 MB telefono), il bitrate
  scende del 22% e la codifica si ripete.
- Poster: `poster.webp` da `frame_0001.png` con `libwebp`, quality 82,
  compression_level 6 (scende di 8 se supera 200 KB).
- Con `--keep-frames` i PNG intermedi restano in `frames_*`; sono
  ignorati da git e rimossi prima del commit.

## Perché 12 fps, 4 s, 12 campioni

- Probe 1920x1080 a 16 campioni con denoise: **155,8 s/frame**
  (rame 20) → 48 frame sarebbero oltre 2 ore, sopra il limite fissato.
- Probe a 12 campioni: 80,6 s/frame (frame 20), 66,7 s (frame 1),
  poi ~65 s/frame in media: sopra il minuto per frame.
- Regola del brief: se un frame supera 1 minuto, scendere a 12 fps e
  durata 4-5 s. Scelta: **12 fps x 4 s = 48 frame**, 12 campioni con
  denoise e adaptive sampling. La durata resta 4 s (dentro 4-5 s).

## Tempi misurati

PC 1920x1080, 48 frame, 12 campioni (Windows, CPU):

- Prima sessione (frame 1-37): log Blender 40 min 35 s (2435 s),
  ≈ 65,8 s/frame medio compresa la preparazione della scena.
- Ripresa (frame 38-48, 11 frame): 715,3 s, media **65,0 s/frame**;
  tempi per frame: 60,4 76,3 84,5 66,1 56,9 65,3 67,7 48,8 93,5 46,2 49,6 s.
- Totale stimato dal log: 2435 + 715 = 3150 s ≈ **52 min 30 s**.
- Codifica: WebM 22,7 s (2000 kbps), MP4 5,8 s (2000 kbps),
  poster quality 82.

Telefono 720x1280, 48 frame, 12 campioni:

- Render: **2753,8 s (45 min 54 s)**, media **57,37 s/frame**
  (somma dei 48 tempi per frame 2750,1 s; minimo 19,4 s, massimo
  101,1 s). Tempi per frame: 56,5 65,5 67,7 75,8 80,8 54,9 56,9 62,1
  50,8 19,4 40,4 31,8 69,3 96,3 94,4 80,9 101,1 27,5 51,0 52,4 89,1
  89,7 51,4 55,4 38,7 38,4 80,6 58,2 53,7 45,4 54,3 77,1 59,7 51,6
  67,6 65,0 44,9 42,3 38,1 44,4 54,8 53,2 39,4 38,5 42,7 43,6 51,2 45,6 s.
- Codifica: WebM 20,5 s (1350 kbps), MP4 3,5 s (1350 kbps).

## File e pesi misurati

| File | Formato | Dimensioni | Peso | Limite |
| --- | --- | --- | --- | --- |
| `site/assets/3d/moneta-pc.webm` | VP9 yuv420p, 12 fps, 48 frame, 4 s | 1920x1080 | 990.057 byte (0,94 MB) | ≤ 1,5 MB |
| `site/assets/3d/moneta-pc.mp4` | H.264 high yuv420p, 12 fps, 48 frame, 4 s | 1920x1080 | 1.001.816 byte (0,96 MB) | ≤ 1,5 MB |
| `site/assets/3d/moneta-mobile.webm` | VP9 yuv420p, 12 fps, 48 frame, 4 s | 720x1280 | 674.171 byte (0,64 MB) | ≤ 1 MB |
| `site/assets/3d/moneta-mobile.mp4` | H.264 high yuv420p, 12 fps, 48 frame, 4 s | 720x1280 | 655.214 byte (0,62 MB) | ≤ 1 MB |
| `site/assets/3d/poster.webp` | WebP quality 82 | 1920x1080 | 52.650 byte (51,4 KB) | ≤ 200 KB |

Pesi verificati con `ls -l` e `ffprobe` (codec, risoluzione, 12/1 fps,
48 frame, durata 4,000 s, yuv420p). I PNG intermedi (`frames_pc/`,
`frames_mobile/`) non sono committati.

## Integrazione nella dashboard

- `nottra_quant/dashboard_v63.py`: `<video class="v63-coin" id="v63-coin"
  muted loop playsinline preload="none" poster="/assets/3d/poster.webp"
  aria-hidden="true">` dentro `.v63-hero`; niente attributo `autoplay`.
- CSS: `.v63-coin` assoluto su tutta l'intestazione, `opacity: .22`,
  `z-index: 0`, `object-fit: cover`, `pointer-events: none`; i figli
  dell'header hanno `z-index: 1` (testi sopra il video).
- `prefers-reduced-motion: reduce`: il JS non crea i `<source>` (nessuna
  richiesta dei video), `pause()` e resta il poster; CSS `opacity: .32`.
- Lazy: i `<source>` vengono scelti e caricati in
  `requestIdleCallback` (timeout 2000 ms): `moneta-mobile.*` sotto 640 px,
  `moneta-pc.*` sopra; `v.load()` e `play()` avvengono nella stessa
  funzione, poi `IntersectionObserver` (threshold 0.1) mette in pausa
  fuori schermo e riprende quando torna visibile; `visibilitychange`
  mette in pausa a scheda nascosta.
- `nottra_quant/dashboard.py`: la rotta `/assets/` risponde **HTTP/1.1**
  (prima HTTP/1.0). Con HTTP/1.0 Chromium blocca il caricamento dei
  video ("stalled", readyState 0): verificato con Edge headless e
  corretto; ora il `<video>` locale parte.

## Verifica (Edge headless via CDP, dashboard locale su 127.0.0.1:8011)

Misure da `C:/Users/anelk/AppData/Local/Temp/cdp62b.mjs` e
`cdp62recap.mjs`, viewport 390x844, 768x1024, 1440x900, zoom 200%:

- 390 px: sorgente `moneta-mobile.webm` (720x1280), `readyState` 4,
  `paused: false`, durata 4 s; scrollWidth = clientWidth = 375 (la
  barra di scorrimento occupa 15 px); h1 e banner sono l'elemento in
  cima al centro (z-index 1) e il video resta sotto (opacity 0.22).
- 768 px: sorgente `moneta-pc.webm` (1920x1080), in riproduzione;
  scrollWidth = clientWidth = 753.
- 1440 px: sorgente `moneta-pc.webm`, in riproduzione;
  scrollWidth = clientWidth = 1425.
- Zoom 200% a 390 px: nessun overflow (375 = 375), video mobile in
  riproduzione, h1 in cima.
- Pausa fuori vista: scroll in fondo → `paused: true` (video non in
  vista); ritorno in cima → `paused: false`.
- FPS: rAF 60,11 fps (1440 px), video presentato 11,95 fps (48 frame in
  3,011 s), 0 frame scartati (`droppedVideoFrames: 0`); a 390 px video
  mobile 12 fps, 0 frame scartati.
- Caricamento (cache svuotata): con video `domContentLoaded` 106 ms,
  `load` 3358 ms (l'evento load aspetta il video), poster 52.950 byte;
  senza video (URL `moneta-*` bloccati) `domContentLoaded` 81 ms,
  `load` 100 ms; resta il poster. Tempo fino a video pronto su 390 px:
  4,69 s; su 1440 px: 2,52 s (rete locale, Edge headless).
- Reduced motion: nessun `<source>`, nessuna richiesta ai video (solo
  `poster.webp: 200`), `paused: true`, `opacity: 0.32`, poster visibile.
- Video bloccati (file mancanti simulati): richiesta solo del poster,
  layout identico, nessun errore in console.
- Console: nessun errore o eccezione nei giri di verifica.
- Screenshot in `docs/block62/`:
  `dashboard-390.png`, `dashboard-768.png`, `dashboard-1440.png`,
  `dashboard-390-zoom200.png`, `dashboard-390-reduced-motion.png`,
  `dashboard-1440-no-video.png`.

## Limiti e cose non misurate

- La verifica è fatta in Edge headless via CDP (finestra senza GPU),
  non su un telefono fisico né con un mouse/tocco reale.
- I tempi di caricamento sono su 127.0.0.1 (rete locale), non su
  internet; i video sono su Vercel solo come file statici ma le pagine
  pubbliche del sito non incorporano ancora il video (solo la dashboard
  locale lo usa).
- I frame intermedi sono stati rimossi dopo il render: chi vuole
  rifare il video deve rilanciare i comandi sopra.
- Il render è su CPU; non è stato provato un render GPU.
