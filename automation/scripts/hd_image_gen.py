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
    """Unescape literal \\n sequences, strip Markdown formatting stars, and preserve clean multi-line YouTube structure."""
    raw = str(text or "").replace("\\r\\n", "\n").replace("\\n", "\n").replace("\r\\n", "\n").strip()
    if not raw:
        return ""
    # Remove fenced code wrappers if an LLM wrapped output
    raw = re.sub(r"^```[a-zA-Z]*\s*\n?", "", raw).rstrip("`").strip()
    # Strip Markdown bold/italic stars and inline backticks (keep plain hashtags like #Bhajan intact)
    raw = re.sub(r"\*\*([^\n*]+?)\*\*", r"\1", raw)
    raw = re.sub(r"__([^\n_]+?)__", r"\1", raw)
    raw = re.sub(r"(?<!\*)\*([^*\n]+?)\*(?!\*)", r"\1", raw)
    raw = raw.replace("**", "")
    raw = re.sub(r"`([^`\n]+)`", r"\1", raw)

    out_lines: list[str] = []
    for ln in raw.splitlines():
        s = ln.rstrip()
        # Strip Markdown '# Heading' hashes while keeping '#Hashtag' untouched
        s = re.sub(r"^\s{0,3}#{1,6}\s+(?=\S)", "", s)
        # Convert leading Markdown bullets '- ' or '* ' to clean vertical bullet '• '
        s = re.sub(r"^\s*[\*\-]\s+", "• ", s)
        # If an LLM stuffed multiple '• ' items onto one horizontal line, stack them vertically
        if s.count(" • ") >= 2 and "• " not in s[:4]:
            parts = [p.strip() for p in s.split(" • ") if p.strip()]
            out_lines.extend(f"• {p}" for p in parts)
        elif " • " in s and len(s) > 120 and "8 HOURS" not in s.upper():
            first, *rest = [p.strip() for p in s.split(" • ") if p.strip()]
            out_lines.append(first)
            out_lines.extend(f"• {r}" for r in rest)
        else:
            out_lines.append(s)

    cleaned = "\n".join(out_lines)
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


def _hf_token_pool() -> list[str]:
    """Return deduplicated HF tokens, prioritizing dedicated Endless Tape token HF_TOKEN_2 first."""
    raw: list[str] = [
        (os.environ.get("HF_TOKEN_2") or "").strip(),
        (os.environ.get("HF_TOKEN") or "").strip(),
    ]
    raw.extend(t.strip() for t in (os.environ.get("HF_TOKENS") or "").split(",") if t.strip())
    return list(dict.fromkeys(t for t in raw if t))


def _with_hf_token_pool(state: dict, space_id: str, runner):
    """Run a ZeroGPU Gradio prediction across all available HF tokens cleanly on quota errors."""
    blocked: set[tuple[str, str]] = state.setdefault("blocked_hf_tokens", set())
    tokens: list[str | None] = _hf_token_pool() or [None]
    for tok in tokens:
        cache_key = tok or "__anon__"
        if (space_id, cache_key) in blocked:
            continue
        ok, result, err_msg = runner(tok)
        if ok:
            return result
        if err_msg and ("ZeroGPU" in err_msg or "quota" in err_msg.lower()):
            blocked.add((space_id, cache_key))
            continue
        # Non-quota error: try next token once just in case, or bubble clean fallback
        continue
    return None


def _try_zimage(prompt: str, out_path: Path, aspect: str, prefer_2k: bool, state: dict) -> str | None:
    from gradio_client import Client

    if aspect == "9:16":
        presets = ["1152x2048 ( 9:16 )", "864x1536 ( 9:16 )"] if prefer_2k else ["864x1536 ( 9:16 )", "1152x2048 ( 9:16 )"]
    else:
        presets = ["2048x1152 ( 16:9 )", "1536x864 ( 16:9 )"] if prefer_2k else ["1536x864 ( 16:9 )", "2048x1152 ( 16:9 )"]

    for preset in presets:
        def _run_preset(tok: str | None) -> tuple[bool, str | None, str]:
            try:
                print(f"[hd-img] Trying Z-Image-Turbo ({preset}) for {out_path.name}...", flush=True)
                client = Client("Tongyi-MAI/Z-Image-Turbo", token=tok) if tok else Client("Tongyi-MAI/Z-Image-Turbo")
                res = client.predict(
                    prompt, preset, random.randint(1, 2_147_483_647), 8, 3.0, True, [], api_name="/generate",
                )
                p = _extract_gradio_image(res)
                if p and os.path.exists(str(p)):
                    fit_aspect_hd(Image.open(str(p)), aspect=aspect, prefer_2k=prefer_2k).save(out_path)
                    tag = f"zimage-{'2k' if '2048' in preset else 'hd'}"
                    print(f"[hd-img] Saved {out_path.name} via {tag}", flush=True)
                    return True, tag, ""
                return False, None, "no output file"
            except Exception as exc:
                msg = str(exc)
                print(f"[hd-img] Z-Image-Turbo ({preset}) skipped ({msg[:160]})", flush=True)
                return False, None, msg

        tag = _with_hf_token_pool(state, "Tongyi-MAI/Z-Image-Turbo", _run_preset)
        if tag:
            return tag
        if len(state.get("blocked_hf_tokens", set())) >= len(_hf_token_pool() or [None]):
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
    from gradio_client import Client

    ar = "9:16" if aspect == "9:16" else "16:9"

    def _run_qwen(tok: str | None) -> tuple[bool, str | None, str]:
        try:
            print(f"[hd-img] Trying Qwen/Qwen-Image-2512 ({ar}) for {out_path.name}...", flush=True)
            client = Client("Qwen/Qwen-Image-2512", token=tok) if tok else Client("Qwen/Qwen-Image-2512")
            res = client.predict(
                prompt, random.randint(1, 2_147_483_647), True, ar, 4.0, 28, True, api_name="/infer",
            )
            p = _extract_gradio_image(res)
            if p and os.path.exists(str(p)):
                fit_aspect_hd(Image.open(str(p)), aspect=aspect, prefer_2k=prefer_2k).save(out_path)
                print(f"[hd-img] Saved {out_path.name} via qwen-2512", flush=True)
                return True, "qwen-2512", ""
            return False, None, "no output file"
        except Exception as exc:
            msg = str(exc)
            print(f"[hd-img] Qwen-Image-2512 skipped ({msg[:160]})", flush=True)
            return False, None, msg

    return _with_hf_token_pool(state, "Qwen/Qwen-Image-2512", _run_qwen)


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
    from gradio_client import Client

    def _run_sdxl(tok: str | None) -> tuple[bool, str | None, str]:
        try:
            print(f"[hd-img] Trying fallback AP123/SDXL-Lightning for {out_path.name}...", flush=True)
            client = Client("AP123/SDXL-Lightning", token=tok) if tok else Client("AP123/SDXL-Lightning")
            res = client.predict(prompt, "8-Step", api_name="/generate_image")
            p = _extract_gradio_image(res)
            if p and os.path.exists(str(p)):
                fit_aspect_hd(Image.open(str(p)), aspect=aspect, prefer_2k=prefer_2k).save(out_path)
                return True, "sdxl-lightning", ""
            return False, None, "no output file"
        except Exception as exc:
            msg = str(exc)
            print(f"[hd-img] SDXL-Lightning skipped ({msg[:140]})", flush=True)
            return False, None, msg

    sdxl_tag = _with_hf_token_pool(state, "AP123/SDXL-Lightning", _run_sdxl)
    if sdxl_tag:
        return sdxl_tag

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
