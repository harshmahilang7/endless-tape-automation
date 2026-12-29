"""Automatic Computer-Vision Blank-Space & Saliency Layout Analyzer for Hinglish Videos & Thumbnails.

Analyzes any generated background painting/frame + optional RGBA transparent cutout mask
to find clear, non-overlapping pockets for:
  1) Hero display word (allows subtle depth peek <= 24% occlusion when placed behind fg, NEVER hides words!)
  2) Hinglish lyric subtitles (0% subject/face occlusion, calmest low-clutter region, dynamic font size)
  3) YouTube A/B Thumbnails (clears top-right Endless Tape logo + subjects, enforces bottom pill legibility)
"""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

import cv2
import numpy as np


_AW, _AH = 320, 180
_FONTS_DIR = Path(__file__).resolve().parent.parent.parent / "assets" / "fonts"
_CACHED_FONT_CSS: str | None = None


def get_brand_font_face_css() -> str:
    """Embed bundled OFL Anton (Impact match) & Montserrat (Arial Black match) fonts for headless Linux Chromium."""
    global _CACHED_FONT_CSS
    if _CACHED_FONT_CSS is not None:
        return _CACHED_FONT_CSS
    rules: list[str] = []
    font_map = [
        ("ETImpact", "Anton-Regular.ttf", "400 900"),
        ("ETBold", "Montserrat.ttf", "700 900"),
    ]
    for fam, fname, weights in font_map:
        fp = _FONTS_DIR / fname
        if fp.exists():
            b64 = base64.b64encode(fp.read_bytes()).decode("ascii")
            rules.append(
                f"@font-face {{ font-family: '{fam}'; font-weight: {weights}; font-style: normal; "
                f"src: url('data:font/ttf;base64,{b64}') format('truetype'); }}"
            )
    _CACHED_FONT_CSS = "\n".join(rules)
    return _CACHED_FONT_CSS


