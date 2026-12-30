import json, time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
import requests
from bs4 import BeautifulSoup

OUT = Path("docs/company/sinyi-banqiao-stores.json")
MAX_PAGES = 30
RECENT_REMOVED_DAYS = 10
RECENT_NEW_DAYS = 10
STORES = [
    ("R420","板橋中山店"),("R340","板橋中正店"),("R574","板橋亞東店"),("R471","板橋府中店"),
    ("R688","板橋重慶店"),("R120","板橋店"),("R820","新埔捷運店"),("R502","板橋江翠店"),
    ("R683","板橋新海店"),("R550","板新捷運店"),("R834","新埔新站店"),("R647","新板特區店"),
    ("RJ61","江翠重劃店"),("RJ13","華江重劃店"),("R951","樹林溪洲店"),("R833","江翠雙十店"),
]
HEADERS = {
    "User-Agent":"Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile Safari/604.1",
    "Accept-Language":"zh-TW,zh;q=0.9",
    "Referer":"https://www.sinyi.com.tw/",
}

def store_url(code,name):
    return f"https://www.sinyi.com.tw/buy/list/{code}-{quote(name)}-store"

def number(value):
    try:
        n=float(value)
        return int(n) if n.is_integer() else n
    except Exception:
        return None

def get_page(session,url):
    for i,limit in enumerate((8,12,15)):
        try:
            with session.get(url,headers=HEADERS,timeout=(limit,25),allow_redirects=False) as r:
                r.raise_for_status()
                if r.status_code!=200:
                    raise RuntimeError(f"unexpected HTTP {r.status_code}")
                return r.text,i+1
        except requests.exceptions.Timeout as exc:
            print(f"Sinyi {type(exc).__name__}, attempt {i+1}/3",flush=True)
            if i==2:
                raise
            time.sleep((5,10)[i])

def fetch_store(code,name,session):
    seen=set(); rows_all=[]; pages=[]; total=None; attempt=1
    for page in range(1,MAX_PAGES+1):
        url=f"{store_url(code,name)}/publish-desc/{page}"
        html,tries=get_page(session,url)
        attempt=max(attempt,tries)
        tag=BeautifulSoup(html,"html.parser").find("script",id="__NEXT_DATA__")
        if not tag or not tag.string:
            raise RuntimeError("__NEXT_DATA__ missing")
        reducer=json.loads(tag.string)["props"]["initialReduxState"]["buyReducer"]
        page_rows=reducer["list"]
        count=int(reducer["totalCnt"])
        if reducer.get("houseLoading") or not isinstance(page_rows,list) or count<=0:
            raise RuntimeError("empty or unfinished store, retain previous data")
        if total is None:
            total=count
        if count!=total or not page_rows:
            raise RuntimeError("store changed or incomplete during pagination")
        for item in page_rows:
            hid=str(item.get("houseNo") or "").strip()
            if not hid or hid in seen or item.get("isOff") is True:
                raise RuntimeError("invalid, duplicate or inactive listing")
            seen.add(hid)
            rows_all.append(item)
        pages.append({"page":page,"parsed":len(page_rows),"added":len(page_rows),"uniqueTotal":len(seen)})
        if len(seen)>=total:
            break
    if len(seen)!=total:
        raise RuntimeError(f"incomplete {len(seen)}/{total}")
    return rows_all,total,pages,attempt

def parse_dt(value):
    try:
        return datetime.fromisoformat(str(value).replace("Z","+00:00")).astimezone(timezone.utc)
    except Exception:
        return None

def main():
    with requests.Session() as session:
        collect(session)

