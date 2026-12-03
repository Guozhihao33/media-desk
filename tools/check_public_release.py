"""Fail a source release containing private runtime files or credential literals.

This is a packaging guard, not a general-purpose secret detector. Test fixtures
are permitted in tests only. Always review the explicit release manifest too.
"""
import argparse
import json
from pathlib import Path
import re

PRIVATE_PARTS = {'data', 'storage', 'uploads', 'exports', 'backups', '.git',
                 '.venv', 'venv', 'node_modules', '__pycache__', '.pytest_cache'}
BINARY_SUFFIXES = {'.mp4', '.mov', '.wav', '.mp3', '.m4a', '.sqlite3', '.sqlite',
                   '.db', '.key', '.pem', '.p12', '.pyc', '.zip', '.gz'}


def check(root):
    findings = []
    files = [path for path in root.rglob('*') if path.is_file() or path.is_symlink()]
    for path in files:
        rel = path.relative_to(root)
        private = any(part in PRIVATE_PARTS for part in rel.parts)
        if path.is_symlink() or private or path.suffix in BINARY_SUFFIXES or (
            path.name.startswith('.env') and path.name != '.env.example'
        ):
            findings.append(str(rel) + ': excluded runtime/secret/media path')
            continue
        try:
            text = path.read_text()
        except UnicodeDecodeError:
            findings.append(str(rel) + ': unexpected binary; review before release')
            continue
        patterns = ['/' + r'Users/[^/\s]+/', '/' + 'var/folders/',
                    r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----']
        if 'tests' not in rel.parts:
            patterns += [r'\bsk-[A-Za-z0-9_-]{20,}',
                         r'(?im)^(?:SECRET_KEY|ADMIN_PASSWORD_HASH|[A-Z0-9_]*(?:API_KEY|API_TOKEN))[ \t]*=[ \t]*[\x22\x27]?[A-Za-z0-9+/=_-]{20,}']
        for pattern in patterns:
            for match in re.finditer(pattern, text):
                line = text.count('\n', 0, match.start()) + 1
                findings.append(str(rel) + ':' + str(line) + ': review sensitive literal')
    return files, findings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', nargs='?', default='.')
    args = parser.parse_args()
    root = Path(args.root).resolve()
    files, findings = check(root)
    print(json.dumps({'files_checked': len(files), 'findings': findings}, ensure_ascii=False, indent=2))
    raise SystemExit(bool(findings))


if __name__ == '__main__':
    main()
