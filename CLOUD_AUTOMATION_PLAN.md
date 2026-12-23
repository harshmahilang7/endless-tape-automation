# Endless Tape — 100% Cloud-Automated Production Architecture

**User Requirement:** Zero local PC / RTX 5070 Ti dependency in production. Everything runs automatically via **Google Colab (Ubuntu/GPU)** + **GitHub Actions**.

## Pipeline Split (0 Credits)
1. **Calendar & Storyboard Planning (`GitHub Actions` / `Groq`):**
   - `hindu_calendar.py` selects today's Hindu deity, vaar/festival theme, vocal style (`male` / `female` / `duet`), balanced tempo (`68–84 BPM`), and varied duration (`135–195s`).
   - Groq (`openai/gpt-oss-120b`) writes original Devanagari Hindi lyrics, SEO metadata, 4–5 dark-void character pose prompts, and 6–8 character-free atmospheric background prompts.
2. **Audio & Asset Generation (`Google Colab Ubuntu + T4 GPU`):**
   - Runs `ACE-Step 1.5 + RagaLoRA` (`scale=0.65`, `24` steps, `use_cot_caption=False`, Raag-melody caption, `afftdn` noise-free warm mastering) to produce `song.wav`.
   - Runs `gflow` CLI (`nano2`, 0 credits) using the saved cloud session to generate the 4 dark-void character poses + 6 atmospheric backgrounds and pushes them to `harshmahilang7/endless-tape-automation`.
3. **Cutout, Sync, 2D Storyboard Render & YouTube Upload (`GitHub Actions`):**
   - `rembg` (`isnet-general-use` + alpha matting + edge defringe + scene rim-light) extracts clean character cutouts with zero white fringes.
   - `faster-whisper` aligns every Devanagari lyric line to exact singing timestamps.
   - `assemble_ae_lyrical.py` renders the 2K (`2560x1440`) 6-layer After-Effects-style storyboard video (Zoom-In text -> Zoom-Out side character reveal, 3D palette-matched typography, rising embers, rounded matte, top-right Endless Tape logo).
   - `youtube_upload.py` uploads & schedules (+48h buffer) using the lifetime `YT_REFRESH_TOKEN`.
