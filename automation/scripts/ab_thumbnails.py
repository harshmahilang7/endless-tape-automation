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
            # Bias upper third so divine faces & crowns never get clipped on thumbnails
            sub_cy = sy0 + 0.25 * sub_h
            # If deity figure occupies < 64% height, zoom smoothly 1.32x..1.65x while placing subject towards right/center-right
            if sub_h < 0.64:
                zoom = min(1.62, max(1.26, 0.70 / max(0.26, sub_h)))
                cw_n = 1.0 / zoom
                ch_n = 1.0 / zoom
                # Anchor subject near ~64% x while giving top headroom above crown (`0.28 * ch_n`)
                desired_rel_x = 0.66 if sub_cx >= 0.48 else 0.36
                x0_n = max(0.0, min(1.0 - cw_n, sub_cx - desired_rel_x * cw_n))
                y0_n = max(0.0, min(1.0 - ch_n, sub_cy - 0.30 * ch_n))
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

    # 6 genuinely distinct thumbnail palettes so uploads never look visually cloned
    palettes = [
        {"grad": "linear-gradient(180deg, #FFFFFF 0%, #FFE082 42%, #FF2A00 100%)", "glow": "rgba(255,48,18,0.86)", "badge_bg": "linear-gradient(90deg, #A30000, #FF3D00)", "vignette": "rgba(26,4,4,0.74)"},
        {"grad": "linear-gradient(180deg, #FFFFFF 0%, #E0E7FF 45%, #6366F1 100%)", "glow": "rgba(99,102,241,0.82)", "badge_bg": "linear-gradient(90deg, #1E1B4B, #4338CA)", "vignette": "rgba(10,12,34,0.76)"},
        {"grad": "linear-gradient(180deg, #FFFDF5 0%, #A7F3D0 46%, #059669 100%)", "glow": "rgba(16,185,129,0.78)", "badge_bg": "linear-gradient(90deg, #064E3B, #059669)", "vignette": "rgba(4,22,16,0.74)"},
        {"grad": "linear-gradient(180deg, #FFFDF0 0%, #FFD54F 48%, #D97706 100%)", "glow": "rgba(245,158,11,0.80)", "badge_bg": "linear-gradient(90deg, #92400E, #EA580C)", "vignette": "rgba(20,10,6,0.72)"},
        {"grad": "linear-gradient(180deg, #FFFFFF 0%, #BAE6FD 46%, #0284C7 100%)", "glow": "rgba(56,189,248,0.80)", "badge_bg": "linear-gradient(90deg, #0C4A6E, #0284C7)", "vignette": "rgba(6,16,28,0.76)"},
        {"grad": "linear-gradient(180deg, #FFFFFF 0%, #FBCFE8 46%, #BE185D 100%)", "glow": "rgba(236,72,153,0.78)", "badge_bg": "linear-gradient(90deg, #831843, #DB2777)", "vignette": "rgba(24,6,18,0.74)"},
    ]
    pal_seed = sum(ord(c) for c in str(jobs[0].get("headline", "") if jobs else "")) % len(palettes)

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
            pal = palettes[(pal_seed + idx * 2) % len(palettes)]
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


