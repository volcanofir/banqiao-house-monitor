"""Build the Preview Sinyi floor snapshot from the canonical filterObject API rows.

The main Sinyi monitor now obtains floor/totalfloor/community fields directly from
Sinyi's official filterObject.php response after rendered Chrome obtains short-lived
auth headers. Re-fetching unstable Next.js SSR pages is therefore unnecessary.
"""

import copy
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import track_price_changes as prices
from check_preview_source_freshness import audit_source

SOURCE = Path("docs/data/listings.json")
OUT = Path("docs/preview/scheme-a-external-enriched.json")
STATS = Path("docs/preview/sinyi-floor-enrichment.json")
PROBE = Path("docs/preview/591-offmarket-probe.json")
INDEPENDENT = Path("docs/preview/sinyi-source.json")
PREVIOUS_PREVIEW = Path("docs/preview/preview-monitor-state.json")


def _stamp(value):
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo else None
    except (TypeError, ValueError, OverflowError):
        return None


def overlay_verified_sinyi(state, snapshot, previous=None, now=None):
    """Use a newer verified observation only in Preview, never canonical history."""
    result = copy.deepcopy(state)
    now = now or datetime.now(timezone.utc)
    source = "信義房屋"
    run = (state.get("runs") or {}).get(source) or {}
    checked = _stamp(run.get("checkedAt"))
    report = audit_source(source, snapshot, now)
    if report["status"] != "ok":
        print("Sinyi independent overlay skipped:", report.get("reason"))
        return result
    stamp = snapshot["updatedAt"]
    observed_at = _stamp(stamp)
    if run.get("status") == "ok" and checked and checked >= observed_at:
        return result
    rows = snapshot["listings"]
    public = snapshot.get("captureMode") == "official_public_next_data"
    def verified_row(x):
        if public:
            return (x.get("sinyiSourceMode") == "official_public_next_data"
                    and _stamp(x.get("sinyiSourceVerifiedAt")) == observed_at
                    and x.get("floorSourceMode") == "sinyi_official_public_ssr")
        return (x.get("sinyiApiSource") == "filterObject.php"
                and _stamp(x.get("sinyiApiVerifiedAt")) == observed_at)
    if any(str(x.get("id")) != source + ":" + str(x.get("houseId") or "")
           or not x.get("houseId") or not verified_row(x)
           or x.get("sinyiIsOff") is not False for x in rows):
        print("Sinyi independent overlay skipped: invalid API identity/status")
        return result
    canonical = {x["id"]: x for x in result.get("listings", [])
                 if x.get("source") == source and x.get("id")}
    previous = previous or {}
    prev_run = (previous.get("runs") or {}).get(source) or {}
    prev_at = _stamp(prev_run.get("checkedAt"))
    history = dict(canonical)
    if prev_run.get("status") == "ok" and prev_at and prev_at <= observed_at and (not checked or prev_at > checked):
        for item in previous.get("listings", []):
            if item.get("source") == source and item.get("id"):
                history[item["id"]] = item
    current = []
    ids = {row["id"] for row in rows}
    for row in rows:
        old = history.get(row["id"], {})
        item = copy.deepcopy(old)
        # The API feed has no reliable first-publication timestamp. Do not
        # overwrite historical publish time with null or use discovery as publish time.
        item.update({k: v for k, v in row.items() if k != "postTime" or v is not None})
        item.setdefault("firstSeenAt", stamp)
        item.setdefault("newAt", None)
        item.update(active=True, removedAt=None, lastSeenAt=stamp)
        item.pop("previewSinyiUnobserved", None)
        price = prices.effective_price(item)
        old_price = prices.effective_price(old) if old else None
        if price is not None:
            item["effectivePrice"] = prices.compact_price(price)
            timeline = copy.deepcopy(old.get("priceHistory") or [])
            if not timeline and old_price is not None:
                timeline.append({"price": prices.compact_price(old_price), "at": old.get("lastSeenAt") or stamp})
            if old_price is not None and abs(round(price - old_price, 1)) >= 0.1:
                delta = round(price - old_price, 1)
                direction = "down" if delta < 0 else "up"
                amount = prices.compact_price(abs(delta))
                item.update(previousEffectivePrice=prices.compact_price(old_price),
                            priceChangeAmount=amount, priceChangeDirection=direction, priceChangedAt=stamp)
                timeline.append({"price": prices.compact_price(price), "at": stamp,
                                 "direction": direction, "change": amount})
            elif not timeline:
                timeline.append({"price": prices.compact_price(price), "at": stamp})
            item["priceHistory"] = timeline[-12:]
        current.append(item)
    for key, old in history.items():
        if key in ids:
            continue
        item = copy.deepcopy(old)
        if item.get("active", True):
            # Unobserved is not verified delisting. Retain the history and
            # deliberately leave removedAt empty so offmarket confirmation fails closed.
            item.update(active=False, removedAt=None, previewSinyiUnobserved=True)
        current.append(item)
    result["listings"] = [x for x in result.get("listings", []) if x.get("source") != source] + current
    result.setdefault("runs", {})[source] = {
        **run, "status": "ok", "checkedAt": stamp, "totalCount": len(rows),
        "mode": "official_public_next_data" if public else "official_filterObject_api_browser_auth", "newCount": 0, "removedCount": 0,
        "message": "信義獨立七路段驗證資料已匯入 Preview；未觀察不等於下架。",
    }
    result.setdefault("previewSources", {})[source] = {
        "updatedAt": stamp, "complete": True, "mode": "independent_verified_preview",
        "uniqueListingCount": len(rows), "noOffmarketDecision": True,
        "noAutomaticNewPropertyDecision": True,
    }
    assert result.get("updatedAt") == state.get("updatedAt")
    return result


