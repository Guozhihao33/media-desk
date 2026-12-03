# Media Desk · 新媒体内容工作台

从热点检索、素材留存、视频拆解到有证据的内容创作。自部署、单人使用，Python + SQLite，原生 HTML/CSS/JavaScript。

**v1.0.0 · 2026-12-03 · MIT**。这是可独立运行的源码发行包；解压后可作为 Git 仓库上传。首次启动为空资料库，未内置爆款、互动量、个人账号或媒体。七组 AI 方向关键词是可编辑示例，不是采集结果。

## 功能

- **热点雷达**：七组核心词与关联词、RSS 匹配、网页/抖音接口检索、链接去重、来源与失败记录。
- **内容素材库**：链接、摘要、标签、素材用途、人工核验、互动历史快照；JSON 分批导入/导出。
- **视频拆解**：上传原片或导入 SRT；Whisper 转写、FFmpeg 镜头候选、302 结构/论点/证据匹配建议；保留原稿并手动校正。
- **内容创作**：选资料生成 `sources.json` 与 `PROMPT.md`；桌面版调用已有 Codex CLI；线上版调用 Responses 接口，或使用 302 文字草稿回退。
- **IP 与音色素材**：上传本人或获授权素材。现有制作器使用 Edge 合成音色，生成配音、字幕、1920×1080 立绘 MP4。
- **排期与归档**：任务状态、排期、发布链接；尚未接入平台自动发布。
- **线上运行**：密码登录、私有文件、CSRF、每日 09:00 Asia/Shanghai 扫描、完整迁移和最近七份每日备份。

数字按接口原文和采集时间保存。缺失用 `null`；`1.2万` 只保留页面缩写，不反推为精确整数。检索命中、模型摘要和结构建议均不等于事实核验。

## 两种运行方式

| 方式 | 目录 | 创作方式 | 每日扫描 | 适用场景 |
|---|---|---|---|---|
| 线上版（主目录） | 本目录 | Responses 中转或 302；也可下载资料包给 Codex | 服务内调度，页面启用后运行 | 自有服务器 / 本机带登录预览 |
| 桌面版 | `desktop/` | 电脑上已配置的 Codex CLI | 手动 `--scan`；不自动安装个人自动化 | 本机素材与 Codex 工作流 |

两版各用独立数据目录，不要同时操作同一个 SQLite 文件。建议先用桌面版试用，再部署线上版。

## 最快试用：桌面版

需要 **Python 3.12**。无接口密钥也能录入真实来源、管理素材、导入字幕和生成创作资料包。

```sh
cd desktop
python3.12 server.py
```

打开 `http://127.0.0.1:8765`；Mac 可双击 `start.command`。桌面核心只用标准库。需要转写、配音、导出时，再安装 `desktop/requirements.txt` 和系统 FFmpeg。详细说明见 [desktop/README.md](desktop/README.md)。

## 本机预览线上版

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-core.txt
.venv/bin/python tools/create_secrets.py --template .env.example --output .env
.venv/bin/python tools/run_local.py --port 8766
```

输入自己设置的至少 12 字符密码，打开 `http://127.0.0.1:8766`。无预置密码。预览工具固定监听回环地址，自动使用 HTTP 本地会话；公网部署使用下面的 Docker + HTTPS 配置。

媒体功能按需安装：`.venv/bin/python -m pip install -r requirements-media.txt`，并在系统安装 FFmpeg（含 `ffprobe`）。Docker 镜像已包含这两部分。

## 部署线上版

准备 Docker Compose、域名与持久磁盘。先按上面步骤生成 `.env`，填写自己的域名和可选接口凭据：

```dotenv
DESK_DOMAIN=desk.example.com
PUBLIC_ORIGIN=https://desk.example.com
```

配置域名 DNS 指向服务器，开放 80/443，再执行：

```sh
docker compose up -d --build
```

Caddy 负责 HTTPS，资料放在独立 `media-data` 卷。**只运行一个服务实例、一个 Gunicorn worker。** 部署与恢复方法见 [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)。本次打包没有购买或部署服务器，Docker 构建尚未在本机执行。

## 第一次配置

1. “账号与 IP”填写自己的账号定位、标签、受众和表达风格。
2. “关键词”把七组示例替换为自己的方向，修改关联延伸词。
3. “来源与日志”配置网页/抖音接口，或先只用公开 RSS。首次密钥保存成功仅代表已配置；以实际检索结果判断连通。
4. 上传本人或已获授权的 IP 图片、声音参考与视频；上传音频不会自动训练声音克隆。
5. 手动扫描并核验结果，选中资料生成创作包，人工审核草稿。
6. 线上版在“来源与日志”点击“启用每日扫描”。每天北京时间 09:00 运行；09:00 后启动会补扫当天一次。

接口参数及功能依赖见 [docs/CONFIGURATION.md](docs/CONFIGURATION.md)。第三方接口可能收费或限制权限，开源包不提供余额、共享密钥或外部服务可用性承诺。

## 验证与开发

```sh
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m unittest discover -s desktop/tests -v
node --check static/app.js
node --check static/login.js
node --check desktop/static/app.js
```

两套 Python 测试应分开执行，避免同名 `server` 模块缓存互相影响。自动测试使用临时目录和接口夹具，不进行付费采集。夹具仅供测试，不会写入正式资料库。实际发行验证结果见 [docs/RELEASE_CHECKS.md](docs/RELEASE_CHECKS.md)。

## 目录

```text
app.py / server.py       线上入口与数据、检索核心
cloud_runtime.py        草稿接口、每日扫描、任务 ZIP
media_engine.py         转写、镜头、结构建议、配音、导出
static/                 网页与通用原创 SVG 占位图
tools/                  密码生成、本机预览、迁移、备份、公开包检查
Dockerfile / compose.yaml / Caddyfile
render.yaml             可选 Render 部署蓝图
requirements*.txt       核心 / 可选媒体依赖
tests/                  线上版测试
desktop/                本机 Codex CLI 版与独立测试
docs/                   配置、部署、贡献和发行验证
LICENSE                 MIT
```

## 开源范围

本包提供项目原创源码与通用 SVG，以 [MIT](LICENSE) 发布；依赖遵循各自许可证，见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。个人 IP、LOGO、音色参考、口播、采集数据库、密钥、会话、历史任务和制作成片不在发行包内。现有工作台的资料不因源码开源而公开。

[贡献说明](CONTRIBUTING.md) · [安全说明](SECURITY.md) · [版本记录](CHANGELOG.md) · [上传开源仓库](docs/PUBLISHING.md)
