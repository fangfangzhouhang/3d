# 触摸屏软件虚拟旋钮 V1 交付说明

- 日期：2026-11-28
- 工作树：`D:\大创\wt-touch-knob`
- 分支：`feat/touch-knob`
- 基线提交哈希：`1fe8cf5`（完整 SHA：`1fe8cf59efd4eed05a3fdfaf1c27a1408e489a39`）
- 完成提交哈希：见本分支 `feat/touch-knob` 当前单提交（通过 `git log --oneline -1` 查看，提交后同步回显在交付结论中）
- 性质：**只新增文件**（独立旋钮组件 + 独立测试页 + 组件单元测试 + 桥端对端自测），零改动现有文件，不推送、不部署

---

## 一、改动量统计（按类别拆解）

所有文件均为新增（`0` 个修改、`0` 个删除行）：

| 类别 | 文件数 | 新增行 | 删除行 | 新增文件逐个点名 |
|---|---:|---:|---:|---|
| 生产代码 | 5 | 1566 | 0 | `MicroCleaningVision/webui/touch-knob.js` (+738/-0)<br>`MicroCleaningVision/webui/touch-knob.css` (+219/-0)<br>`MicroCleaningVision/webui/knob-test.html` (+20/-0)<br>`MicroCleaningVision/webui/knob-test.css` (+130/-0)<br>`MicroCleaningVision/webui/knob-test.js` (+459/-0) |
| 测试 | 2 | 750 | 0 | `MicroCleaningVision/webui/qa/test-touch-knob.mjs` (+437/-0)<br>`MicroCleaningVision/webui/qa/test-touch-knob-bridge.mjs` (+313/-0) |
| 文档与测试日志 | 2 | 174 | 0 | `DELIVERY-touch-knob.md` (+106/-0)<br>`DELIVERY-touch-knob.testlog.txt` (+68/-0) |
| **合计** | **9** | **2490** | **0** | 全部为新增文件；既有代码零改动 |

### 禁区与热点文件零改动证明

以 `git diff 1fe8cf5 --stat` 核验基线 `1fe8cf5` 之上的变更：
- `MicroCleaningVision/demo/web_bridge.py`：0 改动（`git diff` 输出为空）
- `MicroCleaningVision/webui/pages.js`：0 改动（`git diff` 输出为空）
- `MicroCleaningVision/webui/app.js`：0 改动（`git diff` 输出为空）
- `MicroCleaningVision/test/test_web_bridge.py`：0 改动（`git diff` 输出为空）
- 串口协议层（`MicroCleaningVision/microcleaning/control_system/serial/`）与固件（`MicroCleaningVision/firmware/`）：0 改动

---

## 二、测试结果对照

完整原始输出保存于根目录 [DELIVERY-touch-knob.testlog.txt](DELIVERY-touch-knob.testlog.txt)。

| 测试集 | 基线 `1fe8cf5` 实跑 | 完成后实跑 | 新增失败 | 备注 |
|---|---:|---:|---:|---|
| Python 全量 (`python -m pytest test/ -q --tb=short --basetemp=%TEMP%\mcv-knob-pytest-run`) | 946 通过，2 失败，402 子测试通过 | 946 通过，2 失败，402 子测试通过 | **0** | 2 项失败均为基线固有（`JogPageTkTests.test_connect_only_page_disabled`、`JogPageTkTests.test_mock_page_arms_and_jogs_to_320`）；首次不带 `--basetemp` 时曾触发 Windows `%TEMP%\pytest-of-ASUS\pytest-current` WinError 5 清理异常及并发资源锁冲突，改用独立 `--basetemp` 串行复核一致；本单零 `.py` 改动 |
| 既有浏览器控制台回归 (`node --test webui/qa/test-real-jog-console.mjs`) | 3 通过，0 失败 | 3 通过，0 失败 | **0** | Edge headless 实跑 |
| 旋钮组件单元测试 (`node --test webui/qa/test-touch-knob.mjs`) | 本单新增 | 7 通过，0 失败 | **0** | 覆盖 6.1 全部 6 项及默认配置校验 |
| 独立测试页桥端 E2E (`node --test webui/qa/test-touch-knob-bridge.mjs`) | 本单新增 | 2 通过，0 失败 | **0** | 覆盖 `mock` 全流程自测 + `real` 模式（`MockF103Serial` 替身） |
| **总计** | **949 通过，2 基线失败** | **958 通过，2 基线失败** | **0** | 同集对照新增失败 0 |

