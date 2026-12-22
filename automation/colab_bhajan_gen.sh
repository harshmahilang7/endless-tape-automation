#!/usr/bin/env bash
# One-command Free Google Colab (T4 GPU) generator for ACE-Step 1.5 + RagaLoRA Hindi Bhajans/Kirtans/Aartis.
# Usage in Colab cell:
#   !GROQ_API_KEY="your_key" bash automation/colab_bhajan_gen.sh "Shri Krishna" "Bhajan" 180

set -euo pipefail

DEITY="${1:-Shri Krishna}"
STYLE="${2:-Bhajan}"
DURATION="${3:-180}"

echo "[colab-bhajan] Installing ACE-Step 1.5 + RagaLoRA..."
if [ ! -d "/content/ACE-Step-1.5" ]; then
  git clone --depth 1 https://github.com/ACE-Music/ACE-Step-1.5.git /content/ACE-Step-1.5
fi
cd /content/ACE-Step-1.5
pip install -q uv hf_xet huggingface_hub
uv sync --no-dev || pip install -q -e .

python - <<'PY'
from huggingface_hub import snapshot_download
snapshot_download("veeceey/RagaLoRA-indian-music-ace-step", local_dir="/content/ACE-Step-1.5/ragalora")
PY

SLUG="$(echo "${DEITY}_${STYLE}" | tr '[:upper:] ' '[:lower:]_' | tr -cd 'a-z0-9_')"
META_JSON="/content/${SLUG}.json"
OUT_WAV="/content/${SLUG}.wav"

python /content/endless-tape-automation/automation/scripts/bhajan_seo_groq.py \
  --deity "${DEITY}" --style "${STYLE}" --hours 8 --out "${META_JSON}"

python - <<PY
import json, os, sys
sys.path.insert(0, "/content/ACE-Step-1.5")
from acestep.handler import AceStepHandler
from acestep.llm_inference import LLMHandler
from acestep.inference import GenerationParams, GenerationConfig, generate_music

meta = json.load(open("${META_JSON}", encoding="utf-8"))
dit = AceStepHandler()
dit.initialize_service(project_root="/content/ACE-Step-1.5", config_path="acestep-v15-turbo", device="cuda")
dit.add_lora("/content/ACE-Step-1.5/ragalora")
dit.set_use_lora(True)
dit.set_lora_scale(0.85)

llm = LLMHandler()
llm.initialize(checkpoint_dir="/content/ACE-Step-1.5/checkpoints", lm_model_path="acestep-5Hz-lm-1.7B", backend="pt", device="cuda")

params = GenerationParams(
    task_type="text2music",
    thinking=True,
    caption=(
        "1990s classic Indian Hindi devotional ${STYLE}, Hindustani classical kirtan, "
        "soulful Indian vocal with pure Hindi pronunciation and classical harkat, "
        "harmonium, bansuri bamboo flute, tanpura drone, gentle tabla and manjira temple bells, "
        "warm analog temple acoustics, no pop, no rap, no electronic"
    ),
    lyrics=meta["lyrics"],
    bpm=70,
    vocal_language="hi",
    duration=int("${DURATION}"),
    inference_steps=8,
    guidance_scale=1.0,
)
res = generate_music(dit, llm, params=params, config=GenerationConfig(batch_size=1, audio_format="wav"), save_dir="/content/bhajan_out")
print("Generated:", res.audios[0]["path"])
PY
