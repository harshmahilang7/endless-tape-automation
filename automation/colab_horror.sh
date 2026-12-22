#!/usr/bin/env bash
# Google Colab T4 GPU Launcher for Horror Reels (Three.js + Playwright + Multi-Speaker XTTS-v2)
set -euo pipefail

PROJECT_DIR="${1:-demo_horror}"

echo "[horror-colab] Installing Node.js 22, FFmpeg, and Chrome dependencies..."
apt-get update -qq
apt-get install -y -qq ffmpeg xvfb curl ca-certificates fonts-dejavu-core >/dev/null
if ! command -v node >/dev/null 2>&1 || [ "$(node -p 'process.versions.node.split(".")[0]')" -lt 22 ]; then
  curl -fsSL https://deb.nodesource.com/setup_22.x | bash - >/dev/null
  apt-get install -y -qq nodejs >/dev/null
fi

echo "[horror-colab] Installing Python & XTTS-v2 packages (GPU)..."
pip install -q "torch==2.5.1" "torchaudio==2.5.1" "transformers==4.57.1" "protobuf>=5.26" coqui-tts soundfile numpy scipy pillow playwright
playwright install chromium --with-deps >/dev/null

mkdir -p "$PROJECT_DIR"/{data,review,renders,audio}
cp -rn third_party/sachin-tech-horror-reels/template/* "$PROJECT_DIR"/ 2>/dev/null || true

echo "[horror-colab] Generating multi-speaker XTTS-v2 Hindi narration..."
COQUI_TOS_AGREED=1 python3 - "$PROJECT_DIR" <<'PYEOF'
import json, sys
import numpy as np, soundfile as sf, torch
from pathlib import Path
from TTS.api import TTS

P = Path(sys.argv[1])
S = json.loads((P / "script.json").read_text(encoding="utf-8"))
device = "cuda" if torch.cuda.is_available() else "cpu"
tts = TTS("tts_models/multilingual/multi-dataset/xtts_v2").to(device)

refs = {
    "narrator": "assets/voice_refs/female_narrator.wav",
    "maa": "assets/voice_refs/secret_whispering.wav",
    "ghost": "assets/voice_refs/dark_documentary.wav",
    "male": "assets/voice_refs/scared_voice.wav",
}
default_ref = "assets/voice_refs/dark_documentary.wav"

chunks, sr = [], 24000
pause = np.zeros(int(sr * 0.30), dtype=np.float32)

for idx, line in enumerate(S["lines"]):
    tmp = P / "audio" / f"line_{idx:02d}.wav"
    ref = refs.get(line.get("who", "narrator"), default_ref)
    if not Path(ref).exists():
        ref = default_ref
    tts.tts_to_file(
        text=line["text"],
        speaker_wav=ref,
        language="hi",
        file_path=str(tmp),
        split_sentences=False,
        temperature=0.72,
        repetition_penalty=5.0,
        speed=1.12,
    )
    data, file_sr = sf.read(str(tmp), dtype="float32")
    sr = file_sr
    chunks.extend([data, pause])

sf.write(str(P / "audio" / "viraj_horror.wav"), np.concatenate(chunks), sr)
print("Saved multi-speaker audio ->", P / "audio" / "viraj_horror.wav")
PYEOF

echo "[horror-colab] Aligning timeline, rendering 3D Three.js frames, and mixing horror SFX..."
cd "$PROJECT_DIR"
python3 engine/timeline.py --voice audio/viraj_horror.wav
xvfb-run -a node engine/capture.mjs video
xvfb-run -a node engine/capture.mjs cues
python3 engine/mix.py

ffmpeg -v error -y -i renders/video.mp4 -i data/mix.wav -map 0:v -map 1:a \
  -vf "scale=in_range=full:out_range=tv:in_color_matrix=bt709:out_color_matrix=bt709,format=yuv420p" \
  -c:v h264_nvenc -preset p4 -cq 20 -maxrate 14M -bufsize 28M \
  -color_range tv -colorspace bt709 -color_primaries bt709 -color_trc bt709 \
  -c:a aac -b:a 192k -movflags +faststart -shortest renders/final.mp4 || \
ffmpeg -v error -y -i renders/video.mp4 -i data/mix.wav -map 0:v -map 1:a \
  -vf "scale=in_range=full:out_range=tv:in_color_matrix=bt709:out_color_matrix=bt709,format=yuv420p" \
  -c:v libx264 -preset veryfast -crf 20 -maxrate 14M -bufsize 28M \
  -color_range tv -colorspace bt709 -color_primaries bt709 -color_trc bt709 \
  -c:a aac -b:a 192k -movflags +faststart -shortest renders/final.mp4

echo "[horror-colab] DONE -> $PROJECT_DIR/renders/final.mp4"
