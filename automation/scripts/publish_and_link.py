"""Stage-2 Endless Tape Publisher, Copyright Guard, Playlist Syncer, Shorts Related Linker & Community Poster.

Runs on an independent schedule (and manual workflow_dispatch) separately from content generation:
  1. Checks private videos queued in automation/state/pending_releases.json.
  2. Verifies YouTube upload processing + soak delay + optional Studio copyright check before going public.
  3. Syncs existing & structured Endless Tape playlists cleanly across Single 2K, 8H Stream, and Short.
  4. Publishes Single 2K, schedules/publishes 8H Stream with future date/time, updates Short links + Studio Related Video, and schedules/publishes Short.
  5. Publishes Community Post with generated 2K screenshot / artwork once Single 2K is live (when Studio session is connected).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import sys
from pathlib import Path

from hd_image_gen import clean_youtube_description
from youtube_upload import _attach_playlists, _get_youtube_client, _trim_tags, check_youtube_manage_scope

REPO_ROOT = Path(__file__).resolve().parents[2]
QUEUE_FILE = REPO_ROOT / "automation" / "state" / "pending_releases.json"


def _utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _parse_iso(val: str | None) -> dt.datetime | None:
    s = (val or "").strip()
    if not s:
        return None
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        parsed = dt.datetime.fromisoformat(s)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt.timezone.utc)
    except Exception:
        return None


def _iso_z(ts: dt.datetime) -> str:
    return ts.astimezone(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _fetch_api_videos(yt, video_ids: list[str]) -> dict[str, dict]:
    clean_ids = [v for v in video_ids if v]
    if not clean_ids:
        return {}
    resp = yt.videos().list(
        part="snippet,status,processingDetails,contentDetails",
        id=",".join(clean_ids[:50]),
    ).execute()
    return {it["id"]: it for it in (resp.get("items") or [])}


def _update_video_status(
    yt,
    video_id: str,
    *,
    privacy: str,
    publish_at_utc: str | None = None,
    dry_run: bool = False,
) -> bool:
    status_body: dict = {
        "privacyStatus": privacy,
        "selfDeclaredMadeForKids": False,
    }
    if privacy == "private" and publish_at_utc:
        status_body["publishAt"] = publish_at_utc
    print(
        f"[publish] Updating {video_id} -> privacy={privacy}"
        + (f" publishAt={publish_at_utc}" if publish_at_utc and privacy == "private" else ""),
        flush=True,
    )
    if dry_run:
        return True
    try:
        yt.videos().update(part="status", body={"id": video_id, "status": status_body}).execute()
        return True
    except Exception as exc:
        msg = str(exc)
        if "insufficientPermissions" in msg or "insufficient authentication scopes" in msg.lower():
            print(
                f"[publish] ERROR updating {video_id}: OAuth YT_REFRESH_TOKEN lacks 'https://www.googleapis.com/auth/youtube' scope.",
                flush=True,
            )
            return False
        raise


def _update_video_description(
    yt,
    api_item: dict,
    *,
    new_description: str,
    extra_tags: list[str] | None = None,
    dry_run: bool = False,
) -> bool:
    vid = api_item["id"]
    snip = dict(api_item.get("snippet") or {})
    clean_desc = clean_youtube_description(new_description)[:5000]
    cur_tags = list(snip.get("tags") or [])
    if extra_tags:
        cur_tags = _trim_tags(cur_tags + extra_tags)
    if snip.get("description", "").strip() == clean_desc and not extra_tags:
        return True
    update_snip = {
        "title": snip.get("title", "")[:100],
        "description": clean_desc,
        "tags": _trim_tags(cur_tags),
        "categoryId": snip.get("categoryId", "10"),
    }
    print(f"[publish] Updating description/tags on {vid}...", flush=True)
    if dry_run:
        return True
    try:
        yt.videos().update(part="snippet", body={"id": vid, "snippet": update_snip}).execute()
        return True
    except Exception as exc:
        print(f"[publish] Warning updating description on {vid}: {exc}", flush=True)
        return False


def _studio_copyright_precheck(entry: dict, *, storage_state: Path, work_dir: Path, dry_run: bool) -> dict[str, bool]:
    """Read-only YouTube Studio Checks/Restrictions check on private videos before making anything public."""
    from youtube_studio_ab import check_studio_restrictions

    res = {"copyright_issue": False, "still_checking": False}
    if dry_run or not storage_state.exists():
        return res
    from playwright.sync_api import sync_playwright

    vids = [x for x in ((entry.get("single") or {}).get("video_id"), (entry.get("stream_8h") or {}).get("video_id"), (entry.get("reel") or {}).get("video_id")) if x]
    if not vids:
        return res
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(storage_state=str(storage_state), viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        try:
            for vid_c in vids:
                chk = check_studio_restrictions(page, video_id=vid_c, work_dir=work_dir)
                if chk.get("has_copyright_issue"):
                    res["copyright_issue"] = True
                    return res
                if chk.get("still_checking"):
                    res["still_checking"] = True
        finally:
            browser.close()
    return res


def _studio_run_release(entry: dict, *, storage_state: Path, work_dir: Path, dry_run: bool) -> dict[str, bool]:
    """After Single 2K is verified/public: run 3x A/B Test & Compare, Shorts Related Video linking & Community Post."""
    from youtube_studio_ab import (
        apply_short_related_video,
        apply_test_and_compare,
        publish_community_post,
    )

    out = {"related_linked": False, "ab_single": False, "ab_8h": False, "community_posted": False}
    if dry_run or not storage_state.exists():
        return out

    from playwright.sync_api import sync_playwright

    single = entry.get("single") or {}
    stream_8h = entry.get("stream_8h") or {}
    reel = entry.get("reel") or {}
    cp = entry.get("community_post") or {}
    single_id = single.get("video_id", "")
    stream_id = stream_8h.get("video_id", "")
    reel_id = reel.get("video_id", "")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(storage_state=str(storage_state), viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        try:
            if single_id and not single.get("ab_applied"):
                thumbs_1 = [REPO_ROOT / p_rel for p_rel in (single.get("ab_thumbnails") or [])]
                if len([t for t in thumbs_1 if t.exists()]) >= 2:
                    out["ab_single"] = apply_test_and_compare(
                        page,
                        video_id=single_id,
                        titles=single.get("ab_titles") or [],
                        thumbnails=thumbs_1,
                        work_dir=work_dir,
                        tag="single",
                        playlists=(entry.get("playlists") or {}).get("single"),
                    )

            if stream_id and not stream_8h.get("ab_applied"):
                thumbs_8 = [REPO_ROOT / p_rel for p_rel in (stream_8h.get("ab_thumbnails") or [])]
                if len([t for t in thumbs_8 if t.exists()]) >= 2:
                    out["ab_8h"] = apply_test_and_compare(
                        page,
                        video_id=stream_id,
                        titles=stream_8h.get("ab_titles") or [],
                        thumbnails=thumbs_8,
                        work_dir=work_dir,
                        tag="8h",
                        playlists=(entry.get("playlists") or {}).get("stream_8h"),
                    )

            if reel_id and single_id and not reel.get("related_linked"):
                out["related_linked"] = apply_short_related_video(
                    page,
                    short_id=reel_id,
                    target_video_id=single_id,
                    target_title=str(single.get("title") or entry.get("title") or ""),
                    work_dir=work_dir,
                    playlists=(entry.get("playlists") or {}).get("reel"),
                )

            if not cp.get("published") and single.get("published"):
                txt_path = REPO_ROOT / str(cp.get("text_rel") or "")
                img_path = REPO_ROOT / str(cp.get("image_rel") or "")
                if txt_path.exists():
                    post_txt = clean_youtube_description(txt_path.read_text(encoding="utf-8"))
                    out["community_posted"] = publish_community_post(
                        page,
                        post_text=post_txt,
                        image_path=img_path if img_path.exists() else None,
                        work_dir=work_dir,
                    )
        finally:
            browser.close()
    return out


def process_pending_releases(
    *,
    release_id_filter: str = "",
    min_soak_minutes: int = 90,
    force_publish_now: bool = False,
    dry_run: bool = False,
    storage_state: Path | None = None,
) -> dict:
    if not QUEUE_FILE.exists():
        print("[publish] No pending_releases.json queue found; nothing to process.", flush=True)
        return {"processed": 0, "updated": 0}

    queue = json.loads(QUEUE_FILE.read_text(encoding="utf-8"))
    if not isinstance(queue, list) or not queue:
        print("[publish] pending_releases.json is empty.", flush=True)
        return {"processed": 0, "updated": 0}

    yt = _get_youtube_client()
    if not dry_run and not check_youtube_manage_scope(yt):
        print(
            "[publish] Current YT_REFRESH_TOKEN has upload-only scope; waiting until full 'https://www.googleapis.com/auth/youtube' "
            "scope is granted before modifying playlists or flipping visibility. Skipping safely.",
            flush=True,
        )
        return {"processed": 0, "skipped_upload_only_scope": 1}

    now = _utc_now()
    stats = {"processed": 0, "published_single": 0, "scheduled_8h": 0, "published_short": 0, "copyright_blocked": 0}
    has_studio = bool(storage_state and storage_state.exists())

    for entry in queue:
        rid = str(entry.get("release_id") or "")
        if release_id_filter and rid != release_id_filter:
            continue
        cur_status = str(entry.get("status") or "")
        if cur_status in ("completed", "copyright_blocked"):
            continue
        # Prune old API-done releases if older than 14 days
        created_at = _parse_iso(entry.get("created_at_utc")) or now
        if cur_status == "published_api_awaiting_studio" and not has_studio and (now - created_at) > dt.timedelta(days=14):
            entry["status"] = "completed"
            continue

        stats["processed"] += 1
        single = entry.setdefault("single", {})
        stream_8h = entry.setdefault("stream_8h", {})
        reel = entry.setdefault("reel", {})
        cp = entry.setdefault("community_post", {})

        vids = [x for x in (single.get("video_id"), stream_8h.get("video_id"), reel.get("video_id")) if x]
        if not vids:
            entry["status"] = "completed"
            continue

        try:
            api_map = _fetch_api_videos(yt, vids)
        except Exception as exc:
            print(f"[publish] Warning fetching API status for '{rid}': {exc}", flush=True)
            continue

        # 1) API Upload & Rejection Verification
        still_processing = False
        api_rejected = False
        for v_id in vids:
            item = api_map.get(v_id)
            if not item:
                print(f"[publish] Note: video {v_id} not visible via API (lacks youtube scope or removed).", flush=True)
                still_processing = True
                break
            st = item.get("status") or {}
            up_st = st.get("uploadStatus", "")
            if up_st in ("rejected", "failed"):
                print(f"[publish] COPYRIGHT / POLICY REJECTION on {v_id} ({st.get('rejectionReason') or st.get('failureReason')}). Blocking publish!", flush=True)
                api_rejected = True
                break
            if up_st != "processed":
                print(f"[publish] {v_id} uploadStatus='{up_st}' (still processing); deferring '{rid}'.", flush=True)
                still_processing = True

        if api_rejected:
            entry["status"] = "copyright_blocked"
            stats["copyright_blocked"] += 1
            continue
        if still_processing:
            continue

        # 2) Copyright Soak Gate
        soak_deadline = _parse_iso(entry.get("soak_until_utc")) or (created_at + dt.timedelta(minutes=min_soak_minutes))
        min_deadline = created_at + dt.timedelta(minutes=min_soak_minutes)
        effective_soak = max(soak_deadline, min_deadline)
        if not force_publish_now and now < effective_soak:
            rem_min = int((effective_soak - now).total_seconds() // 60)
            print(f"[publish] Release '{rid}' soaking privately for copyright check (~{rem_min}m remaining).", flush=True)
            continue

        # 3) Playlist Sync across Single, 8H, and Short (attaches to existing channel + Endless Tape playlists)
        deity = str(entry.get("deity") or "")
        tags = list(entry.get("tags") or [])
        pls_cfg = entry.get("playlists") or {}
        if not dry_run:
            if single.get("video_id") and not single.get("playlists"):
                single["playlists"] = _attach_playlists(
                    yt, single["video_id"], pls_cfg.get("single") or [],
                    deity=deity, kind="single", title=str(single.get("title") or ""), tags=tags,
                )
            if stream_8h.get("video_id") and not stream_8h.get("playlists"):
                stream_8h["playlists"] = _attach_playlists(
                    yt, stream_8h["video_id"], pls_cfg.get("stream_8h") or [],
                    deity=deity, kind="8h", title=str(stream_8h.get("title") or ""), tags=tags,
                )
            if reel.get("video_id") and not reel.get("playlists"):
                reel["playlists"] = _attach_playlists(
                    yt, reel["video_id"], pls_cfg.get("reel") or [],
                    deity=deity, kind="short", title=str(reel.get("title") or ""), tags=tags + ["Shorts"],
                )

        # 4) Optional Studio Copyright Pre-Check BEFORE going public
        kit_dir = REPO_ROOT / "automation" / "state" / "kits" / rid
        kit_dir.mkdir(parents=True, exist_ok=True)
        if has_studio and storage_state is not None:
            pre = _studio_copyright_precheck(entry, storage_state=storage_state, work_dir=kit_dir, dry_run=dry_run)
            if pre.get("copyright_issue"):
                entry["status"] = "copyright_blocked"
                stats["copyright_blocked"] += 1
                print(f"[publish] Studio Copyright Claim detected on '{rid}' -> blocked from going public!", flush=True)
                continue
            if pre.get("still_checking") and not force_publish_now:
                print(f"[publish] Studio Checks still running on '{rid}'; waiting until next cycle.", flush=True)
                continue

        # 5) Publish Single 2K (Private -> Public)
        s_vid = single.get("video_id", "")
        if s_vid and not single.get("published"):
            ok_s = _update_video_status(yt, s_vid, privacy="public", dry_run=dry_run)
            if ok_s:
                single["published"] = True
                single["published_at_utc"] = _iso_z(now)
                single["url"] = f"https://www.youtube.com/watch?v={s_vid}"
                stats["published_single"] += 1

        # 6) Schedule or Publish 8-Hour Long Video (Date/Time via publishAt or Public)
        l_vid = stream_8h.get("video_id", "")
        if l_vid and not stream_8h.get("published"):
            target_8h = _parse_iso(stream_8h.get("target_publish_at_utc")) or (now + dt.timedelta(hours=36))
            if force_publish_now or now >= target_8h:
                if _update_video_status(yt, l_vid, privacy="public", dry_run=dry_run):
                    stream_8h["published"] = True
                    stream_8h["published_at_utc"] = _iso_z(now)
                    stats["scheduled_8h"] += 1
            elif not stream_8h.get("scheduled"):
                pub_iso = _iso_z(max(target_8h, now + dt.timedelta(minutes=30)))
                if _update_video_status(yt, l_vid, privacy="private", publish_at_utc=pub_iso, dry_run=dry_run):
                    stream_8h["scheduled"] = True
                    stream_8h["scheduled_publish_at_utc"] = pub_iso
                    stats["scheduled_8h"] += 1

        # 7) Refresh Community Post copy with verified Single/8H/Short links BEFORE Studio runs
        r_vid = reel.get("video_id", "")
        if single.get("published") and not cp.get("published"):
            txt_path = REPO_ROOT / str(cp.get("text_rel") or "")
            if txt_path.exists():
                updated_cp_text = clean_youtube_description(
                    f"NEW 2K BHAKTI RELEASE: {entry.get('title', '')} ({deity})\n\n"
                    f"Experience serene Indian acoustic devotion in crystal 2K.\n\n"
                    f"Watch Full 2K Song: {single.get('url', '')}\n"
                    + (f"8-Hour Sleep & Meditation Stream: {stream_8h.get('url', '')}\n" if l_vid else "")
                    + (f"Highlight Short: {reel.get('url', '')}\n\n" if r_vid else "\n")
                    + f"Kaunsi line aapko sabse zyada sukoon de gayi? Comments mein batayein.\n"
                    + f"#{deity.replace(' ', '')} #EndlessTape #Bhakti #IndianDevotional #2KBhajan"
                )
                if not dry_run:
                    txt_path.write_text(updated_cp_text, encoding="utf-8")

        # 8) Studio Actions AFTER Single 2K is Public: 3x A/B + Shorts Related Video + Community Post with Screenshot
        if has_studio and storage_state is not None and single.get("published"):
            studio_res = _studio_run_release(entry, storage_state=storage_state, work_dir=kit_dir, dry_run=dry_run)
            if studio_res.get("ab_single"):
                single["ab_applied"] = True
            if studio_res.get("ab_8h"):
                stream_8h["ab_applied"] = True
            if studio_res.get("related_linked"):
                reel["related_linked"] = True
            if studio_res.get("community_posted"):
                cp["published"] = True
                cp["published_at_utc"] = _iso_z(now)

        # 9) Update Short Description Link + Publish/Schedule Short
        if r_vid and single.get("published") and not reel.get("published"):
            s_url = single.get("url") or f"https://www.youtube.com/watch?v={s_vid}"
            l_url = stream_8h.get("url") or (f"https://www.youtube.com/watch?v={l_vid}" if l_vid else "")
            if r_vid in api_map:
                new_r_desc = (
                    f"Watch Full 2K Song: {s_url}\n"
                    + (f"8-Hour Bhakti Stream: {l_url}\n\n" if l_url else "\n")
                    + "Tap the Related Video link above to play the full 2K song.\n\n"
                    + f"#Shorts #{deity.replace(' ', '')} #EndlessTape #Bhakti #2KBhajan"
                )
                _update_video_description(yt, api_map[r_vid], new_description=new_r_desc, dry_run=dry_run)

            target_reel = _parse_iso(reel.get("target_publish_at_utc")) or (now + dt.timedelta(hours=3))
            if force_publish_now or now >= target_reel:
                if _update_video_status(yt, r_vid, privacy="public", dry_run=dry_run):
                    reel["published"] = True
                    reel["published_at_utc"] = _iso_z(now)
                    stats["published_short"] += 1
            elif not reel.get("scheduled"):
                pub_iso_r = _iso_z(max(target_reel, now + dt.timedelta(minutes=30)))
                if _update_video_status(yt, r_vid, privacy="private", publish_at_utc=pub_iso_r, dry_run=dry_run):
                    reel["scheduled"] = True
                    reel["scheduled_publish_at_utc"] = pub_iso_r

        # Check completion (without requiring Studio session when user keeps Community Post disabled)
        single_ok = (not s_vid) or bool(single.get("published"))
        long_ok = (not l_vid) or bool(stream_8h.get("published") or stream_8h.get("scheduled"))
        reel_ok = (not r_vid) or bool(reel.get("published") or reel.get("scheduled"))
        if single_ok and long_ok and reel_ok:
            if not has_studio:
                entry["status"] = "completed"
            elif cp.get("published") and (not r_vid or reel.get("related_linked")):
                entry["status"] = "completed"
            else:
                entry["status"] = "partial_studio_pending"
            if entry["status"] == "completed" and kit_dir.exists() and not dry_run:
                shutil.rmtree(kit_dir, ignore_errors=True)

    if not dry_run:
        QUEUE_FILE.parent.mkdir(parents=True, exist_ok=True)
        QUEUE_FILE.write_text(json.dumps(queue, ensure_ascii=False, indent=2), encoding="utf-8")
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Copyright-safe Endless Tape Publisher, Playlist Syncer, Shorts Linker & Community Poster.")
    parser.add_argument("--release-id", default="", help="Optional specific release_id to process")
    parser.add_argument("--min-soak-minutes", type=int, default=90, help="Minimum private soak minutes before going public (default 90m)")
    parser.add_argument("--force-publish-now", action="store_true", help="Bypass soak timer & schedule dates and publish immediately")
    parser.add_argument("--dry-run", action="store_true", help="Check and log actions without mutating YouTube or queue state")
    parser.add_argument("--storage-state", default=os.environ.get("YT_STUDIO_STATE_PATH", "/tmp/yt_studio_state.json"))
    args = parser.parse_args()

    res = process_pending_releases(
        release_id_filter=args.release_id,
        min_soak_minutes=args.min_soak_minutes,
        force_publish_now=args.force_publish_now,
        dry_run=args.dry_run,
        storage_state=Path(args.storage_state),
    )
    print(f"[publish] Summary: {json.dumps(res)}", flush=True)


if __name__ == "__main__":
    main()
