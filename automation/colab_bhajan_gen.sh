#!/usr/bin/env bash
# Sequential, crash-resumable Google Colab (T4 GPU / CLI) generator for Modern Hinglish 2K + 8H Bhajans.
# Runs stages strictly ONE AT A TIME and frees GPU VRAM between steps to prevent Colab OOM crashes.
# Usage:
#   !GROQ_API_KEY="gsk_..." bash automation/colab_bhajan_gen.sh "Shri Krishna" 155 "/content/bhajan_work"

set -euo pipefail

DEITY="${1:-}"
DURATION="${2:-155}"
WORK_DIR="${3:-/content/bhajan_work}"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

mkdir -p "${WORK_DIR}"
echo "[colab] Stage 1/4: Installing dependencies & RagaLoRA (resumable)..."
if [ ! -d "/content/ACE-Step-1.5" ]; then
  git clone --depth 1 https://github.com/ACE-Music/ACE-Step-1.5.git /content/ACE-Step-1.5
fi
pip install -q uv hf_xet huggingface_hub faster-whisper requests

python - <<'PY'
from huggingface_hub import snapshot_download
from pathlib import Path
out_dir = Path("/content/ACE-Step-1.5/ragalora")
if not out_dir.exists() or not any(out_dir.iterdir()):
    snapshot_download("veeceey/RagaLoRA-indian-music-ace-step", local_dir=str(out_dir))
PY

echo "[colab] Stage 2/4: Generating Groq Modern Hinglish Song + 8-Scene Plan -> ${WORK_DIR}/song.json..."
python - <<PY
import sys
from pathlib import Path
sys.path.insert(0, "${REPO_DIR}/automation/scripts")
from bhajan_modern_pipeline import generate_groq_modern_song_pack
generate_groq_modern_song_pack(Path("${WORK_DIR}"), force_deity="${DEITY}")
PY

WAV_PATH="${WORK_DIR}/song.wav"
if [ ! -f "${WAV_PATH}" ] || [ "$(stat -c%s "${WAV_PATH}")" -lt 200000 ]; then
  echo "[colab] Stage 3/4: Generating ACE-Step 1.5 studio bhajan audio (sequential T4 GPU, then releasing VRAM)..."
  (
    cd /content/ACE-Step-1.5
    uv sync --no-dev || pip install -q -e .
    python - <<PY
import gc, json, shutil, sys, torch
sys.path.insert(0, "/content/ACE-Step-1.5")
from acestep.handler import AceStepHandler
from acestep.llm_inference import LLMHandler
from acestep.inference import GenerationParams, GenerationConfig, generate_music

meta = json.load(open("${WORK_DIR}/song.json", encoding="utf-8"))
dit = AceStepHandler()
dit.initialize_service(project_root="/content/ACE-Step-1.5", config_path="acestep-v15-turbo", device="cuda")
dit.add_lora("/content/ACE-Step-1.5/ragalora")
dit.set_use_lora(True)
dit.set_lora_scale(0.45)

llm = LLMHandler()
llm.initialize(checkpoint_dir="/content/ACE-Step-1.5/checkpoints", lm_model_path="acestep-5Hz-lm-1.7B", backend="pt", device="cuda")

params = GenerationParams(
    task_type="text2music",
    thinking=True,
    caption=meta.get("audio_caption", "Modern Mumbai studio Indian devotional anthem, soulful vocals, bamboo bansuri, acoustic tabla, dholak, harmonium, manjira, zero electronic synth"),
    lyrics=meta["lyrics"],
    bpm=int(meta.get("bpm", 74)),
    vocal_language="hi",
    duration=int("${DURATION}"),
    inference_steps=28,
    guidance_scale=1.2,
)
res = generate_music(dit, llm, params=params, config=GenerationConfig(batch_size=1, audio_format="wav"), save_dir="/content/bhajan_out")
shutil.copy2(res.audios[0]["path"], "${WAV_PATH}")
print("[colab] Saved WAV -> ${WAV_PATH}")
del dit, llm
gc.collect()
if torch.cuda.is_available():
    torch.cuda.empty_cache()
PY
  )
else
  echo "[colab] Stage 3/4: Reusing existing checkpoint ${WAV_PATH}"
fi

WHISPER_JSON="${WORK_DIR}/whisper_raw.json"
if [ ! -f "${WHISPER_JSON}" ]; then
  echo "[colab] Stage 4/4: Running Faster-Whisper word-level alignment (after VRAM clear)..."
  python - <<PY
import gc, json
from faster_whisper import WhisperModel
model = WhisperModel("small", device="cpu", compute_type="int8")
segs, _ = model.transcribe("${WAV_PATH}", word_timestamps=True, language="hi")
out = []
for s in segs:
    out.append({
        "start": round(float(s.start), 2),
        "end": round(float(s.end), 2),
        "text": s.text.strip(),
        "words": [{"start": round(float(w.start), 2), "end": round(float(w.end), 2), "word": w.word.strip()} for w in (s.words or [])],
    })
with open("${WHISPER_JSON}", "w", encoding="utf-8") as f:
    json.dump({"segments": out}, f, ensure_ascii=False, indent=2)
print("[colab] Saved Whisper alignment -> ${WHISPER_JSON}")
del model
gc.collect()
PY
else
  echo "[colab] Stage 4/4: Reusing existing checkpoint ${WHISPER_JSON}"
fi

echo "[colab] Complete sequential audio+sync pack ready in ${WORK_DIR}! Triggering local/CI render only after audio completes."
