# -*- coding: utf-8 -*-
import importlib.util,unittest,tempfile,datetime,json
from unittest.mock import patch
from types import SimpleNamespace
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server as desk
class DataIntegrity(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();desk.ROOT=Path(self.temp.name);desk.DB=desk.ROOT/'data/desk.sqlite3';desk.init()
 def tearDown(self):self.temp.cleanup()
 def item(self,**kwargs):return {'title':'Real source','url':'https://example.com/a','kind':'reference',**kwargs}
 def test_canonical_dedup_preserves_missing_metrics(self):
  first,dupe=desk.put_item(self.item(url='https://example.com/a?utm_source=feed'))
  second,dupe=desk.put_item(self.item())
  self.assertTrue(dupe);self.assertEqual(first['id'],second['id']);self.assertEqual(len(desk.all_items()),1)
  self.assertIsNone(second['metrics']['views']['value'])
 def test_rounded_values_never_become_exact(self):
  metrics=desk.normalize_metrics({'likes':{'raw':'1.2万','source_url':'https://example.com/a','captured_at':desk.now(),'evidence':'点赞 1.2万'}})
  self.assertIsNone(metrics['likes']['value']);self.assertEqual(metrics['likes']['raw'],'1.2万');self.assertEqual(metrics['likes']['precision'],'display_only')
 def test_exact_values_require_evidence(self):
  with self.assertRaises(ValueError):desk.normalize_metrics({'likes':{'raw':'500'}})
  with self.assertRaises(ValueError):desk.normalize_metrics({'likes':{'raw':'500','source_url':'https://example.com','captured_at':desk.now(),'evidence':'没有这个数字'}})
  metrics=desk.normalize_metrics({'likes':{'raw':'1,234','source_url':'https://example.com','captured_at':desk.now(),'evidence':'页面点赞 1,234'}})
  self.assertEqual(metrics['likes']['value'],1234)
 def test_verification_requires_a_record(self):
  with self.assertRaises(ValueError):desk.put_item(self.item(verification='verified'))
 def test_keyword_boundaries(self):
  groups=[{'name':'RAG','terms':['RAG'],'extend':[]}]
  self.assertFalse(desk.match_groups('storage fragmentation',groups))
  self.assertEqual(len(desk.match_groups('Use RAG with evidence',groups)),1)
 def test_srt_preserves_user_timestamps(self):
  result=desk.parse_srt('1\n00:00:01,250 --> 00:00:03,500\nThis is the original.\n\n2\n00:00:03,500 --> 00:00:05,000\nA second segment.')
  self.assertEqual(len(result),2);self.assertEqual(result[0]['start'],1.25);self.assertEqual(result[0]['end'],3.5)
  with self.assertRaises(ValueError):desk.parse_srt('Some text without timecodes')
 def test_unknown_dates_are_not_invented(self):
  self.assertIsNone(desk.publication_time(None));self.assertIsNone(desk.publication_time('2026-11-30'))
  self.assertEqual(desk.publication_time('2026-11-30T09:00:00+08:00').hour,9)
 def test_task_package_is_actual_file_and_preserves_status(self):
  item,_=desk.put_item(self.item(verification='source_seen',excerpt='A source claim.'))
  job=desk.packet({'item_ids':[item['id']],'brief':'Explain carefully.'})
  self.assertTrue((desk.ROOT/job['folder']/'sources.json').is_file())
  self.assertIn('source_seen',(desk.ROOT/job['folder']/'sources.json').read_text())
 def test_seven_groups_are_required(self):
  with self.assertRaises(ValueError):desk.set_settings({'groups':[]})
 def test_old_or_undated_trends_never_appear_as_today(self):
  at=desk.dt.datetime.now(desk.TZ)
  self.assertFalse(desk.is_current({'kind':'trend','published_at':None},at))
  self.assertFalse(desk.is_current({'kind':'trend','published_at':(at-desk.dt.timedelta(hours=25)).isoformat()},at))
  self.assertTrue(desk.is_current({'kind':'trend','published_at':(at-desk.dt.timedelta(hours=1)).isoformat()},at))
  desk.put_item(self.item(kind='trend',published_at=None,saved=False))
  item=desk.app_state()['items'][0]
  self.assertEqual(item['kind'],'reference');self.assertTrue(item['saved'])
 def test_schedule_status_follows_actual_file(self):
  base=desk.ROOT/'automation-fixture';folder=base/'aigc';folder.mkdir(parents=True)
  path=folder/'automation.toml'
  rule='DTSTART;TZID=Asia/Shanghai:20261201T090000\nRRULE:FREQ=DAILY;BYHOUR=9'
  path.write_text('status = "PAUSED"\nrrule = '+json.dumps(rule)+'\n')
  result=desk.automation_status({'status':'active','automation_id':'aigc'},base)
  self.assertEqual(result['status'],'paused');self.assertTrue(result['timezone_verified'])
  path.unlink();self.assertEqual(desk.automation_status({'automation_id':'aigc'},base)['status'],'unknown')
 def test_packet_media_path_resolves_from_job_directory(self):
  asset=desk.ROOT/'uploads'/'voice.wav';asset.write_bytes(b'RIFF')
  desk.save_payload('assets',{'id':'voice','path':'uploads/voice.wav','category':'voice'})
  item,_=desk.put_item(self.item())
  job=desk.packet({'item_ids':[item['id']]})
  data=json.loads((desk.ROOT/job['folder']/'sources.json').read_text())
  self.assertEqual(Path(data['assets'][0]['absolute_path']),asset.resolve())
  self.assertTrue(data['assets'][0]['available'])
class TikHubIntegrity(unittest.TestCase):
 setUp=DataIntegrity.setUp
 tearDown=DataIntegrity.tearDown
 item=DataIntegrity.item
 def evidence(self):return {'endpoint':desk.TIKHUB_DETAIL,'captured_at':desk.now(),'request_id':'fixture-request'}
 def row(self,**more):return {'aweme_id':'7713547078223285555','desc':'A real API fixture','create_time':1795950158,'statistics':{'play_count':0,'digg_count':11,'comment_count':2,'share_count':1,'collect_count':2},**more}
 def test_api_integer_metrics_and_zero_play_placeholder(self):
  item=desk.tikhub_item(self.row(),self.evidence());normalized=desk.normalize_metrics(item['metrics'])
  self.assertEqual(normalized['likes']['value'],11);self.assertIsNone(normalized['views']['value'])
  self.assertEqual(item['evidence']['statistics']['play_count'],0)
 def test_missing_and_rounded_counts_are_not_invented(self):
  item=desk.tikhub_item(self.row(statistics={'digg_count':'1.2万','share_count':False}),self.evidence())
  normalized=desk.normalize_metrics(item['metrics']);self.assertEqual(normalized['likes']['precision'],'display_only')
  self.assertIsNone(normalized['likes']['value']);self.assertIsNone(normalized['shares']['raw'])
 def test_observation_preserves_own_work_and_supported_old_metrics(self):
  old,_=desk.put_item(self.item(kind='own',excerpt='Human annotation',metrics={'likes':{'raw':'42','source_url':'https://example.com/a','captured_at':desk.now(),'evidence':'42'}}))
  new=desk.tikhub_item(self.row(statistics={}),self.evidence());merged=desk.merge_observation(new,old)
  self.assertEqual(merged['kind'],'own');self.assertEqual(merged['excerpt'],'Human annotation');self.assertEqual(merged['metrics']['likes']['raw'],'42')
 def test_queries_bounded_per_seven_groups(self):
  self.assertEqual(len(desk.GROUPS),7)
  self.assertLessEqual(sum(len(desk.tikhub_queries(g)) for g in desk.GROUPS),14)
  self.assertEqual(len(desk.tikhub_queries(desk.GROUPS[0],False)),1)
 def test_payment_failure_stops_further_group_calls(self):
  desk.set_settings({'feeds':[],'douyin_provider':'tikhub'})
  with patch.dict(desk.os.environ,{'TIKHUB_API_KEY':'private-fixture'},clear=True),patch.object(desk,'tikhub_search',side_effect=desk.TikHubError(402,'付费额度不足')) as call:
   desk.SCAN_LOCK.acquire();run={'id':'test-run'};desk.scan_worker(run)
  self.assertEqual(call.call_count,1);self.assertEqual(run['tikhub_requests'],1)
  self.assertEqual(len(run['groups']),7);self.assertEqual(run['groups'][1]['tikhub']['status'],'skipped')
 def test_key_never_enters_state_or_packet(self):
  secret='private-fixture-secret';(desk.ROOT/'data/tikhub.key').write_text(secret)
  desk.tikhub_mark('detail',200)
  item,_=desk.put_item(self.item());job=desk.packet({'item_ids':[item['id']]})
  self.assertNotIn(secret,desk.j(desk.app_state()));self.assertNotIn(secret,(desk.ROOT/job['folder']/'sources.json').read_text())
 def test_http_error_does_not_surface_response_body(self):
  from io import BytesIO
  error=desk.urllib.error.HTTPError('https://api.tikhub.io',402,'Payment required',{},BytesIO(b'private-fixture-secret'))
  opener=SimpleNamespace(open=lambda *a,**kw: (_ for _ in ()).throw(error))
  with patch.dict(desk.os.environ,{'TIKHUB_API_KEY':'private-fixture-secret'}),patch.object(desk.urllib.request,'build_opener',return_value=opener):
   with self.assertRaises(desk.TikHubError) as err:desk.tikhub_request(desk.TIKHUB_SEARCH,{'keyword':'AI'},'search')
  self.assertNotIn('private-fixture-secret',str(err.exception));self.assertEqual(desk.tikhub_status()['search']['http_status'],402)
if __name__=='__main__':unittest.main(verbosity=2)
