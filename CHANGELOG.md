# 变更记录

## 0.1.6 · 2026-12-03

- 按 R2 增加可恢复的 AI 复核任务：新增 `review_tasks` 表（kind=`walk-task`），每次模型/工具调用成功即写检查点；进程退出或请求中断后从第一个未完成调用继续，已完成的工具步骤不重复执行。
- 任务支持暂停恢复、取消、幂等键（巡检 id + revision）、并发 `version` 条件写、8 次成功模型调用/15 分钟预算；巡检 revision 变化停在 `stale`，目的地/模型/Key 指纹变化停在 `config_changed`。
- 按 R4 把模型调用移入线程池，避免同步 httpx 阻塞 FastAPI 事件循环。
- 按 R8 在确认页和任务页显示本次请求目的地主机与模型名。
- 版本 `0.1.5 → 0.1.6`。

## 0.1.5 · 2026-12-02

- 新增 AI 巡检复核：`/app/review` 确认发送范围，`/app/reviews/{id}` 查看判断、解释、只读工具轨迹和可编辑交接单，`/app/reviews/{id}/export.md` 导出。
- 新增 `site_walk/app/review.py`：`walk_context → issues → issue_context → handover_basis → finish` 最多 5 步；第一步固定汇总；高风险未结 / 复验退回 / 位置待确认任一存在时，严重度强制 high，阻断时“交付前必须处理”段落用领域层动作覆盖。
- 新增 `walk_reviews` 表和 `0003` 迁移；复核单 revision 保存，旧页面 409 保留输入，不触碰源巡检问题和照片。
- 新增四条提示词 `site-walk_plan.md`、`_judge.md`、`_explain.md`、`_generate.md`；模型只收到台账结构化字段，不收到照片原图、照片文件名、描述全文、Base URL、模型名、Key。
- 工作台右上和未结报告新增“AI 复核本次巡检”入口；手机 390 轨迹表隐藏参数/错误列，导航单行。
- 新增 6 条测试，测试总数从 33 到 39；新增 7 张复核截图、45 项 UI 检查和两条工具分支证据。
- 版本、README、`uv.lock` 和页脚同步到 0.1.5；署名与联系方式沿用 v0.1.4。

## 0.1.4 · 2026-12-01

- 署名补丁：按 `signature-map.md` 将作者从 `shiyi` 修正为 `小米`，联系方式改为 `17612850106`。
- 同步 `README.md`、帮助页、页脚、`pyproject.toml` 作者、`uv.lock` 和页面测试断言。
- CI 新增包级 mypy 步骤：`uv run --with mypy==1.18.2 mypy site_walk`；不把 mypy 写成已有。
- 业务逻辑、数据库迁移、导出格式和测试集未变；v0.1.3 的截图与业务产物继续作为界面证据。

## 0.1.3 · 2026-11-30

- 产品从「采购现场对账」重构为「现场巡检问题台」：一次巡检、三个区域、六条问题、修前/修后照片与复验退回。
- 新数据库模型：`walks`、`locations`、`punch_items`、`inspection_events`、`media_assets`、`assistant_drafts`；旧的 `records` 表保留，`0001` 幂等建表，`0002` 增量升级。
- 新增区域工作台、问题台账、区域详情、登记表单、问题详情、一页未结问题单，以及单条 CSV/Markdown 和全部未结 CSV/Markdown 导出。
- 照片处理：Pillow 校验、EXIF 校正、最长边 1600px、720×540 缩略图、SHA-256，受控文件名与缩略图路由；样例照片由 `ensure_sample_thumbs()` 生成缩略图。
- 领域规则：`open/rejected/fixed` 可提交修后证据；`closed` 锁定；`fixed` 才能复验；`pass` 闭环；`fail` 必须写退回原因；位置待确认可后补区域。
- 并发保护：每条记录带 `revision`，旧页面提交返回 409，不静默覆盖；新增事务使用 SQLite `BEGIN IMMEDIATE`。
- AI 助手字段候选改为现场巡检白名单；未配置/失败保留原文；真实模型连接仍由用户自己的 Key 验证。
- 视觉重做：现场巡检夹板 / FIELD NOTES，桌面与 390/768 单列，报告打印样式。
- 测试从 0 个重写为 33 个，覆盖领域、存储、Web、照片、AI 失败退路与导出；本地覆盖率 81.94%。
- CI 增加 `ruff format --check`、75% 覆盖率门槛、v0.1.1 旧库迁移与 CLI smoke；新增 UI 截图脚本和导出样本。
- 作者统一为 shiyi；`README.md`、`CHANGELOG.md`、`docs/PAGES.md`、`docs/UI-EVIDENCE.md` 与页面一致。

## 0.1.1 · 2026-11-29

- 新增独立模型设置页 `/app/settings/ai`：OpenAI 兼容 Base URL、模型名、Key；Key 以 Fernet 密文本机保存，页面只显示末四位。
- 保存配置不请求模型；测试连接才发一次最小请求，失败码进页面。
- AI 助手改为真实模型适配器：只提出字段候选，每条标“待确认”；无模型/超时/JSON 错误保留原文，不再用本地规则假装 AI。
- 工作台顶部显示最近处理摘要，并加入“让 AI 帮我填”入口。
- CI 使用 `set -o pipefail`，pytest 失败码不被 `tee` 吞掉；同提交 JUnit 写入 job summary 和公开日志。
- 边界：真实模型连接与真实用户试用仍需你用自己的 Key/真实任务验证；不以开发者 Key 代验。

## 0.1.0 · 2026-11-28

- 首个可运行版本：现场巡检主流程、Web 工作台、CLI、SQLite 持久化与导出。
- 样例：5 项未结。
