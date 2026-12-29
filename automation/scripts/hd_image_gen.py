"""Unified 2K/HD watermark-free AI image generator + YouTube description cleaner for Endless Tape.

Priority order (API-first, native 16:9 and 9:16, zero browser cookies):
  1. Tongyi-MAI/Z-Image-Turbo (HF Space: 2048x1152 / 1536x864, 1152x2048 / 864x1536)
  2. Cloudflare Workers AI FLUX.2 (flux-2-klein-9b 1920x1088 -> flux-2-klein-4b 1536x864)
  3. Qwen/Qwen-Image-2512 (HF Space: 16:9 1664x928, 9:16 928x1664)
  4. NVIDIA NIM (flux.1-dev: 1344x768, 768x1344 when NVIDIA_API_KEY is set)
  5. Fallbacks: AP123/SDXL-Lightning -> Pollinations
"""

from __future__ import annotations

import base64
import os
import random
import re
import urllib.parse
from io import BytesIO
from pathlib import Path

import requests
from PIL import Image, ImageEnhance


def clean_youtube_description(text: str) -> str:
    """Unescape literal \\n sequences and normalize clean YouTube section formatting."""
    raw = str(text or "").replace("\\r\\n", "\n").replace("\\n", "\n").replace("\r\n", "\n").strip()
    if not raw:
        return ""
    lines = [ln.rstrip() for ln in raw.splitlines()]
    cleaned = "\n".join(lines)
    # Collapse 3+ consecutive blank lines down to neat double spacing
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _extract_gradio_image(result) -> str | None:
    cur = result[0] if isinstance(result, (list, tuple)) and result else result
    if isinstance(cur, list) and cur:
        cur = cur[0]
    if isinstance(cur, dict):
        if isinstance(cur.get("image"), dict):
            cur = cur["image"]
        elif isinstance(cur.get("image"), str):
            return cur["image"]
        return cur.get("path") or cur.get("url")
    return str(cur) if cur else None


def fit_aspect_hd(img: Image.Image, aspect: str = "16:9", prefer_2k: bool = True) -> Image.Image:
    """Fit image cleanly to native 16:9 or 9:16 HD/2K without destructive square down-crops."""
    img = img.convert("RGB")
    is_portrait = aspect == "9:16"
    target_ratio = (9 / 16) if is_portrait else (16 / 9)
    w, h = img.size
    if abs((w / max(1, h)) - target_ratio) > 0.025:
        if w / max(1, h) < target_ratio:
            new_h = int(w / target_ratio)
            top = (h - new_h) // 2
            img = img.crop((0, top, w, top + new_h))
        else:
            new_w = int(h * target_ratio)
            left = (w - new_w) // 2
            img = img.crop((left, 0, left + new_w, h))

    if is_portrait:
        out_w, out_h = (1152, 2048) if (prefer_2k and max(img.size) >= 1536) else (1080, 1920)
    else:
        if prefer_2k and img.width >= 1920:
            out_w, out_h = min(2560, img.width), round(min(2560, img.width) * 9 / 16)
        else:
            out_w, out_h = (2048, 1152) if prefer_2k else (1920, 1080)

    if (img.width, img.height) != (out_w, out_h):
        img = img.resize((out_w, out_h), Image.Resampling.LANCZOS)
    return ImageEnhance.Sharpness(img).enhance(1.08)


def _try_zimage(prompt: str, out_path: Path, aspect: str, prefer_2k: bool, state: dict) -> str | None:
    if state.get("zimage_blocked"):
        return None
    from gradio_client import Client

    hf_token = (os.environ.get("HF_TOKEN") or "").strip() or None
    if aspect == "9:16":
        presets = ["1152x2048 ( 9:16 )", "864x1536 ( 9:16 )"] if prefer_2k else ["864x1536 ( 9:16 )", "1152x2048 ( 9:16 )"]
    else:
        presets = ["2048x1152 ( 16:9 )", "1536x864 ( 16:9 )"] if prefer_2k else ["1536x864 ( 16:9 )", "2048x1152 ( 16:9 )"]

    for preset in presets:
        try:
            print(f"[hd-img] Trying Z-Image-Turbo ({preset}) for {out_path.name}...", flush=True)
            client = Client("Tongyi-MAI/Z-Image-Turbo", token=hf_token) if hf_token else Client("Tongyi-MAI/Z-Image-Turbo")
            res = client.predict(
                prompt,
                preset,
                random.randint(1, 2_147_483_647),
                8,
                3.0,
                True,
                [],
                api_name="/generate",
            )
            p = _extract_gradio_image(res)
            if p and os.path.exists(str(p)):
                fit_aspect_hd(Image.open(str(p)), aspect=aspect, prefer_2k=prefer_2k).save(out_path)
                tag = f"zimage-{'2k' if '2048' in preset else 'hd'}"
                print(f"[hd-img] Saved {out_path.name} via {tag}", flush=True)
                return tag
        except Exception as exc:
            msg = str(exc)
            print(f"[hd-img] Z-Image-Turbo ({preset}) skipped ({msg[:160]})", flush=True)
            if "ZeroGPU" in msg or "quota" in msg.lower():
                state["zimage_blocked"] = True
                break
    return None


