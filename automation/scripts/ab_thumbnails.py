"""Viral YouTube 1280x720 Layered A/B Thumbnail Engine (Chromium Metallic Typography + Transparent Cutouts).

Generates 3 distinct clickable A/B thumbnails for BOTH:
  - Single Track releases (`thumbnail.jpg`, `thumbnail_v2.jpg`, `thumbnail_v3.jpg`, `ab_variants.json`)
  - 8-Hour 2K Non-Stop Streams (`thumbnail_8h_v1.jpg`, `thumbnail_8h_v2.jpg`, `thumbnail_8h_v3.jpg`, `ab_variants_8h.json`)
"""

from __future__ import annotations

import base64
import html
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageEnhance


def _focal_subject_crop_pair(bg_p: Path, fg_p: Path | None) -> tuple[Image.Image, Image.Image | None, int | None, int | None]:
    """Zoom & anchor onto the primary deity silhouette so wide landscape paintings read BIG and clickable on thumbnails."""
    bg_im = Image.open(bg_p).convert("RGBA")
    fg_im = Image.open(fg_p).convert("RGBA") if (fg_p and fg_p.exists()) else None
    w0, h0 = bg_im.size
    try:
        from layout_analyzer import compute_scene_maps

        bg_bgr = cv2.imread(str(bg_p))
        fg_a = None
        if fg_p and fg_p.exists():
            fg_raw = cv2.imread(str(fg_p), cv2.IMREAD_UNCHANGED)
            if fg_raw is not None and fg_raw.ndim == 3 and fg_raw.shape[2] == 4:
                fg_a = fg_raw[:, :, 3]
        if bg_bgr is None:
            return bg_im.resize((1280, 720), Image.Resampling.LANCZOS), (fg_im.resize((1280, 720), Image.Resampling.LANCZOS) if fg_im else None), None, None

        fg_occ, _, _, _ = compute_scene_maps(bg_bgr, fg_a)
        ah, aw = fg_occ.shape[:2]
        bin_fg = (fg_occ > 0.38).astype(np.uint8)
        n_lbl, _, stats, _ = cv2.connectedComponentsWithStats(bin_fg, connectivity=8)
        cands = []
        for cid in range(1, n_lbl):
            cx, cy, cw, ch, area = stats[cid]
            if area >= 60 and ch >= int(0.20 * ah) and (cy + ch) >= int(0.42 * ah):
                cands.append((cx / aw, cy / ah, (cx + cw) / aw, (cy + ch) / ah, area))
        if cands:
            sx0, sy0, sx1, sy1, _ = max(cands, key=lambda t: t[4])
            sub_h = max(0.05, sy1 - sy0)
            sub_cx = 0.5 * (sx0 + sx1)
            sub_cy = sy0 + 0.38 * sub_h
            # If deity figure occupies < 64% height, zoom smoothly 1.32x..1.65x while placing subject towards right/center-right
            if sub_h < 0.64:
                zoom = min(1.65, max(1.28, 0.70 / max(0.26, sub_h)))
                cw_n = 1.0 / zoom
                ch_n = 1.0 / zoom
                # Anchor subject near ~64% x so left side stays wide open for bold title typography
                desired_rel_x = 0.66 if sub_cx >= 0.48 else 0.36
                x0_n = max(0.0, min(1.0 - cw_n, sub_cx - desired_rel_x * cw_n))
                y0_n = max(0.0, min(1.0 - ch_n, sub_cy - 0.44 * ch_n))
                box = (
                    int(round(x0_n * w0)),
                    int(round(y0_n * h0)),
                    int(round((x0_n + cw_n) * w0)),
                    int(round((y0_n + ch_n) * h0)),
                )
                bg_crop = bg_im.crop(box).resize((1280, 720), Image.Resampling.LANCZOS)
                fg_crop = fg_im.crop(box).resize((1280, 720), Image.Resampling.LANCZOS) if fg_im else None
                # Boost vividness slightly for high-CTR mobile thumbnail pop
                bg_crop = ImageEnhance.Contrast(ImageEnhance.Color(bg_crop).enhance(1.14)).enhance(1.06)
                rel_s = ((sx0 - x0_n) / cw_n, (sx1 - x0_n) / cw_n)
                return bg_crop, fg_crop, rel_s[0], rel_s[1]
    except Exception:
        pass
    bg_res = ImageEnhance.Contrast(ImageEnhance.Color(bg_im.resize((1280, 720), Image.Resampling.LANCZOS)).enhance(1.12)).enhance(1.05)
    fg_res = fg_im.resize((1280, 720), Image.Resampling.LANCZOS) if fg_im else None
    return bg_res, fg_res, None, None