---

## 三、关键参数与配置说明

### 3.1 快转加速判定阈值与判定方法

定义于 `MicroCleaningVision/webui/touch-knob.js` 的 `TOUCH_KNOB_CONFIG`（第 1–20 行）：

- `fastIntervalMs: 220`：相邻两格（detent）触发时间间隔阈值（毫秒），等效转速约 `>= 4.55 格/秒`。
- `fastStreakThreshold: 2`：连续同向快转达到第 `2` 格起，步长自动升一档（封顶为当前轴档位表最大档：XY `1600 步 / 5 mm`，Z `5000 步 / 5 mm`）。
- `slowResetMs: 320`：空闲且无排队时超过 `320 ms` 自动清除界面升档标记。
- **判定方法**：`TouchKnobController._updateVelocity(rawDirection, nowMs)` 在每次触发格时计算 `nowMs - _lastDetentTimeMs`；同向且 `<= fastIntervalMs` 时递增 `_fastStreak`，达到 `fastStreakThreshold` 置 `_boosted = true`。间隔 `> fastIntervalMs`、旋转反向或切轴均立即回落到所选档位。已发出的请求通过 `Object.freeze` 固化，绝不受后续升档影响；运动忙时排队会在 `_pending.boosted` 中保留该次旋转的升档判定，防止确认弹窗或电机耗时误将排队笔降档。

### 3.2 方向映射开关（`invert`）位置与改法

- **存放位置**：`MicroCleaningVision/webui/touch-knob.js` 第 4 行 `TOUCH_KNOB_CONFIG.invert`（默认 `false`：顺时针 = 当前所选轴正向，逆时针 = 当前所选轴负向）。
- **改法**：实机屏幕手感确认后若需反转，只需把 `TOUCH_KNOB_CONFIG.invert` 由 `false` 改为 `true`，无需修改任何代码逻辑；测试页顶部标签 `invert=...` 与旋钮下方提示文会自动同步显示。亦可在挂载组件时通过 `knob.data = { invert: true }` 按实例覆盖。

---

## 四、验收标准逐项对照

| 验收项 | 结果 | 证据位置 |
|---|---|---|
| 6.1.1 格 → 意图映射（拖动/滚轮/方向键一致，含 X/Y/Z 与 invert） | **做到** | `MicroCleaningVision/webui/qa/test-touch-knob.mjs` 第 125–194 行；实跑日志 `DELIVERY-touch-knob.testlog.txt` |
| 6.1.2 队列封顶（在途/待发最多 1 笔，忙时计数合并封顶当前档） | **做到** | `MicroCleaningVision/webui/qa/test-touch-knob.mjs` 第 196–229 行、`touch-knob.js` `stepDetent/_flushPending` |
| 6.1.3 反向清队列（正向攒量后反向立即清零，不发旧方向） | **做到** | `MicroCleaningVision/webui/qa/test-touch-knob.mjs` 第 231–258 行、`touch-knob.js` 第 300–304 行 |
| 6.1.4 快转升档与回落（封顶最大档、慢转回落、已发出笔不变） | **做到** | `MicroCleaningVision/webui/qa/test-touch-knob.mjs` 第 260–318 行 |
| 6.1.5 四种禁用态（未 arm / 非 real / 位置未知 / 急停触发中，零发出+明确视觉态） | **做到** | `MicroCleaningVision/webui/qa/test-touch-knob.mjs` 第 320–361 行、`touch-knob.js` `getDisabledReasons` 与 `_syncView` |
| 6.1.6 切轴清队列（切轴未发量立即清零，新轴从零计数） | **做到** | `MicroCleaningVision/webui/qa/test-touch-knob.mjs` 第 363–391 行、`touch-knob.js` `setAxis` |
| 6.2 全量测试对照（基线实跑→完成后同集对照，新增失败 0） | **做到** | `DELIVERY-touch-knob.testlog.txt`；基线 949/2 → 完成 958/2，新增失败 0 |
| 6.3 mock 自测记录 + real 模式测试页可用且状态一致 | **做到** | 下方第五节自测记录；`MicroCleaningVision/webui/qa/test-touch-knob-bridge.mjs`（mock 与 real 均通过） |
| 队列纪律 4/5（仅走 `/api/intents` 有界点动通道、STOP 可截断） | **做到** | `knob-test.js` `send()`、`test-touch-knob-bridge.mjs` 断言全部控制 POST 仅指向 `/api/intents` 并验证急停 |
| 禁区（热点四文件、串口、固件零改动；只新增文件；不推送不部署） | **做到** | `git diff 1fe8cf5 --stat` 为空；`git status` 仅含本单 9 个新增文件 |

