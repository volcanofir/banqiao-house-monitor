from unittest.mock import patch,MagicMock
import unittest,tempfile,json
from pathlib import Path
if __package__:
    from .test_sinyi_public_ssr_preview import good,STAMP
else:
    from test_sinyi_public_ssr_preview import good,STAMP
import requests,fetch_sinyi_banqiao_stores as s,sinyi_public_ssr_preview as p

def response(url,**kwargs):
    r=MagicMock(status_code=200,url=url)
    r.__enter__.return_value=r
    if '-store/' in url:
        obj=dict(props=dict(initialReduxState=dict(buyReducer=dict(totalCnt=1,list=[dict(houseNo=url.split('/')[-3])]))))
        r.content=('<script id="__NEXT_DATA__">'+json.dumps(obj)+'</script>').encode()
    else:
        r.content=good(url[len(p.BASE):]).encode()
    return r

class Recovery(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path=Path(d.name)/'out.json'
        self.path.write_text('{}')
        for m in [patch.object(s,'OUT',self.path),patch.object(s.time,'sleep'),patch.object(p,'control_check')]:
            m.start()
            self.addCleanup(m.stop)
    def test_store_success(self):
        with patch.object(requests.Session,'get',side_effect=response):
            s.main()
        self.assertEqual(json.loads(self.path.read_text())['healthyStoreCount'],16)
    def test_timeout(self):
        with patch.object(requests.Session,'get',side_effect=requests.ConnectTimeout) as get:
            with self.assertRaises(RuntimeError):s.main()
            self.assertEqual(get.call_count,4)
        self.assertEqual(self.path.read_text(),'{}')
    def test_fail_last(self):
        def last(url,**kw):
            if 'R833' in url:raise requests.HTTPError()
            return response(url)
        with patch.object(requests.Session,'get',side_effect=last) as get:
            with self.assertRaises(RuntimeError):s.main()
            self.assertEqual(get.call_count,16)
        self.assertEqual(self.path.read_text(),'{}')
    def test_recover(self):
        def serve(url,**kw):
            if get.call_count<=3: raise requests.ConnectTimeout()
            return response(url)
        delays=[]
        with patch.object(requests.Session,'get',side_effect=serve) as get:
            rows,coverage=p.fetch_public_ssr(STAMP,pause=delays.append)
        self.assertEqual(delays[:3],[5,10,60])
        self.assertEqual(len(coverage),7)
    def test_p_stop(self):
        with patch.object(requests.Session,'get',side_effect=requests.ConnectTimeout) as get:
            with self.assertRaises(requests.ConnectTimeout):p.fetch_public_ssr(STAMP,pause=lambda _:None)
            self.assertEqual(get.call_count,4)


    def test_store_initial_recovery(self):
        def serve(url, **kw):
            if get.call_count <= 3:
                raise requests.ConnectTimeout()
            return response(url)
        with patch.object(requests.Session, 'get', side_effect=serve) as get:
            s.main()
        self.assertEqual(len({c.args[0] for c in get.call_args_list[:4]}), 1)
        self.assertEqual([c.args[0] for c in s.time.sleep.call_args_list[:3]], [5,10,60])
        self.assertEqual(json.loads(self.path.read_text())['healthyStoreCount'],16)

    def test_no_cooldown_for_later_store(self):
        def serve(url, **kwargs):
            if 'R340' in url:
                raise requests.ConnectTimeout()
            return response(url)
        with patch.object(requests.Session, 'get', side_effect=serve) as get:
            with self.assertRaises(RuntimeError):
                s.main()
        self.assertEqual(get.call_count,4)
        self.assertEqual(self.path.read_text(),'{}')

    def test_publication_failure_preserves_snapshot(self):
        from sinyi_transport import publish_verified
        with patch('sinyi_transport.os.replace',side_effect=OSError):
            with self.assertRaises(OSError):
                publish_verified(self.path, {'listings':[1]})
        self.assertEqual(list(self.path.parent.iterdir()),[self.path])
        self.assertEqual(self.path.read_text(),'{}')

    def test_reject_incomplete_feeds(self):
        from sinyi_transport import publish_verified
        for data in [{'listings':[]}, {'listings':[1],'complete':False},
                     {'listings':[1],'failures':['R420']}]:
            with self.assertRaises(ValueError):
                publish_verified(self.path,data)
        self.assertEqual(self.path.read_text(),'{}')

    def test_preview_publication(self):
        import refresh_sinyi_preview_source as feed
        rows, receipts = p.fetch_public_ssr(STAMP,get=good,pause=lambda _:None)
        with patch.object(feed,'OUT',self.path), patch.object(feed.core,'now_iso',return_value=STAMP), patch.object(feed,'fetch_public_ssr',return_value=(rows,receipts)):
            feed.main()
        self.assertEqual(len(json.loads(self.path.read_text())['roadCounts']),7)
