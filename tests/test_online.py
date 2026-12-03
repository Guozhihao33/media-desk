"""Cloud boundary tests use temporary storage and fake provider responses only."""
import datetime as dt
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server as core
import app as web
import cloud_runtime as cloud
from tools.migrate import make_bundle, restore_bundle
from tools.backup import backup_once
from werkzeug.security import generate_password_hash

PASSWORD = 'fixture-password-012345'
HASH = generate_password_hash(PASSWORD, method='scrypt:1024:8:1')
ORIGIN = 'https://desk.example'


class CloudTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / 'store'
        self.previous = core.ROOT, core.DB
        core.ROOT, core.DB = self.root, self.root / 'data/desk.sqlite3'
        self.env = patch.dict(os.environ, {}, clear=True)
        self.env.start()
        self.app = web.create_app({'TESTING': True, 'SECRET_KEY': 'test-only-' * 6,
                                  'ADMIN_PASSWORD_HASH': HASH, 'PUBLIC_ORIGIN': ORIGIN,
                                  'SCHEDULER_ENABLED': False})
        self.client = self.app.test_client()

    def tearDown(self):
        self.env.stop()
        core.ROOT, core.DB = self.previous
        self.temp.cleanup()

    def get(self, url, **kw):
        response = self.client.get(url, base_url=ORIGIN, **kw)
        self.addCleanup(response.close)
        return response

    def post(self, url, data, token=None, **kw):
        headers = {'Origin': ORIGIN}
        if token is not None:
            headers['X-CSRF-Token'] = token
        headers.update(kw.pop('headers', {}))
        return self.client.post(url, json=data, base_url=ORIGIN, headers=headers, **kw)

    def login(self):
        result = self.post('/api/login', {'password': PASSWORD})
        self.assertEqual(result.status_code, 200)
        return result.json['csrf']

    def source(self):
        return core.put_item({'title': 'Verified test fixture', 'url': 'https://example.org/source',
                              'excerpt': 'A claim requiring review.', 'verification': 'source_seen'})[0]

    def test_anonymous_private_routes_are_blocked(self):
        for url in ['/api/state', '/api/export', '/api/backup', '/uploads/a.png', '/exports/a/PROMPT.md', '/api/jobs/a/bundle']:
            self.assertEqual(self.get(url).status_code, 401, url)
        self.assertEqual(self.post('/api/items', {}).status_code, 401)
        self.assertEqual(self.get('/').location, '/login')
        self.assertEqual(self.get('/login').status_code, 200)
        self.assertEqual(self.get('/static/login.js').status_code, 200)
        self.assertEqual(self.get('/healthz').json, {'status': 'ok'})

    def test_secure_cookie_headers_and_session_bootstrap(self):
        result = self.post('/api/login', {'password': PASSWORD})
        cookie = result.headers['Set-Cookie']
        for flag in ['Secure', 'HttpOnly', 'SameSite=Lax']:
            self.assertIn(flag, cookie)
        status = self.get('/api/session')
        self.assertTrue(status.json['authenticated'])
        self.assertEqual(status.json['csrf'], result.json['csrf'])
        self.assertIn("frame-ancestors 'none'", status.headers['Content-Security-Policy'])
        self.assertEqual(self.get('/').status_code, 200)

    def test_csrf_and_cross_origin_write_rejected(self):
        token = self.login()
        self.assertEqual(self.post('/api/settings', {}).status_code, 403)
        self.assertEqual(self.post('/api/settings', {}, 'wrong').status_code, 403)
        self.assertEqual(self.post('/api/settings', {}, token, headers={'Origin':'https://evil.example'}).status_code, 403)
        self.assertEqual(self.post('/api/settings', {}, token).status_code, 200)

    def test_search_configuration_and_collection_require_login_and_csrf(self):
        self.assertEqual(self.post('/api/search/connection', {'provider':'302','token':'fixture-only-key'}).status_code,401)
        token=self.login()
        self.assertEqual(self.post('/api/search/connection', {'provider':'302','token':'fixture-only-key'}).status_code,403)
        result=self.post('/api/search/connection', {'provider':'302','token':'fixture-only-key'},token)
        self.assertEqual(result.status_code,200)
        self.assertTrue(result.json['configured'])
        self.assertNotIn('fixture-only-key',self.get('/api/state').get_data(as_text=True))
        with patch.object(core,'collect_web_search',return_value={'found':0,'added':0,'duplicates':0}) as collect:
            self.assertEqual(self.post('/api/search/web', {'query':'AI'}).status_code,403)
            collect.assert_not_called()
            self.assertEqual(self.post('/api/search/web', {'query':'AI'},token).status_code,200)
            collect.assert_called_once_with({'query':'AI'})

    def test_media_actions_require_login_csrf_and_preserve_payload(self):
        import media_engine as media
        for endpoint, method in [('/api/video/analyze','start_analysis'),('/api/media/render','start_render')]:
            self.assertEqual(self.post(endpoint, {}).status_code,401)
        token=self.login()
        for endpoint, method in [('/api/video/analyze','start_analysis'),('/api/media/render','start_render')]:
            with patch.object(media,method,return_value={'id':'test-only','status':'running'}) as start:
                self.assertEqual(self.post(endpoint,{}).status_code,403)
                start.assert_not_called()
                payload={'item_id':'source'} if method=='start_analysis' else {'title':'reviewed','text':'approved','type':'render'}
                self.assertEqual(self.post(endpoint,payload,token).status_code,200)
                start.assert_called_once_with(payload)

    def test_logout_revokes_cookie_replay(self):
        token = self.login()
        cookie = self.client.get_cookie('media_desk_session', domain='desk.example').value
        self.assertEqual(self.post('/api/logout', {}, token).status_code, 200)
        replay = self.app.test_client()
        replay.set_cookie('media_desk_session', cookie, domain='desk.example')
        self.assertEqual(replay.get('/api/state', base_url=ORIGIN).status_code, 401)

    def test_changing_password_hash_invalidates_old_sessions(self):
        self.login()
        cookie = self.client.get_cookie('media_desk_session', domain='desk.example').value
        changed = web.create_app({**self.app.config, 'ADMIN_PASSWORD_HASH': generate_password_hash('changed', method='scrypt:1024:8:1')})
        client = changed.test_client()
        client.set_cookie('media_desk_session', cookie, domain='desk.example')
        self.assertEqual(client.get('/api/state', base_url=ORIGIN).status_code, 401)

    def test_wrong_password_rate_limit_survives_repeated_requests(self):
        for n in range(8):
            self.assertEqual(self.post('/api/login', {'password': 'bad'}).status_code, 401)
        self.assertEqual(self.post('/api/login', {'password': PASSWORD}).status_code, 429)

    def test_host_and_preflight_guards(self):
        self.assertEqual(self.client.get('/api/session', base_url='https://evil.example').status_code, 400)
        self.assertEqual(self.client.options('/api/items', base_url=ORIGIN).status_code, 403)

    def test_static_and_private_path_containment(self):
        self.login()
        for url in ['/static/../app.py', '/uploads/../data/desk.sqlite3', '/exports/../data/desk.sqlite3']:
            self.assertIn(self.get(url).status_code, [400, 404])
        secret = self.root / 'data/private.txt'
        secret.write_text('private')
        (self.root / 'uploads/leak.txt').symlink_to(secret)
        self.assertEqual(self.get('/uploads/leak.txt').status_code, 400)

    def test_credentials_absent_from_state_and_full_backup(self):
        self.login()
        secret = 'fixture-secret-never-export'
        (self.root / 'data/tikhub.key').write_text(secret)
        with patch.dict(os.environ, {'CREATION_API_KEY': secret, 'CREATION_API_BASE':'https://relay.example/v1', 'CREATION_MODEL':'fixture'}):
            self.assertNotIn(secret, self.get('/api/state').text)
            self.assertNotIn(secret, self.get('/api/export').text)
            buffer = self.get('/api/backup').data
        with zipfile.ZipFile(io.BytesIO(buffer)) as archive:
            self.assertNotIn('data/tikhub.key', archive.namelist())
            db = self.root / 'snapshot.db'
            db.write_bytes(archive.read('data/desk.sqlite3'))
            with sqlite3.connect(db) as connection:
                names = [x[0] for x in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            self.assertNotIn('web_sessions', names)
            self.assertNotIn('login_limits', names)
            for name in archive.namelist():
                self.assertNotIn(secret.encode(), archive.read(name))

    def test_backup_roundtrip_preserves_sources_media_history_jobs(self):
        source = self.source()
        asset = core.upload({'name':'voice.mp3', 'base64':'dGVzdA==', 'category':'voice'})
        job = core.packet({'item_ids':[source['id']], 'brief':'Use sources only.'})
        bundle = make_bundle(self.root)
        self.addCleanup(bundle.close)
        target = Path(self.temp.name) / 'restore'
        target.mkdir()
        counts = restore_bundle(bundle, target)
        self.assertEqual(counts['items'], 1)
        self.assertEqual(counts['assets'], 1)
        self.assertEqual(counts['jobs'], 1)
        self.assertEqual((target / asset['path']).read_bytes(), b'test')
        self.assertTrue((target / job['folder'] / 'sources.json').exists())
        with self.assertRaises(ValueError):
            bundle.seek(0)
            restore_bundle(bundle, target)

    def test_restore_endpoint_keeps_logged_in_session(self):
        self.source()
        packed = make_bundle(self.root)
        with core.conn() as connection:
            connection.execute('DELETE FROM items')
        token = self.login()
        result = self.client.post('/api/restore', data={'backup': (packed,'migration.zip')}, base_url=ORIGIN,
                                  headers={'X-CSRF-Token':token, 'Origin':ORIGIN})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json['counts']['items'], 1)
        self.assertTrue(self.get('/api/session').json['authenticated'])
        self.assertTrue(core.settings()['cloud_ready'])

    def corrupt_bundle(self, mode):
        self.source()
        source = make_bundle(self.root)
        self.addCleanup(source.close)
        result = io.BytesIO()
        with zipfile.ZipFile(source) as original, zipfile.ZipFile(result,'w') as output:
            manifest = json.loads(original.read('manifest.json'))
            for name in original.namelist():
                if name == 'manifest.json':
                    continue
                data = original.read(name)
                if mode == 'tamper' and name == 'data/desk.sqlite3':
                    data = b'tampered'
                output.writestr(name, data)
            if mode == 'traversal':
                data = b'bad'
                manifest['files']['uploads/../../escaped']={'size':3,'sha256':hashlib.sha256(data).hexdigest()}
                output.writestr('uploads/../../escaped',data)
            output.writestr('manifest.json',json.dumps(manifest))
        result.seek(0)
        return result

    def test_tampered_and_traversal_archives_leave_target_empty(self):
        for mode in ['tamper','traversal']:
            bundle = self.corrupt_bundle(mode)
            target = Path(self.temp.name) / mode
            target.mkdir()
            with self.assertRaises(ValueError):
                restore_bundle(bundle,target)
            self.assertFalse((target/'data/desk.sqlite3').exists())
            self.assertFalse((target.parent/'escaped').exists())

    def test_portable_job_zip_contains_actual_assets(self):
        self.login()
        source = self.source()
        asset = core.upload({'name':'voice.mp3','category':'voice','base64':'dGVzdA=='})
        job = core.packet({'item_ids':[source['id']]})
        result = self.get('/api/jobs/'+job['id']+'/bundle')
        self.assertEqual(result.status_code,200)
        with zipfile.ZipFile(io.BytesIO(result.data)) as archive:
            self.assertEqual(archive.read(asset['path']), b'test')
            payload=json.loads(archive.read('sources.json'))
            self.assertNotIn('absolute_path',payload['assets'][0])
            self.assertTrue(payload['assets'][0]['available'])

    def test_schedule_shanghai_boundary_once_per_day_across_restart(self):
        core.set_settings({'cloud_ready': True, 'schedule': {**core.settings()['schedule'], 'enabled': True}})
        scheduler = cloud.Scheduler(True)
        with patch.object(core,'start_scan',side_effect=[{'id':'one'},{'id':'two'}]) as start:
            self.assertIsNone(scheduler.tick(dt.datetime(2026,12,1,0,59,tzinfo=dt.timezone.utc)))
            self.assertEqual(scheduler.tick(dt.datetime(2026,12,1,1,0,tzinfo=dt.timezone.utc)),{'id':'one'})
            self.assertIsNone(cloud.Scheduler(True).tick(dt.datetime(2026,12,1,10,0,tzinfo=dt.timezone.utc)))
            self.assertEqual(scheduler.tick(dt.datetime(2026,12,2,1,0,tzinfo=dt.timezone.utc)),{'id':'two'})
            self.assertEqual(start.call_count,2)

    def test_schedule_waits_for_migration_and_respects_pause(self):
        scheduler=cloud.Scheduler(True)
        at=dt.datetime(2026,12,1,9,tzinfo=core.TZ)
        with patch.object(core,'start_scan') as start:
            self.assertIsNone(scheduler.tick(at))
            core.set_settings({'cloud_ready':True,'schedule':{'enabled':False}})
            self.assertIsNone(scheduler.tick(at))
            start.assert_not_called()

    def test_schedule_busy_retry_does_not_consume_day(self):
        core.set_settings({'cloud_ready': True, 'schedule': {**core.settings()['schedule'], 'enabled': True}})
        scheduler=cloud.Scheduler(True)
        at=dt.datetime(2026,12,1,9,tzinfo=core.TZ)
        with patch.object(core,'start_scan',side_effect=[ValueError('busy'),{'id':'retry'}]):
            self.assertIsNone(scheduler.tick(at))
            self.assertEqual(scheduler.tick(at),{'id':'retry'})

    def test_relay_payload_and_redaction(self):
        source=self.source()
        job=core.packet({'item_ids':[source['id']]})
        secret='fixture-relay-key'
        provider=MagicMock()
        provider.open.return_value.__enter__.return_value.read.return_value=json.dumps({'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':'Draft '+secret}]}]}).encode()
        with patch.dict(os.environ,{'CREATION_API_KEY':secret,'CREATION_API_BASE':'https://relay.example/v1','CREATION_MODEL':'fixture'}), patch.object(core,'safe_url'), patch.object(cloud.urllib.request,'build_opener',return_value=provider):
            cloud.run_cloud_job(job)
        req=provider.open.call_args.args[0]
        self.assertFalse(json.loads(req.data)['store'])
        self.assertIn('图片/音频未作为模型输入',json.loads(req.data)['input'])
        self.assertEqual(job['status'],'draft_ready')
        self.assertNotIn(secret,job['result'])
        self.assertNotIn(secret,(self.root/job['folder']/'draft.md').read_text())

    def test_relay_rejects_non_https_and_incomplete_results(self):
        source=self.source()
        job=core.packet({'item_ids':[source['id']]})
        with patch.dict(os.environ,{'CREATION_API_KEY':'fixture','CREATION_API_BASE':'http://relay.example/v1','CREATION_MODEL':'fixture'}):
            cloud.run_cloud_job(job)
        self.assertEqual(job['status'],'failed')
        for data in [{'status':'incomplete','output':[]},{'status':'completed','output':[]}]:
            with self.assertRaises(ValueError):
                cloud.response_text(data)

    def test_missing_relay_refuses_job_without_losing_packet(self):
        token=self.login()
        source=self.source()
        job=core.packet({'item_ids':[source['id']]})
        result=self.post('/api/run-codex',{'id':job['id']},token)
        self.assertEqual(result.status_code,400)
        self.assertEqual(core.tables('jobs')[0]['status'],'packet_ready')

    def test_job_launch_claim_rejects_duplicates(self):
        token=self.login()
        source=self.source()
        job=core.packet({'item_ids':[source['id']]})
        with patch.dict(os.environ,{'CREATION_API_KEY':'fixture','CREATION_API_BASE':'https://relay.example/v1','CREATION_MODEL':'fixture'}), patch.object(web.threading,'Thread') as thread:
            self.assertEqual(self.post('/api/run-codex',{'id':job['id']},token).status_code,200)
            self.assertEqual(self.post('/api/run-codex',{'id':job['id']},token).status_code,400)
            self.assertEqual(thread.call_count,1)

    def test_restart_marks_interrupted_jobs_failed(self):
        core.save_payload('jobs',{'id':'interrupted','status':'running'})
        web.create_app(dict(self.app.config))
        job=core.tables('jobs')[0]
        self.assertEqual(job['status'],'failed')
        self.assertIn('重启',job['error'])

    def test_daily_backup_is_idempotent(self):
        self.source()
        backup_once(self.root)
        backup_once(self.root)
        self.assertEqual(len(list((self.root/'backups').glob('*.zip'))),1)


if __name__=='__main__':
    unittest.main()
