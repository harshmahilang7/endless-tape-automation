"""Headless Cloud Colab CLI Orchestrator for Ubuntu / GitHub Actions.

Runs inside Ubuntu CI (`--auth=adc` via decrypted `/tmp/colab_token.json`) to:
  1. Generate/resume Groq `song.json` (`--auto-groq`).
  2. Clean up any orphaned remote Colab sessions so allocation never hits limit.
  3. Allocate ONE free Colab T4 GPU runtime via `colab_cli` Python API.
  4. Launch `worker.py` detached (`start_new_session=True`) so it survives any
     Jupyter WebSocket hiccup, streaming logs over WebSocket with automatic
     HTTPS `ContentsClient` polling fallback if WebSocket drops.
  5. Download `song.wav` and `whisper_raw.json`, always unassigning the VM on exit.
"""

from __future__ import annotations

import argparse
import base64
import gc
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
import wave
from pathlib import Path

os.environ.setdefault("REQUEST_TIMEOUT", "45")
os.environ.setdefault("COLAB_CLI_REQUEST_TIMEOUT", "120")

SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))


_REMOTE_GEN_SCRIPT = r"""
import os
os.environ["MPLBACKEND"] = "Agg"
import gc, glob, json, shutil, sys, time
from pathlib import Path

WORK = Path("/content/bhajan_remote")
meta = json.loads((WORK / "song.json").read_text(encoding="utf-8"))
dur = int(os.environ.get("SONG_DURATION", meta.get("target_duration_s", 150)))
wav_out = WORK / "song.wav"

if not wav_out.exists() or wav_out.stat().st_size < 200_000:
    t0 = time.monotonic()
    sys.path.insert(0, "/content/ACE-Step-1.5")
    import torch
    from acestep.handler import AceStepHandler
    from acestep.llm_inference import LLMHandler
    from acestep.inference import GenerationParams, GenerationConfig, generate_music
    from acestep.model_downloader import ensure_lm_model

    ckpt_dir = "/content/ACE-Step-1.5/checkpoints"
    lora_dir = Path("/content/ACE-Step-1.5/ragalora")
    print("[colab-gen] Initializing ACE-Step 1.5 Turbo DiT (T4 CPU offload enabled)...", flush=True)
    dit = AceStepHandler()
    init_msg, ok = dit.initialize_service(
        project_root="/content/ACE-Step-1.5",
        config_path="acestep-v15-turbo",
        device="cuda",
        offload_to_cpu=True,
        offload_dit_to_cpu=False,
    )
    print(f"[colab-gen] DiT init ok={ok} ({time.monotonic() - t0:.1f}s): {init_msg}", flush=True)
    if not ok:
        raise RuntimeError(f"DiT initialization failed: {init_msg}")

    print("[colab-gen] Loading RagaLoRA adapter...", flush=True)
    print("[colab-gen] add_lora:", dit.add_lora(str(lora_dir)), flush=True)
    print("[colab-gen] set_use_lora:", dit.set_use_lora(True), flush=True)
    print("[colab-gen] set_lora_scale:", dit.set_lora_scale(0.45), flush=True)

    def _set_handler_dtype(handler, target_dtype, target_dev="cuda"):
        handler.dtype = target_dtype
        if getattr(handler, "model", None) is not None:
            handler._recursive_to_device(handler.model, target_dev, target_dtype)
            for b in handler.model.buffers():
                if b is not None and b.is_floating_point():
                    b.data = b.data.to(device=target_dev, dtype=target_dtype)
        if getattr(handler, "silence_latent", None) is not None:
            sl_dev = "cuda" if target_dev == "cuda" else "cpu"
            handler.silence_latent = handler.silence_latent.to(device=sl_dev, dtype=target_dtype)
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

    llm = LLMHandler()
    lm_ok = False
    # Prefer 0.6B first so free Colab 12.7 GB host RAM + 15 GB T4 VRAM never OOMs.
    for lm_name in ("acestep-5Hz-lm-0.6B", "acestep-5Hz-lm-1.7B"):
        try:
            print(f"[colab-gen] Ensuring 5Hz LM weights: {lm_name}...", flush=True)
            dl_ok, dl_msg = ensure_lm_model(model_name=lm_name, checkpoints_dir=ckpt_dir)
            print(f"[colab-gen] ensure_lm_model({lm_name}) ok={dl_ok}: {dl_msg}", flush=True)
            if not dl_ok:
                continue
            lm_msg, lm_ok = llm.initialize(
                checkpoint_dir=ckpt_dir,
                lm_model_path=lm_name,
                backend="pt",
                device="cuda",
                offload_to_cpu=True,
            )
            print(f"[colab-gen] LM ({lm_name}) init ok={lm_ok}: {lm_msg}", flush=True)
            if lm_ok:
                break
        except Exception as lm_exc:
            print(f"[colab-gen] LM ({lm_name}) warning: {lm_exc}", flush=True)

    out_dir = Path("/content/bhajan_out")
    out_dir.mkdir(parents=True, exist_ok=True)
    caption_txt = meta.get(
        "audio_caption",
        "Classic soulful Indian devotional bhajan, serene vocal alap, bamboo bansuri, warm acoustic tabla, soft dholak, harmonium, tanpura",
    )
    if "no rock drums" not in caption_txt.lower():
        caption_txt = (
            caption_txt.rstrip(" .")
            + ", classic expressive Indian devotional playback singing, calm opening alap, mellow acoustic tabla and soft dholak, bansuri flute, strictly no rap, no rock drums, no pop-rock beat, no EDM"
        )
    bpm_val = max(66, min(82, int(meta.get("bpm", 75))))

    strategies = [
        ("float32 + RagaLoRA + LM", torch.float32, True, bool(lm_ok), False),
        ("bfloat16 + RagaLoRA + LM", torch.bfloat16, True, bool(lm_ok), False),
        ("float32 base + CPU-offload", torch.float32, False, bool(lm_ok), True),
        ("bfloat16 base + no-LM", torch.bfloat16, False, False, True),
    ]
    res = None
    last_gen_err = ""
    for label, target_dtype, keep_lora, use_think, offload_dit in strategies:
        try:
            dit.offload_dit_to_cpu = offload_dit
            if not keep_lora and getattr(dit, "lora_loaded", False):
                print(f"[colab-gen] Unloading LoRA for fallback strategy: {label}", flush=True)
                dit.unload_lora()
            _set_handler_dtype(dit, target_dtype, "cpu" if offload_dit else "cuda")
            if offload_dit:
                os.environ["ACESTEP_VAE_ON_CPU"] = "1"
            params = GenerationParams(
                task_type="text2music",
                thinking=use_think,
                caption=caption_txt,
                lyrics=meta["lyrics"],
                bpm=bpm_val,
                vocal_language="hi",
                duration=dur,
                inference_steps=8,
                guidance_scale=1.0,
            )
            print(f"[colab-gen] Generating {dur}s song [{label}]...", flush=True)
            res = generate_music(
                dit,
                llm,
                params=params,
                config=GenerationConfig(batch_size=1, audio_format="wav", use_random_seed=True),
                save_dir=str(out_dir),
            )
            if getattr(res, "success", False) and getattr(res, "audios", None):
                break
            last_gen_err = f"success={getattr(res, 'success', None)}, error={getattr(res, 'error', None)}"
            print(f"[colab-gen] Strategy [{label}] did not produce audio: {last_gen_err}", flush=True)
        except Exception as strat_exc:
            last_gen_err = str(strat_exc)
            print(f"[colab-gen] Strategy [{label}] exception: {last_gen_err}", flush=True)
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

    src_audio = None
    if res is not None and getattr(res, "audios", None):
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
        raise RuntimeError(f"ACE-Step did not produce wav across all T4 precision strategies ({last_gen_err})")
    shutil.copy2(src_audio, str(wav_out))
    print(f"[colab-gen] Saved {wav_out} ({wav_out.stat().st_size // 1024} KB) in {time.monotonic() - t0:.1f}s", flush=True)
    del dit, llm
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
"""


