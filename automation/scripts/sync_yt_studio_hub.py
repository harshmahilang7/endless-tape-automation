"""Capture & encrypt local YouTube Studio Playwright session for GitHub Actions automation.

Usage:
  python automation/scripts/sync_yt_studio_hub.py --login   # sign in once to studio.youtube.com, encrypt & upload
  python automation/scripts/sync_yt_studio_hub.py           # encrypt & upload already-saved state file
"""

from __future__ import annotations

import argparse
import getpass
import os
import shutil
import subprocess
import tempfile
from pathlib import Path


DEFAULT_HUB_REPO = "harshmahilang7/gflow-hub"
TARGET_REPO = "harshmahilang7/endless-tape-automation"
RELEASE_TAG = "yt-studio-session"
ASSET_NAME = "yt_studio_state.json.enc"


def _find_openssl() -> str:
    found = shutil.which("openssl")
    if found:
        return found
    for cand in (r"C:\Program Files\Git\usr\bin\openssl.exe", r"C:\Program Files\Git\mingw64\bin\openssl.exe"):
        if Path(cand).exists():
            return cand
    raise FileNotFoundError("OpenSSL binary not found.")


def _capture_studio_state(state_path: Path) -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = None
        for ch in ("chrome", "msedge", None):
            try:
                browser = p.chromium.launch(headless=False, channel=ch) if ch else p.chromium.launch(headless=False)
                break
            except Exception:
                browser = None
        if browser is None:
            raise RuntimeError("No Chromium/Chrome/Edge browser found.")
        ctx = browser.new_context(viewport={"width": 1366, "height": 860})
        page = ctx.new_page()
        page.goto("https://studio.youtube.com/", wait_until="domcontentloaded")
        input("Sign into your Endless Tape YouTube Studio account in the opened browser, then press Enter here...")
        ctx.storage_state(path=str(state_path))
        browser.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Encrypt & upload Playwright YouTube Studio session to private GitHub hub.")
    parser.add_argument("--login", action="store_true", help="Open browser to sign into studio.youtube.com first.")
    parser.add_argument("--hub-repo", default=DEFAULT_HUB_REPO)
    parser.add_argument("--state-file", default=str(Path.home() / ".config" / "yt_studio_state.json"))
    args = parser.parse_args()

    state_file = Path(args.state_file)
    state_file.parent.mkdir(parents=True, exist_ok=True)
    if args.login or not state_file.exists():
        _capture_studio_state(state_file)

    enc_key = os.environ.get("YT_STUDIO_ENC_KEY") or os.environ.get("GFLOW_ENC_KEY") or getpass.getpass("Passphrase to encrypt YouTube Studio session (reuse GFLOW_ENC_KEY): ")
    openssl_bin = _find_openssl()

    with tempfile.TemporaryDirectory() as tmpd:
        enc_path = Path(tmpd) / ASSET_NAME
        env = os.environ.copy()
        env["ENC_PASS"] = enc_key
        subprocess.run(
            [openssl_bin, "enc", "-aes-256-cbc", "-salt", "-pbkdf2", "-in", str(state_file), "-out", str(enc_path), "-pass", "env:ENC_PASS"],
            check=True,
            env=env,
        )
        # Ensure release exists & upload encrypted asset
        rel_chk = subprocess.run(["gh", "release", "view", RELEASE_TAG, "--repo", args.hub_repo], capture_output=True, text=True)
        if rel_chk.returncode != 0:
            subprocess.run(
                ["gh", "release", "create", RELEASE_TAG, "--repo", args.hub_repo, "--title", "YouTube Studio Session", "--notes", "Encrypted Playwright session"],
                check=True,
            )
        subprocess.run(["gh", "release", "upload", RELEASE_TAG, str(enc_path), "--repo", args.hub_repo, "--clobber"], check=True)
        print(f"Uploaded {ASSET_NAME} cleanly to {args.hub_repo} release '{RELEASE_TAG}'.")
        if not os.environ.get("YT_STUDIO_ENC_KEY"):
            print(f"Note: set YT_STUDIO_ENC_KEY in {TARGET_REPO} secrets if different from GFLOW_ENC_KEY.")


if __name__ == "__main__":
    main()
