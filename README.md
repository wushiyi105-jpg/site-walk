# Site Walk

**现场巡检问题台：按区域登记问题、修前照片、责任人和修后证据；复验只认这一条问题的证据，退回项继续留在现场。**

![CI](https://github.com/wushiyi105-jpg/site-walk/actions/workflows/test.yml/badge.svg)

Site Walk 只解决一个明确时刻：**修完没有，回到原来那一格看。** 它把「电话里说了一声」「群里发过一张图」变成一条能回看、能复验、能导出交接的现场问题单。

## 这个版本做什么

一次巡检包含多个区域。每条问题固定在同一区域下，记录：

- 区域、具体位置 / 位置线索、责任人、分类、等级
- 修前照片；修后照片必须回到同一条问题提交
- 复验通过 → 闭环；复验退回 → 保留修前与修后照片，继续待修
- 位置说不清时先存为「位置待确认」，回到同一条记录补区域，原照片不丢
- 未结问题单支持网页打印、CSV 和 Markdown 导出

内置种子是一次真实结构演示：`云栖里商业街交付巡检`，3 个区域、6 条问题，初始 **5 项未结、1 项已闭环、1 项待定位**。样例照片是 image_gen 合成巡检图，不是客户现场照片；界面与文档均标明「合成样例」。

## 跑起来

```powershell
uv sync --locked
uv run python -m site_walk demo
uv run python -m site_walk web --port 8000
```

打开 `http://127.0.0.1:8000`。数据库默认 `data/site-walk.db`，可用环境变量 `SITE_WALK_DB` 覆盖；上传照片在 `data/uploads`。

## 主流程

1. 在「今日巡检」按区域进入，或直接「登记现场问题」。
2. 填标题、现场现象、责任人、分类、等级；拍照或先保存为「位置待确认」。
3. 修完回同一条问题上传修后照片，填写这次修了什么。
4. 复验：通过闭环；退回必须写原因，问题回到待修。
5. 从「未结问题单」打印或导出 CSV / Markdown。

每次写入带记录修订号。别人先用旧页面改了同一条问题，第二次提交返回 **409**，不会静默覆盖。

## 页面

| 页面 | 路径 | 用途 |
| --- | --- | --- |
| 落地页 | `/` | 产品用途、种子结果、修前/修后样例 |
| 今日巡检 | `/app` | 区域卡、未结/已闭环/待定位、最近复验 |
| 问题台账 | `/app/items` | 按编号、区域、状态筛选全部问题 |
| 区域详情 | `/app/areas/{area_id}` | 单区问题、登记入口 |
| 登记问题 | `/app/items/new` | 修前照片、区域或待定位、责任人 |
| 问题详情 | `/app/items/{item_id}` | 修前/修后并排、时间线、修复/复验/补位置、单条导出 |
| 未结问题单 | `/app/report` | 一页交接、打印、CSV/Markdown |
| AI 助手 | `/app/assistant` | 现场口述 → 字段候选，人工核对后回填 |
| 设置 | `/app/settings`、`/app/settings/ai` | 本机称呼、模型 Base URL / 模型 / Key |
| 帮助 | `/help` | 数据位置、409、照片与模型边界 |

## 产物

- `assets/examples/site-walk-unresolved.csv`：5 条未结问题，含区域、责任人、状态、修前/修后照片、最近复验、记录地址。
- `assets/examples/site-walk-unresolved.md`：同一份未结清单的 Markdown 版本。
- `assets/examples/site-walk-sw-003.csv`：单条退回问题，带两次照片和退回原因。
- `assets/examples/site-walk-sw-005-closed.csv`：单条已闭环问题仍能导出，不被未结筛选吞掉。

导出与页面使用同一份适配器数据，不是另写一份演示文本。

## AI 边界

设置页支持 OpenAI 兼容的 `/chat/completions`。保存只写加密设置，不发请求；用户主动点「测试连接」才发一次最小请求。Key 以 Fernet 密文本机保存，页面只显示末四位。

助手把现场原文整理为 `title / description / location_hint / category / severity / owner` 候选，每条都标「待确认」；分类和等级用白名单校验，位置、责任人和最终保存仍走原表单。未配置、鉴权失败、限流、超时或 JSON 不合法时保留原文，用户可手填继续；**未配置模型时不会用本地规则假装 AI**。真实模型连接待用户用自己的 Key 验证，CI 不请求第三方模型。

## 工程

FastAPI + Jinja + SQLite + SQLAlchemy + Alembic + Pydantic + Typer + Pillow，Python ≥3.10。分层为 `domain/`、`app/`、`ports/`、`adapters/`、`iface/`；Web、CLI、测试和导出共用同一套 service 与 store。

```powershell
uv run ruff check .
uv run ruff format --check .
uv run pytest --cov=site_walk --cov-report=term-missing --cov-fail-under=75
uv run alembic upgrade head
uv run python scripts/capture_ui.py   # 需先启动 8014 端口
uv run python scripts/export_examples.py
```

本地结果：`33 passed`，语句覆盖率 `81.94%`；`ruff check` 与 `ruff format --check` 通过。CI 在 Python 3.12 上执行同样的 lint、测试、覆盖率门槛、空库迁移、v0.1.1 旧库迁移和 CLI smoke。

## 界面证据

真实浏览器截图由 `scripts/capture_ui.py` 驱动 Microsoft Edge、按 CSS 视口截取，全部在 `assets/shots/`，共 21 张：

- 桌面 1440 / 1280：落地页、今日巡检、问题台账、B 区、SW-003/SW-006 详情、登记表单、未结问题单、AI 助手、设置、404、409 和表单校验。
- 平板 768、手机 390 / 360：今日巡检、SW-003 详情、登记表单、设置。
- 409 和表单校验截图由脚本真实请求本地服务得到，不是静态拼图。

## 已知边界

- 本地单机版，无多用户登录与角色权限；身份与偏好存 `data/settings.json`。
- 样例照片是合成图；真实项目需要上传自己的现场照片。
- 无真实扫码/照片采集设备、真实打印机、真实弱网和真实客户试用；这些均未写成已完成。
- 真实模型连接与用户自带 Key 的连通性待用户验证；CI 只用假模型验证字段校验和失败退路。

## 许可

MIT。

## 作者

小米 · GitHub [@wushiyi105-jpg](https://github.com/wushiyi105-jpg) · 17612850106

v0.1.4 修正署名、联系方式和 CI mypy；业务逻辑与 v0.1.3 相同，原有截图继续作为界面证据。