def _pil_data_uri(im: Image.Image) -> str:
    from io import BytesIO
    buf = BytesIO()
    im.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _img_data_uri(path: Path, resize_to: tuple[int, int] = (1280, 720)) -> str:
    im = Image.open(path).convert("RGBA").resize(resize_to, Image.Resampling.LANCZOS)
    return _pil_data_uri(im)


def render_viral_thumbnails(jobs: list[dict], logo_path: Path | None = None) -> list[Path]:
    """Render clickable high-contrast 1280x720 thumbnails via Playwright Chromium."""
    from playwright.sync_api import sync_playwright

    logo_uri = _img_data_uri(logo_path, (130, 130)) if (logo_path and logo_path.exists()) else ""
    out_paths: list[Path] = []

    # 3 Distinct high-CTR YouTube thumbnail palettes (crimson blaze, divine gold flare, royal electric saffron)
    palettes = [
        {"grad": "linear-gradient(180deg, #FFFFFF 0%, #FFE082 42%, #FF2A00 100%)", "glow": "rgba(255,48,18,0.86)", "badge_bg": "linear-gradient(90deg, #A30000, #FF3D00)", "vignette": "rgba(26,4,4,0.74)"},
        {"grad": "linear-gradient(180deg, #FFFDF0 0%, #FFD54F 48%, #FF7700 100%)", "glow": "rgba(255,165,0,0.80)", "badge_bg": "linear-gradient(90deg, #C62828, #FF6D00)", "vignette": "rgba(14,8,14,0.72)"},
        {"grad": "linear-gradient(180deg, #FFFFFF 0%, #FFE57F 48%, #E53935 100%)", "glow": "rgba(255,70,25,0.82)", "badge_bg": "linear-gradient(90deg, #7B0909, #E53935)", "vignette": "rgba(8,10,22,0.74)"},
    ]

    from layout_analyzer import analyze_thumbnail_layout, get_brand_font_face_css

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
            raise RuntimeError("No Chromium/Chrome/Edge found for thumbnail rendering.")

        page = browser.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=1)
        for idx, job in enumerate(jobs):
            pal = palettes[idx % len(palettes)]
            bg_p = Path(job["bg_path"])
            fg_p = Path(job["fg_path"]) if job.get("fg_path") else None
            crop_bg, crop_fg, sub_x0, sub_x1 = _focal_subject_crop_pair(bg_p, fg_p)
            bg_uri = _pil_data_uri(crop_bg)
            headline = html.escape(str(job.get("headline", "SHAKTI")).upper())
            subhead = html.escape(str(job.get("subhead", "")))
            pill = html.escape(str(job.get("pill", "")))
            is_8h = bool(job.get("is_8h", False))

            # Analyze cropped/zoomed canvas + cropped cutout so deity stays HUGE & 3D behind-crown depth works!
            tmp_bg_path = Path(job["out_path"]).with_suffix(".crop_bg.png")
            tmp_fg_path = Path(job["out_path"]).with_suffix(".crop_fg.png") if crop_fg is not None else None
            tmp_bg_path.parent.mkdir(parents=True, exist_ok=True)
            crop_bg.convert("RGB").save(tmp_bg_path, "PNG")
            if tmp_fg_path is not None and crop_fg is not None:
                crop_fg.convert("RGBA").save(tmp_fg_path, "PNG")
            try:
                auto = analyze_thumbnail_layout(tmp_bg_path, tmp_fg_path, str(job.get("headline", "SHAKTI")))
            finally:
                tmp_bg_path.unlink(missing_ok=True)
                if tmp_fg_path is not None:
                    tmp_fg_path.unlink(missing_ok=True)

            align = str(auto["align"])
            hero_px = max(134 if len(headline) <= 6 else 112, int(auto["hero_px"]))
            hero_top = int(auto["hero_y_px"])
            max_w_px = max(500 if len(headline) <= 6 else 420, int(auto.get("max_w_px", 720)))
            use_fg = bool(crop_fg is not None and auto["use_fg"])
            if sub_x0 is not None and sub_x1 is not None and not use_fg:
                # Without cutout layer, keep headline strictly off zoomed deity silhouette
                if sub_x0 >= 0.42:
                    align = "left"
                    max_w_px = max(480, int(round((sub_x0 + 0.04) * 1280)) - 52)
                elif sub_x1 <= 0.58:
                    align = "right"
                    max_w_px = max(480, int(round((0.84 - sub_x1) * 1280)))
            bot_align = "left" if align == "left" else str(auto["bot_align"])

            fg_uri = _pil_data_uri(crop_fg) if use_fg and crop_fg is not None else ""
            just = "flex-start" if align == "left" else ("center" if align == "center" else "flex-end")
            bot_just = "flex-start" if bot_align == "left" else "flex-end"
            bot_al = bot_align

            fg_html = f'<img class="fg" src="{fg_uri}" />' if fg_uri else ""
            pill_html = f'<div class="pill {"pill-8h" if is_8h else ""}">{pill}</div>' if pill else ""
            logo_html = f'<img class="logo" src="{logo_uri}" />' if logo_uri else ""

            hero_right = 80 if (align == "left" and use_fg) else 160

            def _build_html(f_px: int) -> str:
                return f"""<!doctype html><html><head><meta charset="utf-8"><style>
            {brand_css}
            * {{ box-sizing: border-box; margin: 0; padding: 0; }}
            body {{ width: 1280px; height: 720px; overflow: hidden; background: #050507; position: relative; }}
            .bg {{ position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }}
            .shade-side {{ position: absolute; inset: 0; background: linear-gradient({'270deg' if bot_align=='right' else '90deg'}, {pal['vignette']} 0%, rgba(0,0,0,0.20) 50%, rgba(0,0,0,0.04) 100%); }}
            .shade-bot {{ position: absolute; inset: 0; background: linear-gradient(0deg, rgba(0,0,0,0.88) 0%, rgba(0,0,0,0.20) 42%, rgba(0,0,0,0.04) 100%); }}
            .hero-layer {{
                position: absolute; left: 48px; right: {hero_right}px; top: {hero_top}px;
                display: flex; justify-content: {just}; pointer-events: none; z-index: 2;
            }}
            .hero {{
                font-family: 'ETImpact', 'Impact', 'Anton', 'Arial Narrow', sans-serif;
                font-size: {f_px}px; font-weight: 900; line-height: 0.90; letter-spacing: 3px;
                text-align: {align}; white-space: nowrap;
                background: {pal['grad']};
                -webkit-background-clip: text; -webkit-text-fill-color: transparent;
                filter: drop-shadow(0 5px 8px rgba(0,0,0,0.96)) drop-shadow(0 0 32px {pal['glow']});
            }}
            .fg {{ position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; z-index: 3; }}
            .ui-front {{
                position: absolute; left: 48px; right: 48px; bottom: 38px; z-index: 5;
                display: flex; flex-direction: column; align-items: {bot_just}; gap: 14px;
            }}
            .pill {{
                display: inline-block; padding: 12px 28px; border-radius: 14px;
                background: {pal['badge_bg']};
                border: 2px solid rgba(255, 232, 165, 0.85);
                box-shadow: 0 8px 28px rgba(0,0,0,0.82), 0 0 26px {pal['glow']};
                font-family: 'ETImpact', 'Impact', 'ETBold', 'Arial Black', sans-serif; font-weight: 900; font-size: 40px;
                letter-spacing: 3px; color: #FFFFFF; text-transform: uppercase;
            }}
            .pill-8h {{
                font-size: 48px; padding: 14px 34px;
                border: 2.5px solid #FFE27A;
            }}
            .sub {{
                max-width: 780px; text-align: {bot_al};
                font-family: 'ETBold', 'Montserrat', 'Lato', 'Arial Black', sans-serif; font-weight: 800; font-size: 40px; line-height: 1.15; letter-spacing: 0.4px;
                color: #FFFDF6;
                text-shadow: 0 3px 6px rgba(0,0,0,0.98), 0 8px 24px rgba(0,0,0,0.95);
            }}
            .logo {{
                position: absolute; top: 24px; right: 28px; width: 102px; height: 102px; z-index: 6;
                filter: drop-shadow(0 4px 16px rgba(0,0,0,0.85)) drop-shadow(0 0 18px {pal['glow']});
            }}
            </style></head>
            <body>
              <img class="bg" src="{bg_uri}" />
              <div class="shade-side"></div>
              <div class="shade-bot"></div>
              <div class="hero-layer"><div class="hero">{headline}</div></div>
              {fg_html}
              <div class="ui-front">{pill_html}<div class="sub">{subhead}</div></div>
              {logo_html}
            </body></html>"""

            cur_px = hero_px
            page.set_content(_build_html(cur_px), wait_until="load")
            eff_max_w = max(max_w_px, 980) if (align == "left" and use_fg) else max_w_px
            for _ in range(5):
                bb = page.locator(".hero").bounding_box()
                if not bb or bb["width"] <= eff_max_w or cur_px <= 110:
                    break
                ratio = max(0.70, (eff_max_w - 8) / max(1.0, bb["width"]))
                cur_px = max(110, int(cur_px * ratio))
                page.set_content(_build_html(cur_px), wait_until="load")

            out_path = Path(job["out_path"])
            out_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_png = out_path.with_suffix(".tmp.png")
            page.screenshot(path=str(tmp_png))
            Image.open(tmp_png).convert("RGB").save(out_path, "JPEG", quality=95)
            tmp_png.unlink(missing_ok=True)
            out_paths.append(out_path)

        browser.close()
    return out_paths


