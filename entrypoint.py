"""Initialize a fresh mounted disk, then run the app as the unprivileged owner."""
import os
from pathlib import Path

storage = Path(os.environ.get('MEDIA_DESK_STORAGE', '/var/lib/media-desk')).resolve()
storage.mkdir(parents=True, exist_ok=True)
if os.getuid() == 0:
    os.chown(storage, 10001, 10001)
    os.setgroups([])
    os.setgid(10001)
    os.setuid(10001)
os.execvp('gunicorn', ['gunicorn', '-c', 'gunicorn.conf.py', 'wsgi:app'])
