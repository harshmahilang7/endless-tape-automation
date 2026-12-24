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
    last_exc: Exception | None = None
    for scopes in (
        SCOPES,
        ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube"],
        None,
    ):
        try:
            kwargs: dict[str, Any] = {
                "token": None,
                "refresh_token": rtok,
                "token_uri": "https://oauth2.googleapis.com/token",
                "client_id": cid,
                "client_secret": csec,
            }
            if scopes is not None:
                kwargs["scopes"] = scopes
            creds = Credentials(**kwargs)
            creds.refresh(Request())
            return creds
        except Exception as exc:
            last_exc = exc
    if last_exc:
        print(f"[brain] Warning: YouTube OAuth refresh failed ({last_exc})", flush=True)
    return None


DEFAULT_CHANNEL_ID = os.getenv("YT_CHANNEL_ID", "UCZKc7irf9vOKxX6DWlfwvhg")


def _fetch_rss_recent_titles(channel_id: str = DEFAULT_CHANNEL_ID, limit: int = 15) -> list[str]:
    """Fetch recent public upload titles via YouTube RSS without requiring OAuth read scope."""
    cid = (channel_id or "").strip()
    if not cid:
        return []
    try:
        import xml.etree.ElementTree as ET

        url = f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
        resp = requests.get(url, timeout=15)
        resp.raise_for_status()
        root = ET.fromstring(resp.content)
        ns = {"a": "http://www.w3.org/2005/Atom"}
        titles = [el.text.strip() for el in root.findall(".//a:entry/a:title", ns) if el.text and el.text.strip()]
        return titles[:limit]
    except Exception as exc:
        print(f"[brain] Warning: RSS recent titles fallback failed: {exc}")
        return []


def fetch_recent_titles(creds: Credentials | None, limit: int = 50) -> list[str]:
    if creds:
        try:
            yt = build("youtube", "v3", credentials=creds)
            ch = yt.channels().list(part="contentDetails", mine=True).execute()
            items = ch.get("items", [])
            if items:
                uploads_id = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
                pl = yt.playlistItems().list(
                    part="snippet", playlistId=uploads_id, maxResults=min(limit, 50)
                ).execute()
                return [it["snippet"]["title"] for it in pl.get("items", [])]
        except Exception as exc:
            print(f"[brain] Warning: OAuth recent titles unavailable ({exc}); using public channel RSS fallback.")
    rss_titles = _fetch_rss_recent_titles(limit=min(limit, 15))
    if rss_titles:
        print(f"[brain] Loaded {len(rss_titles)} recent YouTube titles via public RSS feed.", flush=True)
    return rss_titles


def _fetch_v3_channel_top_videos(creds: Credentials, limit: int = 8) -> list[dict[str, Any]]:
    """Fallback ranker using YouTube Data API v3 channel video stats when Analytics scope is unavailable."""
    try:
        yt = build("youtube", "v3", credentials=creds)
        ch = yt.channels().list(part="contentDetails", mine=True).execute()
        items = ch.get("items", [])
        if not items:
            return []
        uploads_id = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        pl = yt.playlistItems().list(part="contentDetails", playlistId=uploads_id, maxResults=35).execute()
        vid_ids = [it["contentDetails"]["videoId"] for it in pl.get("items", []) if it.get("contentDetails", {}).get("videoId")]
        if not vid_ids:
            return []
        vids = yt.videos().list(part="snippet,statistics", id=",".join(vid_ids[:35])).execute()
        scored: list[dict[str, Any]] = []
        for v in vids.get("items", []):
            st = v.get("statistics", {})
            views = int(st.get("viewCount", 0) or 0)
            likes = int(st.get("likeCount", 0) or 0)
            comments = int(st.get("commentCount", 0) or 0)
            scored.append({
                "video_id": v["id"],
                "title": v["snippet"]["title"],
                "views": views,
                "likes": likes,
                "comments": comments,
                "tags": (v["snippet"].get("tags") or [])[:8],
                "score": views + likes * 10 + comments * 20,
            })
        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:limit]
    except Exception as exc:
        print(f"[brain] Warning: YouTube v3 stats fallback failed: {exc}")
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
        if rows:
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
        print(f"[brain] Analytics API unavailable ({exc}); switching to YouTube v3 channel video ranking.")
    return _fetch_v3_channel_top_videos(creds, limit=limit)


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


def _call_groq_json(
    prompt: str,
    expected_chapters: int = 8,
    expected_words_per_chapter: int = 120,
    checkpoint_path: Path | None = None,
) -> dict[str, Any]:
    from groq_resilient import call_groq_complete_json, validate_story_plan

    sys_msg = (
        "You are a deeply respectful, authentic Hindu mythological & devotional storyteller. "
        "Stay strictly faithful to traditional Puranas, Valmiki Ramayana, Mahabharata, and Srimad Bhagavatam. "
        "Never distort scriptures, invent disrespectful plots, or include anything offensive to Hindu deities or devotees. "
        "Produce EVERY chapter completely at full word length without summarizing or truncating."
    )
    return call_groq_complete_json(
        sys_msg,
        prompt,
        lambda p: validate_story_plan(p, expected_chapters, expected_words_per_chapter),
        checkpoint_path=checkpoint_path,
        temperature=0.75,
        max_tokens=8192,
    )


def generate_story_plan(
    duration_minutes: int = 15,
    language: str = "en",
    custom_topic: str = "",
    checkpoint_path: Path | None = None,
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
- `title`: best primary SEO-optimized <= 75 chars.
- `title_variants`: list of 3 distinct clickable A/B title options (curiosity, devotional reverence, epic scale — each <= 80 chars).
- `thumb_text`: 2-4 punchy uppercase words for the thumbnail.
- `thumb_subtitle`: 3-6 words subtitle.
- `thumbnail_variants`: list of 3 dicts `[{'headline': '...', 'subhead': '...'}, ...]` for 3-way A/B thumbnail testing.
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
    plan = _call_groq_json(
        prompt,
        expected_chapters=num_chapters,
        expected_words_per_chapter=words_per_chapter,
        checkpoint_path=checkpoint_path,
    )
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
        checkpoint_path=out_path,
    )
    out_path.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[brain] Saved story plan ({len(plan.get('chapters', []))} chapters) -> {out_path}")


if __name__ == "__main__":
    main()
