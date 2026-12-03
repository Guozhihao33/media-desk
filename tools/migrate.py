"""Portable private dataset backup. Never bundle provider keys or web sessions."""
import argparse
from contextlib import closing
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import tempfile
import zipfile

MAX_TOTAL = 1024 * 1024 * 1024
TABLES = ['settings', 'items', 'runs', 'jobs', 'assets', 'metric_history', 'audit', 'media_tasks']


def make_bundle(source):
    source = Path(source).resolve()
    result = tempfile.SpooledTemporaryFile(max_size=16 * 1024 * 1024)
    manifest = {'format': 'media-desk-storage-v1', 'files': {}, 'counts': {}}
    with tempfile.TemporaryDirectory() as tmp:
        snapshot = Path(tmp) / 'desk.sqlite3'
        with closing(sqlite3.connect(source / 'data/desk.sqlite3')) as original, closing(sqlite3.connect(snapshot)) as dest:
            original.backup(dest)
            for row in dest.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
                if row[0] not in TABLES and not row[0].startswith('sqlite_'):
                    dest.execute('DROP TABLE "' + row[0].replace('"', '""') + '"')
            dest.execute('CREATE TABLE IF NOT EXISTS media_tasks(id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
            for name in TABLES:
                manifest['counts'][name] = dest.execute('SELECT COUNT(*) FROM ' + name).fetchone()[0]
            dest.commit()
            dest.execute('VACUUM')
            dest.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            dest.execute('PRAGMA journal_mode=DELETE')
        files = [(snapshot, 'data/desk.sqlite3')]
        for folder in ['uploads', 'exports', 'data/provider-responses']:
            base = source / folder
            if base.exists():
                for file in base.rglob('*'):
                    if file.is_file() and not file.is_symlink() and file.resolve().is_relative_to(base.resolve()):
                        files.append((file, file.relative_to(source).as_posix()))
        status = source / 'data/tikhub-status.json'
        if status.is_file():
            files.append((status, 'data/tikhub-status.json'))
        status = source / 'data/douyin-status.json'
        if status.is_file():
            files.append((status, 'data/douyin-status.json'))
        status = source / 'data/web-search-status.json'
        if status.is_file():
            files.append((status, 'data/web-search-status.json'))
        total = 0
        with zipfile.ZipFile(result, 'w', zipfile.ZIP_DEFLATED) as archive:
            for file, name in files:
                content = file.read_bytes()
                total += len(content)
                if total > MAX_TOTAL:
                    raise ValueError('完整迁移包超过 1GB，请通过服务端磁盘迁移。')
                manifest['files'][name] = {'size': len(content), 'sha256': hashlib.sha256(content).hexdigest()}
                archive.writestr(name, content)
            archive.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2))
    result.seek(0)
    return result


