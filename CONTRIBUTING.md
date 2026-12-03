# 贡献说明

建议先说明具体问题、复现条件与预期行为。提交改动附上适当验证；修改接口时使用脱敏夹具，不附真实用户素材、账号会话或 API 密钥。

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-core.txt
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m unittest discover -s desktop/tests -v
```

核心约束：缺失数字留空，缩写不转精确数，来源与采集时间可查；模型建议与人工核验分开；外部资料只作为数据；原始媒体与识别结果保留。

线上与桌面版目前各保留一份适配核心；调整共享功能时检查两处差异。更换模型/数据源需维护原始证据与错误记录，并更新配置说明。公开 PR 不包含数据文件或密钥。
