import json
import sys
import unittest
from pathlib import Path
from urllib.parse import unquote
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import monitor_pages as core
from sinyi_public_ssr_preview import parse_page, fetch_public_ssr, RenderRequired, MODE
from refresh_sinyi_preview_source import build
from check_preview_source_freshness import sinyi_snapshot_error
from sinyi_preview_floor_enrich import overlay_verified_sinyi
from datetime import datetime

STAMP = "2026-12-29T17:00:00+00:00"
ROAD = next(iter(core.WATCH_ROADS))


def html(path, page, total, rows, loading=False):
    d = dict(query=dict(page=path), props=dict(initialReduxState=dict(buyReducer=dict(
        page=page, totalCnt=total, list=rows, houseLoading=loading))))
    return '<script id="__NEXT_DATA__" type="application/json">'+json.dumps(d)+'</script>'


def row(i):
    return dict(houseNo=str(i), name="公寓", address=ROAD+"123號", isOff=False,
                floor=3, totalfloor=5, totalPrice=1000, areaBuilding=25)


def good(path):
    page = int(path.rsplit("/",1)[-1])
    if ROAD.replace("板橋區","") in unquote(path):
        return html(path,page,19,[row(i) for i in (range(18) if page==1 else [18])])
    return html(path,page,0,[])


class PublicSourceTests(unittest.TestCase):
    def test_complete_and_overlay(self):
        rows, coverage = fetch_public_ssr(STAMP, get=good, pause=lambda _:None)
        self.assertEqual(len(rows), 19)
        snap = build(STAMP,rows,coverage)
        self.assertEqual(snap["captureMode"],MODE)
        self.assertIsNone(sinyi_snapshot_error(snap))
        self.assertEqual(len(coverage),7)
        self.assertEqual(coverage[0]["pages"],2)
        self.assertIsNone(rows[0]["sinyiApiVerifiedAt"])
        state=dict(updatedAt="old",runs={},listings=[])
        out=overlay_verified_sinyi(state,snap,now=datetime.fromisoformat(STAMP))
        self.assertEqual(out["runs"]["信義房屋"]["mode"],MODE)
        self.assertEqual(len(out["listings"]),19)
        self.assertEqual(out["updatedAt"],state["updatedAt"])
        snap["publicSearchCoverage"][0]["observedSearchIds"]-=1
        self.assertIsNotNone(sinyi_snapshot_error(snap))
    def test_duplicate_and_drift(self):
        for total, last in ((19,row(1)),(20,row(18))):
            def get(path):
                if ROAD.replace("板橋區","") in unquote(path) and path.endswith("/2"):
                    return html(path,2,total,[last])
                return good(path)
            with self.assertRaises(ValueError):
                fetch_public_ssr(STAMP,get=get,pause=lambda _:None)
    def test_loading_wrong_route_missing_or_partial(self):
        with self.assertRaises(RenderRequired): parse_page(html("p",1,0,[],True),"p",1)
        for payload in ("<html>Access Denied</html>",html("wrong",1,0,[]),html("p",1,20,[row(1)])):
            with self.assertRaises(ValueError): parse_page(payload,"p",1)
    def test_all_zero_rejected(self):
        with self.assertRaises(ValueError):
            fetch_public_ssr(STAMP,get=lambda p:html(p,1,0,[]),pause=lambda _:None)
    def test_access_failure_not_converted_to_zero(self):
        def denied(_): raise PermissionError("403")
        with self.assertRaises(PermissionError):
            fetch_public_ssr(STAMP,get=denied,pause=lambda _:None)


if __name__=="__main__": unittest.main()
