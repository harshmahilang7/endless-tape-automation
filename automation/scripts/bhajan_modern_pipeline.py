"""Unified Modern Hinglish Devotional Pipeline (Wahi Abhimanyu / Wahi Karn 2K Style).

Orchestrates:
  1. Flow credit check with explicit threshold: `credits > 50` -> up to 2 `veo-lite` i2v clips;
     `credits <= 50` -> 0-credit `nano2` base images only (safe zero-retry mode; pass `--with-layers` on paid Google AI plans for `gflow image layers`).
  2. Clean watermark removal (reverse alpha-blend via watermark_remover.py) BEFORE layer/video use.
  3. Foreground subject RGBA layer merging from `gflow image layers` so giant `Impact` Hinglish
     display words float BEHIND the separated subject with true 2.5D Z-depth parallax.
  4. Word-gap split Faster-Whisper alignment to clean Hinglish lyrics (no Devanagari clutter).
  5. Kinetic Multi-Waypoint Zoom-In <-> Zoom-Out rendering via `assemble_modern_hinglish.py`.
"""

from __future__ import annotations

import argparse
import base64
import gc
import html
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent.parent
sys.path.insert(0, str(SCRIPTS_DIR))

from assemble_modern_hinglish import build_modern_video
from hd_image_gen import clean_youtube_description, generate_hd_image
from watermark_remover import remove_gemini_watermark_file

VIDEO_MIN_CREDITS = 50
DEFAULT_LOGO = REPO_ROOT / "assets" / "images" / "logo.png"

HANUMAN_APPROVED_SCENES: list[dict] = [
    {
        "id": "scene_01",
        "section": "Intro",
        "layout": "right",
        "hero_word": "VEER",
        "beat_shake": False,
        "want_video": False,
        "prompt": (
            "A sunrise over the Himalayas, low angle camera looking up at Shri Hanuman perched on a cliff, "
            "golden god-rays piercing volumetric mist, painterly Indian epic concept art, open misty sky on left for typography, "
            "16:9 cinematic frame, no text, no watermark"
        ),
    },
    {
        "id": "scene_02",
        "section": "Verse 1a",
        "layout": "left",
        "hero_word": "BHAKTI",
        "beat_shake": False,
        "want_video": False,
        "prompt": (
            "Close atmospheric side-profile of Shri Hanuman gripping a radiant golden Gada in misty mountain twilight, "
            "wind-swept saffron cloth flowing left, dark bokeh depth on right third, warm amber rim lighting, "
            "painterly cinema style, 16:9, no text, no watermark"
        ),
    },
    {
        "id": "scene_03",
        "section": "Chorus 1",
        "layout": "center",
        "hero_word": "BAJRANG",
        "beat_shake": False,
        "want_video": True,
        "prompt": (
            "Shri Hanuman leaping across a fiery battlefield, dynamic side view, backlit by orange flames, "
            "swirling mist and dust, painterly dramatic lighting, 16:9 cinematic frame, no text, no watermark"
        ),
        "video_prompt": (
            "Slow epic cinematic orbital push-in around leaping warrior silhouette, swirling warm amber embers "
            "and volumetric god-rays moving smoothly through rising battlefield mist, flowing saffron fabric in breeze, "
            "crisp 24fps cinema motion, no morphing, no text"
        ),
    },
    {
        "id": "scene_04",
        "section": "Verse 1b",
        "layout": "right",
        "hero_word": "SHAKTI",
        "beat_shake": False,
        "want_video": False,
        "prompt": (
            "Shri Hanuman meditating with glowing inner chest light amidst ancient stone pillars and swirling storm clouds, "
            "subject framed right with moody shadowed mist on left for Hinglish subtitles, painterly realism, 16:9, no text, no watermark"
        ),
    },
    {
        "id": "scene_05",
        "section": "Verse 2a",
        "layout": "right",
        "hero_word": "SANKATMOCHAN",
        "beat_shake": False,
        "want_video": False,
        "prompt": (
            "Shri Hanuman kneeling before a glowing Ram statue in a moonlit forest, soft god-rays filtering through trees, "
            "mist hovering on the ground, open shadowed forest depth on left, 16:9 cinematic frame, no text, no watermark"
        ),
    },
    {
        "id": "scene_06",
        "section": "Verse 2b",
        "layout": "center",
        "hero_word": "RAMDOOT",
        "beat_shake": False,
        "want_video": False,
        "prompt": (
            "Sweeping panoramic view of a sacred Himalayan river reflecting starry sky and glowing temple torches in fog, "
            "silhouette of Shri Hanuman on distant rocky archway, clean atmospheric depth blur, 16:9 cinematic frame, no text, no watermark"
        ),
    },
    {
        "id": "scene_07",
        "section": "Chorus 2",
        "layout": "center",
        "hero_word": "MAHAVEER",
        "beat_shake": False,
        "want_video": True,
        "prompt": (
            "Shri Hanuman standing on a mountain peak with a celestial aura, sweeping top-down shot, "
            "radiant god-rays emanating, thick mist enveloping the horizon, 16:9 cinematic frame, no text, no watermark"
        ),
        "video_prompt": (
            "Majestic slow pull-back aerial camera reveal from storm-kissed mountain summit silhouette, drifting golden clouds "
            "and volumetric light shafts sweeping across misty valley, subtle sacred breeze on flowing cape, "
            "smooth 24fps motion, no distortion, no text"
        ),
    },
    {
        "id": "scene_08",
        "section": "Outro",
        "layout": "left",
        "hero_word": "TEJ",
        "beat_shake": False,
        "want_video": False,
        "prompt": (
            "Peaceful twilight courtyard of an ancient stone Ram temple with glowing golden brass diyas and drifting incense smoke, "
            "calm silhouetted Hanuman devotee profile on left, open moody shadowed temple interior on right, "
            "single unified continuous wide-angle painting, no split screen, no diptych, no collage, 16:9, no text, no watermark"
        ),
    },
]


_COPYRIGHT_OR_CLICHE_BANS = (
    "t-series", "saregama", "gulshan kumar", "zee music", "sonotek",
    "hansraj raghuwanshi", "jubin nautiyal", "arijit singh", "b praak", "kailash kher",
    "tum prem ho", "o palanhare", "namo namo", "deva shree ganesha", "har har shambhu",
    "mera aapki kripa se", "achyutam keshavam", "ram siya ram", "bam lahiri",
    "raghupati raghav raja ram", "hanuman chalisa", "shiv tandav stotram",
)
_GENERIC_TITLE_PATTERNS = (
    "morning bhakti", "official hinglish lyrical 2k video", "devotional anthem",
    "subah ki divya shanti", "suno dil se", "modern devotional 2k master",
    "bhakti ki lehar", "nayi roshni", "sargam ki lehar",
)
_TITLE_STOPWORDS = {
    "the", "a", "an", "in", "of", "to", "for", "with", "and", "or", "on", "ki", "ke",
    "ka", "se", "me", "mein", "2k", "8", "hour", "hours", "ghante", "non", "stop",
    "nonstop", "stream", "endless", "tape", "bhajan", "bhakti", "song", "video", "lyrical",
}


