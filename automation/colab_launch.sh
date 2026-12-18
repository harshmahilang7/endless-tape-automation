#!/usr/bin/env bash
# Google Colab CLI Mode Launcher (T4 GPU NVENC + gflow session restore)
set -euo pipefail

echo "[colab] Installing system & Python dependencies..."
apt-get update -qq && apt-get install -y -qq ffmpeg xvfb fonts-dejavu-core >/dev/null
pip install -q -r requirements.txt

# Optional: install XTTS-v2 ($0 Hindi voice cloning) when narrator_ref.wav is present
if [[ -f "assets/narrator_ref.wav" ]]; then
  echo "[colab] Found assets/narrator_ref.wav — installing coqui-tts for $0 realistic Hindi voice cloning..."
  pip install -q coqui-tts
fi

# Optional: restore encrypted gflow session if GFLOW_ENC_KEY and gflow_linux.tgz.enc exist
if [[ -n "${GFLOW_ENC_KEY:-}" && -f "gflow_linux.tgz.enc" ]]; then
  echo "[colab] Restoring encrypted gflow session..."
  openssl enc -aes-256-cbc -d -pbkdf2 -in gflow_linux.tgz.enc -out gflow_linux.tgz -pass env:GFLOW_ENC_KEY
  tar -xzf gflow_linux.tgz -C "$HOME"
fi

echo "[colab] Launching Stories of God Autopilot (GPU NVENC)..."
xvfb-run -a python3 run_autopilot.py --encoder nvenc "$@"