def _score_thumbnail_visual(jpg_path: Path, item: dict) -> dict[str, float]:
    """Measure objective sharpness, tonal contrast, color vibrancy, and full-bleed cleanness on rendered 1280x720 thumbnail."""
    bgr = cv2.imread(str(jpg_path))
    if bgr is None or bgr.size == 0:
        return {"visual_score": 0.0, "sharpness": 0.0, "contrast": 0.0, "vibrancy": 0.0, "border_penalty": -30.0}

    h, w = bgr.shape[:2]
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    # Focus sharpness weighted toward portrait/hero core
    core = gray[int(0.08 * h):int(0.92 * h), int(0.08 * w):int(0.95 * w)]
    lap_var = float(cv2.Laplacian(core, cv2.CV_64F).var())
    sharpness = min(100.0, lap_var / 9.0)

    p8, p92 = float(np.percentile(gray, 8)), float(np.percentile(gray, 92))
    contrast = min(100.0, max(0.0, (p92 - p8) / 2.25))

    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    vibrancy = min(100.0, float(np.mean(hsv[:, :, 1])) / 1.85)

    # Check outer 1.5% border rows/cols for dull uniform picture-frame edges
    pad_y, pad_x = max(4, int(0.015 * h)), max(4, int(0.015 * w))
    rim_vals = np.concatenate([
        gray[:pad_y, :].ravel(),
        gray[-pad_y:, :].ravel(),
        gray[:, :pad_x].ravel(),
        gray[:, -pad_x:].ravel(),
    ])
    rim_std = float(np.std(rim_vals))
    rim_mean = float(np.mean(rim_vals))
    border_penalty = -18.0 if (rim_std < 8.0 and (rim_mean > 195.0 or rim_mean < 6.0)) else 0.0

    # Extra foreground richness bonus if scene had crisp foreground cutout
    fg_bonus = 6.0 if item.get("fg_path") else 0.0
    score = 0.42 * sharpness + 0.30 * contrast + 0.22 * vibrancy + fg_bonus + border_penalty
    return {
        "visual_score": round(max(0.0, min(100.0, score)), 2),
        "sharpness": round(sharpness, 2),
        "contrast": round(contrast, 2),
        "vibrancy": round(vibrancy, 2),
        "border_penalty": round(border_penalty, 2),
    }


def _pick_best_thumbnails_vision(
    thumb_paths: list[Path],
    title_variants: list[str],
    thumbnail_variants: list[dict[str, str]],
    visual_metrics: list[dict[str, float]],
    *,
    is_8h: bool,
) -> dict | None:
    """Ask Groq Vision (Llama-4 Scout/Maverick) to inspect all 3 rendered thumbnails side-by-side and choose the cleanest, highest-CTR winner."""
    try:
        from io import BytesIO
        import urllib.request
        from groq_resilient import GROQ_CHAT_URL, _extract_json_object, load_groq_keys
    except Exception:
        return None

    keys = load_groq_keys()
    if not keys:
        return None

    encoded_cards: list[str] = []
    for p in thumb_paths[:3]:
        if not p.exists():
            return None
        try:
            with Image.open(p) as im:
                rgb = im.convert("RGB")
                rgb.thumbnail((640, 360), Image.Resampling.LANCZOS)
                buf = BytesIO()
                rgb.save(buf, format="JPEG", quality=82)
                encoded_cards.append("data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii"))
        except Exception:
            return None

    n_t = max(1, min(3, len(title_variants)))
    n_v = len(encoded_cards)
    prompt_txt = (
        f"You are inspecting {n_v} rendered 16:9 YouTube thumbnails ({'8-Hour Sleep/Meditation Stream' if is_8h else '2K Devotional Song'}) "
        "labeled Image 0, Image 1, Image 2 in order.\n"
        "Compare them strictly visually for:\n"
        "1) Deity face/eyes/crown fully visible & NEVER covered by text/pill/watermark or awkwardly cropped.\n"
        "2) Crisp high-contrast readable headline/subhead text against background.\n"
        "3) Emotional devotional beauty, clean artwork (no anatomy/diffusion glitches), strongest mobile click-through appeal.\n"
        f"Titles:\n" + "\n".join(f"Title {i}: {title_variants[i]}" for i in range(n_t)) + "\n\n"
        f"Objective metrics: {json.dumps(visual_metrics[:n_v])}\n"
        "Respond ONLY with valid JSON: {\"best_thumb_idx\": 0|1|2, \"best_title_idx\": 0|1|2, \"reason\": \"short visual comparison reason <=140 chars\"}"
    )
    content_parts: list[dict] = [{"type": "text", "text": prompt_txt}]
    for i, uri in enumerate(encoded_cards):
        content_parts.append({"type": "text", "text": f"Candidate Image {i}:"})
        content_parts.append({"type": "image_url", "image_url": {"url": uri}})

    vision_models = ("meta-llama/llama-4-scout-17b-16e-instruct", "meta-llama/llama-4-maverick-17b-12e-instruct")
    for model_id in vision_models:
        for key in keys[:3]:
            payload = {
                "model": model_id,
                "messages": [{"role": "user", "content": content_parts}],
                "temperature": 0.15,
                "max_tokens": 512,
                "response_format": {"type": "json_object"},
            }
            req = urllib.request.Request(
                GROQ_CHAT_URL,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": "EndlessTape-Vision/1.0"},
            )
            try:
                with urllib.request.urlopen(req, timeout=35) as resp:
                    raw = json.loads(resp.read().decode("utf-8"))
                txt = raw["choices"][0]["message"]["content"]
                obj = _extract_json_object(txt)
                bt = obj.get("best_title_idx")
                bv = obj.get("best_thumb_idx")
                if isinstance(bt, int) and 0 <= bt < n_t and isinstance(bv, int) and 0 <= bv < n_v:
                    return {
                        "best_title_idx": bt,
                        "best_thumb_idx": bv,
                        "reason": f"[Vision {model_id.split('/')[-1]}] " + str(obj.get("reason") or "best visual face & CTR clarity")[:130],
                    }
            except Exception:
                continue
    return None


