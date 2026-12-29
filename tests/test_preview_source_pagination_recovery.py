"""Regression fixtures: public Rakuya schema migration and 591 changing totals."""
import asyncio
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fetch_rakuya_seven_roads_preview as r
import monitor_591_web_fallback as h

ROAD = "中山路二段"


def listing(hid):
    return {"ehid": hid, "floor": "3/4樓", "mainsize": 16.34,
            "totalsize": 20.27, "price": 1080, "layout": "2房1廳1衛"}


def page(total, page_count, size, current, ids, *, new=True, count=None):
    p = dict(total=total, pageCount=page_count, pageSize=size, currentPage=current)
    meta = {"condition": {"zipcode": ["220"], "search": "route", "landmark": ROAD}}
    if new:
        meta["count"] = total if count is None else count
        script = '<script>window.sellSearchListData = '+json.dumps({"initialList":{"pagination":p,"items":[listing(x) for x in ids]}})+';</script>'
    else:
        meta["pagination"] = p
        script = ''
    ld = {"@type": "ItemList", "itemListElement": [
        {"item": {"url": "https://www.rakuya.com.tw/sell_item/info?ehid="+x,
        "offers": {"price":10800000, "itemOffered":{"floorSize":{"value":20.27}}}}}
        for x in ids]}
    return '<script>window.sellSearch = '+json.dumps(meta)+';</script>'+script+'<script type="application/ld+json">'+json.dumps(ld)+'</script>'


class FakeResponse:
    def __init__(self, html):
        self.text = html
        self.url = "https://www.rakuya.com.tw/sell/result"
    def raise_for_status(self):
        pass


class RakuyaTests(unittest.TestCase):
    def run_road(self, *pages):
        with patch.object(r.requests, "Session") as session:
            session.return_value.get.side_effect = [FakeResponse(x) for x in pages]
            return r.fetch_road(ROAD)

    def test_new_schema_all_pages_and_structured_fields(self):
        result = self.run_road(page(3,2,2,1,["a","b"]),page(3,2,2,2,["c"]))
        self.assertEqual(result["sourceTotal"], 3)
        self.assertEqual(len(result["listings"]),3)
        self.assertEqual(result["listings"][0]["floor"],"3/4樓")
        self.assertEqual(result["listings"][0]["mainArea"],16.34)

    def test_prior_schema(self):
        result = self.run_road(page(1,1,19,1,["a"],new=False))
        self.assertEqual(result["sourceTotal"],1)

    def test_explicit_empty(self):
        self.assertEqual(self.run_road(page(0,0,19,0,[]))["sourceTotal"],0)

    def test_missing_pagination_not_empty(self):
        with self.assertRaisesRegex(RuntimeError,"pagination missing"):
            self.run_road('<script>window.sellSearch = {"count":0};</script>')

    def test_disagreeing_counts(self):
        with self.assertRaisesRegex(RuntimeError,"disagrees"):
            self.run_road(page(1,1,19,1,["a"],count=0))

    def test_duplicate_across_pages_rejected(self):
        with self.assertRaisesRegex(RuntimeError,"incomplete crawl"):
            self.run_road(page(2,2,1,1,["a"]),page(2,2,1,2,["a"]))

    def test_wrong_page_rejected(self):
        with self.assertRaisesRegex(RuntimeError,"requested page"):
            self.run_road(page(2,2,1,1,["a"]),page(2,2,1,1,["a"]))

    def test_drift_rejected(self):
        with self.assertRaisesRegex(RuntimeError,"pagination changed"):
            self.run_road(page(2,2,1,1,["a"]),page(3,3,1,2,["b"]))

    def test_disagreeing_ids_rejected(self):
        html = page(1,1,1,1,["a"]).replace("ehid=a","ehid=b")
        with self.assertRaisesRegex(RuntimeError,"IDs disagree"):
            self.run_road(html)


class Request:
    def __init__(self, pages):
        self.pages=iter(pages)
        self.offsets=[]
    async def get(self,url,**kwargs):
        self.offsets.append(int(parse_qs(urlparse(url).query)["firstRow"][0]))
        total,ids=next(self.pages)
        async def payload():
            return {"status":1,"data":{"total":total,"house_list":[{"id":x} for x in ids]}}
        return SimpleNamespace(status=200,json=payload)


class Web591Tests(unittest.IsolatedAsyncioTestCase):
    async def test_drift_restarts_and_discards_partial_first_scan(self):
        req=Request([(31,["old"]*30),(32,["drift"]*2),
                     (31,[str(x) for x in range(30)]),(31,["last"])])
        with patch.object(h,"filter_monitored_roads",side_effect=lambda items:items),patch.object(h.asyncio,"sleep",return_value=None):
            rows,ok,_,logs=await h.fetch_consistent_web_sale(SimpleNamespace(request=req),[])
        self.assertTrue(ok)
        self.assertEqual(req.offsets,[0,30,0,30])
        self.assertEqual(len(rows),31)
        self.assertNotIn("old",[x["id"] for x in rows])
        self.assertTrue(any("從第一頁重試" in line for line in logs))

    async def test_second_drift_not_accepted(self):
        req=Request([(31,["old"]*30),(32,["drift"]*2),
                     (31,["new"]*30),(32,["drift"]*2)])
        with patch.object(h,"filter_monitored_roads",side_effect=lambda items:items),patch.object(h.asyncio,"sleep",return_value=None):
            with self.assertRaises(h.SourceTotalChanged):
                await h.fetch_consistent_web_sale(SimpleNamespace(request=req),[])
        self.assertEqual(req.offsets,[0,30,0,30])

    async def test_short_final_page_rejected_without_restart(self):
        req=Request([(32,[str(x) for x in range(30)]),(32,["last"])])
        with patch.object(h,"filter_monitored_roads",side_effect=lambda items:items):
            with self.assertRaisesRegex(RuntimeError,"short page"):
                await h.fetch_consistent_web_sale(SimpleNamespace(request=req),[])
        self.assertEqual(req.offsets,[0,30])


if __name__ == "__main__":
    unittest.main()
