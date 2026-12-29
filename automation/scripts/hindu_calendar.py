"""Hindu Calendar, Vaar (Weekday), Festival & All-Gods selector for Endless Tape Bhajans."""

from __future__ import annotations

import datetime as dt
import random

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

# Weekday (Vaar) primary & secondary deities
VAAR_DEITIES = {
    0: [("Bhagwan Shiv", "Somvar Mahadev Bhakti"), ("Maa Parvati", "Somvar Gauri Shankar")],
    1: [("Shri Hanuman", "Mangalvar Sankatmochan Bhakti"), ("Maa Durga", "Mangalvar Devi Stuti")],
    2: [("Shri Ganesh", "Budhvar Siddhivinayak Bhakti"), ("Shri Krishna", "Budhvar Murali Manohar")],
    3: [("Bhagwan Vishnu", "Guruvar Hari Bhakti"), ("Shri Ram", "Guruvar Ramcharit Bhakti")],
    4: [("Maa Durga", "Shukravar Sherawali Bhakti"), ("Maa Lakshmi", "Shukravar Mahalakshmi")],
    5: [("Shri Hanuman", "Shanivar Bajrangbali Bhakti"), ("Shani Dev", "Shanivar Shani Stuti")],
    6: [("Surya Dev", "Ravivar Aditya Bhakti"), ("Shri Ram", "Ravivar Raghuvar Bhakti")],
}

ALL_HINDU_DEITIES = [
    "Shri Hanuman", "Bhagwan Shiv", "Shri Krishna", "Shri Ram",
    "Maa Durga", "Shri Ganesh", "Bhagwan Vishnu", "Maa Lakshmi",
    "Maa Saraswati", "Radha Krishna", "Surya Dev", "Kartikeya",
]

# Fixed/approximate annual Hindu festival windows (MM-DD -> (deity, festival_label))
FESTIVAL_WINDOWS = {
    "01-14": ("Surya Dev", "Makar Sankranti"),
    "01-26": ("Maa Saraswati", "Basant Panchami"),
    "02-26": ("Bhagwan Shiv", "Mahashivratri"),
    "03-14": ("Radha Krishna", "Holi"),
    "03-30": ("Maa Durga", "Chaitra Navratri"),
    "04-06": ("Shri Ram", "Ram Navami"),
    "04-12": ("Shri Hanuman", "Hanuman Jayanti"),
    "08-15": ("Shri Krishna", "Janmashtami"),
    "08-27": ("Shri Ganesh", "Ganesh Chaturthi"),
    "09-22": ("Maa Durga", "Sharad Navratri"),
    "10-02": ("Shri Ram", "Vijayadashami Dussehra"),
    "10-20": ("Maa Lakshmi", "Diwali Mahalakshmi"),
    "11-05": ("Bhagwan Shiv", "Dev Deepawali"),
}

VOCAL_MODES = [
    "duet with expressive Indian male and female classical vocalists and warm devotional chorus",
    "soulful Indian male lead vocalist with warm devotional chorus backing",
    "sweet expressive Indian female lead vocalist with lush acoustic choir harmony",
]

# Diverse musical arrangements so every Endless Tape track sounds fresh and memorable
MUSICAL_STYLES = [
    {
        "name": "Sufi-Bhakti Acoustic Ballad",
        "bpm_range": (72, 86),
        "caption": "warm acoustic guitar arpeggios, expressive bamboo bansuri, deep mellow tabla, velvet vocal harmonies, lush ambient tanpura studio reverb",
        "mood": "intimate yearning and soulful devotion",
    },
    {
        "name": "High-Energy Temple Utsav Anthem",
        "bpm_range": (104, 122),
        "caption": "vibrant celebratory pakhawaj and dholak groove, uplifting sitar riffs, brass temple bells, resonant shankh swells, powerful devotional group chorus",
        "mood": "ecstatic celebratory energy and victorious joy",
    },
    {
        "name": "Cinematic Himalayan Orchestral Bhakti",
        "bpm_range": (82, 96),
        "caption": "lush Himalayan string orchestra, resonant cello and violin melody, deep reverberant frame drums, shimmering harp and soaring devotional vocals",
        "mood": "grand, awe-inspiring cosmic majesty",
    },
    {
        "name": "Meditative Lo-Fi Santoor & Bansuri",
        "bpm_range": (68, 78),
        "caption": "delicate Kashmiri santoor ripples, airy night bamboo bansuri, soft brushed acoustic rhythm, warm deep bass tanpura, tranquil whisper chorus",
        "mood": "peaceful midnight contemplation and serene stillness",
    },
    {
        "name": "Unplugged Piano-Harmonium Fusion",
        "bpm_range": (74, 88),
        "caption": "warm studio acoustic upright piano blended with classic harmonium melody, subtle cajon and gentle finger cymbals, modern unplugged devotional vocal",
        "mood": "heartfelt modern unplugged storytelling",
    },
    {
        "name": "Spirited Qawwali-Bhakti Folk Fusion",
        "bpm_range": (94, 110),
        "caption": "rhythmic acoustic hand-claps, emotive bowing sarangi, driving tabla-dholak folk groove, impassioned call-and-response devotional vocals",
        "mood": "passionate trance-like devotion and joyous momentum",
    },
]


def pick_todays_bhajan_spec(
    date: dt.date | None = None,
    seed: int | None = None,
    avoid_deities: list[str] | None = None,
    salt: int = 0,
) -> dict:
    """Return deity, theme, musical style, vocal_style, bpm, and duration_sec rotating daily."""
    today = date or dt.datetime.now(IST).date()
    base_seed = seed if seed is not None else (int(today.strftime("%Y%m%d")) + int(salt))
    rng = random.Random(base_seed)
    avoid_low = {d.strip().lower() for d in (avoid_deities or []) if d and d.strip()}

    mm_dd = today.strftime("%m-%d")
    if mm_dd in FESTIVAL_WINDOWS:
        deity, theme = FESTIVAL_WINDOWS[mm_dd]
    else:
        pool_vaar = [pair for pair in VAAR_DEITIES[today.weekday()] if pair[0].lower() not in avoid_low]
        pool_all = [d for d in ALL_HINDU_DEITIES if d.lower() not in avoid_low]
        if pool_vaar and rng.random() < 0.55:
            deity, theme = rng.choice(pool_vaar)
        elif pool_all:
            deity = rng.choice(pool_all)
            theme = f"{deity} Soulful Devotion"
        else:
            deity, theme = rng.choice(VAAR_DEITIES[today.weekday()])

    style_idx = (today.toordinal() + int(salt)) % len(MUSICAL_STYLES)
    style = MUSICAL_STYLES[style_idx]
    b_lo, b_hi = style["bpm_range"]

    return {
        "date": today.isoformat(),
        "deity": deity,
        "theme": theme,
        "musical_style": style["name"],
        "instrumentation": style["caption"],
        "style_mood": style["mood"],
        "vocal_style": rng.choice(VOCAL_MODES),
        "bpm": rng.randint(b_lo, b_hi),
        "duration_sec": rng.randint(145, 200),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(pick_todays_bhajan_spec(), ensure_ascii=False, indent=2))
