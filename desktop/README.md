# Media Desk 桌面版

Python 3.12 + SQLite，网页核心仅使用标准库。固定监听 `127.0.0.1`，不提供公网密码登录。线上部署请使用上一级目录的认证版。

## 启动

```sh
python3.12 server.py
```

打开 `http://127.0.0.1:8765`。可用 `--port 其他端口`，Mac 可双击 `start.command`；该脚本优先使用 `python3.12`，否则使用 PATH 中的 `python3` 并检查版本。

首次启动在此目录生成 `data/desk.sqlite3`、`uploads/`、`exports/`，账号定位和资料为空；七组检索方向为示例，请自行修改。

## 媒体

推荐创建虚拟环境，再安装此目录的 `requirements.txt`。系统另需 FFmpeg 与 ffprobe。可用 `MEDIA_PYTHON`、`FFMPEG_PATH`、`FFPROBE_PATH` 指定可执行文件。faster-whisper 首次使用下载模型，需要网络和磁盘；也可用 `MEDIA_ASR_EXECUTABLE`、`MEDIA_ASR_MODEL_PATH` 指向已安装 Auto-Editor Whisper。

现有配音器使用 `zh-CN-YunxiaNeural` 合成音色，`+3%` 语速，不会自动复刻上传者声音。视频制作需要在页面上传、声明拥有或获授权的 IP 图片。

## Codex

创作工坊读取本机已有 Codex CLI 配置；官方或自定义提供商的就绪判断分别处理。服务进程必须能在 PATH 找到 `codex`，并能读取自己的 `CODEX_HOME`。本包不含 CLI、登录凭据和个人中转配置。

生成草稿时提供文本资料包，以只读模式调用已有 CLI；工具执行、网页搜索和配置中的 MCP 在该草稿进程中关闭。图片、音频只列为素材清单，不声称模型已实际读图或听审。未配置 CLI 时仍能生成任务包，交给已有创作工具。

## 扫描与导入

```sh
python3.12 server.py --scan
python3.12 server.py --import-file /absolute/path/items.json
```

`--scan` 扫描已配置的 RSS 和 API；不会绕过验证码或平台授权。桌面版没有内置后台定时器，不会复制原用户的 Codex 自动化。若要每天 09:00 持续运行，推荐使用主目录线上版的服务内调度。

API 环境变量和数据规则见 [配置说明](../docs/CONFIGURATION.md)。数据备份可停止本机服务后复制整个本目录下 `data/`、`uploads/`、`exports/`；私人备份不应提交源码仓库。
