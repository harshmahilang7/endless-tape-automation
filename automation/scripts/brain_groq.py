"""Smart AI Story Brain & Analytics (Groq + YouTube APIs).

Generates structured 10-30 minute 'Stories of God' multi-chapter scripts
plus a matching <60s YouTube Short script, avoiding duplicate topics and
using YouTube Analytics winners + YouTube Suggest trends.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
from pathlib import Path
from typing import Any

import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from groq import Groq

MODEL_NAME = "openai/gpt-oss-120b"
SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]


def _get_groq_keys() -> list[str]:
    raw = os.getenv("GROQ_API_KEYS") or os.getenv("GROQ_API_KEY") or ""
    keys = [k.strip() for k in raw.split(",") if k.strip()]
    if not keys:
        raise RuntimeError("Missing GROQ_API_KEY or GROQ_API_KEYS environment variable.")
    return keys


def _get_youtube_creds() -> Credentials | None:
    cid = os.getenv("YT_CLIENT_ID")
    csec = os.getenv("YT_CLIENT_SECRET")
    rtok = os.getenv("YT_REFRESH_TOKEN")
    if not (cid and csec and rtok):
        return None
    creds = Credentials(
        token=None,
        refresh_token=rtok,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=cid,
        client_secret=csec,
        scopes=SCOPES,
    )
    creds.refresh(Request())
    return creds


def fetch_recent_titles(creds: Credentials | None, limit: int = 50) -> list[str]:
    if not creds:
        return []
    try:
        yt = build("youtube", "v3", credentials=creds)
        ch = yt.channels().list(part="contentDetails", mine=True).execute()
        items = ch.get("items", [])
        if not items:
            return []
        uploads_id = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        pl = yt.playlistItems().list(
            part="snippet", playlistId=uploads_id, maxResults=min(limit, 50)
        ).execute()
        return [it["snippet"]["title"] for it in pl.get("items", [])]
    except Exception as exc:
        print(f"[brain] Warning: could not fetch recent titles: {exc}")
        return []


def fetch_top_winners(creds: Credentials | None, days: int = 90, limit: int = 8) -> list[dict[str, Any]]:
    if not creds:
        return []
    try:
        yta = build("youtubeAnalytics", "v2", credentials=creds)
        end = dt.date.today()
        start = end - dt.timedelta(days=days)
        resp = yta.reports().query(
            ids="channel==MINE",
            startDate=start.isoformat(),
            endDate=end.isoformat(),
            metrics="estimatedMinutesWatched,views",
            dimensions="video",
            sort="-estimatedMinutesWatched",
            maxResults=limit,
        ).execute()
        rows = resp.get("rows", [])
        if not rows:
            return []
        yt = build("youtube", "v3", credentials=creds)
        vid_ids = [r[0] for r in rows]
        vids = yt.videos().list(part="snippet", id=",".join(vid_ids)).execute()
        titles = {v["id"]: v["snippet"]["title"] for v in vids.get("items", [])}
        return [
            {
                "video_id": r[0],
                "title": titles.get(r[0], r[0]),
                "minutes_watched": r[1],
                "views": r[2],
            }
            for r in rows
        ]
    except Exception as exc:
        print(f"[brain] Warning: could not fetch analytics winners: {exc}")
        return []


def fetch_youtube_suggest(seeds: list[str] | None = None) -> list[str]:
    seeds = seeds or [
        "story of lord krishna",
        "story of lord shiva",
        "ramayana untold story",
        "ancient hindu mythology story",
        "god story bedtime",
    ]
    suggestions: list[str] = []
    for q in seeds:
        try:
            r = requests.get(
                "https://suggestqueries.google.com/complete/search",
                params={"client": "youtube", "ds": "yt", "q": q},
                timeout=8,
            )
            if r.ok:
                data = json.loads(r.text)
                if isinstance(data, list) and len(data) > 1:
                    suggestions.extend(str(s) for s in data[1][:5])
        except Exception:
            continue
    return list(dict.fromkeys(suggestions))


def _call_groq_json(prompt: str) -> dict[str, Any]:
    keys = _get_groq_keys()
    last_err: Exception | None = None
    for idx, key in enumerate(keys):
        try:
            client = Groq(api_key=key)
            resp = client.chat.completions.create(
                model=MODEL_NAME,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are a deeply respectful, authentic Hindu mythological & devotional storyteller. "
                            "Stay strictly faithful to traditional Puranas, Valmiki Ramayana, Mahabharata, and Srimad Bhagavatam. "
                            "Never distort scriptures, invent disrespectful plots, or include anything offensive to Hindu deities or devotees. "
                            "Return ONLY valid JSON with no markdown fences or extra commentary."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.75,
                max_tokens=8192,
                response_format={"type": "json_object"},
            )
            text = resp.choices[0].message.content or "{}"
            text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
            return json.loads(text)
        except Exception as exc:
            print(f"[brain] Groq key #{idx + 1} failed: {exc}")
            last_err = exc
    raise RuntimeError(f"All Groq API keys failed: {last_err}")


def generate_story_plan(
    duration_minutes: int = 15,
    language: str = "en",
    custom_topic: str = "",
) -> dict[str, Any]:
    creds = _get_youtube_creds()
    recent_titles = fetch_recent_titles(creds)
    winners = fetch_top_winners(creds)
    trends = fetch_youtube_suggest()

    # ~130 spoken words/min -> 10-30 min needs ~10-16 chapters of ~160-240 words each
    num_chapters = max(8, min(16, round(duration_minutes * 0.75)))
    words_per_chapter = max(150, round((duration_minutes * 125) / num_chapters))

    voice = "hi-IN-MadhurNeural" if language.lower().startswith("hi") else "en-IN-PrabhatNeural"
    lang_label = "Hindi (Devanagari script)" if language.lower().startswith("hi") else "English"

    prompt = f"""