def collect(session):
    updated=datetime.now(timezone.utc).isoformat(timespec="seconds")
    previous={}
    if OUT.exists():
        try:
            previous=json.loads(OUT.read_text(encoding="utf-8"))
        except Exception:
            previous={}
    prev_listings={str(x.get("id")):x for x in (previous.get("listings") or []) if x.get("id")}
    prev_removed={str(x.get("id")):x for x in (previous.get("recentRemoved") or []) if x.get("id")}
    prev_new={str(x.get("id")):x for x in (previous.get("recentNew") or []) if x.get("id")}
    stores=[]; listings=[]; failures=[]
    for code,name in STORES:
        try:
            raw,total,pages,attempt=fetch_store(code,name,session)
            for item in raw:
                hid=str(item.get("houseNo") or "").strip()
                ident=f"{code}:{hid}"
                old=prev_listings.get(ident) or {}
                listings.append({
                    "id":ident,
                    "storeCode":code,
                    "storeName":name,
                    "houseNo":hid,
                    "name":str(item.get("name") or "").strip(),
                    "address":str(item.get("address") or "").strip(),
                    "price":number(item.get("totalPrice")),
                    "areaBuilding":number(item.get("areaBuilding")),
                    "layout":item.get("layout") or item.get("totalLayout"),
                    "floor":item.get("floor"),
                    "totalfloor":item.get("totalfloor"),
                    "age":item.get("age"),
                    "community":item.get("commName"),
                    "firstDisplay":item.get("firstDisplay") or old.get("firstDisplay"),
                    "firstSeenAt":old.get("firstSeenAt") or old.get("lastSeenAt") or previous.get("updatedAt") or updated,
                    "lastSeenAt":updated,
                    "url":f"https://www.sinyi.com.tw/buy/house/{quote(hid)}?breadcrumb=list",
                })
            stores.append({
                "storeCode":code,"storeName":name,"status":"ok",
                "totalCount":total,"sourceTotalCount":total,
                "sourceUrl":store_url(code,name),
                "branchUrl":f"https://www.sinyi.com.tw/branch/{code}-store",
                "pages":pages,"attempt":attempt,
            })
            print(code,name,total)
        except Exception as exc:
            raise RuntimeError(f"{code} {name}: {exc}; previous snapshot retained") from exc

    if len(stores)!=16 or not listings:
        raise RuntimeError("Incomplete store coverage")
    # Only a complete successful 16-store crawl is allowed to create
    # new/removal events. This prevents transient crawl failures from becoming
    # false market changes.
    current_ids={str(x.get("id")) for x in listings if x.get("id")}
    current_by_id={str(x.get("id")):x for x in listings if x.get("id")}

    newly_added=[]
    if not failures and prev_listings:
        for ident,row in current_by_id.items():
            if ident in prev_listings:
                continue
            fresh=dict(row)
            fresh["newAt"]=updated
            newly_added.append(fresh)

    newly_removed=[]
    if not failures and prev_listings:
        for ident,old in prev_listings.items():
            if ident in current_ids:
                continue
            gone=dict(old)
            gone["active"]=False
            gone["removedAt"]=updated
            newly_removed.append(gone)

    now_dt=parse_dt(updated)
    retained_removed={}
    for ident,old in prev_removed.items():
        if ident in current_ids:
            continue
        removed_dt=parse_dt(old.get("removedAt"))
        if now_dt and removed_dt and 0 <= (now_dt-removed_dt).total_seconds() <= RECENT_REMOVED_DAYS*86400:
            retained_removed[ident]=old
    for row in newly_removed:
        retained_removed[str(row.get("id"))]=row
    recent_removed=list(retained_removed.values())

    # Keep only currently-active new listings inside the 10-day window.
    # If a new listing is later removed it disappears from recentNew and is
    # represented only in recentRemoved, avoiding duplicate change signals.
    retained_new={}
    for ident,old in prev_new.items():
        if ident not in current_ids:
            continue
        new_dt=parse_dt(old.get("newAt"))
        if now_dt and new_dt and 0 <= (now_dt-new_dt).total_seconds() <= RECENT_NEW_DAYS*86400:
            latest=dict(current_by_id[ident])
            latest["newAt"]=old.get("newAt")
            retained_new[ident]=latest
    for row in newly_added:
        ident=str(row.get("id"))
        retained_new[ident]=row
    recent_new=list(retained_new.values())

    recent_by_store={}
    new_removed_by_store={}
    recent_new_by_store={}
    newly_added_by_store={}
    for row in recent_removed:
        code=str(row.get("storeCode") or "")
        recent_by_store[code]=recent_by_store.get(code,0)+1
    for row in newly_removed:
        code=str(row.get("storeCode") or "")
        new_removed_by_store[code]=new_removed_by_store.get(code,0)+1
    for row in recent_new:
        code=str(row.get("storeCode") or "")
        recent_new_by_store[code]=recent_new_by_store.get(code,0)+1
    for row in newly_added:
        code=str(row.get("storeCode") or "")
        newly_added_by_store[code]=newly_added_by_store.get(code,0)+1
    for store in stores:
        code=str(store.get("storeCode") or "")
        store["recentNewCount"]=recent_new_by_store.get(code,0)
        store["newlyAddedCount"]=newly_added_by_store.get(code,0)
        store["recentRemovedCount"]=recent_by_store.get(code,0)
        store["newlyRemovedCount"]=new_removed_by_store.get(code,0)

    payload={
        "source":"信義房屋",
        "scope":"user_selected_16_banqiao_stores",
        "updatedAt":updated,
        "storeCount":16,
        "healthyStoreCount":sum(x["status"]=="ok" for x in stores),
        "totalStoreListings":len(listings),
        "uniquePropertyCount":len({x["houseNo"] for x in listings}),
        "recentNewRetentionDays":RECENT_NEW_DAYS,
        "recentNewCount":len(recent_new),
        "newlyAddedCount":len(newly_added),
        "recentRemovedRetentionDays":RECENT_REMOVED_DAYS,
        "recentRemovedCount":len(recent_removed),
        "newlyRemovedCount":len(newly_removed),
        "stores":stores,
        "failures":failures,
        "listings":listings,
        "recentNew":recent_new,
        "recentRemoved":recent_removed,
    }
    OUT.parent.mkdir(parents=True,exist_ok=True)
    tmp=OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding="utf-8")
    tmp.replace(OUT)

if __name__=="__main__":
    main()
