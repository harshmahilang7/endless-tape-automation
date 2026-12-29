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

# Accurate 2026-2027 major Hindu festival calendar dates (YYYY-MM-DD -> (deity, festival_label))
FESTIVAL_DATES_EXACT = {
    "2026-12-30": ("Bhagwan Vishnu", "Pausha Putrada Ekadashi"),
    "2027-01-14": ("Surya Dev", "Makar Sankranti"),
    "2027-02-06": ("Bhagwan Shiv", "Magha Pradosh Vrat"),
    "2027-02-11": ("Maa Saraswati", "Basant Panchami"),
    "2027-03-06": ("Bhagwan Shiv", "Mahashivratri"),
    "2027-03-22": ("Radha Krishna", "Holi & Dol Purnima"),
    "2027-04-07": ("Maa Durga", "Chaitra Navratri"),
    "2027-04-15": ("Shri Ram", "Ram Navami"),
    "2027-04-21": ("Shri Hanuman", "Hanuman Jayanti"),
    "2027-08-25": ("Shri Krishna", "Janmashtami"),
    "2027-09-04": ("Shri Ganesh", "Ganesh Chaturthi"),
    "2027-10-01": ("Maa Durga", "Sharad Navratri"),
    "2027-10-10": ("Shri Ram", "Vijayadashami Dussehra"),
    "2027-10-29": ("Maa Lakshmi", "Diwali Mahalakshmi Puja"),
    "2027-11-14": ("Bhagwan Shiv", "Dev Deepawali"),
}

# Fixed recurring solar / fallback festival dates (MM-DD -> (deity, festival_label))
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

_TITHI_SPECIALS = {
    4: ("Shri Ganesh", "Chaturthi Sankashti Bhakti"),
    8: ("Maa Durga", "Ashtami Shakti Bhakti"),
    11: ("Bhagwan Vishnu", "Ekadashi Pavitra Vrat"),
    13: ("Bhagwan Shiv", "Pradosh Kaal Mahadev Bhakti"),
    14: ("Bhagwan Shiv", "Masik Shivaratri Dhyan"),
    15: ("Shri Ram", "Purnima Sacred Chant"),
    19: ("Shri Ganesh", "Sankashti Chaturthi Bhakti"),
    23: ("Maa Durga", "Kala Ashtami Devi Bhakti"),
    26: ("Shri Krishna", "Ekadashi Hari Smaran"),
    28: ("Bhagwan Shiv", "Pradosh Sandhya Vandana"),
    29: ("Bhagwan Shiv", "Krishna Paksha Shivaratri"),
    30: ("Shri Hanuman", "Amavasya Shanti & Raksha"),
}

VOCAL_MODES = [
    "classic golden-era Indian male playback vocal clarity (warm expressive Sonu Nigam style alap and sustained melody) with soft devotional chorus backing",
    "graceful Indian male and female classical devotional duet with warm studio clarity and gentle harmonium-supported chorus",
    "sweet soulful Indian female classical playback vocal with serene tanpura breath and delicate acoustic choir harmony",
]

# Slow, timeless, non-rap acoustic Indian devotional arrangements (68-82 BPM) matching Endless Tape reference favorites
MUSICAL_STYLES = [
    {
        "name": "Classic Melodic Alap & Acoustic Tabla Bhajan",
        "bpm_range": (70, 78),
        "caption": "serene expressive opening vocal alap, warm acoustic tabla and soft dholak keherwa groove, tender wooden bamboo bansuri flute, delicate sitar plucks, rich tanpura studio reverb, zero rap, zero rock or pop drums",
        "mood": "deeply soothing classic golden-era Indian bhakti warmth",
    },
    {
        "name": "Soulful Santoor & Soft Dholak Aarti",
        "bpm_range": (74, 82),
        "caption": "shimmering Kashmiri santoor arpeggios, sweet acoustic bansuri melody, gentle dholak and brass temple manjira bells, warm modern Indian studio playback vocals with velvet chorus, strictly unhurried devotion",
        "mood": "heartfelt luminous morning & evening temple serenity",
    },
    {
        "name": "Midnight Bansuri & Harmonium Vandana",
        "bpm_range": (68, 76),
        "caption": "intimate warm Indian male vocal humming into calm lyrical verses, classic acoustic reed harmonium and airy night bamboo bansuri, subtle brushed tabla, lush tanpura drone, peaceful studio mix",
        "mood": "tranquil midnight prayer and inner stillness",
    },
    {
        "name": "Classic Duet Sitar & Temple Bell Kirtan",
        "bpm_range": (74, 80),
        "caption": "warm expressive Indian duet vocals, crisp gentle tabla-pakhawaj tala, soft temple ghanti resonance and emotive bowing sarangi swells, authentic timeless devotional clarity",
        "mood": "sacred communal warmth and soothing grace",
    },
    {
        "name": "Unplugged Acoustic Guitar & Tabla Prayer",
        "bpm_range": (70, 78),
        "caption": "warm nylon-string acoustic guitar arpeggios paired gracefully with soft Indian tabla groove, expressive bansuri counter-melody, crystal clear soulful devotional singing, no electronic or rock beats",
        "mood": "intimate contemporary acoustic bhakti",
    },
    {
        "name": "Temple Shankh, Veena & Gentle Chorus Stuti",
        "bpm_range": (72, 80),
        "caption": "pure sacred temple shankh and brass bell opening transitioning into slow classic veena, warm mellow tabla, lush subtle string pad, reverent melodic Hindi singing with choir refrain",
        "mood": "majestic unhurried reverence and eternal calm",
    },
]


