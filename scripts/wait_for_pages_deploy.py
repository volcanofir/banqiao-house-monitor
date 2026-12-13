"""Avoid interrupting an in-flight GitHub Pages build with an automated push.

Do not alter monitored files. A bounded wait protects collection freshness if
the GitHub API is unavailable or a deployment is stalled.
"""
import json
import os
import time
import urllib.request
from datetime import datetime, timezone

ACTIVE = {"queued", "in_progress", "waiting", "pending", "requested"}
PAGES = "pages build and deployment"


def api(path, repo, token):
    request = urllib.request.Request(
        "https://api.github.com/repos/" + repo + path,
        headers={"Authorization": "Bearer " + token,
                 "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28"},
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.load(response)


def decision(runs, head, age_seconds):
    pages = [r for r in runs if r.get("name", "").lower() == PAGES]
    if any(r.get("status") in ACTIVE for r in pages):
        return "Pages deployment active"
    if not any(r.get("head_sha") == head for r in pages) and age_seconds < 60:
        return "Recent main commit; waiting for Pages trigger"
    return None


def wait_for_pages(max_seconds=180):
    repo = os.environ.get("GITHUB_REPOSITORY")
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not repo or not token:
        print("Pages guard: no CI credentials; skip outside Actions.")
        return
    deadline = time.monotonic() + max_seconds
    while True:
        try:
            head = api("/commits/main", repo, token)
            stamp = head["commit"]["committer"]["date"]
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(stamp.replace("Z", "+00:00"))).total_seconds()
            runs = api("/actions/runs?per_page=50", repo, token).get("workflow_runs", [])
            why = decision(runs, head["sha"], age)
            if not why:
                print("Pages guard: no deployment in progress; publish may proceed.")
                return
            print("Pages guard: " + why, flush=True)
        except Exception as exc:
            print("::warning::Pages guard API unavailable (" + type(exc).__name__ + "); preserving data publication.")
            return
        if time.monotonic() >= deadline:
            print("::warning::Pages guard wait limit reached; preserving data publication.")
            return
        time.sleep(min(10, max(0, deadline - time.monotonic())))


if __name__ == "__main__":
    wait_for_pages()
