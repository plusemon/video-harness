# Reel Studio — Universal AI Video Reels Maker

Universal AI video Reels maker that turns any topic, idea, story or message into a
9:16 vertical Reel. It currently ships with a bilingual (Bengali + Urdu) workflow:
LLM script → TTS voiceover → synced subtitles → FFmpeg render with background,
Ken Burns motion, particles, watermark and music mix.

It ships with two interfaces that share the same modules:

- **CLI** — `main.py` (unchanged behaviour, dry-run supported)
- **Web GUI** — `server.py` (FastAPI) + `frontend/` (Vue 3 + Tailwind CSS v4)

## Web GUI quickstart (Ubuntu)

Prerequisites: Python 3.11+, Node.js 18+, and FFmpeg.

```bash
# 1. System dependency (once)
sudo apt update && sudo apt install -y ffmpeg

# 2. Enter the project
cd /home/emon/Projects/video-harness

# 3. Backend dependencies (FastAPI, Uvicorn, multipart uploads)
.venv/bin/python -m pip install -r requirements.txt
# or, minimally:
# .venv/bin/python -m pip install fastapi uvicorn python-multipart

# 4. Frontend dependencies + production build
cd frontend
npm install
npm run build
cd ..

# 5. Start the server (serves API + built Vue app on port 8000)
.venv/bin/python -m uvicorn server:app --host 0.0.0.0 --port 8000
```

Open <http://localhost:8000>.

> If `.venv` does not exist yet:
> `python3 -m venv .venv && .venv/bin/python -m pip install -r requirements.txt`

### Development mode (hot reload)

```bash
# Terminal 1 — API on :8000
.venv/bin/python -m uvicorn server:app --reload --port 8000

# Terminal 2 — Vite dev server on :5173 (proxies /api and /assets to :8000)
cd frontend && npm run dev
```

Open <http://localhost:5173>.

### API keys

Copy `.env.example` to `.env` and fill at least one LLM key
(`GEMINI_API_KEY` or `OPENAI_API_KEY`; optional `OPENAI_BASE_URL` for
OpenAI-compatible endpoints). ElevenLabs is optional — Edge TTS works free.

### Voiceover engines

- **Edge TTS** (default) — free Bengali neural voice; all bn-BD and bn-IN voices
  are selectable with cached previews.
- **ElevenLabs** — needs `ELEVENLABS_API_KEY`. Voices load from `GET /v2/voices`
  through the backend (default voices are expiry-prone, so none are hardcoded);
  pick a listed voice, a custom voice ID, or play its `preview_url`. Use
  `eleven_v3` for Bengali (`eleven_multilingual_v2` does not support Bengali).
  Voice Library voices require a paid plan to use via the API.
- **Gemini TTS** — reuses `GEMINI_API_KEY`; one request per script, one part per
  line with its own `style` direction. Pick **Final** (`gemini-3.8-flash-tts`,
  best emotion) or **Draft** (`gemini-3.8-flash-lite-tts`) in the studio.
  Voice previews use one fixed Bangla sentence with Draft and are cached
  permanently (a new preview costs 1 Draft request).

### Tone, style and speech tags

Generated scripts carry a script-level `mood` and a short English `style`
direction per line (under 60 characters, 8 words max) derived from the full
script context. Inline vocal tags use **canonical angle brackets** — `<sigh>` —
matching Gemini TTS; square brackets (`[sigh]`) are also accepted on input and
normalized to angle brackets. Tags are stripped from subtitles and captions.

There are **40 supported tags**, grouped into 6 categories:

- **Laughter & Joy:** `cheer`, `laugh`, `laughter`, `chuckle`, `chuckles`,
  `giggle`, `snicker`, `cackle`
- **Sadness, Pain & Frustration:** `cry`, `sob`, `whimper`, `moan`, `groan`,
  `argh`, `sigh`, `sighs`
- **Anger & Disapproval:** `growl`, `grr`, `grunt`, `hiss`, `snort`, `pff`, `tsk`
- **Shock, Fear & Loud Calls:** `gasp`, `scream`, `shriek`, `shout`
- **Breathing & Relief:** `breath`, `exhales`, `heavy breath`, `pant`, `phew`
- **Physical Sounds & Pauses:** `cough`, `throat-clearing`, `sneeze`, `yawn`,
  `whispering`, `whispers`, `short pause`, `long pause`

Rules: at most **1 tag per line** and **3 per script**, at a natural
word/punctuation boundary, never glued inside a word and never adjacent to
another tag. Tags must be English and belong only in the Bengali spoken line —
not in `urdu`, `style`, `mood` or `title`. Prefer `style` for sustained
delivery (e.g. whispering, breathless, tearful); reserve inline tags for
momentary vocal bursts and pauses, and avoid tagging the hook or final line
unless essential.

The script prompt prefers per-line `style` over tags and guides the model to
choose `mood`, then styles, then tags in that order. Manual edits validate the
same tag rules; `style` is optional for manual lines (empty means plain TTS).
The editor exposes a categorized **+ Tag** picker for all 40 tags and shows the
same validation as the backend.

