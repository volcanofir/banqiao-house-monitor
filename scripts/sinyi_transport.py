"""Transport and publication safeguards for Sinyi public search pages."""
import json
import os
import tempfile
import time
from pathlib import Path
from urllib.parse import unquote

import requests

LIMITS = (8, 12, 15)
BACKOFFS = (5, 10)


def request_page(session, url, *, headers, pause, initial=False, control=None):
    """Only retry timeouts on this exact URL. One cooldown per feed startup."""
    for attempt, limit in enumerate((*LIMITS, 20), 1):
        started = time.monotonic()
        try:
            with session.get(url, headers=headers, timeout=(limit, 25),
                             allow_redirects=False) as response:
                response.raise_for_status()
                if response.status_code != 200 or unquote(response.url) != unquote(url):
                    raise RuntimeError("Unexpected Sinyi status or URL; preserve previous snapshot")
                return response.content.decode("utf-8"), attempt
        except requests.exceptions.Timeout as exc:
            connect = isinstance(exc, requests.exceptions.ConnectTimeout)
            print(f"Sinyi {type(exc).__name__} attempt={attempt} "
                  f"elapsed={time.monotonic()-started:.2f}s", flush=True)
            if attempt <= len(BACKOFFS):
                pause(BACKOFFS[attempt-1])
            elif attempt == len(LIMITS) and initial and connect:
                print("Initial connection timeout; one same-page retry in 60s", flush=True)
                pause(60)
            else:
                if control:
                    print(f"Pages control={control()}", flush=True)
                raise


def publish_verified(path, data):
    """Call after source-specific checks. Keep the previous file on any error."""
    if not data.get("listings") or data.get("failures") or data.get("complete") is False:
        raise ValueError("Refusing empty or incomplete Sinyi snapshot")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     delete=False) as out:
        tmp = Path(out.name)
        try:
            json.dump(data, out, ensure_ascii=False, indent=2, allow_nan=False)
            out.close()
            tmp.chmod(0o644)
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
