"""Sync & encrypt the local Google Colab CLI OAuth token to private repo `harshmahilang7/colab-hub`.

Never commits unencrypted tokens and never prints secret contents to stdout.
Usage:
  python automation/scripts/sync_colab_hub.py --login   # trigger OAuth login if needed, then sync
  python automation/scripts/sync_colab_hub.py           # export keyring OAuth token -> encrypt -> upload
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path


COLAB_CLI_PYTHON = Path.home() / "AppData" / "Roaming" / "uv" / "tools" / "google-colab-cli" / "Scripts" / "python.exe"
COLAB_EXE = Path.home() / ".local" / "bin" / "colab.exe"
HUB_REPO_DEFAULT = "harshmahilang7/colab-hub"
TARGET_REPO_DEFAULT = "harshmahilang7/endless-tape-automation"


def _find_openssl() -> str:
    found = shutil.which("openssl")
    if found:
        return found
    for cand in (r"C:\Program Files\Git\usr\bin\openssl.exe", r"C:\Program Files\Git\mingw64\bin\openssl.exe"):
        if Path(cand).exists():
            return cand
    raise FileNotFoundError("OpenSSL binary not found on PATH or Git installation.")


def _read_keyring_token() -> str:
    py = str(COLAB_CLI_PYTHON if COLAB_CLI_PYTHON.exists() else sys.executable)
    code = (
        "import json, keyring; "
        "v = keyring.get_password('google-colab-cli', 'oauth_token'); "
        "assert v, 'No token found in keyring'; "
        "d = json.loads(v); "
        "d['type'] = 'authorized_user'; "
        "print(json.dumps(d))"
    )
    return subprocess.check_output([py, "-c", code], text=True).strip()


def _init_colab_hub_files(hub_repo: str) -> None:
    """Ensure private colab-hub repo contains README.md and initial lock.json."""
    gh_tok = subprocess.check_output(["gh", "auth", "token"], text=True).strip()
    headers = {
        "Authorization": f"Bearer {gh_tok}",
        "Accept": "application/vnd.github+json",
        "Content-Type": "application/json",
    }

    def _put_if_missing(path: str, content_str: str, msg: str) -> None:
        url = f"https://api.github.com/repos/{hub_repo}/contents/{path}"
        try:
            req = urllib.request.Request(url, headers=headers, method="GET")
            urllib.request.urlopen(req, timeout=15).close()
            return
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                return
        body = {
            "message": msg,
            "content": base64.b64encode(content_str.encode("utf-8")).decode("ascii"),
        }
        req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="PUT")
        urllib.request.urlopen(req, timeout=15).close()

    _put_if_missing(
        "README.md",
        "# colab-hub\nPrivate encrypted Google Colab CLI OAuth token & multi-bot lock hub.\n",
        "chore: initialize private colab-hub README",
    )
    _put_if_missing(
        "lock.json",
        json.dumps({"owner": None, "released_by": "init", "cooldown_until": None, "waiting": []}, indent=2),
        "chore: initialize colab-hub lock.json",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Encrypt and push Google Colab CLI credentials to colab-hub.")
    parser.add_argument("--login", action="store_true", help="Run interactive `colab usage` first to refresh OAuth login")
    parser.add_argument("--hub-repo", default=HUB_REPO_DEFAULT)
    parser.add_argument("--target-repo", default=TARGET_REPO_DEFAULT)
    args = parser.parse_args()

    if args.login:
        colab_bin = str(COLAB_EXE if COLAB_EXE.exists() else (shutil.which("colab") or "colab"))
        print("[colab-hub] Running `colab usage` — complete browser sign-in if prompted...")
        subprocess.run([colab_bin, "usage"], check=True)

    token_raw = _read_keyring_token()
    parsed = json.loads(token_raw)
    if not parsed.get("refresh_token"):
        raise RuntimeError("Keyring OAuth token is missing refresh_token; run with --login.")

    openssl_bin = _find_openssl()
    enc_key = os.environ.get("COLAB_ENC_KEY", "").strip() or secrets.token_urlsafe(32)

    _init_colab_hub_files(args.hub_repo)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        plain_json = tmp / "colab_token.json"
        enc_file = tmp / "colab_token.json.enc"
        plain_json.write_text(token_raw, encoding="utf-8")

        env = dict(os.environ, COLAB_PASS=enc_key)
        subprocess.run(
            [
                openssl_bin, "enc", "-aes-256-cbc", "-salt", "-pbkdf2",
                "-in", str(plain_json), "-out", str(enc_file), "-pass", "env:COLAB_PASS",
            ],
            env=env,
            check=True,
        )
        plain_json.unlink(missing_ok=True)

        # Ensure private colab-session release has encrypted asset
        view = subprocess.run(
            ["gh", "release", "view", "colab-session", "--repo", args.hub_repo],
            capture_output=True,
            text=True,
        )
        if view.returncode == 0:
            subprocess.run(
                ["gh", "release", "upload", "colab-session", str(enc_file), "--repo", args.hub_repo, "--clobber"],
                check=True,
            )
        else:
            subprocess.run(
                [
                    "gh", "release", "create", "colab-session", str(enc_file),
                    "--repo", args.hub_repo,
                    "--title", "Encrypted Colab CLI Session",
                    "--notes", "AES-256-CBC encrypted Google Colab CLI ADC/OAuth token for headless Ubuntu runners.",
                ],
                check=True,
            )

    # Save passphrase & hub repo to Endless Tape GitHub secrets/vars
    subprocess.run(
        ["gh", "secret", "set", "COLAB_ENC_KEY", "--repo", args.target_repo, "--body", enc_key],
        check=True,
    )
    subprocess.run(
        ["gh", "variable", "set", "COLAB_HUB_REPO", "--repo", args.target_repo, "--body", args.hub_repo],
        check=True,
    )
    print(f"[colab-hub] Encrypted session synced cleanly to {args.hub_repo} (release: colab-session) and configured on {args.target_repo}.")


if __name__ == "__main__":
    main()
