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


_REMOTE_GEN_SCRIPT = r"""
import gc, glob, json, os, shutil, sys
from pathlib import Path

WORK = Path("/content/bhajan_remote")
meta = json.loads((WORK / "song.json").read_text(encoding="utf-8"))
dur = int(os.environ.get("SONG_DURATION", meta.get("target_duration_s", 150)))
wav_out = WORK / "song.wav"

if not wav_out.exists() or wav_out.stat().st_size < 200_000:
    sys.path.insert(0, "/content/ACE-Step-1.5")
    import torch
    from acestep.handler import AceStepHandler
    from acestep.llm_inference import LLMHandler
    from acestep.inference import GenerationParams, GenerationConfig, generate_music

    lora_dir = Path("/content/ACE-Step-1.5/ragalora")
    print("[colab-gen] Initializing ACE-Step 1.5 Turbo DiT (with CPU offload for 15GB T4)...", flush=True)
    dit = AceStepHandler()
    init_msg, ok = dit.initialize_service(
        project_root="/content/ACE-Step-1.5",
        config_path="acestep-v15-turbo",
        device="cuda",
        offload_to_cpu=True,
    )
    print(f"[colab-gen] DiT init ok={ok}: {init_msg}", flush=True)
    if not ok:
        raise RuntimeError(f"DiT initialization failed: {init_msg}")

    print("[colab-gen] Loading RagaLoRA adapter...", flush=True)
    print("[colab-gen] add_lora:", dit.add_lora(str(lora_dir)), flush=True)
    print("[colab-gen] set_use_lora:", dit.set_use_lora(True), flush=True)
    print("[colab-gen] set_lora_scale:", dit.set_lora_scale(0.45), flush=True)

    print("[colab-gen] Initializing 5Hz LM (pt backend, offload_to_cpu=True)...", flush=True)
    llm = LLMHandler()
    lm_ok = False
    for lm_name in ("acestep-5Hz-lm-1.7B", "acestep-5Hz-lm-0.6B"):
        lm_msg, lm_ok = llm.initialize(
            checkpoint_dir="/content/ACE-Step-1.5/checkpoints",
            lm_model_path=lm_name,
            backend="pt",
            device="cuda",
            offload_to_cpu=True,
        )
        print(f"[colab-gen] LM ({lm_name}) ok={lm_ok}: {lm_msg}", flush=True)
        if lm_ok:
            break

    params = GenerationParams(
        task_type="text2music",
        thinking=bool(lm_ok),
        caption=meta.get("audio_caption", "Modern studio Indian devotional bhajan, soulful vocals, bamboo bansuri, acoustic tabla, dholak, harmonium, manjira"),
        lyrics=meta["lyrics"],
        bpm=max(68, min(78, int(meta.get("bpm", 74)))),
        vocal_language="hi",
        duration=dur,
        inference_steps=8,
        guidance_scale=1.0,
    )
    out_dir = Path("/content/bhajan_out")
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"[colab-gen] Generating {dur}s song with thinking={lm_ok}...", flush=True)
    res = generate_music(
        dit,
        llm,
        params=params,
        config=GenerationConfig(batch_size=1, audio_format="wav", use_random_seed=True),
        save_dir=str(out_dir),
    )
    src_audio = None
    if getattr(res, "audios", None):
        first = res.audios[0]
        if isinstance(first, dict):
            src_audio = first.get("path") or first.get("file") or first.get("audio_path")
        elif isinstance(first, str):
            src_audio = first
    if not src_audio or not Path(src_audio).exists():
        wavs = sorted(glob.glob(str(out_dir / "**" / "*.wav"), recursive=True), key=lambda p: Path(p).stat().st_mtime)
        if wavs:
            src_audio = wavs[-1]
    if not src_audio or not Path(src_audio).exists():
        raise RuntimeError(f"ACE-Step did not produce a wav file (success={getattr(res, 'success', None)}, error={getattr(res, 'error', None)}, status={getattr(res, 'status_message', None)})")
    shutil.copy2(src_audio, str(wav_out))
    print(f"[colab-gen] Saved {wav_out} ({wav_out.stat().st_size // 1024} KB)", flush=True)
    del dit, llm
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
"""

