"""Preview-only, complete public Sinyi road search; never bypass access failures."""
import json
import requests
from sinyi_transport import request_page, BACKOFFS as PAGE_BACKOFFS
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote
from urllib.request import Request, urlopen

import monitor_pages as core
from monitor_sinyi_parallel import normalize_item, road_for_address

MODE = "official_public_next_data"
FLOOR_MODE = "sinyi_official_public_ssr"
BASE = "https://www.sinyi.com.tw/"
PAGE_SIZE = 18
MAX_PAGES = 12
# Retrying the identical public request is safe for a transient network timeout.
# Do not retry an HTTP denial, challenge, redirect mismatch, or invalid payload.
PAGE_TIMEOUTS = (25, 35, 45)


class RenderRequired(RuntimeError):
    """Public SSR explicitly says it has not completed loading."""


def read_page(path, *, pause=time.sleep):
    req = Request(BASE + path, headers={
        "User-Agent": "Mozilla/5.0 BanqiaoHouseMonitor/1.0",
        "Accept": "text/html",
        "Cache-Control": "no-cache",
    })
    label = unquote(path).split("/220-zip/", 1)[-1]
    for attempt, timeout in enumerate(PAGE_TIMEOUTS, start=1):
        print(f"Sinyi public search {label}: attempt {attempt}/{len(PAGE_TIMEOUTS)} "
              f"(timeout={timeout}s)", flush=True)
        try:
            with urlopen(req, timeout=timeout) as response:
                if response.status != 200 or unquote(response.geturl()) != unquote(BASE + path):
                    raise RuntimeError("Sinyi public search returned unexpected status or URL")
                return response.read().decode("utf-8")
        except HTTPError:
            # Explicit HTTP failures, including 403/429, require no retry or alternate route.
            raise
        except (TimeoutError, URLError) as exc:
            # urllib wraps a TCP connection timeout in URLError; a response read
            # timeout may instead be raised directly. Other faults are not retried.
            cause = exc.reason if isinstance(exc, URLError) else exc
            if not isinstance(cause, TimeoutError):
                raise
            if attempt == len(PAGE_TIMEOUTS):
                raise RuntimeError(
                    f"Sinyi public search {label}: timed out after {attempt} attempts; "
                    "preserve previous verified snapshot"
                ) from exc
            delay = PAGE_BACKOFFS[attempt - 1]
            print(f"Sinyi public search {label}: timeout; retry same URL in {delay}s",
                  flush=True)
            pause(delay)


def control_check():
    """Single same-runner HTTPS comparison. Never use this response as inventory."""
    try:
        with urlopen(Request("https://volcanofir.github.io/banqiao-house-monitor/preview/",
                             method="HEAD"), timeout=8) as response:
            return f"HTTP {response.status}"
    except HTTPError as exc:
        return f"HTTP {exc.code}"
    except OSError as exc:
        return type(getattr(exc, "reason", exc)).__name__


def pooled_page(session, path, *, pause=time.sleep, initial=False):
    html, _ = request_page(
        session, BASE + path, initial=initial, pause=pause, control=control_check,
        headers={"User-Agent": "Mozilla/5.0 BanqiaoHouseMonitor/1.0",
                 "Accept": "text/html", "Cache-Control": "no-cache"})
    return html


def parse_page(html, path, page):
    match = re.search(r'<script[^>]+id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not match:
        raise ValueError("Missing public Next.js listing state; preserve previous feed")
    payload = json.loads(match.group(1))
    if unquote(str(payload.get("query", {}).get("page", ""))) != unquote(path):
        raise ValueError("Sinyi public search route mismatch")
    reducer = payload["props"]["initialReduxState"]["buyReducer"]
    if reducer.get("houseLoading") is True:
        raise RenderRequired("Public page needs its normal rendered browser")
    if reducer.get("houseLoading") is not False or reducer.get("page") != page:
        raise ValueError("Sinyi loading state or page mismatch")
    total, rows = reducer.get("totalCnt"), reducer.get("list")
    if type(total) is not int or total < 0 or not isinstance(rows, list):
        raise ValueError("Missing public source total or rows")
    if len(rows) != min(PAGE_SIZE, max(0, total - (page - 1) * PAGE_SIZE)):
        raise ValueError("Sinyi public page row count does not match source total")
    return total, rows


def fetch_public_ssr(checked_at, get=None, pause=time.sleep):
    if get is None:
        with requests.Session() as session:
            first_page = True
            def read(path):
                nonlocal first_page
                html = pooled_page(session, path, pause=pause, initial=first_page)
                first_page = False
                return html
            return fetch_public_ssr(checked_at, get=read, pause=pause)
    results, receipts, global_ids = [], [], set()
    for road in core.WATCH_ROADS:
        keyword = road.replace("板橋區", "")
        seen, expected, matched = set(), None, 0
        for page in range(1, MAX_PAGES + 1):
            path = f"buy/list/NewTaipei-city/220-zip/{quote(keyword)}-keyword/publish-desc/{page}"
            total, rows = parse_page(get(path), path, page)
            if expected is None:
                expected = total
            if total != expected:
                raise ValueError("Sinyi public source total changed during paging")
            for row in rows:
                hid = str(row.get("houseNo") or "").strip()
                if not hid or hid in seen or row.get("isOff") is not False:
                    raise ValueError("Sinyi duplicate, missing ID, or non-active row")
                if not core.is_banqiao_address(row.get("address")):
                    raise ValueError("Sinyi public search returned out-of-district row")
                seen.add(hid)
                if road_for_address(row.get("address")) != road:
                    continue  # keyword may match promotional text, not the address
                item = normalize_item(row, checked_at)
                if not item or hid in global_ids:
                    raise ValueError("Sinyi missing fields or cross-road duplicate")
                global_ids.add(hid)
                item.update(sinyiApiSource=None, sinyiApiVerifiedAt=None,
                            sinyiSourceMode=MODE, sinyiSourceVerifiedAt=checked_at,
                            floorSourceMode=FLOOR_MODE)
                results.append(item)
                matched += 1
            pause(1)
            if len(seen) == expected:
                break
        if len(seen) != expected:
            raise ValueError("Sinyi public search incomplete")
        receipts.append(dict(road=road, allHttp200=True, sourceTotal=expected,
                             observedSearchIds=len(seen), matchedCount=matched, pages=page))
    if not results:
        raise ValueError("Sinyi all seven roads empty; preserve previous feed")
    return results, receipts

