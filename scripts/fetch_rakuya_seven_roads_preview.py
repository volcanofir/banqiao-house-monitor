"""Preview-only Rakuya monitor for seven Banqiao sale roads.

Fetches all pages for each watched road from Rakuya public sale search, validates the
source-reported totals, and tracks new / removed / price-changed listings. It writes
only docs/preview/rakuya-seven-roads.json.
"""

import json
import math
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

import requests
from bs4 import BeautifulSoup

OUT = Path("docs/preview/rakuya-seven-roads.json")
RECENT_REMOVED_DAYS = 10
MAX_WORKERS = 4
DETAIL_MAX_WORKERS = 8
SOURCE_DATE_RECHECK_HOURS = 24
SOURCE_DATE_PARSER_VERSION = 2
TAIPEI = ZoneInfo("Asia/Taipei")
PUBLISH_DATE_KEYS = {"datePosted", "datePublished", "uploadDate", "publishDate", "publishedDate"}

ROADS = (
    "中山路二段",
    "三民路一段",
    "三民路二段",
    "翠華街",
    "林森街",
    "萬安街",
    "光復街",
)

BASE = "https://www.rakuya.com.tw/sell/result"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 "
        "Mobile/15E148 Safari/604.1"
    ),
    "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.7",
    "Cache-Control": "no-cache",
}


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")



def normalize_publish_date(value):
    """Normalize an exact source-provided calendar date to Taipei midnight.

    Rakuya commonly renders ROC dates such as 115/08/26.  We deliberately do
    not infer a publish date from our monitor first-seen time or from
    "N hours ago updated", because those are different concepts.
    """
    if value is None:
        return None
    raw = str(value).strip()
    m = re.search(r"(?<!\d)(\d{2,4})[./-](\d{1,2})[./-](\d{1,2})(?!\d)", raw)
    if not m:
        return None
    year, month, day = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    if year < 1911:
        year += 1911
    try:
        dt = datetime(year, month, day, tzinfo=TAIPEI)
    except ValueError:
        return None
    current_year = datetime.now(TAIPEI).year
    if dt.year < 2000 or dt.year > current_year + 1:
        return None
    return {
        "sourcePublishedDate": dt.date().isoformat(),
        "sourcePublishedAt": int(dt.timestamp()),
        "sourcePublishedRaw": m.group(0),
    }


