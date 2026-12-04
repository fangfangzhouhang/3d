# 交付说明 · 触摸屏三项修复单（S1–S4）

- **交付分支**：`feat/xy-scale-scan-guard-nav-fix`（未合并 `main`，未部署迷你主机）
- **基线提交**：`e87a9c4c65915c46a95538c8688298aa7a21ca29`（`main`）
- **核心范围**：`MicroCleaningVision/demo/`、`MicroCleaningVision/webui/`、`MicroCleaningVision/tools/kiosk/` 及其测试（未改动 `firmware/`、`microcleaning/`、`scripts/`、底层串口会话及 `stage2_protocol`）

---

## 一、交付内容摘要

### S1 · XY 比例尺单源收口（`demo/xy_scale.py`）
- **单一事实源**：新增零依赖模块 `MicroCleaningVision/demo/xy_scale.py`，集中定义 `STEPS_PER_MM = 320.0`（保留 `320` 占位数值，附醒目标定提示 `# 待实测标定——驱动现为 5000 脉冲/转，导程待 5000 步行程实测定案，标定后只改此处`），保持 `Z_STEPS_PER_MM = 1000.0` 不变。
- **后端全链路读取**：
  - `MicroCleaningVision/demo/jog_panel.py`：重导出 `STEPS_PER_MM`、`Z_STEPS_PER_MM`，`position_text()` 与 `_axis_text()` 动态读取 `xy_scale.xy_steps_per_mm()`。
  - `MicroCleaningVision/demo/manual_jog.py`：更新顶部 docstring 指向 `demo.xy_scale.STEPS_PER_MM`；`STEP_PRESETS` / `STEP_LABELS`（及动态函数 `step_presets()` / `step_labels()`）按固定毫米档位 `(0.1, 0.5, 1, 5, 10, 20)` 由唯一源派生，默认 `320` 下与原 `(32, 160, 320, 1600, 3200, 6400)` 完全一致。
  - `MicroCleaningVision/demo/xy_scan.py`：导入并重导出 `_xy_scale.STEPS_PER_MM`；`plan_scan(..., steps_per_mm=None)` 默认实时读取唯一源，不改动既有网格切分与蛇形顺序算法。
  - `MicroCleaningVision/tools/kiosk/kiosk.json` 与 `MicroCleaningVision/tools/kiosk/config.py`：在 `scan` 下预留 `"xy_steps_per_mm": null` 可选本地覆盖字段（`null` 时回退 `demo.xy_scale.STEPS_PER_MM`，不在配置模板硬编码 `320`），提供 `resolve_xy_steps_per_mm()` 统一解析。
  - `MicroCleaningVision/demo/web_bridge.py`：消除全部 `/ 320` 与默认值 `320` 字面量，改由 `_xy_steps_per_mm()` 统一服务 `_refresh_treatment`、`snapshot`、`_adjust_delta`、`_adjust_action`、`_jog`、`_request_scan` 与 `_dataset_photo_context`；新增 `/xy-scale-constants.js` 路由从当前运行桥实例实时下发比例尺常量。
- **前端单源联动**：
  - 新增 `MicroCleaningVision/webui/xy-scale-constants.js`（Node 单测直读 `demo/xy_scale.py`，HTTP 运行时由 `web_bridge.py` 实时覆写）与 `MicroCleaningVision/webui/xy-scale.js`。
  - `MicroCleaningVision/webui/app.js`、`pages.js`、`knob-controls.js`、`manual-control.js`、`touch-knob.js` 全部由 `xy-scale.js` 与 `state.steps_per_mm` 联动渲染档位、步数、点动反馈与 DRO 毫米读数。

