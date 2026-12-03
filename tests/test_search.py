"""Web search contract and secret boundary tests; all providers use isolated fixtures."""
from contextlib import contextmanager
import io,json,os,stat,sys,tempfile,unittest,zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server as desk

class SearchTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.previous=desk.ROOT,desk.DB
  desk.ROOT=Path(self.temp.name);desk.DB=desk.ROOT/'data/desk.sqlite3'
  self.env=patch.dict(os.environ,{},clear=True);self.env.start();desk.init();self.key='fixture/302+private='
 def tearDown(self):
  self.env.stop();desk.ROOT,desk.DB=self.previous;self.temp.cleanup()
 @contextmanager
 def response(self,body):
  requests=[]
  def receive(req,**kw):requests.append(req);return io.BytesIO(json.dumps(body).encode())
  with patch.dict(os.environ,{'AI302_API_KEY':self.key}),patch.object(desk.urllib.request,'build_opener',return_value=SimpleNamespace(open=receive)):
   yield requests
 def test_current_results_preserve_evidence_and_empty_metrics(self):
  with self.response({'search_results':[{'title':'Fixture recent','url':'https://example.org/recent','published_at':desk.now(),'description':'fixture text'}]}) as requests:
   rows=desk.web_search('AI tools','Fixture group',recent=True)
   request=requests[0];params=json.loads(request.data)
   self.assertEqual(request.full_url,'https://api.302.ai/302/general/search')
   self.assertEqual(params['time_range'],'oneDay');self.assertEqual(params['provider'],'bocha')
   self.assertEqual(rows[0]['kind'],'trend');self.assertEqual(rows[0]['verification'],'unverified')
   item=desk.put_item(rows[0])[0];self.assertTrue(all(m['value'] is None for m in item['metrics'].values()))
   evidence=desk.ROOT/rows[0]['evidence']['raw_response_file'];self.assertTrue(evidence.is_file())
   self.assertEqual(desk.search_status()['last']['result_count'],1)
 def test_unknown_old_future_dates_stay_in_library(self):
  dates=['','2020-01-01T00:00:00+08:00','2099-01-01T00:00:00+08:00']
  with self.response({'search_results':[{'title':'Fixture','url':'https://example.org/'+str(n),'published_at':date} for n,date in enumerate(dates)]}):
   rows=desk.web_search('AI',recent=True)
   self.assertTrue(all(r['kind']=='reference' and r['saved'] for r in rows))
   self.assertIsNone(rows[0]['published_at'])
 def test_schema_errors_are_failures_and_empty_array_is_valid(self):
  with self.response({'data':{}}):
   with self.assertRaises(desk.WebSearchError):desk.web_search('AI')
   self.assertEqual(desk.search_status()['last']['status'],'error')
  with self.response({'search_results':[]}):self.assertEqual(desk.web_search('AI'),[])
 def test_secret_echo_redacted_in_evidence(self):
  with self.response({'search_results':[{'title':'Fixture','url':'https://example.org/x','description':self.key}],'token':self.key,'echo':self.key}):
   rows=desk.web_search('AI');self.assertNotIn(self.key,desk.j(rows))
   for file in (desk.ROOT/'data/provider-responses').glob('*.json'):self.assertNotIn(self.key,file.read_text())
 def test_failure_stops_batch_and_no_provider_fallback(self):
  desk.set_settings({'feeds':[],'douyin_provider':'none'})
  with self.response({'error':{'message':self.key}}) as requests,patch.object(desk,'fetch') as fallback:
   desk.SCAN_LOCK.acquire();run={'id':'fixture-failure'};desk.scan_worker(run)
   self.assertEqual(len(requests),1);self.assertEqual(run['web_requests'],1)
   self.assertEqual(run['groups'][1]['web']['status'],'skipped');self.assertNotIn(self.key,desk.j(run));fallback.assert_not_called()
 def test_secret_config_and_backup_boundaries(self):
  desk.save_search_connection({'provider':'302','token':self.key})
  path=desk.ROOT/'data/302.key';self.assertEqual(stat.S_IMODE(path.stat().st_mode),0o600)
  desk.search_mark('302',200,count=0);self.assertNotIn(self.key,desk.j(desk.app_state()))
  from tools.migrate import make_bundle
  with make_bundle(desk.ROOT) as bundle,zipfile.ZipFile(bundle) as archive:
   self.assertNotIn('data/302.key',archive.namelist());self.assertIn('data/web-search-status.json',archive.namelist())
   for name in archive.namelist():self.assertNotIn(self.key.encode(),archive.read(name))
 def test_repeated_collection_deduplicates_and_preserves_user_notes(self):
  body={'search_results':[{'title':'Fixture','url':'https://example.org/a','description':'Remote text'}]}
  with self.response(body):
   first=desk.collect_web_search({'query':'AI'});item=desk.all_items()[0]
   desk.put_item({**item,'excerpt':'Personal note'});second=desk.collect_web_search({'query':'AI'})
   self.assertEqual(first['added'],1);self.assertEqual(second['duplicates'],1)
   self.assertEqual(desk.all_items()[0]['excerpt'],'Personal note')
 def test_invalid_provider_and_environment_override_rejected(self):
  with self.assertRaises(ValueError):desk.set_settings({'web_search_provider':'arbitrary'})
  with patch.dict(os.environ,{'AI302_API_KEY':'environment-key'}):
   with self.assertRaises(ValueError):desk.save_search_connection({'provider':'302','token':self.key})
  self.assertFalse((desk.ROOT/'data/302.key').exists())

if __name__=='__main__':unittest.main()
