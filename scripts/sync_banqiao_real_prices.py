"""Sync the Ministry of Interior's current sale release. No Telegram or secrets in Git."""
import csv
import datetime as dt
import hashlib
import html
import io
import json
import os
import re
import unicodedata
import urllib.parse
import urllib.request
import zipfile
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

ANNOUNCEMENT = "https://lvr.land.moi.gov.tw/jsp/index.jsp"
ZIP_URL = "https://plvr.land.moi.gov.tw/opendata/lvr_landAcsv.zip"
INGEST = "https://ebamqlnchakpwyuxzmnk.supabase.co/functions/v1/banqiao-moi-import"
AUDIENCE = "banqiao-moi-import-v1"
INDEX = Path("docs/preview/door-areas-v2.json")
STATUS = Path("docs/preview/real-price-sync.json")
RELEASES = Path("docs/preview/real-price-releases.json")
ROADS = re.compile(r"^(三民路[12]段|中山路2段|光復街|林森街|翠華街|萬安街)")
FIELDS = (
 "鄉鎮市區","交易標的","土地位置建物門牌","土地移轉總面積平方公尺","都市土地使用分區",
 "非都市土地使用分區","非都市土地使用編定","交易年月日","交易筆棟數","移轉層次",
 "總樓層數","建物型態","主要用途","主要建材","建築完成年月","建物移轉總面積平方公尺",
 "建物現況格局-房","建物現況格局-廳","建物現況格局-衛","建物現況格局-隔間","有無管理組織",
 "總價元","單價元平方公尺","車位類別","車位移轉總面積(平方公尺)","車位總價元","備註","編號",
 "主建物面積","附屬建物面積","陽台面積","電梯","移轉編號","車位移轉總面積平方公尺"
)
OPTIONAL = {"移轉編號","車位移轉總面積平方公尺","車位移轉總面積(平方公尺)"}


def request(url, headers=None, payload=None, max_bytes=40_000_000):
    h={"User-Agent":"BanqiaoRealPriceSync/1.0","Cache-Control":"no-cache"}
    h.update(headers or {})
    with urllib.request.urlopen(urllib.request.Request(url,headers=h,data=payload),timeout=75) as r:
        result=r.read(max_bytes+1)
    if len(result)>max_bytes:
        raise ValueError("response too large")
    return result


def decode(b):
    for encoding in ("utf-8-sig","cp950","big5"):
        try:
            return b.decode(encoding)
        except UnicodeDecodeError:
            pass
    raise ValueError("unsupported official file encoding")


def release_period(page, now=None):
    now=now or dt.datetime.now(ZoneInfo("Asia/Taipei")).date()
    flat=re.sub(r"\s+","",html.unescape(re.sub(r"<[^>]+>"," ",page)))
    matches=[]
    for y,m,d in re.findall(r"(\d{3,4})年(\d{1,2})月(1|11|21)日",flat):
        y=int(y);y=y+1911 if y<1911 else y
        try: stamp=dt.date(y,int(m),int(d))
        except ValueError: continue
        if stamp<=now and (now-stamp).days<=45: matches.append(stamp)
    if not matches: raise ValueError("official current release announcement missing")
    stamp=max(matches)
    expected=dt.date(now.year,now.month,21 if now.day>=21 else 11 if now.day>=11 else 1)
    if stamp!=expected:
        raise ValueError("official release not yet confirmed for current period")
    return stamp.strftime("%Y%m%d")


def normalize_key(s):
    return unicodedata.normalize("NFKC",s or "").strip()


def parse_archive(data, period):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        candidates=[n for n in z.namelist() if n.rsplit("/",1)[-1].lower()=="f_lvr_land_a.csv"]
        if len(candidates)!=1: raise ValueError("New Taipei sale CSV missing or ambiguous")
        info=z.getinfo(candidates[0])
        if not 0<info.file_size<40_000_000: raise ValueError("invalid CSV size")
        # ZIP dates are only a secondary stale-archive check, not a release label.
        date=dt.date(*info.date_time[:3])
        expected=dt.datetime.strptime(period,"%Y%m%d").date()
        if date.year>=2020 and not -14<=(date-expected).days<=14:
            raise ValueError("ZIP member date inconsistent with announced release")
        reader=csv.DictReader(io.StringIO(decode(z.read(info)),newline=""))
        if not reader.fieldnames: raise ValueError("no CSV header")
        reader.fieldnames=[normalize_key(k) for k in reader.fieldnames]
        fieldnames=set(reader.fieldnames)
        required=set(FIELDS)-OPTIONAL
        if not required<=fieldnames or not (fieldnames&{"車位移轉總面積(平方公尺)","車位移轉總面積平方公尺"}):
            raise ValueError("official CSV schema changed: "+str(sorted(required-fieldnames)))
        rows=[];ids=set()
        for row in reader:
            if normalize_key(row.get("鄉鎮市區"))!="板橋區": continue
            if None in row or any(row.get(k) is None for k in required): raise ValueError("truncated CSV row")
            item={k:str(row.get(k) or "").strip() for k in FIELDS}
            item["公布期別"]=period
            item["鄉鎮市區"]="板橋區"
            # The DB has both official historical parking-area column spellings.
            park=item["車位移轉總面積平方公尺"] or item["車位移轉總面積(平方公尺)"]
            item["車位移轉總面積平方公尺"]=park
            if not item["編號"] or item["編號"] in ids: raise ValueError("missing or duplicate transaction ID")
            if not re.fullmatch(r"\d{7}",item["交易年月日"]): raise ValueError("invalid sale date")
            if not re.fullmatch(r"\d+(?:\.\d+)?",item["建物移轉總面積平方公尺"]): raise ValueError("invalid building area")
            ids.add(item["編號"]);rows.append(item)
        if not 10<=len(rows)<=5000: raise ValueError("unexpected Banqiao row count")
        return rows


