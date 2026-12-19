import copy
import sys
import unittest
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from yungching_empty_road import verified_empty_dom, valid_zero_evidence
from validate_scheme_a_preview_v2 import validate_road_pagination

ROADS = ["中山路二段", "三民路一段", "三民路二段", "翠華街", "林森街", "萬安街", "光復街"]


def proof(road, scope, http):
    return dict(url="https://buy.yungching.com.tw/list/" + quote(scope) + "_c/" +
                quote(road.removeprefix("板橋區")) + "_kw?od=80",
                http=http, title="新北市買房 | 永慶房仲網", resultVisible=True,
                emptyVisible=True, resultText="全部 (0) 降價 (0) 暫無符合物件",
                emptyText="抱歉，暫無符合物件，建議您可以：",
                exactAddressCount=0, nextEnabled=False, blocked=False, navigationError=None)


def status(road, primary=404, confirmation=404):
    return dict(emptyVerificationMode="official_dom_double_zero_v1", count=0,
                confirmationUsed=True, paginationCompleteAllPages=True,
                paginationExpected=False, rawExactAddressTextCount=0,
                primaryHttp=primary, confirmationHttp=confirmation, mainHttp=confirmation,
                primaryZeroEvidence=proof(road, "新北市-板橋區", primary),
                confirmationZeroEvidence=proof(road, "新北市-", confirmation))


class EmptyRoadTests(unittest.TestCase):
    def test_all_seven_roads_and_http_variants(self):
        for road in ROADS:
            for first, second in [(404, 404), (404, 200), (200, 200), (200, 404)]:
                road_name = "板橋區" + road
                self.assertTrue(verified_empty_dom(status(road_name, first, second), road_name))

    def test_refuses_blocked_mismatched_or_nonzero_pages(self):
        road = "板橋區翠華街"
        for key, value in [
            ("resultVisible", False), ("emptyVisible", False),
            ("resultText", "全部 (1)"), ("emptyText", "找不到網頁"),
            ("url", "https://buy.yungching.com.tw/"), ("blocked", True),
            ("navigationError", "timeout"), ("exactAddressCount", 1),
            ("nextEnabled", True), ("http", 403), ("title", "404 Not Found"),
        ]:
            for side in ("primaryZeroEvidence", "confirmationZeroEvidence"):
                s = status(road)
                s[side][key] = value
                self.assertFalse(verified_empty_dom(s, road), (side, key))
        for key, value in [("count", 1), ("paginationCompleteAllPages", False),
                           ("paginationExpected", True), ("rawExactAddressTextCount", 1),
                           ("confirmationUsed", False), ("mainHttp", 200)]:
            s = status(road)
            s[key] = value
            self.assertFalse(verified_empty_dom(s, road), key)

    def test_no_hardcoded_cuihua_zero(self):
        road = "板橋區翠華街"
        s = status(road)
        s["primaryZeroEvidence"]["resultText"] = "全部 (1)"
        s["count"] = 1
        self.assertFalse(verified_empty_dom(s, road))
        self.assertFalse(verified_empty_dom(status(road), "板橋區林森街"))

    def test_release_gate_accepts_verified_zero_without_active_pager(self):
        for keyword in ROADS:
            road = "板橋區" + keyword
            for primary, confirmation in [(404, 404), (404, 200), (200, 200), (200, 404)]:
                s = status(road, primary, confirmation)
                s.update(paginationActivePage=None, paginationLastPage=1, paginationExhausted=True)
                validate_road_pagination(road, s)

    def test_release_gate_rejects_missing_proof_and_bad_pagination(self):
        road = "板橋區翠華街"
        s = status(road)
        s.update(paginationActivePage=None, paginationLastPage=1, paginationExhausted=True)
        for patch in [
            {"primaryZeroEvidence": None}, {"confirmationZeroEvidence": None},
            {"count": 1}, {"paginationExpected": True}, {"paginationLastPage": 2},
            {"paginationExhausted": False}, {"paginationCompleteAllPages": False},
        ]:
            with self.subTest(patch=patch), self.assertRaises(AssertionError):
                validate_road_pagination(road, dict(s, **patch))
        with self.assertRaises(AssertionError):
            validate_road_pagination("板橋區林森街", s)

    def test_release_gate_keeps_strict_last_page_check_for_nonempty_roads(self):
        normal = dict(paginationCompleteAllPages=True, paginationExhausted=True,
                      paginationActivePage=2, paginationLastPage=2, paginationExpected=True, count=21)
        validate_road_pagination("板橋區三民路二段", normal)
        with self.assertRaises(AssertionError):
            validate_road_pagination("板橋區三民路二段", dict(normal, paginationActivePage=1))


if __name__ == "__main__":
    unittest.main()
