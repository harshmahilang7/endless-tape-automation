# Horror Reels — Google Colab Setup & Run Guide (0 Credits)

Run the **3D Three.js + Playwright + Multi-Speaker XTTS-v2** Horror Reels engine completely free on **Google Colab (T4 GPU)** from any laptop/PC.

---

## Step 1: Open Google Colab with T4 GPU
1. Go to [colab.research.google.com](https://colab.research.google.com/) and create a **New Notebook**.
2. Click **Runtime -> Change runtime type -> T4 GPU -> Save**.

---

## Step 2: Clone & Run One Command (Cell 1)
Paste and run this in your Colab cell:

```bash
!git clone https://github.com/harshmahilang7/endless-tape-automation.git repo
%cd repo/automation
!bash colab_horror.sh demo_horror
```

This single script automatically installs:
- **Node.js 22** + **Playwright Chromium** (renders 3D Three.js scenes)
- **FFmpeg** (joins video + mixes 78 horror SFX cues + dread music)
- **PyTorch + Coqui XTTS-v2** (clones multi-speaker voices from `assets/voice_refs/` on T4 GPU at `speed=1.12`)

---

## Step 3: Download Your Finished Reel (Cell 2)
```python
from google.colab import files
files.download('/content/repo/automation/demo_horror/renders/final.mp4')
```

---

## How Multi-Speaker Voices Work
In `script.json`, each line has a `"who"` tag (`"narrator"`, `"maa"`, `"ghost"`, `"male"`). `colab_horror.sh` maps each character to a distinct reference clip in `assets/voice_refs/`:
- `"narrator"` -> `assets/voice_refs/female_narrator.wav`
- `"maa"` -> `assets/voice_refs/secret_whispering.wav`
- `"ghost"` -> `assets/voice_refs/dark_documentary.wav`
- `"male"` -> `assets/voice_refs/scared_voice.wav`

*(All 30 Viraj emotion clips from `VOICE` are included in `assets/voice_refs/` — you can swap any `.wav` per character.)*

---

## Two Separate Engines in This Repo
- **2.5D Reels (`run_autopilot.py` / `colab_launch.sh`):** 2K `2560x1440` + `1080x1920` Shorts using `nano2` (0 credits) + optional `veo-lite` (`--credit-mode hybrid`).
- **Horror Reels (`colab_horror.sh`):** 100% local/Colab 3D Three.js + Playwright + FFmpeg (`1080x1920`) at **0 Flow credits**.
