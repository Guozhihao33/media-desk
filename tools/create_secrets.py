"""Write deploy-time secrets locally; prompts hide the owner's chosen password."""
import argparse
import getpass
import os
from pathlib import Path
import secrets
import tomllib
from werkzeug.security import generate_password_hash

parser = argparse.ArgumentParser()
parser.add_argument('--output', default='.env')
parser.add_argument('--template', help='可选：从 .env.example 合并非敏感默认配置')
parser.add_argument('--codex-config', help='可选：复用本机 Codex 自定义中转配置，不输出密钥')
parser.add_argument('--ai302-key', help='可选：复用已有 302.AI 密钥文件')
parser.add_argument('--justone-key', help='可选：复用已有 JustOneAPI Token 文件')
parser.add_argument('--tikhub-key', help='可选：复用已有 TikHub 密钥文件')
args = parser.parse_args()
path = Path(args.output)
if path.exists():
    raise SystemExit('目标文件已存在；为避免覆盖密钥，请选择其他路径。')
password = getpass.getpass('设置线上工作台密码（至少12字符）：')
if len(password) < 12:
    raise SystemExit('密码至少12字符。')
if password != getpass.getpass('再次输入密码：'):
    raise SystemExit('两次密码不同。')
text = 'SECRET_KEY=' + secrets.token_urlsafe(48) + "\nADMIN_PASSWORD_HASH='" + generate_password_hash(password) + "'\n"
def env_line(name, value):
    if any(char in str(value) for char in ['\n','\r',"'"]):
        raise SystemExit('配置中包含无法保存的字符，请在云平台手动填写。')
    return name + "='" + str(value) + "'\n"
if args.codex_config:
    config = tomllib.loads(Path(args.codex_config).expanduser().read_text())
    profile = config.get('profiles', {}).get(config.get('profile'), {})
    provider = profile.get('model_provider', config.get('model_provider', 'openai'))
    entry = config.get('model_providers', {}).get(provider, {})
    key = entry.get('experimental_bearer_token') or os.environ.get(entry.get('env_key', ''), '')
    if provider == 'openai' or not key or not entry.get('base_url') or entry.get('wire_api') != 'responses':
        raise SystemExit('未发现可复用的自定义 Responses 中转，请在云平台手动填写。')
    text += env_line('CREATION_API_BASE', entry['base_url'])
    text += env_line('CREATION_API_KEY', key)
    text += env_line('CREATION_MODEL', profile.get('model', config.get('model', '')))
for name, file in [('AI302_API_KEY', args.ai302_key), ('JUSTONE_API_TOKEN', args.justone_key)]:
    if file:
        text += env_line(name, Path(file).expanduser().read_text().strip())
if args.tikhub_key:
    text += env_line('TIKHUB_API_KEY', Path(args.tikhub_key).expanduser().read_text().strip())
if args.template:
    generated = dict(line.split('=', 1) for line in text.splitlines())
    merged = []
    for line in Path(args.template).read_text().splitlines():
        name = line.split('=', 1)[0] if '=' in line and not line.lstrip().startswith('#') else None
        merged.append(name + '=' + generated.pop(name) if name in generated else line)
    merged.extend(name + '=' + value for name, value in generated.items())
    text = '\n'.join(merged) + '\n'
fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
with os.fdopen(fd, 'w') as file:
    file.write(text)
print('部署密钥已保存到 ' + str(path.resolve()) + '，不会显示在终端。')