_REMOTE_WORKER = r"""
import gc, glob, json, os, shutil, subprocess, sys, traceback, wave
from pathlib import Path

WORK = Path("/content/bhajan_remote")
WORK.mkdir(parents=True, exist_ok=True)
DONE_FILE = WORK / "DONE"
ERR_FILE = WORK / "ERROR.txt"
DONE_FILE.unlink(missing_ok=True)
ERR_FILE.unlink(missing_ok=True)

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
        s = line.rstrip()
        if s:
            print(s, flush=True)
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"Command failed (exit {rc}): {cmd}")

def _load_audio_16k_f32(wav_path: Path):
    import numpy as np

    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin:
        proc = subprocess.run(
            [
                ffmpeg_bin,
                "-v", "error",
                "-nostdin",
                "-i", str(wav_path),
                "-ar", "16000",
                "-ac", "1",
                "-f", "f32le",
                "pipe:1",
            ],
            capture_output=True,
        )
        if proc.returncode == 0 and len(proc.stdout) >= 4:
            arr = np.frombuffer(proc.stdout, dtype=np.float32).copy()
            return np.clip(arr, -1.0, 1.0)
        err_msg = proc.stderr.decode("utf-8", "ignore")[:200]
        print(f"[colab-worker] ffmpeg decode fallback ({err_msg})", flush=True)

    with wave.open(str(wav_path), "rb") as wf:
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        sr = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    if sw == 2:
        arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif sw == 4:
        arr = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
    else:
        raise RuntimeError(f"Unsupported WAV sample width: {sw}")
    if ch > 1:
        arr = arr.reshape(-1, ch).mean(axis=1)
    if sr != 16000 and len(arr) > 1:
        x_old = np.linspace(0.0, 1.0, len(arr), dtype=np.float64)
        n_new = max(1, int(round(len(arr) * (16000.0 / sr))))
        x_new = np.linspace(0.0, 1.0, n_new, dtype=np.float64)
        arr = np.interp(x_new, x_old, arr).astype(np.float32)
    return np.clip(arr.astype(np.float32, copy=False), -1.0, 1.0)

def _discover_cuda_lib_dirs() -> list[str]:
    patterns = [
        "/usr/local/lib/python*/dist-packages/nvidia/*/lib",
        "/usr/lib/python*/dist-packages/nvidia/*/lib",
        "/content/ACE-Step-1.5/.venv/lib/python*/site-packages/nvidia/*/lib",
        "/usr/local/cuda*/targets/x86_64-linux/lib",
        "/usr/local/cuda*/lib64",
    ]
    dirs: list[str] = []
    for pat in patterns:
        for match in sorted(glob.glob(pat)):
            p = Path(match)
            if p.is_dir() and match not in dirs:
                dirs.append(match)
    return dirs

def _ensure_cublas12_env() -> dict[str, str]:
    dirs = _discover_cuda_lib_dirs()
    has_cublas12 = any((Path(d) / "libcublas.so.12").exists() for d in dirs)
    has_cudnn9 = any(list(Path(d).glob("libcudnn*.so.9*")) for d in dirs)
    if not (has_cublas12 and has_cudnn9):
        print("[colab-worker] Installing nvidia-cublas-cu12 / nvidia-cudnn-cu12 runtime libs...", flush=True)
        try:
            _sh("pip install -q nvidia-cublas-cu12 nvidia-cudnn-cu12")
            dirs = _discover_cuda_lib_dirs()
        except Exception as pip_exc:
            print(f"[colab-worker] CUDA wheel lookup warning ({pip_exc})", flush=True)
    env = os.environ.copy()
    existing = [x for x in env.get("LD_LIBRARY_PATH", "").split(":") if x]
    merged: list[str] = []
    for d in dirs + existing:
        if d and d not in merged:
            merged.append(d)
    if merged:
        env["LD_LIBRARY_PATH"] = ":".join(merged)
    print(f"[colab-worker] CUDA lib dirs discovered={len(dirs)} (libcublas.so.12={any((Path(d) / 'libcublas.so.12').exists() for d in dirs)})", flush=True)
    return env

_WHISPER_SYNC_HELPER = '''import ctypes, gc, json, os, sys, numpy as np
from pathlib import Path

dev = sys.argv[1] if len(sys.argv) > 1 else "cpu"
ctype = "float16" if dev == "cuda" else "int8"

if dev == "cuda":
    rtld_global = getattr(ctypes, "RTLD_GLOBAL", 0)
    lib_dirs = [Path(p) for p in os.environ.get("LD_LIBRARY_PATH", "").split(":") if p]
    for soname in ("libcublasLt.so.12", "libcublas.so.12", "libcudnn_ops.so.9", "libcudnn.so.9"):
        for d in lib_dirs:
            cand = d / soname
            if cand.exists():
                try:
                    ctypes.CDLL(str(cand), mode=rtld_global)
                    break
                except Exception:
                    pass

from faster_whisper import WhisperModel

work = Path("/content/bhajan_remote")
audio_np = np.load(str(work / "audio_16k.npy"))
wm = WhisperModel("small", device=dev, compute_type=ctype)
segs, _ = wm.transcribe(audio_np, word_timestamps=True, language="hi")
out = [
    {
        "start": round(float(s.start), 2),
        "end": round(float(s.end), 2),
        "text": s.text.strip(),
        "words": [
            {"start": round(float(w.start), 2), "end": round(float(w.end), 2), "word": w.word.strip()}
            for w in (s.words or [])
        ],
    }
    for s in segs
]
(work / "whisper_raw.json").write_text(json.dumps({"segments": out}, ensure_ascii=False, indent=2), encoding="utf-8")
del wm
gc.collect()
'''

try:
    if not Path("/content/ACE-Step-1.5").exists():
        _sh("git clone --depth 1 https://github.com/ACE-Music/ACE-Step-1.5.git /content/ACE-Step-1.5")

    _sh("pip install -q uv hf_xet huggingface_hub numpy faster-whisper")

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
        import numpy as np
        print("[colab-worker] Decoding song.wav to 16kHz float32 PCM (avoids PyAV metadata_errors bug)...", flush=True)
        audio_np = _load_audio_16k_f32(wav_out)
        npy_path = WORK / "audio_16k.npy"
        np.save(str(npy_path), audio_np)
        sync_script = WORK / "whisper_sync.py"
        sync_script.write_text(_WHISPER_SYNC_HELPER, encoding="utf-8")
        w_env = _ensure_cublas12_env()
        for dev in ("cuda", "cpu"):
            print(f"[colab-worker] Running Faster-Whisper word sync on {dev.upper()} ({len(audio_np) / 16000:.1f}s)...", flush=True)
            w_proc = subprocess.run([sys.executable, "-u", str(sync_script), dev], env=w_env, capture_output=True, text=True)
            if w_proc.stdout.strip():
                print(w_proc.stdout.strip()[-1000:], flush=True)
            if w_proc.returncode == 0 and whisper_out.exists():
                break
            err_tail = (w_proc.stderr or w_proc.stdout or f"exit {w_proc.returncode}").strip()[-400:]
            print(f"[colab-worker] Whisper ({dev}) warning ({err_tail})", flush=True)
        npy_path.unlink(missing_ok=True)
        sync_script.unlink(missing_ok=True)
        if not whisper_out.exists():
            raise RuntimeError("Faster-Whisper failed on both CUDA and CPU backends")
        gc.collect()
        print(f"[colab-worker] Whisper word sync complete -> {whisper_out} ({whisper_out.stat().st_size // 1024} KB)", flush=True)

    DONE_FILE.write_text("COLAB_STAGE_DONE\n", encoding="utf-8")
    print("COLAB_STAGE_DONE", flush=True)
except Exception as exc:
    tb = traceback.format_exc()
    print(tb, flush=True)
    ERR_FILE.write_text(tb, encoding="utf-8")
    sys.exit(1)
"""


