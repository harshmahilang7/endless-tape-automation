"""Headless Cloud Colab CLI Orchestrator for Ubuntu / GitHub Actions.

Runs inside Ubuntu CI (`--auth=adc` via decrypted `/tmp/colab_token.json`) to:
  1. Generate/resume Groq `song.json` (`--auto-groq`).
  2. Provision a free Colab T4 GPU runtime via `colab new --gpu T4`.
  3. Execute sequential GPU stages (ACE-Step 1.5 + RagaLoRA -> unload VRAM -> Faster-Whisper).
  4. Download `song.wav` and `whisper_raw.json` cleanly back to Ubuntu `work_dir`.
  5. Always terminate the Colab VM (`colab stop`) and wait-and-retry if T4 quota/reset occurs.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))


_REMOTE_WORKER = r"""
import gc, json, os, shutil, subprocess, sys
from pathlib import Path

WORK = Path("/content/bhajan_remote")
WORK.mkdir(parents=True, exist_ok=True)
meta = json.loads((WORK / "song.json").read_text(encoding="utf-8"))
dur = int(os.environ.get("SONG_DURATION", meta.get("target_duration_s", 150)))

def _sh(cmd):
    subprocess.run(cmd, shell=True, check=True)

if not Path("/content/ACE-Step-1.5").exists():
    _sh("git clone --depth 1 https://github.com/ACE-Music/ACE-Step-1.5.git /content/ACE-Step-1.5")

_sh("pip install -q uv hf_xet huggingface_hub faster-whisper")

from huggingface_hub import snapshot_download
lora_dir = Path("/content/ACE-Step-1.5/ragalora")
if not lora_dir.exists() or not any(lora_dir.iterdir()):
    snapshot_download("veeceey/RagaLoRA-indian-music-ace-step", local_dir=str(lora_dir))

wav_out = WORK / "song.wav"
if not wav_out.exists() or wav_out.stat().st_size < 200_000:
    os.chdir("/content/ACE-Step-1.5")
    _sh("uv sync --no-dev || pip install -q -e .")
    sys.path.insert(0, "/content/ACE-Step-1.5")
    import torch
    from acestep.handler import AceStepHandler
    from acestep.llm_inference import LLMHandler
    from acestep.inference import GenerationParams, GenerationConfig, generate_music

    dit = AceStepHandler()
    dit.initialize_service(project_root="/content/ACE-Step-1.5", config_path="acestep-v15-turbo", device="cuda")
    dit.add_lora(str(lora_dir))
    dit.set_use_lora(True)
    dit.set_lora_scale(0.45)

    llm = LLMHandler()
    llm.initialize(checkpoint_dir="/content/ACE-Step-1.5/checkpoints", lm_model_path="acestep-5Hz-lm-1.7B", backend="pt", device="cuda")

    params = GenerationParams(
        task_type="text2music",
        thinking=True,
        caption=meta.get("audio_caption", "Modern studio Indian devotional bhajan, soulful vocals, bamboo bansuri, acoustic tabla, dholak, harmonium, manjira"),
        lyrics=meta["lyrics"],
        bpm=max(68, min(78, int(meta.get("bpm", 74)))),
        vocal_language="hi",
        duration=dur,
        inference_steps=28,
        guidance_scale=1.2,
    )
    res = generate_music(dit, llm, params=params, config=GenerationConfig(batch_size=1, audio_format="wav"), save_dir="/content/bhajan_out")
    shutil.copy2(res.audios[0]["path"], str(wav_out))
    del dit, llm
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

whisper_out = WORK / "whisper_raw.json"
if not whisper_out.exists():
    from faster_whisper import WhisperModel
    wm = WhisperModel("small", device="cpu", compute_type="int8")
    segs, _ = wm.transcribe(str(wav_out), word_timestamps=True, language="hi")
    out = []
    for s in segs:
        out.append({
            "start": round(float(s.start), 2),
            "end": round(float(s.end), 2),
            "text": s.text.strip(),
            "words": [{"start": round(float(w.start), 2), "end": round(float(w.end), 2), "word": w.word.strip()} for w in (s.words or [])],
        })
    whisper_out.write_text(json.dumps({"segments": out}, ensure_ascii=False, indent=2), encoding="utf-8")
    del wm
    gc.collect()