def restore_bundle(file, target):
    """Only restore into an empty workspace; validate the whole archive before writing."""
    target = Path(target).resolve()
    db = target / 'data/desk.sqlite3'
    if db.exists():
        with closing(sqlite3.connect(db)) as connection:
            if any(connection.execute('SELECT COUNT(*) FROM ' + name).fetchone()[0] for name in ['items', 'assets', 'jobs', 'runs']):
                raise ValueError('工作空间已有资料；请先备份，迁移包只导入到空工作空间。')
    with zipfile.ZipFile(file) as archive:
        if len(archive.infolist()) > 20000 or sum(info.file_size for info in archive.infolist()) > MAX_TOTAL:
            raise ValueError('迁移包过大。')
        if len(archive.namelist()) != len(set(archive.namelist())):
            raise ValueError('迁移包包含重复路径。')
        manifest = json.loads(archive.read('manifest.json'))
        if manifest.get('format') != 'media-desk-storage-v1' or not isinstance(manifest.get('files'), dict):
            raise ValueError('迁移包格式无效。')
        files = manifest['files']
        if set(archive.namelist()) != set(files) | {'manifest.json'} or 'data/desk.sqlite3' not in files:
            raise ValueError('迁移包文件清单不完整。')
        with tempfile.TemporaryDirectory(dir=target.parent) as temporary:
            staged = Path(temporary)
            for name, metadata in files.items():
                path = PurePosixPath(name)
                allowed = name in ['data/desk.sqlite3', 'data/tikhub-status.json', 'data/douyin-status.json', 'data/web-search-status.json'] or name.startswith(('uploads/', 'exports/', 'data/provider-responses/'))
                if path.is_absolute() or '..' in path.parts or '\\' in name or not allowed:
                    raise ValueError('迁移包包含无效路径。')
                content = archive.read(name)
                if len(content) != metadata['size'] or hashlib.sha256(content).hexdigest() != metadata['sha256']:
                    raise ValueError('迁移包校验失败。')
                dest = staged / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(content)
            testdb = staged / 'data/desk.sqlite3'
            with closing(sqlite3.connect(testdb)) as connection:
                if connection.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise ValueError('数据库完整性校验失败。')
                existing = {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if 'media_tasks' not in existing and 'media_tasks' not in manifest['counts']:
                    connection.execute('CREATE TABLE media_tasks(id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
                    manifest['counts']['media_tasks'] = 0
                for name in TABLES:
                    if connection.execute('SELECT COUNT(*) FROM ' + name).fetchone()[0] != manifest['counts'][name]:
                        raise ValueError('数据库记录数量不匹配。')
                # Store paths are portable. Original provenance remains historical metadata.
                for table in ['assets', 'jobs']:
                    for identifier, payload in connection.execute('SELECT id,payload FROM ' + table):
                        value = json.loads(payload)
                        path = value.get('path' if table == 'assets' else 'folder', '')
                        if PurePosixPath(path).is_absolute() or '..' in PurePosixPath(path).parts or '\\' in path or not path.startswith('uploads/' if table == 'assets' else 'exports/'):
                            raise ValueError('资料路径无效，迁移已停止。')
                connection.commit()
            for name in files:
                dest = (target / name).resolve()
                if not dest.is_relative_to(target):
                    raise ValueError('目标路径越界。')
            # Copy media first. Import business records in one transaction, retaining cloud sessions.
            for name in files:
                if name == 'data/desk.sqlite3':
                    continue
                dest = target / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(staged / name, dest)
            db.parent.mkdir(parents=True, exist_ok=True)
            if db.exists():
                with closing(sqlite3.connect(db)) as connection:
                    connection.execute('ATTACH DATABASE ? AS incoming', (str(testdb),))
                    connection.execute('BEGIN IMMEDIATE')
                    if any(connection.execute('SELECT COUNT(*) FROM ' + name).fetchone()[0] for name in ['items','assets','jobs','runs']):
                        raise ValueError('工作空间已经有资料，迁移已停止。')
                    connection.execute('CREATE TABLE IF NOT EXISTS main.media_tasks(id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
                    for name in TABLES:
                        columns = [row[1] for row in connection.execute('PRAGMA main.table_info(' + name + ')')]
                        incoming = [row[1] for row in connection.execute('PRAGMA incoming.table_info(' + name + ')')]
                        if columns != incoming:
                            raise ValueError('数据库版本不兼容。')
                        connection.execute('DELETE FROM main.' + name)
                        connection.execute('INSERT INTO main.' + name + ' SELECT * FROM incoming.' + name)
                    connection.commit()
            else:
                shutil.copy2(testdb, db)
    return manifest['counts']


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='action', required=True)
    pack = sub.add_parser('pack')
    pack.add_argument('--source', required=True)
    pack.add_argument('--output', required=True)
    restore = sub.add_parser('restore')
    restore.add_argument('--file', required=True)
    restore.add_argument('--target', required=True)
    args = parser.parse_args()
    if args.action == 'pack':
        result = make_bundle(args.source)
        output = Path(args.output)
        with output.open('wb') as dest:
            shutil.copyfileobj(result, dest)
        result.close()
        output.chmod(0o600)
        print(json.dumps({'output': str(output), 'bytes': output.stat().st_size}))
    else:
        target = Path(args.target)
        target.mkdir(parents=True, exist_ok=True)
        print(json.dumps(restore_bundle(args.file, target)))

if __name__ == '__main__':
    main()