def _estimate_subject_saliency(small_bgr: np.ndarray) -> np.ndarray:
    """Detect focal foreground characters/silhouettes even when no RGBA alpha cutout is supplied."""
    lab = cv2.cvtColor(small_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    # Compare each pixel against upper sky/outer border median color + edge density
    top_border = np.concatenate([lab[:18, :, :].reshape(-1, 3), lab[:, :16, :].reshape(-1, 3), lab[:, -16:, :].reshape(-1, 3)], axis=0)
    bg_med = np.median(top_border, axis=0)
    col_dist = np.linalg.norm(lab - bg_med, axis=2)
    col_dist = col_dist / max(25.0, float(np.percentile(col_dist, 92)))

    gray = cv2.cvtColor(small_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32) * (1.0 / 255.0)
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    edge = np.sqrt(gx * gx + gy * gy)
    edge_blur = cv2.GaussianBlur(edge, (15, 15), 0)
    edge_norm = edge_blur / max(0.08, float(np.percentile(edge_blur, 94)))

    # Warm gold/saffron/aura glow highlight detector (common around deity crowns & bodies)
    hsv = cv2.cvtColor(small_bgr, cv2.COLOR_BGR2HSV).astype(np.float32)
    warm_sat = np.clip((hsv[:, :, 1] - 55.0) / 140.0, 0.0, 1.0)

    sal = np.clip(0.48 * col_dist + 0.37 * edge_norm + 0.25 * warm_sat, 0.0, 1.0)
    # Close connected figure shapes & dilate gently so text stays cleanly clear of heads/crowns!
    mask = (sal > 0.44).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    mask = cv2.dilate(mask, np.ones((11, 11), np.uint8), iterations=1)
    return cv2.GaussianBlur(mask.astype(np.float32) * (1.0 / 255.0), (13, 13), 0)


def compute_scene_maps(
    bg_bgr: np.ndarray,
    fg_alpha: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return normalized (fg_occ, busy_map, luma_map) grids of shape (_AH, _AW) in [0.0 .. 1.0]."""
    small_bgr = cv2.resize(bg_bgr, (_AW, _AH), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32) * (1.0 / 255.0)

    # Edge energy / visual clutter map (smoothed so solid text boxes avoid rocky/detailed regions)
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    grad = np.sqrt(gx * gx + gy * gy)
    busy_raw = np.clip(grad * 1.8, 0.0, 1.0)
    busy_map = cv2.GaussianBlur(busy_raw, (21, 15), 0)

    luma_map = cv2.GaussianBlur(gray, (15, 11), 0)

    if fg_alpha is not None:
        a = fg_alpha
        if a.dtype != np.float32:
            a = a.astype(np.float32) * (1.0 / 255.0)
        fg_small = cv2.resize(a, (_AW, _AH), interpolation=cv2.INTER_AREA)
        fg_occ = np.clip(fg_small, 0.0, 1.0)
        fg_haze = np.where((fg_occ > 0.04) & (fg_occ <= 0.55), 1.0 - fg_occ, 0.0).astype(np.float32)
    else:
        fg_occ = _estimate_subject_saliency(small_bgr)
        fg_haze = np.zeros_like(fg_occ, dtype=np.float32)

    return fg_occ, busy_map, luma_map, fg_haze


def _box_stats(
    fg_occ: np.ndarray,
    busy_map: np.ndarray,
    luma_map: np.ndarray,
    x0_n: float,
    y0_n: float,
    x1_n: float,
    y1_n: float,
    fg_haze: np.ndarray | None = None,
) -> dict[str, float]:
    x0 = max(0, min(_AW - 2, int(round(x0_n * _AW))))
    y0 = max(0, min(_AH - 2, int(round(y0_n * _AH))))
    x1 = max(x0 + 2, min(_AW, int(round(x1_n * _AW))))
    y1 = max(y0 + 2, min(_AH, int(round(y1_n * _AH))))

    fg_patch = fg_occ[y0:y1, x0:x1]
    mid_x = max(1, (x1 - x0) // 2)
    fg_mean = float(fg_patch.mean())
    fg_left = float(fg_patch[:, :mid_x].mean())
    fg_right = float(fg_patch[:, mid_x:].mean())
    fg_max_half = max(fg_left, fg_right)
    busy_mean = float(busy_map[y0:y1, x0:x1].mean())
    luma_patch = luma_map[y0:y1, x0:x1]
    luma_mean = float(luma_patch.mean())
    luma_min = float(luma_patch.min())
    haze_mean = float(fg_haze[y0:y1, x0:x1].mean()) if fg_haze is not None else 0.0
    return {
        "fg_mean": fg_mean,
        "fg_left": fg_left,
        "fg_right": fg_right,
        "fg_max_half": fg_max_half,
        "busy": busy_mean,
        "luma": luma_mean,
        "luma_min": luma_min,
        "haze": haze_mean,
    }


def detect_subject_anchors(
    bg_bgr: np.ndarray,
    fg_alpha: np.ndarray | None = None,
) -> dict[str, Any]:
    """Detect face/head/crown vs feet anchors so camera pans preserve faces unless lyrics cue feet."""
    h, w = bg_bgr.shape[:2]
    face_cx, face_cy, head_top, feet_cy, has_face = 0.50, 0.30, 0.14, 0.78, False

    try:
        gray = cv2.cvtColor(bg_bgr, cv2.COLOR_BGR2GRAY)
        for xml_name in ("haarcascade_frontalface_default.xml", "haarcascade_profileface.xml"):
            cas_path = Path(cv2.data.haarcascades) / xml_name
            if not cas_path.exists():
                continue
            clf = cv2.CascadeClassifier(str(cas_path))
            if clf.empty():
                continue
            faces = clf.detectMultiScale(gray, scaleFactor=1.12, minNeighbors=5, minSize=(max(32, w // 22), max(32, h // 18)))
            if len(faces) > 0:
                # Pick highest-confidence / upper prominent face
                fx, fy, fw, fh = max(faces, key=lambda r: (r[2] * r[3]) - (r[1] * 2.0))
                face_cx = max(0.24, min(0.76, (fx + 0.50 * fw) / max(1, w)))
                # Aim slightly above eye-line to keep sacred crown / mukut inside upper safe zone
                face_cy = max(0.18, min(0.44, (fy + 0.32 * fh) / max(1, h)))
                head_top = max(0.02, min(0.32, (fy - 0.55 * fh) / max(1, h)))
                has_face = True
                break
    except Exception:
        pass

    try:
        fg_occ, _, _, _ = compute_scene_maps(bg_bgr, fg_alpha)
        bin_fg = (fg_occ > 0.36).astype(np.uint8)
        n_lbl, _, stats, _ = cv2.connectedComponentsWithStats(bin_fg, connectivity=8)
        cands = []
        for cid in range(1, n_lbl):
            cx, cy, cw, ch, area = stats[cid]
            if area >= 40 and ch >= int(0.18 * _AH):
                cands.append((cx / _AW, cy / _AH, (cx + cw) / _AW, (cy + ch) / _AH, area))
        if cands:
            sx0, sy0, sx1, sy1, _ = max(cands, key=lambda t: t[4])
            if not has_face:
                face_cx = max(0.25, min(0.75, 0.5 * (sx0 + sx1)))
                face_cy = max(0.20, min(0.42, sy0 + 0.24 * max(0.12, sy1 - sy0)))
                head_top = max(0.02, sy0 - 0.04)
            feet_cy = max(0.62, min(0.84, sy0 + 0.80 * max(0.15, sy1 - sy0)))
    except Exception:
        pass

    return {
        "face_cx": float(face_cx),
        "face_cy": float(face_cy),
        "head_top": float(head_top),
        "feet_cy": float(feet_cy),
        "has_face": bool(has_face),
    }


def _overlaps(a: tuple[float, float, float, float], b: tuple[float, float, float, float], pad: float = 0.02) -> bool:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    return not (ax1 + pad <= bx0 or bx1 + pad <= ax0 or ay1 + pad <= by0 or by1 + pad <= ay0)


def analyze_video_scene_layout(
    bg_bgr: np.ndarray,
    hero_word: str,
    fg_alpha: np.ndarray | None = None,
) -> dict[str, Any]:
    """Choose optimal coordinates & font sizes for hero banner and Hinglish subtitles on a scene."""
    fg_occ, busy_map, luma_map, fg_haze = compute_scene_maps(bg_bgr, fg_alpha)
    has_fg = bool(fg_alpha is not None and float((fg_alpha > 0.1).mean()) > 0.03)
    logo_box = (0.85, 0.0, 1.0, 0.19)  # Reserved top-right Endless Tape logo area

    w_len = max(2, len(hero_word.strip()))
    base_hero_px = 235 if w_len <= 5 else (195 if w_len <= 9 else 148)

    # Candidate hero slots: (zone_name, align, cx_anchor, y_top, approx_w_frac, approx_h_frac)
    hero_candidates = [
        ("left_top", "left", 0.04, 0.07),
        ("right_top", "right", 0.84, 0.07),
        ("center_top", "center", 0.50, 0.06),
        ("left_mid", "left", 0.04, 0.21),
        ("right_mid", "right", 0.94, 0.21),
        ("center_upper", "center", 0.50, 0.16),
    ]

    best_hero: dict[str, Any] | None = None
    best_hero_score = 1e9

    for scale in (1.0, 0.82, 0.68):
        font_px = int(round(base_hero_px * scale))
        box_w = min(0.68, max(0.18, w_len * (font_px / 2560.0) * 0.58 + 0.04))
        box_h = min(0.26, (font_px * 1.15) / 1440.0)

        for name, align, x_anc, y_top in hero_candidates:
            if align == "left":
                x0, x1 = x_anc, min(0.96, x_anc + box_w)
            elif align == "right":
                x1 = x_anc
                x0 = max(0.04, x1 - box_w)
            else:
                x0 = max(0.04, 0.50 - box_w * 0.5)
                x1 = min(0.96, 0.50 + box_w * 0.5)
            y0, y1 = y_top, min(0.55, y_top + box_h)
            cand_box = (x0, y0, x1, y1)
            if _overlaps(cand_box, logo_box, pad=0.015):
                continue

            st = _box_stats(fg_occ, busy_map, luma_map, x0, y0, x1, y1, fg_haze=fg_haze)
            # Only tuck cleanly behind SOLID foreground edges (never behind soft semi-transparent white mist/haze!)
            if has_fg:
                behind_fg = (st["fg_mean"] <= 0.22 and st["fg_max_half"] <= 0.34 and st["haze"] <= 0.05)
                if not behind_fg and st["fg_mean"] > 0.34:
                    # Heavy overlap penalty; allow only as last resort scaled smaller in front
                    occ_pen = st["fg_mean"] * 3.5 + 1.5
                else:
                    # Reward gentle depth overlap ~0.06..0.16 behind character edge + calm sky (partial edge tuck)
                    occ_pen = abs(st["fg_mean"] - 0.11) * 1.35
                scale_pen = (1.0 - scale) * 0.9
                score = occ_pen + st["busy"] * 1.2 + scale_pen + (0.12 if y0 > 0.18 else 0.0)
                if score < best_hero_score:
                    best_hero_score = score
                    best_hero = {
                        "zone": name,
                        "align": align,
                        "x0": x0,
                        "y0": y0,
                        "x1": x1,
                        "y1": y1,
                        "font_px": font_px,
                        "behind_fg": behind_fg,
                        "luma": st["luma"],
                        "fg_occ": st["fg_mean"],
                    }
            else:
                # Without cutout layer, strictly penalize subject silhouette & busy details so text never lands on deity/person
                score = st["fg_mean"] * 4.2 + st["busy"] * 2.2 + (1.0 - scale) * 0.8 + (0.15 if y0 > 0.18 else 0.0)
                if score < best_hero_score:
                    best_hero_score = score
                    best_hero = {
                        "zone": name,
                        "align": align,
                        "x0": x0,
                        "y0": y0,
                        "x1": x1,
                        "y1": y1,
                        "font_px": min(font_px, 195),
                        "behind_fg": False,
                        "luma": st["luma"],
                        "fg_occ": 0.0,
                    }

    assert best_hero is not None
    hero_box = (best_hero["x0"], best_hero["y0"], best_hero["x1"], best_hero["y1"])

    # Wide calm pockets so Hinglish subtitles ALWAYS fit on ONE clean horizontal line without wrapping below
    sub_candidates = [
        ("bottom_left", "left", 0.04, 0.80, 0.72, 0.11),
        ("bottom_right", "right", 0.28, 0.80, 0.96, 0.11),
        ("bottom_center", "center", 0.10, 0.81, 0.90, 0.11),
        ("lower_left", "left", 0.04, 0.69, 0.66, 0.11),
        ("lower_right", "right", 0.34, 0.69, 0.96, 0.11),
    ]

    fg_sub = fg_occ
    if has_fg and float(fg_occ[int(0.78 * _AH):, :].mean()) > 0.65:
        # Cutout includes full-width ground rock/floor; score subtitles against salience so lyrics sit cleanly along the lower margin
        fg_sub = compute_scene_maps(bg_bgr, None)[0]

    best_sub: dict[str, Any] | None = None
    best_sub_score = 1e9
    for name, align, x0, y0, x1, bh in sub_candidates:
        y1 = min(0.92, y0 + bh)
        cand_box = (x0, y0, x1, y1)
        if _overlaps(cand_box, hero_box, pad=0.03) or _overlaps(cand_box, logo_box, pad=0.02):
            continue
        st = _box_stats(fg_sub, busy_map, luma_map, x0, y0, x1, y1)
        # Strong penalty if character foreground occupies >12% of subtitle pocket
        fg_pen = st["fg_mean"] * 4.5 + (1.2 if st["fg_mean"] > 0.16 else 0.0)
        bright_pen = max(0.0, st["luma"] - 0.58) * 1.1  # prefer moody/darker water/mist for crisp white text
        score = fg_pen + st["busy"] * 1.6 + bright_pen + (0.45 if y0 < 0.78 else 0.0)
        if score < best_sub_score:
            best_sub_score = score
            # Adapt font size dynamically for crisp single-line fit
            sub_px = 54 if st["fg_mean"] < 0.08 and (x1 - x0) >= 0.60 else (48 if st["fg_mean"] < 0.18 else 44)
            best_sub = {
                "zone": name,
                "align": align,
                "x0": x0,
                "y0": y0,
                "x1": x1,
                "y1": y1,
                "font_px": sub_px,
                "luma": st["luma"],
                "luma_min": st["luma_min"],
                "needs_backdrop": bool(st["luma"] > 0.42 or st["busy"] > 0.28),
                "fg_occ": st["fg_mean"],
            }

    if best_sub is None:
        best_sub = {
            "zone": "bottom_center",
            "align": "center",
            "x0": 0.10,
            "y0": 0.81,
            "x1": 0.90,
            "y1": 0.92,
            "font_px": 50,
            "luma": 0.50,
            "luma_min": 0.25,
            "needs_backdrop": True,
            "fg_occ": 0.0,
        }

    return {"hero": best_hero, "subtitle": best_sub}


def analyze_thumbnail_layout(
    bg_path: Path,
    fg_path: Path | None,
    headline: str,
) -> dict[str, Any]:
    """Find optimal viral thumbnail coordinates strictly avoiding logos & deity faces/silhouettes."""
    bg_bgr = cv2.imread(str(bg_path))
    if bg_bgr is None:
        return {"align": "left", "hero_y_px": 56, "hero_px": 140, "max_w_px": 560, "bot_align": "left", "use_fg": False}

    fg_a = None
    if fg_path and fg_path.exists():
        fg_im = cv2.imread(str(fg_path), cv2.IMREAD_UNCHANGED)
        if fg_im is not None and fg_im.ndim == 3 and fg_im.shape[2] == 4:
            fg_a = fg_im[:, :, 3]

    fg_occ, busy_map, luma_map, fg_haze = compute_scene_maps(bg_bgr, fg_a)
    has_fg = bool(fg_a is not None and float((fg_a > 40).mean()) > 0.04)
    logo_box = (0.85, 0.0, 1.0, 0.22)

    # Locate primary upright deity silhouette via connected components (ignores top-corner clouds!)
    first_subj_x, last_subj_x = 0.92, 0.08
    if not has_fg:
        bin_fg = (fg_occ > 0.36).astype(np.uint8)
        num_lbl, _, stats, _ = cv2.connectedComponentsWithStats(bin_fg, connectivity=8)
        cand_spans = []
        for cid in range(1, num_lbl):
            cx, cy, cw, ch, area = stats[cid]
            if area >= 60 and ch >= int(0.22 * _AH) and (cy + ch) >= int(0.42 * _AH):
                cand_spans.append((cx / _AW, (cx + cw) / _AW, area))
        if cand_spans:
            # Take largest foreground subject figure + any overlapping central silhouette in upper half
            main_x0, main_x1, _ = max(cand_spans, key=lambda t: t[2])
            first_subj_x, last_subj_x = main_x0, main_x1
        else:
            upper_subj = fg_occ[int(0.16 * _AH):int(0.55 * _AH), :].max(axis=0) > 0.42
            subj_cols = np.where(upper_subj)[0]
            if len(subj_cols) > 0:
                first_subj_x = float(subj_cols.min()) / _AW
                last_subj_x = float(subj_cols.max()) / _AW

    w_len = max(2, len(headline.replace(" ", "")))
    base_px = 205 if w_len <= 6 else (172 if w_len <= 9 else 132)

    candidates = [
        ("left", 0.04, 0.06),
        ("center", 0.50, 0.05),
        ("right", 0.84, 0.07),
    ]
    best = None
    best_sc = 1e9
    for scale in (1.0, 0.86, 0.72, 0.60):
        px = int(round(base_px * scale))
        # Accurate Impact/Bebas Neue condensed width ratio (~0.62 * px + letter-spacing 5px)
        est_w_px = w_len * (px * 0.64 + 5.0) + 32.0
        bw = min(0.76, max(0.24, est_w_px / 1280.0))
        bh = min(0.32, (px * 1.05) / 720.0)
        for al, x_anc, y0 in candidates:
            if al == "left":
                x0, x1 = x_anc, min(0.95, x_anc + bw)
            elif al == "right":
                x1, x0 = x_anc, max(0.04, x_anc - bw)
            else:
                x0, x1 = max(0.04, 0.50 - bw * 0.5), min(0.95, 0.50 + bw * 0.5)
            y1 = min(0.46, y0 + bh)
            if _overlaps((x0, y0, x1, y1), logo_box, pad=0.02):
                continue

            st = _box_stats(fg_occ, busy_map, luma_map, x0, y0, x1, y1, fg_haze=fg_haze)
            # For left-aligned hero words, NEVER allow left foreground trees to cover opening letters (`fg_left <= 0.10`)!
            left_ok = True if al != "left" else (st["fg_left"] <= 0.10)
            right_ok = True if al != "right" else (st["fg_right"] <= 0.10)
            use_fg_here = has_fg and left_ok and right_ok and st["fg_mean"] <= 0.25 and st["fg_max_half"] <= 0.36
            if has_fg:
                # Cutout exists: reward subtle behind-crown/shoulder edge tuck ONLY if opening letters aren't covered!
                bury_pen = 4.5 if (not left_ok or not right_ok) else (2.5 if not use_fg_here and st["fg_mean"] > 0.25 else 0.0)
                occ_pen = abs(st["fg_mean"] - 0.09) * 1.8 + bury_pen
            else:
                # No cutout: strictly forbid overlapping upright subject silhouette bounds or upper head zone!
                span_over = (al == "left" and x1 > first_subj_x - 0.02) or (al == "right" and x0 < last_subj_x + 0.02) or (al == "center" and not (x1 <= first_subj_x - 0.02 or x0 >= last_subj_x + 0.02))
                occ_pen = st["fg_mean"] * 6.5 + (4.5 if span_over or st["fg_mean"] > 0.10 or st["fg_max_half"] > 0.18 else 0.0)
            sc = occ_pen + st["busy"] * 1.0 + (1.0 - scale) * 0.88
            if sc < best_sc:
                best_sc = sc
                if al == "left" and not use_fg_here and first_subj_x > 0.34:
                    safe_max_w = int(round((min(0.84, first_subj_x - 0.02) - x0) * 1280))
                elif al == "right" and not use_fg_here and last_subj_x < 0.66:
                    safe_max_w = int(round((x1 - max(0.05, last_subj_x + 0.02)) * 1280))
                else:
                    safe_max_w = int(round((x1 - x0) * 1280))
                best = {
                    "align": al,
                    "hero_y_px": int(round(y0 * 720)),
                    "hero_px": px,
                    "max_w_px": max(460 if w_len <= 6 else 360, safe_max_w),
                    "use_fg": use_fg_here,
                    "hero_box": (x0, y0, x1, y1),
                }

    assert best is not None
    # Pick best bottom slot (bottom-left vs bottom-right) with lowest subject/face overlap for pill + subhead
    bl_st = _box_stats(fg_occ, busy_map, luma_map, 0.04, 0.68, 0.56, 0.95)
    br_st = _box_stats(fg_occ, busy_map, luma_map, 0.44, 0.68, 0.96, 0.95)
    bl_score = bl_st["fg_mean"] * 2.8 + bl_st["busy"]
    br_score = br_st["fg_mean"] * 2.8 + br_st["busy"]
    best["bot_align"] = "left" if bl_score <= br_score + 0.08 else "right"
    return best
