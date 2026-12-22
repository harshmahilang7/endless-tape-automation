"""Generate transparent 2.5D cutout, rotating golden mandala halo, and divine particle layer."""

from __future__ import annotations

import argparse
import math
import random
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def make_transparent_cutout(raw_path: Path, out_path: Path) -> Path:
    """Remove solid white background via flood-fill + soft alpha feather + subtle golden rim glow."""
    bgr = cv2.imread(str(raw_path), cv2.IMREAD_COLOR)
    if bgr is None:
        raise FileNotFoundError(f"Could not read {raw_path}")
    h, w = bgr.shape[:2]

    # Mask out corner watermark if any (bottom-right 14% x 7%)
    bgr_clean = bgr.copy()
    bgr_clean[int(h * 0.92):, int(w * 0.85):] = (255, 255, 255)

    # Flood-fill from all 4 corners to identify connected white/near-white background
    ff_mask = np.zeros((h + 2, w + 2), np.uint8)
    work = bgr_clean.copy()
    lo_diff = (14, 14, 14)
    up_diff = (14, 14, 14)
    for seed in [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]:
        cv2.floodFill(work, ff_mask, seed, (0, 255, 0), lo_diff, up_diff, flags=4 | (255 << 8))

    bg_mask = ff_mask[1:-1, 1:-1] == 255
    fg_alpha = np.where(bg_mask, 0, 255).astype(np.uint8)

    # Keep only the largest connected component to drop any tiny floating specks
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(fg_alpha, connectivity=8)
    if num_labels > 1:
        largest_label = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        fg_alpha = np.where(labels == largest_label, 255, 0).astype(np.uint8)

    # Erode 1px to remove white fringe, then feather slightly
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    fg_alpha = cv2.erode(fg_alpha, kernel, iterations=1)
    fg_alpha = cv2.GaussianBlur(fg_alpha, (5, 5), 1.2)

    # Despill near-white edge pixels
    rgb = cv2.cvtColor(bgr_clean, cv2.COLOR_BGR2RGB).astype(np.float32)
    edge_band = (fg_alpha > 10) & (fg_alpha < 245)
    # Slightly warm/darken edge pixels to avoid white halo on dark backgrounds
    rgb[edge_band] *= 0.88

    rgba = np.dstack([np.clip(rgb, 0, 255).astype(np.uint8), fg_alpha])
    pil_fg = Image.fromarray(rgba, mode="RGBA")

    # Add subtle golden divine rim glow behind the cutout
    alpha_blur = pil_fg.split()[3].filter(ImageFilter.GaussianBlur(radius=22))
    glow = Image.new("RGBA", pil_fg.size, (255, 210, 102, 0))
    glow_alpha = alpha_blur.point(lambda a: int(a * 0.42))
    glow.putalpha(glow_alpha)

    combined = Image.alpha_composite(glow, pil_fg)
    # Tightly crop to non-transparent bounding box with padding
    bbox = combined.getbbox()
    if bbox:
        pad = 24
        x0 = max(0, bbox[0] - pad)
        y0 = max(0, bbox[1] - pad)
        x1 = min(w, bbox[2] + pad)
        y1 = min(h, bbox[3] + pad)
        combined = combined.crop((x0, y0, x1, y1))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    combined.save(out_path, "PNG")
    return out_path


