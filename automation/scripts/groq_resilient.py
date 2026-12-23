"""Resilient Groq API helper with rate-limit sleep/resume, key rotation, and strict completeness validation."""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_MODELS = ["openai/gpt-oss-120b", "llama-3.3-70b-versatile", "openai/gpt-oss-20b"]


def load_groq_keys() -> list[str]:
    """Collect deduplicated Groq keys from env vars, secrets.json, and automation/.env."""
    seen: list[str] = []
    for raw in (os.environ.get("GROQ_API_KEYS", ""), os.environ.get("GROQ_API_KEY", "")):
        for k in raw.split(","):
            k = k.strip()
            if k and k not in seen:
                seen.append(k)

    secrets_file = REPO_ROOT / "config" / "secrets.json"
    if secrets_file.exists():
        try:
            data = json.loads(secrets_file.read_text(encoding="utf-8"))
            for field in ("GROQ_API_KEYS", "GROQ_API_KEY"):
                val = str(data.get(field, "") or "").strip()
                for k in val.split(","):
                    k = k.strip()
                    if k and k not in seen:
                        seen.append(k)
        except Exception:
            pass

    env_file = Path(__file__).resolve().parent.parent / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.startswith("GROQ_API_KEY="):
                k = line.split("=", 1)[1].strip()
                if k and k not in seen:
                    seen.append(k)

    return seen


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    """Parse JSON cleanly, stripping optional markdown code fences or leading commentary."""
    txt = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", txt, flags=re.S)
    if fence:
        txt = fence.group(1)
    elif not txt.startswith("{"):
        first = txt.find("{")
        last = txt.rfind("}")
        if first != -1 and last > first:
            txt = txt[first:last + 1]
    obj = json.loads(txt)
    if not isinstance(obj, dict):
        raise ValueError("Groq response root must be a JSON object")
    return obj


def _parse_reset_seconds(headers: Any) -> float:
    """Parse Groq rate-limit reset headers such as '1m24s', '42.5s', or '500ms'."""
    if not headers:
        return 0.0
    max_s = 0.0
    for key in ("Retry-After", "x-ratelimit-reset-requests", "x-ratelimit-reset-tokens"):
        val = str(headers.get(key, "") or "").strip().lower()
        if not val:
            continue
        try:
            max_s = max(max_s, float(val))
            continue
        except ValueError:
            pass
        total = 0.0
        for num, unit in re.findall(r"(\d+(?:\.\d+)?)\s*(h|m|ms|s)", val):
            n = float(num)
            if unit == "h":
                total += n * 3600.0
            elif unit == "m":
                total += n * 60.0
            elif unit == "ms":
                total += n / 1000.0
            else:
                total += n
        max_s = max(max_s, total)
    return max_s