def build_ab_package(
    out_dir: Path,
    scene_items: list[dict],
    title_variants: list[str],
    thumbnail_variants: list[dict[str, str]],
    logo_path: Path | None = None,
    *,
    is_8h: bool = False,
) -> dict:
    """Create 3 viral clickable thumbnails (`thumbnail[_8h]_v1..3.jpg`) & save A/B metadata JSON."""
    if not scene_items:
        raise FileNotFoundError("No clean scene items available for thumbnail A/B generation.")

    jobs: list[dict] = []
    out_thumbs: list[str] = []
    for idx in range(3):
        item = scene_items[min(idx, len(scene_items) - 1)]
        spec = thumbnail_variants[idx] if idx < len(thumbnail_variants) else {
            "headline": "SHAKTI",
            "subhead": title_variants[min(idx, len(title_variants) - 1)][:42],
        }
        if is_8h:
            fname = f"thumbnail_8h_v{idx + 1}.jpg"
            pill = spec.get("pill") or ["8 HOURS • 2K STREAM", "8 HOURS NON-STOP", "8 GHANTE DEEP BHAKTI"][idx]
        else:
            fname = "thumbnail.jpg" if idx == 0 else f"thumbnail_v{idx + 1}.jpg"
            pill = spec.get("pill") or ["2K HINGLISH LYRICAL", "NEW DEVOTIONAL 2K", "STUDIO MASTER 2K"][idx]
        out_jpg = out_dir / fname
        jobs.append({
            "bg_path": item["bg_path"],
            "fg_path": item.get("fg_path"),
            "headline": spec.get("headline", "SHAKTI"),
            "subhead": spec.get("subhead", ""),
            "pill": pill,
            "align": item.get("align", "left"),
            "is_8h": is_8h,
            "out_path": str(out_jpg),
        })
        out_thumbs.append(str(out_jpg))

    render_viral_thumbnails(jobs, logo_path=logo_path)

    ab_data = {
        "mode": "8h_stream" if is_8h else "single_track",
        "primary_title": title_variants[0] if title_variants else "",
        "title_variants": title_variants[:3],
        "thumbnails": out_thumbs,
        "thumbnail_specs": thumbnail_variants[:3],
    }
    json_name = "ab_variants_8h.json" if is_8h else "ab_variants.json"
    (out_dir / json_name).write_text(json.dumps(ab_data, ensure_ascii=False, indent=2), encoding="utf-8")
    return ab_data