def _init_colab_state():
    from colab_cli.auth import AuthProvider
    from colab_cli.common import state

    state.auth_provider = AuthProvider.ADC
    return state


def _cleanup_all_remote_sessions() -> int:
    """Terminate all active/orphaned Colab runtimes on the authenticated account."""
    stopped = 0
    try:
        state = _init_colab_state()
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
        print(f"[colab-remote] Cleanup CLI fallback ({exc})", flush=True)
        subprocess.run(["colab", "--auth=adc", "stop", "--all"], capture_output=True, text=True)
    if stopped:
        time.sleep(4)
    return stopped


def _safe_stop_runtime(runtime) -> None:
    if runtime is None:
        return
    try:
        runtime.stop(shutdown_kernel=False)
    except Exception:
        pass


def _refresh_proxy_session(state, endpoint: str, fallback_session):
    from colab_cli.state import SessionState

    try:
        for a in state.client.list_assignments() or []:
            if getattr(a, "endpoint", "") == endpoint and getattr(a, "runtime_proxy_info", None):
                info = a.runtime_proxy_info
                return SessionState(
                    name=fallback_session.name if fallback_session is not None else "salvage",
                    token=info.token,
                    url=info.url,
                    endpoint=endpoint,
                    token_expires_at=info.expires_at(),
                    variant=fallback_session.variant if fallback_session is not None else "GPU",
                    accelerator=fallback_session.accelerator if fallback_session is not None else "T4",
                    machine_shape=fallback_session.machine_shape if fallback_session is not None else "STANDARD",
                )
    except Exception:
        pass
    return fallback_session


