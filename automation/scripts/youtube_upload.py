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

from hd_image_gen import clean_youtube_description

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


def _list_my_playlists(yt) -> list[dict]:
    items: list[dict] = []
    page_token: str | None = None
    while True:
        resp = yt.playlists().list(
            part="snippet",
            mine=True,
            maxResults=50,
            pageToken=page_token,
        ).execute()
        items.extend(resp.get("items") or [])
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    return items


def _find_or_create_playlist(yt, title: str, existing: list[dict] | None = None) -> str:
    clean = title.strip()
    low = clean.lower()
    items = existing if existing is not None else _list_my_playlists(yt)
    for item in items:
        if item["snippet"]["title"].strip().lower() == low:
            return item["id"]
    # Partial keyword reuse so e.g. an existing "Podcast" or deity playlist is reused instead of duplicated
    tokens = [w for w in low.replace("|", " ").split() if len(w) >= 4 and w not in {"endless", "tape", "official"}]
    if "podcast" in low:
        for item in items:
            t_low = item["snippet"]["title"].strip().lower()
            if "podcast" in t_low:
                return item["id"]
    elif tokens:
        for item in items:
            t_low = item["snippet"]["title"].strip().lower()
            if sum(1 for tok in tokens if tok in t_low) >= min(2, len(tokens)):
                return item["id"]
    created = yt.playlists().insert(
        part="snippet,status",
        body={
            "snippet": {"title": clean[:150], "description": f"{clean} — Endless Tape Devotional"},
            "status": {"privacyStatus": "public"},
        },
    ).execute()
    items.append(created)
    return created["id"]


def _attach_playlists(yt, video_id: str, playlist_names: list[str]) -> list[str]:
    attached: list[str] = []
    clean_names = [p.strip() for p in playlist_names if p and p.strip()]
    if not clean_names:
        return attached
    try:
        cache = _list_my_playlists(yt)
    except Exception:
        cache = []
    seen_ids: set[str] = set()
    for name in clean_names:
        try:
            pl_id = _find_or_create_playlist(yt, name, existing=cache)
            if pl_id in seen_ids:
                continue
            seen_ids.add(pl_id)
            yt.playlistItems().insert(
                part="snippet",
                body={"snippet": {"playlistId": pl_id, "resourceId": {"kind": "youtube#video", "videoId": video_id}}},
            ).execute()
            attached.append(name)
            print(f"[upload] Attached {video_id} -> playlist '{name}' ({pl_id})", flush=True)
        except Exception as exc:
            msg = str(exc)
            if "insufficientPermissions" in msg or "insufficient authentication scopes" in msg.lower():
                print(
                    f"[upload] Playlist attach skipped for '{name}': OAuth YT_REFRESH_TOKEN lacks "
                    "'https://www.googleapis.com/auth/youtube' scope (re-generate token with full youtube scope).",
                    flush=True,
                )
            else:
                print(f"[upload] Playlist attach warning for '{name}': {exc}", flush=True)
    return attached


def _trim_tags(raw_tags: list[str], max_chars: int = 450, max_count: int = 28) -> list[str]:
    """Keep unique SEO tags within YouTube's strict total-character budget."""
    clean: list[str] = []
    seen: set[str] = set()
    used = 0
    for tag in raw_tags:
        t = str(tag or "").strip().strip(",")
        if not t or t.lower() in seen:
            continue
        extra = len(t) + (2 if clean else 0) + (2 if " " in t else 0)
        if used + extra > max_chars or len(clean) >= max_count:
            break
        seen.add(t.lower())
        clean.append(t)
        used += extra
    return clean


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
            msg = str(exc)
            if "containsSyntheticMedia" in msg and (body.get("status") or {}).get("containsSyntheticMedia") is not None:
                print("[upload] Note: API rejected containsSyntheticMedia field; retrying upload without field (Studio pass handles it).")
                body = {**body, "status": {k: v for k, v in (body.get("status") or {}).items() if k != "containsSyntheticMedia"}}
                media = MediaFileUpload(str(video_path), chunksize=10 * 1024 * 1024, resumable=True)
                req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
                chunk_retries = 0
                continue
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
        desc = clean_youtube_description(f"{plan.get('description', '')}\n\nChapters:\n{chapters_block}")
        body = {
            "snippet": {
                "title": plan["title"][:100],
                "description": desc[:5000],
                "tags": _trim_tags(plan.get("tags", [])),
                "categoryId": "24",
            },
            "status": {
                "privacyStatus": "private",
                "publishAt": publish_at,
                "selfDeclaredMadeForKids": False,
                "containsSyntheticMedia": True,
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
                "description": clean_youtube_description(short.get("description", ""))[:5000],
                "tags": _trim_tags(short.get("tags", []), max_count=18),
                "categoryId": "24",
            },
            "status": {
                "privacyStatus": "private",
                "publishAt": publish_at,
                "selfDeclaredMadeForKids": False,
                "containsSyntheticMedia": True,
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
    parser.add_argument("--playlist", default="", help="Primary playlist name (or comma-separated list incl. Podcast)")
    parser.add_argument("--playlists", default="", help="Comma-separated YouTube playlist / Podcast playlist names")
    parser.add_argument("--out-json", default="", help="Optional JSON path to save uploaded video_id and url")
    parser.add_argument("--privacy", choices=["private", "unlisted", "public"], default="private")
    args = parser.parse_args()

    if args.video:
        yt = _get_youtube_client()
        status: dict = {
            "privacyStatus": args.privacy,
            "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": True,
        }
        if args.privacy == "private":
            status["publishAt"] = _publish_at_iso(args.delay_hours)
        body = {
            "snippet": {
                "title": (args.title or Path(args.video).stem)[:100],
                "description": clean_youtube_description(args.description)[:5000],
                "tags": _trim_tags([t.strip() for t in args.tags.split(",") if t.strip()]),
                "categoryId": "10",
            },
            "status": status,
        }
        vid = _resumable_upload(yt, Path(args.video), body)
        thumb_ok = False
        if args.thumbnail and Path(args.thumbnail).exists():
            for th_try in range(1, 4):
                try:
                    yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(args.thumbnail))).execute()
                    thumb_ok = True
                    print(f"[upload] Thumbnail set OK on {vid} -> {Path(args.thumbnail).name}", flush=True)
                    break
                except Exception as exc:
                    if th_try >= 3:
                        print(f"[upload] Warning: thumbnail upload failed: {exc}", flush=True)
                    else:
                        print(f"[upload] Thumbnail retry {th_try}/3 after 10s ({exc})", flush=True)
                        time.sleep(10)
        pl_raw = ",".join(x for x in (args.playlist, args.playlists) if x)
        pl_names = [p.strip() for p in pl_raw.split(",") if p.strip()]
        attached_pls = _attach_playlists(yt, vid, pl_names)
        out_info = {
            "video_id": vid,
            "url": f"https://www.youtube.com/watch?v={vid}",
            "thumbnail_set": thumb_ok,
            "playlists": attached_pls,
        }
        if args.out_json:
            Path(args.out_json).write_text(json.dumps(out_info, indent=2), encoding="utf-8")
        print(f"[upload] Completed: {json.dumps(out_info)}", flush=True)
        return

    work = Path(args.work_dir)
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    res = upload_package(work, plan, mode=args.mode, hours_ahead=args.delay_hours)
    print(f"[upload] Completed: {json.dumps(res)}")


if __name__ == "__main__":
    main()
