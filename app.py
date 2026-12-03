"""Authenticated single-owner cloud app. Run behind HTTPS with one Gunicorn worker."""
import base64
import datetime as dt
import hashlib
import io
import json
import os
import secrets
import sqlite3
import threading
import time
import zipfile
from pathlib import Path
from urllib.parse import urlsplit
from flask import Flask, jsonify, request, send_file, session, redirect
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash
from werkzeug.middleware.proxy_fix import ProxyFix
import server as core
from cloud_runtime import Scheduler, public_state, stored_path, creation_status, run_cloud_job


def create_app(overrides=None):
    app = Flask(__name__, static_folder=None)
    app.config.update(SECRET_KEY=os.environ.get('SECRET_KEY', ''),
                      ADMIN_PASSWORD_HASH=os.environ.get('ADMIN_PASSWORD_HASH', ''),
                      PUBLIC_ORIGIN=(os.environ.get('PUBLIC_ORIGIN') or os.environ.get('RENDER_EXTERNAL_URL', '')).rstrip('/'),
                      SESSION_COOKIE_NAME='media_desk_session', SESSION_COOKIE_SECURE=True,
                      SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax',
                      PERMANENT_SESSION_LIFETIME=dt.timedelta(hours=12),
                      MAX_CONTENT_LENGTH=112 * 1024 * 1024,
                      SCHEDULER_ENABLED=os.environ.get('SCHEDULER_ENABLED', 'true').lower() == 'true')
    if overrides:
        app.config.update(overrides)
    if len(app.config['SECRET_KEY']) < 32 or not app.config['ADMIN_PASSWORD_HASH']:
        raise RuntimeError('启动前必须配置 SECRET_KEY 和 ADMIN_PASSWORD_HASH；可用 tools/create_secrets.py 生成。')
    if not app.config['PUBLIC_ORIGIN'] and not app.config.get('TESTING'):
        raise RuntimeError('请设置 PUBLIC_ORIGIN 为实际 HTTPS 域名。')
    origin = urlsplit(app.config['PUBLIC_ORIGIN'])
    if origin.scheme != 'https' and app.config['SESSION_COOKIE_SECURE'] and not app.config.get('TESTING'):
        raise RuntimeError('线上 PUBLIC_ORIGIN 必须使用 HTTPS。')
    core.init()
    with core.conn() as connection:
        connection.executescript('''
CREATE TABLE IF NOT EXISTS web_sessions(id TEXT PRIMARY KEY,expires_at REAL NOT NULL,password_version TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS login_limits(key TEXT PRIMARY KEY,count INTEGER NOT NULL,reset_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS job_launches(job_id TEXT PRIMARY KEY,started_at TEXT NOT NULL);
''')
    # Threads do not survive a process restart. Preserve records, mark interrupted work clearly.
    for table in ['runs', 'jobs', 'media_tasks']:
        for row in core.tables(table):
            if row.get('status') == 'running':
                row.update(status='failed', finished_at=core.now(), error='服务重启中断了任务；原记录与资料保留，请手动重试。')
                core.save_payload(table, row)
    scheduler = Scheduler(app.config['SCHEDULER_ENABLED'])
    app.extensions['scheduler'] = scheduler
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
    password_version = hashlib.sha256(app.config['ADMIN_PASSWORD_HASH'].encode()).hexdigest()

    def auth_ok():
        sid = session.get('sid')
        if not sid:
            return False
        with core.conn() as connection:
            record = connection.execute('SELECT expires_at,password_version FROM web_sessions WHERE id=?', (sid,)).fetchone()
        return bool(record and record['expires_at'] > time.time() and record['password_version'] == password_version)

    def json_body():
        value = request.get_json(silent=True)
        if not isinstance(value, dict):
            raise ValueError('请提交 JSON 对象。')
        return value

    def csrf_ok():
        token = request.headers.get('X-CSRF-Token', '')
        expected = session.get('csrf', '')
        return bool(token and expected and secrets.compare_digest(token, expected))

    @app.before_request
    def gate():
        if request.path == '/healthz':
            return None
        expected = app.config['PUBLIC_ORIGIN']
        actual_origin = request.headers.get('Origin')
        # Validate canonical host independently of forwarded host headers.
        if expected and request.host != urlsplit(expected).netloc:
            return jsonify(error='访问域名与服务配置不一致。'), 400
        if request.method not in ['GET', 'HEAD', 'OPTIONS'] and actual_origin and actual_origin != expected:
            return jsonify(error='请求来源不被允许。'), 403
        if request.path.startswith(('/api/','/uploads/','/exports/')) and request.method == 'OPTIONS':
            return jsonify(error='不支持跨站预检。'), 403
        public = request.path in ['/', '/login', '/api/session', '/api/login'] or request.path.startswith('/static/')
        if not public and not auth_ok():
            return jsonify(error='登录已过期，请重新登录。'), 401
        if request.method not in ['GET', 'HEAD', 'OPTIONS'] and request.path != '/api/login' and not csrf_ok():
            return jsonify(error='页面凭证已过期，请刷新后重试。'), 403

    @app.after_request
    def headers(response):
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Cache-Control'] = 'no-store'
        response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; media-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        if app.config['SESSION_COOKIE_SECURE']:
            response.headers['Strict-Transport-Security'] = 'max-age=31536000'
        return response

    @app.errorhandler(Exception)
    def error(exc):
        if isinstance(exc, HTTPException):
            return jsonify(error='文件过大，单次请求上限 112MB。' if exc.code == 413 else '未找到内容或请求格式无效。'), exc.code
        if isinstance(exc, (core.TikHubError, core.DouyinProviderError)):
            return jsonify(error=str(exc), provider_status=exc.code), 429 if exc.code == 429 else 400
        if isinstance(exc, (ValueError, KeyError, TypeError)):
            message = str(exc)
            for key in [core.tikhub_key(), core.justone_key(), os.environ.get('CREATION_API_KEY', ''), os.environ.get('BRAVE_SEARCH_API_KEY', '')]:
                if key:
                    message = message.replace(key, '[REDACTED]')
            return jsonify(error=message[:400]), 400
        return jsonify(error='服务暂时无法完成操作；资料已保留，请稍后重试。'), 500

    @app.get('/healthz')
    def health():
        with core.conn() as connection:
            connection.execute('SELECT 1')
        return jsonify(status='ok')

    @app.get('/')
    def index():
        return send_file(core.CODE_ROOT / 'static/index.html') if auth_ok() else redirect('/login')

    @app.get('/login')
    def login_page():
        return redirect('/') if auth_ok() else send_file(core.CODE_ROOT / 'static/login.html')

    @app.get('/static/<path:name>')
    def static_file(name):
        base = (core.CODE_ROOT / 'static').resolve()
        path = (base / name).resolve()
        if not path.is_relative_to(base) or not path.is_file():
            return jsonify(error='未找到内容。'), 404
        return send_file(path)

    @app.get('/api/session')
    def session_info():
        logged = auth_ok()
        return jsonify(authenticated=logged, csrf=session.get('csrf') if logged else None)

    @app.post('/api/login')
    def login():
        data = json_body()
        # Both one-IP and global caps apply. Stored in SQLite so restart cannot reset them.
        moment = time.time()
        keys = ['ip:' + hashlib.sha256((request.remote_addr or 'unknown').encode()).hexdigest(), 'all']
        with core.conn() as connection:
            connection.execute('BEGIN IMMEDIATE')
            for key, limit in zip(keys, [8, 40]):
                row = connection.execute('SELECT count,reset_at FROM login_limits WHERE key=?', (key,)).fetchone()
                if row and row['reset_at'] > moment and row['count'] >= limit:
                    return jsonify(error='尝试过于频繁，请 15 分钟后重试。'), 429
            for key in keys:
                row = connection.execute('SELECT count,reset_at FROM login_limits WHERE key=?', (key,)).fetchone()
                count = row['count'] + 1 if row and row['reset_at'] > moment else 1
                reset = row['reset_at'] if row and row['reset_at'] > moment else moment + 900
                connection.execute('INSERT OR REPLACE INTO login_limits VALUES(?,?,?)', (key, count, reset))
        password = data.get('password', '')
        if not isinstance(password, str) or len(password) > 512 or not check_password_hash(app.config['ADMIN_PASSWORD_HASH'], password):
            return jsonify(error='密码不正确。'), 401
        sid = secrets.token_urlsafe(32)
        expires = moment + app.config['PERMANENT_SESSION_LIFETIME'].total_seconds()
        with core.conn() as connection:
            connection.execute('DELETE FROM web_sessions WHERE expires_at<?', (moment,))
            connection.execute('INSERT INTO web_sessions VALUES(?,?,?)', (sid, expires, password_version))
        session.clear()
        session.update(sid=sid, csrf=secrets.token_urlsafe(32))
        session.permanent = True
        return jsonify(ok=True, csrf=session['csrf'])

    @app.post('/api/logout')
    def logout():
        with core.conn() as connection:
            connection.execute('DELETE FROM web_sessions WHERE id=?', (session.get('sid'),))
        session.clear()
        return jsonify(ok=True)

    @app.get('/api/state')
    @app.get('/api/export')
    def state():
        result = public_state(scheduler)
        if request.path == '/api/export':
            return app.response_class(core.j(result), mimetype='application/json', headers={'Content-Disposition': 'attachment; filename="media-desk-backup.json"'})
        return jsonify(result)

    @app.post('/api/<path:action>')
    def action(action):
        data = json_body()
        if action == 'settings':
            if 'schedule' in data:
                if not isinstance(data['schedule'], dict) or not isinstance(data['schedule'].get('enabled'), bool):
                    raise ValueError('每日扫描开关需要布尔值。')
                data['schedule'] = {**core.settings()['schedule'], 'enabled': data['schedule']['enabled'], 'time': '09:00', 'timezone': 'Asia/Shanghai'}
                data['cloud_ready'] = True
            return jsonify(core.set_settings(data))
        if action == 'items':
            return jsonify(core.put_item(data)[0])
        if action == 'import':
            rows = data.get('items', [])
            if not isinstance(rows, list) or len(rows) > 200:
                raise ValueError('每批最多导入 200 条。')
            added = duplicates = 0
            for row in rows:
                _, duplicate = core.put_item(row)
                added += not duplicate
                duplicates += duplicate
            return jsonify(added=added, duplicates=duplicates)
        if action == 'scan':
            return jsonify(core.start_scan())
        if action == 'search/connection':
            return jsonify(core.save_search_connection(data))
        if action == 'search/web':
            return jsonify(core.collect_web_search(data))
        if action == 'douyin/connection':
            return jsonify(core.save_douyin_connection(data))
        if action == 'douyin/metrics':
            return jsonify(core.refresh_douyin_item(data.get('item_id')))
        if action == 'tikhub/metrics':
            return jsonify(core.refresh_tikhub_item(data.get('item_id')))
        if action in ['douyin/search', 'tikhub/search']:
            rows = core.douyin_search(data.get('query', '')) if action == 'douyin/search' else core.tikhub_search(data.get('query', ''))
            added = duplicates = 0
            for row in rows:
                existing = next((item for item in core.all_items() if item['url'] == row['url']), None)
                _, duplicate = core.put_item(core.merge_observation(row, existing))
                added += not duplicate
                duplicates += duplicate
            return jsonify(found=len(rows), added=added, duplicates=duplicates)
        if action == 'subtitles':
            item = next((item for item in core.all_items() if item['id'] == data.get('item_id')), None)
            if not item:
                raise ValueError('请先保存视频来源。')
            item.update(segments=core.parse_srt(data['text']), transcript_basis='用户导入 SRT，文本与视频一致性待核验')
            return jsonify(core.put_item(item)[0])
        if action == 'upload':
            return jsonify(core.upload(data))
        if action == 'video/analyze':
            from media_engine import start_analysis
            return jsonify(start_analysis(data))
        if action == 'media/render':
            from media_engine import start_render
            return jsonify(start_render(data))
        if action == 'packet':
            return jsonify(core.packet(data))
        if action == 'run-codex':
            job = next((row for row in core.tables('jobs') if row['id'] == data.get('id')), None)
            if not job:
                raise ValueError('任务不存在。')
            if not creation_status()['ready']:
                raise ValueError('云端中转尚未配置；任务包已保留。')
            with core.conn() as connection:
                connection.execute('BEGIN IMMEDIATE')
                current = connection.execute('SELECT payload FROM jobs WHERE id=?', (job['id'],)).fetchone()
                job = json.loads(current['payload'])
                if job.get('status') == 'running':
                    raise ValueError('任务已在运行。')
                job.update(status='running', started_at=core.now())
                connection.execute('UPDATE jobs SET payload=? WHERE id=?', (core.j(job), job['id']))
            threading.Thread(target=run_cloud_job, args=(job,), daemon=True).start()
            return jsonify(job)
        if action == 'plan':
            job = next((row for row in core.tables('jobs') if row['id'] == data.get('id')), None)
            if not job:
                raise ValueError('任务不存在。')
            stage = data.get('stage', '选题')
            if stage not in ['选题', '制作', '待发布', '已发布']:
                raise ValueError('任务阶段无效。')
            job.update(stage=stage, planned_at=data.get('planned_at'), publish_url=data.get('publish_url', ''), notes=data.get('notes', ''))
            return jsonify(core.save_payload('jobs', job))
        raise ValueError('未知操作。')

    @app.get('/uploads/<path:name>')
    @app.get('/exports/<path:name>')
    def private_file(name):
        prefix = request.path.split('/')[1]
        path = stored_path(prefix + '/' + name, prefix)
        if not path.is_file():
            return jsonify(error='未找到内容。'), 404
        suffix = path.suffix.lower()
        inline = suffix in ['.png', '.jpg', '.jpeg', '.webp', '.mp3', '.wav', '.m4a', '.mp4', '.mov']
        return send_file(path, as_attachment=not inline, conditional=True)

    @app.post('/api/restore')
    def restore():
        from tools.migrate import restore_bundle
        upload = request.files.get('backup')
        if not upload:
            raise ValueError('请选择完整迁移 ZIP。')
        if not core.SCAN_LOCK.acquire(blocking=False):
            raise ValueError('扫描正在运行，请结束后再迁移。')
        try:
            if any(job.get('status') == 'running' for job in core.tables('jobs')):
                raise ValueError('创作任务正在运行，请结束后再迁移。')
            counts = restore_bundle(upload.stream, core.ROOT)
            core.set_settings({'cloud_ready': True})
            core.audit('workspace_restored', counts)
            return jsonify(ok=True, counts=counts)
        finally:
            core.SCAN_LOCK.release()

    @app.get('/api/backup')
    def backup():
        """Download a full backup; keys, login sessions and password hashes are excluded."""
        from tools.migrate import make_bundle
        buffer = make_bundle(core.ROOT)
        return send_file(buffer, mimetype='application/zip', as_attachment=True, download_name='media-desk-backup.zip')

    @app.get('/api/jobs/<job_id>/bundle')
    def download_job(job_id):
        from cloud_runtime import job_bundle
        job = next((row for row in core.tables('jobs') if row['id'] == job_id), None)
        if not job:
            raise ValueError('任务不存在。')
        return send_file(job_bundle(job), mimetype='application/zip', as_attachment=True,
                         download_name='creation-' + job_id + '.zip')

    scheduler.start()
    return app
