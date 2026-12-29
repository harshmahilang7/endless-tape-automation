"""Modern 2K Mythological Hinglish Lyrical & 2.5D Compositor (Wahi Abhimanyu / Wahi Ravan Style).

Key Features:
  - Hinglish Lyrics synced directly to Whisper vocal timestamps via phonetic/DP alignment
  - CV Blank-Space Layout Engine (`layout_analyzer.py`): automatically finds readable sky/mist pockets,
    scales font sizes dynamically, and never buries display text behind solid rock/face layers
  - True Subpixel Smooth Camera Zoom-In <-> Zoom-Out pans via `cv2.warpAffine` (ZERO earthquake shake!)
  - Supports both `gflow image layers` RGBA transparent planes (0 credits) & `veo-lite` AI clips
  - Full-bleed edge-to-edge 2K cinema frame (zero outer box border), crisp 1-line lyrics & Top-Right Endless Tape logo
"""

from __future__ import annotations

import argparse
import html
import json
import math
import os
import re
import subprocess
from pathlib import Path

import cv2
import numpy as np

from layout_analyzer import analyze_video_scene_layout, detect_subject_anchors, get_brand_font_face_css

W, H = 2560, 1440
FPS = 30


def _pick_scene_hero_rgb(img_bgr: np.ndarray, bg_luma: float, scene_idx: int) -> tuple[int, int, int]:
    """Pick a distinct, scene-harmonized high-contrast RGB color guaranteed readable against `bg_luma`."""
    small = cv2.resize(img_bgr, (160, 90))
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    mask = (hsv[:, :, 1] > 45) & (hsv[:, :, 2] > 60)
    dom_h = float(np.median(hsv[:, :, 0][mask])) * 2.0 if mask.sum() > 20 else 30.0  # 0..360 deg

    # Curated distinct jewel palettes per scene mood (never low-contrast dark brown on medium twilight skies!)
    if bg_luma > 0.60:
        # Genuinely bright sky/sunbeam/clouds -> deep, rich, high-saturation dark jewel/earth tones (zero black shadow needed!)
        dark_jewels = [
            (92, 38, 14),    # Warm Temple Bronze (sunrise mist)
            (158, 28, 18),   # Fiery Vermilion Crimson (golden flames / sunbeams)
            (28, 52, 108),   # Deep Mountain Sapphire (high contrast white sky)
            (126, 20, 44),   # Sacred Maroon Garnet (bright cloud apex)
            (72, 44, 18),    # Rich Sandalwood Umber
        ]
        # Bias blue sky -> bronze/crimson, golden sky -> vermilion/sapphire/garnet, keeping adjacent scenes distinct
        shift = 1 if (15 <= dom_h <= 55) else (2 if dom_h > 170 else 0)
        return dark_jewels[(scene_idx + shift) % len(dark_jewels)]

    # Dark/moody night/temple sky -> unique vibrant luminous highlights per scene (never all identical blue!)
    light_jewels = [
        (255, 214, 108),  # Radiant Sacred Gold
        (194, 244, 214),  # Ethereal Mint-Pearl
        (188, 232, 255),  # Starlight Ice-Blue (cool moonlight indigo like RAMDOOT)
        (255, 194, 136),  # Glowing Diya Amber-Peach
        (248, 224, 184),  # Warm Ivory-Champagne
    ]
    if 195 <= dom_h <= 255 and (scene_idx % 2 == 1):
        # Moonlight blue bias only alternates so cool adjacent scenes still get gold/mint/peach variety
        return light_jewels[(scene_idx // 2) % len(light_jewels) if scene_idx != 5 else 2]
    return light_jewels[scene_idx % len(light_jewels)]


def _render_hinglish_cards(
    items: list[tuple[str, tuple[int, int, int], bool, int, str, int, bool]],
) -> list[np.ndarray]:
    """Render ultra-modern Hinglish display & lyric typography via headless Chromium with dynamic sizing."""
    from playwright.sync_api import sync_playwright

    out_cards: list[np.ndarray] = []
    brand_css = get_brand_font_face_css()
    with sync_playwright() as p:
        browser = None
        for ch in ("chrome", "msedge", None):
            try:
                browser = p.chromium.launch(headless=True, channel=ch) if ch else p.chromium.launch(headless=True)
                break
            except Exception:
                browser = None
        if browser is None:
            raise RuntimeError("No Chromium/Chrome/Edge found.")

        page = browser.new_page(viewport={"width": 2450, "height": 760}, device_scale_factor=1)
        for text, rgb_triplet, is_hero, max_w, align, font_px, is_bright_bg in items:
            if not str(text or "").strip():
                out_cards.append(np.zeros((2, 2, 4), dtype=np.uint8))
                continue
            tr, tg, tb = rgb_triplet
            safe_txt = html.escape(text.upper() if is_hero else text)
            cur_px = font_px
            for _fit in range(7):
                if is_hero:
                    # Zero black blurry shadows below text; high contrast comes purely from deep-on-bright / bright-on-dark color!
                    shd = "none" if is_bright_bg else f"0 0 22px rgba({tr},{tg},{tb},0.32)"
                    css = f"""
                      display:inline-block; white-space:nowrap; padding:18px 28px;
                      font-family: 'ETImpact', 'Impact', 'Anton', 'Arial Narrow', 'Liberation Sans Narrow', sans-serif;
                      font-weight: 900; font-size: {cur_px}px; line-height: 0.92;
                      letter-spacing: 4px; text-align: {align};
                      color: rgba({tr}, {tg}, {tb}, 0.96);
                      text-shadow: {shd};
                    """
                else:
                    # Adaptive ink with strict single-line nowrap guarantee (no multi-line spillover!)
                    if is_bright_bg:
                        sub_col = "#1A110B"
                        sub_shd = "0 1px 10px rgba(255,252,245,0.85)"
                    else:
                        sub_col = "#FFFDF7"
                        sub_shd = "0 2px 10px rgba(0,0,0,0.92), 0 0 18px rgba(0,0,0,0.58)"
                    css = f"""
                      display:inline-block; white-space:nowrap; padding:12px 20px;
                      font-family: 'ETBold', 'Montserrat', 'Lato', 'Segoe UI', sans-serif;
                      font-weight: 700; font-size: {cur_px}px; line-height: 1.20;
                      letter-spacing: 0.9px; text-align: {align};
                      color: {sub_col};
                      text-shadow: {sub_shd};
                    """
                doc = f"""<!doctype html><html><head><meta charset="utf-8"><style>
                {brand_css}
                html, body {{ margin:0; padding:0; background:transparent; }}
                #c {{ {css} }}
                </style></head><body><div id="c">{safe_txt}</div></body></html>"""
                page.set_content(doc)
                bb = page.locator("#c").bounding_box()
                limit_w = 2360 if not is_hero else max(900, max_w)
                eff_w = min(limit_w, max(1400, max_w)) if not is_hero else max_w
                if not bb or bb["width"] <= eff_w or cur_px <= (34 if not is_hero else 118):
                    break
                cur_px = max(34 if not is_hero else 118, int(cur_px * (eff_w / max(1.0, bb["width"])) * 0.96))
            png = page.locator("#c").screenshot(omit_background=True)
            bgra = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
            out_cards.append(bgra)
        browser.close()
    return out_cards


def _prep_rgba(bgra: np.ndarray) -> tuple[np.ndarray, np.ndarray, tuple[int, int, int, int]]:
    """Pre-split contiguous uint8 BGR, float32 [0..1] alpha, and tight opaque bounding box once at load."""
    a_u8 = bgra[:, :, 3]
    nz = cv2.findNonZero((a_u8 > 2).astype(np.uint8))
    if nz is None:
        return (
            np.zeros((1, 1, 3), dtype=np.uint8),
            np.zeros((1, 1), dtype=np.float32),
            (0, 0, 0, 0),
        )
    bx, by, bw, bh = cv2.boundingRect(nz)
    bgr = np.ascontiguousarray(bgra[:, :, :3])
    alpha_f = np.ascontiguousarray(a_u8.astype(np.float32) * np.float32(1.0 / 255.0))
    return bgr, alpha_f, (bx, by, bx + bw, by + bh)


def _alpha_blit(canvas: np.ndarray, overlay: np.ndarray | tuple, x: int, y: int, opacity: float = 1.0) -> None:
    if opacity <= 0.01:
        return
    if isinstance(overlay, tuple):
        bgr, alpha_f, (bx0, by0, bx1, by1) = overlay
    else:
        bgr, alpha_f, (bx0, by0, bx1, by1) = _prep_rgba(overlay)
    if bx1 <= bx0 or by1 <= by0:
        return
    # Intersect shifted tight opaque box against screen bounds (W x H)
    sx0 = max(bx0, -x)
    sy0 = max(by0, -y)
    sx1 = min(bx1, W - x)
    sy1 = min(by1, H - y)
    if sx0 >= sx1 or sy0 >= sy1:
        return
    dx0, dy0 = x + sx0, y + sy0
    dx1, dy1 = x + sx1, y + sy1
    src_c = bgr[sy0:sy1, sx0:sx1]
    a_sub = alpha_f[sy0:sy1, sx0:sx1]
    if opacity < 0.999:
        a_sub = a_sub * np.float32(opacity)
    roi = canvas[dy0:dy1, dx0:dx1]
    roi[:] = cv2.blendLinear(src_c, roi, a_sub, np.float32(1.0) - a_sub)


def _detect_outer_border_box(bgr: np.ndarray) -> tuple[int, int, int, int] | None:
    """Detect accidental uniform/light matte painting frames printed around 16:9 artwork and return tight crop box."""
    h, w = bgr.shape[:2]
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    # Check outer margins (up to 9% on each side) for low-detail cream/matte border bands
    max_y = max(4, int(h * 0.09))
    max_x = max(6, int(w * 0.09))
    row_std = gray.std(axis=1)
    row_med = np.median(gray, axis=1)
    col_std = gray.std(axis=0)
    col_med = np.median(gray, axis=0)

    def _edge_cut(stds: np.ndarray, meds: np.ndarray, limit: int, from_end: bool) -> int:
        seq = range(limit) if not from_end else range(len(stds) - 1, len(stds) - 1 - limit, -1)
        cut = 0
        for step_i, idx in enumerate(seq):
            if stds[idx] < 20.0 and (meds[idx] > 185.0 or meds[idx] < 16.0):
                cut = step_i + 1
            else:
                break
        return cut

    y0 = _edge_cut(row_std, row_med, max_y, False)
    y1_cut = _edge_cut(row_std, row_med, max_y, True)
    x0 = _edge_cut(col_std, col_med, max_x, False)
    x1_cut = _edge_cut(col_std, col_med, max_x, True)
    if max(y0, y1_cut, x0, x1_cut) < 8:
        return None
    ny0, ny1 = y0 + 2, h - y1_cut - 2
    nx0, nx1 = x0 + 2, w - x1_cut - 2
    if (ny1 - ny0) < int(h * 0.78) or (nx1 - nx0) < int(w * 0.78):
        return None
    return nx0, ny0, nx1, ny1


def _upscale_crisp_2k(img: np.ndarray, *, has_alpha: bool = False, min_w: int = 2688) -> np.ndarray:
    """Upscale <2K source imagery cleanly via Lanczos4 + studio micro-clarity sharpen so 2K zoom pans stay razor-sharp."""
    h, w = img.shape[:2]
    if w >= min_w:
        return img
    scale = min_w / max(1, w)
    nw, nh = int(round(w * scale)), int(round(h * scale))
    up = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_LANCZOS4)
    if has_alpha and up.ndim == 3 and up.shape[2] == 4:
        rgb = up[:, :, :3]
        blur = cv2.GaussianBlur(rgb, (0, 0), 1.2)
        up[:, :, :3] = cv2.addWeighted(rgb, 1.24, blur, -0.24, 0)
        return up
    blur = cv2.GaussianBlur(up, (0, 0), 1.25)
    return cv2.addWeighted(up, 1.26, blur, -0.26, 0)


def _warp_bg_subpixel(src_bgr: np.ndarray, cx_norm: float, cy_norm: float, zoom: float) -> np.ndarray:
    """Floating-point subpixel zoom & pan into (W, H) via bicubic warpAffine (crisp brushwork, zero blur/shake)."""
    sh, sw = src_bgr.shape[:2]
    view_w = max(32.0, (sw * 0.90) / zoom)
    view_h = max(18.0, (sh * 0.90) / zoom)
    vx0 = max(0.0, min(sw - view_w, cx_norm * sw - view_w * 0.5))
    vy0 = max(0.0, min(sh - view_h, cy_norm * sh - view_h * 0.5))
    sx = W / view_w
    sy = H / view_h
    M = np.array([[sx, 0.0, -vx0 * sx], [0.0, sy, -vy0 * sy]], dtype=np.float32)
    return cv2.warpAffine(src_bgr, M, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def _blit_parallax_rgba(
    canvas: np.ndarray,
    prepped: tuple[np.ndarray, np.ndarray, tuple[int, int, int, int]],
    cx_norm: float,
    cy_norm: float,
    zoom: float,
    offset_x_frac: float,
    offset_y_frac: float,
    opacity: float = 1.0,
) -> None:
    """Subpixel floating-point Z-parallax composite via warpAffine + C++ cv2.blendLinear (zero shake)."""
    if opacity <= 0.01:
        return
    bgr, alpha_f, (bx0, by0, bx1, by1) = prepped
    if bx1 <= bx0 or by1 <= by0:
        return
    sh, sw = bgr.shape[:2]
    view_w = max(32.0, (sw * 0.90) / zoom)
    view_h = max(18.0, (sh * 0.90) / zoom)
    vx0 = max(0.0, min(sw - view_w, cx_norm * sw - view_w * 0.5 + offset_x_frac * sw))
    vy0 = max(0.0, min(sh - view_h, cy_norm * sh - view_h * 0.5 + offset_y_frac * sh))
    vx1, vy1 = vx0 + view_w, vy0 + view_h

    if vx1 <= bx0 or vx0 >= bx1 or vy1 <= by0 or vy0 >= by1:
        return

    sx = W / view_w
    sy = H / view_h
    dx0 = max(0, min(W - 2, int(math.floor((max(vx0, float(bx0)) - vx0) * sx))))
    dy0 = max(0, min(H - 2, int(math.floor((max(vy0, float(by0)) - vy0) * sy))))
    dx1 = max(dx0 + 2, min(W, int(math.ceil((min(vx1, float(bx1)) - vx0) * sx))))
    dy1 = max(dy0 + 2, min(H, int(math.ceil((min(vy1, float(by1)) - vy0) * sy))))
    tw, th = dx1 - dx0, dy1 - dy0

    # Warp directly into tight output box (dx0..dx1, dy0..dy1) with crisp bicubic subpixel continuity
    M = np.array([[sx, 0.0, -vx0 * sx - dx0], [0.0, sy, -vy0 * sy - dy0]], dtype=np.float32)
    src_c = cv2.warpAffine(bgr, M, (tw, th), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))
    a_sub = cv2.warpAffine(alpha_f, M, (tw, th), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=0.0)
    a_sub = np.clip(a_sub, 0.0, 1.0)
    if opacity < 0.999:
        a_sub = a_sub * np.float32(opacity)
    roi = canvas[dy0:dy1, dx0:dx1]
    roi[:] = cv2.blendLinear(src_c, roi, a_sub, np.float32(1.0) - a_sub)


def _vignette_array(w: int, h: int) -> np.ndarray:
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx - w * 0.5) / (w * 0.5)
    ny = (yy - h * 0.5) / (h * 0.5)
    r = np.sqrt(nx * nx + ny * ny)
    return np.clip(1.0 - 0.52 * np.power(np.clip(r - 0.38, 0.0, 1.5), 1.6), 0.28, 1.0)[:, :, None]


