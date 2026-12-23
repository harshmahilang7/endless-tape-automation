"""After-Effects-Style 6-Layer 2.5D + Kinetic Devanagari Lyrical Video Compositor (2K 2560x1440).

Layers:
  1. Animated 2.5D background slides (drift/zoom + golden flash & zoom-surge scene transitions)
  2. Giant glowing Devanagari display text layered BEHIND foreground character
  3. Transparent foreground character cutout with fast cubic ease-out pop-in ("zoom-in") + float
  4. Rising golden fire/diya embers particle layer
  5. Kinetic Devanagari Hindi lyrics (slide-in + fade + drop-shadow, positioned opposite character)
  6. Dark corner vignette + Top-Right Endless Tape logo
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 2560, 1440
FPS = 30


def _pick_font(size: int) -> ImageFont.FreeTypeFont:
    candidates = [
        r"C:\Windows\Fonts\Nirmala.ttc",
        r"C:\Windows\Fonts\mangalb.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    for p in candidates:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size=size, index=1 if p.endswith(".ttc") else 0)
            except Exception:
                return ImageFont.truetype(p, size=size)
    return ImageFont.load_default()


def _parse_lyrics_lines(lyrics_text: str) -> list[str]:
    lines: list[str] = []
    for raw in lyrics_text.splitlines():
        s = raw.strip()
        if not s or s.startswith("[") or (s.startswith("(") and s.endswith(")")):
            continue
        s = re.sub(r"^(Male\+Female|Male|Female)\s*:\s*", "", s, flags=re.I).strip()
        if s:
            lines.append(s)
    return lines or ["ॐ नमो भगवते वासुदेवाय"]


def _render_text_card(
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int, int],
    glow_color: tuple[int, int, int, int],
    max_width: int = 1080,
    glow_radius: int = 10,
    align: str = "left",
) -> np.ndarray:
    """Render crisp wrapped text with outer glow & dark drop-shadow as BGRA uint8 array."""
    dummy = Image.new("RGBA", (10, 10))
    d = ImageDraw.Draw(dummy)
    words = text.split()
    wrapped: list[str] = []
    cur = ""
    for w in words:
        test = f"{cur} {w}".strip()
        if d.textlength(test, font=font) <= max_width or not cur:
            cur = test
        else:
            wrapped.append(cur)
            cur = w
    if cur:
        wrapped.append(cur)
    block = "\n".join(wrapped)

    pad = 40
    bbox = d.multiline_textbbox((0, 0), block, font=font, spacing=14, align=align)
    tw = max(1, int(bbox[2] - bbox[0]) + pad * 2)
    th = max(1, int(bbox[3] - bbox[1]) + pad * 2)

    glow_img = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow_img)
    gd.multiline_text((pad - bbox[0], pad - bbox[1]), block, font=font, fill=glow_color, spacing=14, align=align)
    glow_img = glow_img.filter(ImageFilter.GaussianBlur(glow_radius))

    shadow_img = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow_img)
    sd.multiline_text((pad - bbox[0] + 4, pad - bbox[1] + 5), block, font=font, fill=(0, 0, 0, 220), spacing=14, align=align)
    shadow_img = shadow_img.filter(ImageFilter.GaussianBlur(4))

    out = Image.alpha_composite(glow_img, shadow_img)
    od = ImageDraw.Draw(out)
    od.multiline_text((pad - bbox[0], pad - bbox[1]), block, font=font, fill=fill, spacing=14, align=align)
    rgba = np.array(out, dtype=np.uint8)
    return cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA)


def _alpha_blit(canvas: np.ndarray, overlay_bgra: np.ndarray, x: int, y: int, opacity: float = 1.0) -> None:
    oh, ow = overlay_bgra.shape[:2]
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(W, x + ow), min(H, y + oh)
    if x0 >= x1 or y0 >= y1:
        return
    sx0, sy0 = x0 - x, y0 - y
    sx1, sy1 = sx0 + (x1 - x0), sy0 + (y1 - y0)
    patch = overlay_bgra[sy0:sy1, sx0:sx1]
    a = (patch[:, :, 3:4].astype(np.float32) / 255.0) * opacity
    roi = canvas[y0:y1, x0:x1].astype(np.float32)
    canvas[y0:y1, x0:x1] = np.clip(patch[:, :, :3].astype(np.float32) * a + roi * (1.0 - a), 0, 255).astype(np.uint8)


def _make_vignette(w: int, h: int) -> np.ndarray:
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx - w * 0.5) / (w * 0.5)
    ny = (yy - h * 0.5) / (h * 0.5)
    r = np.sqrt(nx * nx + ny * ny)
    mask = np.clip(1.0 - 0.58 * np.power(np.clip(r - 0.35, 0.0, 1.5), 1.6), 0.25, 1.0)
    return mask[:, :, None]


def build_ae_lyrical_video(
    slides_dir: Path,
    audio_path: Path,
    cutout_path: Path,
    logo_path: Path,
    out_mp4: Path,
    lyrics_text: str,
    deity_banners: list[str],
    encoder: str = "h264_nvenc",
) -> Path:
    dur = float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(audio_path)],
        text=True,
    ).strip())
    total_frames = int(round(dur * FPS))

    slide_paths = sorted([p for p in slides_dir.iterdir() if p.suffix.lower() in {".png", ".jpg"}], key=lambda p: p.name)
    vig = _make_vignette(2820, 1586)
    slides = []
    for sp in slide_paths:
        im = cv2.imread(str(sp))
        im = cv2.resize(im, (2820, 1586), interpolation=cv2.INTER_LANCZOS4)
        im = np.clip(im.astype(np.float32) * vig * 0.88, 0, 255).astype(np.uint8)
        slides.append(im)

    cutout_raw = cv2.imread(str(cutout_path), cv2.IMREAD_UNCHANGED)
    if cutout_raw.shape[2] == 3:
        cutout_raw = cv2.cvtColor(cutout_raw, cv2.COLOR_BGR2BGRA)
    ch, cw = cutout_raw.shape[:2]
    base_h = 1240
    base_w = int(cw * (base_h / ch))
    cutout_base = cv2.resize(cutout_raw, (base_w, base_h), interpolation=cv2.INTER_AREA)

    logo_raw = cv2.imread(str(logo_path), cv2.IMREAD_UNCHANGED)
    if logo_raw is not None:
        lh, lw = logo_raw.shape[:2]
        ltw = 185
        lth = int(lh * (ltw / lw))
        logo_bgra = cv2.resize(logo_raw, (ltw, lth), interpolation=cv2.INTER_AREA)
    else:
        logo_bgra = None

    # Vignette already pre-baked into slides above for 10x faster 2K compositing

    # Pre-render behind-character giant banners & foreground kinetic lyric cards
    banner_font = _pick_font(210)
    banner_cards = [
        _render_text_card(b, banner_font, (255, 195, 70, 235), (255, 110, 10, 220), max_width=2200, glow_radius=24, align="center")
        for b in deity_banners
    ]

    lyric_font = _pick_font(66)
    lines = _parse_lyrics_lines(lyrics_text)
    lyric_cards = [
        _render_text_card(ln, lyric_font, (255, 252, 240, 255), (255, 185, 65, 190), max_width=1020, glow_radius=12, align="left")
        for ln in lines
    ]

    # Pre-generate 90 rising golden embers
    rng = np.random.default_rng(42)
    embers_x = rng.uniform(0, W, 90)
    embers_y = rng.uniform(0, H, 90)
    embers_vy = rng.uniform(55, 145, 90)
    embers_vx = rng.uniform(-22, 22, 90)
    embers_r = rng.integers(3, 8, 90)

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    enc_flags = (
        ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "21", "-maxrate", "8000k", "-bufsize", "16000k"]
        if encoder == "h264_nvenc"
        else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21"]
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

    n_slides = len(slides)
    slide_dur = dur / n_slides
    n_lyrics = len(lyric_cards)
    lyric_dur = dur / n_lyrics

    try:
        for f in range(total_frames):
            t = f / FPS
            s_idx = min(n_slides - 1, int(t / slide_dur))
            s_local_t = t - s_idx * slide_dur
            s_frac = min(1.0, s_local_t / slide_dur)

            # Layer 1: Background slide with smooth 2.5D zoom/pan + beat flash on cut
            src = slides[s_idx]
            zoom = 1.0 + 0.08 * (s_frac if s_idx % 2 == 0 else (1.0 - s_frac))
            cw_crop = int(W / zoom)
            ch_crop = int(H / zoom)
            max_dx = 2820 - cw_crop
            max_dy = 1586 - ch_crop
            dx = int(max_dx * (s_frac if s_idx % 3 != 1 else (1.0 - s_frac)))
            dy = int(max_dy * 0.5 * (1.0 + math.sin(math.pi * s_frac)))
            frame = cv2.resize(src[dy:dy + ch_crop, dx:dx + cw_crop], (W, H), interpolation=cv2.INTER_LINEAR)

            # Golden flash bloom on scene entry (first 0.35s)
            if s_local_t < 0.35:
                flash = (1.0 - s_local_t / 0.35) ** 2 * 0.45
                gold_frame = np.full((H, W, 3), (60, 180, 255), dtype=np.uint8)
                frame = cv2.addWeighted(frame, 1.0 - flash, gold_frame, flash, 0)

            # Alternate character layout mode per scene: 0=center, 1=right, 2=left
            layout = s_idx % 3

            # Layer 2: Giant Glowing Devanagari Display Text BEHIND Character
            b_card = banner_cards[s_idx % len(banner_cards)]
            bh, bw = b_card.shape[:2]
            bx = (W - bw) // 2 if layout == 0 else (int(W * 0.12) if layout == 1 else int(W * 0.42))
            by = int(H * 0.18)
            _alpha_blit(frame, b_card, bx, by, opacity=0.88)

            # Layer 3: Foreground Character Cutout with After-Effects Pop-In ("फट से आ रहा है")
            pop_t = min(1.0, s_local_t / 0.45)
            ease = 1.0 - (1.0 - pop_t) ** 3
            c_scale = 0.72 + 0.28 * ease + 0.015 * math.sin(2 * math.pi * t / 8.0)
            cw_s = max(10, int(base_w * c_scale))
            ch_s = max(10, int(base_h * c_scale))
            cut_resized = cv2.resize(cutout_base, (cw_s, ch_s), interpolation=cv2.INTER_LINEAR)
            if layout == 0:
                cx = (W - cw_s) // 2 + int(16 * math.sin(2 * math.pi * t / 9.0))
            elif layout == 1:
                cx = int(W * 0.70) - cw_s // 2 + int(14 * math.sin(2 * math.pi * t / 9.0))
            else:
                cx = int(W * 0.30) - cw_s // 2 + int(14 * math.sin(2 * math.pi * t / 9.0))
            cy = H - ch_s + 20 + int(10 * math.cos(2 * math.pi * t / 7.0))
            _alpha_blit(frame, cut_resized, cx, cy, opacity=min(1.0, pop_t * 1.4))

            # Layer 4: Rising Golden Embers
            for ei in range(90):
                ex = int((embers_x[ei] + embers_vx[ei] * t) % W)
                ey = int((embers_y[ei] - embers_vy[ei] * t) % H)
                er = int(embers_r[ei])
                cv2.circle(frame, (ex, ey), er + 3, (35, 110, 200), -1, lineType=cv2.LINE_AA)
                cv2.circle(frame, (ex, ey), er, (140, 225, 255), -1, lineType=cv2.LINE_AA)

            # Layer 5: Kinetic Foreground Hindi Lyrics (Slide-up + Fade-in)
            l_idx = min(n_lyrics - 1, int(t / lyric_dur))
            l_local_t = t - l_idx * lyric_dur
            l_fade_in = min(1.0, l_local_t / 0.35)
            l_fade_out = min(1.0, max(0.0, (lyric_dur - l_local_t) / 0.25))
            l_op = min(l_fade_in, l_fade_out)
            l_slide = int((1.0 - (1.0 - l_fade_in) ** 3) * -36) + 36
            l_card = lyric_cards[l_idx]
            lh_c, lw_c = l_card.shape[:2]
            if layout == 0:
                lx = (W - lw_c) // 2
                ly = H - lh_c - 75 + l_slide
            elif layout == 1:
                lx = 110
                ly = int(H * 0.56) - lh_c // 2 + l_slide
            else:
                lx = W - lw_c - 110
                ly = int(H * 0.56) - lh_c // 2 + l_slide
            _alpha_blit(frame, l_card, lx, ly, opacity=l_op)

            # Layer 6: Top-Right Endless Tape Logo
            if logo_bgra is not None:
                _alpha_blit(frame, logo_bgra, W - logo_bgra.shape[1] - 48, 40, opacity=0.92)

            proc.stdin.write(frame.tobytes())
    finally:
        if proc.stdin:
            proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg exited with {ret}")
    return out_mp4


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--slides-dir", default=r"D:\ENDLESS_TAPE\automation\assets\bhajans\slides")
    p.add_argument("--audio", required=True)
    p.add_argument("--json", default="")
    p.add_argument("--cutout", default=r"D:\ENDLESS_TAPE\automation\assets\bhajans\default_cutout.png")
    p.add_argument("--logo", default=r"D:\ENDLESS_TAPE\assets\images\logo.png")
    p.add_argument("--out", required=True)
    p.add_argument("--encoder", default="h264_nvenc")
    args = p.parse_args()

    meta_path = Path(args.json) if args.json else Path(args.audio).with_suffix(".json")
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    lyrics_text = meta.get("lyrics", "ॐ नमो भगवते वासुदेवाय")
    deity = meta.get("deity", "श्री कृष्ण")
    banners = [deity, "मुरली मनोहर", "जय श्री कृष्णा", "राधे कृष्ण"]
    build_ae_lyrical_video(
        slides_dir=Path(args.slides_dir),
        audio_path=Path(args.audio),
        cutout_path=Path(args.cutout),
        logo_path=Path(args.logo),
        out_mp4=Path(args.out),
        lyrics_text=lyrics_text,
        deity_banners=banners,
        encoder=args.encoder,
    )
    print(f"[ae-lyrical] Render complete -> {args.out}")


if __name__ == "__main__":
    main()
