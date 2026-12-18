# ENDLESS_TAPE — $0 Cloud "Stories of God" & Shorts Autopilot

Automated pipeline for **10–30 min 2K (`2560x1440`) Stories of God / Spiritual Storytelling** + **YouTube Shorts (`1080x1920`)**, designed for **0 Flow credits** (using `gflow image t2i --model nano2` + FFmpeg motion) and runnable on **Google Colab (CLI / T4 GPU)** or **GitHub Actions**.

## Credit-Saving Architecture
- **Visuals (0 Flow Credits):** Uses `gflow image t2i --model nano2` (daily free quota, 0 credits) to generate 12–18 unique 16:9 story scenes, then animates them with FFmpeg Ken Burns zoom/pan + crossfades in 2K (`2560x1440`).
  - Optional `--credit-mode hybrid` uses `gflow video i2v` for **1 hero opening clip only** and `nano2` images for the rest.
- **Voiceover ($0):** Uses `edge-tts` (free Microsoft neural voices in English/Hindi) with automatic `.srt` subtitle generation.
- **Audio Master ($0):** Built-in stereo ambient/devotional pad + optional rain/fireplace + voice ducking, mastered to `-18 LUFS`.
- **Colab GPU Speed:** On Google Colab (T4 GPU), `--encoder nvenc` renders a 20-minute 2K video in ~2–4 minutes using `h264_nvenc`.

## Folder Structure
```text
automation/
├── colab_launch.sh              # One-command Google Colab CLI launcher
├── requirements.txt             # Python dependencies
├── run_autopilot.py             # Main pipeline orchestrator (long / short / both)
├── scripts/
│   ├── brain_groq.py            # Groq (gpt-oss-120b) multi-chapter story & Short scriptwriter
│   ├── watermark.py             # Flow sparkle watermark remover
│   ├── generate_media.py        # gflow nano2 images + edge-tts voice + stereo audio + thumbnail
│   ├── assemble_video.py        # 2K (2560x1440) long-form + 1080x1920 Short FFmpeg assembler
│   └── youtube_upload.py        # Resumable upload, playlist matching, +48h scheduled publish
└── .github/
    └── workflows/
        └── autopilot.yml        # GitHub Actions daily cron + manual dispatch template
```

## Quick Start — Google Colab CLI Mode
In a Google Colab notebook (with GPU T4 runtime enabled):
```bash
!git clone <YOUR_REPO_URL> repo
%cd repo/automation
!export GROQ_API_KEYS="..." GFLOW_ENC_KEY="..." YT_CLIENT_ID="..." YT_CLIENT_SECRET="..." YT_REFRESH_TOKEN="..."
!bash colab_launch.sh --mode both --duration 15 --credit-mode zero
```

## Quick Start — Local / Manual Run
```bash
pip install -r requirements.txt
python run_autopilot.py --mode both --duration 15 --credit-mode zero --encoder auto
```

## Required Secrets (GitHub Actions / Colab Env)
1. `GROQ_API_KEY` or `GROQ_API_KEYS` (comma-separated for auto-rotation)
2. `GFLOW_ENC_KEY` (+ `gflow-session` release with `gflow_linux.tgz.enc`)
3. `YT_CLIENT_ID` (Desktop OAuth 2.0 Client ID)
4. `YT_CLIENT_SECRET` (Desktop OAuth 2.0 Client Secret)
5. `YT_REFRESH_TOKEN` (scopes: `youtube.upload`, `youtube`, `yt-analytics.readonly`)
- Optional: `HF_TOKEN` (ZeroGPU audio), `SHEET_WEBHOOK_URL` (Google Sheets tracker)
