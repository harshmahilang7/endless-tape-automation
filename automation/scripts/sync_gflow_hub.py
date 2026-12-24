"""Re-authenticate a Google Flow profile cleanly and sync `gflow_linux.tgz.enc` to `harshmahilang7/gflow-hub`.

Never prints credentials or modifies unrelated bots' locks. Bridges Windows DPAPI
Chrome profiles seamlessly to Linux Ubuntu Chromium (`--password-store=basic`) via an
encrypted Playwright `portable_state.json` inside `gflow_linux.tgz.enc`.

Usage (Windows):
  python automation/scripts/sync_gflow_hub.py --profile mahilangharsh4
  python automation/scripts/sync_gflow_hub.py --profile mahilangharsh4 --login

Usage (Linux CI Step 6):
  python automation/scripts/sync_gflow_hub.py --hydrate-linux
"""

from __future__ import annotations

import argparse
import io
import json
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


def _find_gflow_python() -> str:
    root = Path(__file__).resolve().parent.parent.parent
    for cand in (root / "gflow" / ".venv" / "Scripts" / "python.exe", root / "gflow" / ".venv" / "bin" / "python"):
        if cand.exists():
            return str(cand)
    return sys.executable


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


def _export_portable_state(prof_dir: Path, out_json: Path, *, allow_headed_fallback: bool = True) -> tuple[int, int]:
    """Use Playwright with the profile's own browser channel to decrypt & export portable cookies + origins."""
    py = _find_gflow_python()
    code = r"""
import json, pathlib, sys
from playwright.sync_api import sync_playwright
prof_dir = pathlib.Path(sys.argv[1])
out_json = pathlib.Path(sys.argv[2])
headless_flag = sys.argv[3] == "1"
try:
    from gflow_cli.browser_manager import launch_browser_identity, disable_features_args
    from gflow_cli.config import BrowserEngine
    ident = launch_browser_identity(prof_dir)
    dis = list(disable_features_args(BrowserEngine.PLAYWRIGHT))
except Exception:
    strat = prof_dir / ".gflow_browser_strategy"
    ch = "chrome" if (strat.exists() and strat.read_text(encoding="utf-8", errors="ignore").strip() == "chrome") else None
    ident = {"channel": ch}
    dis = []

args = ["--disable-blink-features=AutomationControlled", *dis]
if sys.platform != "win32":
    args.append("--password-store=basic")
elif not headless_flag:
    args.append("--window-position=-2400,-2400")

with sync_playwright() as pw:
    kw = {k: v for k, v in ident.items() if v is not None}
    ctx = pw.chromium.launch_persistent_context(
        user_data_dir=str(prof_dir),
        headless=headless_flag,
        args=args,
        **kw,
    )
    try:
        state = ctx.storage_state()
    finally:
        ctx.close()

cookies = state.get("cookies") or []
flow_or_google = sum(1 for c in cookies if any(d in str(c.get("domain", "")) for d in ("labs.google", "flow.google", "google.com")))
out_json.write_text(json.dumps(state), encoding="utf-8")
print(json.dumps({"total_cookies": len(cookies), "google_flow_cookies": flow_or_google}))
"""
    for head_mode in (("1", "0") if allow_headed_fallback else ("1",)):
        res = subprocess.run([py, "-c", code, str(prof_dir), str(out_json), head_mode], capture_output=True, text=True, check=False)
        if res.returncode != 0:
            if head_mode == "1" and allow_headed_fallback:
                continue
            raise RuntimeError(f"Failed to export portable cookies from {prof_dir}: {(res.stderr or res.stdout)[-300:]}")
        info = json.loads(res.stdout.strip().splitlines()[-1])
        total = int(info.get("total_cookies", 0))
        gf = int(info.get("google_flow_cookies", 0))
        if gf > 0:
            print(f"[gflow-hub] Exported {total} portable cookies ({gf} Google/Flow cookies) from local profile.", flush=True)
            return total, gf
    return 0, 0