def _pick_best_ab_indices(
    title_variants: list[str],
    thumbnail_variants: list[dict[str, str]],
    visual_metrics: list[dict[str, float]],
    *,
    is_8h: bool,
    thumb_paths: list[Path] | None = None,
) -> tuple[int, int, str]:
    """Analyze all 3 Title & Thumbnail candidates via Groq Vision + visual sharpness + CTR critic and return `(best_title_idx, best_thumb_idx, reason)`."""
    n_t = max(1, min(3, len(title_variants)))
    n_v = max(1, min(3, len(visual_metrics)))

    best_vis_idx = max(range(n_v), key=lambda i: visual_metrics[i].get("visual_score", 0.0))
    fallback_t_idx = max(
        range(n_t),
        key=lambda i: (15.0 if 38 <= len(title_variants[i]) <= 88 else 0.0)
        + (8.0 if ("|" in title_variants[i] or "–" in title_variants[i] or "—" in title_variants[i]) else 0.0)
        - i * 0.5,
    )

    if thumb_paths:
        vis_pick = _pick_best_thumbnails_vision(
            thumb_paths, title_variants, thumbnail_variants, visual_metrics, is_8h=is_8h
        )
        if vis_pick is not None:
            bv_idx = int(vis_pick["best_thumb_idx"])
            if visual_metrics[best_vis_idx]["visual_score"] - visual_metrics[bv_idx]["visual_score"] > 22.0:
                bv_idx = best_vis_idx
            return int(vis_pick["best_title_idx"]), bv_idx, vis_pick["reason"]

    try:
        from groq_resilient import call_groq_complete_json

        candidates_summary = {
            "mode": "8_hour_sleep_meditation_stream" if is_8h else "single_2k_devotional_song",
            "titles": [{"idx": i, "title": title_variants[i]} for i in range(n_t)],
            "thumbnails": [
                {
                    "idx": i,
                    "headline": str((thumbnail_variants[i] if i < len(thumbnail_variants) else {}).get("headline", "")),
                    "subhead": str((thumbnail_variants[i] if i < len(thumbnail_variants) else {}).get("subhead", "")),
                    "pill": str((thumbnail_variants[i] if i < len(thumbnail_variants) else {}).get("pill", "")),
                    **visual_metrics[i],
                }
                for i in range(n_v)
            ],
        }
        sys_p = (
            "You are a senior YouTube India devotional CTR strategist selecting the SINGLE winning title index and SINGLE winning thumbnail index "
            "out of 3 candidates for official YouTube Data API upload (because API uploads 1 title and 1 thumbnail). "
            "Return strict JSON with keys: `best_title_idx` (int 0..2), `best_thumb_idx` (int 0..2), `reason` (concise <140 char string). "
            "Prefer specific, emotionally gripping titles (no generic fluff) AND the thumbnail with strong visual_score + high sharpness/contrast + punchy headline hook."
        )

        def _val(obj: dict) -> tuple[bool, str]:
            bt = obj.get("best_title_idx")
            bv = obj.get("best_thumb_idx")
            if not isinstance(bt, int) or not (0 <= bt < n_t):
                return False, f"invalid best_title_idx {bt}"
            if not isinstance(bv, int) or not (0 <= bv < n_v):
                return False, f"invalid best_thumb_idx {bv}"
            return True, "ok"

        picked = call_groq_complete_json(
            sys_p,
            json.dumps(candidates_summary, ensure_ascii=False),
            _val,
            max_attempts=3,
            base_wait_s=4.0,
            max_wait_s=12.0,
            temperature=0.2,
            max_tokens=2048,
        )
        bt_idx = int(picked["best_title_idx"])
        bv_idx = int(picked["best_thumb_idx"])
        # Guard: never allow Groq to pick a severely degraded thumbnail if a much sharper one exists
        if visual_metrics[best_vis_idx]["visual_score"] - visual_metrics[bv_idx]["visual_score"] > 18.0:
            bv_idx = best_vis_idx
        reason = str(picked.get("reason") or "Groq CTR + visual sharpness winner")[:160]
        return bt_idx, bv_idx, reason
    except Exception as exc:
        return fallback_t_idx, best_vis_idx, f"Visual+CTR heuristic winner (score={visual_metrics[best_vis_idx]['visual_score']}, fallback={type(exc).__name__})"


