"""Unified Modern Hinglish Devotional Pipeline (Wahi Abhimanyu / Wahi Karn 2K Style).

Orchestrates:
  1. Flow credit check with explicit threshold: `credits > 50` -> up to 2 `veo-lite` i2v clips;
     `credits <= 50` -> 0-credit `nano2` images + `gflow image layers` RGBA splits only.
  2. Clean watermark removal (reverse alpha-blend via watermark_remover.py) BEFORE layer/video use.
  3. Foreground subject RGBA layer merging from `gflow image layers` so giant `Impact` Hinglish
     display words float BEHIND the separated subject with true 2.5D Z-depth parallax.
  4. Word-gap split Faster-Whisper alignment to clean Hinglish lyrics (no Devanagari clutter).
  5. Kinetic Multi-Waypoint Zoom-In <-> Zoom-Out rendering via `assemble_modern_hinglish.py`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent.parent
sys.path.insert(0, str(SCRIPTS_DIR))

from assemble_modern_hinglish import build_modern_video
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
        "beat_shake": True,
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
        "beat_shake": True,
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


def check_flow_credits(gflow_bin: str, profile: str) -> int:
    """Return available Google Flow credits for `profile`, or 0 on error."""
    try:
        out = subprocess.check_output([gflow_bin, "credits", "list", "--json"], text=True, timeout=45)
        data = json.loads(out)
        for p in data.get("profiles", []):
            if p.get("profile") == profile:
                return int(p.get("credits") or 0)
        if data.get("profiles"):
            return int(data["profiles"][0].get("credits") or 0)
    except Exception as exc:
        print(f"[flow] Warning: credit query failed ({exc}); assuming 0 credits.")
    return 0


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


def _clean_hinglish_lines(raw_lyrics: str) -> list[str]:
    lines = []
    for raw in raw_lyrics.splitlines():
        txt = re.sub(r"\[[^\]]+\]", "", raw).strip().rstrip(",;:")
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


def generate_visual_pack(
    work_dir: Path,
    gflow_bin: str,
    profile: str,
    scenes_spec: list[dict],
    allow_video: bool,
    max_video_clips: int = 2,
    images_only: bool = False,
) -> list[dict]:
    """Generate 0-credit nano2 scenes, strip Gemini sparkles, split RGBA layers, and i2v hero clips if credits > 50."""
    raw_dir = work_dir / "scenes_raw"
    clean_dir = work_dir / "scenes_clean"
    layers_root = work_dir / "scenes_layers"
    vid_dir = work_dir / "scenes_video"
    for d in (raw_dir, clean_dir, layers_root, vid_dir):
        d.mkdir(parents=True, exist_ok=True)

    manifest: list[dict] = []
    vid_count = 0

    for sc in scenes_spec:
        sid = sc["id"]
        raw_png = raw_dir / f"{sid}.png"
        clean_png = clean_dir / f"{sid}_clean.png"

        if not raw_png.exists() or raw_png.stat().st_size < 50_000:
            print(f"[nano2] Generating {sid} (0 credits)...")
            subprocess.run(
                [
                    gflow_bin, "image", "t2i",
                    "--profile", profile,
                    "--model", "nano2",
                    "--aspect", "16:9",
                    "--out-file", str(raw_png),
                    sc["prompt"],
                ],
                check=True,
            )

        if not clean_png.exists() or clean_png.stat().st_size < 50_000:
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
                print(f"[veo-lite] Generating i2v clip {sid} (credits > {VIDEO_MIN_CREDITS})...")
                res = subprocess.run(
                    [
                        gflow_bin, "video", "i2v",
                        "-i", str(clean_png),
                        sc["video_prompt"],
                        "--model", "veo-lite",
                        "--aspect", "16:9",
                        "--profile", profile,
                        "--max-credits", "15",
                        "--out-file", str(clip_mp4),
                    ],
                    capture_output=True,
                    text=True,
                )
                combined_err = (res.stdout or "") + "\n" + (res.stderr or "")
                if res.returncode != 0 and (
                    "UploadConsentRequiredError" in combined_err or "flow-upload-consent-dialog" in combined_err
                ):
                    print(f"[veo-lite] i2v needs 1-time browser consent on '{profile}'; running t2v veo-lite automatically (credits > {VIDEO_MIN_CREDITS})...")
                    t2v_prompt = f"{sc['prompt']}. {sc['video_prompt']}"
                    res = subprocess.run(
                        [
                            gflow_bin, "video", "t2v",
                            t2v_prompt,
                            "--model", "veo-lite",
                            "--aspect", "16:9",
                            "--profile", profile,
                            "--max-credits", "15",
                            "--out-file", str(clip_mp4),
                        ]
                    )
                elif res.returncode != 0:
                    print(f"[veo-lite] Warning: {sid} failed ({combined_err[-240:]}); falling back cleanly to 0-credit layers.")
            if clip_mp4.exists() and clip_mp4.stat().st_size >= 100_000:
                entry["type"] = "video"
                entry["bg_path"] = str(clip_mp4)
                vid_count += 1
                manifest.append(entry)
                continue

        # 0-Veo-credit RGBA layer separation (reuse existing raw layer PNGs if already extracted!)
        sc_layer_dir = layers_root / sid
        merged_fg = layers_root / f"{sid}_fg.png"
        existing_raw_layers = list(sc_layer_dir.glob("layer_*_fg*.png")) if sc_layer_dir.exists() else []
        if not existing_raw_layers:
            print(f"[layers] Separating foreground RGBA for {sid} (0 Veo credits)...")
            subprocess.run(
                [
                    gflow_bin, "image", "layers", str(clean_png),
                    "--profile", profile,
                    "--out-dir", str(sc_layer_dir),
                    "--json",
                ]
            )
            existing_raw_layers = list(sc_layer_dir.glob("layer_*_fg*.png")) if sc_layer_dir.exists() else []
        if existing_raw_layers:
            fg_out, prop_paths = merge_foreground_layers(sc_layer_dir, merged_fg, clean_png)
            if fg_out and fg_out.exists():
                entry["type"] = "layered"
                entry["fg_path"] = str(fg_out)
                entry["prop_paths"] = prop_paths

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


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Modern 2K Hinglish Kinetic Bhajan Pipeline.")
    parser.add_argument("--work-dir", default=r"D:\ENDLESS_TAPE\automation\work\final_bhajan_prod")
    parser.add_argument("--profile", default="endless-test")
    parser.add_argument("--encoder", choices=["auto", "h264_nvenc", "libx264"], default="auto")
    parser.add_argument("--out-mp4", default="")
    parser.add_argument("--stage", choices=["all", "align", "images", "motion", "render"], default="all")
    parser.add_argument("--build-8h", action="store_true", help="Also assemble 8-hour (28800s) 2K stream MP4")
    parser.add_argument("--upload", action="store_true", help="Schedule Single (+48h) & 8-Hour (+96h) uploads to YouTube")
    args = parser.parse_args()

    work_dir = Path(args.work_dir)
    song_json = work_dir / "song.json"
    wav_path = work_dir / "song.wav"
    whisper_json = work_dir / "whisper_raw.json"
    events_json = work_dir / "hinglish_events.json"
    manifest_json = work_dir / "scenes_manifest.json"

    if not song_json.exists() or not wav_path.exists() or not whisper_json.exists():
        raise FileNotFoundError(f"Required inputs missing in {work_dir} (need song.json, song.wav, whisper_raw.json)")

    song_meta = json.loads(song_json.read_text(encoding="utf-8"))
    gflow_bin = find_gflow_bin()

    if args.stage in ("all", "align"):
        lyric_events = align_whisper_to_hinglish(whisper_json, song_meta["lyrics"], events_json)
        print(f"[pipeline] Synced {len(lyric_events)} clean Hinglish lyric cards -> {events_json.name}")
        for idx, ev in enumerate(lyric_events):
            print(f"  L{idx:02d} [{ev['start']:6.2f} -> {ev['end']:6.2f}] {ev['text']}")
        if args.stage == "align":
            return

    if args.stage == "images":
        generate_visual_pack(
            work_dir=work_dir,
            gflow_bin=gflow_bin,
            profile=args.profile,
            scenes_spec=HANUMAN_APPROVED_SCENES,
            allow_video=False,
            images_only=True,
        )
        print("[pipeline] Stage 'images' complete (0 Flow credits spent).")
        return

    if args.stage in ("all", "motion"):
        credits = check_flow_credits(gflow_bin, args.profile)
        allow_video = credits > VIDEO_MIN_CREDITS
        print(f"[pipeline] Profile='{args.profile}' credits={credits} | threshold>{VIDEO_MIN_CREDITS} -> video={'ENABLED (veo-lite)' if allow_video else 'DISABLED (0-credit nano2 + layers)'}")
        manifest = generate_visual_pack(
            work_dir=work_dir,
            gflow_bin=gflow_bin,
            profile=args.profile,
            scenes_spec=HANUMAN_APPROVED_SCENES,
            allow_video=allow_video,
            max_video_clips=2,
            images_only=False,
        )
        manifest_json.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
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

    out_mp4 = Path(args.out_mp4) if args.out_mp4 else (work_dir / "jai_hanuman_modern_2k.mp4")
    build_modern_video(
        scenes_manifest=manifest,
        audio_path=wav_path,
        lyric_events=lyric_events,
        logo_path=DEFAULT_LOGO,
        out_mp4=out_mp4,
        encoder=enc,
    )
    print(f"[pipeline] SUCCESS -> {out_mp4} ({out_mp4.stat().st_size // 1_048_576} MB)")

    try:
        from ab_thumbnails import build_ab_package
        deity = song_meta.get("deity", "Shri Hanuman")
        base_title = song_meta.get("title", f"{deity} Devotional Anthem")
        title_variants_1 = song_meta.get("title_variants") or [
            f"{base_title} | Official Hinglish Lyrical 2K Video | Endless Tape",
            f"BAJRANG BALI | {base_title} (Modern 2.5D Bhakti) | Endless Tape",
            f"SANKATMOCHAN ANTHEM | {base_title} | 2K Studio Master",
        ]
        thumb_specs_1 = song_meta.get("thumbnail_variants") or [
            {"headline": "VEER", "subhead": "Official 2K Hinglish Lyrical Anthem"},
            {"headline": "BAJRANG", "subhead": base_title},
            {"headline": "BHAKTI", "subhead": "Modern Devotional 2K Master"},
        ]
        title_variants_8h = [
            f"8 HOURS {base_title} | Non-Stop 2K Peaceful Bhakti Stream | Endless Tape",
            f"8 HOUR Shri Hanuman Bhajan | Deep Sleep & Morning Meditation 2K | Endless Tape",
            f"8 Ghante Non-Stop Bajrang Bhakti | 2K Study & Puja Stream | Endless Tape",
        ]
        thumb_specs_8h = [
            {"headline": "RAM", "subhead": "8 Hour Non-Stop Shri Hanuman Bhakti", "pill": "8 HOURS • 2K STREAM"},
            {"headline": "SHAKTI", "subhead": "8 Hour Deep Meditation & Peaceful Chant", "pill": "8 HOURS NON-STOP 2K"},
            {"headline": "MAHAVEER", "subhead": "8 Ghante Akhand Bhakti • Sleep & Puja", "pill": "8 HOURS | 2K ULTRA HD"},
        ]

        # Build layered visual cards pairing clean 16:9 paintings with verified cutout placements
        layers_root = work_dir / "scenes_layers"
        clean_dir = work_dir / "scenes_clean"
        if (layers_root / "scene_03_fg.png").exists():
            remove_gemini_watermark_file(layers_root / "scene_03_fg.png")
        item_p1 = [
            {"bg_path": str(clean_dir / "scene_01_clean.png"), "fg_path": None, "align": "left"},
            {"bg_path": str(clean_dir / "scene_03_clean.png"), "fg_path": str(layers_root / "scene_03_fg.png"), "align": "left"},
            {"bg_path": str(clean_dir / "scene_05_clean.png"), "fg_path": str(layers_root / "scene_05_fg.png"), "align": "center"},
        ]
        item_8h = [
            {"bg_path": str(clean_dir / "scene_02_clean.png"), "fg_path": str(layers_root / "scene_02_fg.png"), "align": "right"},
            {"bg_path": str(clean_dir / "scene_04_clean.png"), "fg_path": str(layers_root / "scene_04_fg.png"), "align": "left"},
            {"bg_path": str(clean_dir / "scene_07_clean.png"), "fg_path": None, "align": "left"},
        ]
        ab1 = build_ab_package(work_dir, item_p1, title_variants_1, thumb_specs_1, logo_path=DEFAULT_LOGO, is_8h=False)
        ab8 = build_ab_package(work_dir, item_8h, title_variants_8h, thumb_specs_8h, logo_path=DEFAULT_LOGO, is_8h=True)
        print(f"[pipeline] Single Pack: {len(ab1['thumbnails'])} thumbnails -> ab_variants.json | 8H Pack: {len(ab8['thumbnails'])} thumbnails -> ab_variants_8h.json")
    except Exception as exc:
        print(f"[pipeline] Warning: A/B thumbnail pack skipped: {exc}")

    if args.build_8h:
        out_8h = work_dir / f"{out_mp4.stem}_8h.mp4"
        build_8h_stream(out_mp4, out_8h, target_seconds=28800)
        print(f"[pipeline] 8-Hour 2K stream ready -> {out_8h} ({out_8h.stat().st_size // 1_048_576} MB)")

    if args.upload and os.environ.get("YT_REFRESH_TOKEN"):
        yt_up = SCRIPTS_DIR / "youtube_upload.py"
        ab1 = json.loads((work_dir / "ab_variants.json").read_text(encoding="utf-8"))
        subprocess.run([
            sys.executable, str(yt_up),
            "--video", str(out_mp4),
            "--title", ab1["primary_title"],
            "--thumbnail", ab1["thumbnails"][0],
            "--privacy", "private", "--delay-hours", "48",
        ], check=True)
        out_8h = work_dir / f"{out_mp4.stem}_8h.mp4"
        if out_8h.exists():
            ab8 = json.loads((work_dir / "ab_variants_8h.json").read_text(encoding="utf-8"))
            subprocess.run([
                sys.executable, str(yt_up),
                "--video", str(out_8h),
                "--title", ab8["primary_title"],
                "--thumbnail", ab8["thumbnails"][0],
                "--privacy", "private", "--delay-hours", "96",
            ], check=True)


if __name__ == "__main__":
    main()