def _download_remote_file(contents, remote_rel: str, local_path: Path) -> bool:
    for candidate in (f"content/bhajan_remote/{remote_rel}", f"bhajan_remote/{remote_rel}"):
        try:
            contents.download(candidate, str(local_path))
            return True
        except Exception:
            continue
    return False


def _poll_until_done_via_https(
    state,
    endpoint: str,
    sess_state,
    work_dir: Path,
    printed_len: int,
    deadline_ts: float,
) -> tuple[bool, int]:
    """Poll remote detached worker.log / DONE / ERROR.txt over pure HTTPS ContentsClient."""
    from colab_cli.contents import ContentsClient

    log_tmp = work_dir / "_remote_worker.log"
    done_tmp = work_dir / "_remote_DONE"
    err_tmp = work_dir / "_remote_ERROR.txt"
    for p in (log_tmp, done_tmp, err_tmp):
        p.unlink(missing_ok=True)

    cur_sess = sess_state
    last_refresh = time.monotonic()

    try:
        while time.monotonic() < deadline_ts:
            if time.monotonic() - last_refresh > 240:
                cur_sess = _refresh_proxy_session(state, endpoint, cur_sess)
                last_refresh = time.monotonic()

            contents = ContentsClient(cur_sess)
            if _download_remote_file(contents, "worker.log", log_tmp) and log_tmp.exists():
                txt = log_tmp.read_text(encoding="utf-8", errors="ignore")
                if len(txt) > printed_len:
                    delta = txt[printed_len:]
                    for ln in delta.splitlines():
                        if ln.strip():
                            print(ln, flush=True)
                    printed_len = len(txt)

            if _download_remote_file(contents, "ERROR.txt", err_tmp) and err_tmp.exists():
                err_txt = err_tmp.read_text(encoding="utf-8", errors="ignore")
                raise RuntimeError(f"Remote Colab worker failed:\n{err_txt[-2000:]}")

            if _download_remote_file(contents, "DONE", done_tmp) and done_tmp.exists():
                return True, printed_len

            print("[colab-remote] Worker running on Colab T4 (HTTPS monitor alive)...", flush=True)
            time.sleep(10)
    finally:
        for p in (log_tmp, done_tmp, err_tmp):
            p.unlink(missing_ok=True)

    raise TimeoutError("Timed out waiting for remote Colab worker DONE marker.")