def ping(v):
    try:
        n=Decimal(str(v or "0"))*Decimal("0.3025")
        if not n.is_finite() or n<0: raise ValueError("invalid area")
        return float(n.quantize(Decimal("0.0001")))
    except InvalidOperation as exc: raise ValueError("invalid area") from exc


def road_address(s):
    s=re.sub(r"\s+","",normalize_key(s))
    s=re.sub(r"^(新北市)?板橋區","",s)
    return s.replace("三民路一段","三民路1段").replace("三民路二段","三民路2段").replace("中山路二段","中山路2段")


def completion_year(s):
    s=normalize_key(s)
    if re.fullmatch(r"\d{7}",s):
        y=int(s[:3])+1911
        if 1900<=y<=dt.date.today().year: return y
    return None


def reference_rows(rows):
    for r in rows:
        addr=road_address(r["土地位置建物門牌"])
        if not ROADS.match(addr) or "號" not in addr or re.search(r"[~～至]",addr) or "建物" not in r["交易標的"]: continue
        total=ping(r["建物移轉總面積平方公尺"])
        if total<=0: continue
        park=ping(r["車位移轉總面積平方公尺"])
        yield [addr,total,ping(r["主建物面積"]),ping(r["附屬建物面積"]),ping(r["陽台面積"]),r["移轉層次"],r["總樓層數"],park,park>0 or "車位" in r["交易標的"],completion_year(r["建築完成年月"])]


def merge_index(existing, rows):
    # Keep every existing reference; add only public official seven-road fields.
    out=list(existing)
    def key(x):
        y=list(x);y[0]=road_address(str(y[0]));return json.dumps(y,ensure_ascii=False,separators=(",",":"))
    seen={key(x) for x in existing}
    for x in reference_rows(rows):
        k=key(x)
        if k not in seen: out.append(x);seen.add(k)
    return out


def publish_releases(rows, period):
    history=json.loads(RELEASES.read_text(encoding="utf-8")) if RELEASES.exists() else {}
    items=[]
    for r in rows:
        addr=road_address(r["土地位置建物門牌"])
        road=ROADS.match(addr)
        if not road: continue
        def number(k):
            try: return float(r[k]) if r[k] else None
            except (ValueError, TypeError): return None
        unit=number("單價元平方公尺")
        items.append({"id":r["編號"],"road":road.group(0),"address":addr,"date":r["交易年月日"],"type":r["建物型態"],"target":r["交易標的"],"floor":r["移轉層次"],"height":r["總樓層數"],"ping":ping(r["建物移轉總面積平方公尺"]),"price":number("總價元"),"unit":unit/0.3025 if unit is not None else None})
    history[period]=items
    RELEASES.write_text(json.dumps(history,ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n",encoding="utf-8")


def oidc():
    url=os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"]
    sep="&" if "?" in url else "?"
    body=request(url+sep+urllib.parse.urlencode({"audience":AUDIENCE}),{"Authorization":"Bearer "+os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"]},max_bytes=100_000)
    return json.loads(body)["value"]


def main():
    period=release_period(decode(request(ANNOUNCEMENT,max_bytes=2_000_000)))
    data=request(ZIP_URL)
    sha=hashlib.sha256(data).hexdigest()
    rows=parse_archive(data,period)
    old=json.loads(INDEX.read_text(encoding="utf-8"))
    new=merge_index(old,rows)
    response=json.loads(request(INGEST,{"Authorization":"Bearer "+oidc(),"Content-Type":"application/json"},json.dumps({"period":period,"sha":sha,"rows":rows},ensure_ascii=False).encode(),max_bytes=100_000))
    if response.get("period")!=period or response.get("received")!=len(rows):
        raise ValueError("database import verification failed")
    publish_releases(rows,period)
    if new!=old: INDEX.write_text(json.dumps(new,ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8")
    previous=json.loads(STATUS.read_text(encoding="utf-8")) if STATUS.exists() else {}
    info={"source":"內政部地政司 本期發布之不動產買賣實價登錄批次資料","sourceUrl":ZIP_URL,"period":period,"archiveSha256":sha,"received":len(rows),"referenceRows":len(new),"status":"success"}
    if any(previous.get(k)!=v for k,v in info.items()):
        info["verifiedAt"]=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        STATUS.write_text(json.dumps(info,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("Verified",period,"received",len(rows),"inserted",response.get("inserted"),"P reference rows",len(new))


if __name__=="__main__":
    main()
