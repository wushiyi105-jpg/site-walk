# 署名与 mypy 补丁 · Site Walk v0.1.4

映射来源：`D:\agent-portfolio\signature-map.md`。
本仓署名：小米 / Xiaomi，手机号 `17612850106`，GitHub `@wushiyi105-jpg`。

## 署名路径

| 路径 | 处理 | SHA-256 |
|---|---|---|
| `README.md` | 作者块改为小米 / 17612850106；补丁说明 | `dfa5f40a4b71f53c0215d2a000760a827a240965d5d077945bd17a0ed18b11f2` |
| `templates/help.html` | 作者与联系区改为小米 / 17612850106 | `e406f0cea447b07965cb63206b7ae022f8f033eb8451709f61fcddc7384ed08e` |
| `templates/base.html` | 页脚作者和版本改为 v0.1.4 | `3f3469cdeb100a371bf82d0818d7f4190d1066262fc0de07300448c4aa5732a9` |
| `tests/test_web.py` | 帮助页断言新作者与新号，拒绝旧号 | `7b2d03b42591e6874dddb432c3bfccb4f1b58ca3415e530da9be9f277da556c6` |

## 版本与 CI

| 路径 | 处理 | SHA-256 |
|---|---|---|
| `pyproject.toml` | 版本 0.1.4；authors 改为小米 | `28b94159b6cca1ab40c3ec8dda1f0e94b75ff44aa014980535a1afd0e28ff0ab` |
| `uv.lock` | editable 包版本同步 0.1.4，保持原镜像源 | `9180eaa420edb8ca924c6ce47efa636d5255d73fa8dc7c48bd52073e62e980da` |
| `.github/workflows/test.yml` | 新增 `uv run --with mypy==1.18.2 mypy site_walk` | `322dfb984e019b00661821e61fdb1b54c7ee48d22257e1dd178ae33b5753c44c` |

## 为 mypy 做的真实代码修正

| 路径 | 修正 | SHA-256 |
|---|---|---|
| `site_walk/iface/config.py` | `PRODUCT` 显式标注 `dict[str, Any]`，消除 FastAPI title 的集合类型误推 | `6a1aaef9c260fe63955c500573f1cab824a2b5d71869acbdadb7133d67468716` |
| `site_walk/adapters/media.py` | `Image.open` 结果显式标为 `Image.Image`；缩略图转换改用新变量，避免 `ImageFile` 类型冲突 | `b4d802a29dfea0b5df9c534aa02af784ac9c7ace156a3198cebb54e2aad9f6e4` |
| `site_walk/adapters/db.py` | 三处更新主巡检记录前检查 `None`，缺失时抛 `RuntimeError`，不再对 `None` 取属性 | `611dafe57b7d83d0fa8c256d321b63a80a4056d9388441deb10255f71ec82669` |

## 实跑证据

- 本机：33 passed，coverage 82%，ruff check 与 format 均通过。
- 本机 mypy：`Success: no issues found in 19 source files`。
- ASGI：`/health` 200，`{"ok":true,...}`；`/help` 200，3,420 bytes。
- 帮助页正文作者区为 `小米 · @wushiyi105-jpg · 17612850106`；旧号 `18384198104` 未出现。
- 原始帮助页响应：`docs/SIGNATURE-HELP-0.1.4.html`，SHA-256 `59cc433d0186613b667c0692cc47f9d144d81bed37522c3243cc1d6198cfc8a4`。

## 说明

- v0.1.3 tag 与 Release 保持不动；v0.1.4 从新提交重新构建。
- 业务逻辑除三处 None 防御外未变；数据库迁移、导出格式和原有 33 个测试保持不变。
- 未做真实手机、Safari、弱网和真实客户试用；不写成已验。