def _norm_title_tokens(txt: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", (txt or "").lower())
    return [w for w in words if len(w) > 1 and w not in _TITLE_STOPWORDS]


def _jaccard_overlap(a: str, b: str) -> float:
    sa, sb = set(_norm_title_tokens(a)), set(_norm_title_tokens(b))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / float(min(len(sa), len(sb)))


def _collect_local_title_history(exclude_dir: Path) -> list[str]:
    titles: list[str] = []
    search_root = REPO_ROOT / "automation"
    ex_resolved = exclude_dir.resolve()
    for p in list(search_root.glob("**/song.json")) + list(search_root.glob("**/ab_variants*.json")):
        p_res = p.resolve()
        if p_res.is_relative_to(ex_resolved):
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            for key in ("title", "primary_title"):
                val = str(data.get(key, "") or "").strip()
                if val and val not in titles:
                    titles.append(val)
            for key in ("title_variants", "title_variants_8h"):
                for item in data.get(key) or []:
                    s = str(item).strip()
                    if s and s not in titles:
                        titles.append(s)
        except Exception:
            continue
    return titles[:40]


_DEITY_VISUAL_GUIDE: dict[str, tuple[str, tuple[str, ...]]] = {
    "ram": (
        "Lord Shri Ram (royal sapphire-azure complexion, golden crown mukut, bow Kodanda & quiver of arrows, saffron dhoti, Vaishnava tilak, full-bleed borderless canvas)",
        ("lord shiva", "mahadev", "trishul", "trident", "cobra", "serpent", "crescent moon", "damaru", "peacock feather", "bansuri flute", "elephant head", "mahabharat", "arjun", "kurukshetra", "chariot"),
    ),
    "hanuman": (
        "Lord Shri Hanuman (mighty Vanara hero with tail, radiant golden crown mukut, glowing golden Gada mace, sacred janeyu, full-bleed borderless canvas)",
        ("trishul", "trident", "cobra", "serpent", "crescent moon", "damaru", "peacock feather", "bansuri flute", "elephant head", "mahabharat", "arjun", "kurukshetra", "chariot"),
    ),
    "shiv": (
        "Lord Shiva Mahadev (ash-smeared Kailash ascetic, third eye, crescent moon on jata hair, golden trishul & damaru, sacred serpent, full-bleed borderless canvas)",
        ("bow and arrow", "kodanda", "peacock feather", "bansuri flute", "elephant head", "vanara tail", "mahabharat", "arjun", "chariot"),
    ),
    "krishna": (
        "Lord Shri Krishna (peacock feather mukut, bamboo bansuri flute, yellow pitambari silk, sapphire skin — NOT Shiva)",
        ("lord shiva", "mahadev", "trishul", "trident", "cobra", "crescent moon", "damaru", "bow and arrow", "elephant head"),
    ),
    "durga": (
        "Maa Durga Devi (radiant ten-armed Goddess in crimson & gold Banarasi silk seated atop majestic lion — female Devi portrait)",
        ("lord shiva", "hanuman", "trishul boy", "male ascetic", "elephant head", "vanara"),
    ),
    "ganesh": (
        "Lord Shri Ganesh (elephant-headed Vighnaharta deity, golden crown, modak sweet, red lotus silk, divine four arms)",
        ("lord shiva ascetic", "vanara tail", "bow kodanda"),
    ),
    "vishnu": (
        "Bhagwan Vishnu (royal azure four-armed form holding Sudarshana Chakra, golden conch Shankh, lotus & KAUMODAKI gada, Sheshnag)",
        ("crescent moon", "damaru", "trishul", "vanara tail", "peacock feather flute"),
    ),
    "lakshmi": (
        "Maa Lakshmi Devi (radiant golden Goddess seated on blooming pink lotus holding lotuses with overflowing gold coins)",
        ("lord shiva", "trishul", "male ascetic", "elephant head", "vanara"),
    ),
    "saraswati": (
        "Maa Saraswati Devi (serene Goddess in luminous white silk playing veena beside sacred white swan)",
        ("lord shiva", "trishul", "cobra", "damaru", "lion mount", "vanara"),
    ),
    "surya": (
        "Lord Surya Dev (radiant golden Sun God riding glowing seven-horse golden chariot amidst dawn rays)",
        ("crescent moon", "damaru", "cobra", "vanara", "elephant head"),
    ),
    "shani": (
        "Lord Shani Dev (majestic midnight-sapphire complexion deity with iron crown & halo — dignified cosmic justice aura)",
        ("peacock feather", "bansuri flute", "elephant head", "vanara"),
    ),
    "kartikeya": (
        "Lord Kartikeya Murugan (radiant warrior deity with peacock vahana and golden Vel spear)",
        ("crescent moon", "damaru", "elephant head", "vanara"),
    ),
}


def _deity_guide_for(deity: str) -> tuple[str, tuple[str, ...]]:
    dl = (deity or "").lower()
    for key, val in _DEITY_VISUAL_GUIDE.items():
        if key in dl:
            return val
    return (f"{deity} divine Indian spiritual portrait", ())


def _validate_modern_song_pack(
    pack: dict,
    recent_titles: list[str] | None = None,
    expected_deity: str = "",
) -> tuple[bool, str]:
    """Ensure automated Groq pack has complete original Hinglish lyrics, 8 unique scenes, and non-repetitive copyright-safe 3x A/B titles."""
    from groq_resilient import validate_hinglish_song_pack
    ok, msg = validate_hinglish_song_pack(pack, min_scenes=8)
    if not ok:
        return False, msg
    if not str(pack.get("audio_caption", "")).strip():
        return False, "missing audio_caption"

    tv1 = [str(x).strip() for x in (pack.get("title_variants") or []) if str(x).strip()]
    tv8 = [str(x).strip() for x in (pack.get("title_variants_8h") or []) if str(x).strip()]
    th1 = pack.get("thumbnail_variants") or []
    th8 = pack.get("thumbnail_variants_8h") or []
    if len(tv1) < 3 or len(th1) < 3:
        return False, "missing 3x single title/thumbnail variants"
    if len(tv8) < 3 or len(th8) < 3:
        return False, "missing 3x 8-hour title/thumbnail variants"

    all_text_check = " \n ".join([str(pack.get("title", "")), str(pack.get("lyrics", "")), str(pack.get("audio_caption", ""))] + tv1 + tv8).lower()
    for banned in _COPYRIGHT_OR_CLICHE_BANS:
        if banned in all_text_check:
            return False, f"copyright/banned reference '{banned}' detected; regenerate 100% original IP"

    _tutorial_re = re.compile(r"^(?:how\s+(?:to|this|these|you|we|my)|why\s+(?:this|you|we|every)|top\s+\d+|secret\s+to)\b")
    for single_fld in ("title", "reel_title"):
        s_val = str(pack.get(single_fld, "")).strip()
        if s_val and _tutorial_re.search(s_val.lower()):
            return False, f"{single_fld} looks like a 'How to / How This' blog headline instead of a devotional song title"

    for group_name, grp in (("single", tv1[:3]), ("8h", tv8[:3])):
        for idx, t in enumerate(grp):
            if len(t) < 28 or len(t) > 98:
                return False, f"{group_name} title_variants[{idx}] length {len(t)} outside 28..98 chars"
            t_low = t.lower()
            if _tutorial_re.search(t_low):
                return False, f"{group_name} title_variants[{idx}] uses banned 'How to / How This' style phrasing"
            for pat in _GENERIC_TITLE_PATTERNS:
                if t_low.startswith(pat) or pat in t_low:
                    return False, f"{group_name} title_variants[{idx}] uses generic cliche '{pat}'"

    raw_desc = str(pack.get("description", "")).replace("\\n", "\n")
    if "**" in raw_desc or re.search(r"(?m)(?<!\*)\*[^*\n]{2,40}\*(?!\*)", raw_desc):
        return False, "description contains Markdown **bold**/*italic* stars; use plain-text headings without asterisks"
    for bad_hdr in ("mood overview", "listening guide", "production credits", "why this track?"):
        if bad_hdr in raw_desc.lower():
            return False, f"description reuses banned boilerplate heading '{bad_hdr}'"
    non_empty_lines = [ln.strip() for ln in raw_desc.splitlines() if ln.strip()]
    if len(non_empty_lines) < 5:
        return False, f"description must have vertical multi-line formatting (>= 5 separate lines, got {len(non_empty_lines)})"
        for i in range(3):
            for j in range(i + 1, 3):
                if _jaccard_overlap(grp[i], grp[j]) >= 0.58:
                    return False, f"{group_name} A/B titles {i+1}&{j+1} too similar; need 3 distinct hooks"
                if grp[i].lower().split()[:3] == grp[j].lower().split()[:3]:
                    return False, f"{group_name} A/B titles {i+1}&{j+1} start identically; vary openings"

    heads1 = {str((x or {}).get("headline", "")).strip().upper() for x in th1[:3]}
    subs1 = {str((x or {}).get("subhead", "")).strip().lower() for x in th1[:3]}
    if len(heads1) < 2 or len(subs1) < 3:
        return False, "thumbnail_variants must have 3 unique hooks/headlines"
    for s in subs1:
        if any(p in s for p in _GENERIC_TITLE_PATTERNS):
            return False, f"thumbnail subhead uses generic cliche '{s}'"

    tags_list = [str(x).strip() for x in (pack.get("tags") or []) if str(x).strip()]
    if len(tags_list) < 16:
        return False, f"tags count {len(tags_list)} < 16 (need 22-26 rich devotional search tags)"

    if expected_deity:
        guide_str, wrong_tokens = _deity_guide_for(expected_deity)
        for idx_s, sc in enumerate(pack.get("scenes") or []):
            pr_low = str((sc or {}).get("prompt", "")).lower()
            for bad_tok in wrong_tokens:
                if bad_tok in pr_low:
                    return False, f"scene {idx_s + 1} drifted to wrong deity attribute '{bad_tok}' instead of {expected_deity} ({guide_str[:40]})"

    for prev in recent_titles or []:
        for cand in [str(pack.get("title", ""))] + tv1[:3]:
            if _jaccard_overlap(cand, prev) >= 0.62:
                return False, f"title '{cand[:45]}' too close to recent upload '{prev[:45]}'"
    return True, "ok"


def generate_groq_modern_song_pack(work_dir: Path, force_deity: str = "") -> dict:
    """Autonomous future-proof Groq planner: channel dedup + trends + Hindu calendar + original 100% copyright-safe Hinglish song + 3x unique A/B."""
    from groq_resilient import call_groq_complete_json
    from hindu_calendar import pick_todays_bhajan_spec

    recent_titles: list[str] = _collect_local_title_history(work_dir)
    trends_note = ""
    creds = None
    try:
        from brain_groq import _get_youtube_creds, fetch_recent_titles, fetch_top_winners, fetch_youtube_suggest
        creds = _get_youtube_creds()
        yt_recent = fetch_recent_titles(creds, limit=50) if creds else []
        for rt in yt_recent:
            if rt and rt not in recent_titles:
                recent_titles.append(rt)
    except Exception:
        pass

    # Avoid repeating the exact same deity back-to-back across recent channel uploads when not explicitly forced
    if recent_titles:
        print(f"[groq] Deduplicating against {len(recent_titles)} recent YouTube/local titles (latest: {recent_titles[0][:55]})", flush=True)
    if (work_dir / ".colab_synced").exists() and (work_dir / "song.json").exists() and (work_dir / "song.wav").exists():
        try:
            synced = json.loads((work_dir / "song.json").read_text(encoding="utf-8"))
            from groq_resilient import validate_hinglish_song_pack
            ok_sync, _ = validate_hinglish_song_pack(synced, min_scenes=8)
            if ok_sync:
                print(f"[groq] Keeping Colab audio-matched song.json -> {synced.get('deity', '?')} | {synced.get('title', '')[:60]}", flush=True)
                return synced
        except Exception:
            pass

    recent_deity_hits: list[str] = []
    if not force_deity.strip() and recent_titles:
        from hindu_calendar import ALL_HINDU_DEITIES
        for rt in recent_titles[:4]:
            rtl = rt.lower()
            for d_name in ALL_HINDU_DEITIES:
                short_tok = d_name.split()[-1].lower()
                if short_tok in rtl and d_name not in recent_deity_hits:
                    recent_deity_hits.append(d_name)

    spec = pick_todays_bhajan_spec(avoid_deities=recent_deity_hits, salt=len(recent_titles))
    deity = force_deity.strip() or spec["deity"]
    spec["deity"] = deity
    bpm = max(66, min(82, int(spec.get("bpm", 75))))
    spec["bpm"] = bpm
    tithi_label = str(spec.get("festival_or_tithi") or spec.get("tithi_label") or "")
    musical_style = str(spec.get("musical_style", "Classic Melodic Alap & Acoustic Tabla Bhajan"))
    instrumentation = str(spec.get("instrumentation", "serene vocal alap, bamboo bansuri, warm acoustic tabla, soft dholak, santoor, tanpura"))
    style_mood = str(spec.get("style_mood", "soulful devotion"))

    try:
        from brain_groq import fetch_top_winners, fetch_youtube_suggest
        winners = fetch_top_winners(creds, limit=5) if creds else []
        trends = fetch_youtube_suggest([f"{deity} soulful bhajan", f"{deity} original devotional", f"{deity} meditation 8 hour"])
        if winners or trends:
            trends_note = f"\nCHANNEL WINNERS: {json.dumps(winners[:3], ensure_ascii=False)}\nYOUTUBE SEARCH TRENDS: {json.dumps(trends[:8], ensure_ascii=False)}"
    except Exception:
        pass

    history_note = ""
    if recent_titles:
        history_note = f"\nRECENT PUBLISHED TITLES TO STRICTLY AVOID REPEATING OR IMITATING: {json.dumps(recent_titles[:25], ensure_ascii=False)}"

    sys_prompt = (
        "You are an acclaimed Indian devotional music composer and YouTube strategy director for 'Endless Tape'. "
        "Create a 100% ORIGINAL, COPYRIGHT-SAFE, FRESH Hinglish devotional release as a strict json object with ALL required keys:\n"
        "STRICT COPYRIGHT & ORIGINALITY MANDATE:\n"
        "- Invent a brand-new original coined Hinglish song name (2-4 poetic words, e.g. 'Pranay Naman', 'Vaayu Vega', 'Neelkanth Pukaar', 'Trishul Naad', 'Bansi Ka Jharna').\n"
        "- NEVER copy, remix, or reference existing copyrighted commercial bhajan titles, film songs, mantras used as song titles (NO 'Tum Prem Ho', 'Har Har Shambhu', 'Namo Namo', 'Hanuman Chalisa', 'Ram Siya Ram', 'O Palanhare', 'Mera Aapki Kripa Se'), OR artist/label names (T-Series, Saregama, Gulshan Kumar, Hansraj, Arijit, Jubin).\n"
        "- NEVER use dull repetitive clichés ('Morning Bhakti', 'Shri Ram Bhajan | Peaceful', 'Official Hinglish Lyrical 2K Video', 'Subah Ki Divya Shanti', 'Suno Dil Se', 'Sargam Ki Lehar', 'Nayi Roshni', 'Bhakti Ki Lehar', 'Dil Se', 'Har Junoon')—every song MUST invent completely fresh poetic imagery and vocabulary!\n"
        "- PACING & VOCAL CLARITY: Keep lyrics lyrical, unhurried, melodic (short singable 5-8 word lines meant for soulful classic Indian devotional playback / Sonu Nigam style alap singing, NEVER fast crowded rap lines!).\n"
        "REQUIRED JSON KEYS:\n"
        "0) `title`: your unique poetic original song title + emotional hook (40-85 chars, NEVER matching any recent title, NEVER starting with 'How to', 'How This', 'Why', or 'Top 5' blog phrasing!).\n"
        "1) `lyrics`: a SINGLE string with 14-16 brand-new original melodic Romanized Hinglish lines separated by real newline breaks and section tags [Intro], [Chorus], [Verse 1], [Instrumental], [Verse 2], [Chorus], [Outro] "
        "(>= 80 words, start [Intro] with a tender vocal alap/chant call, NEVER copied film lines, NEVER Devanagari script, NEVER crowded fast rap phrasing).\n"
        f"2) `audio_caption`: serene classic-meets-modern acoustic devotional studio production matching '{musical_style}' at {bpm} BPM ({style_mood}) featuring {instrumentation}—zero pop-rock drums, zero EDM, zero rap, zero artist names.\n"
        "3) `hero_words`: list of 4 distinct short UPPERCASE display words for scene 1, 3, 5, 7 (plus empty string '' or alternate words—never recycle generic 'BHAKTI/SHAKTI/TEJ/JYOTI').\n"
        "4) `scenes`: list of 8 visually distinct 16:9 dicts: {'id': 'scene_01'..'scene_08', 'section': str, 'layout': 'left'|'right'|'center', 'hero_word': str, "
        "'want_video': bool (exactly 2 chorus scenes true), 'beat_shake': false, "
        "'prompt': 'vivid high-detail cinematic Indian devotional digital painting of the target deity centered cleanly with full face, crown, glowing brass diyas, swirling incense smoke, sacred temple/nature background depth (Himalayan dawn, twilight river ghat, lotus lake, ancient carved sanctum, starry sanctum courtyard), never crop head/crown', "
        "'video_prompt': 'smooth slow camera pullback or gentle halo push-in keeping face framed, drifting embers/mist, smooth 24fps motion'}.\n"
        "   Make every one of the 8 scene prompts genuinely unique across location, color palette, camera distance, and lighting.\n"
        "5) `title_variants`: list of 3 COMPLETELY DIFFERENT high-CTR YouTube MUSIC titles (40-92 chars each; natural devotional SEO hooks like 'Pranay Naman | Serene Shri Ram Bhajan | Bansuri & Tabla' — NEVER start with 'How to', 'How This', 'Why This', or tutorial clickbait, and NEVER repeat the same sentence!).\n"
        "   `title_variants_8h`: list of 3 COMPLETELY DIFFERENT 8-hour YouTube stream titles explicitly containing '8 HOURS' / '8 HOUR' / '8 Ghante' (also NO 'How to / How This').\n"
        "   `reel_title`: 1 intriguing <90 char YouTube Shorts title with `#Shorts` and unique deity hook (NOT 'SONG OUT NOW | ...' and NOT 'How to...').\n"
        "6) `thumbnail_variants`: 3 distinct clickable dicts {'headline': 1-2 unique UPPERCASE power words tied specifically to TODAY'S coined story, 'subhead': intriguing 3-5 Hinglish hook words unique per card, 'pill': crisp 2-3 word badge (NO repetitive 'BHAKTI ANTHEM')}.\n"
        "   `thumbnail_variants_8h`: 3 distinct dicts {'headline': 1-2 unique UPPERCASE words, 'subhead': unique 8-Hour sleep/meditation hook, 'pill': '8 HOURS • DEEP SLEEP'|'8 HOURS • BRAHMA MUHURTA'|'8 GHANTE • AKHAND DHUN'}.\n"
        "7) `description` (1200-1800 chars, STRICT PLAIN TEXT — ZERO Markdown '**bold**' or '*italic*' asterisks, ZERO '# Heading' hashes! Format vertically across multiple clean sections separated by real blank lines (`\\n\\n`) and vertical bullet lines (`• Item`), NEVER compressed into one block! Include: fresh poetic opening paragraph, Hinglish/Hindi bhav-arth reflection, Panchang occasion note if relevant, vertical bullet list of acoustic instruments, and 8 fresh hashtags on the last line — DO NOT reuse 'Mood Overview / Listening Guide / Production Credits / Why This Track?') and `tags` (22-26 rich SEO tags blending Hinglish & English searches)."
    )
    tithi_note = f" Today's Panchang / Occasion: {tithi_label}." if tithi_label else ""
    user_prompt = f"Create today's fresh, 100% original, copyright-free '{musical_style}' release for {deity} ({spec['theme']}, {spec['vocal_style']}, {bpm} BPM, mood: {style_mood}).{tithi_note}{history_note}{trends_note}"
    pack = call_groq_complete_json(
        sys_prompt,
        user_prompt,
        lambda p: _validate_modern_song_pack(p, recent_titles=recent_titles, expected_deity=deity),
        checkpoint_path=work_dir / "song.json",
        temperature=0.86,
        max_tokens=8192,
    )
    merged = {**spec, **pack}
    merged["description"] = clean_youtube_description(merged.get("description", ""))
    (work_dir / "song.json").write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    return merged


def find_gflow_bin() -> str:
    """Locate the gflow CLI binary across local Windows venv or Linux CI PATH."""
    candidates = [
        REPO_ROOT / "gflow" / ".venv" / "Scripts" / "gflow.exe",
        REPO_ROOT / "gflow" / ".venv" / "bin" / "gflow",
    ]
    for cand in candidates:
        if cand.exists():
            return str(cand)
    return "gflow"


def _summarize_cli_error(stdout: str, stderr: str) -> str:
    """Extract clean readable ProblemDetails (`title`, `detail`, `remediation_hint`) from gflow JSON/stderr."""
    raw = ((stdout or "") + "\n" + (stderr or "")).strip()
    if not raw:
        return "unknown CLI error"
    parts: list[str] = []
    for line in raw.splitlines():
        s = line.strip()
        if not s.startswith("{"):
            continue
        try:
            obj = json.loads(s)
        except Exception:
            continue
        err = obj.get("error") if isinstance(obj.get("error"), dict) else obj
        if isinstance(err, dict):
            title = str(err.get("title") or obj.get("event") or "").strip()
            detail = str(err.get("detail") or err.get("message") or "").strip()
            hint = str(err.get("remediation_hint") or "").strip()
            na = str(err.get("next_action") or "").strip()
            if detail or title:
                seg = f"{title}: {detail}" if title and detail else (detail or title)
                if na:
                    seg += f" [next_action={na}]"
                if hint:
                    seg += f" | hint={hint[:180]}"
                if seg not in parts:
                    parts.append(seg)
    if parts:
        return " || ".join(parts)[-600:]
    return raw[-420:]


def _run_with_backoff(
    cmd: list[str],
    *,
    label: str,
    max_attempts: int = 4,
    base_wait_s: float = 20.0,
    max_wait_s: float = 120.0,
    abort_on_substrings: tuple[str, ...] = (),
    timeout: int | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Execute subprocess command with adaptive wait-and-retry so temporary limits never abort automation."""
    last_res: subprocess.CompletedProcess[str] | None = None
    run_env = env or _gflow_env()
    for attempt in range(1, max_attempts + 1):
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=run_env)
            last_res = res
            if res.returncode == 0:
                return res
            combined = (res.stdout or "") + "\n" + (res.stderr or "")
            if abort_on_substrings and any(tok in combined for tok in abort_on_substrings):
                return res
            err_tail = _summarize_cli_error(res.stdout or "", res.stderr or "")
        except Exception as exc:
            err_tail = str(exc)
            last_res = subprocess.CompletedProcess(cmd, 1, "", err_tail)
        if attempt < max_attempts:
            wait_s = min(max_wait_s, base_wait_s * (1.8 ** (attempt - 1)))
            print(f"[retry] {label} failed (attempt {attempt}/{max_attempts}): {err_tail} -> waiting {wait_s:.0f}s to resume...", flush=True)
            time.sleep(wait_s)
    return last_res if last_res is not None else subprocess.CompletedProcess(cmd, 1, "", "failed")


def _gflow_has_display() -> bool:
    """Return True when a desktop/Xvfb display is available for headed Chrome."""
    return sys.platform != "linux" or bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def _gflow_env() -> dict[str, str]:
    """Build gflow subprocess env favoring real headed Chrome + conservative pacing."""
    env = os.environ.copy()
    env.setdefault("GFLOW_CLI_WIRE_READS", "1")
    env.setdefault("GFLOW_CLI_JITTER_RANGE", "10-30")
    if _gflow_has_display():
        env["GFLOW_CLI_BROWSER_VISIBILITY"] = "headed"
    return env


def _gflow_vis_args() -> list[str]:
    return ["--browser-visibility", "headed"] if _gflow_has_display() else []


def _mark_gflow_waf_hit() -> None:
    """Signal workflow lock release to trigger 45m global anti-WAF cooldown."""
    marker = Path("/tmp/gflow_waf_hit")
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text("waf_403\n", encoding="utf-8")
    except Exception:
        pass


def _list_flow_profiles(gflow_bin: str) -> list[dict]:
    """Read authenticated Flow profiles using direct HTTP wire reads (zero Chrome launch)."""
    env = _gflow_env()
    try:
        res = subprocess.run([gflow_bin, "credits", "list", "--json"], capture_output=True, text=True, timeout=45, env=env)
        if res.returncode == 0 and res.stdout:
            data = json.loads(res.stdout)
            return list(data.get("profiles") or [])
    except Exception:
        pass
    return []


def resolve_flow_profile_and_credits(gflow_bin: str, profile: str) -> tuple[str, int]:
    """Return `(resolved_profile, credits)` with retry backoff; auto-falls back to first signed-in profile."""
    env = _gflow_env()
    last_err = ""
    for attempt in range(1, 4):
        try:
            res = subprocess.run([gflow_bin, "credits", "list", "--json"], capture_output=True, text=True, timeout=45, env=env)
            if res.returncode == 0 and res.stdout:
                data = json.loads(res.stdout)
                profs = data.get("profiles") or []
                for p in profs:
                    if p.get("profile") == profile:
                        return str(p.get("profile")), int(p.get("credits") or 0)
                if profs:
                    p0 = profs[0]
                    return str(p0.get("profile") or profile), int(p0.get("credits") or 0)
            last_err = (res.stderr or "")[-160:]
        except Exception as exc:
            last_err = str(exc)
        if attempt < 3:
            time.sleep(8.0 * attempt)
    print(f"[flow] Warning: credit query failed ({last_err}); assuming 0 credits.")
    return profile, 0


def _ensure_shared_flow_project(gflow_bin: str, profile: str, project_title: str) -> str:
    """Reuse an existing Flow project (zero network call); skip brittle project create calls."""
    try:
        lst = subprocess.run(
            [gflow_bin, "project", "list", "--profile", profile, "--limit", "5", "--json"],
            capture_output=True,
            text=True,
            timeout=20,
            env=_gflow_env(),
        )
        if lst.returncode == 0 and lst.stdout:
            ldata = json.loads(lst.stdout)
            projs = ldata.get("projects") or []
            for pr in projs:
                pid = str(pr.get("project_id") or "").strip()
                if pid:
                    print(f"[flow] Reusing existing Flow project ({pid}) for '{profile}'", flush=True)
                    return pid
    except Exception:
        pass
    return ""


def check_flow_credits(gflow_bin: str, profile: str) -> int:
    """Return available Google Flow credits for `profile` with retry backoff, or 0 on error."""
    _, cr = resolve_flow_profile_and_credits(gflow_bin, profile)
    return cr


def merge_foreground_layers(
    layers_dir: Path,
    out_fg_png: Path,
    clean_bg_png: Path | None = None,
) -> tuple[Path | None, list[str]]:
    """Strip Gemini watermarks from all RGBA layers, separate standalone transparent props, and merge subject foreground."""
    fg_candidates = sorted(layers_dir.glob("layer_*_fg*.png"))
    picked: list[tuple[Path, Image.Image, float]] = []
    for p in fg_candidates:
        # Clean Gemini corner star stamped by Flow image-layers API on RGBA outputs
        remove_gemini_watermark_file(p)
        arr = cv2.imread(str(p), cv2.IMREAD_UNCHANGED)
        if arr is None or arr.ndim != 3 or arr.shape[2] != 4:
            continue
        opaque_frac = float((arr[:, :, 3] > 20).mean())
        if 0.015 <= opaque_frac <= 0.72:
            picked.append((p, Image.open(p).convert("RGBA"), opaque_frac))
            print(f"    + layer keep {p.name} (opaque={opaque_frac:.3f})")
        else:
            print(f"    - layer skip {p.name} (opaque={opaque_frac:.3f})")

    if not picked:
        return None, []

    # Keep small <=16% standalone layers exclusively as independent floating props (no pixel duplication!)
    prop_set = {p for p, _, frac in picked if len(picked) >= 2 and frac <= 0.16}
    main_layers = [(p, im, frac) for p, im, frac in picked if p not in prop_set]
    if not main_layers:
        main_layers = picked
        prop_set = set()

    base = Image.new("RGBA", main_layers[0][1].size, (0, 0, 0, 0))
    for _, im, _ in main_layers:
        if im.size != base.size:
            im = im.resize(base.size, Image.Resampling.LANCZOS)
        base = Image.alpha_composite(base, im)

    # Seal any small isolated corner cutout/diamond artifact inside foreground bottom-right ROI
    if clean_bg_png and clean_bg_png.exists():
        rgba = np.array(base)
        h_f, w_f = rgba.shape[:2]
        bg_bgr = cv2.imread(str(clean_bg_png))
        if bg_bgr is not None:
            bg_rgb = cv2.cvtColor(cv2.resize(bg_bgr, (w_f, h_f)), cv2.COLOR_BGR2RGB)
            ry0, rx0 = max(0, h_f - 220), max(0, w_f - 260)
            roi_a = rgba[ry0:h_f, rx0:w_f, 3]
            closed_a = cv2.morphologyEx(roi_a, cv2.MORPH_CLOSE, np.ones((31, 31), np.uint8))
            hole_mask = (closed_a > 200) & (roi_a < 235)
            if hole_mask.any():
                rgba[ry0:h_f, rx0:w_f, :3][hole_mask] = bg_rgb[ry0:h_f, rx0:w_f][hole_mask]
                rgba[ry0:h_f, rx0:w_f, 3][hole_mask] = closed_a[hole_mask]
                base = Image.fromarray(rgba, mode="RGBA")

    out_fg_png.parent.mkdir(parents=True, exist_ok=True)
    base.save(out_fg_png)
    remove_gemini_watermark_file(out_fg_png)

    prop_paths = [str(p) for p in sorted(prop_set)]
    return out_fg_png, prop_paths


def split_whisper_chunks(whisper_json: Path, gap_threshold_s: float = 1.8) -> list[dict]:
    """Split Whisper segments at long instrumental pauses using word-level timestamps."""
    data = json.loads(whisper_json.read_text(encoding="utf-8"))
    chunks: list[dict] = []
    for seg in data.get("segments", []):
        words = seg.get("words") or []
        if not words:
            st, en = float(seg["start"]), float(seg["end"])
            if en - st >= 0.45:
                chunks.append({"start": round(st, 2), "end": round(en, 2), "heard": seg.get("text", "").strip()})
            continue

        cur_words = [words[0]]
        for nxt in words[1:]:
            if float(nxt["start"]) - float(cur_words[-1]["end"]) >= gap_threshold_s:
                st, en = float(cur_words[0]["start"]), float(cur_words[-1]["end"])
                if en - st >= 0.45:
                    chunks.append({
                        "start": round(st, 2),
                        "end": round(en, 2),
                        "heard": " ".join(w["word"] for w in cur_words).strip(),
                    })
                cur_words = [nxt]
            else:
                cur_words.append(nxt)

        st, en = float(cur_words[0]["start"]), float(cur_words[-1]["end"])
        if en - st >= 0.45:
            chunks.append({
                "start": round(st, 2),
                "end": round(en, 2),
                "heard": " ".join(w["word"] for w in cur_words).strip(),
            })

    # De-duplicate tiny immediate echoes
    cleaned: list[dict] = []
    for ch in chunks:
        if cleaned and ch["start"] - cleaned[-1]["end"] < 0.15 and ch["end"] - ch["start"] < 1.0:
            continue
        cleaned.append(ch)
    return cleaned


def _clean_hinglish_lines(raw_lyrics: str | list[str]) -> list[str]:
    lines = []
    rows = raw_lyrics if isinstance(raw_lyrics, list) else str(raw_lyrics or "").splitlines()
    for raw in rows:
        txt = re.sub(r"\[[^\]]+\]", "", str(raw)).strip().rstrip(",;:")
        if txt:
            lines.append(txt)
    return lines


def _load_groq_key() -> str:
    env_k = os.environ.get("GROQ_API_KEY", "").strip()
    if env_k:
        return env_k
    sec = REPO_ROOT / "config" / "secrets.json"
    if sec.exists():
        try:
            return str(json.loads(sec.read_text(encoding="utf-8")).get("GROQ_API_KEY", "")).strip()
        except Exception:
            pass
    return ""


_DEV_MAP = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "च": "ch", "छ": "chh", "ज": "j", "झ": "jh",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r", "ल": "l", "व": "v",
    "श": "sh", "ष": "sh", "स": "s", "ह": "h", "ळ": "l", "ड़": "d", "ढ़": "dh",
    "अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u", "ए": "e", "ऐ": "e", "ओ": "o", "औ": "o",
    "ं": "n", "ँ": "n", "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "े": "e", "ै": "e", "ो": "o", "ौ": "o",
}


def _phonetic_skel(text: str) -> str:
    """Reduce either Devanagari or Romanized Hinglish text to comparable consonant/vowel skeleton."""
    out: list[str] = []
    for ch in text.lower():
        if ch in _DEV_MAP:
            out.append(_DEV_MAP[ch])
        elif "a" <= ch <= "z":
            out.append(ch)
        elif ch in (" ", "\t"):
            out.append(" ")
    s = "".join(out)
    s = re.sub(r"[aeiou]+", "a", s)
    s = s.replace("w", "v").replace("q", "k").replace("z", "j").replace("ph", "f").replace("aa", "a")
    return re.sub(r"\s+", " ", s).strip()


def align_whisper_to_hinglish(
    whisper_json: Path,
    official_lyrics: str,
    out_events_json: Path,
) -> list[dict]:
    """Match word-gap-split Whisper chunks monotonically to official Hinglish lyric words via phonetic DP."""
    from difflib import SequenceMatcher

    chunks = split_whisper_chunks(whisper_json)
    clean_lines = _clean_hinglish_lines(official_lyrics)

    off_words: list[str] = []
    word_line_id: list[int] = []
    line_bounds: list[tuple[int, int]] = []
    for li, ln in enumerate(clean_lines):
        ws = ln.split()
        st_w = len(off_words)
        off_words.extend(ws)
        word_line_id.extend([li] * len(ws))
        line_bounds.append((st_w, len(off_words)))

    events: list[dict] = []
    cursor = 0
    n_off = len(off_words)

    for i, ch in enumerate(chunks):
        heard_words = [w for w in ch["heard"].split() if w]
        h_skel = _phonetic_skel(ch["heard"])
        target_wc = max(1, len(heard_words))

        best_score = -1.0
        best_span = (cursor, min(n_off, cursor + target_wc))
        start_min = max(0, cursor - 2) if i > 0 else 0
        start_max = min(n_off - 1, cursor + 14) if i > 0 else min(n_off - 1, 16)
        for st in range(start_min, start_max + 1):
            for length in range(max(1, target_wc - 2), min(n_off - st, target_wc + 5) + 1):
                cand = " ".join(off_words[st:st + length])
                score = SequenceMatcher(None, h_skel, _phonetic_skel(cand)).ratio()
                jump_pen = 0.012 * max(0, st - cursor)
                if st < cursor:
                    jump_pen += 0.05
                val = score - jump_pen
                if val > best_score:
                    best_score = val
                    best_span = (st, st + length)

        if best_score < 0.55 and cursor >= n_off - 6:
            for st in range(0, n_off):
                for length in range(max(1, target_wc - 1), min(n_off - st, target_wc + 4) + 1):
                    cand = " ".join(off_words[st:st + length])
                    score = SequenceMatcher(None, h_skel, _phonetic_skel(cand)).ratio()
                    if score > best_score:
                        best_score = score
                        best_span = (st, st + length)

        st_idx, en_idx = best_span
        prev_cursor = cursor
        cursor = en_idx

        # Display complete poetic phrase when Whisper clipped only the very last short word of a line
        if en_idx > st_idx:
            end_ln = word_line_id[en_idx - 1]
            ln_st, ln_en = line_bounds[end_ln]
            if en_idx == ln_en - 1 and (i + 1 >= len(chunks) or chunks[i + 1]["start"] - ch["end"] >= 0.4):
                en_idx = ln_en
                cursor = max(cursor, en_idx)
            # Include clipped leading word if no previous chunk claimed this line's start
            st_ln = word_line_id[st_idx]
            sln_st, _ = line_bounds[st_ln]
            if st_idx == sln_st + 1 and prev_cursor <= sln_st:
                st_idx = sln_st

        matched_txt = " ".join(off_words[st_idx:en_idx]).strip().rstrip(",;:")
        nxt_start = chunks[i + 1]["start"] - 0.08 if i + 1 < len(chunks) else ch["end"] + 0.5
        events.append({
            "start": round(max(0.0, ch["start"] - 0.08), 2),
            "end": round(min(nxt_start, ch["end"] + 0.22), 2),
            "text": matched_txt or ch["heard"],
        })

    out_events_json.write_text(json.dumps(events, ensure_ascii=False, indent=2), encoding="utf-8")
    return events


_REMBG_SESS = None


def _extract_local_foreground_rgba(clean_png: Path, out_fg_png: Path) -> Path | None:
    """Zero-credit local RGBA foreground cutout (rembg u2net -> OpenCV GrabCut fallback) for 2.5D Z-depth parallax."""
    global _REMBG_SESS
    fg_im: Image.Image | None = None
    try:
        from rembg import new_session, remove  # type: ignore

        if _REMBG_SESS is None:
            _REMBG_SESS = new_session("u2net")
        raw_pil = Image.open(clean_png).convert("RGBA")
        cut_pil = remove(raw_pil, session=_REMBG_SESS)
        if cut_pil is not None and cut_pil.mode == "RGBA":
            fg_im = cut_pil
    except Exception:
        fg_im = None

    if fg_im is None:
        try:
            from layout_analyzer import compute_scene_maps

            bgr = cv2.imread(str(clean_png))
            if bgr is not None:
                h, w = bgr.shape[:2]
                small_w, small_h = min(480, w), max(120, int(round(min(480, w) * (h / max(1, w)))))
                sbgr = cv2.resize(bgr, (small_w, small_h), interpolation=cv2.INTER_AREA)
                fg_occ, _, _, _ = compute_scene_maps(sbgr, None)
                sal_s = cv2.resize(fg_occ, (small_w, small_h), interpolation=cv2.INTER_LINEAR)
                gc_mask = np.full((small_h, small_w), cv2.GC_PR_BGD, dtype=np.uint8)
                gc_mask[sal_s < 0.22] = cv2.GC_BGD
                gc_mask[sal_s > 0.45] = cv2.GC_PR_FGD
                gc_mask[sal_s > 0.64] = cv2.GC_FGD
                if (gc_mask == cv2.GC_FGD).sum() >= 25 and (gc_mask == cv2.GC_BGD).sum() >= 25:
                    bgd_m = np.zeros((1, 65), np.float64)
                    fgd_m = np.zeros((1, 65), np.float64)
                    cv2.grabCut(sbgr, gc_mask, None, bgd_m, fgd_m, 4, cv2.GC_INIT_WITH_MASK)
                    fg_bin = np.where((gc_mask == cv2.GC_FGD) | (gc_mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
                    fg_full = cv2.resize(fg_bin, (w, h), interpolation=cv2.INTER_LINEAR)
                    fg_full = cv2.GaussianBlur(fg_full, (13, 13), 0)
                    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                    rgba = np.dstack([rgb, fg_full])
                    fg_im = Image.fromarray(rgba, mode="RGBA")
        except Exception:
            fg_im = None

    if fg_im is None:
        return None
    arr = np.array(fg_im)
    alpha = arr[:, :, 3]
    # Clean stray faint edge dust & feather smoothly so hero text behind deity never shows dark fringes
    alpha = np.where(alpha < 18, 0, alpha).astype(np.uint8)
    alpha = cv2.GaussianBlur(alpha, (5, 5), 0)
    opaque_frac = float((alpha > 24).mean())
    if not (0.04 <= opaque_frac <= 0.72):
        return None
    # Reject scattered architectural/tree/cloud grabs (only accept cohesive deity/hero silhouettes!)
    n_lbl, _, stats, _ = cv2.connectedComponentsWithStats((alpha > 64).astype(np.uint8), connectivity=8)
    if n_lbl <= 1:
        return None
    areas = sorted((int(stats[cid, cv2.CC_STAT_AREA]) for cid in range(1, n_lbl)), reverse=True)
    total_fg_px = sum(areas)
    if total_fg_px < 0.04 * arr.shape[0] * arr.shape[1]:
        return None
    if areas[0] / max(1, total_fg_px) < 0.52:
        return None
    arr[:, :, 3] = alpha
    out_fg_png.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(arr, mode="RGBA").save(out_fg_png)
    remove_gemini_watermark_file(out_fg_png)
    return out_fg_png


def _try_upscale_video_1080p(gflow_bin: str, json_stdout: str, profile: str, project_id: str, clip_mp4: Path) -> None:
    """Download credit-free 1080p enhanced Veo clip whenever Flow returns a media_id."""
    try:
        payload = json.loads(json_stdout)
        media_id = str(payload.get("media_id") or "").strip()
        if not media_id:
            return
        up_dir = clip_mp4.parent / "_upscale_1080p"
        up_dir.mkdir(parents=True, exist_ok=True)
        cmd = [
            gflow_bin, "video", "upscale", media_id,
            "--scale", "1080p",
            "--profile", profile,
            *_gflow_vis_args(),
            "--out", str(up_dir),
            "--json",
        ]
        if project_id:
            cmd.extend(["--project", project_id])
        time.sleep(random.uniform(5.0, 9.0))
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=240, env=_gflow_env())
        if res.returncode == 0 and res.stdout:
            up_data = json.loads(res.stdout)
            up_path = Path(str(up_data.get("path") or ""))
            if up_path.exists() and up_path.stat().st_size >= 150_000:
                import shutil

                shutil.move(str(up_path), str(clip_mp4))
                print(f"[veo-1080p] Upscaled {clip_mp4.name} -> crisp 1080p ({clip_mp4.stat().st_size // 1024} KB)", flush=True)
    except Exception as exc:
        print(f"[veo-1080p] Kept base resolution for {clip_mp4.name} ({exc})", flush=True)


def _try_upscale_image_2k(gflow_bin: str, json_stdout: str, profile: str, project_id: str, target_png: Path) -> bool:
    """Upgrade a 1K Flow PNG to native Flow 2K (~2752x1536, 0 credits) via `gflow image upscale --scale 2k`."""
    try:
        payload = json.loads(json_stdout)
        imgs = payload.get("images") or []
        if not imgs:
            return False
        media_id = str(imgs[0].get("media_name") or "").strip()
        eff_pid = str(payload.get("project_id") or project_id or "").strip()
        if not media_id:
            return False
        up_dir = target_png.parent / "_upscale_2k"
        up_dir.mkdir(parents=True, exist_ok=True)
        cmd = [
            gflow_bin, "image", "upscale", media_id,
            "--scale", "2k",
            "--profile", profile,
            *_gflow_vis_args(),
            "--out", str(up_dir),
            "--json",
        ]
        if eff_pid:
            cmd.extend(["--project", eff_pid])
        pause_s = random.uniform(16.0, 24.0)
        print(f"[flow-2k] Anti-WAF wait {pause_s:.1f}s before 2K upscale ({target_png.name})...", flush=True)
        time.sleep(pause_s)
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=240, env=_gflow_env())
        combined = (res.stdout or "") + "\n" + (res.stderr or "")
        if res.returncode == 10 or any(tok in combined for tok in ("account-safety", "WafRejectionError", "PUBLIC_ERROR_UNUSUAL_ACTIVITY", "UpscaleUnavailableError")):
            if res.returncode == 10 or any(tok in combined for tok in ("account-safety", "WafRejectionError", "PUBLIC_ERROR_UNUSUAL_ACTIVITY")):
                _mark_gflow_waf_hit()
            print(f"[flow-2k] Skipping upscale on {target_png.name} (Flow limit guard; local Lanczos4 2K stays crisp).", flush=True)
            return False
        if res.returncode == 0 and res.stdout:
            up_data = json.loads(res.stdout)
            up_path = Path(str(up_data.get("local_path") or up_data.get("path") or ""))
            if up_path.exists() and up_path.stat().st_size >= 150_000:
                import shutil

                shutil.move(str(up_path), str(target_png))
                print(f"[flow-2k] Upscaled {target_png.name} -> native Flow 2K ({target_png.stat().st_size // 1024} KB)", flush=True)
                return True
    except Exception as exc:
        print(f"[flow-2k] Kept 1K base for {target_png.name} ({exc}); Lanczos4 2K handles scaling.", flush=True)
    return False


def _center_crop_16_9_hd(img: Image.Image, target_w: int = 1920, target_h: int = 1080) -> Image.Image:
    """Center-crop any PIL Image to clean 16:9 widescreen RGB."""
    rgb = img.convert("RGB")
    target_ratio = target_w / target_h
    w, h = rgb.size
    if w / max(1, h) < target_ratio:
        new_h = max(1, int(w / target_ratio))
        top = (h - new_h) // 2
        rgb = rgb.crop((0, top, w, top + new_h))
    else:
        new_w = max(1, int(h * target_ratio))
        left = (w - new_w) // 2
        rgb = rgb.crop((left, 0, left + new_w, h))
    return rgb.resize((target_w, target_h), Image.Resampling.LANCZOS)


def _synthesize_scene_variant(existing_pngs: list[Path], out_png: Path, variant_idx: int) -> bool:
    """Create a distinct cinematic re-framing variant from already-generated fresh scenes when free image APIs throttle."""
    from PIL import ImageEnhance, ImageOps

    if not existing_pngs:
        return False
    src = existing_pngs[variant_idx % len(existing_pngs)]
    im = Image.open(src).convert("RGB")
    w, h = im.size
    if variant_idx % 2 == 0:
        im = ImageOps.mirror(im)
    # Tight dramatic crop shifted left/center/right so each scene keeps distinct camera composition
    crop_frac = 0.80 - 0.04 * (variant_idx % 3)
    cw, ch = max(640, int(w * crop_frac)), max(360, int(h * crop_frac))
    shift_mode = variant_idx % 3
    left = 0 if shift_mode == 0 else (w - cw) if shift_mode == 1 else (w - cw) // 2
    top = max(0, (h - ch) // 3)
    im = im.crop((left, top, min(w, left + cw), min(h, top + ch))).resize((1920, 1080), Image.Resampling.LANCZOS)
    im = ImageEnhance.Color(im).enhance(1.06 if variant_idx % 2 == 0 else 0.95)
    im = ImageEnhance.Contrast(im).enhance(1.05)
    im.save(out_png)
    print(f"[fallback] Synthesized distinct 2K camera-reframed variant {out_png.name} from {src.name}", flush=True)
    return True


def _build_devotional_prop_rgba(props_dir: Path, scene_idx: int) -> list[str]:
    """Create crisp transparent RGBA atmospheric prop overlays (diya embers / petals / soft rays) for genuine multi-layer parallax."""
    props_dir.mkdir(parents=True, exist_ok=True)
    out_p = props_dir / f"scene_{scene_idx + 1:02d}_embers.png"
    if not out_p.exists() or out_p.stat().st_size < 4_000:
        w, h = 1920, 1080
        rng = random.Random(700 + scene_idx * 37)
        rgba = np.zeros((h, w, 4), dtype=np.uint8)
        styles = [
            ((255, 198, 92), (255, 140, 42)),   # Golden diya sparks
            ((255, 224, 150), (240, 195, 255)), # Celestial lotus & twilight motes
            ((192, 236, 255), (255, 215, 130)), # Cool moonlight & temple flame
        ]
        c1, c2 = styles[scene_idx % len(styles)]
        for k in range(28):
            # Place subtle glowing bokeh embers gently along margins/bottom corners so faces never get blocked
            side_x = rng.randint(40, int(w * 0.24)) if (k % 2 == 0) else rng.randint(int(w * 0.76), w - 40)
            pos_y = rng.randint(int(h * 0.25), h - 45)
            rad = rng.randint(6, 24)
            col = c1 if k % 3 != 0 else c2
            cv2.circle(rgba, (side_x, pos_y), rad, (*col[::-1], rng.randint(70, 145)), -1)
            cv2.circle(rgba, (side_x, pos_y), max(2, rad // 3), (255, 252, 235, rng.randint(140, 210)), -1)
        # Soft bokeh blur on RGB + Alpha for crisp airy temple glow
        rgba[:, :, :3] = cv2.GaussianBlur(rgba[:, :, :3], (19, 19), 0)
        rgba[:, :, 3] = cv2.GaussianBlur(rgba[:, :, 3], (25, 25), 0)
        Image.fromarray(rgba, mode="RGBA").save(out_p)
    return [str(out_p)]


def _generate_fallback_scene_image(
    prompt: str,
    out_png: Path,
    fallback_state: dict | None = None,
    raw_dir: Path | None = None,
    variant_idx: int = 0,
) -> bool:
    """Generate clean 2K/HD 16:9 image via Z-Image-Turbo -> Cloudflare FLUX.2 -> Qwen-Image-2512 -> NIM -> legacy."""
    st = fallback_state if fallback_state is not None else {}
    if generate_hd_image(
        prompt,
        out_png,
        aspect="16:9",
        prefer_2k=(variant_idx in (0, 2, 5)),
        state=st,
        seed_offset=variant_idx,
    ):
        return True
    if raw_dir is not None:
        fresh = sorted(p for p in raw_dir.glob("scene_*.png") if p.exists() and p != out_png and p.stat().st_size >= 50_000)
        if _synthesize_scene_variant(fresh, out_png, variant_idx):
            return True
    return False


def generate_visual_pack(
    work_dir: Path,
    gflow_bin: str,
    profile: str,
    scenes_spec: list[dict],
    allow_video: bool,
    max_video_clips: int = 2,
    images_only: bool = False,
    allow_layers: bool = False,
    use_gflow: bool = False,
) -> list[dict]:
    """Generate high-res 2K/HD scenes (API-first via Z-Image-Turbo / Cloudflare FLUX.2 / Qwen; gflow only if use_gflow=True)."""
    raw_dir = work_dir / "scenes_raw"
    clean_dir = work_dir / "scenes_clean"
    layers_root = work_dir / "scenes_layers"
    vid_dir = work_dir / "scenes_video"
    for d in (raw_dir, clean_dir, layers_root, vid_dir):
        d.mkdir(parents=True, exist_ok=True)

    manifest: list[dict] = []
    vid_count = 0
    layers_enabled = allow_layers and use_gflow
    active_profile = profile
    tried_profiles: set[str] = {profile}
    all_profiles = [str(p.get("profile")) for p in _list_flow_profiles(gflow_bin) if p.get("profile")] if use_gflow else []
    shared_pid = _ensure_shared_flow_project(gflow_bin, active_profile, f"EndlessTape-{work_dir.name}") if use_gflow else ""
    waf_tokens = ("account-safety", "WafRejectionError", "PUBLIC_ERROR_UNUSUAL_ACTIVITY")
    reauth_tokens = ('"next_action": "reauth"', '"next_action":"reauth"', "auth-expired", "auth-missing", "flow-account-chooser", "Confirm it's you")
    abort_tokens = waf_tokens + reauth_tokens
    flow_blocked = not use_gflow
    fallback_state: dict = {}

    for idx_sc, sc in enumerate(scenes_spec):
        sid = sc["id"]
        raw_png = raw_dir / f"{sid}.png"
        clean_png = clean_dir / f"{sid}_clean.png"
        used_fallback_img = False

        if not raw_png.exists() or raw_png.stat().st_size < 50_000:
            if flow_blocked:
                used_fallback_img = _generate_fallback_scene_image(
                    sc["prompt"], raw_png, fallback_state=fallback_state, raw_dir=raw_dir, variant_idx=idx_sc
                )
                if not used_fallback_img:
                    raise RuntimeError(f"Fallback image generation failed on {sid} while Flow was unavailable.")
            else:
                if idx_sc > 0:
                    pause_s = random.uniform(18.0, 26.0)
                    print(f"[nano2] Anti-WAF pacing sleep {pause_s:.1f}s before {sid}...", flush=True)
                    time.sleep(pause_s)
                print(f"[nano2] Generating {sid} (0 credits, profile={active_profile})...", flush=True)
                while True:
                    t2i_cmd = [
                        gflow_bin, "image", "t2i",
                        "--profile", active_profile,
                        "--model", "nano2",
                        "--aspect", "16:9",
                        *_gflow_vis_args(),
                        "--out-file", str(raw_png),
                        "--json",
                    ]
                    if shared_pid:
                        t2i_cmd.extend(["--project", shared_pid])
                    t2i_cmd.append(sc["prompt"])
                    res = _run_with_backoff(
                        t2i_cmd,
                        label=f"nano2 {sid}",
                        max_attempts=3,
                        base_wait_s=25.0,
                        abort_on_substrings=abort_tokens,
                    )
                    combined_err = (res.stdout or "") + "\n" + (res.stderr or "")
                    hit_waf = res.returncode == 10 or any(tok in combined_err for tok in waf_tokens)
                    hit_reauth = any(tok in combined_err for tok in reauth_tokens)
                    if hit_waf:
                        _mark_gflow_waf_hit()
                    err_summary = _summarize_cli_error(res.stdout or "", res.stderr or "")
                    if res.returncode == 0 and raw_png.exists() and raw_png.stat().st_size >= 50_000:
                        if idx_sc in (0, 2, 5) and res.stdout and not Path("/tmp/gflow_waf_hit").exists():
                            # Upscale top 3 hero/thumbnail scenes natively to Flow 2K (~2752x1536, 0 credits) while keeping total requests <= 11
                            _try_upscale_image_2k(gflow_bin, res.stdout, active_profile, shared_pid, raw_png)
                        if not raw_png.exists():
                            continue
                        im_chk = cv2.imread(str(raw_png))
                        if im_chk is not None:
                            print(f"[nano2] {sid} downloaded -> {im_chk.shape[1]}x{im_chk.shape[0]}px ({raw_png.stat().st_size // 1024} KB)", flush=True)
                        break
                    if hit_waf or hit_reauth:
                        print(f"[flow] Non-retryable Flow stop on {sid}: {err_summary}", flush=True)
                        if not hit_waf:
                            alt = next((pr for pr in all_profiles if pr not in tried_profiles), None)
                            if alt:
                                print(f"[flow] Rotating cleanly to alternate profile '{alt}'...", flush=True)
                                tried_profiles.add(alt)
                                active_profile = alt
                                shared_pid = _ensure_shared_flow_project(gflow_bin, active_profile, f"EndlessTape-{work_dir.name}")
                                time.sleep(5.0)
                                continue
                    print(
                        f"[flow] Flow unavailable on {sid} ({err_summary}); switching to clean fallback (CF/SDXL/Pollinations)...",
                        flush=True,
                    )
                    flow_blocked = True
                    allow_video = False
                    used_fallback_img = _generate_fallback_scene_image(
                        sc["prompt"], raw_png, fallback_state=fallback_state, raw_dir=raw_dir, variant_idx=idx_sc
                    )
                    if not used_fallback_img:
                        raise RuntimeError(f"Google Flow failed ({err_summary}) and visual fallback failed on {sid}.")
                    break

        if not clean_png.exists() or clean_png.stat().st_size < 50_000:
            if used_fallback_img:
                shutil.copyfile(raw_png, clean_png)
            else:
                print(f"[watermark] Stripping Gemini watermark -> {clean_png.name}")
                remove_gemini_watermark_file(raw_png, clean_png)

        entry = {
            "id": sid,
            "type": "image",
            "bg_path": str(clean_png),
            "fg_path": None,
            "prop_paths": [],
            "hero_word": sc["hero_word"],
            "layout": sc.get("layout", "center"),
            "beat_shake": bool(sc.get("beat_shake", False)),
        }

        if images_only:
            manifest.append(entry)
            continue

        if allow_video and sc.get("want_video") and vid_count < max_video_clips:
            clip_mp4 = vid_dir / f"{sid}_veo.mp4"
            if not clip_mp4.exists() or clip_mp4.stat().st_size < 100_000:
                print(f"[veo-lite] Generating i2v clip {sid} (credits > {VIDEO_MIN_CREDITS})...", flush=True)
                i2v_cmd = [
                    gflow_bin, "video", "i2v",
                    "-i", str(clean_png),
                    sc["video_prompt"],
                    "--model", "veo-lite",
                    "--aspect", "16:9",
                    "--profile", active_profile,
                    "--max-credits", "15",
                    *_gflow_vis_args(),
                    "--out-file", str(clip_mp4),
                    "--json",
                ]
                if shared_pid:
                    i2v_cmd.extend(["--project", shared_pid])
                res = _run_with_backoff(
                    i2v_cmd,
                    label=f"veo-lite i2v {sid}",
                    max_attempts=2,
                    base_wait_s=25.0,
                    abort_on_substrings=("UploadConsentRequiredError", "flow-upload-consent-dialog", *waf_tokens),
                )
                combined_err = (res.stdout or "") + "\n" + (res.stderr or "")
                if res.returncode == 10 or any(tok in combined_err for tok in waf_tokens):
                    _mark_gflow_waf_hit()
                    flow_blocked = True
                elif res.returncode != 0 and (
                    "UploadConsentRequiredError" in combined_err or "flow-upload-consent-dialog" in combined_err
                ):
                    print(f"[veo-lite] i2v needs 1-time browser consent on '{active_profile}'; running t2v veo-lite automatically (credits > {VIDEO_MIN_CREDITS})...", flush=True)
                    t2v_prompt = f"{sc['prompt']}. {sc['video_prompt']}"
                    t2v_cmd = [
                        gflow_bin, "video", "t2v",
                        t2v_prompt,
                        "--model", "veo-lite",
                        "--aspect", "16:9",
                        "--profile", active_profile,
                        "--max-credits", "15",
                        *_gflow_vis_args(),
                        "--out-file", str(clip_mp4),
                        "--json",
                    ]
                    if shared_pid:
                        t2v_cmd.extend(["--project", shared_pid])
                    res = _run_with_backoff(
                        t2v_cmd,
                        label=f"veo-lite t2v {sid}",
                        max_attempts=2,
                        base_wait_s=25.0,
                        abort_on_substrings=waf_tokens,
                    )
                elif res.returncode != 0:
                    print(f"[veo-lite] Warning: {sid} failed ({combined_err[-240:]}); falling back cleanly to 2.5D cutout layers.")
                if res.returncode == 0 and res.stdout:
                    _try_upscale_video_1080p(gflow_bin, res.stdout, active_profile, shared_pid, clip_mp4)
            if clip_mp4.exists() and clip_mp4.stat().st_size >= 100_000:
                entry["type"] = "video"
                entry["bg_path"] = str(clip_mp4)
                vid_count += 1
                manifest.append(entry)
                continue

        # Optional Flow paid layer separation, followed ALWAYS by local 0-credit transparent RGBA cutout for 2.5D depth
        sc_layer_dir = layers_root / sid
        merged_fg = layers_root / f"{sid}_fg.png"
        existing_raw_layers = list(sc_layer_dir.glob("layer_*_fg*.png")) if sc_layer_dir.exists() else []
        if layers_enabled and not existing_raw_layers:
            print(f"[layers] Separating foreground RGBA for {sid}...", flush=True)
            layer_res = _run_with_backoff(
                [
                    gflow_bin, "image", "layers", str(clean_png),
                    "--profile", active_profile,
                    *_gflow_vis_args(),
                    "--out-dir", str(sc_layer_dir),
                    "--json",
                ],
                label=f"gflow layers {sid}",
                max_attempts=2,
                base_wait_s=15.0,
                abort_on_substrings=("configuration", "paid", "Upgrade", "eligibility", *waf_tokens),
            )
            layer_err = (layer_res.stdout or "") + "\n" + (layer_res.stderr or "")
            if layer_res.returncode != 0 and any(tok in layer_err for tok in ("configuration", "paid", "Upgrade", "eligibility", *waf_tokens)):
                print("[layers] Flow paid layer extraction skipped; using local 0-credit transparent RGBA cutout.", flush=True)
                layers_enabled = False
            existing_raw_layers = list(sc_layer_dir.glob("layer_*_fg*.png")) if sc_layer_dir.exists() else []
        if existing_raw_layers:
            fg_out, prop_paths = merge_foreground_layers(sc_layer_dir, merged_fg, clean_png)
            if fg_out and fg_out.exists():
                entry["type"] = "layered"
                entry["fg_path"] = str(fg_out)
                entry["prop_paths"] = prop_paths
                entry["is_single_image_cutout"] = False
        if entry["fg_path"] is None:
            local_fg = _extract_local_foreground_rgba(clean_png, merged_fg)
            if local_fg and local_fg.exists():
                entry["type"] = "layered"
                entry["fg_path"] = str(local_fg)
                entry["prop_paths"] = _build_devotional_prop_rgba(layers_root / "props", idx_sc)
                entry["is_single_image_cutout"] = False
                print(f"[2.5d-rgba] Layered BG + transparent cutout {local_fg.name} + parallax embers", flush=True)

        manifest.append(entry)

    return manifest


def build_8h_stream(single_mp4: Path, out_8h_mp4: Path, target_seconds: int = 28800) -> Path:
    """Zero-reencode FFmpeg stream-copy loop of 2K bhajan master into an 8-hour (28800s) 2K stream."""
    dur = float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(single_mp4)],
        text=True,
    ).strip())
    loops = max(1, int(target_seconds // max(1.0, dur)) + 1)
    out_8h_mp4.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-y", "-stream_loop", str(loops), "-i", str(single_mp4),
            "-t", str(target_seconds), "-c", "copy", "-movflags", "+faststart", str(out_8h_mp4),
        ],
        check=True,
    )
    return out_8h_mp4


def build_promo_reel_9x16(
    single_mp4: Path,
    out_reel_mp4: Path,
    song_title: str,
    deity: str,
    logo_path: Path | None,
    encoder: str = "libx264",
    start_sec: float = 18.0,
    dur_sec: float = 36.0,
) -> Path:
    """Create a 1080x1920 vertical YouTube Short / Reel highlight crop with 'OUT NOW / WATCH FULL VIDEO' CTA."""
    from playwright.sync_api import sync_playwright
    import base64

    dur = float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(single_mp4)],
        text=True,
    ).strip())
    clip_dur = min(dur_sec, max(12.0, dur - 2.0))
    clip_start = min(start_sec, max(0.0, dur - clip_dur - 1.0))

    overlay_png = out_reel_mp4.with_suffix(".overlay.png")
    logo_uri = ""
    if logo_path and logo_path.exists():
        b64 = base64.b64encode(logo_path.read_bytes()).decode("ascii")
        logo_uri = f'<img class="logo" src="data:image/png;base64,{b64}" />'

    from layout_analyzer import get_brand_font_face_css

    brand_css = get_brand_font_face_css()
    reel_styles = [
        ("NEW BHAKTI • 2K", "linear-gradient(90deg, #B71C1C, #FF3D00)", "linear-gradient(180deg, #FFFFFF 0%, #FFE082 50%, #FF4500 100%)", "WATCH FULL BHAJAN ▶ LINK IN DESC"),
        ("SOULFUL SERIES • 2K", "linear-gradient(90deg, #1E1B4B, #4338CA)", "linear-gradient(180deg, #FFFFFF 0%, #E0E7FF 52%, #818CF8 100%)", "LISTEN COMPLETE SONG ▶ LINK ABOVE"),
        ("ACOUSTIC AARTI • 2K", "linear-gradient(90deg, #064E3B, #059669)", "linear-gradient(180deg, #FFFDF5 0%, #A7F3D0 52%, #10B981 100%)", "PLAY FULL VERSION ▶ DESCRIPTION"),
        ("DIVINE MELODY • 2K", "linear-gradient(90deg, #831843, #DB2777)", "linear-gradient(180deg, #FFFFFF 0%, #FBCFE8 52%, #F472B6 100%)", "FULL 2K EXPERIENCE ▶ LINK IN DESC"),
    ]
    r_pill, r_pill_bg, r_grad, r_cta = reel_styles[sum(ord(c) for c in song_title) % len(reel_styles)]
    safe_title = html.escape(song_title[:42])
    safe_deity = html.escape(deity.upper())
    html_doc = f"""<!doctype html><html><head><meta charset="utf-8"><style>
    {brand_css}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{ width: 1080px; height: 1920px; background: transparent; position: relative; overflow: hidden; }}
    .top-box {{ position: absolute; top: 135px; left: 60px; right: 60px; text-align: center; }}
    .pill {{
      display: inline-block; padding: 14px 36px; border-radius: 50px;
      background: {r_pill_bg};
      border: 2px solid #FFE082; box-shadow: 0 0 28px rgba(255,140,40,0.45);
      font-family: 'ETImpact', 'Impact', 'ETBold', 'Arial Black', sans-serif; font-weight: 900; font-size: 40px; letter-spacing: 3px; color: #FFF;
    }}
    .hero {{
      margin-top: 26px; font-family: 'ETImpact', 'Impact', 'Anton', 'Arial Black', sans-serif; font-weight: 900; font-size: 108px;
      line-height: 0.96; letter-spacing: 3px;
      background: {r_grad};
      -webkit-background-clip: text; -webkit-text-fill-color: transparent;
      filter: drop-shadow(0 4px 6px rgba(0,0,0,0.94));
    }}
    .bot-box {{ position: absolute; bottom: 165px; left: 64px; right: 64px; text-align: center; }}
    .sub {{
      font-family: 'ETBold', 'Montserrat', 'Lato', 'Segoe UI', sans-serif; font-weight: 800; font-size: 42px; letter-spacing: 0.4px; color: #FFFDF7;
      text-shadow: 0 2px 8px rgba(0,0,0,0.95);
    }}
    .cta {{
      display: inline-block; margin-top: 24px; padding: 18px 42px; border-radius: 16px; white-space: nowrap;
      background: linear-gradient(90deg, #FFE082, #FF8F00); color: #1A0800;
      font-family: 'ETImpact', 'Impact', 'ETBold', 'Arial Black', sans-serif; font-weight: 900; font-size: 42px; letter-spacing: 2px;
      box-shadow: 0 8px 26px rgba(0,0,0,0.75);
    }}
    .logo {{ position: absolute; top: 56px; right: 56px; width: 112px; height: 112px; filter: drop-shadow(0 4px 12px rgba(0,0,0,0.85)); }}
    </style></head><body>
      {logo_uri}
      <div class="top-box"><div class="pill">{r_pill}</div><div class="hero">{safe_deity}</div></div>
      <div class="bot-box"><div class="sub">{safe_title}</div><div class="cta">{r_cta}</div></div>
    </body></html>"""

    with sync_playwright() as p:
        browser = None
        for ch in ("chrome", "msedge", None):
            try:
                browser = p.chromium.launch(headless=True, channel=ch) if ch else p.chromium.launch(headless=True)
                break
            except Exception:
                browser = None
        if browser is None:
            raise RuntimeError("No Chromium found for 9:16 reel overlay.")
        page = browser.new_page(viewport={"width": 1080, "height": 1920}, device_scale_factor=1)
        page.set_content(html_doc, wait_until="load")
        page.screenshot(path=str(overlay_png), omit_background=True)
        browser.close()

    out_reel_mp4.parent.mkdir(parents=True, exist_ok=True)
    vcodec = ["-c:v", "h264_nvenc", "-preset", "p5", "-cq", "17"] if encoder == "h264_nvenc" else ["-c:v", "libx264", "-preset", "faster", "-crf", "17"]
    fade_out_st = max(0.5, clip_dur - 0.8)
    # Softly blur top/bottom 9:16 ambient backdrop so baked-in 16:9 lyrics never collide behind Reel headline/CTA
    filt = (
        "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=28:8,eq=brightness=-0.24[bg];"
        "[0:v]scale=1080:-2[fg];"
        "[bg][fg]overlay=0:(H-h)/2[comp];"
        "[comp][1:v]overlay=0:0,format=yuv420p[vout];"
        f"[0:a]afade=t=in:st=0:d=0.6,afade=t=out:st={fade_out_st:.2f}:d=0.8[aout]"
    )
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-ss", f"{clip_start:.2f}", "-t", f"{clip_dur:.2f}", "-i", str(single_mp4),
            "-i", str(overlay_png),
            "-filter_complex", filt,
            "-map", "[vout]", "-map", "[aout]",
            *vcodec, "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out_reel_mp4),
        ],
        check=True,
    )
    overlay_png.unlink(missing_ok=True)
    return out_reel_mp4


def build_community_post_kit(
    work_dir: Path,
    song_meta: dict,
    ab1: dict,
    ab8: dict,
    upload_state: dict,
) -> Path:
    """Write ready-to-publish YouTube Community Post copy, links, poll idea & thumbnail bundle."""
    deity = song_meta.get("deity", "Shri Hanuman")
    title = song_meta.get("title", f"{deity} Anthem")
    single_url = (upload_state.get("single") or {}).get("url") or "<SCHEDULED_FULL_2K_SONG_URL>"
    stream_url = (upload_state.get("stream_8h") or {}).get("url") or "<SCHEDULED_8H_STREAM_URL>"
    reel_url = (upload_state.get("reel") or {}).get("url") or "<SCHEDULED_REEL_SHORT_URL>"
    thumb_best = (ab1.get("thumbnails") or [""])[0]
    thumb_alt = (ab1.get("thumbnails") or ["", ""])[1] if len(ab1.get("thumbnails") or []) > 1 else thumb_best

    out_shot = work_dir / "community_screenshot.jpg"
    video_cands = sorted(work_dir.glob("*_2k.mp4"))
    if video_cands and not out_shot.exists():
        try:
            subprocess.run(
                [
                    "ffmpeg", "-y", "-ss", "32", "-i", str(video_cands[0]),
                    "-frames:v", "1", "-q:v", "2", str(out_shot),
                ],
                capture_output=True,
                timeout=30,
            )
        except Exception:
            pass

    post_text = clean_youtube_description(
        f"NEW 2K BHAKTI RELEASE: {title} ({deity})\n\n"
        f"Experience gentle classic bansuri, velvety tabla-dholak rhythm & peaceful 2K devotional visuals.\n\n"
        f"Watch Full 2K Song: {single_url}\n"
        f"8-Hour Sleep & Meditation Stream: {stream_url}\n"
        f"Highlight Short: {reel_url}\n\n"
        f"Kaunsi line aapko sabse zyada sukoon de gayi? Comments mein zaroor batayein.\n"
        f"#{deity.replace(' ', '')} #EndlessTape #Bhakti #IndianDevotional #2KBhajan"
    )
    kit = {
        "deity": deity,
        "title": title,
        "community_post_text": post_text,
        "poll_question": f"Which {deity} mood do you want next on Endless Tape?",
        "poll_options": [
            "Morning Raga & Bansuri Alap",
            "8-Hour Deep Sleep Acoustic Dhun",
            "Evening Aarti & Santoor Bhajan",
        ],
        "recommended_screenshot": str(out_shot) if out_shot.exists() else thumb_best,
        "recommended_thumbnail": thumb_best,
        "alternate_thumbnail": thumb_alt,
        "links": {"single_2k": single_url, "stream_8h": stream_url, "promo_reel": reel_url},
        "api_limitation": "YouTube Data API v3 does not expose a Community Posts creation endpoint; ready post text, video frame screenshot, and thumbnail assets are staged here.",
    }
    (work_dir / "community_post.txt").write_text(post_text, encoding="utf-8")
    kit_path = work_dir / "community_post_kit.json"
    kit_path.write_text(json.dumps(kit, ensure_ascii=False, indent=2), encoding="utf-8")

    webhook = os.environ.get("COMMUNITY_WEBHOOK_URL") or os.environ.get("SHEET_WEBHOOK_URL")
    if webhook:
        try:
            req = urllib.request.Request(
                webhook,
                data=json.dumps(kit, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            urllib.request.urlopen(req, timeout=10)
        except Exception as exc:
            print(f"[community] Webhook post skipped ({exc})")
    return kit_path


def _normalize_scenes_spec(song_meta: dict) -> list[dict]:
    """Use dynamic Groq `scenes` from song.json & craft vivid, clean visual prompts for 2K generation."""
    deity = str(song_meta.get("deity", "Shri Hanuman")).strip()
    guide_str, _ = _deity_guide_for(deity)
    raw_scenes = song_meta.get("scenes")
    hero_words = song_meta.get("hero_words") or ["BHAKTI", "SHAKTI", "TEJ", "VEER", "PRAN", "AMRIT", "JYOTI", "NAMAN"]
    if isinstance(raw_scenes, list) and len(raw_scenes) >= 8:
        if all(isinstance(s, dict) and s.get("prompt") for s in raw_scenes):
            norm = []
            for i, s in enumerate(raw_scenes[:8]):
                base_p = str(s["prompt"]).strip()
                # Strip any negative-clause prompt junk generated by older templates
                base_p = re.sub(r"\([^)]*(?:no actors|watermark|tiny distant|typography)[^)]*\)", "", base_p, flags=re.I).strip(" ,;-")
                if deity.split()[-1].lower() not in base_p.lower():
                    base_p = f"{guide_str} in a dramatic scenic environment: {base_p}"
                layout = str(s.get("layout", "left"))
                if layout == "right":
                    base_p += ", divine figure framed cleanly on the right against serene shadowed atmospheric sky and distant glowing temple silhouettes on the left"
                elif layout == "left":
                    base_p += ", divine figure framed on the left against deep twilight golden temple horizon and softly lit drifting incense on the right"
                else:
                    base_p += ", luminous wide 16:9 composition with rich architectural depth, shimmering light rays, and intricate surface textures"
                norm.append({
                    "id": s.get("id", f"scene_{i + 1:02d}"),
                    "section": s.get("section", f"Scene {i + 1}"),
                    "layout": layout,
                    "hero_word": (str(s.get("hero_word") or hero_words[i % len(hero_words)]).upper() if i in (0, 2, 4, 6) else ""),
                    "beat_shake": False,
                    "want_video": bool(s.get("want_video", i in (2, 6))),
                    "prompt": base_p,
                    "video_prompt": str(s.get("video_prompt", "Slow smooth orbital push-in through drifting mist and warm light rays, 24fps")),
                })
            return norm
    return HANUMAN_APPROVED_SCENES


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Modern 2K Hinglish Kinetic Bhajan Pipeline.")
    parser.add_argument("--work-dir", default=r"D:\ENDLESS_TAPE\automation\work\final_bhajan_prod")
    parser.add_argument("--profile", default="iamkavyanairr")
    parser.add_argument("--encoder", choices=["auto", "h264_nvenc", "libx264"], default="auto")
    parser.add_argument("--out-mp4", default="")
    parser.add_argument("--stage", choices=["all", "align", "images", "motion", "render"], default="all")
    parser.add_argument("--auto-groq", action="store_true", help="Let Groq generate/resume complete song.json + 8 scenes + A/B packs")
    parser.add_argument("--deity", default="", help="Optional deity override when --auto-groq is set")
    parser.add_argument("--build-8h", action="store_true", help="Also assemble 8-hour (28800s) 2K stream MP4")
    parser.add_argument("--build-reel", action="store_true", help="Also assemble 9:16 vertical promotional Reel / YouTube Short")
    parser.add_argument("--with-layers", action="store_true", help="Enable paid-plan gflow image layers RGBA extraction (off by default to avoid retries on nano2)")
    parser.add_argument("--use-gflow", action="store_true", help="Opt into Google Flow browser session before API 2K generators (off by default)")
    parser.add_argument("--upload", action="store_true", help="Upload Single, Promo Short & 8-Hour videos to YouTube")
    parser.add_argument("--initial-privacy", choices=["private", "public"], default="private", help="Initial YouTube privacy status (private = copyright-safe queue for publish_and_link.yml)")
    args = parser.parse_args()

    work_dir = Path(args.work_dir)
    song_json = work_dir / "song.json"
    wav_path = work_dir / "song.wav"
    whisper_json = work_dir / "whisper_raw.json"
    events_json = work_dir / "hinglish_events.json"
    manifest_json = work_dir / "scenes_manifest.json"

    if args.auto_groq:
        song_meta = generate_groq_modern_song_pack(work_dir, force_deity=args.deity)
    else:
        if not song_json.exists():
            raise FileNotFoundError(f"Missing {song_json} (pass --auto-groq to generate via Groq)")
        song_meta = json.loads(song_json.read_text(encoding="utf-8"))

    if not wav_path.exists() or not whisper_json.exists():
        raise FileNotFoundError(f"Required audio/transcript missing in {work_dir} (need song.wav, whisper_raw.json)")

    scenes_spec = _normalize_scenes_spec(song_meta)
    gflow_bin = find_gflow_bin()

    if args.stage in ("all", "align"):
        lyric_events = align_whisper_to_hinglish(whisper_json, song_meta["lyrics"], events_json)
        print(f"[pipeline] Synced {len(lyric_events)} clean Hinglish lyric cards -> {events_json.name}")
        for idx, ev in enumerate(lyric_events):
            print(f"  L{idx:02d} [{ev['start']:6.2f} -> {ev['end']:6.2f}] {ev['text']}")
        if args.stage == "align":
            return

    if args.stage == "images":
        active_prof = args.profile
        if args.use_gflow:
            active_prof, _ = resolve_flow_profile_and_credits(gflow_bin, args.profile)
        generate_visual_pack(
            work_dir=work_dir,
            gflow_bin=gflow_bin,
            profile=active_prof,
            scenes_spec=scenes_spec,
            allow_video=False,
            images_only=True,
            use_gflow=args.use_gflow,
        )
        print("[pipeline] Stage 'images' complete.")
        return

    if args.stage in ("all", "motion"):
        active_prof, allow_video = args.profile, False
        if args.use_gflow:
            active_prof, credits = resolve_flow_profile_and_credits(gflow_bin, args.profile)
            allow_video = credits > VIDEO_MIN_CREDITS
            print(f"[pipeline] Profile='{active_prof}' credits={credits} | threshold>{VIDEO_MIN_CREDITS} -> video={'ENABLED (veo-lite 1080p)' if allow_video else 'DISABLED'}")
        else:
            print("[pipeline] API-first 2K visual engine active (Z-Image-Turbo 2K -> Cloudflare FLUX.2 -> Qwen-Image-2512).", flush=True)
        manifest = generate_visual_pack(
            work_dir=work_dir,
            gflow_bin=gflow_bin,
            profile=active_prof,
            scenes_spec=scenes_spec,
            allow_video=allow_video,
            max_video_clips=2,
            images_only=False,
            allow_layers=args.with_layers,
            use_gflow=args.use_gflow,
        )
        manifest_json.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        gc.collect()
        if args.stage == "motion":
            print("[pipeline] Stage 'motion' complete.")
            return

    manifest = json.loads(manifest_json.read_text(encoding="utf-8"))
    if not events_json.exists():
        lyric_events = align_whisper_to_hinglish(whisper_json, song_meta["lyrics"], events_json)
    else:
        lyric_events = json.loads(events_json.read_text(encoding="utf-8"))

    enc = args.encoder
    if enc == "auto":
        try:
            encoders_out = subprocess.check_output(["ffmpeg", "-encoders"], text=True, stderr=subprocess.DEVNULL)
            enc = "h264_nvenc" if "h264_nvenc" in encoders_out else "libx264"
        except Exception:
            enc = "libx264"

    title_slug = re.sub(r"[^a-z0-9]+", "_", str(song_meta.get("title", "modern_bhajan")).lower()).strip("_")[:48] or "modern_bhajan"
    out_mp4 = Path(args.out_mp4) if args.out_mp4 else (work_dir / f"{title_slug}_2k.mp4")
    build_modern_video(
        scenes_manifest=manifest,
        audio_path=wav_path,
        lyric_events=lyric_events,
        logo_path=DEFAULT_LOGO,
        out_mp4=out_mp4,
        encoder=enc,
    )
    print(f"[pipeline] SUCCESS -> {out_mp4} ({out_mp4.stat().st_size // 1_048_576} MB)")
    gc.collect()

    try:
        from ab_thumbnails import build_ab_package
        deity = song_meta.get("deity", "Shri Hanuman")
        base_title = song_meta.get("title", f"{deity} Devotional Anthem")
        title_variants_1 = song_meta.get("title_variants") or [
            f"{base_title} | Official Hinglish Lyrical 2K Video | Endless Tape",
            f"{deity.upper()} | {base_title} (Modern 2.5D Bhakti) | Endless Tape",
            f"DEVOTIONAL ANTHEM | {base_title} | 2K Studio Master",
        ]
        thumb_specs_1 = song_meta.get("thumbnail_variants") or [
            {"headline": manifest[0].get("hero_word", "VEER"), "subhead": "Official 2K Hinglish Lyrical Anthem"},
            {"headline": manifest[2].get("hero_word", "BAJRANG") if len(manifest) > 2 else "SHAKTI", "subhead": base_title},
            {"headline": manifest[4].get("hero_word", "BHAKTI") if len(manifest) > 4 else "BHAKTI", "subhead": "Modern Devotional 2K Master"},
        ]
        title_variants_8h = song_meta.get("title_variants_8h") or [
            f"8 HOURS {base_title} | Non-Stop 2K Peaceful Bhakti Stream | Endless Tape",
            f"8 HOUR {deity} Bhajan | Deep Sleep & Morning Meditation 2K | Endless Tape",
            f"8 Ghante Non-Stop {deity} Bhakti | 2K Study & Puja Stream | Endless Tape",
        ]
        thumb_specs_8h = song_meta.get("thumbnail_variants_8h") or [
            {"headline": manifest[5].get("hero_word", "AKHAND") if len(manifest) > 5 else "AKHAND", "subhead": f"8 Hour Non-Stop {deity} Bhakti", "pill": "8 HOURS • 2K STREAM"},
            {"headline": manifest[3].get("hero_word", "SHAKTI") if len(manifest) > 3 else "SHAKTI", "subhead": "8 Hour Deep Meditation & Peaceful Chant", "pill": "8 HOURS NON-STOP 2K"},
            {"headline": manifest[6].get("hero_word", "MAHAVEER") if len(manifest) > 6 else "TEJ", "subhead": "8 Ghante Akhand Bhakti • Sleep & Puja", "pill": "8 HOURS | 2K ULTRA HD"},
        ]

        # Build dynamic thumbnail visual cards from whatever scenes exist (automatically analyzed by layout_analyzer!)
        layers_root = work_dir / "scenes_layers"
        clean_dir = work_dir / "scenes_clean"
        if (layers_root / "scene_03_fg.png").exists():
            remove_gemini_watermark_file(layers_root / "scene_03_fg.png")

        def _thumb_card(si_idx: int) -> dict:
            m = manifest[min(si_idx, len(manifest) - 1)]
            sid = m["id"]
            bg_clean = clean_dir / f"{sid}_clean.png"
            fg_c = layers_root / f"{sid}_fg.png"
            return {
                "bg_path": str(bg_clean if bg_clean.exists() else m["bg_path"]),
                "fg_path": str(fg_c) if fg_c.exists() else None,
            }

        item_p1 = [_thumb_card(0), _thumb_card(2), _thumb_card(5)]
        item_8h = [_thumb_card(5), _thumb_card(2), _thumb_card(0)]
        ab1 = build_ab_package(work_dir, item_p1, title_variants_1, thumb_specs_1, logo_path=DEFAULT_LOGO, is_8h=False)
        ab8 = build_ab_package(work_dir, item_8h, title_variants_8h, thumb_specs_8h, logo_path=DEFAULT_LOGO, is_8h=True)
        print(f"[pipeline] Single Pack: {len(ab1['thumbnails'])} thumbnails -> ab_variants.json | 8H Pack: {len(ab8['thumbnails'])} thumbnails -> ab_variants_8h.json")
    except Exception as exc:
        print(f"[pipeline] Warning: A/B thumbnail pack skipped: {exc}")

    if args.build_8h:
        out_8h = work_dir / f"{out_mp4.stem}_8h.mp4"
        build_8h_stream(out_mp4, out_8h, target_seconds=28800)
        print(f"[pipeline] 8-Hour 2K stream ready -> {out_8h} ({out_8h.stat().st_size // 1_048_576} MB)")
        gc.collect()

    out_reel = work_dir / f"{out_mp4.stem}_reel_9x16.mp4"
    if args.build_reel or args.build_8h:
        build_promo_reel_9x16(
            out_mp4,
            out_reel,
            song_title=song_meta.get("title", "Jai Hanuman"),
            deity=song_meta.get("deity", "Shri Hanuman"),
            logo_path=DEFAULT_LOGO,
            encoder=enc,
        )
        print(f"[pipeline] Promo 9:16 Reel / Short ready -> {out_reel} ({out_reel.stat().st_size // 1_048_576} MB)")
        gc.collect()

    upload_state_path = work_dir / "upload_state.json"
    upload_state: dict = json.loads(upload_state_path.read_text(encoding="utf-8")) if upload_state_path.exists() else {}

    if args.upload and os.environ.get("YT_REFRESH_TOKEN"):
        yt_up = SCRIPTS_DIR / "youtube_upload.py"
        ab1 = json.loads((work_dir / "ab_variants.json").read_text(encoding="utf-8"))
        ab8_path = work_dir / "ab_variants_8h.json"
        ab8 = json.loads(ab8_path.read_text(encoding="utf-8")) if ab8_path.exists() else {}
        tags_csv = ",".join(song_meta.get("tags") or [song_meta.get("deity", "Bhajan"), "Endless Tape", "Bhakti", "2K"])
        deity_name = str(song_meta.get("deity", "Bhajan")).strip()
        single_pls = f"{deity_name} Bhajans | Endless Tape,Endless Tape Bhakti Podcast"
        stream_8h_pls = "8 Hours Non-Stop Bhakti Streams,Endless Tape Bhakti Podcast"
        reel_pls = "Endless Tape Bhakti Shorts"

        clean_single_desc = clean_youtube_description(song_meta.get("description", ab1["primary_title"]))
        init_privacy = getattr(args, "initial_privacy", "private")
        can_manage_yt = True
        if init_privacy == "private":
            try:
                from youtube_upload import check_youtube_manage_scope

                can_manage_yt = check_youtube_manage_scope()
            except Exception:
                can_manage_yt = True
            if not can_manage_yt:
                print(
                    "[upload] Current YT_REFRESH_TOKEN has upload-only scope (no full youtube manage scope); "
                    "using private copyright-soak publishAt timers (Single +6h, Short +8h, 8H +48h) so nothing gets stuck in private.",
                    flush=True,
                )

        if init_privacy == "private" and can_manage_yt:
            priv_flags_single = ["--privacy", "private", "--schedule-private"]
            priv_flags_8h = ["--privacy", "private", "--schedule-private"]
            priv_flags_reel = ["--privacy", "private", "--schedule-private"]
        elif init_privacy == "private":
            priv_flags_single = ["--privacy", "private", "--delay-hours", "6"]
            priv_flags_8h = ["--privacy", "private", "--delay-hours", "48"]
            priv_flags_reel = ["--privacy", "private", "--delay-hours", "8"]
        else:
            priv_flags_single = ["--privacy", "public"]
            priv_flags_8h = ["--privacy", "private", "--delay-hours", "96"]
            priv_flags_reel = ["--privacy", "private", "--delay-hours", "50"]

        if not (upload_state.get("single") or {}).get("video_id"):
            s_out = work_dir / "up_single.json"
            res = _run_with_backoff(
                [
                    sys.executable, str(yt_up),
                    "--video", str(out_mp4),
                    "--title", ab1["primary_title"],
                    "--description", clean_single_desc,
                    "--tags", tags_csv,
                    "--thumbnail", ab1["thumbnails"][0],
                    "--playlists", single_pls,
                    "--deity", deity_name,
                    "--video-kind", "single",
                    "--out-json", str(s_out),
                    *priv_flags_single,
                ],
                label=f"upload Single 2K ({init_privacy})",
                max_attempts=4,
                base_wait_s=25.0,
            )
            if res.returncode != 0 or not s_out.exists():
                raise RuntimeError(f"Single upload failed after retries: {(res.stderr or '')[-240:]}")
            if res.stdout:
                print(res.stdout.strip(), flush=True)
            upload_state["single"] = json.loads(s_out.read_text(encoding="utf-8"))
            upload_state_path.write_text(json.dumps(upload_state, indent=2), encoding="utf-8")

        single_url = (upload_state.get("single") or {}).get("url", "")
        out_8h = work_dir / f"{out_mp4.stem}_8h.mp4"
        if out_8h.exists() and not (upload_state.get("stream_8h") or {}).get("video_id"):
            s8_out = work_dir / "up_8h.json"
            desc_8h = clean_youtube_description(
                f"8 HOURS NON-STOP 2K STREAM | {ab8.get('primary_title', '')}\n\n"
                f"Watch Full 2K Song NOW: {single_url}\n\n"
                + clean_single_desc
            )
            res = _run_with_backoff(
                [
                    sys.executable, str(yt_up),
                    "--video", str(out_8h),
                    "--title", ab8.get("primary_title", f"8 HOURS {out_mp4.stem}"),
                    "--description", desc_8h[:5000],
                    "--tags", tags_csv,
                    "--thumbnail", (ab8.get("thumbnails") or [ab1["thumbnails"][0]])[0],
                    "--playlists", stream_8h_pls,
                    "--deity", deity_name,
                    "--video-kind", "8h",
                    "--out-json", str(s8_out),
                    *priv_flags_8h,
                ],
                label="upload 8H Stream (private)",
                max_attempts=4,
                base_wait_s=30.0,
            )
            if res.returncode == 0 and s8_out.exists():
                if res.stdout:
                    print(res.stdout.strip(), flush=True)
                upload_state["stream_8h"] = json.loads(s8_out.read_text(encoding="utf-8"))
                upload_state_path.write_text(json.dumps(upload_state, indent=2), encoding="utf-8")
            else:
                print(f"[pipeline] WARNING: 8H Stream upload did not complete (rc={res.returncode}): {(res.stderr or '')[-240:]}", flush=True)

        studio_state = os.environ.get("YT_STUDIO_STATE_PATH", "/tmp/yt_studio_state.json")
        if out_reel.exists() and not (upload_state.get("reel") or {}).get("video_id"):
            sr_out = work_dir / "up_reel.json"
            reel_title = str(song_meta.get("reel_title") or "").strip()
            if not reel_title:
                alt_hook = (ab1.get("title_variants") or [song_meta.get("title", "Bhakti")])[min(1, max(0, len(ab1.get("title_variants") or []) - 1))]
                reel_title = f"{alt_hook.split('|')[0].strip()} | {deity_name} #Shorts"
            if "#shorts" not in reel_title.lower():
                reel_title = f"{reel_title[:90].strip()} #Shorts"
            reel_desc = clean_youtube_description(
                f"Watch Full 2K Video: {single_url}\n"
                f"8-Hour Bhakti Stream: {(upload_state.get('stream_8h') or {}).get('url', '')}\n\n"
                "Full 2K song link is also connected in Related Video on this Short.\n\n"
                + f"#Shorts #{song_meta.get('deity', 'Bhakti').replace(' ', '')} #EndlessTape #Bhakti #2KBhajan"
            )
            res = _run_with_backoff(
                [
                    sys.executable, str(yt_up),
                    "--video", str(out_reel),
                    "--title", reel_title[:100],
                    "--description", reel_desc[:5000],
                    "--tags", tags_csv + ",Shorts",
                    "--thumbnail", ab1["thumbnails"][0],
                    "--playlists", reel_pls,
                    "--deity", deity_name,
                    "--video-kind", "short",
                    "--out-json", str(sr_out),
                    *priv_flags_reel,
                ],
                label="upload Promo Reel Short (private)",
                max_attempts=4,
                base_wait_s=20.0,
            )
            if res.returncode == 0 and sr_out.exists():
                if res.stdout:
                    print(res.stdout.strip(), flush=True)
                upload_state["reel"] = json.loads(sr_out.read_text(encoding="utf-8"))
                upload_state_path.write_text(json.dumps(upload_state, indent=2), encoding="utf-8")
            else:
                print(f"[pipeline] WARNING: Promo Reel upload did not complete (rc={res.returncode}): {(res.stderr or '')[-240:]}", flush=True)

    ab1_d = json.loads((work_dir / "ab_variants.json").read_text(encoding="utf-8")) if (work_dir / "ab_variants.json").exists() else {}
    ab8_d = json.loads((work_dir / "ab_variants_8h.json").read_text(encoding="utf-8")) if (work_dir / "ab_variants_8h.json").exists() else {}
    kit_p = build_community_post_kit(work_dir, song_meta, ab1_d, ab8_d, upload_state)
    print(f"[pipeline] Community Post Kit ready -> {kit_p} & community_post.txt")

    if args.upload and any((upload_state.get(k) or {}).get("video_id") for k in ("single", "stream_8h", "reel")):
        _enqueue_release_for_publishing(work_dir, song_meta, ab1_d, ab8_d, upload_state, kit_p)

    studio_state = os.environ.get("YT_STUDIO_STATE_PATH", "/tmp/yt_studio_state.json")
    studio_script = SCRIPTS_DIR / "youtube_studio_ab.py"
    init_privacy = getattr(args, "initial_privacy", "private")
    if args.upload and init_privacy == "public" and studio_script.exists() and Path(studio_state).exists():
        print(f"[studio] Applying YouTube Studio A/B Test & Compare (3 titles + 3 thumbnails) + Community Post...", flush=True)
        res_st = subprocess.run(
            [
                sys.executable, str(studio_script),
                "--work-dir", str(work_dir),
                "--storage-state", studio_state,
                "run-all",
            ],
            capture_output=False,
            text=True,
        )
        if res_st.returncode != 0:
            print(f"[studio] WARNING: Studio A/B / Community step exited {res_st.returncode} (API uploads preserved).", flush=True)
    elif args.upload:
        print(
            f"[upload] Private-first copyright-safe mode active (initial_privacy={init_privacy}): "
            "All uploaded videos queued in automation/state/pending_releases.json for verification, publishing, Shorts Related Video linking, Playlists & Community Post by publish_and_link workflow.",
            flush=True,
        )


def _enqueue_release_for_publishing(
    work_dir: Path,
    song_meta: dict,
    ab1_d: dict,
    ab8_d: dict,
    upload_state: dict,
    kit_p: Path,
) -> Path:
    """Persist pending release metadata and compact kit assets under automation/state/ for publish_and_link.yml."""
    import datetime as dt
    import shutil

    state_root = REPO_ROOT / "automation" / "state"
    kits_root = state_root / "kits"
    kits_root.mkdir(parents=True, exist_ok=True)
    queue_file = state_root / "pending_releases.json"
    queue: list[dict] = []
    if queue_file.exists():
        try:
            raw_q = json.loads(queue_file.read_text(encoding="utf-8"))
            if isinstance(raw_q, list):
                queue = raw_q
        except Exception:
            queue = []

    now = dt.datetime.now(dt.timezone.utc)
    title_slug = re.sub(r"[^a-z0-9]+", "_", str(song_meta.get("title", "bhajan")).lower()).strip("_")[:36] or "bhajan"
    release_id = f"{now.strftime('%Y%m%d_%H%M')}_{title_slug}"
    kit_dir = kits_root / release_id
    kit_dir.mkdir(parents=True, exist_ok=True)

    # Stage compact thumbnails & video frame screenshot so Studio workflow has image assets ready
    single_thumbs_rel: list[str] = []
    for idx, tp in enumerate(ab1_d.get("thumbnails") or []):
        src = Path(tp)
        if src.exists():
            dst = kit_dir / f"single_v{idx + 1}{src.suffix}"
            shutil.copy2(src, dst)
            single_thumbs_rel.append(dst.relative_to(REPO_ROOT).as_posix())

    stream_thumbs_rel: list[str] = []
    for idx, tp in enumerate(ab8_d.get("thumbnails") or []):
        src = Path(tp)
        if src.exists():
            dst = kit_dir / f"8h_v{idx + 1}{src.suffix}"
            shutil.copy2(src, dst)
            stream_thumbs_rel.append(dst.relative_to(REPO_ROOT).as_posix())

    kit_data = json.loads(kit_p.read_text(encoding="utf-8")) if kit_p.exists() else {}
    post_src = Path(kit_data.get("recommended_screenshot") or kit_data.get("recommended_thumbnail") or "")
    post_img_rel = ""
    if post_src.exists():
        post_dst = kit_dir / f"community_post{post_src.suffix}"
        shutil.copy2(post_src, post_dst)
        post_img_rel = post_dst.relative_to(REPO_ROOT).as_posix()

    post_txt_p = kit_dir / "community_post.txt"
    post_txt_p.write_text(str(kit_data.get("community_post_text") or ""), encoding="utf-8")

    deity_name = str(song_meta.get("deity", "Bhajan")).strip()
    tags_list = [str(x).strip() for x in (song_meta.get("tags") or [deity_name, "Endless Tape", "Bhakti"]) if str(x).strip()]

    entry = {
        "release_id": release_id,
        "status": "pending_verification",
        "created_at_utc": now.replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "soak_until_utc": (now + dt.timedelta(minutes=90)).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "deity": deity_name,
        "title": str(ab1_d.get("primary_title") or song_meta.get("title") or release_id),
        "description": clean_youtube_description(song_meta.get("description", "")),
        "tags": tags_list,
        "playlists": {
            "single": [f"{deity_name} Bhajans | Endless Tape", "Endless Tape Bhakti Podcast"],
            "stream_8h": ["8 Hours Non-Stop Bhakti Streams", "Endless Tape Bhakti Podcast"],
            "reel": ["Endless Tape Bhakti Shorts"],
        },
        "single": {
            **(upload_state.get("single") or {}),
            "published": False,
            "target_publish_at_utc": (now + dt.timedelta(minutes=90)).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
            "ab_titles": ab1_d.get("title_variants") or [],
            "ab_thumbnails": single_thumbs_rel,
            "ab_applied": False,
        },
        "stream_8h": {
            **(upload_state.get("stream_8h") or {}),
            "title": str(ab8_d.get("primary_title") or f"8 HOURS {song_meta.get('title', '')}"),
            "published": False,
            "scheduled": False,
            "target_publish_at_utc": (now + dt.timedelta(hours=36)).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
            "ab_titles": ab8_d.get("title_variants") or [],
            "ab_thumbnails": stream_thumbs_rel,
            "ab_applied": False,
        },
        "reel": {
            **(upload_state.get("reel") or {}),
            "title": str(song_meta.get("reel_title") or ""),
            "published": False,
            "scheduled": False,
            "related_linked": False,
            "target_publish_at_utc": (now + dt.timedelta(hours=4)).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        },
        "community_post": {
            "text_rel": post_txt_p.relative_to(REPO_ROOT).as_posix(),
            "image_rel": post_img_rel,
            "published": False,
        },
    }
    queue.append(entry)
    queue_file.write_text(json.dumps(queue, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[pipeline] Queued release '{release_id}' in {queue_file} for automated publish & linking.", flush=True)
    return queue_file


if __name__ == "__main__":
    main()
