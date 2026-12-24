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
    "duet with expressive Indian male and female classical vocalists and warm devotional temple chorus",
    "soulful Indian male classical vocalist with warm devotional chorus backing",
    "sweet expressive Indian female classical vocalist with warm devotional chorus backing",
]


def pick_todays_bhajan_spec(
    date: dt.date | None = None,
    seed: int | None = None,
    avoid_deities: list[str] | None = None,
    salt: int = 0,
) -> dict:
    """Return deity, theme, vocal_style, bpm (68-84), and duration_sec (135-195) with rotation away from recent uploads."""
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

    return {
        "date": today.isoformat(),
        "deity": deity,
        "theme": theme,
        "vocal_style": rng.choice(VOCAL_MODES),
        "bpm": rng.randint(68, 84),
        "duration_sec": rng.randint(135, 195),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(pick_todays_bhajan_spec(), ensure_ascii=False, indent=2))
