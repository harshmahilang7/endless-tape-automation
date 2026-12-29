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

_DEITY_ALIAS_GROUPS: tuple[tuple[str, set[str]], ...] = (
    ("ram", {"ram", "rama", "raghav", "raghunandan", "siyaram", "ayodhya", "janaki", "dashrath"}),
    ("krishna", {"krishna", "kanha", "shyam", "govind", "gopal", "gopala", "murlidhar", "madhav", "keshav", "radha", "vrindavan"}),
    ("shiv", {"shiv", "shiva", "mahadev", "bholenath", "shankar", "shambhu", "neelkanth", "rudra", "kailash"}),
    ("hanuman", {"hanuman", "bajrangbali", "bajrang", "maruti", "pawanputra", "anjani", "sankatmochan", "mahaveer"}),
    ("devi", {"devi", "maa", "mata", "durga", "kali", "ambey", "ambe", "bhawani", "vaishno", "navratri"}),
    ("ganesh", {"ganesh", "ganesha", "ganpati", "vinayak", "vighnaharta"}),
    ("vishnu", {"vishnu", "narayan", "narayana", "hari", "venkateswara", "balaji"}),
    ("lakshmi", {"lakshmi", "laxmi", "mahalaxmi"}),
    ("saraswati", {"saraswati", "sharda"}),
)

_STOP_PLAYLIST_WORDS = {"the", "and", "for", "with", "official", "endless", "tape", "video", "song", "songs", "music", "audio"}


def _norm_tok(word: str) -> str:
    w = "".join(ch for ch in word.lower() if ch.isalnum())
    if len(w) > 4 and w.endswith("s"):
        w = w[:-1]
    return w


def _deity_group_of(text: str) -> str | None:
    toks = {_norm_tok(w) for w in text.replace("|", " ").replace("-", " ").split() if w.strip()}
    for canon, aliases in _DEITY_ALIAS_GROUPS:
        if toks & aliases:
            return canon
    return None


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


def check_youtube_manage_scope(yt=None) -> bool:
    """Return True only if YT_REFRESH_TOKEN includes full youtube manage scope (not upload-only)."""
    try:
        client = yt or _get_youtube_client()
        client.channels().list(part="id", mine=True).execute()
        return True
    except Exception as exc:
        msg = str(exc).lower()
        if "insufficientpermissions" in msg or "insufficient authentication scopes" in msg:
            return False
        # Transient network glitches shouldn't wrongly downgrade full tokens
        return True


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
    req_deity = _deity_group_of(low)
    tokens = [_norm_tok(w) for w in low.replace("|", " ").replace("-", " ").split()]
    tokens = [w for w in tokens if len(w) >= 3 and w not in _STOP_PLAYLIST_WORDS]
    if "podcast" in low:
        for item in items:
            t_low = item["snippet"]["title"].strip().lower()
            if "podcast" in t_low:
                return item["id"]
    elif tokens:
        for item in items:
            it_title = item["snippet"]["title"].strip()
            t_low = it_title.lower()
            it_deity = _deity_group_of(t_low)
            if req_deity and it_deity and it_deity != req_deity:
                continue
            it_toks = {_norm_tok(w) for w in t_low.replace("|", " ").replace("-", " ").split() if w.strip()}
            if req_deity and it_deity == req_deity:
                # Reuse existing playlist for same deity & matching format (short / 8h / general bhajan)
                if ("short" in low) == ("short" in t_low) and ("8 hour" in low or "8h" in low) == ("8 hour" in t_low or "8h" in t_low or "akhand" in t_low):
                    return item["id"]
            if sum(1 for tok in tokens if tok in it_toks) >= min(2, len(tokens)):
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