def _connect_runtime_with_retry(url: str, token: str):
    from colab_cli.runtime import ColabRuntime

    last_exc: Exception | None = None
    for ws_try in range(1, 4):
        rt = ColabRuntime(url, token)
        try:
            kc = rt.kernel_client
            ws_client = kc._manager.client
            if ws_client.connection_ready.wait(timeout=25):
                return rt
            raise RuntimeError("WebSocket connection_ready timed out after 25s")
        except Exception as exc:
            last_exc = exc
            _safe_stop_runtime(rt)
            time.sleep(3 * ws_try)
    raise RuntimeError(f"Unable to connect Colab WebSocket after 3 tries: {last_exc}")


def _build_bootstrap_code(song_json: Path, duration_s: int) -> str:
    song_b64 = base64.b64encode(song_json.read_bytes()).decode("ascii")
    gen_b64 = base64.b64encode(_REMOTE_GEN_SCRIPT.encode("utf-8")).decode("ascii")
    worker_b64 = base64.b64encode(_REMOTE_WORKER.encode("utf-8")).decode("ascii")
    return f"""
import base64, os, subprocess, sys, time
from pathlib import Path

work = Path("/content/bhajan_remote")
work.mkdir(parents=True, exist_ok=True)
(work / "song.json").write_bytes(base64.b64decode({song_b64!r}))
(work / "generate.py").write_bytes(base64.b64decode({gen_b64!r}))
(work / "worker.py").write_bytes(base64.b64decode({worker_b64!r}))
(work / "DONE").unlink(missing_ok=True)
(work / "ERROR.txt").unlink(missing_ok=True)
log_path = work / "worker.log"
log_path.write_text("", encoding="utf-8")

env = os.environ.copy()
env["SONG_DURATION"] = {str(duration_s)!r}
env["PYTHONUNBUFFERED"] = "1"
env["MPLBACKEND"] = "Agg"
log_fh = open(log_path, "a", encoding="utf-8", buffering=1)
proc = subprocess.Popen(
    [sys.executable, "-u", str(work / "worker.py")],
    stdout=log_fh,
    stderr=subprocess.STDOUT,
    env=env,
    start_new_session=True,
)
print(f"[colab-bootstrap] Launched detached worker PID={{proc.pid}}", flush=True)

offset = 0
last_beat = time.monotonic()
while True:
    data = log_path.read_text(encoding="utf-8", errors="ignore")
    if len(data) > offset:
        chunk = data[offset:]
        offset = len(data)
        for line in chunk.splitlines():
            if line.strip():
                print(line, flush=True)
        last_beat = time.monotonic()
    elif time.monotonic() - last_beat >= 20:
        print(f"[colab-heartbeat] worker PID={{proc.pid}} active...", flush=True)
        last_beat = time.monotonic()

    if (work / "ERROR.txt").exists():
        raise RuntimeError((work / "ERROR.txt").read_text(encoding="utf-8", errors="ignore")[-2000:])
    if (work / "DONE").exists():
        break
    rc = proc.poll()
    if rc is not None and rc != 0 and not (work / "DONE").exists():
        err_tail = (work / "ERROR.txt").read_text(encoding="utf-8", errors="ignore") if (work / "ERROR.txt").exists() else log_path.read_text(encoding="utf-8", errors="ignore")[-1500:]
        raise RuntimeError(f"Worker exited with code {{rc}}:\\n{{err_tail}}")
    time.sleep(2)
"""