def main():
    state = json.loads(SOURCE.read_text(encoding="utf-8"))
    try:
        snapshot = json.loads(INDEPENDENT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        snapshot = None
    try:
        previous = json.loads(PREVIOUS_PREVIEW.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        previous = None
    state = overlay_verified_sinyi(state, snapshot, previous)
    active_sinyi = [
        x for x in state.get("listings", [])
        if x.get("active", True) and x.get("source") == "信義房屋" and x.get("houseId")
    ]

    enriched = copy.deepcopy(state)
    applied = 0
    with_floor_value = 0
    without_floor_value = []
    missing_api_verified = []

    for item in enriched.get("listings", []):
        if not (item.get("active", True) and item.get("source") == "信義房屋" and item.get("houseId")):
            continue

        hid = str(item.get("houseId"))
        public_row = (item.get("sinyiSourceMode") == "official_public_next_data"
                      and item.get("sinyiSourceVerifiedAt")
                      and item.get("floorSourceMode") == "sinyi_official_public_ssr")
        api_row = item.get("sinyiApiSource") == "filterObject.php" and item.get("sinyiApiVerifiedAt")
        if not (public_row or api_row):
            missing_api_verified.append(hid)

        # New canonical rows already contain structured fields from filterObject.
        fl = item.get("structuredFloor")
        tf = item.get("structuredTotalFloor")
        if fl not in (None, ""):
            item["structuredFloor"] = str(fl)
        if tf not in (None, ""):
            item["structuredTotalFloor"] = str(tf)
        item["floorSourceMode"] = "sinyi_official_public_ssr" if public_row else "sinyi_official_filterObject_api"

        if item.get("floor"):
            with_floor_value += 1
        else:
            without_floor_value.append(hid)
        applied += 1

    active_ids = {str(x.get("houseId")) for x in active_sinyi}
    run = (state.get("runs") or {}).get("信義房屋") or {}
    complete = (
        applied == len(active_ids)
        and not missing_api_verified
        and all(
            x.get("floorSourceMode") in ("sinyi_official_filterObject_api", "sinyi_official_public_ssr")
            for x in enriched.get("listings", [])
            if x.get("active", True) and x.get("source") == "信義房屋" and x.get("houseId")
        )
    )

    stats = {
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "previewOnly": True,
        "source": "Sinyi official public search Next.js listing state" if run.get("mode") == "official_public_next_data" else "Sinyi official filterObject.php API via runtime browser-issued auth",
        "sourceRunMode": run.get("mode"),
        "sourceRunStatus": run.get("status"),
        "sourceRunCheckedAt": run.get("checkedAt"),
        "activeSinyiCount": len(active_ids),
        "matchedOfficialCount": applied,
        "appliedCount": applied,
        "withStructuredFloorValueCount": with_floor_value,
        "withoutStructuredFloorValueCount": len(without_floor_value),
        "withoutStructuredFloorValueIds": sorted(without_floor_value),
        "missingActiveIds": [],
        "missingApiVerifiedIds": sorted(missing_api_verified),
        "roadStatus": {},
        "complete": complete,
    }
    if not complete:
        raise RuntimeError(f"信義 filterObject API 樓層資料尚未完整轉換: {stats}")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(enriched, ensure_ascii=False, indent=2), encoding="utf-8")
    STATS.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")

    # Preview-only overlay: keep existing 591 stale-listing confirmation behavior.
    if PROBE.exists():
        try:
            subprocess.run([sys.executable, "scripts/apply_preview_591_offmarket_probe.py"], check=True)
        except subprocess.CalledProcessError:
            # A stale probe from an older source snapshot must not invalidate the
            # fresh Sinyi API/floor snapshot. The CLEAN workflow will apply a fresh
            # 591 probe when one exists for the same source timestamp.
            print("略過過期的 591 Preview probe；信義 API/floor snapshot 保持有效。")

    print(json.dumps(stats, ensure_ascii=False))


if __name__ == "__main__":
    main()