_FEET_LYRIC_RE = re.compile(r"\b(?:charan|charanon|paon|pairo|pairon|paduka|qadam|kadam|ghungroo|nupur)\b", re.I)


def _clamp_face_safe_waypoints(
    waypoints: list[tuple[float, float, float, float]],
    anchors: dict,
    allow_feet_pan: bool,
) -> list[tuple[float, float, float, float]]:
    """Keep divine face & crown cleanly framed unless lyrics explicitly refer to feet/charan."""
    if allow_feet_pan:
        f_cx = float(anchors.get("face_cx", 0.50))
        f_cy = float(anchors.get("face_cy", 0.30))
        feet_y = float(anchors.get("feet_cy", 0.72))
        return [(0.0, f_cx, f_cy, 1.08), (0.45, f_cx, feet_y, 1.24), (0.78, f_cx, f_cy, 1.16), (1.0, 0.50, max(0.32, f_cy), 1.04)]
    max_cy = max(0.42, float(anchors.get("face_cy", 0.30)) + 0.08)
    safe: list[tuple[float, float, float, float]] = []
    for tf, cx, cy, z in waypoints:
        # Enforce upper viewport bound so zoomed view NEVER cuts top head/crown
        safe_view_h = 0.90 / max(1.0, z)
        crown_guard_cy = max(0.24, float(anchors.get("head_top", 0.10)) + safe_view_h * 0.44)
        clamped_cy = max(0.24, min(max_cy, crown_guard_cy if z > 1.08 else cy))
        safe.append((tf, cx, clamped_cy, z))
    return safe


