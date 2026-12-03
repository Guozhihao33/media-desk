# 配置与功能依赖

所有密钥由后端使用。`.env.example` 只有空值和非敏感默认项；`tools/create_secrets.py` 隐藏输入密码并以 `0600` 写文件。Docker Compose 和 `tools/run_local.py` 可读取 `.env`；直接启动 Gunicorn 时须自己导出环境变量。

| 配置 | 作用 | 必填条件 |
|---|---|---|
| `SECRET_KEY` | 随机会话密钥 | 线上版启动必填，至少 32 字符 |
| `ADMIN_PASSWORD_HASH` | Werk­zeug 密码哈希 | 线上版启动必填，使用密码生成工具 |
| `PUBLIC_ORIGIN` | 完整 HTTPS 来源，不带路径 | 线上部署必填，必须与域名一致 |
| `MEDIA_DESK_STORAGE` | SQLite、上传、导出、备份根目录 | 默认项目 `storage/`；容器固定 `/var/lib/media-desk` |
| `PORT` | Gunicorn 内部端口 | 默认 10000；Compose 代理固定 10000 |
| `DESK_DOMAIN` | Caddy 域名 | Docker Compose 部署必填 |
| `SCHEDULER_ENABLED` | 调度总开关 | 默认 true，页面“启用每日扫描”也要打开 |
| `AI302_API_KEY` | 302 博查搜索、结构建议、草稿回退 | 使用这些节点时填写 |
| `BRAVE_SEARCH_API_KEY` | 可选 Brave 网页搜索 | 选择 Brave 时填写 |
| `TIKHUB_API_KEY` | TikHub 抖音搜索、详情/互动 | 选择 TikHub 时填写 |
| `JUSTONE_API_TOKEN` | JustOneAPI 抖音搜索、详情/互动 | 选择 JustOneAPI 时填写 |
| `CREATION_API_BASE` | Responses 服务 HTTPS 基址 | 使用该创作方式时填写，程序追加 `/responses` |
| `CREATION_API_KEY` | Responses 服务密钥 | 与上/下两项一起填写 |
| `CREATION_MODEL` | 提供商实际支持的模型名 | 不预置个人模型，按提供商填写 |
| `MEDIA_ASR_MODEL` | faster-whisper 模型名 | 默认 small，CPU int8 |
| `MEDIA_PYTHON` | 媒体子进程 Python 路径 | 自动使用当前 Python；仅在需要覆盖时设置 |
| `FFMPEG_PATH` / `FFPROBE_PATH` | 媒体可执行文件 | 自动从 PATH 查找 |
| `MEDIA_ASR_EXECUTABLE` / `MEDIA_ASR_MODEL_PATH` | 已有 Auto-Editor Whisper runner 与模型 | 可选替代识别路径，两项一起设置 |

网页与抖音数据源在“来源与日志”选择；输入的密钥保存在后端 `data/`，环境变量优先。修改环境变量时须重启服务，避免误以为页面新输入已覆盖旧环境值。

## 已实现的适配器

| 功能 | 节点 / 工具 | 说明 |
|---|---|---|
| 网页搜索 | 302 博查、Brave、公开 RSS | `server.py` 的 `web_search`、`parse_feed` |
| 抖音搜索和互动 | TikHub、JustOneAPI | 接口路径在 `server.py` 常量中；权限和余额独立判断 |
| 原片转写 | faster-whisper / 已有 Auto-Editor Whisper | 原始识别结果保留，人工校正另存 |
| 镜头候选 | FFmpeg `scene > 0.32` | 候选边界，不代表完整人工分镜 |
| 结构/论点/证据建议 | 302 Chat Completions，当前 `gpt-4o-mini` | 模型返回建议，证据来源只能选已提供资料 |
| 云端文字创作 | 自配 Responses；配置不完整时 302 回退 | 只提交文字与素材清单，未上传媒体给文本模型 |
| 本机草稿 | 已有 Codex CLI | 仅桌面版直接调用 |
| 配音/字幕/立绘视频 | edge-tts、FFmpeg | 预设合成声音；无真人克隆、无口型同步 |

本表描述源码已有适配器；发行测试不代表每个外部账户当前有额度或权限。接口返回错误会留存缺口，不生成虚假成功条目。小红书/B站互动采集、真人音色克隆、数字人口型、平台自动发布没有接入。

## 调度与数据规则

线上新工作空间默认未启用扫描。完成账号/关键词/来源配置后点击“启用每日扫描”；调度按北京时间，每天 09:00 或当天重启后补扫一次。应用进程、网络和持久磁盘必须可用。一次失败也会保留当天运行记录，人工可重试。

每日扫描各组轮换一个核心词与一个关联词；每种搜索接口最多 14 次首屏搜索，不自动翻页，不代表全网覆盖。相同链接归并；标题相似仅提示关联，不删除独立来源。没有发布时间的内容进入历史参考，不当作今日热点。

每个互动数字保留原文 `raw`、来源 `source_url`、时间 `captured_at`、证据 `evidence`。精确整数才有 `value`，缩写的 `value` 为 `null`，缺失保持空白。`source_seen` 表示读取来源；`verified` 需要人工记录。

原片单个文件最多 80MB、时长不超过 30 分钟；JSON/base64 请求上限 112MB。媒体制作与拆解各同时一个任务；重启会标记中断任务，保留已有素材与结果。

## 私人工作台迁移

开源源码不包含原用户数据。自己的资料可以在旧工作台备份后，通过线上版“完整迁移 ZIP”导入空工作空间；迁移后核对账号、授权素材、来源与任务，再显式启用扫描。备份包含私人内容，不应作为公开源码附件。
