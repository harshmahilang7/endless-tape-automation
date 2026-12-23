"""2K (2560x1440) Long-Form & 1080x1920 YouTube Shorts FFmpeg Assembler.

Supports GPU hardware encoding (`h264_nvenc` on Google Colab T4) and CPU (`libx264`),
rendering each story chapter independently and concatenating with `-c copy` for speed.
"""

from __future__ import annotations

import argparse
import json
import shlex
import subprocess
from pathlib import Path


def _run(cmd: list[str]) -> None:
    print(f"[assemble] $ {' '.join(shlex.quote(c) for c in cmd)}")
    subprocess.run(cmd, check=True)


def _probe_duration(media_path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(media_path),
        ],
        text=True,
    ).strip()
    return float(out)


def detect_encoder(requested: str = "auto") -> str:
    if requested == "cpu":
        return "libx264"
    try:
        encoders = subprocess.check_output(["ffmpeg", "-hide_banner", "-encoders"], text=True)
        if "h264_nvenc" in encoders and requested in ("auto", "nvenc"):
            probe = subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=c=black:s=256x256:d=0.1",
                    "-frames:v",
                    "1",
                    "-c:v",
                    "h264_nvenc",
                    "-f",
                    "null",
                    "-",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if probe.returncode == 0:
                return "h264_nvenc"
    except Exception:
        pass
    return "libx264"


def _encoder_flags(encoder: str) -> list[str]:
    if encoder == "h264_nvenc":
        return ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "22", "-maxrate", "8000k", "-bufsize", "16000k"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-maxrate", "6000k", "-bufsize", "12000k"]


def _format_ts(seconds: float) -> str:
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def _pick_logo(image_path: Path, light_logo: Path | None, dark_logo: Path | None, corner: str = "tr") -> Path | None:
    has_l = bool(light_logo and light_logo.exists())
    has_d = bool(dark_logo and dark_logo.exists())
    if not has_l and not has_d:
        return None
    if has_l and not has_d:
        return light_logo
    if has_d and not has_l:
        return dark_logo
    from PIL import Image
    import numpy as np

    im = Image.open(image_path).convert("L")
    w, h = im.size
    box = (0, 0, int(w * 0.25), int(h * 0.25)) if corner == "tl" else (int(w * 0.75), 0, w, int(h * 0.25))
    mean_luma = float(np.asarray(im.crop(box)).mean())
    return dark_logo if mean_luma > 145 else light_logo


def _render_ken_burns_segment(
    image_path: Path,
    audio_path: Path,
    out_mp4: Path,
    encoder: str,
    srt_path: Path | None = None,
    width: int = 2560,
    height: int = 1440,
    fps: int = 30,
    motion_idx: int = 0,
    logo_path: Path | None = None,
) -> float:
    dur = _probe_duration(audio_path)
    frames = max(30, int(dur * fps))

    # Supersample 2x before zoompan at native output resolution to eliminate pixel-stepping jitter
    ss_w, ss_h = width * 2, height * 2
    mode_m = motion_idx % 4
    if mode_m == 0:
        zp_expr = "z='min(zoom+0.00035,1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
    elif mode_m == 1:
        zp_expr = "z='if(lte(zoom,1.0),1.12,max(1.001,zoom-0.00035))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
    elif mode_m == 2:
        zp_expr = f"z='1.10':x='(iw-iw/zoom)*(on/{frames})':y='ih/2-(ih/zoom/2)'"
    else:
        zp_expr = f"z='1.10':x='(iw-iw/zoom)*(1-on/{frames})':y='ih/2-(ih/zoom/2)'"

    vf_parts = [
        f"scale={ss_w}:{ss_h}:force_original_aspect_ratio=increase:flags=lanczos",
        f"crop={ss_w}:{ss_h}",
        f"zoompan={zp_expr}:d={frames}:s={width}x{height}:fps={fps}",
        "vignette=PI/6",
        "format=yuv420p",
    ]
    if srt_path and srt_path.exists() and srt_path.stat().st_size > 0:
        esc = str(srt_path).replace("\\", "/").replace(":", "\\:")
        vf_parts.append(
            f"subtitles='{esc}':original_size={width}x{height}:force_style='FontName=DejaVu Sans,FontSize=28,Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,Outline=2,Shadow=1,Alignment=2,MarginV=36'"
        )

    if logo_path and logo_path.exists():
        fc = (
            f"[0:v]{','.join(vf_parts)}[base];"
            f"[2:v]scale=150:-1[lg];"
            f"[base][lg]overlay=W-w-48:H-h-40[vout]"
        )
        cmd = [
            "ffmpeg", "-y", "-loop", "1", "-i", str(image_path), "-i", str(audio_path), "-i", str(logo_path),
            "-filter_complex", fc, "-map", "[vout]", "-map", "1:a",
            *_encoder_flags(encoder), "-c:a", "aac", "-b:a", "192k", "-shortest", str(out_mp4),
        ]
    else:
        cmd = [
            "ffmpeg", "-y", "-loop", "1", "-i", str(image_path), "-i", str(audio_path),
            "-vf", ",".join(vf_parts),
            *_encoder_flags(encoder), "-c:a", "aac", "-b:a", "192k", "-shortest", str(out_mp4),
        ]
    _run(cmd)
    return dur


