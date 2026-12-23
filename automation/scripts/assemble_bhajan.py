"""2.5D Bhajan / Kirtan / Devotional Music Assembler (2K 2560x1440, 0-credit single-image + circular visualizer + 8h loop)."""

from __future__ import annotations

import argparse
import shlex
import subprocess
from pathlib import Path


def _run(cmd: list[str]) -> None:
    print(f"[bhajan] $ {' '.join(shlex.quote(c) for c in cmd)}")
    subprocess.run(cmd, check=True)


def _detect_encoder(requested: str = "auto") -> str:
    if requested == "cpu":
        return "libx264"
    try:
        enc = subprocess.check_output(["ffmpeg", "-hide_banner", "-encoders"], text=True)
        if "h264_nvenc" in enc and requested in ("auto", "nvenc"):
            probe = subprocess.run(
                [
                    "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.1",
                    "-frames:v", "1", "-c:v", "h264_nvenc", "-f", "null", "-",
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
        return ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "22", "-maxrate", "6000k", "-bufsize", "12000k"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-maxrate", "4000k", "-bufsize", "8000k"]


def _probe_duration(path: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        text=True,
    ).strip()
    return float(out)


def _pick_logo(image_path: Path, light_logo: Path | None, dark_logo: Path | None) -> Path | None:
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
    mean_luma = float(np.asarray(im.crop((int(w * 0.75), 0, w, int(h * 0.25)))).mean())
    return dark_logo if mean_luma > 145 else light_logo


def _build_25d_slider_bg(
    slides: list[Path],
    unit_dur: float,
    out_bg: Path,
    enc: str,
) -> Path:
    """Render 8-12 images into a continuous 2K 2.5D parallax slideshow with varied slider transitions."""
    n = len(slides)
    xfade_dur = 1.2
    seg_dur = max(6.0, (unit_dur + xfade_dur * (n - 1)) / n)
    frames = max(180, int(round(seg_dur * 30)))

    motions = [
        f"scale=2880:1620:force_original_aspect_ratio=increase:flags=lanczos,crop=2880:1620,zoompan=z='min(zoom+0.0007,1.14)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=2560x1440:fps=30",
        f"scale=2880:1620:force_original_aspect_ratio=increase:flags=lanczos,crop=2880:1620,zoompan=z='if(lte(on,1),1.14,max(1.001,zoom-0.0007))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=2560x1440:fps=30",
        f"scale=2960:1665:force_original_aspect_ratio=increase:flags=lanczos,crop=2960:1665,crop=2560:1440:x='(iw-2560)*on/{frames}':y='(ih-1440)/2'",
        f"scale=2960:1665:force_original_aspect_ratio=increase:flags=lanczos,crop=2960:1665,crop=2560:1440:x='(iw-2560)*(1-on/{frames})':y='(ih-1440)/2'",
        f"scale=2920:1642:force_original_aspect_ratio=increase:flags=lanczos,crop=2920:1642,crop=2560:1440:x='(iw-2560)*0.5*(1+sin(PI*on/{frames}))':y='(ih-1440)*(1-on/{frames})'",
        f"scale=2880:1620:force_original_aspect_ratio=increase:flags=lanczos,crop=2880:1620,zoompan=z='min(zoom+0.0006,1.12)':x='(iw-iw/zoom)*0.25':y='(ih-ih/zoom)*0.35':d={frames}:s=2560x1440:fps=30",
    ]
    transitions = ["slideleft", "smoothright", "slideright", "slideup", "smoothleft", "fade"]

    inputs: list[str] = []
    chains: list[str] = []
    for i, img in enumerate(slides):
        inputs.extend(["-loop", "1", "-framerate", "30", "-t", f"{seg_dur:.2f}", "-i", str(img)])
        motion = motions[i % len(motions)]
        chains.append(f"[{i}:v]{motion},vignette=PI/6,format=yuv420p,setsar=1[s{i}]")

    cur = "s0"
    offset = seg_dur - xfade_dur
    for i in range(1, n):
        tr = transitions[(i - 1) % len(transitions)]
        nxt = f"x{i}"
        chains.append(f"[{cur}][s{i}]xfade=transition={tr}:duration={xfade_dur}:offset={offset:.2f}[{nxt}]")
        cur = nxt
        offset += seg_dur - xfade_dur

    chains.append(f"[{cur}]trim=duration={unit_dur:.2f},setpts=PTS-STARTPTS[vout]")
    _run(
        [
            "ffmpeg", "-y", *inputs,
            "-filter_complex", ";".join(chains),
            "-map", "[vout]", *_encoder_flags(enc), "-an", str(out_bg),
        ]
    )
    return out_bg


def build_bhajan_2k(
    image_path: Path,
    audio_path: Path,
    out_mp4: Path,
    srt_path: Path | None = None,
    light_logo: Path | None = None,
    dark_logo: Path | None = None,
    target_seconds: int = 0,
    encoder: str = "auto",
    video_clip: Path | None = None,
    parallax: bool = True,
    fg_cutout: Path | None = None,
    circle_ring: Path | None = None,
    inner_ring: Path | None = None,
    light_rays: Path | None = None,
    particles_layer: Path | None = None,
    bg_images: list[Path] | None = None,
) -> Path:
    """Render a 2.5D 2K loop unit (multi-slide 2.5D parallax BG + rotating mandala + cutout + particles + lyrics + logo)."""
    enc = _detect_encoder(encoder)
    unit_dur = min(_probe_duration(audio_path), float(target_seconds)) if 0 < target_seconds <= 60 else _probe_duration(audio_path)

    valid_slides = [p for p in (bg_images or []) if p.exists()]
    if video_clip and video_clip.exists():
        pp_clip = out_mp4.with_name("bhajan_pingpong.mp4")
        _run(
            [
                "ffmpeg", "-y", "-i", str(video_clip),
                "-filter_complex", "[0:v]scale=2560:1440:force_original_aspect_ratio=increase:flags=lanczos,crop=2560:1440,fps=30,split[f][r];[r]reverse[rv];[f][rv]concat=n=2:v=1:a=0,format=yuv420p[v]",
                "-map", "[v]", *_encoder_flags(enc), "-an", str(pp_clip),
            ]
        )
        bg_chain = (
            "[0:v]scale=2800:1575:flags=lanczos,crop=2560:1440:x='110*sin(2*PI*t/22)':y='55*cos(2*PI*t/18)',"
            "vignette=PI/6,format=rgba[bg]"
        )
        bg_input = ["-stream_loop", "-1", "-i", str(pp_clip)]
    elif len(valid_slides) > 1:
        slider_bg = _build_25d_slider_bg(valid_slides, unit_dur, out_mp4.with_name("bhajan_slider_bg.mp4"), enc)
        bg_chain = "[0:v]format=rgba[bg]"
        bg_input = ["-stream_loop", "-1", "-i", str(slider_bg)]
    else:
        bg_chain = (
            "[0:v]scale=2800:1575:force_original_aspect_ratio=increase:flags=lanczos,"
            "crop=2560:1440:x='110*(0.5+0.5*sin(2*PI*t/24))':y='60*(0.5+0.5*cos(2*PI*t/20))',"
            "vignette=PI/6,format=rgba[bg]"
        )
        bg_input = ["-loop", "1", "-framerate", "30", "-i", str(image_path)]

    inputs = [*bg_input, "-i", str(audio_path)]
    next_idx = 2
    chains = [bg_chain]
    cur_v = "bg"

    # Layer 2: Rotating golden sacred mandala ring behind subject
    if circle_ring and circle_ring.exists():
        ring_idx = next_idx
        next_idx += 1
        inputs.extend(["-loop", "1", "-framerate", "30", "-i", str(circle_ring)])
        chains.append(
            f"[{ring_idx}:v]format=rgba,scale=940:940,rotate='2*PI*t/32':c=none:ow=940:oh=940[ring]"
        )
        ring_x = "W*0.62-w/2+14*sin(2*PI*t/14)" if (fg_cutout and fg_cutout.exists()) else "(W-w)/2"
        ring_y = "H*0.44-h/2+10*cos(2*PI*t/11)" if (fg_cutout and fg_cutout.exists()) else "H*0.44-h/2"
        chains.append(f"[{cur_v}][ring]overlay=x='{ring_x}':y='{ring_y}'[v_ring]")
        cur_v = "v_ring"

    # Layer 2b: Counter-rotating inner lotus chakra ring
    if inner_ring and inner_ring.exists():
        ir_idx = next_idx
        next_idx += 1
        inputs.extend(["-loop", "1", "-framerate", "30", "-i", str(inner_ring)])
        chains.append(
            f"[{ir_idx}:v]format=rgba,scale=640:640,rotate='-2*PI*t/18':c=none:ow=640:oh=640[iring]"
        )
        ir_x = "W*0.62-w/2+14*sin(2*PI*t/14)" if (fg_cutout and fg_cutout.exists()) else "(W-w)/2"
        ir_y = "H*0.44-h/2+10*cos(2*PI*t/11)" if (fg_cutout and fg_cutout.exists()) else "H*0.44-h/2"
        chains.append(f"[{cur_v}][iring]overlay=x='{ir_x}':y='{ir_y}'[v_iring]")
        cur_v = "v_iring"

    # Layer 3: Transparent floating foreground subject cutout (no square box)
    if fg_cutout and fg_cutout.exists() and parallax:
        fg_idx = next_idx
        next_idx += 1
        inputs.extend(["-loop", "1", "-framerate", "30", "-i", str(fg_cutout)])
        chains.append(f"[{fg_idx}:v]format=rgba,scale=-1:1220[fg]")
        chains.append(
            f"[{cur_v}][fg]overlay=x='W*0.62-w/2+24*sin(2*PI*t/12)':y='H-h+16*cos(2*PI*t/9)'[v_fg]"
        )
        cur_v = "v_fg"

    # Layer 3b: Soft volumetric divine light rays
    if light_rays and light_rays.exists():
        ry_idx = next_idx
        next_idx += 1
        inputs.extend(["-loop", "1", "-framerate", "30", "-i", str(light_rays)])
        chains.append(
            f"[{ry_idx}:v]format=rgba,scale=2760:1552,crop=2560:1440:x='100*(0.5+0.5*sin(2*PI*t/26))':y='50*(0.5+0.5*cos(2*PI*t/22))'[rays]"
        )
        chains.append(f"[{cur_v}][rays]overlay=0:0[v_rays]")
        cur_v = "v_rays"

    # Layer 4: Drifting golden divine bokeh / dust particles
    if particles_layer and particles_layer.exists():
        pt_idx = next_idx
        next_idx += 1
        inputs.extend(["-loop", "1", "-framerate", "30", "-i", str(particles_layer)])
        chains.append(
            f"[{pt_idx}:v]format=rgba,scale=2840:1598,"
            f"crop=2560:1440:x='140*(0.5+0.5*sin(2*PI*t/19))':y='140*(0.5+0.5*cos(2*PI*t/15))'[pts]"
        )
        chains.append(f"[{cur_v}][pts]overlay=0:0[v_pts]")
        cur_v = "v_pts"

    # Normalize audio to -18 LUFS
    aud_chain = "[1:a]aformat=sample_rates=44100:channel_layouts=stereo,loudnorm=I=-18:TP=-1.5:LRA=11[aout]"
    chains.append(aud_chain)

    logo = _pick_logo(image_path, light_logo, dark_logo)
    sub_clause = ""
    if srt_path and srt_path.exists() and srt_path.stat().st_size > 0:
        esc = str(srt_path).replace("\\", "/").replace(":", "\\:")
        sub_clause = (
            f",subtitles='{esc}':"
            "force_style='FontName=Noto Sans Devanagari,FontSize=20,Bold=1,PrimaryColour=&H00D8F4FF,"
            "OutlineColour=&H00120A04,Outline=2.2,Shadow=1.5,Alignment=2,MarginV=28'"
        )

    if logo and logo.exists():
        inputs.extend(["-loop", "1", "-framerate", "30", "-i", str(logo)])
        chains.append(f"[{next_idx}:v]format=rgba,scale=175:-1,colorchannelmixer=aa=0.92[lg]")
        chains.append(f"[{cur_v}][lg]overlay=W-w-48:40{sub_clause},format=yuv420p[vout]")
    else:
        chains.append(f"[{cur_v}]null{sub_clause},format=yuv420p[vout]")

    fc = ";".join(chains)

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    loop_unit = out_mp4 if (target_seconds <= 0 or target_seconds <= unit_dur + 1) else out_mp4.with_name("bhajan_unit.mp4")

    _run(
        [
            "ffmpeg", "-y", *inputs, "-t", f"{unit_dur:.2f}",
            "-filter_complex", fc, "-map", "[vout]", "-map", "[aout]",
            *_encoder_flags(enc), "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
            str(loop_unit),
        ]
    )

    if loop_unit != out_mp4:
        _run(
            [
                "ffmpeg", "-y", "-stream_loop", "-1", "-i", str(loop_unit),
                "-t", str(target_seconds), "-c:v", "copy", "-c:a", "copy", "-movflags", "+faststart",
                str(out_mp4),
            ]
        )

    return out_mp4


def main() -> None:
    parser = argparse.ArgumentParser(description="Build 2.5D 2K Bhajan / Kirtan video.")
    parser.add_argument("--image", required=True)
    parser.add_argument("--audio", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--srt", default="")
    parser.add_argument("--logo", default="../assets/images/logo.png")
    parser.add_argument("--dark-logo", default="../assets/images/logo_black.png")
    parser.add_argument("--target-seconds", type=int, default=0, help="0 = audio length, 28800 = 8h loop")
    parser.add_argument("--video-clip", default="", help="Optional moving veo-lite clip for ping-pong loop")
    parser.add_argument("--fg-cutout", default="", help="Optional transparent RGBA foreground subject cutout")
    parser.add_argument("--circle-ring", default="", help="Optional transparent RGBA rotating mandala/circle ring")
    parser.add_argument("--inner-ring", default="", help="Optional transparent RGBA counter-rotating inner chakra")
    parser.add_argument("--light-rays", default="", help="Optional transparent RGBA volumetric light rays")
    parser.add_argument("--particles", default="", help="Optional transparent RGBA drifting particles overlay")
    parser.add_argument("--no-parallax", action="store_true", help="Disable multi-layer 2.5D parallax")
    parser.add_argument("--encoder", choices=["auto", "nvenc", "cpu"], default="auto")
    args = parser.parse_args()

    build_bhajan_2k(
        image_path=Path(args.image),
        audio_path=Path(args.audio),
        out_mp4=Path(args.out),
        srt_path=Path(args.srt) if args.srt else None,
        light_logo=Path(args.logo) if args.logo else None,
        dark_logo=Path(args.dark_logo) if args.dark_logo else None,
        target_seconds=args.target_seconds,
        encoder=args.encoder,
        video_clip=Path(args.video_clip) if args.video_clip else None,
        parallax=not args.no_parallax,
        fg_cutout=Path(args.fg_cutout) if args.fg_cutout else None,
        circle_ring=Path(args.circle_ring) if args.circle_ring else None,
        inner_ring=Path(args.inner_ring) if args.inner_ring else None,
        light_rays=Path(args.light_rays) if args.light_rays else None,
        particles_layer=Path(args.particles) if args.particles else None,
    )


if __name__ == "__main__":
    main()