**Provider support**

| Engine | Inline vocal tags | Pause tags |
| --- | --- | --- |
| Gemini TTS | All 40 tags sent inline | Sent to Gemini |
| Edge TTS / ElevenLabs | Stripped (with a logged warning) | Split into real inserted silence (short 250 ms, long 700 ms) |

Gemini's free tier allows **10 requests per day per model**, resetting at
midnight Pacific. The studio shows today's count for each model and never
switches models automatically on a 429. Identical scripts are served from
`output/.cache/tts/` and cost no quota.

### Background motion

Background images use one cinematic motion preset for the whole video. Pick
**Auto (follows mood)** to resolve deterministically from the script's `mood`
(calm → Slow Push-In, sad → Pan Left, hopeful → Pull-Back Reveal, intense →
Classic Ken Burns, dreamy → Breathing Zoom, nostalgic → Pan Right, epic →
Diagonal Drift), or override it with Off, Classic Ken Burns, Slow Push-In,
Pull-Back Reveal, Pan Left, Pan Right, Diagonal Drift or Breathing Zoom.
**Motion intensity** scales zoom/pan distance between 0.5× and 1.5×. The live
preview approximates the FFmpeg camera move in sync with the voiceover
scrubber; the rendered MP4 is authoritative. New renders default to Auto,
while saved runs from before presets existed keep their original Ken Burns
look. CLI: `--bg-effect <preset|auto|off> --bg-intensity 1.0`.

### Line timing

`auto` alignment uses Edge sentence boundaries when available, then FFmpeg
`silencedetect` to split the single audio file at the detected pauses, then
`stable-ts` or `whisper` if installed, and finally proportional
character-length timing. Segments are always clamped and non-overlapping; if
`auto` falls back to proportional timing a warning is logged and shown in the
studio. `--align silencedetect` (CLI) forces the FFmpeg silence-based splitter.

## Studio layout

- **Left panel** — topic + LLM provider, background/music/particle pickers and
  uploaders, TTS provider + voice/music volume + fade-out, watermark text/corner,
  Bengali & Urdu fonts, subtitle fade duration.
- **Center panel** — live 9:16 preview (background, vignette, watermark, styled
  dual-language subtitles for the active line, voiceover scrubber that follows
  timestamps, and the selected background track mixed at the configured BGM
  volume with the same fade-out as the final render). After rendering it
  switches to an HTML5 player with **Download MP4**.
- **Right panel** — editable script cards (Bengali, Urdu, start/end seconds) with
  add / remove / reorder before audio generation or rendering.
- **Bottom bar** — Generate Script → Generate Audio & Timestamps → Render Final
  Video with step progress, status, and a live log/error panel.
- **Header** — History dropdown listing past runs from `output/`; click any run to
  reopen its script, settings, assets, audio and rendered video.

## Run artifacts

Every script/audio/render is stored in `output/<run_id>/`:

```text
output/<run_id>/
├── run.json          # topic, lines, segments, settings, asset names, timestamps
├── script.json       # generated ReelScript
├── voiceover.mp3     # synthesized narration
├── timestamps.json   # line-level start/end segments
├── subtitles.ass     # styled dual-language subtitles
└── final.mp4         # rendered vertical Reel
```

Uploaded assets are stored in `assets/backgrounds/`, `assets/bg_music/` and
`assets/overlays/`.

## REST API

| Method & route | Purpose |
| --- | --- |
| `GET /api/health` | Server status, configured keys, UI defaults |
| `GET /api/speech-tags` | Shared 40-tag registry, categories and editor limits |
| `GET /api/voices/elevenlabs` | List ElevenLabs voices (server-side API key) |
| `POST /api/voices/gemini/preview` | Generate/cache a Gemini Draft voice preview |
| `POST /api/voices/edge/preview` | Generate/cache an Edge TTS voice preview |
| `POST /api/script/generate` | Generate a short Reel script from any topic |
| `GET /api/assets` / `POST /api/assets/upload` | List / upload background, music, overlay |
| `POST /api/audio/generate` | Synthesize voiceover + derive timestamps |
| `POST /api/render` | Build `.ass`, burn subtitles + mix audio into MP4 |
| `GET /api/runs` | List saved runs for History |
| `GET /api/runs/{run_id}` | Full run metadata + script + media URLs |
| `GET /api/runs/{run_id}/video` | Stream/download rendered MP4 (`?download=1`) |
| `GET /api/runs/{run_id}/audio` | Stream voiceover MP3 |
| `DELETE /api/runs/{run_id}` | Delete a run folder |

Interactive docs: <http://localhost:8000/docs>.

## CLI

```bash
.venv/bin/python main.py "একাকীত্ব ও রাত" --dry-run
.venv/bin/python main.py "একাকীত্ব ও রাত" --provider auto --tts edge-tts --output out.mp4
```

## Tests

```bash
.venv/bin/python -m unittest discover -s tests -v
```