def _hydrate_linux_profiles(gflow_root: Path) -> None:
    """Seed Windows-exported `portable_state.json` cleanly into Linux `--password-store=basic` Chrome/Chromium profiles."""
    from playwright.sync_api import sync_playwright

    if not gflow_root.exists():
        print(f"[gflow-hub] No gflow root at {gflow_root}; skipping hydration.")
        return

    chrome_exists = Path("/opt/google/chrome/chrome").exists()
    for prof_dir in sorted(gflow_root.glob("profile_*")):
        if not prof_dir.is_dir():
            continue
        state_file = prof_dir / "portable_state.json"
        if not state_file.exists():
            continue

        state = json.loads(state_file.read_text(encoding="utf-8"))
        cookies = state.get("cookies") or []

        # Clear Windows DPAPI & version files so Linux writes its own native `--password-store=basic` SQLite DB.
        stale_list = [
            "Local State",
            "Last Version",
            "Last Browser",
            "Default/Cookies",
            "Default/Cookies-journal",
            "Default/Cookies-wal",
            "Default/Network/Cookies",
            "Default/Network/Cookies-journal",
            "Default/Network/Cookies-wal",
        ]
        if not chrome_exists:
            stale_list.append(".gflow_browser_strategy")
        for stale_rel in stale_list:
            (prof_dir / stale_rel).unlink(missing_ok=True)
        if chrome_exists:
            (prof_dir / ".gflow_browser_strategy").write_text("chrome", encoding="utf-8")

        valid_cookies: list[dict] = []
        for c in cookies:
            item = {
                "name": str(c["name"]),
                "value": str(c["value"]),
                "domain": str(c["domain"]),
                "path": str(c.get("path") or "/"),
            }
            if c.get("expires") is not None and float(c["expires"]) > 0:
                item["expires"] = float(c["expires"])
            for bkey in ("httpOnly", "secure"):
                if bkey in c:
                    item[bkey] = bool(c[bkey])
            ss = c.get("sameSite")
            if ss in ("Strict", "Lax", "None"):
                item["sameSite"] = ss
            valid_cookies.append(item)

        launch_kw: dict = {
            "user_data_dir": str(prof_dir),
            "headless": True,
            "args": [
                "--password-store=basic",
                "--disable-blink-features=AutomationControlled",
                "--disable-dev-shm-usage",
            ],
        }
        if chrome_exists:
            launch_kw["channel"] = "chrome"

        with sync_playwright() as pw:
            ctx = pw.chromium.launch_persistent_context(**launch_kw)
            try:
                if valid_cookies:
                    ctx.add_cookies(valid_cookies)
                seeded = len(ctx.cookies())
            finally:
                ctx.close()

        state_file.unlink(missing_ok=True)
        chan_lbl = "chrome" if chrome_exists else "chromium"
        print(f"[gflow-hub] Hydrated {seeded} Linux cookies via {chan_lbl} into '{prof_dir.name}' cleanly.", flush=True)


def _pack_profile_tar_gz(gflow_root: Path, profile: str, out_tgz: Path, portable_state: Path | None = None) -> None:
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

        if portable_state and portable_state.exists():
            tar.add(str(portable_state), arcname=f"profile_{profile}/portable_state.json", recursive=False)

        for path in prof_dir.rglob("*"):
            rel_parts = set(path.relative_to(prof_dir).parts)
            if rel_parts & SKIP_DIR_PARTS:
                continue
            if path.name.startswith("Singleton") or path.suffix in (".tmp", ".lock") or path.name == "portable_state.json":
                continue
            arcname = f"profile_{profile}/" + path.relative_to(prof_dir).as_posix()
            tar.add(str(path), arcname=arcname, recursive=False)


def main() -> None:
    parser = argparse.ArgumentParser(description="Refresh Google Flow auth & sync encrypted gflow_linux.tgz.enc to gflow-hub.")
    parser.add_argument("--profile", default="mahilangharsh4", help="gflow profile name to login/package")
    parser.add_argument("--login", action="store_true", help="Open Chrome via `gflow auth login --browser chrome` first")
    parser.add_argument("--account", default="", help="Optional Google account email assertion for gflow auth login")
    parser.add_argument("--open", dest="open_browser", action="store_true", help="Open existing profile browser to pass 'Confirm it is you'")
    parser.add_argument("--hydrate-linux", action="store_true", help="On Linux CI, hydrate portable_state.json into native Chromium cookie jar")
    parser.add_argument("--hub-repo", default=HUB_REPO_DEFAULT)
    parser.add_argument("--key", default="", help="Encryption key matching GFLOW_ENC_KEY secret (generates & syncs across repos if omitted)")
    parser.add_argument("--no-secret-update", action="store_true", help="Skip updating GFLOW_ENC_KEY across target repos")
    args = parser.parse_args()

    gflow_root = _default_gflow_root()
    if args.hydrate_linux:
        _hydrate_linux_profiles(gflow_root)
        return

    gflow_bin = _find_gflow()
    login_cmd = [gflow_bin, "auth", "login", "--profile", args.profile, "--browser", "chrome"]
    if args.account.strip():
        login_cmd.extend(["--account", args.account.strip()])
    if args.open_browser:
        subprocess.run([gflow_bin, "auth", "open", "--profile", args.profile], check=True)
    elif args.login:
        subprocess.run(login_cmd, check=True)

    openssl_bin = _find_openssl()
    enc_key = (args.key or os.environ.get("GFLOW_ENC_KEY", "")).strip()
    generated_new_key = False
    if not enc_key:
        enc_key = secrets.token_urlsafe(32)
        generated_new_key = True

    prof_dir = gflow_root / f"profile_{args.profile}"
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        portable_state = tmp / "portable_state.json"
        _, gf_count = _export_portable_state(prof_dir, portable_state)
        if gf_count == 0 and not (args.login or args.open_browser):
            print("[gflow-hub] No decryptable Google/Flow cookies found yet; launching Chrome login automatically...", flush=True)
            subprocess.run(login_cmd, check=True)
            _, gf_count = _export_portable_state(prof_dir, portable_state)
        if gf_count == 0:
            raise RuntimeError(
                f"No signed-in Google/Flow cookies found in {prof_dir}. Please sign in completely until the Flow editor opens."
            )
        tgz = tmp / "gflow_linux.tgz"
        enc = tmp / "gflow_linux.tgz.enc"
        _pack_profile_tar_gz(gflow_root, args.profile, tgz, portable_state=portable_state)
        portable_state.unlink(missing_ok=True)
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
    print(f"[gflow-hub] Uploaded fresh gflow_linux.tgz.enc (with portable Linux cookies) for '{args.profile}' to {args.hub_repo} (gflow-session).")


if __name__ == "__main__":
    main()
