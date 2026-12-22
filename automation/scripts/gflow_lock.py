"""Atomic distributed mutex + anti-ban cooldown client for sharing one Google Flow session across bots.

Uses a private GitHub repository's `lock.json` via the GitHub Contents API (SHA optimistic
concurrency) so strictly one bot uses Google Flow at a time, enforces a post-run cooldown
period (`cooldown_until`), and supports long rate-limit backoff (`cooldown --minutes 45`).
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
            "User-Agent": "gflow-lock-client/1.1",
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
            return False
        raise


def acquire_lock(
    repo: str, token: str, bot: str, ttl_minutes: int = 20, wait_minutes: int = 90, reason_text: str = "generation"
) -> None:
    """Wait until any active lease AND cooldown_until expire, then atomically acquire."""
    deadline = _utcnow() + timedelta(minutes=wait_minutes)
    while _utcnow() < deadline:
        current, sha = _get_lock(repo, token)
        now = _utcnow()
        active_busy = bool(
            current and current.get("owner") and _parse_iso(current["expires_at"]) > now
        )
        cooldown_busy = bool(
            current and current.get("cooldown_until") and _parse_iso(current["cooldown_until"]) > now
        )

        if not active_busy and not cooldown_busy:
            waiting = [w for w in (current or {}).get("waiting", []) if (w.get("bot") if isinstance(w, dict) else w) != bot]
            lease = {
                "owner": bot,
                "reason": reason_text,
                "acquired_at": _iso(now),
                "expires_at": _iso(now + timedelta(minutes=ttl_minutes)),
                "cooldown_until": None,
                "waiting": waiting,
            }
            if _put_lock(repo, token, lease, sha, f"lock: acquire by {bot} ({reason_text})"):
                print(f"[gflow-lock] Acquired by {bot} ({reason_text}, TTL {ttl_minutes}m)")
                return
            time.sleep(2)
            continue

        # Register this bot in lock.json's waiting queue so the dashboard shows pending bots
        existing_waiting = [
            (w.get("bot") if isinstance(w, dict) else w) for w in (current or {}).get("waiting", [])
        ]
        if current is not None and bot not in existing_waiting:
            updated = dict(current)
            updated["waiting"] = [*current.get("waiting", []), {"bot": bot, "reason": reason_text, "since": _iso(now)}]
            _put_lock(repo, token, updated, sha, f"lock: {bot} waiting ({reason_text})")

        reason = (
            f"held by {current.get('owner')} until {current.get('expires_at')}"
            if active_busy
            else f"in anti-ban cooldown until {current.get('cooldown_until')}"
        )
        print(f"[gflow-lock] Waiting ({reason}); polling in 15s...")
        time.sleep(15)

    raise TimeoutError(f"[gflow-lock] Timed out after {wait_minutes}m waiting for Google Flow")


def release_lock(repo: str, token: str, bot: str, cooldown_minutes: int = 5) -> None:
    """Release the lease and set a protective cooldown before the next bot runs."""
    current, sha = _get_lock(repo, token)
    now = _utcnow()
    cd_until = _iso(now + timedelta(minutes=cooldown_minutes)) if cooldown_minutes > 0 else None
    if current and current.get("owner") == bot and sha:
        waiting = [w for w in current.get("waiting", []) if (w.get("bot") if isinstance(w, dict) else w) != bot]
        cleared = {
            "owner": None,
            "released_by": bot,
            "released_at": _iso(now),
            "cooldown_until": cd_until,
            "waiting": waiting,
        }
        _put_lock(repo, token, cleared, sha, f"lock: release by {bot} (cooldown {cooldown_minutes}m)")
        print(f"[gflow-lock] Released by {bot} (cooldown {cooldown_minutes}m)")
    else:
        print(f"[gflow-lock] Nothing to release for {bot}")


def set_cooldown(repo: str, token: str, bot: str, minutes: int = 45) -> None:
    """Force a global rate-limit backoff (e.g. 45-60m) if Flow asks to slow down."""
    current, sha = _get_lock(repo, token)
    now = _utcnow()
    data = {
        "owner": None,
        "cooldown_by": bot,
        "cooldown_until": _iso(now + timedelta(minutes=minutes)),
    }
    _put_lock(repo, token, data, sha, f"lock: rate-limit cooldown {minutes}m by {bot}")
    print(f"[gflow-lock] Global cooldown set for {minutes}m by {bot}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Sequential Google Flow lock + anti-ban cooldown.")
    parser.add_argument("action", choices=["acquire", "release", "cooldown", "status"])
    parser.add_argument("--repo", default=os.environ.get("GFLOW_HUB_REPO", ""), help="owner/private-hub-repo")
    parser.add_argument("--bot", default="endless-tape", help="Bot identifier")
    parser.add_argument("--reason", default="image/video generation", help="Why Google Flow is needed")
    parser.add_argument("--ttl-minutes", type=int, default=20)
    parser.add_argument("--wait-minutes", type=int, default=90)
    parser.add_argument("--cooldown-minutes", type=int, default=5, help="Cooldown after release (or backoff minutes)")
    args = parser.parse_args()

    token = os.environ.get("GFLOW_HUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
    if not args.repo or not token:
        raise SystemExit("GFLOW_HUB_REPO and GFLOW_HUB_TOKEN (or GH_TOKEN) are required")

    if args.action == "acquire":
        acquire_lock(args.repo, token, args.bot, args.ttl_minutes, args.wait_minutes, args.reason)
    elif args.action == "release":
        release_lock(args.repo, token, args.bot, args.cooldown_minutes)
    elif args.action == "cooldown":
        set_cooldown(args.repo, token, args.bot, args.cooldown_minutes)
    else:
        cur, _ = _get_lock(args.repo, token)
        print(json.dumps(cur or {"owner": None}, indent=2))


if __name__ == "__main__":
    main()