---

## 五、Mock 模式独立测试页自测记录

以下记录来自 `node --test webui/qa/test-touch-knob-bridge.mjs` 在浏览器真实加载 `http://127.0.0.1:<port>/knob-test.html` 连接 `web_bridge.py`（`mode="mock"`）的逐操作状态追踪（`MOCK_SELF_TEST_TRACE`）：

| 步骤 | 操作 | 轴 | `armed` | `busy` | `stopped` | `known` | 页面位置读数 (`x / y / z`) | 旋钮状态 / 排队 / 有效档位 |
|---|---|---|---:|---:|---:|---:|---|---|
| 1 | 初始打开页面并尝试按方向键 | X | false | false | false | false | `未知 / 未知 / 未知` | 禁用（`POSITION_UNKNOWN, NOT_ARMED`），零请求发出 |
| 2 | 点击「人工归零」并确认 | X | false | false | false | true | `0 / 0 / 0` (`0.000 mm`) | 禁用（`NOT_ARMED`），位置已建立 |
| 3 | 点击「武装一次」 | X | true | false | false | true | `0 / 0 / 0` | 可用就绪（`320 步`） |
| 4 | 顺时针拖动旋钮 1 格并确认 | X | false | false | false | true | **`320 / 0 / 0`** | X+320 步落账；单次 arm 消耗后恢复 `NOT_ARMED` 禁用态 |
| 5 | 武装后滚轮逆时针 1 格并确认 | X | false | false | false | true | **`0 / 0 / 0`** | X-320 步回到原点；恢复 `NOT_ARMED` 禁用态 |
| 6 | 选 Y 轴、武装后快速连按两下右方向键 | Y | false | true | false | true | `0 / 0 / 0` | 运动忙：第 1 笔 `320 步`在途，第 2 格触发**快转升档**（`effectiveSteps=1600`, `boosted=true`, `pendingCount=1`） |
| 7 | 依次确认在途笔与合并升档笔 | Y | false | false | false | true | **`0 / 1920 / 0`** | 第 1 笔 320 + 合并升档笔 1600 全部落账，`pendingCount=0` |
| 8 | 武装后 Y 轴快攒 1 格排队，点击切换「Z 轴」 | Z | true | false | false | true | `0 / 1920 / 0` | 切轴后旧排队立即清零（`pendingCount=0`），档位切换为 Z 轴 `10 步` |
| 9 | 确认在途 Y 笔后，武装并上行转 Z 轴 1 格并确认 | Z | false | false | false | true | **`0 / 2240 / 10`** (`z_mm=0.01`) | Y 完成 320 步，Z 上行 10 步（10 μm）准确入账 |
| 10 | 点击「停止 / 急停」并尝试按方向键 | Z | false | false | true | false | `未知 / 未知 / 未知` | 禁用（`ESTOP, POSITION_UNKNOWN, NOT_ARMED`），位置失效，按键零发出 |

注：同套测试同时在 `mode="real"`（`serial.Serial` 替换为 `MockF103Serial` 替身）下验证通过：未归零/未武装禁用、归零→武装→旋钮点动 `X +320 步`→急停禁用全链路均与桥状态一致。

---

## 六、停点与未决

无
