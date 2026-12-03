# UI 证据

Site Walk v0.1.5 的本地真实 Web 截图。由 `scripts/capture_ui.py` 和 `scripts/capture_review_v015.py` 驱动 Microsoft Edge（Playwright Chromium，`channel="msedge"`），服务为本地 uvicorn，种子数据来自本地 SQLite，不是设计稿。

## 截图清单

| 文件 | 视口 | 页面 | 说明 |
| --- | --- | --- | --- |
| `assets/shots/landing-1440.png` | 1440×1000 | 落地页 | 产品用途、种子结果、修前/修后样例 |
| `assets/shots/workbench-1440.png` | 1440×1200 全页 | 今日巡检 | 3 区域、4 个汇总数、最近复验、待定位 |
| `assets/shots/workbench-1280.png` | 1280×1000 全页 | 今日巡检 | 1280 桌面 |
| `assets/shots/workbench-768.png` | 768×900 全页 | 今日巡检 | 平板单列 |
| `assets/shots/workbench-390.png` | 390×844 全页 | 今日巡检手机 | 区域卡单列、主按钮全宽 |
| `assets/shots/workbench-360.png` | 360×844 全页 | 今日巡检手机 | 360 窄屏 |
| `assets/shots/items-1440.png` | 1440×1000 全页 | 问题台账 | 6 条问题、退回优先排序、筛选栏 |
| `assets/shots/area-b-1440.png` | 1440×1000 全页 | B 区详情 | 单区未结、区域登记入口 |
| `assets/shots/item-sw003-1440.png` | 1440×1400 全页 | SW-003 退回详情 | 修前/修后并排、退回原因、时间线、复验表 |
| `assets/shots/item-sw006-1440.png` | 1440×1200 全页 | SW-006 待定位 | 位置待确认、补区域表单 |
| `assets/shots/new-item-1440.png` | 1440×1200 全页 | 登记问题 | B 区预选、照片上传、分类/等级 |
| `assets/shots/new-item-390.png` | 390×844 全页 | 登记问题手机 | 单列表单、文件选择 |
| `assets/shots/assistant-1440.png` | 1440×1000 全页 | AI 助手 | 模型状态、原文、候选入口 |
| `assets/shots/settings-1440.png` | 1440×900 全页 | 设置 | 本机称呼、默认单位、模型状态 |
| `assets/shots/settings-390.png` | 390×844 全页 | 设置手机 | 单列设置 |
| `assets/shots/report-1440.png` | 1440×1100 全页 | 未结问题单 | 5 条未结、签字栏、打印入口 |
| `assets/shots/not-found-1440.png` | 1440×900 | 404 | 未知问题记录的恢复入口 |
| `assets/shots/error-409-1440.png` | 1440×1000 全页 | 409 | 旧 revision 提交后提示，原记录不关闭 |
| `assets/shots/error-validation-1440.png` | 1440×1000 全页 | 表单校验 | 标题过短、缺少责任人时保留输入 |
| `assets/shots/item-sw003-390.png` | 390×844 全页 | SW-003 手机 | 照片纵向、表单纵向、状态带文字 |
| `assets/shots/item-sw003-360.png` | 360×844 全页 | SW-003 窄屏 | 360 窄屏详情 |
| `assets/shots/site-walk-v0.1.5-workbench-1280.png` | 1280×900 全页 | 工作台 | 右上「AI 复核本次巡检」入口 |
| `assets/shots/site-walk-v0.1.5-consent-1280.png` | 1280×900 全页 | 复核确认 | 会发送/不会发送、发送确认框 |
| `assets/shots/site-walk-v0.1.5-review-1280.png` | 1280×900 全页 | 复核结果 | 高风险判断、解释、5 步轨迹、四段交接单 |
| `assets/shots/site-walk-v0.1.5-review-saved-1280.png` | 1280×900 全页 | 保存后 | revision 2，标题保留 |
| `assets/shots/site-walk-v0.1.5-review-conflict-409-1280.png` | 1280×900 全页 | 409 冲突 | 保留旧页面输入，当前 revision 3 |
| `assets/shots/site-walk-v0.1.5-review-recovered-1280.png` | 1280×900 全页 | 冲突恢复 | 保存成功，revision 4 |
| `assets/shots/site-walk-v0.1.5-review-390.png` | 390×844 全页 | 复核手机 | 单列、轨迹表隐藏参数/错误列、无横向溢出 |

## 已核对的交互（本地）

- 工作台 → B 区 → SW-003：修前与修后照片并排，退回原因显示在照片下；详情仍显示当前 `revision=2`。
- 登记表单 `?area=area-b` 会预选 B 区；无区域时保留「位置待确认」并提交位置线索。
- 未结问题单显示 5 条未结，排除已闭环 SW-005；单条 SW-005 CSV 仍可导出。
- 404 页面返回 404 状态码；未知区域同样 404。
- 409 截图由脚本对本地服务真实提交旧 `base_revision` 得到，页面提示后原问题仍为「待修」，没有覆盖他人记录；不是静态拼图。
- 表单校验截图由脚本提交短标题和空责任人得到，输入被保留，页面返回 200 并显示错误。
- AI 复核从工作台入口真实点击：确认页勾选后生成 5 步轨迹；判断为 high，页面不出现“可直接交付”；保存 revision 2；后台并发更新后旧页面返回 409 并保留输入；恢复保存 revision 4；导出 Markdown 含四段和工具轨迹，不含照片文件名。
- 手机 390 打开最终复核页，轨迹表 5 行、参数/错误列隐藏、页面无横向溢出。

## 产物证据

- `assets/examples/site-walk-unresolved.csv`
- `assets/examples/site-walk-unresolved.md`
- `assets/examples/site-walk-sw-003.csv`
- `assets/examples/site-walk-sw-005-closed.csv`

导出由 `scripts/export_examples.py` 真实读取 SQLite 生成，与页面共用 `app.service` 和 `domain.export`。共 28 张截图，覆盖桌面、平板、360 手机、详情、登记、报告、设置、助手、404、409、表单校验和 AI 巡检复核。

## 未覆盖

- 真实客户现场照片、真实扫码/拍照设备、真实打印机、真实弱网、真实多用户并发和真实用户试用均未进行。
- 真实模型连接需要用户自己的 Base URL、模型和 Key；本地只用假模型验证字段白名单、失败保留原文和草稿回填。
- 打印对话框、系统相机调用和更窄的 320px 未截图；打印样式由 `@media print` 和导出样本覆盖，不写成视觉已验收。

## 真实路由截图（D5）

- 截图不是离线模板渲染：同提交启动 uvicorn，SQLite 中创建真实暂停任务，Playwright 访问 `/app/review-tasks/{task_id}`。
- 宽度：1280 / 768 / 390 / 360；证据 JSON 同时记录取消 POST、恢复 POST 与完成态页面检查。
