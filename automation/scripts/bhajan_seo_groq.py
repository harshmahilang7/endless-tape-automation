"""Generate original, copyright-free Hindi Bhajan/Kirtan/Aarti lyrics and YouTube SEO metadata via Groq."""

from __future__ import annotations

import argparse
import json
import os
import urllib.request
from pathlib import Path

from hd_image_gen import clean_youtube_description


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


def generate_bhajan_pack(
    deity: str = "Shri Krishna",
    style: str = "Bhajan",
    duration_hours: int = 8,
    checkpoint_path: Path | None = None,
) -> dict:
    """Call Groq with automatic rate-limit resume & completeness verification for lyrics + YouTube SEO."""
    from groq_resilient import call_groq_complete_json, validate_seo_pack

    system_prompt = (
        "You are an expert Indian devotional songwriter and YouTube Bhakti SEO strategist. "
        "Return ONLY valid JSON with keys: title, title_variants, thumbnail_variants, description, tags, lyrics. "
        "Rules: "
        "1) Original, 100% copyright-free devotional lyrics in natural Hinglish (with [Intro], [Chorus], [Verse 1], [Verse 2], [Outro], >= 80 words). "
        "2) title: <= 95 chars, high-CTR Hinglish + English devotional title mentioning deity and 2K / Stream. "
        "3) title_variants: list of 3 distinct clickable A/B title options (e.g. lyrical anthem, devotional bhakti, peaceful stream). "
        "4) thumbnail_variants: list of 3 dicts [{'headline': 'UPPERCASE 1-2 WORDS', 'subhead': '3-5 Hinglish words'}, ...] for 3 distinct A/B thumbnails. "
        "5) description: 1800 to 3200 characters (strictly under YouTube's 5000-character limit), rich Hinglish+English devotional summary, listening benefits (meditation, morning puja, sleep), timestamps, and 8 relevant hashtags. "
        "6) tags: list of 18 high-ranking Hinglish, Hindi & English SEO tags."
    )
    user_prompt = (
        f"Create a completely original {style} dedicated to {deity} for a {duration_hours}-hour 2K 2.5D devotional stream."
    )
    pack = call_groq_complete_json(
        system_prompt,
        user_prompt,
        validate_seo_pack,
        checkpoint_path=checkpoint_path,
        temperature=0.7,
        max_tokens=4096,
    )
    pack["description"] = clean_youtube_description(pack.get("description", ""))[:4800]
    pack["title"] = str(pack.get("title", f"{deity} {style} | 2K Devotional Stream"))[:98]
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