def _decode_wav_16k_f32_local(wav_path: Path):
    import numpy as np

    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin:
        proc = subprocess.run(
            [ffmpeg_bin, "-v", "error", "-nostdin", "-i", str(wav_path), "-ar", "16000", "-ac", "1", "-f", "f32le", "pipe:1"],
            capture_output=True,
        )
        if proc.returncode == 0 and len(proc.stdout) >= 4:
            return np.clip(np.frombuffer(proc.stdout, dtype=np.float32).copy(), -1.0, 1.0)
    with wave.open(str(wav_path), "rb") as wf:
        ch, sw, sr = wf.getnchannels(), wf.getsampwidth(), wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    if sw == 2:
        arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif sw == 4:
        arr = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
    else:
        raise RuntimeError(f"Unsupported local WAV sample width: {sw}")
    if ch > 1:
        arr = arr.reshape(-1, ch).mean(axis=1)
    if sr != 16000 and len(arr) > 1:
        x_old = np.linspace(0.0, 1.0, len(arr), dtype=np.float64)
        n_new = max(1, int(round(len(arr) * (16000.0 / sr))))
        arr = np.interp(np.linspace(0.0, 1.0, n_new, dtype=np.float64), x_old, arr).astype(np.float32)
    return np.clip(arr.astype(np.float32, copy=False), -1.0, 1.0)


