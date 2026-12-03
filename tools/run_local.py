"""Preview the authenticated app on loopback using a local environment file."""
import argparse
import json
import os
from pathlib import Path
import re
import sys


def load_env(path):
    if not path.is_file():
        raise ValueError('请先用 tools/create_secrets.py 创建本地 .env。')
    for number, raw in enumerate(path.read_text().splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        name, separator, value = line.partition('=')
        if not separator or not re.fullmatch(r'[A-Z][A-Z0-9_]*', name):
            raise ValueError('环境文件第 %d 行格式无效。' % number)
        value = value.strip()
        if value.startswith('"'):
            value = json.loads(value)
        elif value.startswith("'"):
            if not value.endswith("'") or len(value) < 2:
                raise ValueError('环境文件第 %d 行引号不完整。' % number)
            value = value[1:-1]
        os.environ.setdefault(name, value)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env', default='.env')
    parser.add_argument('--port', type=int, default=8766)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error('端口需在 1024–65535 之间。')
    try:
        load_env(Path(args.env).resolve())
    except ValueError as exc:
        parser.error(str(exc))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from app import create_app
    origin = 'http://127.0.0.1:' + str(args.port)
    app = create_app({'PUBLIC_ORIGIN': origin, 'SESSION_COOKIE_SECURE': False})
    print('本机预览：' + origin, flush=True)
    app.run(host='127.0.0.1', port=args.port, debug=False, use_reloader=False)


if __name__ == '__main__':
    main()
