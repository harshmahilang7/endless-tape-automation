"""Re-authenticate a Google Flow profile cleanly and sync `gflow_linux.tgz.enc` to `harshmahilang7/gflow-hub`.

Never prints credentials or modifies unrelated bots' locks. Preserves multi-bot
safety across `endless-tape-automation`, `film-stock-autopilot`, and `systemupdate-bot`.

Usage:
  python automation/scripts/sync_gflow_hub.py --profile mahilangharsh4 --login
  python automation/scripts/sync_gflow_hub.py --profile mahilangharsh4
"""

from __future__ import annotations

import argparse
import io
import os
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

HUB_REPO_DEFAULT = "harshmahilang7/gflow-hub"
TARGET_REPOS_DEFAULT = (
    "harshmahilang7/endless-tape-automation",
    "harshmahilang7/film-stock-autopilot",
    "harshmahilang7/systemupdate-bot",
)
SKIP_DIR_PARTS = {
    "Cache",
    "Code Cache",
    "GPUCache",
    "DawnGraphiteCache",
    "DawnWebGPUCache",
    "GrShaderCache",
    "ShaderCache",
    "GraphiteDawnCache",
    "Crashpad",
    "component_crx_cache",
    "BrowserMetrics",
}


def _find_gflow() -> str:
    root = Path(__file__).resolve().parent.parent.parent
    for cand in (root / "gflow" / ".venv" / "Scripts" / "gflow.exe", root / "gflow" / ".venv" / "bin" / "gflow"):
        if cand.exists():
            return str(cand)
    return shutil.which("gflow") or "gflow"


def _find_openssl() -> str:
    found = shutil.which("openssl")
    if found:
        return found
    for cand in (r"C:\Program Files\Git\usr\bin\openssl.exe", r"C:\Program Files\Git\mingw64\bin\openssl.exe"):
        if Path(cand).exists():
            return cand
    raise FileNotFoundError("OpenSSL binary not found on PATH or Git installation.")


def _default_gflow_root() -> Path:
    env_home = os.environ.get("GFLOW_CLI_HOME", "").strip()
    if env_home:
        return Path(env_home)
    if sys.platform == "win32":
        local_app = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(local_app) / "ffroliva" / "gflow-cli"
    return Path.home() / ".local" / "share" / "gflow-cli"


def _pack_profile_tar_gz(gflow_root: Path, profile: str, out_tgz: Path) -> None:
    prof_dir = gflow_root / f"profile_{profile}"
    if not prof_dir.exists():
        raise FileNotFoundError(
            f"Profile directory not found: {prof_dir}. Run `gflow auth login --profile {profile} --browser chrome` first."
        )

    with tarfile.open(out_tgz, "w:gz") as tar:
        cfg = gflow_root / "config.toml"
        cfg_bytes = f'default_profile = "{profile}"\n'.encode("utf-8")
        if cfg.exists():
            txt = cfg.read_text(encoding="utf-8", errors="ignore")
            if "default_profile" not in txt:
                txt = f'default_profile = "{profile}"\n' + txt
            cfg_bytes = txt.encode("utf-8")
        ti = tarfile.TarInfo("config.toml")
        ti.size = len(cfg_bytes)
        tar.addfile(ti, io.BytesIO(cfg_bytes))

        for path in prof_dir.rglob("*"):
            rel_parts = set(path.relative_to(prof_dir).parts)
            if rel_parts & SKIP_DIR_PARTS:
                continue
            if path.name.startswith("Singleton") or path.suffix in (".tmp", ".lock"):
                continue
            arcname = f"profile_{profile}/" + path.relative_to(prof_dir).as_posix()
            tar.add(str(path), arcname=arcname, recursive=False)


def main() -> None:
    parser = argparse.ArgumentParser(description="Refresh Google Flow auth & sync encrypted gflow_linux.tgz.enc to gflow-hub.")
    parser.add_argument("--profile", default="mahilangharsh4", help="gflow profile name to login/package")
    parser.add_argument("--login", action="store_true", help="Open Chrome via `gflow auth login --browser chrome` first")
    parser.add_argument("--open", dest="open_browser", action="store_true", help="Open existing profile browser to pass 'Confirm it is you'")
    parser.add_argument("--hub-repo", default=HUB_REPO_DEFAULT)
    parser.add_argument("--key", default="", help="Encryption key matching GFLOW_ENC_KEY secret (generates & syncs across repos if omitted)")
    parser.add_argument("--no-secret-update", action="store_true", help="Skip updating GFLOW_ENC_KEY across target repos")
    args = parser.parse_args()

    gflow_bin = _find_gflow()
    if args.open_browser:
        subprocess.run([gflow_bin, "auth", "open", "--profile", args.profile], check=True)
    elif args.login:
        subprocess.run([gflow_bin, "auth", "login", "--profile", args.profile, "--browser", "chrome"], check=True)

    gflow_root = _default_gflow_root()
    openssl_bin = _find_openssl()
    enc_key = (args.key or os.environ.get("GFLOW_ENC_KEY", "")).strip()
    generated_new_key = False
    if not enc_key:
        enc_key = secrets.token_urlsafe(32)
        generated_new_key = True

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        tgz = tmp / "gflow_linux.tgz"
        enc = tmp / "gflow_linux.tgz.enc"
        _pack_profile_tar_gz(gflow_root, args.profile, tgz)
        env = dict(os.environ, GFLOW_PASS=enc_key)
        subprocess.run(
            [openssl_bin, "enc", "-aes-256-cbc", "-salt", "-pbkdf2", "-in", str(tgz), "-out", str(enc), "-pass", "env:GFLOW_PASS"],
            env=env,
            check=True,
        )
        view = subprocess.run(["gh", "release", "view", "gflow-session", "--repo", args.hub_repo], capture_output=True, text=True)
        if view.returncode == 0:
            subprocess.run(["gh", "release", "upload", "gflow-session", str(enc), "--repo", args.hub_repo, "--clobber"], check=True)
        else:
            subprocess.run(
                [
                    "gh", "release", "create", "gflow-session", str(enc),
                    "--repo", args.hub_repo,
                    "--title", "Encrypted gflow-cli Session",
                    "--notes", "AES-256-CBC encrypted Google Flow CLI session for headless Ubuntu runners.",
                ],
                check=True,
            )

    if generated_new_key and not args.no_secret_update:
        for repo in TARGET_REPOS_DEFAULT:
            subprocess.run(["gh", "secret", "set", "GFLOW_ENC_KEY", "--repo", repo, "--body", enc_key], check=False)
            print(f"[gflow-hub] Synced GFLOW_ENC_KEY -> {repo}")
    print(f"[gflow-hub] Uploaded fresh gflow_linux.tgz.enc for profile '{args.profile}' to {args.hub_repo} (gflow-session).")


if __name__ == "__main__":
    main()
