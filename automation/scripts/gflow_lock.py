"""Atomic distributed mutex/queue client for sharing one Google Flow session across bots.

Uses a private GitHub repository's `lock.json` via the GitHub Contents API (with SHA
optimistic concurrency so two concurrent bots cannot acquire the lock simultaneously)
plus an automatic TTL lease so a crashed runner never deadlocks the queue.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone


API_BASE = "https://api.github.com"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _parse_iso(val: str) -> datetime:
    return datetime.fromisoformat(val)


def _gh_request(method: str, url: str, token: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "gflow-lock-client/1.0",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _get_lock(repo: str, token: str) -> tuple[dict | None, str | None]:
    url = f"{API_BASE}/repos/{repo}/contents/lock.json"
    try:
        res = _gh_request("GET", url, token)
        raw = base64.b64decode(res["content"]).decode("utf-8")
        return json.loads(raw), res["sha"]
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None, None
        raise


def _put_lock(repo: str, token: str, data: dict, sha: str | None, message: str) -> bool:
    url = f"{API_BASE}/repos/{repo}/contents/lock.json"
    body: dict = {
        "message": message,
        "content": base64.b64encode(json.dumps(data, indent=2).encode("utf-8")).decode("ascii"),
    }
    if sha:
        body["sha"] = sha
    try:
        _gh_request("PUT", url, token, body)
        return True
    except urllib.error.HTTPError as exc:
        if exc.code in (409, 422):
            return False  # Lost race against another bot; retry
        raise


def acquire_lock(repo: str, token: str, bot: str, ttl_minutes: int = 20, wait_minutes: int = 60) -> None:
    """Wait until Google Flow is free, then atomically acquire a time-bounded lease."""
    deadline = _utcnow() + timedelta(minutes=wait_minutes)
    while _utcnow() < deadline:
        current, sha = _get_lock(repo, token)
        now = _utcnow()
        is_free = (
            current is None
            or not current.get("owner")
            or _parse_iso(current["expires_at"]) <= now
        )
        if is_free:
            lease = {
                "owner": bot,
                "acquired_at": _iso(now),
                "expires_at": _iso(now + timedelta(minutes=ttl_minutes)),
            }
            if _put_lock(repo, token, lease, sha, f"lock: acquire by {bot}"):
                print(f"[gflow-lock] Acquired by {bot} (expires in {ttl_minutes}m)")
                return
            time.sleep(2)
            continue

        holder = current.get("owner")
        exp = current.get("expires_at")
        print(f"[gflow-lock] Busy (held by {holder} until {exp}); waiting 15s...")
        time.sleep(15)

    raise TimeoutError(f"[gflow-lock] Timed out after {wait_minutes}m waiting for Google Flow")


def release_lock(repo: str, token: str, bot: str) -> None:
    """Release the Google Flow lease immediately so waiting bots can proceed."""
    current, sha = _get_lock(repo, token)
    if current and current.get("owner") == bot and sha:
        cleared = {"owner": None, "released_by": bot, "released_at": _iso(_utcnow())}
        _put_lock(repo, token, cleared, sha, f"lock: release by {bot}")
        print(f"[gflow-lock] Released by {bot}")
    else:
        print(f"[gflow-lock] Nothing to release for {bot}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Sequential Google Flow lock across bots.")
    parser.add_argument("action", choices=["acquire", "release", "status"])
    parser.add_argument("--repo", default=os.environ.get("GFLOW_HUB_REPO", ""), help="owner/private-hub-repo")
    parser.add_argument("--bot", default="endless-tape", help="Bot identifier (endless-tape, filmstock, system-update)")
    parser.add_argument("--ttl-minutes", type=int, default=20)
    parser.add_argument("--wait-minutes", type=int, default=60)
    args = parser.parse_args()

    token = os.environ.get("GFLOW_HUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
    if not args.repo or not token:
        raise SystemExit("GFLOW_HUB_REPO and GFLOW_HUB_TOKEN (or GH_TOKEN) are required")

    if args.action == "acquire":
        acquire_lock(args.repo, token, args.bot, args.ttl_minutes, args.wait_minutes)
    elif args.action == "release":
        release_lock(args.repo, token, args.bot)
    else:
        cur, _ = _get_lock(args.repo, token)
        print(json.dumps(cur or {"owner": None}, indent=2))


if __name__ == "__main__":
    main()