### S2 · 扫描前行程预检与覆盖范围前置告知
- **纯逻辑计算与配置校验**：在 `MicroCleaningVision/demo/xy_scan.py` 新增 `parse_xy_travel_box_steps()`、`scan_footprint()` 与 `find_out_of_range_tile()`；`execute_scan()` 在 `scan_manifest.json` 中落盘 `footprint`（含相对起点单向步数、毫米跨度与格子数）。
- **硬拦截机制（配好 `xy_travel_box_steps` 时）**：在 `Bridge._request_scan()` 中于 `_launch` 前逐格校验目标账本坐标 `(origin_x + signs[0] * tile.x_steps, origin_y + signs[1] * tile.y_steps)`。若任一格越界，立刻抛出 `IntentError("SCAN_OUT_OF_RANGE", ...)`（信息含越界格号 `#index`、行列、目标坐标与允许范围），零串口打开、零串口写入。
- **范围前置告知（未配硬边界或确认前展示）**：`Bridge.snapshot()` 通过缓存位置账本 `self.position_cache` 计算 `scan_previews`（涵盖 `3×3` 与 `5×5`，避免工作线程读写磁盘账本竞争），前端 `MicroCleaningVision/webui/loop.js` 与 `MicroCleaningVision/webui/pages.js` 直接展示后端下发的 `disclosure` 文案与超限警告，前端不单独重算网格步数。
- 说明：S2 仅做行程账本预检与范围告知，不涉及物理碰撞保证。

### S3 · 微调导航阻塞修复、退出入口、弹窗关闭策略与归档报告返回
- **S3(a) 拦截提示与微调退出闭环**：修复 `MicroCleaningVision/webui/app.js` `navigate()` 先将 `review`/`report` 重写为 `work` 导致微调态点击报告被静默吞掉的问题；当 `state.adjustment?.active` 且尝试离开微调上下文时，保存 `pendingNavigation`，同时弹出 Toast 与模态弹窗提示「正在人工微调，先退出微调才能离开本页」，并提供显式「退出微调」按钮走 `adjust.exit` 通道；配合 `MicroCleaningVision/webui/loop.js` `loopRoute()` 在进入 `confirm` 确认步时正确离开 `slide-align`，待零偏移退出或人工确认/撤销完成后自动执行被拦下的目标导航。
- **S3(b) 持久「退出微调」按钮**：在 `MicroCleaningVision/webui/slide-align.js` 顶栏及操作区长期保留「退出微调」（`adjust.exit`，未落账预览态下防呆禁用），在 `MicroCleaningVision/webui/pages.js` `Report` 视图检测到 `s.adjustment?.active` 时渲染醒目的 `.report-adjust-banner` 退出入口。
- **S3(c) `#modal` 关闭按钮与遮罩策略**：在 `MicroCleaningVision/webui/app.js` 所有 `#modal` 弹窗（`pin`、`maintenance`、`reboot-confirm`、`adjust-navigation`、`annotation-discard`）补齐右上角「× 关闭」按钮与底部退出按钮；点击 `.overlay` 半透明背景时，所有本地弹窗与非运动确认弹窗（`kind !== 'motion'`）等效取消并关闭，而运动确认弹窗（`confirmation.kind === 'motion'`）保持仅按钮可操作，并在 `MicroCleaningVision/webui/styles.css` 保持 `min-height: var(--touch)` 与 `flex-wrap: wrap` 确保按钮完整可见不截断。
- **S3(d) 归档报告 `report.html` 返回工作台按钮与离线处理**：在 `MicroCleaningVision/demo/workflow_archive.py` `_html_report()` 顶部增加 `position:fixed`、≥48px 高度、≥11rem 宽度的触控友好「← 返回工作台」导航栏（并给 `body` 预留顶部内边距防止遮挡首行内容），搭配静态脚本 `MicroCleaningVision/webui/report-nav.js`（符合工作台既有 CSP `script-src 'self'`）：
  - **经桥 HTTP 路由打开**：`/report-nav.js` 加载成功并激活 `#workbench-back-link`（隐藏离线提示），同源工作台历史可用时走 `history.back()`，新标签页（如 Kiosk）或无同源历史时通过 `href="/"` 回到实时工作台并恢复会话状态。
  - **脱离服务离线拷贝打开（`file://` 等）**：`/report-nav.js` 不会执行，`#workbench-back-link` 保持 `hidden` 状态不展示失效死链，仅显示温和提示「独立归档报告 · 仅在工作台服务内可返回工作台」，同时不破坏 `sha256.json` 归档清单校验。

---

## 二、S1 全仓 `320` / `steps_per_mm` 检索核对表

