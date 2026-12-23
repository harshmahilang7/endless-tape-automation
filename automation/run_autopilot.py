"""Unified Autopilot Runner for Google Colab CLI, GitHub Actions, or Local execution."""

from __future__ import annotations

import argparse
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPTS = ROOT / "scripts"


def _run(script: str, args: list[str]) -> None:
    cmd = [sys.executable, str(SCRIPTS / script), *args]
    print(f"[autopilot] >>> {' '.join(shlex.quote(c) for c in cmd)}")
    subprocess.run(cmd, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run ENDLESS_TAPE Stories of God Autopilot.")
    parser.add_argument("--mode", choices=["long", "short", "both"], default="both")
    parser.add_argument("--duration", type=int, default=15, help="Long video duration in minutes (10-30)")
    parser.add_argument("--language", default="hi", help="hi or en")
    parser.add_argument("--topic", default="", help="Optional custom story topic")
    parser.add_argument("--credit-mode", choices=["zero", "hybrid", "full"], default="hybrid")
    parser.add_argument("--tts-engine", choices=["auto", "elevenlabs", "sarvam", "parler", "xtts", "edge"], default="auto")
    parser.add_argument("--ref-voice", default="assets/narrator_ref.wav")
    parser.add_argument("--gflow-profile", default="")
    parser.add_argument("--encoder", choices=["auto", "nvenc", "cpu"], default="auto")
    parser.add_argument("--strict-gflow", action="store_true")
    parser.add_argument("--skip-upload", action="store_true")
    parser.add_argument("--use-staged", action="store_true", help="Use pre-generated local visuals in work_staged/")
    parser.add_argument("--work-dir", default=str(ROOT / "work"))
    args = parser.parse_args()

    work_dir = Path(args.work_dir)
    staged_dir = ROOT / "work_staged"
    if args.use_staged and (staged_dir / "plan.json").exists():
        import shutil
        work_dir.mkdir(parents=True, exist_ok=True)
        shutil.copytree(staged_dir, work_dir, dirs_exist_ok=True)
        print(f"[autopilot] Loaded staged local gflow visuals from {staged_dir}")

    plan_path = work_dir / "plan.json"

    if not (args.use_staged and plan_path.exists()):
        _run(
            "brain_groq.py",
            [
                "--duration",
                str(args.duration),
                "--language",
                args.language,
                "--topic",
                args.topic,
                "--out",
                str(plan_path),
            ],
        )

    media_args = [
        "--plan",
        str(plan_path),
        "--work-dir",
        str(work_dir),
        "--mode",
        args.mode,
        "--credit-mode",
        args.credit_mode,
        "--tts-engine",
        args.tts_engine,
        "--ref-voice",
        args.ref_voice,
    ]
    if args.gflow_profile:
        media_args.extend(["--gflow-profile", args.gflow_profile])
    if args.strict_gflow:
        media_args.append("--strict-gflow")
    _run("generate_media.py", media_args)

    _run(
        "assemble_video.py",
        [
            "--plan",
            str(plan_path),
            "--work-dir",
            str(work_dir),
            "--mode",
            args.mode,
            "--encoder",
            args.encoder,
        ],
    )

    if not args.skip_upload:
        _run(
            "youtube_upload.py",
            [
                "--plan",
                str(plan_path),
                "--work-dir",
                str(work_dir),
                "--mode",
                args.mode,
            ],
        )


if __name__ == "__main__":
    main()
