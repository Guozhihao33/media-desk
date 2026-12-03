# 第三方依赖与服务

本包不捆绑 Python、Node、Docker、Caddy、FFmpeg、模型权重、第三方 Python 包或字体。依赖在用户安装或构建容器时由对应发行源获取，需保留并遵循其许可证。源码中的通用 SVG 由本项目创作，随 MIT 发布；原个人 IP、LOGO 与声音未分发。

| 依赖/服务 | 使用位置 | 项目或许可证入口 |
|---|---|---|
| Python 标准库 / SQLite | 服务、存储、HTTP | https://www.python.org/ / https://www.sqlite.org/copyright.html |
| Flask / Werkzeug / Jinja / 关联依赖 | 线上 Web 与认证 | https://palletsprojects.com/ |
| Gunicorn | 线上 WSGI 进程 | https://github.com/benoitc/gunicorn |
| faster-whisper / CTranslate2 / 模型 | 可选语音识别 | https://github.com/SYSTRAN/faster-whisper |
| edge-tts | 在线合成语音客户端 | https://github.com/rany2/edge-tts |
| FFmpeg | 视频探测、镜头、合成 | https://ffmpeg.org/legal.html |
| Noto CJK | Docker 中的字幕字体 | https://github.com/notofonts/noto-cjk |
| Caddy | HTTPS 反向代理 | https://github.com/caddyserver/caddy |
| Codex CLI | 桌面版可选外部工具 | https://github.com/openai/codex |
| 302.AI / Brave Search / TikHub / JustOneAPI | 可选外部 API | https://302.ai / https://brave.com/search/api/ / https://tikhub.io / https://justoneapi.com |

API 服务、模型权重、合成声音和平台采集内容不因本项目 MIT 许可证而获得再授权。媒体使用范围由资料来源与用户拥有的授权决定；文字检索结果并不自动附带图片或视频的再发布许可。
