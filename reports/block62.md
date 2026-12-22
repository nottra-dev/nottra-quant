# Blocco 62 - Animazione 3D della moneta d'oro ₿

## Cosa è stato fatto

- Scena Blender riscritta in `scripts/blender/animazione.py`: moneta d'oro
  con simbolo ₿ in rilievo, materiale oro PBR con mappa procedurale di
  micro graffi (roughness + bump), luci a 3 punti (Key calda, Fill
  fredda, Rim), ombre morbide, camera 50 mm con DOF f/4 e motion blur,
  colori AgX, loop perfetto di 4 s (sosta frontale di 2 s continui
  attraverso la giunzione, rotazione 360° con smoothstep, dondolio ±2°,
  camera ±3°).
- Render completo PC 1920x1080 e telefono 720x1280, 12 fps, 48 frame,
  12 campioni con denoise e adaptive sampling (motivo: probe a 16
  campioni 1920x1080 da 155,8 s/frame, troppo lento; la regola del brief
  dice di scendere a 12 fps e 4-5 s quando un frame supera 1 minuto).
- Esportati WebM (VP9) e MP4 (H.264) con ffmpeg 8.0.1, poster WebP vero.
- Integrazione nella dashboard (`nottra_quant/dashboard_v63.py`): video
  nell'intestazione sotto i testi (opacity .22, z-index 0), niente
  autoplay, scelta mobile/PC sotto/sopra 640 px, caricamento lazy in
  requestIdleCallback, pausa fuori vista (IntersectionObserver) e a
  scheda nascosta (visibilitychange), `prefers-reduced-motion` mostra
  solo il poster senza scaricare i video, poster come fallback se i
  video mancano.
- Correzione necessaria in `nottra_quant/dashboard.py`: la rotta
  `/assets/` risponde HTTP/1.1 (con HTTP/1.0 Chromium bloccava il video
  in "stalled"). Inoltre in `dashboard_v63.py` `v.load()` e `play()` ora
  avvengono nello stesso passo per evitare una richiesta video abortita.
- `.gitignore`: aggiunti `user_data/blender/` (Blender portabile, non
  committato) e `site/assets/3d/frames_pc/`, `frames_mobile/`.
- Documentazione: `docs/animazione-3d.md`. Screenshot: `docs/block62/`.

## Numeri misurati

### Pesi file (ls -l e ffprobe)

| File | Dimensioni | Peso | Limite |
| --- | --- | --- | --- |
| `moneta-pc.webm` | 1920x1080, VP9, 12 fps, 48 frame, 4 s | 990.057 byte (0,94 MB) | ≤ 1,5 MB |
| `moneta-pc.mp4` | 1920x1080, H.264, 12 fps, 48 frame, 4 s | 1.001.816 byte (0,96 MB) | ≤ 1,5 MB |
| `moneta-mobile.webm` | 720x1280, VP9, 12 fps, 48 frame, 4 s | 674.171 byte (0,64 MB) | ≤ 1 MB |
| `moneta-mobile.mp4` | 720x1280, H.264, 12 fps, 48 frame, 4 s | 655.214 byte (0,62 MB) | ≤ 1 MB |
| `poster.webp` | 1920x1080, WebP quality 82 | 52.650 byte (51,4 KB) | ≤ 200 KB |

### Tempi render (Blender 5.2.3 LTS, ffmpeg 8.0.1, CPU)

- Probe 1920x1080, 16 campioni: 155,8 s/frame (frame 20); 12 campioni:
  80,6 s/frame (frame 20), 66,7 s (frame 1).
- PC: prima sessione frame 1-37 in 2435 s (40 min 35 s di log, ≈ 65,8
  s/frame compresa la preparazione scena); ripresa frame 38-48 (11
  frame) in 715,3 s (media 65,0 s/frame). Totale ≈ **3150 s (52 min
  30 s)**.
- Telefono: 48 frame in **2753,8 s (45 min 54 s)**, media **57,37
  s/frame** (min 19,4 s, max 101,1 s).
- Codifica: PC WebM 22,7 s, MP4 5,8 s; telefono WebM 20,5 s, MP4 3,5 s;
  poster WebP quality 82.

### Verifica dashboard (Edge headless via CDP, 127.0.0.1:8011)

- 390 px: video mobile `moneta-mobile.webm` (720x1280) in riproduzione,
  durata 4 s; scrollWidth = clientWidth = 375; h1 e banner sono
  l'elemento in cima (z-index 1), video sotto con opacity 0.22.
- 768 px: `moneta-pc.webm` (1920x1080) in riproduzione; 753 = 753.
- 1440 px: `moneta-pc.webm` in riproduzione; 1425 = 1425.
- Zoom 200% a 390 px: 375 = 375 (nessun overflow), video mobile in
  riproduzione, h1 in cima.
- Scroll in fondo: `paused: true`; ritorno in cima: `paused: false`.
- FPS: rAF 60,11 fps a 1440 px; video 11,95 fps (48 frame in 3,011 s),
  0 frame scartati; mobile 12 fps, 0 frame scartati.
- Caricamento (cache vuota): con video domContentLoaded 106 ms, load
  3358 ms (aspetta il video); senza video domContentLoaded 81 ms, load
  100 ms (resta il poster). Video pronto: 4,69 s a 390 px, 2,52 s a
  1440 px.
- `prefers-reduced-motion: reduce`: nessun `<source>`, solo richiesta
  `poster.webp` (200), `paused: true`, opacity 0.32.
- Video bloccati (simulazione file mancanti): solo `poster.webp` (200),
  layout uguale, nessun errore in console.
- Console: nessun errore o eccezione.

## Screenshot

- `docs/block62/dashboard-390.png`
- `docs/block62/dashboard-768.png`
- `docs/block62/dashboard-1440.png`
- `docs/block62/dashboard-390-zoom200.png`
- `docs/block62/dashboard-390-reduced-motion.png`
- `docs/block62/dashboard-1440-no-video.png`

## Cose non misurate / limiti

- Verifica in Edge headless (senza GPU) via CDP: nessun telefono fisico,
  nessun tocco/mouse reale.
- Tempi di caricamento misurati su rete locale (127.0.0.1), non su
  internet.
- Render su CPU soltanto; nessuna prova su GPU.
- Le pagine pubbliche del sito statico non incorporano il video: il
  video è nell'intestazione della dashboard locale. Il sito pubblica i
  file in `site/assets/3d/` col deploy.
- Push GitHub non eseguito: il token git attuale è scaduto
  (`Invalid username or token`); serve un token nuovo da Ahsen.
- Solo paper trading. Nessun soldo vero. Nessun consiglio finanziario.

## File prodotti

- `scripts/blender/animazione.py`
- `site/assets/3d/moneta-pc.webm`, `moneta-pc.mp4`,
  `moneta-mobile.webm`, `moneta-mobile.mp4`, `poster.webp`
- `nottra_quant/dashboard_v63.py`, `nottra_quant/dashboard.py` (rotta
  `/assets/` HTTP/1.1)
- `docs/animazione-3d.md`, `reports/block62.md`, `docs/block62/*.png`
- `.gitignore`, `README.it.md`, `docs/index.md`, `docs/roadmap.md`
