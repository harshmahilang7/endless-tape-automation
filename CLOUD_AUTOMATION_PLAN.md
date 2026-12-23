# Endless Tape — 100% Cloud-Automated Production Architecture

**User Requirement:** Zero local PC / RTX 5070 Ti dependency in production. Everything runs automatically via **Google Colab (Ubuntu CLI mode + GPU)** + **`gflow` CLI** + **GitHub Actions**.

## Pipeline Architecture (Modern Hinglish Kinetic + 2-Upload Strategy)
1. **Calendar, Channel Analytics & Resilient Groq Brain (`GitHub Actions` / `groq_resilient.py` + `brain_groq.py`):**
   - `hindu_calendar.py` selects today's Hindu deity, vaar/festival theme, vocal style (`male` / `female` / `duet`), balanced tempo (`68–78 BPM`), and varied duration (`140–195s`).
   - `brain_groq.py` pulls YouTube Analytics v2 (`estimatedMinutesWatched`) with an automatic **YouTube Data API v3 stats ranker fallback** (`views`, `likes`, `comments`, `tags`) + YouTube Suggest search trends so topics chase what actually ranks on the channel.
   - `groq_resilient.py` calls Groq (`openai/gpt-oss-120b` / `qwen/qwen3.8-27b`) with **multi-key rotation, exact `Retry-After` / reset-header sleep on 429 limits, disk checkpoints, and strict minimum word/line completeness validation** (never silently accepting truncated prompts).
2. **Audio & Visual Asset Generation (`Google Colab Ubuntu CLI + GPU` + `gflow` CLI):**
   - **Audio (`ACE-Step 1.5 Turbo + RagaLoRA`):** Official turbo params (`shift=3.0`, `inference_steps=8`, `dcw_enabled=True`, `RagaLoRA=0.78`, `guidance_scale=1.0`, clean `-14 LUFS` mastering with `NO afftdn` so vocals have zero watery phase shimmer).
   - **Full-Screen Backgrounds & Transparent Assets Only:**
     - **Full-screen only:** `8` painterly `16:9` scene backgrounds (`nano2`, **0 credits**) stripped via reverse alpha-blend (`watermark_remover.py`), plus up to `2` **`veo-lite` `16:9` AI video clips** ONLY when Flow balance **`credits > 50`** (falling back cleanly to `0`-credit `nano2` + `layers` when `<= 50`).
     - **All foreground characters & props = 100% Transparent RGBA PNGs:** Separated via `gflow image layers` (**0 Veo credits**, watermark-stripped on RGBA channels) — zero opaque cutouts and zero white fringes.
3. **Phonetic Alignment, Kinetic 2K Render & Dual-Release YouTube Packaging (`GitHub Actions`):**
   - Phonetic DP aligner (`bhajan_modern_pipeline.py`) splits Faster-Whisper word timestamps across instrumental pauses (`>= 1.8s` gaps) and syncs crisp Hinglish lyrics cleanly to vocal entry/exit times.
   - `assemble_modern_hinglish.py` pre-inpaints foreground silhouettes out of layered backgrounds (`zero double-vision ghosting`), places giant condensed Hinglish display words **behind** separated foreground subjects, animates multi-waypoint camera Zoom-In <-> Zoom-Out pans across varied focal spots with Z-depth parallax props, and applies curved edges + top-right Endless Tape logo (zero dated falling dot snow).
   - **Dual YouTube Releases per Bhajan + 3 A/B Variants Each (`ab_thumbnails.py` + `youtube_upload.py`):**
     1. **Short Single Track (`2–4 min` 2K Hinglish Lyrical Video):** + **3 Title Variants** & **3 Metallic/Layered 1280×720 Thumbnails** (`thumbnail.jpg`, `thumbnail_v2.jpg`, `thumbnail_v3.jpg`, `ab_variants.json`).
     2. **8-Hour (`28800s`) 2K Seamless Looped Stream (`--build-8h`):** Built cleanly via FFmpeg stream-copy loop + **3 Distinct 8-Hour Titles & "8 HOURS" Highlighted Thumbnails** (`thumbnail_8h_v1..3.jpg`, `ab_variants_8h.json`) + top-right branding.
