"""End-to-end runner for the 5-layer 2.5D Bhajan 2K/8h pipeline (GitHub Actions & local)."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

from assemble_bhajan import build_bhajan_2k
from make_25d_assets import (
    make_light_rays,
    make_mandala_ring,
    make_inner_chakra,
    make_particles_layer,
    make_transparent_cutout,
)


def _pick_audio(bhajans_dir: Path, requested: str) -> Path:
    if requested:
        p = Path(requested)
        if not p.exists():
            p = bhajans_dir / requested
        if p.exists():
            return p
        raise FileNotFoundError(f"Requested audio not found: {requested}")

    candidates = sorted(
        [p for p in bhajans_dir.iterdir() if p.suffix.lower() in {".mp3", ".wav", ".m4a", ".flac"}],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if not candidates:
        raise FileNotFoundError(f"No .mp3/.wav audio found in {bhajans_dir}")
    return candidates[0]


def main() -> None:
    parser = argparse.ArgumentParser(description="Run 5-layer 2.5D 2K/8h Bhajan pipeline.")
    parser.add_argument("--audio", default="", help="Audio filename in assets/bhajans/ or full path")
    parser.add_argument("--bg", default="", help="Optional background PNG")
    parser.add_argument("--cutout", default="", help="Optional transparent RGBA deity cutout PNG")
    parser.add_argument("--srt", default="", help="Optional SRT lyrics file")
    parser.add_argument("--target-seconds", type=int, default=0, help="0 = audio length, 28800 = 8h loop")
    parser.add_argument("--encoder", choices=["auto", "nvenc", "cpu"], default="auto")
    parser.add_argument("--deity", default="Shri Krishna", help="Deity name for Groq SEO metadata")
    parser.add_argument("--title", default="", help="Optional YouTube title override")
    parser.add_argument("--work-dir", default="work/bhajan_25d")
    args = parser.parse_args()

    auto_root = Path(__file__).resolve().parent.parent
    bhajans_dir = auto_root / "assets" / "bhajans"
    work_dir = (auto_root / args.work_dir) if not Path(args.work_dir).is_absolute() else Path(args.work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    audio_path = _pick_audio(bhajans_dir, args.audio)
    srt_path = Path(args.srt) if args.srt else audio_path.with_suffix(".srt")
    if not srt_path.exists():
        srt_path = None

    bg_path = Path(args.bg) if args.bg else (bhajans_dir / "default_bg.png")
    slides_dir = bhajans_dir / "slides"
    slide_images = sorted(
        [p for p in slides_dir.iterdir() if p.suffix.lower() in {".png", ".jpg", ".jpeg"}],
        key=lambda p: p.name,
    ) if slides_dir.exists() else []
    if not slide_images and not bg_path.exists():
        raise FileNotFoundError(f"Background image missing: {bg_path}")
    if slide_images and not bg_path.exists():
        bg_path = slide_images[0]

    ring_path = work_dir / "circle_ring.png"
    inner_ring_path = work_dir / "inner_ring.png"
    rays_path = work_dir / "light_rays.png"
    particles_path = work_dir / "particles_layer.png"

    make_mandala_ring(ring_path)
    make_inner_chakra(inner_ring_path)
    make_light_rays(rays_path)
    make_particles_layer(particles_path)

    cutout_path = Path(args.cutout) if args.cutout else (bhajans_dir / "default_cutout.png")
    if cutout_path.exists():
        # Ensure RGBA even if user dropped a white-BG raw image
        if cutout_path.name.endswith("_raw.png"):
            clean_cutout = work_dir / "fg_cutout.png"
            make_transparent_cutout(cutout_path, clean_cutout)
            cutout_path = clean_cutout
    else:
        cutout_path = None

    repo_root = auto_root.parent
    light_logo = repo_root / "assets" / "images" / "logo.png"
    dark_logo = repo_root / "assets" / "images" / "logo_black.png"
    out_mp4 = work_dir / f"{audio_path.stem}_2k_25d.mp4"

    print(f"[bhajan-25d] Audio: {audio_path.name} | Slides: {len(slide_images) or 1} | Target: {args.target_seconds or 'audio length'}s")
    build_bhajan_2k(
        image_path=bg_path,
        audio_path=audio_path,
        out_mp4=out_mp4,
        srt_path=srt_path,
        light_logo=light_logo if light_logo.exists() else None,
        dark_logo=dark_logo if dark_logo.exists() else None,
        target_seconds=args.target_seconds,
        encoder=args.encoder,
        parallax=True,
        fg_cutout=cutout_path,
        circle_ring=ring_path,
        inner_ring=inner_ring_path,
        light_rays=rays_path,
        particles_layer=particles_path,
        bg_images=slide_images,
    )
    print(f"[bhajan-25d] Render complete: {out_mp4}")

    if os.environ.get("YT_REFRESH_TOKEN"):
        meta_json = audio_path.with_suffix(".json")
        if not meta_json.exists() and os.environ.get("GROQ_API_KEY"):
            from bhajan_seo_groq import generate_bhajan_pack
            import json
            pack = generate_bhajan_pack(deity=args.deity, style="Bhajan", duration_hours=max(1, args.target_seconds // 3600 or 8))
            meta_json.write_text(json.dumps(pack, ensure_ascii=False, indent=2), encoding="utf-8")
        title = args.title
        desc = ""
        tags = ""
        if meta_json.exists():
            import json
            pack = json.loads(meta_json.read_text(encoding="utf-8"))
            title = title or pack.get("title", "")
            desc = pack.get("description", "")
            tags = ",".join(pack.get("tags", []))
        yt_script = Path(__file__).resolve().parent / "youtube_upload.py"
        if yt_script.exists():
            cmd = [
                sys.executable,
                str(yt_script),
                "--video", str(out_mp4),
                "--title", title or f"{args.deity} Bhajan | 2K 2.5D Devotional Stream | Endless Tape",
                "--privacy", "unlisted",
            ]
            if desc:
                cmd.extend(["--description", desc])
            if tags:
                cmd.extend(["--tags", tags])
            subprocess.run(cmd, check=True)


if __name__ == "__main__":
    main()