def approx_hindu_tithi(today: dt.date) -> tuple[int, str, tuple[str, str] | None]:
    """Compute astronomical lunar tithi (1..30) from 2000-01-06 new moon epoch."""
    ref = dt.datetime(2000, 1, 6, 18, 14, tzinfo=dt.timezone.utc)
    noon_utc = dt.datetime(today.year, today.month, today.day, 6, 30, tzinfo=dt.timezone.utc)
    synodic = 29.530588853
    phase_frac = (((noon_utc - ref).total_seconds() / 86400.0) % synodic) / synodic
    tithi_num = int(phase_frac * 30.0) + 1
    paksha = "Shukla" if tithi_num <= 15 else "Krishna"
    day_in_paksha = tithi_num if tithi_num <= 15 else tithi_num - 15
    label = f"{paksha} Paksha Tithi {day_in_paksha}"
    return tithi_num, label, _TITHI_SPECIALS.get(tithi_num)


def pick_todays_bhajan_spec(
    date: dt.date | None = None,
    seed: int | None = None,
    avoid_deities: list[str] | None = None,
    salt: int = 0,
) -> dict:
    """Return deity, Panchang tithi/festival theme, slow devotional style (68-82 BPM), vocal_style, and duration_sec."""
    today = date or dt.datetime.now(IST).date()
    base_seed = seed if seed is not None else (int(today.strftime("%Y%m%d")) + int(salt))
    rng = random.Random(base_seed)
    avoid_low = {d.strip().lower() for d in (avoid_deities or []) if d and d.strip()}

    tithi_num, tithi_label, tithi_special = approx_hindu_tithi(today)
    iso = today.isoformat()
    mm_dd = today.strftime("%m-%d")

    festival_or_tithi = tithi_label
    if iso in FESTIVAL_DATES_EXACT:
        deity, theme = FESTIVAL_DATES_EXACT[iso]
        festival_or_tithi = theme
    elif mm_dd in FESTIVAL_WINDOWS:
        deity, theme = FESTIVAL_WINDOWS[mm_dd]
        festival_or_tithi = theme
    elif tithi_special and tithi_special[0].lower() not in avoid_low and rng.random() < 0.65:
        deity, theme = tithi_special
        festival_or_tithi = f"{tithi_label} ({theme})"
    else:
        pool_vaar = [pair for pair in VAAR_DEITIES[today.weekday()] if pair[0].lower() not in avoid_low]
        pool_all = [d for d in ALL_HINDU_DEITIES if d.lower() not in avoid_low]
        if pool_vaar and rng.random() < 0.55:
            deity, theme = rng.choice(pool_vaar)
        elif pool_all:
            deity = rng.choice(pool_all)
            theme = f"{deity} Soulful Devotion ({tithi_label})"
        else:
            deity, theme = rng.choice(VAAR_DEITIES[today.weekday()])

    style_idx = (today.toordinal() + int(salt)) % len(MUSICAL_STYLES)
    style = MUSICAL_STYLES[style_idx]
    b_lo, b_hi = style["bpm_range"]

    return {
        "date": iso,
        "tithi_num": tithi_num,
        "tithi_label": tithi_label,
        "festival_or_tithi": festival_or_tithi,
        "deity": deity,
        "theme": theme,
        "musical_style": style["name"],
        "instrumentation": style["caption"],
        "style_mood": style["mood"],
        "vocal_style": rng.choice(VOCAL_MODES),
        "bpm": rng.randint(b_lo, b_hi),
        "duration_sec": rng.randint(155, 200),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(pick_todays_bhajan_spec(), ensure_ascii=False, indent=2))
