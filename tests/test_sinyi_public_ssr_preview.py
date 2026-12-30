import json
import sys
import unittest
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import unquote
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import monitor_pages as core
from sinyi_public_ssr_preview import parse_page, fetch_public_ssr, read_page, RenderRequired, MODE, BASE, PAGE_TIMEOUTS, PAGE_BACKOFFS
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


class PublicTransportTests(unittest.TestCase):
    def test_wrapped_and_direct_timeout_then_success(self):
        path = "buy/list/NewTaipei-city/220-zip/test-keyword/publish-desc/1"
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.geturl.return_value = BASE + path
        response.read.return_value = b"verified page"
        delays = []
        with patch("sinyi_public_ssr_preview.urlopen", side_effect=[
            URLError(TimeoutError("connect timed out")), TimeoutError("read timed out"), response
        ]) as opener:
            self.assertEqual(read_page(path, pause=delays.append), "verified page")
        self.assertEqual(delays, list(PAGE_BACKOFFS))
        self.assertEqual([call.kwargs["timeout"] for call in opener.call_args_list],
                         list(PAGE_TIMEOUTS))
        self.assertEqual({call.args[0].full_url for call in opener.call_args_list}, {BASE + path})

    def test_exhausted_timeout_fails_closed(self):
        delays = []
        with patch("sinyi_public_ssr_preview.urlopen",
                   side_effect=URLError(TimeoutError("timed out"))) as opener:
            with self.assertRaisesRegex(RuntimeError, "preserve previous verified snapshot"):
                read_page("p", pause=delays.append)
        self.assertEqual(opener.call_count, len(PAGE_TIMEOUTS))
        self.assertEqual(delays, list(PAGE_BACKOFFS))

    def test_http_denial_or_other_network_failure_not_retried(self):
        for error in (HTTPError(BASE+"p", 403, "Forbidden", {}, None),
                      HTTPError(BASE+"p", 429, "Too Many Requests", {}, None),
                      URLError("certificate failure")):
            with self.subTest(error=error):
                delays = []
                with patch("sinyi_public_ssr_preview.urlopen", side_effect=error) as opener:
                    with self.assertRaises(type(error)):
                        read_page("p", pause=delays.append)
                self.assertEqual(opener.call_count, 1)
                self.assertEqual(delays, [])

    def test_wrong_url_not_retried(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.geturl.return_value = BASE + "unexpected"
        with patch("sinyi_public_ssr_preview.urlopen", return_value=response) as opener:
            with self.assertRaisesRegex(RuntimeError, "unexpected status or URL"):
                read_page("p", pause=lambda _: self.fail("unexpected retry"))
        self.assertEqual(opener.call_count, 1)


class SessionTests(unittest.TestCase):
    def test_live_path_uses_one_session_for_all_pages(self):
        import sinyi_public_ssr_preview as src
        with patch.object(src.requests, "Session") as factory:
            session = factory.return_value.__enter__.return_value
            def serve(url, **kw):
                self.assertFalse(kw["allow_redirects"])
                response = MagicMock(status_code=200, url=url)
                response.__enter__.return_value = response
                response.content = good(url[len(BASE):]).encode()
                return response
            session.get.side_effect = serve
            rows, coverage = src.fetch_public_ssr(STAMP, pause=lambda _: None)
            self.assertEqual((len(rows), len(coverage), session.get.call_count), (19,7,8))
            factory.assert_called_once()
            factory.return_value.__exit__.assert_called_once()

    def test_control_only_after_timeout_exhaustion(self):
        import sinyi_public_ssr_preview as src
        session = MagicMock()
        session.get.side_effect = src.requests.exceptions.ConnectTimeout()
        delays = []
        with patch.object(src, "control_check", return_value="HTTP 200") as check:
            with self.assertRaises(src.requests.exceptions.ConnectTimeout):
                src.pooled_page(session, "p", pause=delays.append)
            check.assert_called_once()
        self.assertEqual(delays, [5,10])
        self.assertEqual(session.get.call_count, 3)

    def test_denial_and_redirect_stop_immediately(self):
        import sinyi_public_ssr_preview as src
        for code in (302,403,429):
            session = MagicMock()
            response = session.get.return_value.__enter__.return_value
            response.status_code = code
            if code >= 400:
                response.raise_for_status.side_effect = src.requests.exceptions.HTTPError()
            with self.assertRaises((RuntimeError, src.requests.exceptions.HTTPError)):
                src.pooled_page(session, "p", pause=lambda _: self.fail("retry"))
            session.get.assert_called_once()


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