def _run_local_whisper_cpu(wav_path: Path, whisper_path: Path) -> None:
    from faster_whisper import WhisperModel

    print(f"[colab-remote] Running local Ubuntu CPU Faster-Whisper salvage on {wav_path.name}...", flush=True)
    audio_np = _decode_wav_16k_f32_local(wav_path)
    wm = WhisperModel("small", device="cpu", compute_type="int8")
    segs, _ = wm.transcribe(audio_np, word_timestamps=True, language="hi")
    out = [
        {
            "start": round(float(s.start), 2),
            "end": round(float(s.end), 2),
            "text": s.text.strip(),
            "words": [
                {"start": round(float(w.start), 2), "end": round(float(w.end), 2), "word": w.word.strip()}
                for w in (s.words or [])
            ],
        }
        for s in segs
    ]
    whisper_path.write_text(json.dumps({"segments": out}, ensure_ascii=False, indent=2), encoding="utf-8")
    del wm
    gc.collect()


def generate_audio_via_colab(
    work_dir: Path,
    *,
    force_deity: str = "",
    duration_s: int = 152,
    max_attempts: int = 4,
) -> tuple[Path, Path]:
    """Generate missing `song.wav` + `whisper_raw.json` via remote Google Colab T4 session."""
    from colab_cli.commands.session import Accelerator, Shape, Variant, assign_runtime
    from colab_cli.contents import ContentsClient
    from colab_cli.state import SessionState

    work_dir.mkdir(parents=True, exist_ok=True)
    wav_path = work_dir / "song.wav"
    whisper_path = work_dir / "whisper_raw.json"
    if wav_path.exists() and wav_path.stat().st_size >= 200_000 and whisper_path.exists():
        print(f"[colab-remote] Reusing existing {wav_path.name} and {whisper_path.name} checkpoint.")
        return wav_path, whisper_path

    from bhajan_modern_pipeline import generate_groq_modern_song_pack

    generate_groq_modern_song_pack(work_dir, force_deity=force_deity)
    song_json = work_dir / "song.json"
    bootstrap_code = _build_bootstrap_code(song_json, duration_s)

    state = _init_colab_state()
    _cleanup_all_remote_sessions()

    for attempt in range(1, max_attempts + 1):
        sess_name = f"bhajan-{uuid.uuid4().hex[:8]}"
        endpoint = ""
        runtime = None
        try:
            print(f"[colab-remote] Attempt {attempt}/{max_attempts}: allocating Colab T4 GPU session '{sess_name}'...", flush=True)
            res = assign_runtime(
                state.client,
                variant=Variant.GPU,
                accelerator=Accelerator.T4,
                shape=Shape.STANDARD,
            )
            proxy_info = getattr(res, "runtime_proxy_info", None)
            token = proxy_info.token if proxy_info else getattr(res, "runtime_proxy_token", "")
            url = proxy_info.url if proxy_info else ""
            endpoint = res.endpoint
            sess_state = SessionState(
                name=sess_name,
                token=token,
                url=url,
                endpoint=endpoint,
                token_expires_at=proxy_info.expires_at() if proxy_info else None,
                variant=Variant.GPU.value,
                accelerator=Accelerator.T4.value,
                machine_shape=Shape.STANDARD.name,
            )
            state.store.add(sess_state)

            print(f"[colab-remote] Assigned T4 endpoint {endpoint}. Connecting kernel WebSocket once...", flush=True)
            runtime = _connect_runtime_with_retry(url, token)

            launched = False
            printed_len = 0
            ws_error: Exception | None = None

            def _hook(out):
                nonlocal launched, printed_len
                otype = out.get("output_type")
                if otype == "stream":
                    txt = out.get("text", "")
                    for ln in txt.splitlines():
                        if ln.strip():
                            print(ln, flush=True)
                        if "[colab-bootstrap] Launched detached worker PID=" in ln:
                            launched = True
                    printed_len += len(txt)
                elif otype == "error":
                    tb = "\n".join(out.get("traceback") or [])
                    print(f"[colab-remote] Remote kernel error: {out.get('ename')}: {out.get('evalue')}\n{tb}", flush=True)

            deadline_ts = time.monotonic() + 1440  # 24 minutes max per attempt

            class _RemoteWorkerError(RuntimeError):
                pass

            try:
                outputs = runtime.execute_code(bootstrap_code, output_hook=_hook, timeout=None)
                if any(o.get("output_type") == "error" for o in outputs):
                    errs = [o for o in outputs if o.get("output_type") == "error"]
                    raise _RemoteWorkerError(f"Remote execution error: {errs[0].get('evalue')}")
            except _RemoteWorkerError:
                raise
            except Exception as exc:
                ws_error = exc
                print(f"[colab-remote] WebSocket interrupted ({exc}); launched={launched}", flush=True)

            if ws_error is not None:
                if not launched:
                    raise ws_error
                _safe_stop_runtime(runtime)
                runtime = None
                print("[colab-remote] Switching cleanly to HTTPS ContentsClient monitor (remote worker still running)...", flush=True)
                _poll_until_done_via_https(state, endpoint, sess_state, work_dir, printed_len, deadline_ts)

            sess_state = _refresh_proxy_session(state, endpoint, sess_state)
            contents = ContentsClient(sess_state)
            if not _download_remote_file(contents, "song.wav", wav_path):
                raise RuntimeError("Failed to download song.wav from Colab")
            if not _download_remote_file(contents, "whisper_raw.json", whisper_path) or not whisper_path.exists():
                if wav_path.exists() and wav_path.stat().st_size >= 200_000:
                    _run_local_whisper_cpu(wav_path, whisper_path)
                else:
                    raise RuntimeError("Failed to download whisper_raw.json from Colab")

            if wav_path.exists() and wav_path.stat().st_size >= 200_000 and whisper_path.exists():
                (work_dir / ".colab_synced").write_text(song_json.name, encoding="utf-8")
                print(f"[colab-remote] Audio + Whisper generated cleanly -> {wav_path.name} ({wav_path.stat().st_size // 1024} KB)", flush=True)
                return wav_path, whisper_path
            raise RuntimeError("Colab download missing valid song.wav / whisper_raw.json")
        except Exception as exc:
            # Never waste an expensive generated song.wav if a late remote post-step (like Whisper) errored.
            if endpoint and (not wav_path.exists() or wav_path.stat().st_size < 200_000):
                try:
                    salvage_sess = _refresh_proxy_session(state, endpoint, locals().get("sess_state"))
                    if salvage_sess is not None:
                        salvage_contents = ContentsClient(salvage_sess)
                        if _download_remote_file(salvage_contents, "song.wav", wav_path) and wav_path.exists() and wav_path.stat().st_size >= 200_000:
                            print(f"[colab-remote] Salvaged generated {wav_path.name} ({wav_path.stat().st_size // 1024} KB) before runtime cleanup!", flush=True)
                            _download_remote_file(salvage_contents, "whisper_raw.json", whisper_path)
                            if not whisper_path.exists():
                                _run_local_whisper_cpu(wav_path, whisper_path)
                            if whisper_path.exists():
                                return wav_path, whisper_path
                except Exception as salv_exc:
                    print(f"[colab-remote] Salvage check skipped ({salv_exc})", flush=True)

            err_l = str(exc).lower()
            wait_s = min(180, 25 * (2 ** (attempt - 1)))
            print(f"[colab-remote] Warning on attempt {attempt}: {exc}", flush=True)
            _safe_stop_runtime(runtime)
            runtime = None
            stopped_n = _cleanup_all_remote_sessions()
            if stopped_n > 0 and ("too many" in err_l or "precondition" in err_l):
                wait_s = 6
            if attempt < max_attempts:
                print(f"[colab-remote] Waiting {wait_s}s before retrying Colab session...", flush=True)
                time.sleep(wait_s)
        finally:
            _safe_stop_runtime(runtime)
            if endpoint:
                try:
                    state.client.unassign(endpoint)
                except Exception:
                    pass
            _cleanup_all_remote_sessions()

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
