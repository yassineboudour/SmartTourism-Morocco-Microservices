# SmartTourism Morocco V2 — Vidéo de démonstration (`demo-video/`)

Composition vidéo **1920×1080 (2 min 30 s / 150 s)** réalisée en HTML/CSS/GSAP au format **HyperFrames**, avec palette **Beige parchemin (`#F6EFE2`) · Vert émeraude (`#0F3D2E`) · Or impérial (`#C89B3C`)**, transitions rideau doré et pipeline audio/sous-titres **Edge-TTS + Faster-Whisper + FFmpeg**.

## Structure

```text
demo-video/
├── index.html                  # Composition HyperFrames (6 scènes, 75 s, 1080p)
├── styles.css                  # Direction artistique beige / vert / gold + motif zellige
├── timeline.js                 # Timeline GSAP déterministe (window.__timelines) + HUD preview
├── narration.json              # Script voix-off FR calibré scène par scène
├── package.json                # Scripts doctor / lint / preview / render (HyperFrames)
├── scripts/
│   ├── generate_audio.py       # Synthèse voix-off Edge-TTS + assemblage FFmpeg
│   ├── generate_subtitles.py   # Transcription Faster-Whisper -> SRT + word_timings.json
│   └── build_video.ps1         # Pipeline complet audio + sous-titres + rendu MP4
└── .gitignore                  # Ignore output/*.mp4, audio/*, node_modules/
```

## Scènes (2 min 30 s — 150 s)

1. **0–14 s — Ouverture & Vision** : compteurs animés (`2 952` lieux, `4` microservices, `10` migrations).
2. **14–34 s — Architecture Microservices** : Mobile Expo → Caddy 2 (`:8000/:443`) → `auth-service`, `catalogue-service`, `planner-ml-service`, `ai-rag-service` → PostgreSQL 16.4 + PostGIS + pgvector (4 rôles `svc_*`).
3. **34–54 s — Données, Qualité & Sécurité** : filtrage territorial (`-141`) et spam (`-10`), guides anonymisés, Argon2id, rotation tokens, anti-IDOR, jeton interne et validation `\x00`.
4. **54–74 s — Recommandeur Hybride `v1.2.0`** : comparatif `category_only` (`303,7 km`) vs `hybrid_diversified` (`22,4 km`, −92,7 %, diversité `+55,3 %`, `0,0000` doublon).
5. **74–92 s — Assistant RAG Multilingue** : `3 061` passages 384D, cosinus FR/EN `0,987` / FR/AR `0,923` / hors sujet `0,164`, mode extractif `65,5 ms` sans Ollama, `Semaphore(1)`.
6. **92–112 s — Fonctionnalités & Mobile Expo 58** : maquette mobile, FR/EN/AR + RTL + mode sombre, PostGIS `nearby`, budget MAD, historique & 👍/👎, `72/72` tests + export Android.
7. **112–134 s — Perspectives & APIs Complémentaires** : API météo temps réel (Open-Meteo / OpenWeatherMap), transport (ONCF / CTM / OSRM), taux de change MAD, événements/billetterie officielle, RAG hybride BM25 + vecteur & Ollama, accessibilité PMR.
8. **134–150 s — Validation Live & Clôture** : E2E live `23/23 PASS`, CI GitHub Actions `3/3 VERT`, mobile `72/72`, zéro PII.

## État des outils vérifié sur ce PC (2026-12-30)

| Outil | Statut | Détail |
|---|---|---|
| **`faster-whisper`** | **Installé** (`1.2.1`) | Modèles `base` et `small` déjà en cache HuggingFace local |
| **`ffmpeg`** | **Présent hors `PATH`** | `C:\Users\yassi\AppData\Local\ms-playwright\ffmpeg-1013\ffmpeg-win64.exe` (`9.1-essentials`) — auto-détecté par nos scripts |
| **`edge-tts`** | **Non installé** | Installer via `python -m pip install edge-tts` |
| **`hyperframes`** *(CLI HeyGen)* | **Non installé globalement** | Lancé à la demande via `npx --yes hyperframes` avec Node `v22.24.0` (`fnm`) — distinct du package Python HTTP/2 `hyperframe 6.2.1` |

## Prévisualiser immédiatement dans le navigateur

Ouvrir simplement `demo-video/index.html` dans Chrome/Edge (avec la barre de contrôle **Play / Pause / Timeline / Scène 1–6** en bas), ou via HyperFrames Studio :

```powershell
$env:PATH = "$env:APPDATA\fnm\node-versions\v22.24.0\installation;" + $env:PATH
cd demo-video
npm run preview
```

## Générer la vidéo MP4 complète (audio + sous-titres)

```powershell
# 1. Installer edge-tts si besoin (une seule fois)
python -m pip install edge-tts

# 2. (Recommandé pour HyperFrames) installer ffmpeg dans le PATH si absent
winget install Gyan.FFmpeg

# 3. Lancer le pipeline complet (ajouter -BurnSubtitles pour incruster les sous-titres)
powershell -ExecutionPolicy Bypass -File demo-video\scripts\build_video.ps1
```

Le MP4 final est généré dans `demo-video/output/smarttourism_v2_demo.mp4` (et ignoré par Git).
