"""Build docs/status.json snapshot for the live dashboard (zero browser 403 rate limits)."""

from __future__ import annotations

import base64
import json
import os
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


BOTS = [
    {"key": "endless", "name": "Endless Tape", "repo": "harshmahilang7/endless-tape-automation", "model": "nano2 (0 cr) + 2.5D FFmpeg", "fallback": "Pre-staged 2.5D assets"},
    {"key": "sysupdate", "name": "System Update Bot", "repo": "harshmahilang7/systemupdate-bot", "model": "nano2 (0 cr) / Flux", "fallback": "Cloudflare Flux"},
    {"key": "filmstock", "name": "Filmstock", "repo": "harshmahilang7/film-stock-autopilot", "model": "nano2 (0 cr) / veo-lite", "fallback": "Sequential Wait Queue"},
]


def _get(url: str, token: str = "") -> dict | list:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "endless-tape-dashboard/1.0"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> None:
    gh_token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
    hub_token = os.environ.get("GFLOW_HUB_TOKEN") or gh_token
    hub_repo = os.environ.get("GFLOW_HUB_REPO", "harshmahilang7/gflow-hub")

    bots_out = []
    for b in BOTS:
        runs = []
        total_count = 0
        try:
            data = _get(f"https://api.github.com/repos/{b['repo']}/actions/runs?per_page=100", gh_token)
            total_count = data.get("total_count", 0)
            for r in data.get("workflow_runs", []):
                runs.append({
                    "id": r["id"],
                    "run_number": r["run_number"],
                    "name": r["name"],
                    "event": r["event"],
                    "status": r["status"],
                    "conclusion": r.get("conclusion"),
                    "created_at": r["created_at"],
                    "updated_at": r["updated_at"],
                    "html_url": r["html_url"],
                })
        except Exception as exc:
            print(f"[status] Warn {b['repo']}: {exc}")
        bots_out.append({**b, "total_count": total_count, "runs": runs})

    lock_state = {"owner": None}
    lock_log = []
    outputs = []
    if hub_token and hub_repo:
        try:
            res = _get(f"https://api.github.com/repos/{hub_repo}/contents/lock.json", hub_token)
            lock_state = json.loads(base64.b64decode(res["content"]).decode("utf-8"))
        except Exception as exc:
            print(f"[status] Warn lock.json: {exc}")
        try:
            commits = _get(f"https://api.github.com/repos/{hub_repo}/commits?path=lock.json&per_page=100", hub_token)
            for c in commits:
                lock_log.append({
                    "date": c["commit"]["author"]["date"],
                    "message": c["commit"]["message"],
                })
        except Exception as exc:
            print(f"[status] Warn lock log: {exc}")
        try:
            out = _get(f"https://api.github.com/repos/{hub_repo}/contents/outputs.json", hub_token)
            outputs = json.loads(base64.b64decode(out["content"]).decode("utf-8"))
        except Exception:
            pass

    try:
        posts = _get("https://systemupdate.in/wp-json/wp/v2/posts?per_page=10")
        if isinstance(posts, list):
            for p in posts:
                outputs.append({
                    "bot": "System Update Bot",
                    "title": (p.get("title") or {}).get("rendered", "Article"),
                    "date": p.get("date"),
                    "url": p.get("link"),
                })
    except Exception as exc:
        print(f"[status] Warn systemupdate.in: {exc}")

    snapshot = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "bots": bots_out,
        "lock": lock_state,
        "lock_log": lock_log,
        "outputs": outputs,
    }
    out_path = Path(__file__).resolve().parent.parent.parent / "docs" / "status.json"
    out_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[status] Wrote {out_path} ({len(bots_out)} bots, {len(outputs)} outputs)")


if __name__ == "__main__":
    main()