def build_ab_package(
    out_dir: Path,
    scene_items: list[dict],
    title_variants: list[str],
    thumbnail_variants: list[dict[str, str]],
    logo_path: Path | None = None,
    *,
    is_8h: bool = False,
) -> dict:
    """Create 3 viral clickable thumbnails (`thumbnail[_8h]_v1..3.jpg`), analyze & rank best 1 of 3, and save A/B metadata JSON."""
    if not scene_items:
        raise FileNotFoundError("No clean scene items available for thumbnail A/B generation.")

    jobs: list[dict] = []
    out_thumbs: list[str] = []
    eff_items: list[dict] = []
    for idx in range(3):
        item = scene_items[min(idx, len(scene_items) - 1)]
        eff_items.append(item)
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

    vis_metrics = [_score_thumbnail_visual(Path(p), eff_items[i]) for i, p in enumerate(out_thumbs)]
    best_t_idx, best_th_idx, pick_reason = _pick_best_ab_indices(
        title_variants[:3],
        thumbnail_variants[:3],
        vis_metrics,
        is_8h=is_8h,
        thumb_paths=[Path(p) for p in out_thumbs],
    )
    ordered_thumbs = [out_thumbs[best_th_idx]] + [p for i, p in enumerate(out_thumbs) if i != best_th_idx]
    primary_title = title_variants[best_t_idx] if title_variants else ""
    mode_lbl = "8h_stream" if is_8h else "single_track"
    print(
        f"[ab-select] ({mode_lbl}) Winner Title #{best_t_idx + 1}: '{primary_title[:65]}' | "
        f"Winner Thumb #{best_th_idx + 1}: {Path(ordered_thumbs[0]).name} "
        f"(visual={vis_metrics[best_th_idx]['visual_score']}, sharp={vis_metrics[best_th_idx]['sharpness']}) | {pick_reason}",
        flush=True,
    )

    ab_data = {
        "mode": mode_lbl,
        "primary_title": primary_title,
        "best_thumbnail": ordered_thumbs[0],
        "selected_title_idx": best_t_idx,
        "selected_thumb_idx": best_th_idx,
        "selection_reason": pick_reason,
        "title_variants": title_variants[:3],
        "thumbnails": ordered_thumbs,
        "all_thumbnails": out_thumbs,
        "visual_metrics": vis_metrics,
        "thumbnail_specs": thumbnail_variants[:3],
    }
    json_name = "ab_variants_8h.json" if is_8h else "ab_variants.json"
    (out_dir / json_name).write_text(json.dumps(ab_data, ensure_ascii=False, indent=2), encoding="utf-8")
    return ab_data
