"""Build a standalone search page from the verified MOI sales CSV. No private data or keys."""
import base64, csv, gzip, json, pathlib, sys
P = pathlib.Path
source = P(sys.argv[1])
rows = []
ids = set()
def ping(v):
    return round(float(v)*0.3025, 7) if v else None
with source.open(encoding="utf-8-sig", newline="") as f:
    for r in csv.DictReader(f):
        assert r["鄉鎮市區"] == "板橋區" and r["編號"] and r["編號"] not in ids
        ids.add(r["編號"])
        if "建物" not in r["交易標的"]:
            continue
        park = ping(r["車位移轉總面積平方公尺"] or r["車位移轉總面積(平方公尺)"])
        rows.append([r["土地位置建物門牌"],ping(r["建物移轉總面積平方公尺"]),ping(r["主建物面積"]),
                     ping(r["附屬建物面積"]),ping(r["陽台面積"]),r["移轉層次"],r["總樓層數"],
                     park,"車位" in r["交易標的"] or bool(park),r["交易年月日"],r["總價元"],
                     r["建築完成年月"],r["編號"],r["建物型態"],r["公布期別"]])
assert len(ids)==84592 and len(rows)==74908
feeds=[]
for p in ['591-preview/snapshot','preview/sinyi-source','preview/rakuya-seven-roads','preview/houseprice-seven-roads']:
    f=json.loads((P('docs')/(p+'.json')).read_text(encoding='utf-8-sig'))
    keys='houseId listingId road address title name structuredCommunity sinyiCommName communityName url price areaBuilding size mainArea attachedArea floorNumber floor structuredFloor totalFloor structuredTotalFloor hasParkingLot sourceParkingFlag parkingLotArea sourcePublishedAt postTime sourcePublishedDate active sinyiIsOff'.split()
    feeds.append(dict(updatedAt=f['updatedAt'],listings=[{k:v for k,v in x.items() if k in keys} for x in f['listings']]))
payload = base64.b64encode(gzip.compress(json.dumps([rows,feeds],ensure_ascii=False,separators=(",",":")).encode(),mtime=0)).decode()
page = P(__file__).with_name("lookup.html").read_text(encoding="utf-8")
assert page.count("__DATA__")==1
P("banqiao.html").write_text(page.replace("__DATA__",payload),encoding="utf-8")
print("Sales:",len(ids),"Building records:",len(rows))