def _build_face_safe_camera_paths(anchors: dict, scene_idx: int, allow_feet_pan: bool) -> list[tuple[float, float, float, float]]:
    fx = float(anchors.get("face_cx", 0.50))
    fy = float(anchors.get("face_cy", 0.30))
    left_x = max(0.30, fx - 0.14)
    right_x = min(0.70, fx + 0.14)
    presets = [
        [(0.0, fx, fy, 1.26), (0.42, 0.50, max(0.34, fy + 0.04), 1.03), (0.78, left_x, fy, 1.18), (1.0, fx, fy + 0.02, 1.05)],
        [(0.0, 0.50, max(0.34, fy), 1.02), (0.38, fx, fy, 1.24), (0.72, right_x, fy + 0.03, 1.18), (1.0, 0.50, max(0.34, fy), 1.03)],
        [(0.0, left_x, fy, 1.20), (0.48, fx, fy, 1.04), (0.80, right_x, fy + 0.02, 1.22), (1.0, fx, fy + 0.02, 1.04)],
        [(0.0, fx, min(0.46, fy + 0.10), 1.22), (0.46, fx, fy, 1.18), (0.82, 0.50, max(0.34, fy), 1.02), (1.0, fx, fy, 1.08)],
        [(0.0, right_x, fy + 0.02, 1.22), (0.45, 0.50, max(0.34, fy), 1.03), (0.78, fx, fy, 1.25), (1.0, 0.50, max(0.34, fy), 1.02)],
        [(0.0, 0.50, max(0.34, fy), 1.04), (0.42, left_x, fy + 0.03, 1.18), (0.74, fx, fy, 1.24), (1.0, right_x, fy, 1.06)],
    ]
    return _clamp_face_safe_waypoints(presets[scene_idx % len(presets)], anchors, allow_feet_pan)


