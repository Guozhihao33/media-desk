"""Scheduled daily backups on the persistent disk, retaining seven ZIP snapshots."""
import datetime as dt
from pathlib import Path
import shutil
from tools.migrate import make_bundle


def backup_once(storage):
    storage = Path(storage)
    folder = storage / 'backups'
    folder.mkdir(exist_ok=True)
    folder.chmod(0o700)
    day = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date().isoformat()
    target = folder / (day + '.zip')
    if target.exists():
        return target
    temp = target.with_suffix('.tmp')
    with make_bundle(storage) as buffer, temp.open('wb') as file:
        shutil.copyfileobj(buffer, file)
    temp.chmod(0o600)
    temp.replace(target)
    for old in sorted(folder.glob('*.zip'), reverse=True)[7:]:
        old.unlink()
    return target