| 位置 | 原出现形式 | 分类与处理结果 |
|---|---|---|
| `demo/xy_scale.py:9` | `STEPS_PER_MM = 320.0` | **唯一 XY 换算源**：保留 `320` 占位与待标定注释 |
| `demo/xy_scale.py:10` | `Z_STEPS_PER_MM = 1000.0` | **Z 轴比例尺**：保持 `1000.0` 未改动 |
| `demo/jog_panel.py:32,211,224` | 原硬编码 `STEPS_PER_MM = 320.0` | **已收口**：改从 `demo.xy_scale` 读取 |
| `demo/manual_jog.py:4,36-46` | 原 `320` 注释及硬编码 `(32..6400)` | **已收口**：docstring 与预设/标签改由 `demo.xy_scale` 派生 |
| `demo/xy_scan.py:25,114-126` | 原硬编码 `STEPS_PER_MM = 320` | **已收口**：改从 `demo.xy_scale` 读取 |
| `demo/web_bridge.py`（原 `467,694,875,1248,1395` 等） | 原 5 处 `320` 字面量及旧导入 | **已收口**：统一经 `Bridge._xy_steps_per_mm()` 与 `/xy-scale-constants.js` 下发 |
| `tools/kiosk/kiosk.json` & `config.py` | 扫描配置入口 | **已收口**：新增可选 `scan.xy_steps_per_mm: null` 与 `resolve_xy_steps_per_mm()` |
| `MicroCleaningVision/webui/app.js`, `pages.js`, `knob-controls.js`, `manual-control.js`, `touch-knob.js` | 原各处独立 `320` / `[32..6400]` | **已收口**：统一读取 `MicroCleaningVision/webui/xy-scale.js` 与 `state.steps_per_mm` |
| `webui/touch-knob.js:15` | `slowResetMs: 320` | **UI 毫秒延时**：快速旋转松手回落延时（ms），非 XY 比例尺，已注释标明 |
| `webui/styles.css:102,291,461` | `z-index:320`, `320px`, `1320px` | **CSS 样式参数**：层级与像素断点，非 XY 比例尺 |
| `demo/closed_loop_fixture.py:22,74` | `(240, 320)` | **像素尺寸**：合成图像高宽 px，保持不变 |
| `demo/coverage_session.py:44` | `xx < 320` | **像素坐标**：合成掩码区域边界 px，保持不变 |
| `demo/autofocus_defaults.json:21,22` | `max_xy_step_pulses: 320` 等 | **固定脉冲上限**：对焦阶段允许的最大 XY 漂移脉冲数，非 mm 换算 |
| `demo/workflow_focus.py:29` | `steps_per_mm: float = 1000` | **Z 轴自动对焦**：Z 轴默认脉冲/mm（1000），保持不变 |
| `microcleaning/control_system/...` | `stepper_preview.py`, `stage2_axes.py` 等 | **范围外历史框架代码**：底层运动规划接口与示例占位，未改动 |
| `scripts/calibrate_motor_mm_per_px.py` & `scripts/center_object.py` | `STEPS_PER_MM = 320.0` | **范围外离线标定/辅助脚本**：按施工边界未修改，建议下一轮纳入单源引用 |
| `data/annotations/labelme/M9.json`, `test/**`, `webui/docs/**` | 历史测试夹具与 Delta 基线记录 | **标注数据 / 测试夹具 / 历史快照**：保留原有测试断言，未改动历史记录 |

---

## 三、文件变更明细与行数统计（相对 `e87a9c4`）

- **生产代码（修改 16 个，新增 4 个，`+544 / -88` 行）**
  - `MicroCleaningVision/demo/xy_scale.py`（新增 `+102`）
  - `MicroCleaningVision/demo/jog_panel.py`（`+6 / -4`）
  - `MicroCleaningVision/demo/manual_jog.py`（`+15 / -3`）
  - `MicroCleaningVision/demo/xy_scan.py`（`+91 / -2`）
  - `MicroCleaningVision/demo/web_bridge.py`（`+120 / -26`）
  - `MicroCleaningVision/demo/workflow_archive.py`（`+19 / -3`）
  - `MicroCleaningVision/tools/kiosk/config.py`（`+7 / -0`）
  - `MicroCleaningVision/tools/kiosk/kiosk.json`（`+1 / -1`）
  - `MicroCleaningVision/webui/xy-scale-constants.js`（新增 `+18`）
  - `MicroCleaningVision/webui/xy-scale.js`（新增 `+43`）
  - `MicroCleaningVision/webui/report-nav.js`（新增 `+24`）
  - `MicroCleaningVision/webui/app.js`（`+24 / -9`）
  - `MicroCleaningVision/webui/knob-controls.js`（`+10 / -9`）
  - `MicroCleaningVision/webui/loop.js`（`+19 / -2`）
  - `MicroCleaningVision/webui/manual-control.js`（`+1 / -1`）
  - `MicroCleaningVision/webui/pages.js`（`+9 / -6`）
  - `MicroCleaningVision/webui/slide-align.js`（`+3 / -2`）
  - `MicroCleaningVision/webui/slide-align.css`（`+2 / -1`）
  - `MicroCleaningVision/webui/styles.css`（`+6 / -2`）
  - `MicroCleaningVision/webui/touch-knob.js`（`+24 / -17`）