def _discover_matching_existing_playlists(
    existing: list[dict],
    *,
    deity: str = "",
    kind: str = "single",
    title: str = "",
    tags: list[str] | None = None,
) -> list[tuple[str, str]]:
    """Find user-created playlists on the channel that match this video's deity or format."""
    target_deity = _deity_group_of(f"{deity} {title}")
    tag_toks = {_norm_tok(t) for t in (tags or []) if t}
    matches: list[tuple[str, str]] = []
    for item in existing:
        pl_id = item.get("id", "")
        pl_title = (item.get("snippet") or {}).get("title", "").strip()
        if not pl_id or not pl_title:
            continue
        p_low = pl_title.lower()
        p_deity = _deity_group_of(p_low)
        # Never put Hanuman into an existing Shiva playlist, etc.
        if p_deity and target_deity and p_deity != target_deity:
            continue
        is_pl_short = any(k in p_low for k in ("short", "shorts", "reel", "reels"))
        is_pl_8h = any(k in p_low for k in ("8 hour", "8h", "8 ghante", "sleep", "meditation", "akhand", "non-stop", "nonstop", "deep relax"))
        if kind == "short":
            if is_pl_8h:
                continue
            if is_pl_short or (p_deity and p_deity == target_deity):
                matches.append((pl_id, pl_title))
        elif kind == "8h":
            if is_pl_short:
                continue
            if is_pl_8h or "podcast" in p_low or (p_deity and p_deity == target_deity):
                matches.append((pl_id, pl_title))
        else:
            if is_pl_short:
                continue
            if (p_deity and p_deity == target_deity) or "podcast" in p_low:
                matches.append((pl_id, pl_title))
            elif any(k in p_low for k in ("bhajan", "bhakti", "devotional", "morning", "aarti", "mantra")) and not is_pl_8h:
                matches.append((pl_id, pl_title))
            elif tag_toks and any(tok in {_norm_tok(w) for w in p_low.split()} for tok in tag_toks if len(tok) >= 5):
                matches.append((pl_id, pl_title))
    return matches


def _insert_into_playlist_dedup(yt, pl_id: str, video_id: str, label: str) -> bool:
    existing_items = yt.playlistItems().list(
        part="id", playlistId=pl_id, videoId=video_id, maxResults=1
    ).execute().get("items") or []
    if existing_items:
        print(f"[upload] Already in playlist '{label}' ({pl_id}) -> {video_id}", flush=True)
        return False
    yt.playlistItems().insert(
        part="snippet",
        body={"snippet": {"playlistId": pl_id, "resourceId": {"kind": "youtube#video", "videoId": video_id}}},
    ).execute()
    print(f"[upload] Attached {video_id} -> playlist '{label}' ({pl_id})", flush=True)
    return True


def _attach_playlists(
    yt,
    video_id: str,
    playlist_names: list[str],
    *,
    deity: str = "",
    kind: str = "single",
    title: str = "",
    tags: list[str] | None = None,
) -> list[str]:
    attached: list[str] = []
    clean_names = [p.strip() for p in playlist_names if p and p.strip()]
    try:
        cache = _list_my_playlists(yt)
    except Exception as exc:
        msg = str(exc)
        if "insufficientPermissions" in msg or "insufficient authentication scopes" in msg.lower():
            print(
                "[upload] Playlist attach skipped: OAuth YT_REFRESH_TOKEN lacks 'https://www.googleapis.com/auth/youtube' "
                "scope (re-generate token with full youtube scope).",
                flush=True,
            )
            return attached
        cache = []

    seen_ids: set[str] = set()
    # First match ALL relevant pre-existing user playlists on the channel
    for pl_id, pl_title in _discover_matching_existing_playlists(
        cache, deity=deity, kind=kind, title=title, tags=tags
    ):
        if pl_id in seen_ids:
            continue
        seen_ids.add(pl_id)
        try:
            _insert_into_playlist_dedup(yt, pl_id, video_id, pl_title)
            attached.append(pl_title)
        except Exception as exc:
            print(f"[upload] Existing playlist attach warning for '{pl_title}': {exc}", flush=True)

    # Also ensure the requested structured playlists exist & attach
    for name in clean_names:
        try:
            pl_id = _find_or_create_playlist(yt, name, existing=cache)
            if pl_id in seen_ids:
                continue
            seen_ids.add(pl_id)
            _insert_into_playlist_dedup(yt, pl_id, video_id, name)
            attached.append(name)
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
    parser.add_argument("--deity", default="", help="Deity context for matching existing channel playlists")
    parser.add_argument("--video-kind", choices=["single", "8h", "short"], default="single", help="Release format for smart playlist matching")
    parser.add_argument("--schedule-private", action="store_true", help="Keep video strictly private WITHOUT publishAt (for two-stage copyright-safe publishing)")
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
        if args.privacy == "private" and not args.schedule_private and args.delay_hours > 0:
            status["publishAt"] = _publish_at_iso(args.delay_hours)
        tags_cleaned = _trim_tags([t.strip() for t in args.tags.split(",") if t.strip()])
        body = {
            "snippet": {
                "title": (args.title or Path(args.video).stem)[:100],
                "description": clean_youtube_description(args.description)[:5000],
                "tags": tags_cleaned,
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
        attached_pls = _attach_playlists(
            yt,
            vid,
            pl_names,
            deity=args.deity,
            kind=args.video_kind,
            title=args.title or "",
            tags=tags_cleaned,
        )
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
