# AGENTS

本仓遵守 `docs/PRODUCT_STANDARD.md`（《新项目立项与商用交付标准 v1.3》）。

- 业务规则只在 `domain/` 的纯函数；Web、CLI、导出共用 `app/service.py`，不复制第二套计算。
- 助手只给字段草稿，用户确认后走原表单；不把模型输出直接写正式记录。
- 照片原图、缩略图、数据库记录与导出引用同一套适配器数据；测试隔离到临时数据库。
- 第三方参考只记思路，不复制代码、历史或整套界面。
- 提交前：`uv run ruff check .`、`uv run ruff format --check .`、`uv run pytest --cov=site_walk --cov-fail-under=75`。
