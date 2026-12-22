"""Generate original, copyright-free Hindi Bhajan/Kirtan/Aarti lyrics and YouTube SEO metadata via Groq."""

from __future__ import annotations

import argparse
import json
import os
import urllib.request
from pathlib import Path


GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


def _load_groq_key() -> str:
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if key:
        return key
    env_file = Path(__file__).resolve().parent.parent / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.startswith("GROQ_API_KEY="):
                return line.split("=", 1)[1].strip()
    raise RuntimeError("GROQ_API_KEY not found in environment or automation/.env")


def generate_bhajan_pack(deity: str = "Shri Krishna", style: str = "Bhajan", duration_hours: int = 8) -> dict:
    """Call Groq Llama-3.3-70B to produce original copyright-free lyrics + YouTube SEO metadata."""
    key = _load_groq_key()
    system_prompt = (
        "You are an expert Indian devotional songwriter and YouTube Bhakti SEO strategist. "
        "Return ONLY valid JSON with keys: title, description, tags, lyrics. "
        "Rules: "
        "1) Original, 100% copyright-free devotional lyrics in Devanagari Hindi (classic 1990s temple bhajan style with [Intro], [Chorus], [Verse 1], [Verse 2], [Outro]). "
        "2) title: <= 95 chars, high-CTR Hindi + English devotional title mentioning deity and 2K / 8 Hour Peaceful Stream. "
        "3) description: 1800 to 3200 characters (strictly under YouTube's 5000-character limit), rich Hindi+English devotional summary, listening benefits (meditation, morning puja, sleep), timestamps, and 8 relevant hashtags (#KrishnaBhajan #Bhajan #Devotional etc.). "
        "4) tags: list of 18 high-ranking Hindi & English SEO tags."
    )
    user_prompt = (
        f"Create a completely original {style} dedicated to {deity} for a {duration_hours}-hour 2K 2.5D peaceful devotional stream."
    )
    payload = {
        "model": "openai/gpt-oss-120b",
        "temperature": 0.7,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    req = urllib.request.Request(
        GROQ_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "User-Agent": "curl/8.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    content = data["choices"][0]["message"]["content"]
    pack = json.loads(content)
    # Enforce YouTube 5000-char limit safely
    pack["description"] = str(pack.get("description", ""))[:4800]
    pack["title"] = str(pack.get("title", f"{deity} {style} | 8 Hour 2K Peaceful Stream"))[:98]
    return pack


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--deity", default="Shri Krishna")
    parser.add_argument("--style", default="Bhajan")
    parser.add_argument("--hours", type=int, default=8)
    parser.add_argument("--out", required=True, help="Output JSON path")
    args = parser.parse_args()

    pack = generate_bhajan_pack(args.deity, args.style, args.hours)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(pack, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[groq-seo] Saved {out} (title={pack['title']!r}, desc_len={len(pack['description'])})")


if __name__ == "__main__":
    main()