def call_groq_complete_json(
    system_prompt: str,
    user_prompt: str,
    validator: Callable[[dict[str, Any]], tuple[bool, str]],
    *,
    checkpoint_path: Path | None = None,
    models: list[str] | None = None,
    max_attempts: int = 8,
    base_wait_s: float = 15.0,
    max_wait_s: float = 180.0,
    temperature: float = 0.7,
    max_tokens: int = 8192,
) -> dict[str, Any]:
    """Call Groq with checkpoint resume, rate-limit sleep, and strict completeness rejection retries.

    If `checkpoint_path` already exists and passes `validator`, immediately resumes from disk.
    If Groq returns a truncated / short-word response (`validator` returns `(False, reason)`),
    rejects that response and automatically retries until complete or `max_attempts` is exhausted.
    """
    if checkpoint_path and checkpoint_path.exists():
        try:
            cached = json.loads(checkpoint_path.read_text(encoding="utf-8"))
            ok, reason = validator(cached)
            if ok:
                print(f"[groq] Resumed complete checkpoint -> {checkpoint_path.name}")
                return cached
            print(f"[groq] Existing checkpoint {checkpoint_path.name} incomplete ({reason}); regenerating...")
        except Exception as exc:
            print(f"[groq] Checkpoint {checkpoint_path.name} unreadable ({exc}); regenerating...")

    keys = load_groq_keys()
    if not keys:
        raise RuntimeError("No GROQ_API_KEY configured in env, config/secrets.json, or automation/.env.")

    for proxy_var in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        os.environ.pop(proxy_var, None)

    model_list = models or DEFAULT_MODELS
    last_err = ""
    repair_note = ""
    active_keys = list(keys)

    for attempt in range(max_attempts):
        if not active_keys:
            raise RuntimeError(f"All Groq keys invalid/revoked: {last_err}")
        key = active_keys[attempt % len(active_keys)]
        model = model_list[min(attempt // max(1, len(active_keys)), len(model_list) - 1)]
        cur_user = user_prompt if not repair_note else f"{user_prompt}\n\nIMPORTANT FIX FROM PREVIOUS ATTEMPT: {repair_note}"
        payload = {
            "model": model,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt + "\nReturn ONLY raw valid json (concise valid syntax, no markdown fence, no truncation)."},
                {"role": "user", "content": cur_user},
            ],
        }
        try:
            req = urllib.request.Request(
                GROQ_CHAT_URL,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": "EndlessTape/1.0"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            content = body["choices"][0]["message"]["content"]
            parsed = _extract_json_object(content)
            ok, reason = validator(parsed)
            if ok:
                if checkpoint_path:
                    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
                    checkpoint_path.write_text(json.dumps(parsed, ensure_ascii=False, indent=2), encoding="utf-8")
                return parsed

            last_err = f"Incomplete/short output rejected: {reason}"
            repair_note = f"Previous response was incomplete ({reason}). Produce the FULL complete response meeting all word/line counts."
            print(f"[groq] Attempt {attempt + 1}/{max_attempts} ({model}) rejected -> {reason}; retrying...")
            time.sleep(3.0)

        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            last_err = f"HTTP {exc.code}: {err_body[:240]}"
            retry_after = _parse_reset_seconds(exc.headers)
            wait_s = min(max_wait_s, max(retry_after + 2.0 if retry_after else 0.0, base_wait_s * (1.6 ** attempt)))
            if exc.code == 401:
                print(f"[groq] Dropping invalid/revoked key #{(attempt % len(active_keys)) + 1} (HTTP 401); rotating immediately...")
                active_keys.remove(key)
                continue
            elif exc.code in (429, 500, 502, 503, 504):
                # Rotate to another model right away on first 429 if available (separate Groq TPM bucket), else sleep & retry!
                if exc.code == 429 and attempt + 1 < len(model_list) * len(active_keys):
                    short_wait = min(8.0, wait_s)
                    print(f"[groq] Model {model} rate-limited (429); rotating after {short_wait:.1f}s cooldown...", flush=True)
                    time.sleep(short_wait)
                else:
                    print(f"[groq] Rate/server pause ({exc.code}) on attempt {attempt + 1}/{max_attempts}; sleeping {wait_s:.1f}s to resume...", flush=True)
                    time.sleep(wait_s)
            elif exc.code == 403:
                print(f"[groq] Key quota/auth pause ({exc.code}) on attempt {attempt + 1}; sleeping {wait_s:.1f}s...")
                time.sleep(wait_s)
            else:
                print(f"[groq] HTTP {exc.code} ({err_body[:160]}); retrying next model/attempt after 3.0s...")
                time.sleep(3.0)
        except Exception as exc:
            last_err = str(exc)
            print(f"[groq] Attempt {attempt + 1}/{max_attempts} failed ({last_err}); retrying after 4.0s...")
            time.sleep(4.0)

    raise RuntimeError(f"Groq failed to return complete valid output after {max_attempts} attempts: {last_err}")


def validate_seo_pack(pack: dict[str, Any]) -> tuple[bool, str]:
    """Validate YouTube devotional SEO output is complete (not short/half-truncated)."""
    title = str(pack.get("title", "")).strip()
    desc = str(pack.get("description", "")).strip()
    tags = pack.get("tags") or []
    lyrics = str(pack.get("lyrics", "")).strip()
    if len(title) < 20:
        return False, f"title too short ({len(title)} chars)"
    if len(desc) < 900 or len(desc.split()) < 120:
        return False, f"description too short ({len(desc)} chars, {len(desc.split())} words)"
    if not isinstance(tags, list) or len(tags) < 12:
        return False, f"tags too few ({len(tags) if isinstance(tags, list) else 0})"
    if lyrics and len(lyrics.split()) < 55:
        return False, f"lyrics too short ({len(lyrics.split())} words)"
    return True, "ok"


def validate_hinglish_song_pack(pack: dict[str, Any], min_scenes: int = 8) -> tuple[bool, str]:
    """Validate dynamic Hinglish song + 8-scene visual pack has full lyrics and scene prompts."""
    title = str(pack.get("title", "")).strip()
    raw_lyrics = pack.get("lyrics", "")
    if isinstance(raw_lyrics, list):
        raw_lyrics = "\n".join(str(x).strip() for x in raw_lyrics if str(x).strip())
        pack["lyrics"] = raw_lyrics
    elif isinstance(raw_lyrics, str) and "\n" not in raw_lyrics.strip() and len(raw_lyrics.split()) >= 70:
        # Recover if model returned single-line lyrics separated by | or ; or [Section] tags
        expanded = re.sub(r"\s*(\[[A-Za-z0-9 _-]+\])\s*", r"\n\1\n", raw_lyrics)
        expanded = re.sub(r"\s*[|;]\s*", "\n", expanded).strip()
        raw_lyrics = expanded
        pack["lyrics"] = raw_lyrics
    lyrics = str(raw_lyrics).strip()
    hero_words = pack.get("hero_words") or []
    scenes = pack.get("scenes") or []
    lyric_lines = [ln for ln in lyrics.splitlines() if ln.strip() and not ln.strip().startswith("[")]
    if len(title) < 10:
        return False, "missing title"
    if (len(lyric_lines) < 10 and len(lyrics.split()) < 85) or len(lyrics.split()) < 70:
        return False, f"lyrics incomplete ({len(lyric_lines)} lines, {len(lyrics.split())} words)"
    if not isinstance(hero_words, list) or len(hero_words) < 4:
        return False, "hero_words < 4"
    if not isinstance(scenes, list) or len(scenes) < min_scenes:
        return False, f"scenes count {len(scenes) if isinstance(scenes, list) else 0} < {min_scenes}"
    for i, sc in enumerate(scenes):
        if len(str(sc).split()) < 12:
            return False, f"scene {i} prompt too short"
    return True, "ok"


def validate_story_plan(plan: dict[str, Any], expected_chapters: int, expected_words_per_chapter: int) -> tuple[bool, str]:
    """Ensure Groq Stories-of-God plan wasn't cut short or under-written."""
    chapters = plan.get("chapters") or []
    if not isinstance(chapters, list) or len(chapters) < expected_chapters:
        return False, f"chapters {len(chapters) if isinstance(chapters, list) else 0} < {expected_chapters}"
    min_ch_words = max(70, int(expected_words_per_chapter * 0.6))
    for i, ch in enumerate(chapters):
        nar = str(ch.get("narration", "")).strip()
        if len(nar.split()) < min_ch_words:
            return False, f"chapter {i + 1} narration too short ({len(nar.split())} < {min_ch_words} words)"
        if len(ch.get("shots") or []) < 3:
            return False, f"chapter {i + 1} missing 3 visual shots"
    short = plan.get("short") or {}
    if len(str(short.get("narration", "")).split()) < 65:
        return False, f"short narration too short ({len(str(short.get('narration', '')).split())} words)"
    return True, "ok"