Create a complete, deeply engaging "Story of God" YouTube package for BOTH:
1) A {duration_minutes}-minute 2K long-form storytelling video
2) A 45-55 second YouTube Short derived from the most dramatic/inspiring moment of the same story.

LANGUAGE FOR NARRATION & TITLES: {lang_label}
TARGET VOICE: {voice}
CUSTOM TOPIC (if provided, prioritize this): {custom_topic or "Choose a powerful, lesser-known or beloved divine story (e.g. Krishna, Shiva, Rama, Hanuman, Durga, Vishnu, Ganesha, Narasimha, Prahlada, Savitri, etc.)"}

AVOID DUPLICATING THESE RECENT CHANNEL TITLES:
{json.dumps(recent_titles[:50], ensure_ascii=False)}

REPLICATE THE STYLE OF THESE TOP WATCH-TIME WINNERS:
{json.dumps(winners, ensure_ascii=False)}

CURRENT YOUTUBE SEARCH TRENDS:
{json.dumps(trends[:20], ensure_ascii=False)}

REQUIREMENTS:
- Cultural & Scriptural Respect: Maintain a reverent, devotional tone at all times. Depict all Hindu deities (Shri Ram, Shri Krishna, Mahadev, Maa Durga, Hanuman ji, etc.) with dignity and traditional accuracy; avoid any fabricated controversy or offensive phrasing.
- `hook`: a punchy 12-18 word opening curiosity hook in {lang_label} (first 4-5 seconds of the video — start with a respectful, intriguing question like "क्या आप जानते हैं..." or "आखिर क्यों...", NO "welcome" or "namaskar").
- `hook_emotion`: one of ["curious", "dark_documentary", "emotional", "shoke", "extremely_excited"].
- Exactly {num_chapters} chapters for the long-form story, each narration ~{words_per_chapter} words (vivid, emotional, viral documentary storytelling pacing — short punchy sentences, zero filler) and an `emotion` field choosing the best match from ["dark_documentary", "emotional", "relaxed", "curious", "angry", "angry_crying", "attitude", "celebrating", "cold_and_emotionless", "confused", "evil_teasing_laugh", "evil_villain", "exhausted", "extremely_excited", "flirting", "frustrated", "hasne_wala", "innocent", "loud_screaming", "nervous", "pleading", "romantic", "rone_wala", "sarcastic", "scared_voice", "secret_whispering", "shoke", "sleepy", "sudden_emotional_switch", "uncontrollable_laughing"].
- Each chapter MUST have a `shots` array of **3 distinct English image prompts** (Shot 1: wide establishing shot, Shot 2: medium character interaction, Shot 3: expressive close-up/reaction shot) styled as: "Photorealistic 3D-CGI cinematic ancient Indian storytelling still, warm golden-hour or firelit lighting, shallow depth of field, rich skin/cloth/mud-hut/temple textures, expressive faces, NO text or watermarks". Also include `image_prompt` equal to `shots[0]`.
- `title`: SEO-optimized <= 75 chars.
- `thumb_text`: 2-4 punchy uppercase words for the thumbnail.
- `thumb_subtitle`: 3-6 words subtitle.
- `playlist_name`: matching deity/category playlist (e.g. "Stories of Lord Krishna", "Stories of Lord Shiva", "Ramayana Chronicles", "Sacred Puranic Tales").
- `music_mood`: one of ["devotional_flute", "temple_ambient", "cosmic_om", "peaceful_harp"].
- `nature_prompt`: short keyword like "gentle rain", "temple river", "sacred fire", or "" if none needed.
- `hero_video_prompt`: calm tripod seamless cinematic prompt for optional 10s hero intro clip.
- `short`: object with `title` (<= 70 chars, include #Shorts), `narration` (105-125 spoken words, ~48s), `image_prompts` (4 vertical 9:16 scene prompts in English), `description`, `tags` (10-15 tags).
- `description`: compelling hook + placeholder chapter list + relevant hashtags.
- `tags`: 20-25 high-intent SEO tags.

Return STRICT JSON matching this schema:
{{
  "title": "...",
  "hook": "...",
  "hook_emotion": "curious",
  "duration_minutes": {duration_minutes},
  "language": "{language}",
  "voice": "{voice}",
  "thumb_text": "...",
  "thumb_subtitle": "...",
  "playlist_name": "...",
  "music_mood": "devotional_flute",
  "nature_prompt": "",
  "hero_video_prompt": "...",
  "chapters": [
    {{
      "chapter_title": "...",
      "emotion": "dark_documentary",
      "narration": "...",
      "image_prompt": "...",
      "shots": ["wide shot...", "medium shot...", "close-up shot..."]
    }}
  ],
  "short": {{
    "title": "...",
    "emotion": "curious",
    "narration": "...",
    "image_prompts": ["...", "...", "...", "..."],
    "description": "...",
    "tags": ["..."]
  }},
  "description": "...",
  "tags": ["..."]
}}
"""
    plan = _call_groq_json(prompt)
    plan.setdefault("duration_minutes", duration_minutes)
    plan.setdefault("voice", voice)
    return plan


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Story of God JSON plan via Groq.")
    parser.add_argument("--duration", type=int, default=15, help="Target minutes (10-30)")
    parser.add_argument("--language", default="en", help="en or hi")
    parser.add_argument("--topic", default="", help="Optional custom story topic")
    parser.add_argument("--out", default="work/plan.json", help="Output JSON path")
    args = parser.parse_args()

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    plan = generate_story_plan(
        duration_minutes=max(10, min(30, args.duration)),
        language=args.language,
        custom_topic=args.topic,
    )
    out_path.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[brain] Saved story plan ({len(plan.get('chapters', []))} chapters) -> {out_path}")


if __name__ == "__main__":
    main()
