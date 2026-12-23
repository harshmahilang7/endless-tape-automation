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

from PIL import Image


def _img_data_uri(path: Path, resize_to: tuple[int, int] = (1280, 720)) -> str:
    im = Image.open(path).convert("RGBA").resize(resize_to, Image.Resampling.LANCZOS)
    from io import BytesIO
    buf = BytesIO()
    im.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def render_viral_thumbnails(jobs: list[dict], logo_path: Path | None = None) -> list[Path]:
    """Render clickable high-contrast 1280x720 thumbnails via Playwright Chromium."""
    from playwright.sync_api import sync_playwright

    logo_uri = _img_data_uri(logo_path, (130, 130)) if (logo_path and logo_path.exists()) else ""
    out_paths: list[Path] = []

    # Version 1 vibrant fiery-red crimson glow + Version 2 fiery gold + Version 3 deep ember
    palettes = [
        {"grad": "linear-gradient(180deg, #FFFFFF 0%, #FFE082 44%, #FF3D00 100%)", "glow": "rgba(255,48,18,0.74)", "badge_bg": "linear-gradient(90deg, #B71C1C, #FF3D00)", "vignette": "rgba(24,4,4,0.78)"},
        {"grad": "linear-gradient(180deg, #FFF7D6 0%, #FFD24C 48%, #E66800 100%)", "glow": "rgba(255,155,28,0.64)", "badge_bg": "linear-gradient(90deg, #B71C1C, #F4511E)", "vignette": "rgba(10,6,12,0.76)"},
        {"grad": "linear-gradient(180deg, #FFFFFF 0%, #FFD97D 52%, #E53935 100%)", "glow": "rgba(255,82,28,0.66)", "badge_bg": "linear-gradient(90deg, #8E0E0E, #E53935)", "vignette": "rgba(14,4,8,0.76)"},
    ]

    from layout_analyzer import analyze_thumbnail_layout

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
            bg_uri = _img_data_uri(bg_p)
            headline = html.escape(str(job.get("headline", "SHAKTI")).upper())
            subhead = html.escape(str(job.get("subhead", "")))
            pill = html.escape(str(job.get("pill", "")))
            is_8h = bool(job.get("is_8h", False))

            # Automatic CV blank-space placement + dynamic sizing so text is ALWAYS readable!
            auto = analyze_thumbnail_layout(bg_p, fg_p, str(job.get("headline", "SHAKTI")))
            align = str(auto["align"])
            hero_px = int(auto["hero_px"])
            hero_top = int(auto["hero_y_px"])
            max_w_px = int(auto.get("max_w_px", 720))
            use_fg = bool(auto["use_fg"] and fg_p and fg_p.exists())
            bot_align = str(auto["bot_align"])

            fg_uri = _img_data_uri(fg_p) if use_fg else ""
            just = "flex-start" if align == "left" else ("center" if align == "center" else "flex-end")
            bot_just = "flex-start" if bot_align == "left" else "flex-end"
            bot_al = bot_align

            fg_html = f'<img class="fg" src="{fg_uri}" />' if fg_uri else ""
            pill_html = f'<div class="pill {"pill-8h" if is_8h else ""}">{pill}</div>' if pill else ""
            logo_html = f'<img class="logo" src="{logo_uri}" />' if logo_uri else ""

            hero_right = 80 if (align == "left" and use_fg) else 170

            def _build_html(f_px: int) -> str:
                return f"""<!doctype html><html><head><meta charset="utf-8"><style>
            * {{ box-sizing: border-box; margin: 0; padding: 0; }}
            body {{ width: 1280px; height: 720px; overflow: hidden; background: #050507; position: relative; }}
            .bg {{ position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; filter: contrast(1.15) saturate(1.18) brightness(0.95); }}
            .shade-side {{ position: absolute; inset: 0; background: linear-gradient({'270deg' if bot_align=='right' else '90deg'}, {pal['vignette']} 0%, rgba(0,0,0,0.22) 54%, rgba(0,0,0,0.06) 100%); }}
            .shade-bot {{ position: absolute; inset: 0; background: linear-gradient(0deg, rgba(0,0,0,0.88) 0%, rgba(0,0,0,0.22) 40%, rgba(0,0,0,0.06) 100%); }}
            .hero-layer {{
                position: absolute; left: 52px; right: {hero_right}px; top: {hero_top}px;
                display: flex; justify-content: {just}; pointer-events: none; z-index: 2;
            }}
            .hero {{
                font-family: 'Impact', 'Anton', 'Arial Narrow', 'Bebas Neue', sans-serif;
                font-size: {f_px}px; font-weight: 900; line-height: 0.92; letter-spacing: 5px;
                text-align: {align}; white-space: nowrap;
                background: {pal['grad']};
                -webkit-background-clip: text; -webkit-text-fill-color: transparent;
                filter: drop-shadow(0 3px 5px rgba(0,0,0,0.92)) drop-shadow(0 0 28px {pal['glow']});
            }}
            .fg {{ position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; z-index: 3; }}
            .ui-front {{
                position: absolute; left: 54px; right: 54px; bottom: 42px; z-index: 5;
                display: flex; flex-direction: column; align-items: {bot_just}; gap: 14px;
            }}
            .pill {{
                display: inline-block; padding: 12px 26px; border-radius: 14px;
                background: {pal['badge_bg']};
                border: 2px solid rgba(255, 232, 165, 0.78);
                box-shadow: 0 8px 28px rgba(0,0,0,0.75), 0 0 22px {pal['glow']};
                font-family: 'Impact', 'Arial Black', sans-serif; font-size: 38px;
                letter-spacing: 3px; color: #FFFFFF; text-transform: uppercase;
            }}
            .pill-8h {{
                font-size: 46px; padding: 14px 32px;
                border: 2.5px solid #FFE27A;
            }}
            .sub {{
                max-width: 760px; text-align: {bot_al};
                font-family: 'Georgia', 'Liberation Serif', serif; font-weight: 800; font-size: 40px; line-height: 1.18;
                color: #FFFDF6;
                text-shadow: 0 3px 6px rgba(0,0,0,0.98), 0 8px 24px rgba(0,0,0,0.95);
            }}
            .logo {{
                position: absolute; top: 24px; right: 28px; width: 102px; height: 102px; z-index: 6;
                filter: drop-shadow(0 4px 16px rgba(0,0,0,0.85)) drop-shadow(0 0 18px {pal['glow']});
            }}
            .frame {{
                position: absolute; inset: 10px; border-radius: 22px; z-index: 7; pointer-events: none;
                border: 2px solid rgba(255, 224, 145, 0.28);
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
              <div class="frame"></div>
            </body></html>"""

            cur_px = hero_px
            page.set_content(_build_html(cur_px), wait_until="load")
            # Real Chromium DOM bounding-box guard (when cutout behind_fg depth tuck is active, allow generous max_w)
            eff_max_w = max(max_w_px, 980) if (align == "left" and use_fg) else max_w_px
            for _ in range(5):
                bb = page.locator(".hero").bounding_box()
                if not bb or bb["width"] <= eff_max_w or cur_px <= 74:
                    break
                ratio = max(0.62, (eff_max_w - 8) / max(1.0, bb["width"]))
                cur_px = max(72, int(cur_px * ratio))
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