def _try_cloudflare(prompt: str, out_path: Path, aspect: str, prefer_2k: bool, state: dict) -> str | None:
    if state.get("cf_blocked"):
        return None
    account = (os.environ.get("CF_ACCOUNT_ID") or "").strip()
    token = (os.environ.get("CF_API_TOKEN") or "").strip()
    if not (account and token):
        return None

    headers = {"Authorization": f"Bearer {token}"}
    dims = (
        [("@cf/black-forest-labs/flux-2-klein-9b", 1088, 1920), ("@cf/black-forest-labs/flux-2-klein-4b", 864, 1536)]
        if aspect == "9:16"
        else [("@cf/black-forest-labs/flux-2-klein-9b", 1920, 1088), ("@cf/black-forest-labs/flux-2-klein-4b", 1536, 864)]
    )
    for model, w, h in dims:
        try:
            print(f"[hd-img] Trying Cloudflare ({model.split('/')[-1]} {w}x{h}) for {out_path.name}...", flush=True)
            resp = requests.post(
                f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{model}",
                headers=headers,
                files={"prompt": (None, prompt), "width": (None, str(w)), "height": (None, str(h))},
                timeout=150,
            )
            if resp.status_code == 429 or "daily free allocation" in resp.text.lower():
                state["cf_blocked"] = True
                print("[hd-img] Cloudflare daily quota reached.", flush=True)
                break
            resp.raise_for_status()
            b64 = (resp.json().get("result") or {}).get("image")
            if b64:
                img = Image.open(BytesIO(base64.b64decode(b64)))
                fit_aspect_hd(img, aspect=aspect, prefer_2k=prefer_2k).save(out_path)
                tag = f"cf-{model.split('/')[-1]}"
                print(f"[hd-img] Saved {out_path.name} via {tag}", flush=True)
                return tag
        except Exception as exc:
            print(f"[hd-img] Cloudflare {model.split('/')[-1]} skipped ({exc})", flush=True)
    return None


def _try_qwen(prompt: str, out_path: Path, aspect: str, prefer_2k: bool, state: dict) -> str | None:
    if state.get("qwen_blocked"):
        return None
    from gradio_client import Client

    hf_token = (os.environ.get("HF_TOKEN") or "").strip() or None
    ar = "9:16" if aspect == "9:16" else "16:9"
    try:
        print(f"[hd-img] Trying Qwen/Qwen-Image-2512 ({ar}) for {out_path.name}...", flush=True)
        client = Client("Qwen/Qwen-Image-2512", token=hf_token) if hf_token else Client("Qwen/Qwen-Image-2512")
        res = client.predict(
            prompt,
            random.randint(1, 2_147_483_647),
            True,
            ar,
            4.0,
            28,
            True,
            api_name="/infer",
        )
        p = _extract_gradio_image(res)
        if p and os.path.exists(str(p)):
            fit_aspect_hd(Image.open(str(p)), aspect=aspect, prefer_2k=prefer_2k).save(out_path)
            print(f"[hd-img] Saved {out_path.name} via qwen-2512", flush=True)
            return "qwen-2512"
    except Exception as exc:
        msg = str(exc)
        print(f"[hd-img] Qwen-Image-2512 skipped ({msg[:160]})", flush=True)
        if "ZeroGPU" in msg or "quota" in msg.lower():
            state["qwen_blocked"] = True
    return None