def _find_fontfile() -> str:
    for fp in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "C:/Windows/Fonts/georgiab.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    ):
        if Path(fp).exists():
            return fp.replace(":", "\\:")
    return ""


def _render_card_segment(
    bg_image: Path,
    out_mp4: Path,
    encoder: str,
    title_line: str,
    width: int = 2560,
    height: int = 1440,
    duration: float = 5.0,
) -> None:
    font_opt = f":fontfile='{_find_fontfile()}'" if _find_fontfile() else ""
    vf = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},"
        f"eq=brightness=-0.12,format=yuv420p,"
        f"drawtext=text='{title_line}'{font_opt}:fontcolor=white@0.92:fontsize=56:x=(w-text_w)/2:y=(h-text_h)/2"
    )
    cmd = [
        "ffmpeg",
        "-y",
        "-loop",
        "1",
        "-i",
        str(bg_image),
        "-f",
        "lavfi",
        "-i",
        "anullsrc=channel_layout=stereo:sample_rate=44100",
        "-t",
        str(duration),
        "-vf",
        vf,
        *_encoder_flags(encoder),
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        str(out_mp4),
    ]
    _run(cmd)


def _render_multi_shot_chapter(
    shots: list[Path],
    audio_path: Path,
    out_mp4: Path,
    encoder: str,
    srt_path: Path | None = None,
    width: int = 2560,
    height: int = 1440,
    fps: int = 30,
    logo_path: Path | None = None,
) -> float:
    if len(shots) <= 1:
        return _render_ken_burns_segment(
            shots[0], audio_path, out_mp4, encoder, srt_path=srt_path,
            width=width, height=height, fps=fps, logo_path=logo_path,
        )

    dur = _probe_duration(audio_path)
    per_shot = dur / len(shots)
    sub_dir = out_mp4.parent / f"{out_mp4.stem}_shots"
    sub_dir.mkdir(parents=True, exist_ok=True)

    ss_w, ss_h = width * 2, height * 2
    sub_clips: list[Path] = []
    for s_idx, shot in enumerate(shots):
        clip = sub_dir / f"s_{s_idx:02d}.mp4"
        vid_src = shot.with_suffix(".mp4")
        if vid_src.exists():
            vf = f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos,crop={width}:{height},fps={fps},vignette=PI/6,format=yuv420p"
            _run(
                [
                    "ffmpeg", "-y", "-stream_loop", "-1", "-i", str(vid_src), "-t", f"{per_shot:.2f}",
                    "-vf", vf, *_encoder_flags(encoder), "-an", str(clip),
                ]
            )
        else:
            frames = max(30, int(per_shot * fps))
            zp_expr = (
                "z='min(zoom+0.00035,1.10)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
                if s_idx % 2 == 0
                else "z='if(lte(zoom,1.0),1.10,max(1.001,zoom-0.00035))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
            )
            vf = (
                f"scale={ss_w}:{ss_h}:force_original_aspect_ratio=increase:flags=lanczos,"
                f"crop={ss_w}:{ss_h},zoompan={zp_expr}:d={frames}:s={width}x{height}:fps={fps},"
                "vignette=PI/6,format=yuv420p"
            )
            _run(
                [
                    "ffmpeg", "-y", "-loop", "1", "-i", str(shot), "-t", f"{per_shot:.2f}",
                    "-vf", vf, *_encoder_flags(encoder), "-an", str(clip),
                ]
            )
        sub_clips.append(clip)

    clist = sub_dir / "concat.txt"
    clist.write_text("\n".join(f"file '{c.resolve().as_posix()}'" for c in sub_clips), encoding="utf-8")
    raw_vis = sub_dir / "vis.mp4"
    _run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(clist), "-c:v", "copy", str(raw_vis)])

    if logo_path and logo_path.exists():
        fc = "[0:v]null[base];[2:v]scale=150:-1[lg];[base][lg]overlay=W-w-48:H-h-40[vout]"
        _run(
            [
                "ffmpeg", "-y", "-i", str(raw_vis), "-i", str(audio_path), "-i", str(logo_path),
                "-filter_complex", fc, "-map", "[vout]", "-map", "1:a",
                *_encoder_flags(encoder), "-c:a", "aac", "-b:a", "192k", "-shortest", str(out_mp4),
            ]
        )
    else:
        _run(
            [
                "ffmpeg", "-y", "-i", str(raw_vis), "-i", str(audio_path),
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", str(out_mp4),
            ]
        )
    return dur


