import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server as desk

class CodexRunner(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
  self.patches=[patch.object(desk,'ROOT',self.root),patch.object(desk,'DB',self.root/'data/desk.sqlite3'),patch.dict(os.environ,{'CODEX_HOME':str(self.root/'config'),'MEDIA_DESK_CODEX_TIMEOUT_SECONDS':'10','MEDIA_DESK_CODEX_IDLE_SECONDS':'3'})]
  for p in self.patches:p.start()
  desk.init();(self.root/'config').mkdir()
  (self.root/'config/config.toml').write_text('model_provider="relay"\n[model_providers.relay]\nbase_url="https://relay.example/v1"\nexperimental_bearer_token="private-fixture-token"\nrequires_openai_auth=false\n[mcp_servers.fixture]\ncommand="fixture"\n')
  self.exe=self.root/'fake-codex'
  self.folder=self.root/'exports/job';self.folder.mkdir()
  (self.folder/'PROMPT.md').write_text('仅使用来源。')
  (self.folder/'sources.json').write_text(json.dumps({'items':[{'published_at':'2024-10-13','verification':'unverified'}]}))
  self.job={'id':'job','folder':'exports/job','status':'running','attempt_id':'attempt-one','title':'News','mode':'原创口播','started_at':desk.now()}
  desk.save_payload('jobs',self.job)
 def tearDown(self):
  for p in reversed(self.patches):p.stop()
  self.temp.cleanup()
 def script(self,body):
  self.exe.write_text('#!'+sys.executable+'\nimport sys,json,time,pathlib\n'+body)
  self.exe.chmod(0o700)
 def run_job(self):
  with patch.object(desk.shutil,'which',return_value=str(self.exe)):desk.run_job(self.job)
  return desk.tables('jobs')[0]
 def test_success_persists_nonempty_output_and_progress(self):
  self.script("prompt=sys.stdin.read()\nassert '2024-10-13' in prompt\nassert '今日新闻' in prompt\nassert 'model_reasoning_effort=\"medium\"' in sys.argv\nassert 'mcp_servers.fixture.enabled=false' in sys.argv\nprint(json.dumps({'type':'turn.started'}),flush=True)\np=pathlib.Path(sys.argv[sys.argv.index('-o')+1]);p.write_text('待审核：旧文参考，事实待核验。')\nprint(json.dumps({'type':'item.completed','item':{'type':'agent_message','text':'待审核：旧文参考，事实待核验。'}}),flush=True)\nprint(json.dumps({'type':'turn.completed'}),flush=True)\n")
  result=self.run_job()
  self.assertEqual(result['status'],'draft_ready');self.assertIn('旧文',result['result'])
  self.assertIsNone(result['partial_result']);self.assertIsNone(result['error'])
  self.assertTrue((self.root/result['log_folder']/'events.jsonl').is_file())
  self.assertEqual((self.folder/'draft.md').read_text().strip(),result['result'])
 def test_empty_output_does_not_reuse_old_draft(self):
  (self.folder/'draft.md').write_text('previous good draft')
  self.job['result']='previous good draft';desk.save_payload('jobs',self.job)
  self.script("sys.stdin.read()\npathlib.Path(sys.argv[sys.argv.index('-o')+1]).write_text('')\n")
  result=self.run_job()
  self.assertEqual(result['status'],'failed');self.assertEqual(result['error_code'],'empty_output')
  self.assertEqual(result['result'],'previous good draft')
  self.assertEqual((self.folder/'draft.md').read_text(),'previous good draft')
 def test_disconnect_preserves_partial_and_redacts_credentials(self):
  self.script("sys.stdin.read()\nprint(json.dumps({'type':'item.completed','item':{'type':'agent_message','text':'部分草稿'}}),flush=True)\nprint('stream disconnected private-fixture-token',file=sys.stderr,flush=True)\nsys.exit(1)\n")
  result=self.run_job()
  self.assertEqual(result['status'],'failed');self.assertEqual(result['partial_result'],'部分草稿')
  self.assertIn('连接中断',result['error']);self.assertNotIn('private-fixture-token',result['error'])
  self.assertNotIn('private-fixture-token',(self.root/result['log_folder']/'stderr.log').read_text())
 def test_idle_timeout_stops_process_and_keeps_logs(self):
  self.script("sys.stdin.read()\nprint(json.dumps({'type':'turn.started'}),flush=True)\ntime.sleep(20)\n")
  with patch.dict(os.environ,{'MEDIA_DESK_CODEX_IDLE_SECONDS':'1'}):result=self.run_job()
  self.assertEqual(result['status'],'failed');self.assertEqual(result['error_code'],'idle_timeout')
  self.assertTrue((self.root/result['log_folder']/'events.jsonl').read_text())
 def test_active_stream_still_has_total_runtime_limit(self):
  self.script("sys.stdin.read()\nfor x in range(100):\n print(json.dumps({'type':'heartbeat'}),flush=True)\n time.sleep(.1)\n")
  with patch.dict(os.environ,{'MEDIA_DESK_CODEX_TIMEOUT_SECONDS':'1'}):result=self.run_job()
  self.assertEqual(result['error_code'],'total_timeout')
 def test_progress_preserves_concurrent_plan_edits(self):
  job=dict(self.job,stage='制作',notes='Human edit');desk.save_payload('jobs',job)
  desk.update_job('job','attempt-one',progress='working')
  result=desk.tables('jobs')[0]
  self.assertEqual(result['notes'],'Human edit');self.assertEqual(result['stage'],'制作')
  self.assertIsNone(desk.update_job('job','old-attempt',status='failed'))
  self.assertEqual(desk.tables('jobs')[0]['status'],'running')
 def test_running_job_cannot_start_twice(self):
  with patch.object(desk,'codex_status',return_value={'ready':True}):
   with self.assertRaisesRegex(ValueError,'已在运行'):desk.start_codex_job('job')
 def test_retry_clears_previous_failure_and_retains_old_draft(self):
  job=dict(self.job,status='failed',result='previous draft',error='old error',finished_at=desk.now());desk.save_payload('jobs',job)
  with patch.object(desk,'codex_status',return_value={'ready':True}),patch.object(desk.threading,'Thread') as thread:
   result=desk.start_codex_job('job')
  self.assertEqual(result['status'],'running');self.assertIsNone(result['error'])
  self.assertIsNone(result['finished_at']);self.assertEqual(result['result'],'previous draft')
  self.assertNotEqual(result['attempt_id'],'attempt-one');thread.return_value.start.assert_called_once()
 def test_invalid_job_directory_is_rejected(self):
  self.job['folder']='../elsewhere'
  result=self.run_job();self.assertEqual(result['error_code'],'runner_failed')

if __name__=='__main__':unittest.main()
