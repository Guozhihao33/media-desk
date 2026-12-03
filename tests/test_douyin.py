"""Isolated fixtures exercise the new provider contract; no paid requests."""
from contextlib import contextmanager
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server as desk


class DouyinTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.previous=desk.ROOT,desk.DB
        desk.ROOT=Path(self.temp.name)
        desk.DB=desk.ROOT/'data/desk.sqlite3'
        self.env=patch.dict(os.environ,{},clear=True)
        self.env.start()
        desk.init()
        desk.set_settings({'douyin_provider': 'justone'})
        self.key='fixture/justone+secret='

    def tearDown(self):
        self.env.stop()
        desk.ROOT,desk.DB=self.previous
        self.temp.cleanup()

    @contextmanager
    def response(self,body):
        requests=[]
        def open_response(request,**kwargs):
            requests.append(request)
            return io.BytesIO(json.dumps(body).encode())
        with patch.dict(os.environ,{'JUSTONE_API_TOKEN':self.key}),patch.object(desk.urllib.request,'build_opener',return_value=SimpleNamespace(open=open_response)):
            yield requests

    def row(self):
        return {'aweme_id':'7713547078223285555','desc':'Isolated test fixture','create_time':1795950158,'statistics':{'digg_count':11,'comment_count':2,'share_count':1,'collect_count':0},'author':{'nickname':'Fixture'}}

    def test_documented_search_cards_keep_provenance_and_exact_counts(self):
        body={'code':0,'requestId':'fixture-request','data':{'business_data':[{'type':66667,'data':{}},{'type':1,'data':{'aweme_info':self.row()}}]}}
        with self.response(body) as requests:
            rows=desk.douyin_search('Codex',recent=True)
            self.assertEqual(len(rows),1)
            params=desk.urllib.parse.parse_qs(desk.urllib.parse.urlsplit(requests[0].full_url).query)
            self.assertEqual(params['token'],[self.key])
            self.assertEqual(params['publishTime'],['_1'])
            self.assertEqual(params['page'],['1'])
            item=rows[0];metrics=desk.normalize_metrics(item['metrics'])
            self.assertEqual(metrics['likes']['value'],11)
            self.assertEqual(metrics['favorites']['value'],0)
            self.assertIsNone(metrics['views']['value'])
            self.assertEqual(item['source'],'抖音 · JustOneAPI')
            self.assertEqual(item['method'],'justone_api')
            self.assertNotIn(self.key,desk.j(item))
            self.assertTrue((desk.ROOT/item['evidence']['raw_response_file']).is_file())
            self.assertEqual(desk.douyin_status()['search']['status'],'ok')

    def test_missing_new_token_never_falls_back_to_old_provider(self):
        desk.set_settings({'feeds':[]})
        with patch.dict(os.environ,{'TIKHUB_API_KEY':'old-fixture'}),patch.object(desk,'tikhub_search') as old:
            with self.assertRaises(desk.DouyinProviderError):desk.douyin_search('Codex')
            desk.SCAN_LOCK.acquire();run={'id':'missing-token'};desk.scan_worker(run)
            old.assert_not_called()
            self.assertEqual(run['douyin_requests'],0)
            self.assertEqual(run['tikhub_requests'],0)

    def test_http_success_with_business_failure_is_failure_and_stops_scan(self):
        desk.set_settings({'feeds':[]})
        with self.response({'code':601,'message':self.key,'data':{}}) as requests:
            desk.SCAN_LOCK.acquire();run={'id':'no-balance'};desk.scan_worker(run)
            self.assertEqual(len(requests),1)
            self.assertEqual(run['douyin_requests'],1)
            self.assertEqual(run['groups'][1]['douyin']['status'],'skipped')
            self.assertNotIn(self.key,desk.j(run))
            self.assertEqual(desk.douyin_status()['search']['provider_code'],601)

    def test_http_errors_do_not_export_credential_url_or_body(self):
        error=desk.urllib.error.HTTPError('https://api.justoneapi.com/?token='+self.key,429,'limit',{},io.BytesIO(json.dumps({'code':303,'message':self.key}).encode()))
        opener=SimpleNamespace(open=lambda *a,**kw: (_ for _ in ()).throw(error))
        with patch.dict(os.environ,{'JUSTONE_API_TOKEN':self.key}),patch.object(desk.urllib.request,'build_opener',return_value=opener):
            with self.assertRaises(desk.DouyinProviderError) as caught:desk.douyin_search('Codex')
            self.assertEqual(caught.exception.code,303)
            self.assertNotIn(self.key,str(caught.exception))
            self.assertNotIn(self.key,desk.j(desk.douyin_status()))

    def test_echoed_tokens_and_cookies_removed_from_stored_response(self):
        body={'code':0,'requestId':self.key,'data':{'business_data':[],'echo':self.key,'url':'https://api.justoneapi.com/?token='+desk.urllib.parse.quote_plus(self.key),'token':self.key,'cookie':self.key}}
        with self.response(body):
            desk.douyin_search('Codex')
            files=list((desk.ROOT/'data/provider-responses').glob('*.json'))
            data=files[0].read_text()
            for secret in [self.key,desk.urllib.parse.quote_plus(self.key)]:self.assertNotIn(secret,data)

    def test_invalid_search_schema_is_not_empty_success(self):
        with self.response({'code':0,'data':{'wrong':[]}}):
            with self.assertRaises(desk.DouyinProviderError):desk.douyin_search('Codex')
            self.assertEqual(desk.douyin_status()['search']['status'],'error')

    def test_detail_preserves_own_annotations_and_merges_supported_counts(self):
        row=self.row()
        item,_=desk.put_item({'title':'My annotation','url':'https://www.douyin.com/video/'+row['aweme_id'],'kind':'own','excerpt':'Human note'})
        with self.response({'code':0,'data':{'aweme_detail':row}}):
            updated=desk.refresh_douyin_item(item['id'])
            self.assertEqual(updated['kind'],'own')
            self.assertEqual(updated['excerpt'],'Human note')
            self.assertEqual(updated['metrics']['likes']['value'],11)
            self.assertEqual(updated['latest_observation']['provider'],'JustOneAPI')

    def test_config_keeps_secrets_out_of_state_and_backup(self):
        result=desk.save_douyin_connection({'provider':'justone','token':self.key})
        self.assertTrue(result['configured'])
        path=desk.ROOT/'data/justone.key'
        self.assertEqual(stat.S_IMODE(path.stat().st_mode),0o600)
        desk.justone_mark('search',200,0)
        self.assertNotIn(self.key,desk.j(desk.app_state()))
        from tools.migrate import make_bundle
        import zipfile
        with make_bundle(desk.ROOT) as packed,zipfile.ZipFile(packed) as archive:
            self.assertNotIn('data/justone.key',archive.namelist())
            self.assertIn('data/douyin-status.json',archive.namelist())
            for name in archive.namelist():self.assertNotIn(self.key.encode(),archive.read(name))

    def test_invalid_provider_and_environment_override_rejected(self):
        with self.assertRaises(ValueError):desk.set_settings({'douyin_provider':'random'})
        with patch.dict(os.environ,{'JUSTONE_API_TOKEN':'environment-secret'}):
            with self.assertRaises(ValueError):desk.save_douyin_connection({'provider':'justone','token':self.key})
        self.assertFalse((desk.ROOT/'data/justone.key').exists())

if __name__=='__main__':unittest.main()