_REMOTE_WORKER = r"""
import gc, json, os, subprocess, sys
from pathlib import Path

WORK = Path("/content/bhajan_remote")
WORK.mkdir(parents=True, exist_ok=True)

def _sh(cmd, cwd=None):
    print(f"[colab-worker] $ {cmd}", flush=True)
    proc = subprocess.Popen(
        cmd,
        shell=True,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    assert proc.stdout is not None
    for line in proc.stdout:
        print(line.rstrip(), flush=True)
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"Command failed (exit {rc}): {cmd}")

if not Path("/content/ACE-Step-1.5").exists():
    _sh("git clone --depth 1 https://github.com/ACE-Music/ACE-Step-1.5.git /content/ACE-Step-1.5")

_sh("pip install -q uv hf_xet huggingface_hub faster-whisper")

from huggingface_hub import snapshot_download
lora_dir = Path("/content/ACE-Step-1.5/ragalora")
if not lora_dir.exists() or not any(lora_dir.iterdir()):
    print("[colab-worker] Downloading RagaLoRA adapter...", flush=True)
    snapshot_download("veeceey/RagaLoRA-indian-music-ace-step", local_dir=str(lora_dir))

wav_out = WORK / "song.wav"
if not wav_out.exists() or wav_out.stat().st_size < 200_000:
    _sh("uv sync --no-dev", cwd="/content/ACE-Step-1.5")
    _sh("uv run --no-sync python -u /content/bhajan_remote/generate.py", cwd="/content/ACE-Step-1.5")

whisper_out = WORK / "whisper_raw.json"
if not whisper_out.exists():
    print("[colab-worker] Running Faster-Whisper word sync on generated song.wav...", flush=True)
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

print("COLAB_STAGE_DONE", flush=True)
"""


