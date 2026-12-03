# 上传到自己的开源仓库

本发行包未绑定任何远程仓库。发布前检查 `README.md`、`LICENSE` 与第三方说明，补充自己的维护联系渠道。

在一个尚未运行过的源码副本中执行：

```sh
python3.12 tools/check_public_release.py .
git init
git add .
git diff --cached --stat
git commit -m "Initial open source release"
git branch -M main
```

然后在自己的 Git 平台创建空仓库，使用该平台提供的远程地址执行 `git remote add origin 你的仓库地址` 和 `git push -u origin main`。认证由自己的 Git 工具或平台处理。不要把 `.env`、数据库或私人备份拖进仓库。

如果源码目录已经运行过，应先按发行清单重新复制源文件到干净目录；公开检查工具会拒绝数据目录和环境文件。发布附件只放本源码 ZIP/TAR.GZ 与 SHA-256 校验文件，私人迁移 ZIP 是另一种用途。

`MANIFEST.json` 记录本次发行的文件大小与 SHA-256，自身不列入自己的校验表；改动源码后需重新生成清单和发行包。ZIP 解压工具通常能恢复启动脚本权限，若 Mac 双击提示权限，可执行 `chmod +x desktop/start.command` 或直接用 Python 启动。
