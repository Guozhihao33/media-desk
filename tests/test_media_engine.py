import json,sys,tempfile,unittest,zipfile,io,sqlite3,hashlib
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server as c,media_engine as m
from tools.migrate import make_bundle,restore_bundle
class MediaTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.old=c.ROOT,c.DB
  c.ROOT=Path(self.tmp.name)/'store';c.ROOT.mkdir();c.DB=c.ROOT/'data/desk.sqlite3';c.init()
 def tearDown(self):c.ROOT,c.DB=self.old;self.tmp.cleanup()
 def test_asr_rejects_nonfinite_outside_and_reverse_times(self):
  for a,b in [(float('nan'),2),(0,11),(-1,1),(2,1)]:
   with self.assertRaises(ValueError):m.validate_asr([{'start':a,'end':b,'text':'句子'}],10)
  out=m.validate_asr([{'start':0.23,'end':1.24,'text':'原稿'}],10)
  self.assertEqual(out[0]['start'],.23);self.assertEqual(out[0]['verification'],'unverified')
 def test_paths_reject_escape_and_symlink(self):
  p=c.ROOT.parent/'private.txt';p.write_text('private')
  (c.ROOT/'uploads/link.txt').symlink_to(p)
  for v in ['../private.txt','uploads/link.txt']:
   with self.assertRaises(ValueError):m.local_path(v,'uploads')
 def test_inference_cannot_replace_text_time_or_insert_unknown_evidence(self):
  own=c.put_item({'title':'本人','url':'https://example.com/own','kind':'own','verification':'source_seen'})[0]
  ref=c.put_item({'title':'外部来源','url':'https://example.com/ref','groups':['a']})[0]
  item=c.put_item({'title':'原片','url':'https://example.com/video','groups':['a']})[0]
  folder=c.ROOT/'uploads/analysis-x';folder.mkdir();item['analysis_folder']='uploads/analysis-x'
  seg=m.validate_asr([{'start':1,'end':2,'text':'这是原句'}],3);sid=seg[0]['id']
  answer={'annotations':[{'segment_id':sid,'role':'核心论点','quote':'这是原句','claim':'模型推断','evidence_ids':['missing',own['id'],ref['id']],'start':99,'text':'伪造'}]}
  with patch.object(m,'request_ai',return_value=(json.dumps(answer),{'model':'fixture'})):
   rows,_,_=m.annotate(seg,item)
  self.assertEqual(rows[0]['text'],'这是原句');self.assertEqual(rows[0]['start'],1)
  self.assertEqual([x['id'] for x in rows[0]['evidence_candidates']],[ref['id']])
  self.assertEqual(rows[0]['verification'],'unverified')
 def test_analysis_preserves_shots_when_asr_fails(self):
  p=c.ROOT/'uploads/video.mp4';p.write_bytes(b'fixture');a=m.register(p,'v','video','video/mp4')
  item=c.put_item({'title':'原片','url':'https://example.com/video','media_asset_id':a['id']})[0]
  task={'id':'fixture','type':'analysis','item_id':item['id'],'status':'running'}
  with patch.object(m,'probe',return_value=({'streams':[{'codec_type':'audio'}]},3)),patch.object(m,'detect_shots',return_value=([{'start':0,'end':3}],{'tool':'fixture'})),patch.object(m,'asr',side_effect=ValueError('识别失败')):
   m.analyze_worker(task)
  self.assertEqual(task['status'],'failed');self.assertEqual(c.all_items()[0]['shots'][0]['end'],3)
 def test_no_audio_preserves_imported_subtitles(self):
  p=c.ROOT/'uploads/video.mp4';p.write_bytes(b'fixture');a=m.register(p,'v','video','video/mp4')
  item=c.put_item({'title':'原片','url':'https://example.com/video','media_asset_id':a['id'],'segments':[{'text':'人工字幕'}]})[0]
  task={'id':'fixture','type':'analysis','item_id':item['id'],'status':'running'}
  with patch.object(m,'probe',return_value=({'streams':[]},3)),patch.object(m,'detect_shots',return_value=([],{})),patch.object(c,'search_key',return_value=''):
   m.analyze_worker(task)
  self.assertEqual(task['status'],'partial');self.assertIn('无音轨',c.all_items()[0]['transcript_basis'])
 def test_duplicate_analysis_rejected(self):
  item=c.put_item({'title':'原片','url':'https://example.com/video','media_asset_id':'a'})[0]
  m.store({'id':'running','type':'analysis','item_id':item['id'],'status':'running'})
  with self.assertRaises(ValueError):m.start_analysis({'item_id':item['id']})
 def test_media_tasks_backup_and_old_bundle_restore(self):
  m.store({'id':'done','type':'analysis','status':'complete'})
  b=make_bundle(c.ROOT);target=c.ROOT.parent/'restored';restore_bundle(b,target)
  with sqlite3.connect(target/'data/desk.sqlite3') as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM media_tasks').fetchone()[0],1)
  # Rebuild a genuine v1 schema snapshot without the newly introduced table.
  b.seek(0)
  with zipfile.ZipFile(b) as z:files={n:z.read(n) for n in z.namelist()}
  tmp=c.ROOT.parent/'old.sqlite3';tmp.write_bytes(files['data/desk.sqlite3'])
  with sqlite3.connect(tmp) as db:db.execute('DROP TABLE media_tasks')
  files['data/desk.sqlite3']=tmp.read_bytes();man=json.loads(files['manifest.json']);man['counts'].pop('media_tasks')
  raw=files['data/desk.sqlite3'];man['files']['data/desk.sqlite3']={'size':len(raw),'sha256':hashlib.sha256(raw).hexdigest()};files['manifest.json']=json.dumps(man).encode()
  out=io.BytesIO()
  with zipfile.ZipFile(out,'w') as z:
   for n,raw in files.items():z.writestr(n,raw)
  out.seek(0);target=c.ROOT.parent/'old-restored';counts=restore_bundle(out,target);self.assertEqual(counts['media_tasks'],0)
if __name__=='__main__':unittest.main()
