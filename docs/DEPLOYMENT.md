# 部署与恢复

## Docker Compose

主目录是线上版。需要 Docker Compose、已解析到服务器的域名、可入站的 80/443 端口。

1. 在信任的本机用 Python 3.12 创建虚拟环境并安装 `requirements-core.txt`。
2. 运行 `python tools/create_secrets.py --template .env.example --output .env`，设置至少 12 字符密码。
3. 编辑 `.env` 的 `PUBLIC_ORIGIN=https://你的域名` 和 `DESK_DOMAIN=你的域名`，填写所需接口。
4. 把源码与 `.env` 放到自己的服务器；`.env` 不进入公开仓库。
5. 执行 `docker compose up -d --build`，打开自己的 HTTPS 域名，输入自设密码。
6. 填写账号、七组关键词，实测来源后在页面启用每日扫描。

Compose 会把存储根目录覆盖为 `/var/lib/media-desk`，并使用 `media-data` 命名卷。不要执行 `docker compose down -v`，该命令会删除卷。备份文件可从页面“下载完整备份”获取；自动备份在启用工作空间后每天一份，保留七份。

`entrypoint.py` 为新卷初始化目录所有权，然后以 UID/GID 10001 运行。镜像安装 FFmpeg、Noto CJK、faster-whisper 和 edge-tts；首次 ASR 下载模型到持久盘 `data/asr-models/`。需要访问模型下载源和语音服务。建议按媒体文件与备份体积预留磁盘，实际性能以目标服务器测试为准。

## 进程与反向代理

`gunicorn -c gunicorn.conf.py wsgi:app` 只使用一个 worker、8 个线程。调度、SQLite 和后台任务按单实例设计，不适用于无状态函数、共享数据库多实例或多个 worker。公网仅暴露 Caddy；`desk:10000` 是容器内部服务，代理头按一层反向代理配置。

直接在虚拟环境运行 Gunicorn 时，须由进程管理器加载 `.env` 或显式设置环境变量。程序本身不会自动读取 `.env`；本机预览工具会读取它。不要对不可信 `.env` 执行 shell `source`。

更新前下载备份并等待正在执行的创作/转写完成。重启会中断进行中的任务，并在下次启动标记失败，已有资料保留。健康检查为 `/healthz`。

## Render 蓝图（可选）

`render.yaml` 提供 Docker 单实例和持久盘模板。将源码放到自己的 Git 仓库后，在控制台导入该模板，设置密码哈希与所需 API 环境变量；`SECRET_KEY` 由平台生成。应用会优先读取 `PUBLIC_ORIGIN`，未设置时读取平台的 `RENDER_EXTERNAL_URL`。确认实际 HTTPS 域名后再登录。服务套餐、磁盘和费用以控制台为准；本包不预置个人项目、账户或服务实例。

## 完整迁移工具

页面可下载完整备份，导入仅允许空工作空间。命令行也可操作：

```sh
python tools/migrate.py pack --source /path/to/private-storage --output /path/to/private-backup.zip
python tools/migrate.py restore --file /path/to/private-backup.zip --target /path/to/new-storage
```

旧桌面版的 `--source` 指向含 `data/`、`uploads/`、`exports/` 的桌面目录；不要指向整个项目的父目录。CLI 恢复须在目标服务停止时执行，恢复后检查文件所有权。迁移工具校验路径、大小、SHA-256 和数据库结构，包总大小上限 1GB；超出时通过服务端磁盘迁移。

完整备份含 SQLite、上传素材、任务包和采集证据，不包含接口密钥、网页登录会话、密码哈希和 ASR 模型。恢复到空环境后重新配置接口。迁移前后分别保留私人备份；不要把私人备份放进开源仓库。