_DEFAULT_CAMERA_PATHS: list[list[tuple[float, float, float, float]]] = [
    # Face-safe defaults (no blind pan down below chest/waist)
    [(0.0, 0.56, 0.32, 1.26), (0.36, 0.50, 0.38, 1.02), (0.72, 0.38, 0.34, 1.22), (1.0, 0.50, 0.36, 1.04)],
    [(0.0, 0.42, 0.34, 1.24), (0.40, 0.50, 0.36, 1.02), (0.74, 0.62, 0.32, 1.26), (1.0, 0.48, 0.36, 1.03)],
]


def _eval_camera_path(waypoints: list[tuple[float, float, float, float]], s_frac: float) -> tuple[float, float, float]:
    """Interpolate kinetic (cx_norm, cy_norm, zoom) with C2 quintic easing across random/varied focal spots."""
    f = max(0.0, min(1.0, s_frac))
    for k in range(len(waypoints) - 1):
        t0, x0, y0, z0 = waypoints[k]
        t1, x1, y1, z1 = waypoints[k + 1]
        if f <= t1 or k == len(waypoints) - 2:
            span = max(1e-5, t1 - t0)
            u = max(0.0, min(1.0, (f - t0) / span))
            e = u * u * u * (u * (6.0 * u - 15.0) + 10.0)
            return x0 + (x1 - x0) * e, y0 + (y1 - y0) * e, z0 + (z1 - z0) * e
    _, x, y, z = waypoints[-1]
    return x, y, z


