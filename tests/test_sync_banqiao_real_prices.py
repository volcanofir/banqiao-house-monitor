import csv
import datetime as dt
import io
import unittest
import zipfile
from scripts.sync_banqiao_real_prices import FIELDS, release_period, parse_archive, merge_index, reference_rows, plan_quarters, integrity_report, build_public_files, EXPORT_FIELDS

def archive(district="板橋區",duplicate=False):
    buf=io.StringIO(newline="")
    w=csv.DictWriter(buf,fieldnames=FIELDS)
    w.writeheader()
    for i in range(12):
        row={k:"" for k in FIELDS}
        row.update({"鄉鎮市區":district,"交易標的":"房地(土地+建物)","土地位置建物門牌":"新北市板橋區中山路二段1號","交易年月日":"1151101","編號":"TEST"+str(0 if duplicate else i),"建物移轉總面積平方公尺":"100","主建物面積":"80","附屬建物面積":"5","陽台面積":"2","建築完成年月":"0800101","移轉層次":"三層","總樓層數":"五層"})
        w.writerow(row)
    data=io.BytesIO()
    with zipfile.ZipFile(data,"w") as z:
        z.writestr(zipfile.ZipInfo("f_lvr_land_a.csv",date_time=(2026,12,11,0,0,0)),buf.getvalue().encode("utf-8"))
    return data.getvalue()

class SyncTest(unittest.TestCase):
    def test_period(self):
        self.assertEqual(release_period("<b>115年12月11日</b>",dt.date(2026,12,14)),"20261211")
    def test_stale(self):
        with self.assertRaises(ValueError): release_period("115年12月1日",dt.date(2026,12,14))
    def test_district(self):
        with self.assertRaises(ValueError): parse_archive(archive("中和區"),"20261211")
    def test_duplicates(self):
        with self.assertRaises(ValueError): parse_archive(archive(duplicate=True),"20261211")
    def test_reference(self):
        rows=parse_archive(archive(),"20261211")
        refs=list(reference_rows(rows))
        self.assertEqual(len(rows),12)
        self.assertEqual(refs[0],["中山路2段1號",30.25,24.2,1.5125,.605,"三層","五層",0.0,False,1991])
        first=merge_index([],rows)
        self.assertEqual(len(first),1)
        self.assertEqual(merge_index(first,rows),first)
    def test_historical_archive(self):
        self.assertEqual(len(parse_archive(archive(),"101S4")),12)
    def test_missing_quarter_priority(self):
        today=dt.date(2026,12,26)
        checks=[{"period":"115S3","checked_at":"2026-12-25T00:00:00+00:00"}]
        self.assertEqual(plan_quarters({"101S4":12,"115S3":12},checks,today),["102S1","102S2"])
    def test_daily_gap(self):
        response={"period_counts":{"115S3":12,"20261001":12,"20261021":12},"checks":[]}
        report=integrity_report(response,dt.date(2026,10,21),{})
        self.assertEqual(report["dailyPeriodsMissing"],["20261011"])
        self.assertIn("20261011",report["dailyGapsAwaitingQuarter"])
    def test_rebuild_corrected_reference(self):
        rows=parse_archive(archive(),"20261211")
        row=rows[0]
        old=list(reference_rows([row]))
        corrected={**row,"主建物面積":"81"}
        def export(r): return [r.get(k,"") for k in EXPORT_FIELDS]
        response={"road_rows":[export(corrected)],"superseded_road_rows":[export(row)],"period_counts":{"20261211":1}}
        legacy=[*old[0]];legacy[0]="萬安街123號"
        index,history=build_public_files(response,old+[legacy],{})
        self.assertNotIn(old[0],index)
        self.assertIn(legacy,index)
        self.assertIn(list(reference_rows([corrected]))[0],index)
        self.assertEqual(len(history["20261211"]),1)
        response["road_rows"].append(export(row))
        index,_=build_public_files(response,old,{})
        self.assertIn(old[0],index)
if __name__=="__main__": unittest.main()