def _try_nvidia(prompt: str, out_path: Path, aspect: str, prefer_2k: bool, state: dict) -> str | None:
    if state.get("nv_blocked"):
        return None
    nv_key = (os.environ.get("NVIDIA_API_KEY") or "").strip()
    if not nv_key:
        return None
    w, h = (768, 1344) if aspect == "9:16" else (1344, 768)
    try:
        print(f"[hd-img] Trying NVIDIA NIM (flux.1-dev {w}x{h}) for {out_path.name}...", flush=True)
        resp = requests.post(
            "https://integrate.api.nvidia.com/v1/genai/black-forest-labs/flux.1-dev",
            headers={"Authorization": f"Bearer {nv_key}", "Accept": "application/json", "Content-Type": "application/json"},
            json={"prompt": prompt, "mode": "base", "cfg_scale": 5, "width": w, "height": h, "seed": 0, "steps": 28},
            timeout=120,
        )
        if resp.status_code in (402, 429):
            state["nv_blocked"] = True
        resp.raise_for_status()
        arts = resp.json().get("artifacts") or []
        b64 = arts[0].get("base64") if arts and isinstance(arts[0], dict) else None
        if b64:
            img = Image.open(BytesIO(base64.b64decode(b64)))
            fit_aspect_hd(img, aspect=aspect, prefer_2k=prefer_2k).save(out_path)
            print(f"[hd-img] Saved {out_path.name} via nvidia-flux-1-dev", flush=True)
            return "nvidia-flux-1-dev"
    except Exception as exc:
        print(f"[hd-img] NVIDIA NIM skipped ({exc})", flush=True)
    return None


def _try_legacy_fallbacks(prompt: str, out_path: Path, aspect: str, prefer_2k: bool, state: dict, seed_offset: int) -> str | None:
    if not state.get("sdxl_blocked"):
        try:
            from gradio_client import Client

            hf_token = (os.environ.get("HF_TOKEN") or "").strip() or None
            print(f"[hd-img] Trying fallback AP123/SDXL-Lightning for {out_path.name}...", flush=True)
            client = Client("AP123/SDXL-Lightning", token=hf_token) if hf_token else Client("AP123/SDXL-Lightning")
            res = client.predict(prompt, "8-Step", api_name="/generate_image")
            p = _extract_gradio_image(res)
            if p and os.path.exists(str(p)):
                fit_aspect_hd(Image.open(str(p)), aspect=aspect, prefer_2k=prefer_2k).save(out_path)
                return "sdxl-lightning"
        except Exception as exc:
            msg = str(exc)
            print(f"[hd-img] SDXL-Lightning skipped ({msg[:140]})", flush=True)
            if "ZeroGPU" in msg or "quota" in msg.lower():
                state["sdxl_blocked"] = True

    if not state.get("pollinations_blocked"):
        pw, ph = (864, 1536) if aspect == "9:16" else (1536, 864)
        url = f"https://image.pollinations.ai/prompt/{urllib.parse.quote(prompt)}?width={pw}&height={ph}&nologo=true&seed={100 + seed_offset}"
        try:
            resp = requests.get(url, timeout=90)
            if resp.status_code in (402, 429):
                state["pollinations_blocked"] = True
            resp.raise_for_status()
            img = Image.open(BytesIO(resp.content)).convert("RGB")
            fit_aspect_hd(img, aspect=aspect, prefer_2k=prefer_2k).save(out_path)
            return "pollinations"
        except Exception as exc:
            print(f"[hd-img] Pollinations skipped ({exc})", flush=True)
    return None


def generate_hd_image(
    prompt: str,
    out_path: Path,
    *,
    aspect: str = "16:9",
    prefer_2k: bool = True,
    state: dict | None = None,
    seed_offset: int = 0,
) -> str | None:
    """Generate a native 16:9/9:16 high-definition image via free API-first providers. Returns provider name or None."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    st = state if state is not None else {}
    clean_prompt = f"{prompt.strip()}, ultra crisp cinematic lighting, rich atmospheric depth, sharp textures, vivid colors"

    for fn in (_try_zimage, _try_cloudflare, _try_qwen, _try_nvidia):
        tag = fn(clean_prompt, out_path, aspect, prefer_2k, st)
        if tag:
            return tag

    return _try_legacy_fallbacks(clean_prompt, out_path, aspect, prefer_2k, st, seed_offset)