def assemble_long_2k(
    work: Path,
    plan: dict,
    encoder: str,
    burn_subs: bool = True,
    light_logo: Path | None = None,
    dark_logo: Path | None = None,
) -> Path:
    seg_dir = work / "segments"
    seg_dir.mkdir(parents=True, exist_ok=True)
    segments: list[Path] = []
    elapsed = 0.0
    timestamps: list[str] = []

    hook_aud = work / "audio" / "hook_mix.wav"
    hook_srt = (work / "audio" / "hook.srt") if burn_subs else None
    if hook_aud.exists():
        hook_seg = seg_dir / "00_hook.mp4"
        timestamps.append("00:00:00 Hook")
        hook_img = work / "images" / "scene_00.png"
        elapsed += _render_ken_burns_segment(
            hook_img,
            hook_aud,
            hook_seg,
            encoder,
            srt_path=hook_srt,
            width=2560,
            height=1440,
            motion_idx=0,
            logo_path=_pick_logo(hook_img, light_logo, dark_logo, "tr"),
        )
        segments.append(hook_seg)
    else:
        intro = seg_dir / "00_intro.mp4"
        _render_card_segment(work / "images" / "scene_00.png", intro, encoder, "—— WELCOME ——")
        segments.append(intro)
        timestamps.append("00:00:00 Intro")
        elapsed = 5.0

    for idx, ch in enumerate(plan.get("chapters", [])):
        seg = seg_dir / f"ch_{idx:02d}.mp4"
        shots = sorted((work / "images").glob(f"scene_{idx:02d}_*.png"))
        if not shots:
            shots = [work / "images" / f"scene_{idx:02d}.png"]
        aud = work / "audio" / f"ch_{idx:02d}_mix.wav"
        srt = (work / "audio" / f"ch_{idx:02d}.srt") if burn_subs else None
        timestamps.append(f"{_format_ts(elapsed)} {ch['chapter_title']}")
        dur = _render_multi_shot_chapter(
            shots,
            aud,
            seg,
            encoder,
            srt_path=srt,
            width=2560,
            height=1440,
            logo_path=_pick_logo(shots[0], light_logo, dark_logo, "br"),
        )
        elapsed += dur
        segments.append(seg)

    outro = seg_dir / "99_outro.mp4"
    _render_card_segment(work / "images" / "scene_00.png", outro, encoder, "Thank you for watching")
    segments.append(outro)

    (work / "chapters_timestamps.txt").write_text("\n".join(timestamps), encoding="utf-8")

    concat_list = seg_dir / "concat.txt"
    concat_list.write_text(
        "\n".join(f"file '{p.resolve().as_posix()}'" for p in segments),
        encoding="utf-8",
    )
    final_mp4 = work / "final_long.mp4"
    _run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list),
            "-c:v",
            "copy",
            "-c:a",
            "copy",
            "-movflags",
            "+faststart",
            str(final_mp4),
        ]
    )
    return final_mp4


