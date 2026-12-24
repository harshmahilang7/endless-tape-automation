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


def apply_test_and_compare(
    page,
    *,
    video_id: str,
    titles: list[str],
    thumbnails: list[Path],
    work_dir: Path,
    tag: str,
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
    for mode_txt in ("Titles and thumbnails", "Title & thumbnail", "Title and thumbnails"):
        try:
            rb = page.locator(f"tp-yt-paper-radio-button:has-text('{mode_txt}'), [role='radio']:has-text('{mode_txt}')").first
            if rb.is_visible(timeout=1500):
                rb.click()
                page.wait_for_timeout(800)
                print(f"[studio] Selected experiment mode: {mode_txt}", flush=True)
                break
        except Exception:
            continue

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
            dialog = page.locator("ytcp-dialog, tp-yt-paper-dialog, [role='dialog']").last
            t_boxes = dialog.locator("div[id='textbox'][contenteditable='true'], textarea[aria-label*='title' i], input[aria-label*='title' i]")
            cnt = t_boxes.count()
            for idx in range(min(cnt, len(clean_titles))):
                box = t_boxes.nth(idx)
                box.click()
                page.keyboard.press("Control+A")
                box.fill(clean_titles[idx]) if box.evaluate("el => el.tagName === 'TEXTAREA' || el.tagName === 'INPUT'") else page.keyboard.type(clean_titles[idx], delay=5)
                page.wait_for_timeout(300)
            if cnt >= 2:
                print(f"[studio] Filled {min(cnt, len(clean_titles))} title variants in Test & compare ({video_id}).", flush=True)
        except Exception as exc:
            print(f"[studio] Title variants note ({video_id}): {exc}", flush=True)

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
    parser = argparse.ArgumentParser(description="Apply YouTube Studio 3x A/B Test & Compare and Community Posts.")
    parser.add_argument("action", nargs="?", default="run-all", choices=["run-all", "apply-ab", "publish-post"])
    parser.add_argument("--work-dir", default="automation/assets/modern_bhajan")
    parser.add_argument("--storage-state", default="/tmp/yt_studio_state.json")
    parser.add_argument("--single-id", default="", help="Optional override video ID for Single 2K")
    parser.add_argument("--stream-id", default="", help="Optional override video ID for 8H Stream")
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

        if args.action in ("run-all", "apply-ab"):
            if single_id and ab1.get("thumbnails"):
                ok1 = apply_test_and_compare(
                    page,
                    video_id=single_id,
                    titles=ab1.get("title_variants") or [],
                    thumbnails=[Path(t) for t in ab1.get("thumbnails", [])],
                    work_dir=work_dir,
                    tag="single",
                )
                up["single_ab_applied"] = ok1
            if stream_id and ab8.get("thumbnails"):
                ok8 = apply_test_and_compare(
                    page,
                    video_id=stream_id,
                    titles=ab8.get("title_variants") or [],
                    thumbnails=[Path(t) for t in ab8.get("thumbnails", [])],
                    work_dir=work_dir,
                    tag="8h",
                )
                up["stream_8h_ab_applied"] = ok8

        if args.action in ("run-all", "publish-post") and post_txt.strip() and not up.get("community_post_published"):
            hero_t = Path((ab1.get("thumbnails") or [""])[0]) if ab1.get("thumbnails") else None
            ok_post = publish_community_post(page, post_text=post_txt, image_path=hero_t, work_dir=work_dir)
            up["community_post_published"] = ok_post

        up_path.write_text(json.dumps(up, indent=2), encoding="utf-8")
        browser.close()


if __name__ == "__main__":
    main()
