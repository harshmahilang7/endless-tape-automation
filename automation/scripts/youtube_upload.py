"""YouTube Auto-Upload, Playlist Matching & +48h Safety Buffer."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import time
from pathlib import Path

import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube",
]


def _get_youtube_client():
    cid = os.environ["YT_CLIENT_ID"]
    csec = os.environ["YT_CLIENT_SECRET"]
    rtok = os.environ["YT_REFRESH_TOKEN"]
    creds = Credentials(
        token=None,
        refresh_token=rtok,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=cid,
        client_secret=csec,
    )
    creds.refresh(Request())
    return build("youtube", "v3", credentials=creds)


def _find_or_create_playlist(yt, title: str) -> str:
    resp = yt.playlists().list(part="snippet", mine=True, maxResults=50).execute()
    for item in resp.get("items", []):
        if item["snippet"]["title"].strip().lower() == title.strip().lower():
            return item["id"]
    created = yt.playlists().insert(
        part="snippet,status",
        body={
            "snippet": {"title": title, "description": f"{title} — Sacred Stories"},
            "status": {"privacyStatus": "public"},
        },
    ).execute()
    return created["id"]


def _resumable_upload(yt, video_path: Path, body: dict) -> str:
    media = MediaFileUpload(str(video_path), chunksize=10 * 1024 * 1024, resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    chunk_retries = 0
    while resp is None:
        try:
            status, resp = req.next_chunk()
            chunk_retries = 0
            if status:
                print(f"[upload] {video_path.name}: {int(status.progress() * 100)}%")
        except Exception as exc:
            chunk_retries += 1
            if chunk_retries > 6:
                raise
            wait_s = min(90, 10 * (2 ** (chunk_retries - 1)))
            print(f"[upload] Transient error ({exc}); waiting {wait_s}s and resuming from last chunk...")
            time.sleep(wait_s)
    return resp["id"]


def _publish_at_iso(hours_ahead: int = 48) -> str:
    t = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=hours_ahead)
    return t.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def upload_package(work: Path, plan: dict, mode: str = "both", hours_ahead: int = 48) -> dict[str, str]:
    yt = _get_youtube_client()
    results: dict[str, str] = {}
    publish_at = _publish_at_iso(hours_ahead)

    if mode in ("long", "both") and (work / "final_long.mp4").exists():
        ts_file = work / "chapters_timestamps.txt"
        chapters_block = ts_file.read_text(encoding="utf-8") if ts_file.exists() else ""
        desc = f"{plan.get('description', '')}\n\nChapters:\n{chapters_block}".strip()
        body = {
            "snippet": {
                "title": plan["title"][:100],
                "description": desc[:5000],
                "tags": plan.get("tags", [])[:25],
                "categoryId": "24",
            },
            "status": {
                "privacyStatus": "private",
                "publishAt": publish_at,
                "selfDeclaredMadeForKids": False,
            },
        }
        vid = _resumable_upload(yt, work / "final_long.mp4", body)
        results["long_video_id"] = vid

        thumb = work / "thumbnail.jpg"
        if thumb.exists():
            yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(thumb))).execute()

        pl_name = plan.get("playlist_name")
        if pl_name:
            try:
                pl_id = _find_or_create_playlist(yt, pl_name)
                yt.playlistItems().insert(
                    part="snippet",
                    body={"snippet": {"playlistId": pl_id, "resourceId": {"kind": "youtube#video", "videoId": vid}}},
                ).execute()
            except Exception as exc:
                print(f"[upload] Playlist attach skipped: {exc}")

    if mode in ("short", "both") and (work / "final_short.mp4").exists() and plan.get("short"):
        short = plan["short"]
        body = {
            "snippet": {
                "title": short["title"][:100],
                "description": short.get("description", "")[:5000],
                "tags": short.get("tags", [])[:15],
                "categoryId": "24",
            },
            "status": {
                "privacyStatus": "private",
                "publishAt": publish_at,
                "selfDeclaredMadeForKids": False,
            },
        }
        sid = _resumable_upload(yt, work / "final_short.mp4", body)
        results["short_video_id"] = sid

    webhook = os.getenv("SHEET_WEBHOOK_URL")
    if webhook and results:
        try:
            requests.post(webhook, json={"title": plan.get("title"), **results}, timeout=10)
        except Exception as exc:
            print(f"[upload] Sheet webhook warning: {exc}")

    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Upload Story, Short, or Bhajan to YouTube.")
    parser.add_argument("--plan", default="work/plan.json")
    parser.add_argument("--work-dir", default="work")
    parser.add_argument("--mode", choices=["long", "short", "both"], default="both")
    parser.add_argument("--delay-hours", type=int, default=48)
    parser.add_argument("--video", default="", help="Direct MP4 upload path (bypasses --plan)")
    parser.add_argument("--title", default="")
    parser.add_argument("--description", default="")
    parser.add_argument("--tags", default="", help="Comma-separated tags")
    parser.add_argument("--thumbnail", default="", help="Optional custom JPEG/PNG thumbnail path")
    parser.add_argument("--out-json", default="", help="Optional JSON path to save uploaded video_id and url")
    parser.add_argument("--privacy", choices=["private", "unlisted", "public"], default="private")
    args = parser.parse_args()

    if args.video:
        yt = _get_youtube_client()
        status: dict = {"privacyStatus": args.privacy, "selfDeclaredMadeForKids": False}
        if args.privacy == "private":
            status["publishAt"] = _publish_at_iso(args.delay_hours)
        body = {
            "snippet": {
                "title": (args.title or Path(args.video).stem)[:100],
                "description": args.description[:5000],
                "tags": [t.strip() for t in args.tags.split(",") if t.strip()][:25],
                "categoryId": "10",
            },
            "status": status,
        }
        vid = _resumable_upload(yt, Path(args.video), body)
        if args.thumbnail and Path(args.thumbnail).exists():
            for th_try in range(1, 4):
                try:
                    yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(args.thumbnail))).execute()
                    break
                except Exception as exc:
                    if th_try >= 3:
                        print(f"[upload] Warning: thumbnail upload failed: {exc}")
                    else:
                        print(f"[upload] Thumbnail retry {th_try}/3 after 10s ({exc})")
                        time.sleep(10)
        out_info = {"video_id": vid, "url": f"https://www.youtube.com/watch?v={vid}"}
        if args.out_json:
            Path(args.out_json).write_text(json.dumps(out_info, indent=2), encoding="utf-8")
        print(f"[upload] Completed: {json.dumps(out_info)}")
        return

    work = Path(args.work_dir)
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    res = upload_package(work, plan, mode=args.mode, hours_ahead=args.delay_hours)
    print(f"[upload] Completed: {json.dumps(res)}")


if __name__ == "__main__":
    main()