def make_mandala_ring(out_path: Path, size: int = 1200) -> Path:
    """Draw a clean, ornate transparent golden sacred mandala halo ring."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    cx = cy = size // 2

    # Soft radial golden aura
    aura = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ad = ImageDraw.Draw(aura)
    for r in range(int(size * 0.46), 40, -16):
        alpha = int(18 * (1 - r / (size * 0.46)) ** 1.4)
        ad.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 200, 90, alpha))
    aura = aura.filter(ImageFilter.GaussianBlur(radius=18))
    img = Image.alpha_composite(img, aura)

    draw = ImageDraw.Draw(img)
    gold = (255, 216, 118, 210)
    gold_soft = (255, 200, 95, 130)
    gold_bright = (255, 238, 175, 235)

    # Concentric thin rings
    for frac, w, col in [
        (0.45, 3, gold_soft),
        (0.42, 5, gold),
        (0.39, 2, gold_bright),
        (0.31, 3, gold_soft),
        (0.24, 2, gold_soft),
    ]:
        r = int(size * frac)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=col, width=w)

    # 24 sacred lotus petals / sun rays between r=0.31 and r=0.39
    n_petals = 24
    for i in range(n_petals):
        ang = 2 * math.pi * i / n_petals
        ang_l = ang - math.pi / (n_petals * 1.4)
        ang_r = ang + math.pi / (n_petals * 1.4)
        r_in = size * 0.312
        r_out = size * 0.388
        r_mid = size * 0.352
        p_in = (cx + r_in * math.cos(ang), cy + r_in * math.sin(ang))
        p_l = (cx + r_mid * math.cos(ang_l), cy + r_mid * math.sin(ang_l))
        p_out = (cx + r_out * math.cos(ang), cy + r_out * math.sin(ang))
        p_r = (cx + r_mid * math.cos(ang_r), cy + r_mid * math.sin(ang_r))
        draw.polygon([p_in, p_l, p_out, p_r], outline=gold_bright, fill=(255, 210, 105, 42))

    # 72 fine outer ticks between r=0.42 and r=0.448
    for i in range(72):
        ang = 2 * math.pi * i / 72
        r1 = size * 0.422
        r2 = size * (0.448 if i % 3 == 0 else 0.436)
        w = 3 if i % 3 == 0 else 2
        draw.line(
            [
                (cx + r1 * math.cos(ang), cy + r1 * math.sin(ang)),
                (cx + r2 * math.cos(ang), cy + r2 * math.sin(ang)),
            ],
            fill=gold,
            width=w,
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "PNG")
    return out_path


def make_inner_chakra(out_path: Path, size: int = 800) -> Path:
    """Draw a delicate counter-rotating inner golden lotus-chakra ring."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    cx = cy = size // 2
    draw = ImageDraw.Draw(img)
    gold_soft = (255, 225, 140, 145)
    gold_bright = (255, 242, 190, 200)

    for frac, w, col in [(0.44, 2, gold_soft), (0.36, 3, gold_bright), (0.28, 2, gold_soft)]:
        r = int(size * frac)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=col, width=w)

    n_spokes = 16
    for i in range(n_spokes):
        ang = 2 * math.pi * i / n_spokes
        r1 = size * 0.28
        r2 = size * 0.44
        draw.line(
            [(cx + r1 * math.cos(ang), cy + r1 * math.sin(ang)), (cx + r2 * math.cos(ang), cy + r2 * math.sin(ang))],
            fill=gold_soft,
            width=2,
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "PNG")
    return out_path


def make_light_rays(out_path: Path, width: int = 2560, height: int = 1440) -> Path:
    """Create soft diagonal volumetric moonlight/divine rays from upper-left."""
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    origin = (int(width * 0.26), int(height * 0.14))
    rays = [
        (0.50, 0.72, 26),
        (0.68, 0.96, 32),
        (0.88, 1.18, 22),
    ]
    for a1, a2, alpha in rays:
        p1 = (int(origin[0] + 2400 * math.cos(a1)), int(origin[1] + 2400 * math.sin(a1)))
        p2 = (int(origin[0] + 2400 * math.cos(a2)), int(origin[1] + 2400 * math.sin(a2)))
        draw.polygon([origin, p1, p2], fill=(255, 226, 155, alpha))
    img = img.filter(ImageFilter.GaussianBlur(radius=45))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "PNG")
    return out_path


def make_particles_layer(out_path: Path, width: int = 2560, height: int = 1440, seed: int = 42) -> Path:
    """Create a transparent golden divine dust / bokeh particle overlay."""
    rng = random.Random(seed)
    sharp = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    soft = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sharp)
    bd = ImageDraw.Draw(soft)

    for _ in range(95):
        x = rng.randint(40, width - 40)
        y = rng.randint(40, height - 40)
        r = rng.randint(2, 6)
        alpha = rng.randint(110, 220)
        sd.ellipse([x - r, y - r, x + r, y + r], fill=(255, 232, 160, alpha))

    for _ in range(40):
        x = rng.randint(40, width - 40)
        y = rng.randint(40, height - 40)
        r = rng.randint(10, 24)
        alpha = rng.randint(35, 85)
        bd.ellipse([x - r, y - r, x + r, y + r], fill=(255, 200, 95, alpha))

    soft = soft.filter(ImageFilter.GaussianBlur(radius=9))
    sharp = sharp.filter(ImageFilter.GaussianBlur(radius=1.0))
    combined = Image.alpha_composite(soft, sharp)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    combined.save(out_path, "PNG")
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw-cutout", required=True)
    parser.add_argument("--out-cutout", required=True)
    parser.add_argument("--out-ring", required=True)
    parser.add_argument("--out-inner-ring", default="")
    parser.add_argument("--out-rays", default="")
    parser.add_argument("--out-particles", required=True)
    args = parser.parse_args()

    make_transparent_cutout(Path(args.raw_cutout), Path(args.out_cutout))
    make_mandala_ring(Path(args.out_ring))
    if args.out_inner_ring:
        make_inner_chakra(Path(args.out_inner_ring))
    if args.out_rays:
        make_light_rays(Path(args.out_rays))
    make_particles_layer(Path(args.out_particles))
    print("Generated 2.5D transparent cutout, mandala ring, and particles layer.")


if __name__ == "__main__":
    main()