def structured_publish_dates(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if key in PUBLISH_DATE_KEYS and isinstance(item, (str, int, float)):
                yield key, item
            yield from structured_publish_dates(item)
    elif isinstance(value, list):
        for item in value:
            yield from structured_publish_dates(item)


def extract_source_publish_date(html):
    # Rakuya's detail payload exposes the true first upload date in ordinary
    # script data (not JSON-LD). This is the canonical source for original
    # listing time. Example: object_upload_time:"2026-09-27".
    for label, pattern in (
        ("script:object_upload_time", r'object_upload_time\\?"\s*:\s*\\?"((?:20\d{2})[-./]\d{1,2}[-./]\d{1,2})'),
        ("script:priceHistorySummary.createTime", r'priceHistorySummary.*?createTime\\?"\s*:\s*\\?"((?:20\d{2})[-./]\d{1,2}[-./]\d{1,2})'),
    ):
        m = re.search(pattern, html or "", re.S)
        if m:
            parsed = normalize_publish_date(m.group(1))
            if parsed:
                parsed["sourcePublishedEvidence"] = label
                return parsed

    soup = BeautifulSoup(html, "html.parser")

    # Prefer machine-readable publication fields when Rakuya exposes them.
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        body = script.string or script.get_text() or ""
        if not body.strip():
            continue
        try:
            payload = json.loads(body)
        except Exception:
            continue
        for key, value in structured_publish_dates(payload):
            parsed = normalize_publish_date(value)
            if parsed:
                parsed["sourcePublishedEvidence"] = f"jsonld:{key}"
                return parsed

    # Rakuya detail pages may render an explicit 刊登日期 / 上架日期 in visible text.
    # Only an exact date is accepted. Relative "更新" text is never used here.
    text = " ".join(soup.stripped_strings)
    m = re.search(
        r"(?:刊登日期|上架日期)\s*[:：]?\s*((?:\d{2,4})[./-]\d{1,2}[./-]\d{1,2})",
        text,
    )
    if m:
        parsed = normalize_publish_date(m.group(1))
        if parsed:
            parsed["sourcePublishedEvidence"] = "detail-visible-date"
            return parsed
    return None


def fetch_source_publish_date(row):
    hid = str(row.get("listingId") or "")
    url = row.get("url")
    if not hid or not url:
        return hid, None, "missing-url"
    try:
        r = requests.get(url, headers=HEADERS, timeout=25)
        r.raise_for_status()
        parsed = extract_source_publish_date(r.text)
        return hid, parsed, None if parsed else "exact-date-not-exposed"
    except Exception as exc:
        return hid, None, f"{type(exc).__name__}: {exc}"


def reuse_source_publish_date(row, old, checked_at):
    if not old:
        return False
    if old.get("sourcePublishedAtType") == "rakuyaListingDate" and old.get("sourcePublishedAt"):
        for key in (
            "sourcePublishedDate",
            "sourcePublishedAt",
            "sourcePublishedAtType",
            "sourcePublishedRaw",
            "sourcePublishedEvidence",
            "sourcePublishedCheckedAt",
            "sourcePublishedParserVersion",
        ):
            row[key] = old.get(key)
        return True

    if (
        old.get("sourcePublishedAtType") == "rakuyaListingDateUnavailable"
        and old.get("sourcePublishedParserVersion") == SOURCE_DATE_PARSER_VERSION
    ):
        last_checked = stamp(old.get("sourcePublishedCheckedAt"))
        now_checked = stamp(checked_at)
        if last_checked and now_checked:
            age_hours = (now_checked - last_checked).total_seconds() / 3600
            if 0 <= age_hours < SOURCE_DATE_RECHECK_HOURS:
                row["sourcePublishedDate"] = None
                row["sourcePublishedAt"] = None
                row["sourcePublishedAtType"] = "rakuyaListingDateUnavailable"
                row["sourcePublishedRaw"] = None
                row["sourcePublishedEvidence"] = old.get("sourcePublishedEvidence")
                row["sourcePublishedCheckedAt"] = old.get("sourcePublishedCheckedAt")
                row["sourcePublishedParserVersion"] = SOURCE_DATE_PARSER_VERSION
                return True
    return False


def enrich_source_publish_dates(current_by_id, prev_rows, checked_at):
    to_fetch = []
    reused = 0
    for hid, row in current_by_id.items():
        if reuse_source_publish_date(row, prev_rows.get(hid), checked_at):
            reused += 1
            continue
        to_fetch.append(row)

    failures = {}
    if to_fetch:
        with ThreadPoolExecutor(max_workers=DETAIL_MAX_WORKERS) as pool:
            futures = {pool.submit(fetch_source_publish_date, row): row for row in to_fetch}
            for future in as_completed(futures):
                row = futures[future]
                hid, parsed, error = future.result()
                row["sourcePublishedCheckedAt"] = checked_at
                row["sourcePublishedParserVersion"] = SOURCE_DATE_PARSER_VERSION
                if parsed:
                    row.update(parsed)
                    row["sourcePublishedAtType"] = "rakuyaListingDate"
                else:
                    row["sourcePublishedDate"] = None
                    row["sourcePublishedAt"] = None
                    row["sourcePublishedAtType"] = "rakuyaListingDateUnavailable"
                    row["sourcePublishedRaw"] = None
                    row["sourcePublishedEvidence"] = error or "exact-date-not-exposed"
                    failures[hid] = row["sourcePublishedEvidence"]

    available = sum(
        1 for row in current_by_id.values()
        if row.get("sourcePublishedAtType") == "rakuyaListingDate" and row.get("sourcePublishedAt")
    )
    unavailable = len(current_by_id) - available
    return {
        "availableCount": available,
        "unavailableCount": unavailable,
        "reusedCount": reused,
        "fetchedCount": len(to_fetch),
        "failedCount": len(failures),
        "noFirstSeenFallback": True,
        "parserVersion": SOURCE_DATE_PARSER_VERSION,
        "sampleFailures": [
            {"listingId": hid, "reason": reason}
            for hid, reason in list(failures.items())[:10]
        ],
    }


def search_url(road, page):
    return (
        f"{BASE}?zipcode=220&search=route&landmark={quote(road)}"
        f"&page={int(page)}"
    )


def parse_script_object(soup, name):
    """Read only the exact named public SSR object, never a similarly named key."""
    pattern = re.compile(r"window\." + re.escape(name) + r"\s*=\s*")
    for script in soup.find_all("script"):
        body = script.string or script.get_text() or ""
        match = pattern.search(body)
        if match:
            value, _ = json.JSONDecoder().raw_decode(body[match.end():])
            if not isinstance(value, dict):
                raise RuntimeError(f"window.{name} is not an object")
            return value
    return None


def strict_count(value, label):
    if isinstance(value, bool) or not (
        isinstance(value, int) or isinstance(value, str) and value.isdecimal()
    ):
        raise RuntimeError(f"Rakuya missing or invalid {label}: {value!r}")
    value = int(value)
    if value < 0:
        raise RuntimeError(f"Rakuya negative {label}: {value}")
    return value


def parse_sell_search(soup):
    meta = parse_script_object(soup, "sellSearch")
    if meta is None:
        raise RuntimeError("window.sellSearch metadata missing")
    new = parse_script_object(soup, "sellSearchListData")
    if new is not None:
        initial = new.get("initialList")
        if not isinstance(initial, dict) or not isinstance(initial.get("items"), list):
            raise RuntimeError("Rakuya initialList/items missing")
        pagination = initial.get("pagination")
        if not isinstance(pagination, dict):
            raise RuntimeError("Rakuya initialList.pagination missing")
        if strict_count(meta.get("count"), "sellSearch.count") != strict_count(pagination.get("total"), "total"):
            raise RuntimeError("Rakuya search count disagrees with initialList pagination")
        ids = [str(row.get("ehid") or "") if isinstance(row, dict) else "" for row in initial["items"]]
        if not all(ids) or len(ids) != len(set(ids)):
            raise RuntimeError("Rakuya initialList has missing or duplicate listing IDs")
        return {**meta, "pagination": pagination, "structuredIds": ids, "structuredRows": dict(zip(ids, initial["items"]))}
    if not isinstance(meta.get("pagination"), dict):
        raise RuntimeError("Rakuya pagination missing; not zero inventory")
    return meta


def validate_page_metadata(meta, road, page):
    condition = meta.get("condition")
    if isinstance(condition, dict):
        if condition.get("search") not in (None, "", "route") or condition.get("landmark") not in (None, "", road):
            raise RuntimeError(f"{road}: response applied a different search")
        zipcodes = condition.get("zipcode")
        if zipcodes is not None and "220" not in [str(z) for z in (zipcodes if isinstance(zipcodes, list) else [zipcodes])]:
            raise RuntimeError(f"{road}: response is outside Banqiao")
    p = meta["pagination"]
    total = strict_count(p.get("total"), "total")
    count = strict_count(p.get("pageCount"), "pageCount")
    size = strict_count(p.get("pageSize"), "pageSize")
    current = strict_count(p.get("currentPage"), "currentPage")
    if current != page and not (total == 0 and count == 0 and page == 1 and current == 0):
        raise RuntimeError(f"{road}: requested page {page}, got {current}")
    if total and (not size or count != math.ceil(total / size)):
        raise RuntimeError(f"{road}: inconsistent pagination {p}")
    if not total and count not in (0, 1):
        raise RuntimeError(f"{road}: inconsistent empty pagination {p}")
    return total, count, size

def parse_item_list(soup):
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        body = script.string or script.get_text() or ""
        if not body.strip():
            continue
        try:
            payload = json.loads(body)
        except Exception:
            continue
        nodes = []
        if isinstance(payload, dict):
            nodes = payload.get("@graph") or [payload]
        elif isinstance(payload, list):
            nodes = payload
        for node in nodes:
            if not isinstance(node, dict):
                continue
            if node.get("@type") == "ItemList":
                rows = node.get("itemListElement") or []
                return rows if isinstance(rows, list) else []
    raise RuntimeError("Rakuya JSON-LD ItemList missing")


def clean_url(url):
    if not url:
        return None
    return re.sub(r"([?&])from=[^&]+&?", lambda m: "?" if m.group(1) == "?" else "", str(url)).rstrip("?&")


def listing_id(url):
    try:
        q = parse_qs(urlparse(str(url)).query)
        ehid = (q.get("ehid") or [None])[0]
        if ehid:
            return str(ehid)
    except Exception:
        pass
    return str(url or "")


def card_text_for_id(soup, hid):
    if not hid:
        return ""
    for a in soup.find_all("a", href=True):
        if f"ehid={hid}" not in str(a.get("href") or ""):
            continue
        text = " ".join(a.stripped_strings)
        if len(text) >= 20:
            return text
    return ""


def number_from(pattern, text):
    m = re.search(pattern, text or "")
    if not m:
        return None
    try:
        return float(m.group(1))
    except Exception:
        return None


def text_from(pattern, text):
    m = re.search(pattern, text or "")
    return m.group(1).strip() if m else None


def parse_product(entry, soup, road):
    product = entry.get("item") if isinstance(entry, dict) else None
    if not isinstance(product, dict):
        return None

    url = clean_url(product.get("url"))
    hid = listing_id(url)
    if not hid:
        return None

    offers = product.get("offers") or {}
    offered = offers.get("itemOffered") or {}
    floor_size = offered.get("floorSize") or {}
    addr = offered.get("address") or {}
    card = card_text_for_id(soup, hid)

    price_twd = offers.get("price")
    price_wan = None
    try:
        price_wan = round(float(price_twd) / 10000, 2)
        if float(price_wan).is_integer():
            price_wan = int(price_wan)
    except Exception:
        price_wan = None

    area = floor_size.get("value")
    try:
        area = float(area) if area is not None else None
        if area is not None and area.is_integer():
            area = int(area)
    except Exception:
        area = None

    bedrooms = offered.get("numberOfBedrooms")
    bathrooms = offered.get("numberOfBathroomsTotal")
    layout = None
    if bedrooms is not None or bathrooms is not None:
        bits = []
        if bedrooms is not None:
            bits.append(f"{bedrooms}房")
        if bathrooms is not None:
            bits.append(f"{bathrooms}衛")
        layout = "".join(bits)

    return {
        "listingId": hid,
        "road": road,
        "name": str(product.get("name") or "").strip(),
        "url": url,
        "price": price_wan,
        "areaBuilding": area,
        "layout": layout,
        "floor": text_from(r"((?:B?\d+(?:-\d+)?|B\d+)\/\d+樓)", card),
        "age": text_from(r"(\d+(?:\.\d+)?年|不詳)", card),
        "mainArea": number_from(r"主建\s*([\d.]+)坪", card),
        "unitPrice": number_from(r"([\d.]+)萬\/坪", card),
        "sourceUpdateText": text_from(r"(\d+(?:分鐘|小時|天|個月)前更新)", card),
        "sourceNewLabel": "新上架" in card,
        "addressRegion": str(addr.get("addressRegion") or "板橋區"),
        "addressLocality": str(addr.get("addressLocality") or "新北市"),
        "sourceCardText": card,
    }


def apply_structured_fields(row, item):
    """New public SSR cards no longer expose the full floor/area in anchor text."""
    if not item:
        return row
    # The caller has cross-checked page IDs against JSON-LD. Check numeric
    # identity too before enriching; never overwrite a conflicting base row.
    for source, target in (("price", "price"), ("totalsize", "areaBuilding")):
        value = item.get(source)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and row.get(target) is not None:
            if abs(float(value) - float(row[target])) > 0.01:
                raise RuntimeError(f"Rakuya structured {source} conflicts with JSON-LD")
    for source, target in (("floor", "floor"), ("hage", "age"), ("layout", "layout")):
        value = item.get(source)
        if isinstance(value, str) and value.strip():
            row[target] = value.strip()
    for source, target in (("mainsize", "mainArea"), ("unitPrice", "unitPrice")):
        value = item.get(source)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0:
            row[target] = value
    if isinstance(item.get("isNew"), bool):
        row["sourceNewLabel"] = item["isNew"]
    return row


def fetch_road(road):
    session = requests.Session()
    first_url = search_url(road, 1)
    r = session.get(first_url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    meta = parse_sell_search(soup)
    total, page_count, page_size = validate_page_metadata(meta, road, 1)
    # Even explicit zero must have a verified empty listing payload.
    if total == 0:
        if "structuredIds" in meta:
            if meta["structuredIds"]:
                raise RuntimeError(f"{road}: zero count with listing rows")
        elif parse_item_list(soup):
            raise RuntimeError(f"{road}: zero count with listing rows")
        return {"road": road, "sourceTotal": 0, "pageCount": page_count,
                "pageSize": page_size, "pages": [], "listings": []}

    pages = []
    rows = []
    seen = set()

    for page in range(1, page_count + 1):
        if page == 1:
            page_soup, page_meta, page_url = soup, meta, r.url
        else:
            page_url = search_url(road, page)
            rr = session.get(page_url, headers=HEADERS, timeout=30)
            rr.raise_for_status()
            page_soup = BeautifulSoup(rr.text, "html.parser")
            page_meta = parse_sell_search(page_soup)
        page_total, page_pages, page_per = validate_page_metadata(page_meta, road, page)
        if (page_total, page_pages, page_per) != (total, page_count, page_size):
            raise RuntimeError(f"{road}: pagination changed during crawl")
        entries = parse_item_list(page_soup)
        expected = min(page_size, total - (page - 1) * page_size)
        if len(entries) != expected:
            raise RuntimeError(f"{road}: page {page} expected {expected} items, got {len(entries)}")
        if "structuredIds" in page_meta:
            ld_ids = [listing_id(clean_url((entry.get("item") or {}).get("url"))) for entry in entries]
            if len(ld_ids) != len(set(ld_ids)) or set(ld_ids) != set(page_meta["structuredIds"]):
                raise RuntimeError(f"{road}: page {page} SSR and JSON-LD listing IDs disagree")
        parsed = 0
        for entry in entries:
            row = parse_product(entry, page_soup, road)
            if not row:
                continue
            hid = row["listingId"]
            apply_structured_fields(row, (page_meta.get("structuredRows") or {}).get(hid))
            if hid in seen:
                continue
            seen.add(hid)
            rows.append(row)
            parsed += 1
        pages.append({
            "page": page,
            "url": page_url,
            "sourceItems": len(entries),
            "addedUnique": parsed,
            "uniqueTotal": len(seen),
        })

    if len(rows) != total:
        raise RuntimeError(
            f"{road}: incomplete crawl, source total={total}, unique parsed={len(rows)}, pages={pages}"
        )

    return {
        "road": road,
        "sourceTotal": total,
        "pageCount": page_count,
        "pageSize": page_size,
        "pages": pages,
        "listings": rows,
    }


def stamp(value):
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc)
    except Exception:
        return None


def main():
    checked_at = now_iso()
    previous = {}
    if OUT.exists():
        try:
            previous = json.loads(OUT.read_text(encoding="utf-8"))
        except Exception:
            previous = {}

    prev_rows = {
        str(x.get("listingId")): x
        for x in (previous.get("listings") or [])
        if x.get("listingId")
    }
    baseline = not bool(prev_rows)

    results = {}
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(fetch_road, road): road for road in ROADS}
        for future in as_completed(futures):
            road = futures[future]
            results[road] = future.result()

    current_by_id = {}
    road_counts = []
    for road in ROADS:
        result = results[road]
        road_counts.append({
            "road": road,
            "count": result["sourceTotal"],
            "pages": result["pageCount"],
        })
        for row in result["listings"]:
            hid = row["listingId"]
            if hid not in current_by_id:
                current_by_id[hid] = row
                current_by_id[hid]["roads"] = [road]
            elif road not in current_by_id[hid]["roads"]:
                current_by_id[hid]["roads"].append(road)

    if prev_rows and not current_by_id:
        raise RuntimeError("Rakuya all monitored roads empty; preserve previous verified snapshot")

    source_publish_summary = enrich_source_publish_dates(current_by_id, prev_rows, checked_at)

    listings = []
    new_ids = []
    price_changes = []
    for hid, row in current_by_id.items():
        old = prev_rows.get(hid)
        row["firstSeenAt"] = (old or {}).get("firstSeenAt") or checked_at
        row["lastSeenAt"] = checked_at
        row["newAt"] = None
        row["priceHistory"] = list((old or {}).get("priceHistory") or [])
        if not row["priceHistory"] and row.get("price") is not None:
            row["priceHistory"] = [{"at": row["firstSeenAt"], "price": row["price"]}]

        if old is None and not baseline:
            row["newAt"] = checked_at
            new_ids.append(hid)

        old_price = (old or {}).get("price")
        if old is not None and row.get("price") is not None and old_price is not None and float(row["price"]) != float(old_price):
            change = {"listingId": hid, "from": old_price, "to": row["price"], "at": checked_at}
            row["priceHistory"].append({"at": checked_at, "price": row["price"]})
            row["priceChange"] = change
            price_changes.append(change)
        else:
            row["priceChange"] = None
        listings.append(row)

    current_ids = set(current_by_id)
    newly_removed = []
    if not baseline:
        for hid, old in prev_rows.items():
            if hid in current_ids:
                continue
            gone = dict(old)
            gone["active"] = False
            gone["removedAt"] = checked_at
            newly_removed.append(gone)

    retained_removed = []
    now_dt = stamp(checked_at)
    cutoff_seconds = RECENT_REMOVED_DAYS * 86400
    for old in (previous.get("recentRemoved") or []):
        hid = str(old.get("listingId") or "")
        if hid in current_ids:
            continue
        removed_dt = stamp(old.get("removedAt"))
        if now_dt and removed_dt and 0 <= (now_dt - removed_dt).total_seconds() <= cutoff_seconds:
            retained_removed.append(old)

    removed_map = {str(x.get("listingId")): x for x in retained_removed if x.get("listingId")}
    for row in newly_removed:
        removed_map[str(row["listingId"])] = row
    recent_removed = list(removed_map.values())

    listings.sort(key=lambda x: (ROADS.index(x["road"]) if x.get("road") in ROADS else 999, x.get("name") or ""))

    placement_count = sum(x["count"] for x in road_counts)
    payload = {
        "source": "樂屋網",
        "updatedAt": checked_at,
        "baseline": baseline,
        "baselineAt": previous.get("baselineAt") or checked_at,
        "roads": list(ROADS),
        "roadCounts": road_counts,
        "placementCount": placement_count,
        "uniqueListingCount": len(listings),
        "overlapCount": max(0, placement_count - len(listings)),
        "recentRemovedRetentionDays": RECENT_REMOVED_DAYS,
        "complete": True,
        "sourcePublishedAtSummary": source_publish_summary,
        "changes": {
            "newCount": len(new_ids),
            "newIds": sorted(new_ids),
            "priceChangeCount": len(price_changes),
            "priceChanges": price_changes,
            "removedCount": len(newly_removed),
            "removedIds": sorted(str(x.get("listingId")) for x in newly_removed if x.get("listingId")),
            "currentChangeCount": len(new_ids) + len(price_changes) + len(newly_removed),
        },
        "listings": listings,
        "recentRemoved": recent_removed,
        "roadDiagnostics": {road: results[road]["pages"] for road in ROADS},
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({
        "complete": True,
        "roads": road_counts,
        "placementCount": placement_count,
        "uniqueListingCount": len(listings),
        "overlapCount": payload["overlapCount"],
        "baseline": baseline,
        "sourcePublishedAtSummary": source_publish_summary,
        "changes": payload["changes"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