print("COLAB_STAGE_DONE")
"""


def _colab_cmd(args_list: list[str], *, check: bool = True, input_text: str | None = None) -> subprocess.CompletedProcess[str]:
    base = ["colab", "--auth=adc", *args_list]
    res = subprocess.run(base, input=input_text, capture_output=True, text=True)
    if check and res.returncode != 0:
        raise RuntimeError(f"colab command failed ({' '.join(args_list)}): {(res.stdout or '') + (res.stderr or '')}")
    return res


def generate_audio_via_colab(
    work_dir: Path,
    *,
    force_deity: str = "",
    duration_s: int = 152,
    max_attempts: int = 4,
) -> tuple[Path, Path]:
    """Generate missing `song.wav` + `whisper_raw.json` via remote Google Colab T4 session."""
    work_dir.mkdir(parents=True, exist_ok=True)
    wav_path = work_dir / "song.wav"
    whisper_path = work_dir / "whisper_raw.json"
    if wav_path.exists() and wav_path.stat().st_size >= 200_000 and whisper_path.exists():
        print(f"[colab-remote] Reusing existing {wav_path.name} and {whisper_path.name} checkpoint.")
        return wav_path, whisper_path

    from bhajan_modern_pipeline import generate_groq_modern_song_pack
    generate_groq_modern_song_pack(work_dir, force_deity=force_deity)
    song_json = work_dir / "song.json"

    for attempt in range(1, max_attempts + 1):
        sess_name = f"bhajan-{uuid.uuid4().hex[:8]}"
        try:
            print(f"[colab-remote] Attempt {attempt}/{max_attempts}: allocating Colab T4 GPU session '{sess_name}'...", flush=True)
            _colab_cmd(["new", "-s", sess_name, "--gpu", "T4"])
            _colab_cmd(["exec", "-s", sess_name, "--env", "mkdir=1"], input_text="import os; os.makedirs('/content/bhajan_remote', exist_ok=True)")
            _colab_cmd(["upload", "-s", sess_name, str(song_json), "/content/bhajan_remote/song.json"])
            worker_script = work_dir / "_colab_worker.py"
            worker_script.write_text(_REMOTE_WORKER, encoding="utf-8")
            _colab_cmd(["upload", "-s", sess_name, str(worker_script), "/content/bhajan_remote/worker.py"])
            worker_script.unlink(missing_ok=True)

            run_code = f"import os, runpy; os.environ['SONG_DURATION']='{duration_s}'; runpy.run_path('/content/bhajan_remote/worker.py')"
            exec_res = _colab_cmd(["exec", "-s", sess_name], input_text=run_code)
            print(exec_res.stdout[-500:], flush=True)

            _colab_cmd(["download", "-s", sess_name, "/content/bhajan_remote/song.wav", str(wav_path)])
            _colab_cmd(["download", "-s", sess_name, "/content/bhajan_remote/whisper_raw.json", str(whisper_path)])
            if wav_path.exists() and wav_path.stat().st_size >= 200_000 and whisper_path.exists():
                print(f"[colab-remote] Audio + Whisper generated cleanly -> {wav_path.name} ({wav_path.stat().st_size // 1024} KB)")
                return wav_path, whisper_path
            raise RuntimeError("Colab download missing valid song.wav / whisper_raw.json")
        except Exception as exc:
            wait_s = min(240, 45 * (2 ** (attempt - 1)))
            print(f"[colab-remote] Warning on attempt {attempt}: {exc}", flush=True)
            if attempt < max_attempts:
                print(f"[colab-remote] Waiting {wait_s}s before retrying Colab session...", flush=True)
                time.sleep(wait_s)
        finally:
            try:
                _colab_cmd(["stop", "-s", sess_name], check=False)
            except Exception:
                pass

    raise RuntimeError(f"Colab remote generation failed after {max_attempts} attempts.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Modern Bhajan song.wav + whisper_raw.json on remote Colab T4.")
    parser.add_argument("--work-dir", required=True)
    parser.add_argument("--deity", default="")
    parser.add_argument("--duration", type=int, default=152)
    args = parser.parse_args()
    generate_audio_via_colab(Path(args.work_dir), force_deity=args.deity, duration_s=args.duration)


if __name__ == "__main__":
    main()