def assemble_short(
    work: Path,
    encoder: str,
    light_logo: Path | None = None,
    dark_logo: Path | None = None,
) -> Path:
    seg_dir = work / "segments_short"
    seg_dir.mkdir(parents=True, exist_ok=True)
    aud = work / "audio" / "short_mix.wav"
    srt = work / "audio" / "short_voice.srt"
    total_dur = min(58.0, _probe_duration(aud))

    imgs = sorted((work / "images").glob("short_*.png"))
    if not imgs:
        raise FileNotFoundError("No short_*.png images found.")
    per_scene = total_dur / len(imgs)

    # Build silent visual segments first, then mux full Short audio + burned captions
    vis_segs: list[Path] = []
    for idx, img in enumerate(imgs):
        seg = seg_dir / f"s_{idx:02d}.mp4"
        vid_src = img.with_suffix(".mp4")
        if vid_src.exists():
            vf = "scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920,fps=30,format=yuv420p"
            _run(
                [
                    "ffmpeg", "-y", "-stream_loop", "-1", "-i", str(vid_src), "-t", f"{per_scene:.2f}",
                    "-vf", vf, *_encoder_flags(encoder), "-an", str(seg),
                ]
            )
        else:
            frames = max(30, int(per_scene * 30))
            z_expr = "min(zoom+0.0012,1.18)" if idx % 2 == 0 else "if(lte(zoom,1.0),1.18,max(1.001,zoom-0.0012))"
            vf = (
                "scale=2160:3840:force_original_aspect_ratio=increase:flags=lanczos,crop=2160:3840,"
                f"zoompan=z='{z_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30,"
                "format=yuv420p"
            )
            _run(
                [
                    "ffmpeg", "-y", "-loop", "1", "-i", str(img), "-t", f"{per_scene:.2f}",
                    "-vf", vf, *_encoder_flags(encoder), "-an", str(seg),
                ]
            )
        vis_segs.append(seg)

    concat_list = seg_dir / "concat.txt"
    concat_list.write_text(
        "\n".join(f"file '{p.resolve().as_posix()}'" for p in vis_segs),
        encoding="utf-8",
    )
    raw_vis = seg_dir / "short_vis.mp4"
    _run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-c:v", "copy", str(raw_vis)])

    final_short = work / "final_short.mp4"
    esc_srt = str(srt).replace("\\", "/").replace(":", "\\:")
    # Safe-zone Shorts captions: lower-center above title bar (MarginV=380), clear of right buttons (MarginR=170) & top bar
    sub_filter = (
        f"subtitles='{esc_srt}':original_size=1080x1920:"
        "force_style='FontName=DejaVu Sans,FontSize=42,Bold=1,PrimaryColour=&H00FFFFFF,"
        "OutlineColour=&H00000000,Outline=3,Shadow=2,Alignment=2,MarginV=380,MarginL=80,MarginR=170'"
    )
    short_logo = light_logo if (light_logo and light_logo.exists()) else _pick_logo(imgs[0], light_logo, dark_logo, "tl")
    if short_logo and short_logo.exists():
        fc = f"[0:v]{sub_filter}[sub];[2:v]scale=96:-1[lg];[sub][lg]overlay=42:190[vout]"
        _run(
            [
                "ffmpeg", "-y", "-i", str(raw_vis), "-i", str(aud), "-i", str(short_logo),
                "-filter_complex", fc, "-map", "[vout]", "-map", "1:a",
                *_encoder_flags(encoder), "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
                str(final_short),
            ]
        )
    else:
        _run(
            [
                "ffmpeg", "-y", "-i", str(raw_vis), "-i", str(aud), "-vf", sub_filter,
                *_encoder_flags(encoder), "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
                str(final_short),
            ]
        )
    return final_short


def main() -> None:
    parser = argparse.ArgumentParser(description="Assemble 2K long-form & 9:16 Short videos.")
    parser.add_argument("--plan", default="work/plan.json")
    parser.add_argument("--work-dir", default="work")
    parser.add_argument("--mode", choices=["long", "short", "both"], default="both")
    parser.add_argument("--encoder", choices=["auto", "nvenc", "cpu"], default="auto")
    parser.add_argument("--burn-long-subs", action="store_true", help="Burn captions into 2K long video (off by default like Mahakavya Studios)")
    parser.add_argument("--logo", default="../assets/images/logo.png")
    parser.add_argument("--dark-logo", default="../assets/images/logo_black.png")
    args = parser.parse_args()

    work = Path(args.work_dir)
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    encoder = detect_encoder(args.encoder)
    light_logo = Path(args.logo) if args.logo else None
    dark_logo = Path(args.dark_logo) if args.dark_logo else None
    print(f"[assemble] Using video encoder: {encoder}")

    if args.mode in ("long", "both"):
        out_long = assemble_long_2k(
            work, plan, encoder, burn_subs=args.burn_long_subs, light_logo=light_logo, dark_logo=dark_logo
        )
        print(f"[assemble] Built 2K long video -> {out_long}")

    if args.mode in ("short", "both") and plan.get("short"):
        out_short = assemble_short(work, encoder, light_logo=light_logo, dark_logo=dark_logo)
        print(f"[assemble] Built Short video -> {out_short}")


if __name__ == "__main__":
    main()