- **自动化测试（新增 2 个，`+571` 行）**
  - `MicroCleaningVision/test/test_scale_scan_guard_and_report.py`（新增 `+245`：单源联动、行程预检阻断/放行/清单、归档报告导航及完整性测试）
  - `MicroCleaningVision/webui/qa/test-scale-scan-nav.mjs`（新增 `+326`：Playwright 真实桥接验证 `xy_steps_per_mm` 联动、`SCAN_OUT_OF_RANGE` 提示与阻断、微调导航拦截与退出、`#modal` 遮罩及运动确认行为、`report.html` 在线返回与 `file://` 离线防死链）
- **交付文档（新增 1 个，`+113` 行；全分支合计 `23 files changed, +1228 / -88`）**
  - `DELIVERY-scale-scan-nav.md`（仓根目录）

---

## 四、基线与交付态全量回归对比

> 注：本机独立 Python 测试环境基于 `pytest 9.2.0` + Playwright + 本机 Chrome（`MCV_IMAGE_BROWSER` 指向本机 Chrome，且以短路径 `--basetemp` 规避 Windows 260 字符路径限制）；原历史记录中的 `JogPageTkTests` 已在基线提交 `e87a9c4` 之前移除，当前套件中不存在该类。

| 阶段 | 命令与环境 | 结果 |
|---|---|---|
| **S0 基线**（未改动 `e87a9c4`） | `pytest test --basetemp=...\bt-s0 --junitxml=...\s0-pytest-full.xml` | **`968 passed, 396 subtests passed`**（`128.91s`，`0` 失败） |
| **S0 基线**（未改动 `e87a9c4`） | `node --test --test-concurrency=1`（原 9 个 `webui/qa/test-*.mjs`） | **`46/46 pass`**（`172.09s`，`0` 失败，含 `test-touch-scroll-delta12.mjs` 66/285 审计通过） |
| **S4 终验**（最终提交前全部源码就位后） | `pytest test --basetemp=...\bt-s4 --junitxml=...\s4-pytest-full.xml` | **`974 passed`**（JUnit XML 计 `1370` 项含 396 subtest，**`0 errors / 0 failures / 0 skipped`**，`135.02s`） |
| **S4 终验**（最终提交前全部源码就位后） | `node --test --test-concurrency=1`（全部 10 个 `webui/qa/test-*.mjs`，含新增 `test-scale-scan-nav.mjs`） | **`49/49 pass`**（`197.41s`，`0` 失败，含 `Delta 12 touch audit PASS: 66 checks / 285 candidate elements`） |

> 另注：`test-dataset-upload-delta12.mjs` 运行期间会刷新 `MicroCleaningVision/webui/docs/report-upload-*-delta12.png`，终验完成后已用 `git checkout -- ...` 还原该 4 张基线截图。

---

## 五、遗留项与后续待办

1. **XY 实际比例尺 5000 步行程标定**：本次按要求保持 `320` 占位，未猜测修改为 500/1000。现场实测 5000 脉冲实走行程后，只需修改 `MicroCleaningVision/demo/xy_scale.py` 的 `STEPS_PER_MM`（或在部署主机 `kiosk.local.json` 设置 `scan.xy_steps_per_mm`）；范围外的离线脚本 `scripts/calibrate_motor_mm_per_px.py` 与 `scripts/center_object.py` 建议后续同步改读同一配置。
2. **XY 允许行程框标定与启用**：`MicroCleaningVision/tools/kiosk/kiosk.json` 默认保留 `"xy_travel_box_steps": null`；后续现场量取安全边界后在部署主机 `kiosk.local.json` 填入 `[x_min, x_max, y_min, y_max]` 即可启用硬拦截。
3. **既有硬件依赖项**（超出本次软件单范围）：G0 物理急停与 Z 轴下限位硬件尚待现场装调验收。