def build_modern_video(
    scenes_manifest: list[dict],
    audio_path: Path,
    lyric_events: list[dict],
    logo_path: Path,
    out_mp4: Path,
    encoder: str = "h264_nvenc",
) -> Path:
    """Assemble final 2K modern Hinglish lyrical video.

    Each entry in scenes_manifest has:
      - type: 'video' or 'layered' or 'image'
      - bg_path: Path to 16:9 image OR mp4 video
      - fg_path: Optional Path to transparent RGBA foreground cutout (from gflow image layers)
      - hero_word: Short uppercase Hinglish display word
      - layout: 'center' | 'left' | 'right' (character/subject emphasis side)
      - beat_shake: bool (apply gentle damped impact shake on scene entry)
    """
    dur = float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(audio_path)],
        text=True,
    ).strip())
    total_frames = int(round(dur * FPS))
    n_scenes = len(scenes_manifest)
    scene_dur = dur / n_scenes

    logo_raw = cv2.imread(str(logo_path), cv2.IMREAD_UNCHANGED)
    logo_prepped = None
    logo_size = (0, 0)
    if logo_raw is not None:
        lh, lw = logo_raw.shape[:2]
        ltw = 185
        logo_bgra = cv2.resize(logo_raw, (ltw, int(lh * (ltw / lw))), interpolation=cv2.INTER_AREA)
        logo_size = (logo_bgra.shape[1], logo_bgra.shape[0])
        logo_prepped = _prep_rgba(logo_bgra)

    # Pre-load backgrounds/videos, run CV blank-space layout analysis, & prep RGBA layers
    loaded_scenes = []
    hero_colors_rgb = []
    tints = []
    scene_layouts = []
    for si_idx, sc in enumerate(scenes_manifest):
        fg_arr = None
        if sc.get("fg_path") and Path(sc["fg_path"]).exists():
            fg_raw = cv2.imread(str(sc["fg_path"]), cv2.IMREAD_UNCHANGED)
            if fg_raw is not None and fg_raw.ndim == 3 and fg_raw.shape[2] == 4:
                fg_raw = _upscale_crisp_2k(fg_raw, has_alpha=True)
                fg_arr = _prep_rgba(fg_raw)

        prop_arrs = []
        for pp in sc.get("prop_paths") or []:
            if Path(pp).exists():
                pr_raw = cv2.imread(str(pp), cv2.IMREAD_UNCHANGED)
                if pr_raw is not None and pr_raw.ndim == 3 and pr_raw.shape[2] == 4:
                    pr_raw = _upscale_crisp_2k(pr_raw, has_alpha=True)
                    prop_arrs.append(_prep_rgba(pr_raw))

        if sc["type"] == "video" and Path(sc["bg_path"]).exists():
            cap = cv2.VideoCapture(str(sc["bg_path"]))
            vframes = []
            while True:
                ok, vf = cap.read()
                if not ok:
                    break
                vh, vw = vf.shape[:2]
                vframes.append(_upscale_crisp_2k(vf[int(vh * 0.02):int(vh * 0.945), int(vw * 0.028):int(vw * 0.953)].copy(), min_w=2560))
            cap.release()
            if len(vframes) > 2:
                vframes = vframes + vframes[-2:0:-1]
            sample_im = vframes[0] if vframes else np.zeros((720, 1280, 3), dtype=np.uint8)
            anchors = detect_subject_anchors(sample_im, None)
            lay = analyze_video_scene_layout(sample_im, sc["hero_word"], None)
            hero_rgb = _pick_scene_hero_rgb(sample_im, lay["hero"]["luma"], si_idx)
            loaded_scenes.append({"kind": "video", "frames": vframes, "fg": fg_arr, "props": prop_arrs, "anchors": anchors, **sc})
        else:
            bg_img = cv2.imread(str(sc["bg_path"]))
            crop_box = _detect_outer_border_box(bg_img)
            if crop_box is not None:
                cx0, cy0, cx1, cy1 = crop_box
                bg_img = bg_img[cy0:cy1, cx0:cx1]
                if sc.get("fg_path") and Path(sc["fg_path"]).exists():
                    fg_raw2 = cv2.imread(str(sc["fg_path"]), cv2.IMREAD_UNCHANGED)
                    if fg_raw2 is not None and fg_raw2.ndim == 3 and fg_raw2.shape[2] == 4:
                        fh2, fw2 = fg_raw2.shape[:2]
                        bh2, bw2 = cv2.imread(str(sc["bg_path"])).shape[:2]
                        fx0, fy0 = int(round(cx0 * fw2 / max(1, bw2))), int(round(cy0 * fh2 / max(1, bh2)))
                        fx1, fy1 = int(round(cx1 * fw2 / max(1, bw2))), int(round(cy1 * fh2 / max(1, bh2)))
                        fg_arr = _prep_rgba(_upscale_crisp_2k(fg_raw2[fy0:fy1, fx0:fx1], has_alpha=True))
            bg_raw = _upscale_crisp_2k(bg_img)
            bh_n, bw_n = bg_raw.shape[:2]
            fg_subject_alpha = cv2.resize(fg_arr[1], (bw_n, bh_n), interpolation=cv2.INTER_LINEAR) if fg_arr is not None else None
            fg_alpha_combined = fg_subject_alpha
            anchors = detect_subject_anchors(bg_raw, fg_subject_alpha)
            lay = analyze_video_scene_layout(bg_raw, sc["hero_word"], fg_alpha_combined)
            hero_rgb = _pick_scene_hero_rgb(bg_raw, lay["hero"]["luma"], si_idx)

            is_single_cutout = bool(sc.get("is_single_image_cutout", True)) and not prop_arrs
            if fg_arr is not None and not is_single_cutout and fg_subject_alpha is not None:
                # Subtle clean inpainting behind RGBA foreground cutout so independent 2.5D depth parallax never exposes ghost seams
                union_m = (fg_subject_alpha > 0.42).astype(np.uint8)
                iw, ih = 1280, 720
                mask_s = cv2.resize(union_m * 255, (iw, ih), interpolation=cv2.INTER_NEAREST)
                mask_s = cv2.dilate(mask_s, np.ones((5, 5), np.uint8), iterations=1)
                bg_s = cv2.resize(bg_raw, (iw, ih), interpolation=cv2.INTER_AREA)
                inp_s = cv2.inpaint(bg_s, mask_s, 7, cv2.INPAINT_TELEA)
                inp_s = cv2.GaussianBlur(inp_s, (5, 5), 0)
                inp_full = cv2.resize(inp_s, (bw_n, bh_n), interpolation=cv2.INTER_CUBIC)
                mask_full = cv2.resize(mask_s, (bw_n, bh_n), interpolation=cv2.INTER_LINEAR).astype(np.float32) * np.float32(1.0 / 255.0)
                mask_full = cv2.GaussianBlur(mask_full, (9, 9), 0)[:, :, None]
                bg_raw = np.clip(inp_full.astype(np.float32) * mask_full + bg_raw.astype(np.float32) * (1.0 - mask_full), 0, 255).astype(np.uint8)
            vig_native = _vignette_array(bw_n, bh_n)
            bg_vig = np.clip(bg_raw.astype(np.float32) * vig_native, 0, 255).astype(np.uint8)
            loaded_scenes.append({"kind": "image", "bg": bg_vig, "fg": fg_arr, "props": prop_arrs, "lock_fg": is_single_cutout, "anchors": anchors, **sc})

        scene_layouts.append(lay)
        hero_colors_rgb.append(hero_rgb)
        tints.append(np.full((H, W, 3), (hero_rgb[2], hero_rgb[1], hero_rgb[0]), dtype=np.uint8))
        h_l, s_l = lay["hero"], lay["subtitle"]
        print(
            f"[layout] {sc.get('id', '?')}: hero='{sc['hero_word']}' zone={h_l['zone']} px={h_l['font_px']} rgb={hero_rgb} "
            f"behind_fg={h_l['behind_fg']} (luma={h_l['luma']:.2f}) | sub={s_l['zone']} px={s_l['font_px']} sub_luma={s_l.get('luma', 0.4):.2f}"
        )

    # Render Hinglish Hero Banners & Synced Lyric Cards via Chromium with CV contrast colors
    render_jobs: list[tuple[str, tuple[int, int, int], bool, int, str, int, bool]] = []
    for i in range(n_scenes):
        hl = scene_layouts[i]["hero"]
        max_px = int(round((hl["x1"] - hl["x0"]) * W))
        render_jobs.append((scenes_manifest[i]["hero_word"], hero_colors_rgb[i], True, max(420, max_px), hl["align"], hl["font_px"], bool(hl["luma"] > 0.60)))

    ev_scene_idx: list[int] = []
    for ev in lyric_events:
        mid_t = 0.5 * (ev["start"] + ev["end"])
        si = min(n_scenes - 1, int(mid_t / scene_dur))
        ev_scene_idx.append(si)
        sl = scene_layouts[si]["subtitle"]
        max_px = int(round((sl["x1"] - sl["x0"]) * W))
        render_jobs.append((ev["text"], hero_colors_rgb[si], False, max(680, max_px), sl["align"], sl["font_px"], bool(sl.get("luma", 0.4) > 0.62 and sl.get("luma_min", 0.0) > 0.42)))

    cards = _render_hinglish_cards(render_jobs)
    hero_cards = [_prep_rgba(c) for c in cards[:n_scenes]]
    hero_shapes = [(c.shape[1], c.shape[0]) for c in cards[:n_scenes]]
    lyric_cards = [_prep_rgba(c) for c in cards[n_scenes:]]
    lyric_shapes = [(c.shape[1], c.shape[0]) for c in cards[n_scenes:]]

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    enc_flags = (
        ["-c:v", "h264_nvenc", "-preset", "p5", "-cq", "17", "-maxrate", "18000k", "-bufsize", "36000k"]
        if encoder == "h264_nvenc"
        else ["-c:v", "libx264", "-preset", "faster", "-crf", "17", "-maxrate", "18000k", "-bufsize", "36000k"]
    )
    cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-i", str(audio_path),
        "-map", "0:v", "-map", "1:a",
        *enc_flags, "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
        str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    scene_paths: list[list[tuple[float, float, float, float]]] = []
    for si_i in range(n_scenes):
        st_sec, en_sec = si_i * scene_dur, (si_i + 1) * scene_dur
        sc_text = " ".join(
            ev.get("text", "") for ev in (lyric_events or [])
            if float(ev.get("end", 0.0)) >= st_sec and float(ev.get("start", 0.0)) <= en_sec
        )
        feet_cue = bool(_FEET_LYRIC_RE.search(sc_text))
        sc_custom = loaded_scenes[si_i].get("camera_waypoints")
        if sc_custom:
            scene_paths.append(_clamp_face_safe_waypoints(sc_custom, loaded_scenes[si_i].get("anchors", {}), feet_cue))
        else:
            scene_paths.append(_build_face_safe_camera_paths(loaded_scenes[si_i].get("anchors", {}), si_i, feet_cue))

    cur_l = 0
    try:
        for f in range(total_frames):
            t = f / FPS
            si = min(n_scenes - 1, int(t / scene_dur))
            sc = loaded_scenes[si]
            s_t = t - si * scene_dur
            s_frac = min(1.0, s_t / scene_dur)

            # Face-safe smooth multi-waypoint camera motion (pans to feet ONLY on charan/paon lyric cues!)
            cam_pts = scene_paths[si]
            cx_norm, cy_norm, bg_zoom = _eval_camera_path(cam_pts, s_frac)

            if sc["kind"] == "video" and sc["frames"]:
                v_idx = int((s_t * FPS) % len(sc["frames"]))
                src_bg = sc["frames"][v_idx]
            else:
                src_bg = sc["bg"]

            frame = _warp_bg_subpixel(src_bg, cx_norm, cy_norm, bg_zoom)

            # Soft cross-dissolve warm glow bloom on scene switch (first 0.35s)
            if s_t < 0.35:
                fl = (1.0 - s_t / 0.35) ** 2 * 0.28
                frame = cv2.addWeighted(frame, 1.0 - fl, tints[si], fl, 0)

            lay = scene_layouts[si]
            hl = lay["hero"]
            sl = lay["subtitle"]
            show_hero = bool(str(sc.get("hero_word") or "").strip())

            def _blit_hero_banner() -> None:
                if not show_hero:
                    return
                hw_b, hh_b = hero_shapes[si]
                if hl["align"] == "center":
                    hx = int(round(0.5 * (hl["x0"] + hl["x1"]) * W)) - hw_b // 2
                elif hl["align"] == "left":
                    hx = int(round(hl["x0"] * W))
                else:
                    hx = int(round(hl["x1"] * W)) - hw_b
                hx += int(round((0.5 - cx_norm) * 70))
                hy = int(round(hl["y0"] * H)) + int(round((0.5 - cy_norm) * 35))
                hx = max(24, min(W - hw_b - 24, hx))
                hy = max(24, min(H - hh_b - 24, hy))
                op = min(0.95 if hl["behind_fg"] else 0.86, s_t * 2.4)
                _alpha_blit(frame, hero_cards[si], hx, hy, opacity=op)

            # Draw Hero Word BEHIND foreground ONLY when CV confirmed <= 24% occlusion (peeking cleanly!)
            if hl["behind_fg"]:
                _blit_hero_banner()

            # Layer 3: Cohesive Foreground Layer (locked 1:1 on single cutouts for ZERO blur halos; gentle parallax on true Flow layers)
            if sc.get("fg") is not None:
                if sc.get("lock_fg"):
                    _blit_parallax_rgba(frame, sc["fg"], cx_norm, cy_norm, bg_zoom, 0.0, 0.0, opacity=1.0)
                else:
                    _blit_parallax_rgba(
                        frame, sc["fg"], cx_norm, cy_norm, bg_zoom * 1.022,
                        (cx_norm - 0.5) * 0.008,
                        (cy_norm - 0.5) * 0.008,
                        opacity=1.0,
                    )

            # Layer 3b: Independent Transparent RGBA Props (smooth steady parallax, ZERO oscillation shake!)
            for pi, pr in enumerate(sc.get("props") or []):
                _blit_parallax_rgba(
                    frame, pr, cx_norm, cy_norm, bg_zoom * (1.072 + 0.015 * pi),
                    (cx_norm - 0.5) * 0.022,
                    (cy_norm - 0.5) * 0.021,
                    opacity=min(1.0, s_t * 2.5),
                )

            if not hl["behind_fg"]:
                _blit_hero_banner()

            # Layer 4: Synced Hinglish Lyrics in CV-verified calm blank pocket (always 100% readable)
            while lyric_events and cur_l < len(lyric_events) - 1 and t > lyric_events[cur_l]["end"]:
                cur_l += 1
            ev = lyric_events[cur_l] if lyric_events else None
            if ev is not None and ev["start"] <= t <= ev["end"]:
                lt = t - ev["start"]
                fin = min(1.0, lt / 0.28)
                fout = min(1.0, max(0.0, (ev["end"] - t) / 0.24))
                lop = min(fin, fout)
                l_dy = int((1.0 - (1.0 - fin) ** 3) * -22) + 22
                lc = lyric_cards[cur_l]
                lw_c, lh_c = lyric_shapes[cur_l]
                esl = scene_layouts[ev_scene_idx[cur_l]]["subtitle"]
                if esl["align"] == "center":
                    lx = int(round(0.5 * (esl["x0"] + esl["x1"]) * W)) - lw_c // 2
                elif esl["align"] == "left":
                    lx = int(round(esl["x0"] * W))
                else:
                    lx = int(round(esl["x1"] * W)) - lw_c
                ly = int(round(esl["y0"] * H)) + l_dy
                lx = max(48, min(W - lw_c - 48, lx))
                ly = max(36, min(H - lh_c - 56, ly))
                _alpha_blit(frame, lc, lx, ly, opacity=lop)

            # Layer 5: Full-bleed edge-to-edge cinema finish (zero dark border box) + Top-Right Endless Tape Logo
            if logo_prepped is not None:
                _alpha_blit(frame, logo_prepped, W - logo_size[0] - 54, 44, opacity=0.92)

            proc.stdin.write(frame.tobytes())
    finally:
        if proc.stdin:
            proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg exited with {ret}")
    return out_mp4
