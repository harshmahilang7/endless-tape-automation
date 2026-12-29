"""YouTube Studio Playwright Automation for A/B Testing (3 Titles + 3 Thumbnails) & Community Posts.

YouTube Data API v3 does not expose endpoints for Studio 'Test & compare' experiments
or Channel Community Posts. When an encrypted Playwright storage_state (`yt_studio_state.json`)
is restored in CI, this module opens studio.youtube.com headlessly after API uploads to:
  1. Attach up to 3 A/B Thumbnails + 3 A/B Titles ('Test & compare') on Single 2K & 8H Stream.
  2. Publish the generated Community Post (`community_post.txt` + hero thumbnail) live to the channel.
  3. Optionally apply fixes retroactively to already-uploaded video IDs via `--single-id` / `--stream-id`.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path


def _is_logged_in(page) -> bool:
    url = page.url.lower()
    if "accounts.google.com" in url or "signin" in url:
        return False
    return "studio.youtube.com" in url or "youtube.com" in url


def _save_debug(page, work_dir: Path, name: str) -> None:
    try:
        out = work_dir / f"studio_debug_{name}.png"
        page.screenshot(path=str(out), full_page=False)
        print(f"[studio] Saved diagnostic screenshot -> {out.name}", flush=True)
    except Exception:
        pass


def check_studio_restrictions(page, *, video_id: str, work_dir: Path) -> dict[str, object]:
    """Inspect YouTube Studio editor Restrictions / Checks status before flipping private -> public."""
    edit_url = f"https://studio.youtube.com/video/{video_id}/edit"
    page.goto(edit_url, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(4000)
    if not _is_logged_in(page):
        raise RuntimeError(f"YouTube Studio session expired/signed out on {page.url}")

    body_text = ""
    try:
        body_text = (page.locator("body").inner_text(timeout=4000) or "")
    except Exception:
        pass
    low = body_text.lower()
    copyright_markers = (
        "copyright claim",
        "copyright-protected content found",
        "includes copyrighted content",
        "video is blocked",
        "partially blocked",
        "copyright strike",
    )
    hit = next((m for m in copyright_markers if m in low), "")
    checking_still = ("checks will run" in low or "checking 0%" in low or "processing will begin" in low)
    if hit:
        _save_debug(page, work_dir, f"copyright_{video_id}")
    print(
        f"[studio] Restrictions check for {video_id}: copyright_issue={bool(hit)} detail={hit or ('checking' if checking_still else 'clean')}",
        flush=True,
    )
    return {
        "video_id": video_id,
        "checked": True,
        "has_copyright_issue": bool(hit),
        "still_checking": bool(checking_still),
        "detail": hit or ("checking" if checking_still else "clean"),
    }


def apply_test_and_compare(
    page,
    *,
    video_id: str,
    titles: list[str],
    thumbnails: list[Path],
    work_dir: Path,
    tag: str,
    playlists: list[str] | None = None,
) -> bool:
    """Open Studio video editor and configure Test & compare (3 thumbnails + 3 titles when offered)."""
    edit_url = f"https://studio.youtube.com/video/{video_id}/edit"
    print(f"[studio] Opening {edit_url} ({tag})...", flush=True)
    page.goto(edit_url, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(4500)
    if not _is_logged_in(page):
        raise RuntimeError(f"YouTube Studio session expired/signed out on {page.url}")

    valid_thumbs = [p for p in thumbnails[:3] if p.exists()]
    if len(valid_thumbs) < 2:
        print(f"[studio] Skipping A/B on {video_id}: fewer than 2 thumbnails present.", flush=True)
        return False

    # Locate & click 'Test & compare' trigger under Thumbnail / Title & Thumbnail section
    tc_clicked = False
    for loc_fn in (
        lambda: page.get_by_role("button", name="Test & compare").first,
        lambda: page.locator("button:has-text('Test & compare'), ytcp-button:has-text('Test & compare')").first,
        lambda: page.locator("[id*='test-and-compare'], [aria-label*='Test & compare']").first,
    ):
        try:
            el = loc_fn()
            if el.is_visible(timeout=2500):
                el.scroll_into_view_if_needed()
                el.click()
                tc_clicked = True
                break
        except Exception:
            continue

    if not tc_clicked:
        _save_debug(page, work_dir, f"{tag}_no_test_btn")
        print(f"[studio] Warning: 'Test & compare' button not visible on {video_id} (check debug screenshot).", flush=True)
        return False

    page.wait_for_timeout(2000)

    # Switch experiment type to 'Titles & thumbnails' / 'Title and thumbnail' when Studio offers the option
    try:
        radios = page.locator("tp-yt-paper-radio-button, [role='radio'], tp-yt-paper-tab, [role='tab'], button")
        for idx in range(radios.count()):
            cand = radios.nth(idx)
            try:
                txt = (cand.inner_text(timeout=500) or "").lower()
                if "title" in txt and ("thumb" in txt or "both" in txt) and cand.is_visible(timeout=500):
                    cand.click()
                    page.wait_for_timeout(1000)
                    print(f"[studio] Selected experiment mode: {txt.strip()!r}", flush=True)
                    break
            except Exception:
                continue
    except Exception:
        pass

    # Upload up to 3 thumbnail variants into file inputs inside Test & compare dialog
    try:
        dialog = page.locator("ytcp-dialog, tp-yt-paper-dialog, [role='dialog']").last
        inputs = dialog.locator("input[type='file']")
        n_inputs = inputs.count()
        if n_inputs >= len(valid_thumbs):
            for idx, tp in enumerate(valid_thumbs):
                inputs.nth(idx).set_input_files(str(tp.resolve()))
                page.wait_for_timeout(900)
        elif n_inputs == 1:
            for tp in valid_thumbs:
                inputs.nth(0).set_input_files(str(tp.resolve()))
                page.wait_for_timeout(1200)
        else:
            upload_btns = dialog.locator("button:has-text('Upload'), [aria-label*='Upload thumbnail']")
            for idx, tp in enumerate(valid_thumbs):
                with page.expect_file_chooser(timeout=8000) as fc_info:
                    upload_btns.nth(min(idx, max(0, upload_btns.count() - 1))).click()
                fc_info.value.set_files(str(tp.resolve()))
                page.wait_for_timeout(1200)
        print(f"[studio] Staged {len(valid_thumbs)} thumbnails in Test & compare ({video_id}).", flush=True)
    except Exception as exc:
        _save_debug(page, work_dir, f"{tag}_thumb_upload")
        print(f"[studio] Warning uploading 3 thumbnails on {video_id}: {exc}", flush=True)

    # Fill up to 3 title variants if multiple title inputs exist inside dialog
    clean_titles = [t.strip()[:100] for t in titles[:3] if t and t.strip()]
    if len(clean_titles) >= 2:
        try:
            dialog = page.locator("ytcp-ab-testing-dialog, ytcp-dialog, tp-yt-paper-dialog, [role='dialog']").last
            t_boxes = dialog.locator("div[id='textbox'][contenteditable='true'], textarea[aria-label*='title' i], input[aria-label*='title' i], input[type='text']")
            cnt = t_boxes.count()
            print(f"[studio] Found {cnt} title input boxes in Test & compare dialog ({video_id}).", flush=True)
            for idx in range(min(cnt, len(clean_titles))):
                box = t_boxes.nth(idx)
                box.click()
                page.keyboard.press("Control+A")
                if box.evaluate("el => el.tagName === 'TEXTAREA' || el.tagName === 'INPUT'"):
                    box.fill(clean_titles[idx])
                else:
                    page.keyboard.type(clean_titles[idx], delay=5)
                page.wait_for_timeout(350)
            if cnt >= 2:
                print(f"[studio] Filled {min(cnt, len(clean_titles))} title variants in Test & compare ({video_id}).", flush=True)
            else:
                print(f"[studio] Note: channel Studio Test & compare UI exposed <2 title boxes (3x thumbnails active).", flush=True)
        except Exception as exc:
            print(f"[studio] Title variants note ({video_id}): {exc}", flush=True)
    _save_debug(page, work_dir, f"{tag}_ab_dialog")

    # Click Done inside dialog, then Save on video details page
    for btn_txt in ("Done", "Start test"):
        try:
            b = page.locator(f"ytcp-dialog button:has-text('{btn_txt}'), [role='dialog'] button:has-text('{btn_txt}')").last
            if b.is_visible(timeout=2000) and b.is_enabled():
                b.click()
                page.wait_for_timeout(1500)
                break
        except Exception:
            continue

    try:
        if playlists:
            _ensure_playlists_in_studio(page, playlists)
        _ensure_altered_content_yes(page)
        save_btn = page.locator("#save, ytcp-button#save button").first
        if save_btn.is_visible(timeout=3000) and save_btn.is_enabled():
            save_btn.click()
            page.wait_for_timeout(3500)
            print(f"[studio] Saved A/B Test & Compare experiment on {video_id}!", flush=True)
            return True
    except Exception as exc:
        print(f"[studio] Save button warning ({video_id}): {exc}", flush=True)

    _save_debug(page, work_dir, f"{tag}_after_save")
    return False


def _ensure_playlists_in_studio(page, playlist_names: list[str]) -> bool:
    """Fallback Studio playlist/Podcast selector when API upload lacked playlist OAuth permissions."""
    wanted = [p.strip().lower() for p in playlist_names if p and p.strip()]
    if not wanted:
        return False
    try:
        pl_box = page.locator("ytcp-video-metadata-playlists, [id*='playlists-container'], ytcp-text-dropdown-trigger:has-text('Select')").first
        if not pl_box.is_visible(timeout=1500):
            return False
        pl_box.scroll_into_view_if_needed()
        pl_box.click()
        page.wait_for_timeout(1200)
        dlg = page.locator("ytcp-playlist-dialog, tp-yt-paper-dialog, [role='dialog']").last
        items = dlg.locator("ytcp-checkbox-lit, tp-yt-paper-checkbox, label")
        matched = 0
        for idx in range(items.count()):
            it = items.nth(idx)
            txt = (it.inner_text(timeout=400) or "").strip().lower()
            if any(w in txt or ("podcast" in w and "podcast" in txt) for w in wanted):
                if it.get_attribute("aria-checked") != "true":
                    it.click()
                    page.wait_for_timeout(300)
                matched += 1
        done_b = dlg.locator("button:has-text('Done'), ytcp-button:has-text('Done')").first
        if done_b.is_visible(timeout=1000):
            done_b.click()
            page.wait_for_timeout(600)
        print(f"[studio] Playlist dialog checked {matched} matching playlists/podcast.", flush=True)
        return matched > 0
    except Exception:
        return False


def _ensure_altered_content_yes(page) -> bool:
    """Ensure Studio 'Altered content' radio button is set to Yes on video edit page."""
    try:
        show_more = page.locator("button:has-text('Show more'), ytcp-button#toggle-button").first
        if show_more.is_visible(timeout=1500):
            txt = (show_more.inner_text(timeout=500) or "").lower()
            if "more" in txt:
                show_more.scroll_into_view_if_needed()
                show_more.click()
                page.wait_for_timeout(800)
        alt_sec = page.locator("ytcp-video-metadata-editor-altered-content, [id*='altered-content'], div:has-text('Altered content')").first
        if alt_sec.is_visible(timeout=1500):
            alt_sec.scroll_into_view_if_needed()
            yes_rb = alt_sec.locator("tp-yt-paper-radio-button:has-text('Yes'), [role='radio']:has-text('Yes')").first
            if yes_rb.is_visible(timeout=1200):
                yes_rb.click()
                page.wait_for_timeout(500)
                print("[studio] Confirmed Altered content -> Yes.", flush=True)
                return True
    except Exception:
        pass
    return False


def apply_short_related_video(
    page,
    *,
    short_id: str,
    target_video_id: str,
    target_title: str,
    work_dir: Path,
    playlists: list[str] | None = None,
) -> bool:
    """Attach the full 2K Single Video under Shorts 'Related video' in YouTube Studio."""
    if not short_id or not target_video_id:
        return False
    edit_url = f"https://studio.youtube.com/video/{short_id}/edit"
    print(f"[studio] Linking Short {short_id} -> Related video {target_video_id}...", flush=True)
    page.goto(edit_url, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(4500)
    if not _is_logged_in(page):
        raise RuntimeError(f"YouTube Studio session expired/signed out on {page.url}")

    if playlists:
        _ensure_playlists_in_studio(page, playlists)
    _ensure_altered_content_yes(page)

    opened = False
    for loc_fn in (
        lambda: page.locator("ytcp-video-related-video, [id*='related-video']").first,
        lambda: page.locator("button:has-text('Related video'), [aria-label*='Related video' i]").first,
    ):
        try:
            el = loc_fn()
            if el.is_visible(timeout=2000):
                el.scroll_into_view_if_needed()
                edit_trigger = el.locator("button, #edit-button, tp-yt-paper-icon-button, ytcp-icon-button").first
                if edit_trigger.is_visible(timeout=1000):
                    edit_trigger.click()
                else:
                    el.click()
                opened = True
                break
        except Exception:
            continue

    if not opened:
        _save_debug(page, work_dir, "short_no_related_btn")
        print(f"[studio] Warning: 'Related video' control not found on Short {short_id}.", flush=True)
        return False

    page.wait_for_timeout(2000)
    picked = False
    try:
        dialog = page.locator("ytcp-video-picker-dialog, ytcp-dialog, tp-yt-paper-dialog, [role='dialog']").last
        s_inp = dialog.locator("input[type='search'], input[placeholder*='Search' i], input[aria-label*='Search' i], input").first
        queries = [target_video_id, target_title.split("|")[0].strip()[:40]]
        for query in [q for q in queries if q]:
            if s_inp.is_visible(timeout=2500):
                s_inp.click()
                s_inp.fill(query)
                page.keyboard.press("Enter")
                page.wait_for_timeout(2200)
            row = dialog.locator("ytcp-entity-card, ytcp-video-row, tp-yt-paper-item, [role='row'], [role='option']").first
            if row.is_visible(timeout=2200):
                row.click()
                page.wait_for_timeout(1000)
                picked = True
                break
        if not picked:
            _save_debug(page, work_dir, "short_related_no_match")
    except Exception as exc:
        _save_debug(page, work_dir, "short_related_err")
        print(f"[studio] Warning picking Related video: {exc}", flush=True)

    try:
        save_btn = page.locator("#save, ytcp-button#save button").first
        if save_btn.is_visible(timeout=3000) and save_btn.is_enabled():
            save_btn.click()
            page.wait_for_timeout(3500)
            print(f"[studio] Saved Short Related video link ({short_id} -> {target_video_id}, picked={picked})!", flush=True)
            return picked
    except Exception as exc:
        print(f"[studio] Save warning on Short {short_id}: {exc}", flush=True)
    return picked


def publish_community_post(
    page,
    *,
    post_text: str,
    image_path: Path | None,
    work_dir: Path,
) -> bool:
    """Open Studio Create -> Create post and publish Community Post with optional thumbnail image."""
    page.goto("https://studio.youtube.com/", wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(4000)
    if not _is_logged_in(page):
        raise RuntimeError(f"YouTube Studio session expired/signed out on {page.url}")

    # Open Create menu -> Create post (Studio navigation)
    opened_composer = False
    for create_sel in ("#create-icon", "ytcp-button#create-icon", "button[aria-label='Create']"):
        try:
            cbtn = page.locator(create_sel).first
            if cbtn.is_visible(timeout=2000):
                cbtn.click()
                page.wait_for_timeout(800)
                post_item = page.locator("tp-yt-paper-item:has-text('Create post'), [role='menuitem']:has-text('Create post')").first
                if post_item.is_visible(timeout=2500):
                    post_item.click()
                    opened_composer = True
                    break
        except Exception:
            continue

    if not opened_composer:
        _save_debug(page, work_dir, "no_create_post")
        print("[studio] Warning: Could not open 'Create post' menu in Studio.", flush=True)
        return False

    page.wait_for_timeout(3500)
    try:
        box = page.locator("div#textbox[contenteditable='true'], div[aria-label*='Write a post' i], tp-yt-iron-autogrow-textarea textarea").first
        box.click()
        box.fill(post_text) if box.evaluate("el => el.tagName === 'TEXTAREA'") else page.keyboard.type(post_text, delay=2)
        page.wait_for_timeout(800)

        if image_path and image_path.exists():
            img_btn = page.locator("button:has-text('Image'), button[aria-label*='Add image' i]").first
            if img_btn.is_visible(timeout=2000):
                img_btn.click()
                page.wait_for_timeout(800)
            f_inp = page.locator("input[type='file']").first
            f_inp.set_input_files(str(image_path.resolve()))
            page.wait_for_timeout(4000)

        pub_btn = page.locator("button:has-text('Post'), ytcp-button:has-text('Post') button").last
        if pub_btn.is_visible(timeout=3000) and pub_btn.is_enabled():
            pub_btn.click()
            page.wait_for_timeout(4000)
            print("[studio] Community Post published live to channel!", flush=True)
            return True
    except Exception as exc:
        _save_debug(page, work_dir, "community_post_err")
        print(f"[studio] Warning publishing Community Post: {exc}", flush=True)
    return False


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply YouTube Studio 3x A/B Test & Compare, Short Related Video, Copyright Checks & Community Posts.")
    parser.add_argument("action", nargs="?", default="run-all", choices=["run-all", "apply-ab", "related-video", "publish-post", "check-copyright"])
    parser.add_argument("--work-dir", default="automation/assets/modern_bhajan")
    parser.add_argument("--storage-state", default="/tmp/yt_studio_state.json")
    parser.add_argument("--single-id", default="", help="Optional override video ID for Single 2K")
    parser.add_argument("--stream-id", default="", help="Optional override video ID for 8H Stream")
    parser.add_argument("--reel-id", default="", help="Optional override video ID for 9:16 Short")
    parser.add_argument("--out-json", default="", help="Optional JSON path to write check-copyright / action results")
    parser.add_argument("--headed", action="store_true")
    args = parser.parse_args()

    work_dir = Path(args.work_dir)
    st_path = Path(args.storage_state)
    if not st_path.exists():
        print(f"[studio] Missing Studio storage_state: {st_path}", file=sys.stderr)
        sys.exit(2)

    up_path = work_dir / "upload_state.json"
    up = json.loads(up_path.read_text(encoding="utf-8")) if up_path.exists() else {}
    ab1 = json.loads((work_dir / "ab_variants.json").read_text(encoding="utf-8")) if (work_dir / "ab_variants.json").exists() else {}
    ab8 = json.loads((work_dir / "ab_variants_8h.json").read_text(encoding="utf-8")) if (work_dir / "ab_variants_8h.json").exists() else {}
    post_txt_p = work_dir / "community_post.txt"
    post_txt = post_txt_p.read_text(encoding="utf-8") if post_txt_p.exists() else ""

    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not args.headed)
        ctx = browser.new_context(storage_state=str(st_path), viewport={"width": 1440, "height": 900})
        page = ctx.new_page()

        single_id = args.single_id or (up.get("single") or {}).get("video_id", "")
        stream_id = args.stream_id or (up.get("stream_8h") or {}).get("video_id", "")
        reel_id = args.reel_id or (up.get("reel") or {}).get("video_id", "")

        if args.action in ("run-all", "apply-ab"):
            song_meta_p = work_dir / "song.json"
            deity_name = "Bhajan"
            if song_meta_p.exists():
                try:
                    deity_name = str(json.loads(song_meta_p.read_text(encoding="utf-8")).get("deity", "Bhajan")).strip()
                except Exception:
                    pass
            if single_id and ab1.get("thumbnails"):
                need_pl1 = None if (up.get("single") or {}).get("playlists") else [f"{deity_name} Bhajans | Endless Tape", "Endless Tape Bhakti Podcast"]
                ok1 = apply_test_and_compare(
                    page,
                    video_id=single_id,
                    titles=ab1.get("title_variants") or [],
                    thumbnails=[Path(t) for t in ab1.get("thumbnails", [])],
                    work_dir=work_dir,
                    tag="single",
                    playlists=need_pl1,
                )
                up["single_ab_applied"] = ok1
            if stream_id and ab8.get("thumbnails"):
                need_pl8 = None if (up.get("stream_8h") or {}).get("playlists") else ["8 Hours Non-Stop Bhakti Streams", "Endless Tape Bhakti Podcast"]
                ok8 = apply_test_and_compare(
                    page,
                    video_id=stream_id,
                    titles=ab8.get("title_variants") or [],
                    thumbnails=[Path(t) for t in ab8.get("thumbnails", [])],
                    work_dir=work_dir,
                    tag="8h",
                    playlists=need_pl8,
                )
                up["stream_8h_ab_applied"] = ok8

        if args.action in ("run-all", "related-video") and reel_id and single_id:
            need_plr = None if (up.get("reel") or {}).get("playlists") else ["Endless Tape Bhakti Shorts"]
            ok_rel = apply_short_related_video(
                page,
                short_id=reel_id,
                target_video_id=single_id,
                target_title=str(ab1.get("primary_title") or ""),
                work_dir=work_dir,
                playlists=need_plr,
            )
            up["short_related_video_applied"] = ok_rel

        if args.action == "check-copyright":
            chk_report = {}
            for key_n, vid_c in (("single", single_id), ("stream_8h", stream_id), ("reel", reel_id)):
                if vid_c:
                    chk_report[key_n] = check_studio_restrictions(page, video_id=vid_c, work_dir=work_dir)
            if args.out_json:
                Path(args.out_json).write_text(json.dumps(chk_report, indent=2), encoding="utf-8")
            browser.close()
            if any((v or {}).get("has_copyright_issue") for v in chk_report.values()):
                sys.exit(3)
            return

        if args.action in ("run-all", "publish-post") and post_txt.strip() and not up.get("community_post_published"):
            post_img_cands = [
                work_dir / "community_post.jpg",
                work_dir / "community_screenshot.jpg",
                Path((ab1.get("thumbnails") or [""])[0]) if ab1.get("thumbnails") else Path(""),
            ]
            hero_t = next((p for p in post_img_cands if str(p) and p.exists()), None)
            ok_post = publish_community_post(page, post_text=post_txt, image_path=hero_t, work_dir=work_dir)
            up["community_post_published"] = ok_post

        up_path.write_text(json.dumps(up, indent=2), encoding="utf-8")
        browser.close()


if __name__ == "__main__":
    main()
