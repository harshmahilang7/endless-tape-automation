"""Media Generator: gflow nano2 images (0 credits) + edge-tts voice + -18 LUFS audio + Thumbnail."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import random
import shutil
import shlex
import subprocess
import sys
import time
import wave
from pathlib import Path

import edge_tts
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFont

from watermark import clean_image_watermark, clean_video_watermark
from hd_image_gen import generate_hd_image


_FLOW_WAF_BLOCKED = False
_FLOW_LAST_CALL_TS = 0.0
_SHARED_PROJECT_IDS: dict[str, str] = {}
_WAF_TOKENS = ("WafRejectionError", "PUBLIC_ERROR_UNUSUAL_ACTIVITY", "account-safety")


def _gflow_has_display() -> bool:
    return sys.platform != "linux" or bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def _gflow_env() -> dict[str, str]:
    env = os.environ.copy()
    env.setdefault("GFLOW_CLI_WIRE_READS", "1")
    env.setdefault("GFLOW_CLI_JITTER_RANGE", "10-30")
    if _gflow_has_display():
        env["GFLOW_CLI_BROWSER_VISIBILITY"] = "headed"
    return env


def _gflow_vis_args() -> list[str]:
    return ["--browser-visibility", "headed"] if _gflow_has_display() else []


def _mark_gflow_waf_hit() -> None:
    global _FLOW_WAF_BLOCKED
    _FLOW_WAF_BLOCKED = True
    marker = Path("/tmp/gflow_waf_hit")
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text("waf_403\n", encoding="utf-8")
    except Exception:
        pass


def _pace_flow_call() -> None:
    global _FLOW_LAST_CALL_TS
    if _FLOW_LAST_CALL_TS > 0:
        elapsed = time.monotonic() - _FLOW_LAST_CALL_TS
        gap = random.uniform(12.0, 18.0)
        if elapsed < gap:
            time.sleep(gap - elapsed)


def _shared_flow_project(gflow_bin: str, profile: str, env: dict[str, str]) -> str:
    key = profile or "default"
    if key in _SHARED_PROJECT_IDS:
        return _SHARED_PROJECT_IDS[key]
    pid = ""
    try:
        cmd = [gflow_bin, "project", "list", "--limit", "5", "--json"]
        if profile:
            cmd.extend(["--profile", profile])
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=20, env=env)
        if res.returncode == 0 and res.stdout:
            data = json.loads(res.stdout)
            for pr in data.get("projects") or []:
                cand = str(pr.get("project_id") or "").strip()
                if cand:
                    pid = cand
                    break
    except Exception:
        pass
    _SHARED_PROJECT_IDS[key] = pid
    return pid


def _run(cmd: list[str], check: bool = True, capture: bool = False) -> subprocess.CompletedProcess:
    print(f"[media] $ {' '.join(shlex.quote(c) for c in cmd)}")
    return subprocess.run(cmd, check=check, capture_output=capture, text=capture, env=_gflow_env())


def _gflow_bin() -> str:
    found = shutil.which("gflow")
    if found:
        return found
    sibling = Path(sys.executable).with_name("gflow.exe" if os.name == "nt" else "gflow")
    if sibling.exists():
        return str(sibling)
    return "gflow"


def generate_gflow_image(
    prompt: str,
    out_path: Path,
    aspect: str = "16:9",
    strict: bool = True,
    profile: str = "",
) -> Path:
    """Generate a high-definition 16:9 or 9:16 scene image (API-first 2K Z-Image-Turbo / Cloudflare FLUX.2 / Qwen; gflow only if explicit/strict)."""
    global _FLOW_LAST_CALL_TS
    out_path.parent.mkdir(parents=True, exist_ok=True)
    use_gflow = os.environ.get("ENDLESS_USE_GFLOW") == "1"

    if not use_gflow and not strict:
        if generate_hd_image(prompt, out_path, aspect=aspect, prefer_2k=True):
            return out_path

    if _FLOW_WAF_BLOCKED:
        if strict:
            raise RuntimeError("gflow WAF cooldown active; stopping further requests.")
        print(f"[media] Skipping Flow on {out_path.name} (WAF cooldown active); using placeholder.")
    else:
        _pace_flow_call()
        gflow_bin = _gflow_bin()
        env = _gflow_env()
        pid = _shared_flow_project(gflow_bin, profile, env)
        cmd = [
            gflow_bin,
            "image",
            "t2i",
            "--model",
            "nano2",
            "--aspect",
            aspect,
            *_gflow_vis_args(),
            "--out-file",
            str(out_path),
            "--json",
        ]
        if profile:
            cmd.extend(["--profile", profile])
        if pid:
            cmd.extend(["--project", pid])
        cmd.append(prompt)
        try:
            res = _run(cmd, check=False, capture=True)
            _FLOW_LAST_CALL_TS = time.monotonic()
            combined = (res.stdout or "") + "\n" + (res.stderr or "")
            if res.returncode == 10 or any(tok in combined for tok in _WAF_TOKENS):
                _mark_gflow_waf_hit()
                msg = f"gflow WAF refusal (exit {res.returncode}); pausing Flow calls."
                if strict:
                    raise RuntimeError(msg)
                print(f"[media] {msg}")
            elif res.returncode == 0 and out_path.exists():
                clean_image_watermark(out_path, out_path)
                return out_path
            else:
                tail = combined.strip()[-240:]
                if strict:
                    raise RuntimeError(f"gflow image generation failed (exit {res.returncode}): {tail}")
                print(f"[media] Warning: gflow failed (exit {res.returncode}), generating placeholder frame.")
        except Exception as exc:
            if strict:
                raise RuntimeError(f"gflow image generation failed: {exc}") from exc
            print(f"[media] Warning: gflow failed ({exc}), generating placeholder frame.")

    if not strict and generate_hd_image(prompt, out_path, aspect=aspect, prefer_2k=True):
        return out_path

    # Fallback placeholder only when all image providers fail and --strict-gflow is False
    w, h = (1080, 1920) if aspect == "9:16" else (1920, 1080)
    img = Image.new("RGB", (w, h), (22, 16, 36))
    draw = ImageDraw.Draw(img)
    draw.rectangle([40, 40, w - 40, h - 40], outline=(212, 175, 55), width=4)
    img.save(out_path)
    return out_path


def generate_gflow_video_clip(
    image_path: Path,
    prompt: str,
    out_path: Path,
    aspect: str = "16:9",
    model: str = "veo-lite",
    profile: str = "",
) -> Path | None:
    """Animate a scene image into a moving AI video clip via `gflow video i2v` + watermark clean."""
    global _FLOW_LAST_CALL_TS
    if _FLOW_WAF_BLOCKED:
        print(f"[media] Video i2v skipped ({image_path.name}): WAF cooldown active")
        return None
    _pace_flow_call()
    gflow_bin = _gflow_bin()
    env = _gflow_env()
    pid = _shared_flow_project(gflow_bin, profile, env)
    raw_vid = out_path.with_name(f"{out_path.stem}_raw.mp4")
    cmd = [
        gflow_bin,
        "video",
        "i2v",
        "--model",
        model,
        "--aspect",
        aspect,
        "--initial-frame",
        str(image_path),
        *_gflow_vis_args(),
        "--out-file",
        str(raw_vid),
        "--json",
    ]
    if profile:
        cmd.extend(["--profile", profile])
    if pid:
        cmd.extend(["--project", pid])
    cmd.append(prompt)
    try:
        res = _run(cmd, check=False, capture=True)
        _FLOW_LAST_CALL_TS = time.monotonic()
        combined = (res.stdout or "") + "\n" + (res.stderr or "")
        if res.returncode == 10 or any(tok in combined for tok in _WAF_TOKENS):
            _mark_gflow_waf_hit()
            print(f"[media] Video i2v hit WAF on {image_path.name}; pausing Flow calls.")
            return None
        if res.returncode == 0 and raw_vid.exists():
            clean_video_watermark(raw_vid, out_path)
            return out_path
        print(f"[media] Video i2v skipped/failed ({image_path.name}, exit {res.returncode})")
    except Exception as exc:
        print(f"[media] Video i2v skipped/failed ({image_path.name}): {exc}")
    return None


async def _tts_with_srt(
    text: str,
    voice: str,
    mp3_path: Path,
    srt_path: Path,
    rate: str = "-8%",
    pitch: str = "-6Hz",
) -> None:
    mp3_path.parent.mkdir(parents=True, exist_ok=True)
    last_err: Exception | None = None
    for attempt in range(3):
        try:
            communicate = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
            submaker = edge_tts.SubMaker()
            with open(mp3_path, "wb") as f:
                async for chunk in communicate.stream():
                    if chunk["type"] == "audio":
                        f.write(chunk["data"])
                    elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                        if hasattr(submaker, "feed"):
                            submaker.feed(chunk)
                        else:
                            submaker.create_sub((chunk["offset"], chunk["duration"]), chunk["text"])
            srt_text = submaker.get_srt() if hasattr(submaker, "get_srt") else submaker.generate_subs()
            srt_path.write_text(srt_text, encoding="utf-8")
            return
        except Exception as exc:
            last_err = exc
            await asyncio.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"edge-tts failed after 3 attempts: {last_err}")


_XTTS_MODEL = None
_PARLER_STATE = None


def _write_proportional_srt(text: str, audio_path: Path, srt_path: Path) -> None:
    import re
    dur_out = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(audio_path),
        ],
        text=True,
    ).strip()
    total_dur = max(1.0, float(dur_out))
    words = text.strip().split()
    chunks_txt = [" ".join(words[i : i + 4]) for i in range(0, len(words), 4)] or [text.strip()]
    total_chars = max(1, sum(len(c) for c in chunks_txt))

    def _fmt(sec: float) -> str:
        ms = int((sec % 1) * 1000)
        tot = int(sec)
        h, r = divmod(tot, 3600)
        m, s = divmod(r, 60)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    lines: list[str] = []
    cur = 0.0
    for idx, chunk in enumerate(chunks_txt, 1):
        span = total_dur * (len(chunk) / total_chars)
        lines.append(f"{idx}\n{_fmt(cur)} --> {_fmt(cur + span)}\n{chunk}\n")
        cur += span
    srt_path.write_text("\n".join(lines), encoding="utf-8")


def _synthesize_parler(text: str, out_wav: Path, srt_path: Path) -> None:
    """$0 Unlimited realistic Hindi narration via AI4Bharat indic-parler-tts (runs on GitHub Actions CPU or GPU)."""
    global _PARLER_STATE
    import re
    import soundfile as sf
    import torch
    from parler_tts import ParlerTTSForConditionalGeneration
    from transformers import AutoTokenizer

    if _PARLER_STATE is None:
        device = "cpu"
        if torch.cuda.is_available():
            try:
                _ = torch.zeros(1, device="cuda") + 1
                device = "cuda:0"
            except Exception:
                device = "cpu"
        model_id = "ai4bharat/indic-parler-tts"
        hf_token = os.getenv("HF_TOKEN") or None
        print(f"[media] Loading {model_id} on {device}...")
        model = ParlerTTSForConditionalGeneration.from_pretrained(model_id, token=hf_token).to(device)
        tok = AutoTokenizer.from_pretrained(model_id, token=hf_token)
        desc_tok = AutoTokenizer.from_pretrained(model.config.text_encoder._name_or_path, token=hf_token)
        _PARLER_STATE = (model, tok, desc_tok, device)

    model, tok, desc_tok, device = _PARLER_STATE
    description = (
        "Divya speaks in a warm, calm, expressive, gentle Indian female mythological storyteller voice "
        "with clear studio microphone quality and no background noise."
    )
    desc_ids = desc_tok(description, return_tensors="pt").to(device)

    sents = [s.strip() for s in re.split(r"(?<=[।.!?])\s+", text.strip()) if s.strip()] or [text.strip()]
    chunks: list[np.ndarray] = []
    pause = np.zeros(int(model.config.sampling_rate * 0.35), dtype=np.float32)

    for sent in sents:
        prompt_ids = tok(sent, return_tensors="pt").to(device)
        with torch.no_grad():
            gen = model.generate(
                input_ids=desc_ids.input_ids,
                attention_mask=desc_ids.attention_mask,
                prompt_input_ids=prompt_ids.input_ids,
                prompt_attention_mask=prompt_ids.attention_mask,
            )
        chunks.append(gen.cpu().numpy().squeeze().astype(np.float32))
        chunks.append(pause)

    audio = np.concatenate(chunks) if chunks else np.zeros(16000, dtype=np.float32)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out_wav), audio, model.config.sampling_rate)
    _write_proportional_srt(text, out_wav, srt_path)


def _resolve_emotion_ref(emotion: str, default_ref: Path | None) -> Path | None:
    slug = (emotion or "dark_documentary").strip().lower().replace(" ", "_")
    candidate = Path("assets/voice_refs") / f"{slug}.wav"
    if candidate.exists():
        return candidate
    if default_ref and default_ref.exists():
        return default_ref
    fallback = Path("assets/voice_refs/dark_documentary.wav")
    return fallback if fallback.exists() else None


def _synthesize_xtts(text: str, ref_wav: Path, out_wav: Path, srt_path: Path, language: str = "hi") -> None:
    """$0 Unlimited realistic Hindi voice cloning via Coqui XTTS-v2 (Colab T4 / GPU or CPU)."""
    global _XTTS_MODEL
    import torch
    from TTS.api import TTS

    os.environ.setdefault("COQUI_TOS_AGREED", "1")
    if _XTTS_MODEL is None:
        device = "cpu"
        if torch.cuda.is_available():
            try:
                _ = torch.zeros(1, device="cuda") + 1
                device = "cuda"
            except Exception:
                device = "cpu"
        print(f"[media] Loading XTTS-v2 on {device}...")
        _XTTS_MODEL = TTS("tts_models/multilingual/multi-dataset/xtts_v2").to(device)

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    _XTTS_MODEL.tts_to_file(
        text=text,
        speaker_wav=str(ref_wav),
        language=language,
        file_path=str(out_wav),
        split_sentences=True,
        temperature=0.72,
        repetition_penalty=5.0,
        speed=1.12,
    )
    _write_proportional_srt(text, out_wav, srt_path)


def _synthesize_elevenlabs(text: str, out_mp3: Path, srt_path: Path) -> None:
    """High-fidelity narration via ElevenLabs API (eleven_multilingual_v2)."""
    import requests

    api_key = os.environ["ELEVENLABS_API_KEY"]
    voice_id = os.getenv("ELEVENLABS_VOICE_ID", "EXAVITQu4vr4xnSDxMaL")
    resp = requests.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
        headers={"xi-api-key": api_key, "Content-Type": "application/json"},
        json={
            "text": text,
            "model_id": "eleven_multilingual_v2",
            "voice_settings": {"stability": 0.45, "similarity_boost": 0.8},
        },
        timeout=90,
    )
    resp.raise_for_status()
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    out_mp3.write_bytes(resp.content)
    _write_proportional_srt(text, out_mp3, srt_path)


def _synthesize_sarvam(text: str, out_wav: Path, srt_path: Path, language: str = "hi-IN") -> None:
    """Indian Hindi storytelling narration via Sarvam AI Bulbul TTS."""
    import base64
    import requests

    api_key = os.environ["SARVAM_API_KEY"]
    speaker = os.getenv("SARVAM_SPEAKER", "anushka")
    resp = requests.post(
        "https://api.sarvam.ai/text-to-speech",
        headers={"api-subscription-key": api_key, "Content-Type": "application/json"},
        json={
            "inputs": [text[:1500]],
            "target_language_code": language,
            "speaker": speaker,
            "model": "bulbul:v2",
        },
        timeout=90,
    )
    resp.raise_for_status()
    audios = resp.json().get("audios", [])
    if not audios:
        raise RuntimeError("Sarvam TTS returned empty audio.")
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    out_wav.write_bytes(base64.b64decode(audios[0]))
    _write_proportional_srt(text, out_wav, srt_path)


def synthesize_tts(
    text: str,
    voice: str,
    audio_path: Path,
    srt_path: Path,
    tts_engine: str = "auto",
    ref_wav: Path | None = None,
    language: str = "hi",
    emotion: str = "dark_documentary",
) -> Path:
    if tts_engine == "elevenlabs" or (tts_engine == "auto" and os.getenv("ELEVENLABS_API_KEY")):
        _synthesize_elevenlabs(text, audio_path, srt_path)
        return audio_path

    if tts_engine == "sarvam" or (tts_engine == "auto" and os.getenv("SARVAM_API_KEY")):
        wav_path = audio_path.with_suffix(".wav")
        _synthesize_sarvam(text, wav_path, srt_path, language="hi-IN" if language.startswith("hi") else "en-IN")
        return wav_path

    if tts_engine == "parler":
        wav_path = audio_path.with_suffix(".wav")
        _synthesize_parler(text, wav_path, srt_path)
        return wav_path

    resolved_ref = _resolve_emotion_ref(emotion, ref_wav)
    use_xtts = tts_engine == "xtts" or (tts_engine == "auto" and resolved_ref is not None)
    if use_xtts:
        if not (resolved_ref and resolved_ref.exists()):
            raise FileNotFoundError(f"XTTS requested but reference audio not found: {resolved_ref}")
        try:
            wav_path = audio_path.with_suffix(".wav")
            _synthesize_xtts(text, resolved_ref, wav_path, srt_path, language=language)
            return wav_path
        except Exception as exc:
            if tts_engine == "xtts":
                raise
            print(f"[media] XTTS unavailable ({exc}), falling back.")

    if tts_engine == "auto" and os.getenv("HF_TOKEN"):
        wav_path = audio_path.with_suffix(".wav")
        _synthesize_parler(text, wav_path, srt_path)
        return wav_path

    asyncio.run(_tts_with_srt(text, voice, audio_path, srt_path))
    return audio_path


def synthesize_ambient_pad(
    out_wav: Path,
    duration_sec: int = 60,
    mood: str = "devotional_flute",
    nature_prompt: str = "",
) -> Path:
    """Generate a very soft, warm, non-intrusive ambient bed (no harsh sine hum)."""
    sr = 44100
    n = sr * duration_sec
    rng = np.random.default_rng(7)

    # Soft warm brown/pink noise bed (gentle temple breeze / room warmth)
    white = rng.normal(0, 0.04, n)
    warm = np.zeros(n)
    acc = 0.0
    for i in range(n):
        acc = 0.985 * acc + 0.015 * white[i]
        warm[i] = acc

    # Very subtle low-passed warm chord shimmer (no piercing mid-tone hum)
    t = np.linspace(0, duration_sec, n, endpoint=False)
    shimmer = 0.012 * np.sin(2 * math.pi * 108.0 * t) * (0.5 + 0.5 * np.sin(2 * math.pi * (1.0 / 20.0) * t))

    left = warm + shimmer
    right = np.roll(warm, 882) - shimmer

    stereo = np.vstack([left, right]).T
    peak = np.max(np.abs(stereo)) or 1.0
    stereo = (stereo / peak * 0.14 * 32767).astype(np.int16)

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(stereo.tobytes())
    return out_wav


def synthesize_chime_sfx(out_wav: Path, duration_sec: float = 2.2) -> Path:
    """Generate a soft cinematic whoosh + resonant temple bell chime SFX."""
    sr = 44100
    n = int(sr * duration_sec)
    t = np.linspace(0, duration_sec, n, endpoint=False)
    # Soft filtered air whoosh on attack (first 0.45s) + harmonic temple bell partials
    rng = np.random.default_rng(19)
    whoosh_env = np.exp(-((t - 0.22) ** 2) / 0.018)
    whoosh = rng.normal(0, 0.12, n) * whoosh_env
    bell = (
        0.55 * np.sin(2 * math.pi * 528.0 * t) * np.exp(-2.4 * t)
        + 0.25 * np.sin(2 * math.pi * 1056.0 * t) * np.exp(-3.6 * t)
        + 0.12 * np.sin(2 * math.pi * 1584.0 * t) * np.exp(-4.8 * t)
    ) + whoosh
    stereo = np.vstack([bell, bell]).T
    stereo = (np.clip(stereo, -1.0, 1.0) * 0.26 * 32767).astype(np.int16)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(stereo.tobytes())
    return out_wav


def mix_chapter_audio(
    voice_mp3: Path,
    pad_wav: Path | None,
    out_wav: Path,
    sfx_wav: Path | None = None,
) -> Path:
    """Mix TTS narration with optional real BGM (+ optional transition chime) and master to -18 LUFS."""
    inputs = ["-i", str(voice_mp3)]
    has_bgm = bool(pad_wav and pad_wav.exists())
    has_sfx = bool(sfx_wav and sfx_wav.exists())

    if has_bgm:
        inputs.extend(["-stream_loop", "-1", "-i", str(pad_wav)])
    if has_sfx:
        inputs.extend(["-i", str(sfx_wav)])

    if has_bgm and has_sfx:
        fc = (
            "[0:a]aformat=sample_rates=44100:channel_layouts=stereo,equalizer=f=130:t=q:w=1.2:g=3.5,equalizer=f=4500:t=q:w=1.5:g=-2.0,acompressor=threshold=-20dB:ratio=2.5:attack=10:release=120,loudnorm=I=-16:TP=-1.5:LRA=11,adelay=450|450,apad=pad_dur=1.0[v];"
            "[1:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=0.045[bg];"
            "[2:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=0.15[sfx];"
            "[v][bg][sfx]amix=inputs=3:duration=first:normalize=0:dropout_transition=2,"
            "loudnorm=I=-18:TP=-1.5:LRA=11[out]"
        )
    elif has_bgm:
        fc = (
            "[0:a]aformat=sample_rates=44100:channel_layouts=stereo,equalizer=f=130:t=q:w=1.2:g=3.5,equalizer=f=4500:t=q:w=1.5:g=-2.0,acompressor=threshold=-20dB:ratio=2.5:attack=10:release=120,loudnorm=I=-16:TP=-1.5:LRA=11,apad=pad_dur=1.0[v];"
            "[1:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=0.045[bg];"
            "[v][bg]amix=inputs=2:duration=first:normalize=0:dropout_transition=2,"
            "loudnorm=I=-18:TP=-1.5:LRA=11[out]"
        )
    elif has_sfx:
        fc = (
            "[0:a]aformat=sample_rates=44100:channel_layouts=stereo,equalizer=f=130:t=q:w=1.2:g=3.5,equalizer=f=4500:t=q:w=1.5:g=-2.0,acompressor=threshold=-20dB:ratio=2.5:attack=10:release=120,loudnorm=I=-16:TP=-1.5:LRA=11,adelay=450|450,apad=pad_dur=1.0[v];"
            "[1:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=0.15[sfx];"
            "[v][sfx]amix=inputs=2:duration=first:normalize=0:dropout_transition=2,"
            "loudnorm=I=-18:TP=-1.5:LRA=11[out]"
        )
    else:
        fc = (
            "[0:a]aformat=sample_rates=44100:channel_layouts=stereo,equalizer=f=130:t=q:w=1.2:g=3.5,equalizer=f=4500:t=q:w=1.5:g=-2.0,acompressor=threshold=-20dB:ratio=2.5:attack=10:release=120,apad=pad_dur=1.0,"
            "loudnorm=I=-18:TP=-1.5:LRA=11[out]"
        )

    _run(["ffmpeg", "-y", *inputs, "-filter_complex", fc, "-map", "[out]", str(out_wav)])
    return out_wav


def _pick_contrast_logo(bg_image: Path, light_logo: Path | None, dark_logo: Path | None) -> Path | None:
    if not (light_logo and light_logo.exists()):
        return dark_logo if (dark_logo and dark_logo.exists()) else None
    if not (dark_logo and dark_logo.exists()):
        return light_logo
    im = Image.open(bg_image).convert("L")
    w, h = im.size
    crop = im.crop((int(w * 0.75), 0, w, int(h * 0.25)))
    mean_luma = float(np.asarray(crop).mean())
    return dark_logo if mean_luma > 145 else light_logo


def build_thumbnail(
    bg_image: Path,
    title_text: str,
    subtitle_text: str,
    out_path: Path,
    logo_path: Path | None = None,
    dark_logo_path: Path | None = None,
) -> Path:
    """Create 1280x720 YouTube thumbnail with serif title and auto light/dark top-right logo."""
    logo_path = _pick_contrast_logo(bg_image, logo_path, dark_logo_path)
    img = Image.open(bg_image).convert("RGBA").resize((1280, 720), Image.Resampling.LANCZOS)
    img = ImageEnhance.Contrast(img).enhance(1.12)

    # Dark left/bottom gradient for crisp text readability
    overlay = Image.new("RGBA", (1280, 720), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    for x in range(720):
        alpha = int(195 * (1 - x / 720))
        odraw.line([(x, 0), (x, 720)], fill=(10, 8, 18, alpha))
    img = Image.alpha_composite(img, overlay)

    draw = ImageDraw.Draw(img)
    font_candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
        "C:/Windows/Fonts/georgiab.ttf",
        "C:/Windows/Fonts/timesbd.ttf",
    ]
    font_lg = None
    font_sm = None
    for fp in font_candidates:
        if Path(fp).exists():
            font_lg = ImageFont.truetype(fp, 74)
            font_sm = ImageFont.truetype(fp, 38)
            break
    if font_lg is None:
        font_lg = ImageFont.load_default()
        font_sm = ImageFont.load_default()

    # Wrap title text
    words = title_text.upper().split()
    lines: list[str] = []
    cur = ""
    for w in words:
        test = f"{cur} {w}".strip()
        if len(test) <= 14:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)

    y = 190
    for line in lines[:3]:
        draw.text((64, y + 4), line, font=font_lg, fill=(0, 0, 0, 220))
        draw.text((60, y), line, font=font_lg, fill=(255, 220, 120, 255))
        y += 88

    if subtitle_text:
        draw.text((62, y + 20), subtitle_text, font=font_sm, fill=(245, 245, 245, 240))

    if logo_path and logo_path.exists():
        logo = Image.open(logo_path).convert("RGBA")
        logo.thumbnail((130, 130), Image.Resampling.LANCZOS)
        img.alpha_composite(logo, (1280 - logo.width - 28, 24))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, "JPEG", quality=94)
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate story media assets.")
    parser.add_argument("--plan", default="work/plan.json")
    parser.add_argument("--work-dir", default="work")
    parser.add_argument("--mode", choices=["long", "short", "both"], default="both")
    parser.add_argument("--credit-mode", choices=["zero", "hybrid", "full"], default="zero")
    parser.add_argument("--video-model", default="veo-lite")
    parser.add_argument("--tts-engine", choices=["auto", "elevenlabs", "sarvam", "parler", "xtts", "edge"], default="auto")
    parser.add_argument("--ref-voice", default="assets/narrator_ref.wav")
    parser.add_argument("--gflow-profile", default=os.getenv("GFLOW_PROFILE", ""))
    parser.add_argument("--strict-gflow", action="store_true")
    parser.add_argument("--logo", default="../assets/images/logo.png")
    parser.add_argument("--dark-logo", default="../assets/images/logo_black.png")
    args = parser.parse_args()

    work = Path(args.work_dir)
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    lang = plan.get("language", "hi")
    voice = plan.get("voice", "hi-IN-SwaraNeural" if lang.startswith("hi") else "en-US-AvaNeural")
    ref_wav = Path(args.ref_voice) if args.ref_voice else None
    gflow_profile = args.gflow_profile.strip()

    from bhajan_modern_pipeline import check_flow_credits, find_gflow_bin, VIDEO_MIN_CREDITS
    live_credits = check_flow_credits(find_gflow_bin(), gflow_profile or "endless-tape")
    allow_hybrid_video = live_credits > VIDEO_MIN_CREDITS
    print(f"[media] Flow credits={live_credits} (threshold > {VIDEO_MIN_CREDITS}) -> hybrid video={'ON' if allow_hybrid_video else 'OFF'}")

    bgm_file = Path("assets/bgm.mp3")
    if not bgm_file.exists():
        bgm_file = Path("assets/bgm.wav")
    pad_wav: Path | None = bgm_file if bgm_file.exists() else None
    sfx_wav = synthesize_chime_sfx(work / "audio" / "sfx_chime.wav")

    if args.mode in ("long", "both"):
        if plan.get("hook"):
            hook_img = work / "images" / "scene_00.png"
            first_ch_prompt = (plan.get("chapters") or [{}])[0].get("image_prompt", "35mm divine cinematic scene")
            if not hook_img.exists():
                generate_gflow_image(first_ch_prompt, hook_img, aspect="16:9", strict=args.strict_gflow, profile=gflow_profile)
            h_file = synthesize_tts(
                plan["hook"], voice, work / "audio" / "hook.mp3", work / "audio" / "hook.srt",
                tts_engine=args.tts_engine, ref_wav=ref_wav, language=lang,
                emotion=plan.get("hook_emotion", "curious"),
            )
            mix_chapter_audio(h_file, pad_wav, work / "audio" / "hook_mix.wav")

        for idx, ch in enumerate(plan.get("chapters", [])):
            shots = ch.get("shots") or [ch["image_prompt"]]
            for s_idx, s_prompt in enumerate(shots):
                img_path = work / "images" / f"scene_{idx:02d}_{s_idx}.png"
                if s_idx == 0 and (work / "images" / f"scene_{idx:02d}.png").exists():
                    img_path = work / "images" / f"scene_{idx:02d}.png"
                if not img_path.exists():
                    generate_gflow_image(s_prompt, img_path, aspect="16:9", strict=args.strict_gflow, profile=gflow_profile)
                vid_path = img_path.with_suffix(".mp4")
                should_animate = args.credit_mode == "full" or (args.credit_mode == "hybrid" and allow_hybrid_video and idx == 0 and s_idx == 0)
                if should_animate and not vid_path.exists():
                    motion_prompt = f"Gentle cinematic camera push-in, subtle natural character breathing and blinking, warm flickering light, {s_prompt}"
                    generate_gflow_video_clip(
                        img_path, motion_prompt, vid_path, aspect="16:9", model=args.video_model, profile=gflow_profile
                    )

            mp3 = work / "audio" / f"ch_{idx:02d}.mp3"
            srt = work / "audio" / f"ch_{idx:02d}.srt"
            mix = work / "audio" / f"ch_{idx:02d}_mix.wav"
            voice_file = synthesize_tts(
                ch["narration"], voice, mp3, srt,
                tts_engine=args.tts_engine, ref_wav=ref_wav, language=lang,
                emotion=ch.get("emotion", "dark_documentary"),
            )
            mix_chapter_audio(voice_file, pad_wav, mix, sfx_wav=sfx_wav)

        logo_path = Path(args.logo) if args.logo else None
        dark_logo_path = Path(args.dark_logo) if args.dark_logo else None
        build_thumbnail(
            work / "images" / "scene_00.png",
            plan.get("thumb_text", "DIVINE STORY"),
            plan.get("thumb_subtitle", ""),
            work / "thumbnail.jpg",
            logo_path=logo_path if (logo_path and logo_path.exists()) else None,
            dark_logo_path=dark_logo_path if (dark_logo_path and dark_logo_path.exists()) else None,
        )
        try:
            from ab_thumbnails import build_ab_package
            scene_imgs = sorted((work / "images").glob("scene_*_0.png")) or sorted((work / "images").glob("scene_*.png"))
            t_vars = plan.get("title_variants") or [plan.get("title", "Divine Story")]
            th_vars = plan.get("thumbnail_variants") or [
                {"headline": plan.get("thumb_text", "DIVINE STORY"), "subhead": plan.get("thumb_subtitle", "")}
            ]
            if scene_imgs:
                scene_items = [{"bg_path": str(p), "align": "left"} for p in scene_imgs]
                build_ab_package(work, scene_items, t_vars, th_vars, logo_path=logo_path if (logo_path and logo_path.exists()) else None)
        except Exception as exc:
            print(f"[media] Warning: A/B thumbnail generation skipped: {exc}")

    if args.mode in ("short", "both") and plan.get("short"):
        short = plan["short"]
        for idx, p in enumerate(short.get("image_prompts", [])[:4]):
            s_img = work / "images" / f"short_{idx:02d}.png"
            if not s_img.exists():
                generate_gflow_image(
                    p,
                    s_img,
                    aspect="9:16",
                    strict=args.strict_gflow,
                    profile=gflow_profile,
                )
            s_vid = s_img.with_suffix(".mp4")
            should_animate = args.credit_mode == "full" or (args.credit_mode == "hybrid" and allow_hybrid_video and idx == 0)
            if should_animate and not s_vid.exists():
                motion_prompt = f"Cinematic subtle character motion, gentle camera push-in, warm glowing atmosphere, {p}"
                generate_gflow_video_clip(
                    s_img, motion_prompt, s_vid, aspect="9:16", model=args.video_model, profile=gflow_profile
                )
        s_mp3 = work / "audio" / "short_voice.mp3"
        s_srt = work / "audio" / "short_voice.srt"
        s_mix = work / "audio" / "short_mix.wav"
        s_voice_file = synthesize_tts(
            short["narration"], voice, s_mp3, s_srt,
            tts_engine=args.tts_engine, ref_wav=ref_wav, language=lang,
            emotion=short.get("emotion", "curious"),
        )
        mix_chapter_audio(s_voice_file, pad_wav, s_mix)

    print("[media] All media assets generated successfully.")


if __name__ == "__main__":
    main()
