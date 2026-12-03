#!/bin/zsh
set -e
cd "${0:A:h}"
if command -v python3.12 >/dev/null 2>&1; then
  desk_python=python3.12
else
  desk_python=python3
fi
"$desk_python" -c 'import sys; assert sys.version_info >= (3, 12), "请先安装 Python 3.12 或以上版本"'
if curl -fsS http://127.0.0.1:8765/api/state >/dev/null 2>&1; then
  open http://127.0.0.1:8765
else
  open http://127.0.0.1:8765
  "$desk_python" server.py
fi