def _colab_cmd(
    args_list: list[str],
    *,
    check: bool = True,
    input_text: str | None = None,
    stream: bool = False,
) -> subprocess.CompletedProcess[str]:
    base = ["colab", "--auth=adc", *args_list]
    if stream:
        proc = subprocess.Popen(
            base,
            stdin=subprocess.PIPE if input_text is not None else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        if input_text is not None and proc.stdin is not None:
            proc.stdin.write(input_text)
            proc.stdin.close()
        lines: list[str] = []
        assert proc.stdout is not None
        for line in proc.stdout:
            clean = line.rstrip("\r\n")
            lines.append(clean)
            if clean:
                print(clean, flush=True)
        rc = proc.wait()
        out_txt = "\n".join(lines[-80:])
        if check and rc != 0:
            raise RuntimeError(f"colab command failed ({' '.join(args_list)}): {out_txt}")
        return subprocess.CompletedProcess(base, rc, stdout="\n".join(lines), stderr="")

    res = subprocess.run(base, input=input_text, capture_output=True, text=True)
    if check and res.returncode != 0:
        raise RuntimeError(f"colab command failed ({' '.join(args_list)}): {(res.stdout or '') + (res.stderr or '')}")
    return res


def _cleanup_all_remote_sessions() -> int:
    """Terminate all active/orphaned Colab runtimes on the authenticated account."""
    stopped = 0
    try:
        from colab_cli.auth import AuthProvider
        from colab_cli.common import state

        state.auth_provider = AuthProvider.ADC
        assignments = state.client.list_assignments() or []
        for a in assignments:
            ep = getattr(a, "endpoint", "") or ""
            acc = getattr(getattr(a, "accelerator", None), "value", "unknown")
            if not ep:
                continue
            print(f"[colab-remote] Stopping stale remote Colab runtime: {ep} ({acc})", flush=True)
            try:
                state.client.unassign(ep)
                stopped += 1
            except Exception as exc:
                print(f"[colab-remote] unassign warning for {ep}: {exc}", flush=True)
        try:
            for name in list(state.store.list().keys()):
                state.prune_session(name)
        except Exception:
            pass
    except Exception as exc:
        print(f"[colab-remote] Internal cleanup fallback via CLI ({exc})", flush=True)
        _colab_cmd(["stop", "--all"], check=False)
        res = _colab_cmd(["sessions"], check=False)
        for line in (res.stdout or "").splitlines():
            for tok in line.replace("|", " ").split():
                if tok.startswith("m-") or "colab" in tok or tok.startswith("ep-"):
                    _colab_cmd(["stop", "-s", tok], check=False)
                    stopped += 1
    if stopped:
        time.sleep(4)
    return stopped


def generate_audio_via_colab(
    work_dir: Path,
    *,
    force_deity: str = "",
    duration_s: int = 152,
    max_attempts: int = 5,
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

    # Always reclaim orphaned sessions left by crashed/cancelled previous runs first
    _cleanup_all_remote_sessions()

    for attempt in range(1, max_attempts + 1):
        sess_name = f"bhajan-{uuid.uuid4().hex[:8]}"
        try:
            print(f"[colab-remote] Attempt {attempt}/{max_attempts}: allocating Colab T4 GPU session '{sess_name}'...", flush=True)
            _colab_cmd(["new", "-s", sess_name, "--gpu", "T4"])
            _colab_cmd(["exec", "-s", sess_name, "--timeout", "120"], input_text="import os; os.makedirs('/content/bhajan_remote', exist_ok=True)")
            _colab_cmd(["upload", "-s", sess_name, str(song_json), "/content/bhajan_remote/song.json"])
            gen_script = work_dir / "_colab_gen.py"
            gen_script.write_text(_REMOTE_GEN_SCRIPT, encoding="utf-8")
            _colab_cmd(["upload", "-s", sess_name, str(gen_script), "/content/bhajan_remote/generate.py"])
            gen_script.unlink(missing_ok=True)
            worker_script = work_dir / "_colab_worker.py"
            worker_script.write_text(_REMOTE_WORKER, encoding="utf-8")
            _colab_cmd(["upload", "-s", sess_name, str(worker_script), "/content/bhajan_remote/worker.py"])
            worker_script.unlink(missing_ok=True)

            run_code = f"import os, runpy; os.environ['SONG_DURATION']='{duration_s}'; runpy.run_path('/content/bhajan_remote/worker.py')"
            _colab_cmd(["exec", "-s", sess_name, "--timeout", "0"], input_text=run_code, stream=True)

            _colab_cmd(["download", "-s", sess_name, "/content/bhajan_remote/song.wav", str(wav_path)])
            _colab_cmd(["download", "-s", sess_name, "/content/bhajan_remote/whisper_raw.json", str(whisper_path)])
            if wav_path.exists() and wav_path.stat().st_size >= 200_000 and whisper_path.exists():
                print(f"[colab-remote] Audio + Whisper generated cleanly -> {wav_path.name} ({wav_path.stat().st_size // 1024} KB)")
                return wav_path, whisper_path
            raise RuntimeError("Colab download missing valid song.wav / whisper_raw.json")
        except Exception as exc:
            err_l = str(exc).lower()
            wait_s = min(240, 30 * (2 ** (attempt - 1)))
            print(f"[colab-remote] Warning on attempt {attempt}: {exc}", flush=True)
            if "too many" in err_l or "precondition" in err_l or "session" in err_l:
                print("[colab-remote] Too many/stale sessions detected; force-cleaning all active Colab assignments...", flush=True)
                if _cleanup_all_remote_sessions() > 0:
                    wait_s = 6
            if attempt < max_attempts:
                print(f"[colab-remote] Waiting {wait_s}s before retrying Colab session...", flush=True)
                time.sleep(wait_s)
        finally:
            try:
                _colab_cmd(["stop", "-s", sess_name], check=False)
                _cleanup_all_remote_sessions()
            except Exception:
                pass

    raise RuntimeError(f"Colab remote generation failed after {max_attempts} attempts.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Modern Bhajan song.wav + whisper_raw.json on remote Colab T4.")
    parser.add_argument("--work-dir", default="automation/assets/modern_bhajan")
    parser.add_argument("--deity", default="")
    parser.add_argument("--duration", type=int, default=152)
    parser.add_argument("--cleanup-only", action="store_true", help="Stop all active Colab sessions and exit.")
    args = parser.parse_args()
    if args.cleanup_only:
        n = _cleanup_all_remote_sessions()
        print(f"[colab-remote] Cleanup complete (stopped {n} session(s)).", flush=True)
        return
    generate_audio_via_colab(Path(args.work_dir), force_deity=args.deity, duration_s=args.duration)


if __name__ == "__main__":
    main()
