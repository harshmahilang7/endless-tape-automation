"""Modern 2K Mythological Hinglish Lyrical & 2.5D Compositor (Wahi Abhimanyu / Wahi Ravan Style).

Key Features:
  - Hinglish Lyrics synced directly to Whisper vocal timestamps via phonetic/LLM match
  - Modern condensed display typography ('Bebas Neue' / 'Impact') BEHIND separated foreground layer
  - Clean white/gold serif Hinglish lyric sub-lines ('Cinzel' / 'Georgia') opposite character
  - True Zoom-In (text/detail push) -> Zoom-Out (wide character reveal) camera choreography
  - Supports both gflow `image layers` RGBA splits (0 credits) AND `veo-lite` i2v clips (when credits > 100)
  - Zero old-fashioned falling dots; optional damped beat shake ONLY on chorus transitions
  - Reverse-alpha Gemini watermark removal + Top-Right Endless Tape logo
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
from PIL import Image, ImageDraw

W, H = 2560, 1440
FPS = 30


def _sample_scene_accent_bgr(img_bgr: np.ndarray) -> tuple[int, int, int]:
    small = cv2.resize(img_bgr, (160, 90))
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    mask = (hsv[:, :, 1] > 65) & (hsv[:, :, 2] > 95)
    if mask.sum() > 20:
        b, g, r = small[mask].mean(axis=0)
        mx = max(b, g, r, 1.0)
        sc = min(1.4, 240.0 / mx)
        return (int(min(255, b * sc)), int(min(255, g * sc)), int(min(255, r * sc)))
    return (95, 200, 255)


def _render_hinglish_cards(
    items: list[tuple[str, tuple[int, int, int], bool, int, str]],
) -> list[np.ndarray]:
    """Render ultra-modern Hinglish display & lyric typography via headless Chromium."""
    from playwright.sync_api import sync_playwright

    out_cards: list[np.ndarray] = []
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

        page = browser.new_page(viewport={"width": 2300, "height": 700}, device_scale_factor=1)
        for text, accent_bgr, is_hero, max_w, align in items:
            ab, ag, ar = accent_bgr
            safe_txt = html.escape(text.upper() if is_hero else text)
            if is_hero:
                # Massive ultra-tall condensed typography matching Wahi Abhimanyu behind character
                css = f"""
                  display:inline-block; max-width:{max_w}px; padding:24px 36px;
                  font-family: 'Impact', 'Anton', 'Arial Narrow', 'Bebas Neue', 'DejaVu Sans Condensed', sans-serif;
                  font-weight: 900; font-size: 250px; line-height: 0.94;
                  letter-spacing: 8px; text-align: {align};
                  color: rgba({min(255, ar + 50)}, {min(255, ag + 35)}, {max(60, ab)}, 0.88);
                  text-shadow: 0 12px 44px rgba(0,0,0,0.85), 0 0 52px rgba({ar},{ag},{ab},0.45);
                """
            else:
                # Crisp modern white serif Hinglish lyric sub-lines (clean high-contrast readability)
                css = f"""
                  display:inline-block; max-width:{max_w}px; padding:20px 30px;
                  font-family: 'Georgia', 'Liberation Serif', 'Times New Roman', 'DejaVu Serif', serif;
                  font-weight: 700; font-size: 62px; line-height: 1.32;
                  letter-spacing: 1.5px; text-align: {align};
                  color: #FFFDF7;
                  text-shadow: 0 3px 6px rgba(0,0,0,0.95), 0 8px 26px rgba(0,0,0,0.95), 0 0 20px rgba({ar},{ag},{ab},0.35);
                """
            doc = f"""<!doctype html><html><head><meta charset="utf-8"><style>
            html, body {{ margin:0; padding:0; background:transparent; }}
            #c {{ {css} }}
            </style></head><body><div id="c">{safe_txt}</div></body></html>"""
            page.set_content(doc)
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
    """Fast O(1) bbox-intersecting Z-parallax composite via C++ cv2.blendLinear."""
    if opacity <= 0.01:
        return
    bgr, alpha_f, (bx0, by0, bx1, by1) = prepped
    if bx1 <= bx0 or by1 <= by0:
        return
    sh, sw = bgr.shape[:2]
    view_w = max(32, int(sw * 0.88 / zoom))
    view_h = max(18, int(sh * 0.88 / zoom))
    vx0 = max(0, min(sw - view_w, int(cx_norm * sw - view_w * 0.5 + offset_x_frac * sw)))
    vy0 = max(0, min(sh - view_h, int(cy_norm * sh - view_h * 0.5 + offset_y_frac * sh)))
    vx1, vy1 = vx0 + view_w, vy0 + view_h

    ix0, iy0 = max(vx0, bx0), max(vy0, by0)
    ix1, iy1 = min(vx1, bx1), min(vy1, by1)
    if ix0 >= ix1 or iy0 >= iy1:
        return

    dx0 = int(round((ix0 - vx0) * W / view_w))
    dy0 = int(round((iy0 - vy0) * H / view_h))
    dx1 = max(dx0 + 2, min(W, int(round((ix1 - vx0) * W / view_w))))
    dy1 = max(dy0 + 2, min(H, int(round((iy1 - vy0) * H / view_h))))
    tw, th = dx1 - dx0, dy1 - dy0
    src_c = cv2.resize(bgr[iy0:iy1, ix0:ix1], (tw, th), interpolation=cv2.INTER_LINEAR)
    a_sub = cv2.resize(alpha_f[iy0:iy1, ix0:ix1], (tw, th), interpolation=cv2.INTER_LINEAR)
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


_DEFAULT_CAMERA_PATHS: list[list[tuple[float, float, float, float]]] = [
    # (t_frac, cx_norm, cy_norm, zoom) — smooth multi-target Zoom-In <-> Zoom-Out travel
    [(0.0, 0.66, 0.36, 1.32), (0.36, 0.50, 0.50, 1.02), (0.72, 0.34, 0.62, 1.28), (1.0, 0.52, 0.48, 1.04)],
    [(0.0, 0.35, 0.60, 1.30), (0.40, 0.50, 0.46, 1.02), (0.74, 0.68, 0.38, 1.34), (1.0, 0.48, 0.52, 1.03)],
    [(0.0, 0.50, 0.50, 1.02), (0.32, 0.64, 0.40, 1.36), (0.68, 0.36, 0.44, 1.24), (1.0, 0.50, 0.50, 1.01)],
    [(0.0, 0.52, 0.34, 1.34), (0.35, 0.36, 0.58, 1.18), (0.70, 0.50, 0.50, 1.02), (1.0, 0.66, 0.46, 1.28)],
    [(0.0, 0.62, 0.62, 1.28), (0.38, 0.50, 0.44, 1.02), (0.72, 0.40, 0.34, 1.35), (1.0, 0.50, 0.52, 1.03)],
    [(0.0, 0.38, 0.36, 1.32), (0.35, 0.64, 0.56, 1.22), (0.70, 0.50, 0.48, 1.02), (1.0, 0.46, 0.42, 1.26)],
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

    matte_im = Image.new("L", (W, H), 0)
    ImageDraw.Draw(matte_im).rounded_rectangle([12, 12, W - 12, H - 12], radius=34, fill=255)
    matte_u8 = np.array(matte_im, dtype=np.uint8)
    csz = 48
    corner_tl = (matte_u8[:csz, :csz] == 0)
    corner_tr = (matte_u8[:csz, -csz:] == 0)
    corner_bl = (matte_u8[-csz:, :csz] == 0)
    corner_br = (matte_u8[-csz:, -csz:] == 0)

    logo_raw = cv2.imread(str(logo_path), cv2.IMREAD_UNCHANGED)
    logo_prepped = None
    logo_size = (0, 0)
    if logo_raw is not None:
        lh, lw = logo_raw.shape[:2]
        ltw = 185
        logo_bgra = cv2.resize(logo_raw, (ltw, int(lh * (ltw / lw))), interpolation=cv2.INTER_AREA)
        logo_size = (logo_bgra.shape[1], logo_bgra.shape[0])
        logo_prepped = _prep_rgba(logo_bgra)

    # Pre-load backgrounds/videos and pre-split transparent foreground layers ONCE
    loaded_scenes = []
    accents = []
    tints = []
    for sc in scenes_manifest:
        fg_arr = None
        if sc.get("fg_path") and Path(sc["fg_path"]).exists():
            fg_raw = cv2.imread(str(sc["fg_path"]), cv2.IMREAD_UNCHANGED)
            if fg_raw is not None and fg_raw.ndim == 3 and fg_raw.shape[2] == 4:
                fg_arr = _prep_rgba(fg_raw)

        prop_arrs = []
        for pp in sc.get("prop_paths") or []:
            if Path(pp).exists():
                pr_raw = cv2.imread(str(pp), cv2.IMREAD_UNCHANGED)
                if pr_raw is not None and pr_raw.ndim == 3 and pr_raw.shape[2] == 4:
                    prop_arrs.append(_prep_rgba(pr_raw))

        if sc["type"] == "video" and Path(sc["bg_path"]).exists():
            cap = cv2.VideoCapture(str(sc["bg_path"]))
            vframes = []
            while True:
                ok, vf = cap.read()
                if not ok:
                    break
                # Trim subtle corner 'Veo' watermark safely while keeping 16:9 composition at native ~720p size
                vh, vw = vf.shape[:2]
                vframes.append(vf[int(vh * 0.02):int(vh * 0.945), int(vw * 0.028):int(vw * 0.953)].copy())
            cap.release()
            # Ping-pong for seamless continuous video loop without hard jump
            if len(vframes) > 2:
                vframes = vframes + vframes[-2:0:-1]
            sample_im = vframes[0] if vframes else np.zeros((720, 1280, 3), dtype=np.uint8)
            acc = _sample_scene_accent_bgr(sample_im)
            loaded_scenes.append({"kind": "video", "frames": vframes, "fg": fg_arr, "props": prop_arrs, **sc})
        else:
            bg_raw = cv2.imread(str(sc["bg_path"]))
            acc = _sample_scene_accent_bgr(bg_raw)
            bh_n, bw_n = bg_raw.shape[:2]
            if fg_arr is not None:
                # Erase foreground/prop silhouettes cleanly from bg so parallax zoom NEVER shows double-head ghosting!
                union_m = (fg_arr[1] > 0.08).astype(np.uint8)
                for p_tup in prop_arrs:
                    pa = cv2.resize(p_tup[1], (bw_n, bh_n), interpolation=cv2.INTER_NEAREST)
                    union_m = np.maximum(union_m, (pa > 0.08).astype(np.uint8))
                mask_s = cv2.resize(union_m * 255, (512, 288), interpolation=cv2.INTER_NEAREST)
                mask_s = cv2.dilate(mask_s, np.ones((15, 15), np.uint8), iterations=1)
                bg_s = cv2.resize(bg_raw, (512, 288), interpolation=cv2.INTER_AREA)
                inp_s = cv2.inpaint(bg_s, mask_s, 9, cv2.INPAINT_TELEA)
                inp_s = cv2.GaussianBlur(inp_s, (19, 19), 0)
                inp_full = cv2.resize(inp_s, (bw_n, bh_n), interpolation=cv2.INTER_LINEAR)
                mask_full = cv2.resize(mask_s, (bw_n, bh_n), interpolation=cv2.INTER_LINEAR).astype(np.float32) * np.float32(1.0 / 255.0)
                mask_full = cv2.GaussianBlur(mask_full, (25, 25), 0)[:, :, None]
                bg_raw = np.clip(inp_full.astype(np.float32) * mask_full + bg_raw.astype(np.float32) * (1.0 - mask_full), 0, 255).astype(np.uint8)
            vig_native = _vignette_array(bw_n, bh_n)
            bg_vig = np.clip(bg_raw.astype(np.float32) * vig_native, 0, 255).astype(np.uint8)
            loaded_scenes.append({"kind": "image", "bg": bg_vig, "fg": fg_arr, "props": prop_arrs, **sc})
        accents.append(acc)
        tints.append(np.full((H, W, 3), acc, dtype=np.uint8))

    # Render Hinglish Hero Banners & Synced Lyric Cards via Chromium
    render_jobs: list[tuple[str, tuple[int, int, int], bool, int, str]] = [
        (scenes_manifest[i]["hero_word"], accents[i], True, 2100, "center")
        for i in range(n_scenes)
    ]
    for ev in lyric_events:
        mid_t = 0.5 * (ev["start"] + ev["end"])
        si = min(n_scenes - 1, int(mid_t / scene_dur))
        layout = scenes_manifest[si].get("layout", "center")
        al = "center" if layout == "center" else ("left" if layout == "right" else "right")
        render_jobs.append((ev["text"], accents[si], False, 1020, al))

    cards = _render_hinglish_cards(render_jobs)
    hero_cards = cards[:n_scenes]
    lyric_cards = [_prep_rgba(c) for c in cards[n_scenes:]]
    lyric_shapes = [(c.shape[1], c.shape[0]) for c in cards[n_scenes:]]

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    enc_flags = (
        ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "20", "-maxrate", "9000k", "-bufsize", "18000k"]
        if encoder == "h264_nvenc"
        else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]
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

    cur_l = 0
    try:
        for f in range(total_frames):
            t = f / FPS
            si = min(n_scenes - 1, int(t / scene_dur))
            sc = loaded_scenes[si]
            s_t = t - si * scene_dur
            s_frac = min(1.0, s_t / scene_dur)

            # Kinetic Multi-Waypoint Zoom-In <-> Zoom-Out Camera Choreography (panning across random/varied focal regions)
            cam_pts = sc.get("camera_waypoints") or _DEFAULT_CAMERA_PATHS[si % len(_DEFAULT_CAMERA_PATHS)]
            cx_norm, cy_norm, bg_zoom = _eval_camera_path(cam_pts, s_frac)

            # Optional tiny damped micro-shake ONLY on dramatic scene cut (when beat_shake=True)
            sx, sy = 0, 0
            if sc.get("beat_shake") and s_t < 0.35:
                decay = (1.0 - s_t / 0.35) ** 2
                sx = int(6 * decay * math.sin(2 * math.pi * 18 * s_t))
                sy = int(4 * decay * math.cos(2 * math.pi * 15 * s_t))

            if sc["kind"] == "video" and sc["frames"]:
                v_idx = int((s_t * FPS) % len(sc["frames"]))
                src_bg = sc["frames"][v_idx]
            else:
                src_bg = sc["bg"]

            sh_b, sw_b = src_bg.shape[:2]
            cw_c = max(32, int(sw_b * 0.88 / bg_zoom))
            ch_c = max(18, int(sh_b * 0.88 / bg_zoom))
            dx = max(0, min(sw_b - cw_c, int(cx_norm * sw_b - cw_c * 0.5) + int(sx * sw_b / W)))
            dy = max(0, min(sh_b - ch_c, int(cy_norm * sh_b - ch_c * 0.5) + int(sy * sh_b / H)))
            frame = cv2.resize(src_bg[dy:dy + ch_c, dx:dx + cw_c], (W, H), interpolation=cv2.INTER_LINEAR)

            # Soft cross-dissolve warm glow bloom on scene switch (first 0.35s)
            if s_t < 0.35:
                fl = (1.0 - s_t / 0.35) ** 2 * 0.28
                frame = cv2.addWeighted(frame, 1.0 - fl, tints[si], fl, 0)

            layout = sc.get("layout", "center")

            # Layer 2: Giant Modern Condensed Hinglish Display Text (placed BEHIND separated fg layer!)
            h_card = hero_cards[si]
            # Text scales subtly inverse to camera zoom-out for kinetic entrance pop
            t_scale = 0.88 + 0.14 * min(1.0, s_t / 1.8)
            hw_s, hh_s = max(10, int(h_card.shape[1] * t_scale)), max(10, int(h_card.shape[0] * t_scale))
            h_res = cv2.resize(h_card, (hw_s, hh_s), interpolation=cv2.INTER_LINEAR)
            if sc.get("fg") is None:
                # Full video clip: keep atmospheric header high and subtle so subject stays unobstructed
                hx = (W - hw_s) // 2 + int((0.5 - cx_norm) * 110)
                hy = int(H * 0.15) - hh_s // 2 + int((0.5 - cy_norm) * 40)
                _alpha_blit(frame, h_res, hx, hy, opacity=min(0.45, s_t * 1.6))
            else:
                if layout == "center":
                    hx = (W - hw_s) // 2 + int((0.5 - cx_norm) * 140)
                    hy = int(H * 0.24) - hh_s // 2 + int((0.5 - cy_norm) * 70)
                elif layout == "right":
                    hx = 100 + int((0.5 - cx_norm) * 90)
                    hy = int(H * 0.34) - hh_s // 2 + int((0.5 - cy_norm) * 60)
                else:
                    hx = W - hw_s - 100 + int((0.5 - cx_norm) * 90)
                    hy = int(H * 0.34) - hh_s // 2 + int((0.5 - cy_norm) * 60)
                _alpha_blit(frame, h_res, hx, hy, opacity=min(0.88, s_t * 2.2))

            # Layer 3: Cohesive Foreground Layer (from gflow image layers - 0 credits, zero white fringe!)
            if sc.get("fg") is not None:
                _blit_parallax_rgba(
                    frame, sc["fg"], cx_norm, cy_norm, bg_zoom * 1.045,
                    (cx_norm - 0.5) * 0.014 + sx / float(W),
                    (cy_norm - 0.5) * 0.014 + sy / float(H),
                    opacity=1.0,
                )

            # Layer 3b: Independent Transparent RGBA Props (Gada/Aura/Objects at closer 1.072x Z-depth!)
            for pi, pr in enumerate(sc.get("props") or []):
                _blit_parallax_rgba(
                    frame, pr, cx_norm, cy_norm, bg_zoom * (1.072 + 0.015 * pi),
                    (cx_norm - 0.5) * 0.022 + 0.005 * math.sin(s_t * 1.4 + pi) + sx / float(W),
                    (cy_norm - 0.5) * 0.021 + 0.005 * math.cos(s_t * 1.1 + pi) + sy / float(H),
                    opacity=min(1.0, s_t * 2.5),
                )

            # Layer 4: Synced Hinglish Lyrics Foreground (only visible during exact Whisper window)
            while cur_l < len(lyric_events) - 1 and t > lyric_events[cur_l]["end"]:
                cur_l += 1
            ev = lyric_events[cur_l]
            if ev["start"] <= t <= ev["end"]:
                lt = t - ev["start"]
                ldur = max(0.8, ev["end"] - ev["start"])
                fin = min(1.0, lt / 0.28)
                fout = min(1.0, max(0.0, (ev["end"] - t) / 0.24))
                lop = min(fin, fout)
                # Subtle slide-up reveal
                l_dy = int((1.0 - (1.0 - fin) ** 3) * -28) + 28
                lc = lyric_cards[cur_l]
                lw_c, lh_c = lyric_shapes[cur_l]
                if layout == "center":
                    lx = (W - lw_c) // 2
                    ly = H - lh_c - 90 + l_dy
                elif layout == "right":
                    lx = 105
                    ly = int(H * 0.62) - lh_c // 2 + l_dy
                else:
                    lx = W - lw_c - 105
                    ly = int(H * 0.62) - lh_c // 2 + l_dy
                _alpha_blit(frame, lc, lx, ly, opacity=lop)

            # Layer 5: Cinematic Rounded Frame + Top-Right Endless Tape Logo (no old-fashioned falling dots!)
            frame[:12, :] = 0
            frame[-12:, :] = 0
            frame[:, :12] = 0
            frame[:, -12:] = 0
            frame[:csz, :csz][corner_tl] = 0
            frame[:csz, -csz:][corner_tr] = 0
            frame[-csz:, :csz][corner_bl] = 0
            frame[-csz:, -csz:][corner_br] = 0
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
