# Z 限位双开关修正交付说明（第二单）

日期：2026-11-28
工作树：`D:\大创\wt-z-limits-reserve`
分支：`feat/z-limits-reserve`
基线提交：`0b8936dcfd979e5d56d84b90c0e81548a9bc5873`（`0b8936d`）
完成提交：本分支单提交（由本次提交生成，提交哈希见回执及 `git log -1`；因单一提交树内容无法自指自身 SHA-1，故不预填哈希）

---

## 一、任务完成情况与实现要点

### 1. 总开关拆为两个独立配置开关
- **配置模板**：[MicroCleaningVision/tools/kiosk/kiosk.json](MicroCleaningVision/tools/kiosk/kiosk.json) 移除原 `z_limits_fitted`，替换为 `"z_upper_limit_fitted":false` 与 `"z_lower_limit_fitted":false`，均默认 `false`。
- **判读位置**：[MicroCleaningVision/demo/web_bridge.py](MicroCleaningVision/demo/web_bridge.py) `Bridge.__init__` 分别读取：
  - `self.z_upper_limit_fitted = cfg.get("z_upper_limit_fitted") is True`
  - `self.z_lower_limit_fitted = cfg.get("z_lower_limit_fitted") is True`
  两者严格独立，互不推导；非布尔值（`None` / 字符串 / 整数）按 fail-closed 均视为 `False`。
- **旧 `z_limits_fitted` 处理方式**：已从 `kiosk.json` 与 `web_bridge.py` 判读链中**彻底移除**。即使 `kiosk.local.json` 仍残留 `"z_limits_fitted": true`，桥也不会读取或映射该字段，不会开启任何限位轮询，也不会放行 `home_z`，避免与双开关产生双重判读。

### 2. `home_z` 只按下限位开关放行
- **代码落点**：`Bridge._request_home_z(self, args)`（[MicroCleaningVision/demo/web_bridge.py](MicroCleaningVision/demo/web_bridge.py)）：
  - 若 `args` 非空，返回 `INVALID_ARGS`（400）。
  - 仅检查 `if not self.z_lower_limit_fitted:`，不看 `z_upper_limit_fitted`；未装下限位（含仅 `z_upper_limit_fitted=True`）时直接抛出 `IntentError("Z_HOME_NOT_ENABLED", ...)`，**不进入 `_launch`、不打开串口、不产生任何串口写入**。
  - `z_lower_limit_fitted=True` 时沿用第一单骨架返回 `Z_HOME_NOT_IMPLEMENTED`（501），不新增、不删改流程。

### 3. 状态与页面指示按上下限位分别呈现
- **桥状态字段**：`Bridge._z_limits_enabled()` 与 `Bridge._build_z_limits(up=..., down=...)` 仅构造已安装轴对应的键：
  - 仅上限位：`snapshot()["z_limits"]` 仅含 `{"up": bool | None}`（不含 `"down"`）。
  - 仅下限位：`snapshot()["z_limits"]` 仅含 `{"down": bool | None}`（不含 `"up"`）。
  - 上下都装：`{"up": bool | None, "down": bool | None}`。
  - 状态来源仍复用现有 `_poll` / `GET /api/state` / Z 点动回包的 `READZ` 解析（`reply.z_up`、`reply.z_down`），未安装一侧的原始电平变化不会出现在状态中。
- **页面条目**：[MicroCleaningVision/webui/pages.js](MicroCleaningVision/webui/pages.js) `Jog.render()` 按 `s.z_limits` 自有键（`up` / `down`）分别渲染对应指示条：
  - `data-limit-axis="up"`（显示「上限位 · 未触发/已触发/未知」）
  - `data-limit-axis="down"`（显示「下限位 · 未触发/已触发/未知」）
  - [MicroCleaningVision/webui/styles.css](MicroCleaningVision/webui/styles.css) 将 `.jog-console-z-limits` 调整为 `repeat(auto-fit,minmax(0,1fr))`，单轴或双轴显示均自适应布局。

### 4. 两开关全关时与 `0b8936d` 行为一致
- 当 `z_upper_limit_fitted=false` 且 `z_lower_limit_fitted=false` 时：
  - `Bridge._z_limits_enabled()` 为 `False`，启动、`refresh_z_limits()`、`_poll()` 与 `GET /api/state` 均不发送 `READZ`。
  - `snapshot()` 与 `/api/state` 不包含 `"z_limits"` 字段。
  - 页面不渲染 `.jog-console-z-limits` 容器及任何限位条目。
  - XY 与 Z 点动、arm、STOP、账本记账路径零变化。

---

## 二、改动量统计（相对基线 `0b8936d`）

> 合计改动 **9 个文件**（修改 7 个、新增 2 个），总计 **+560 / -76 行**。

| 类别 | 文件 | 状态 | 增加行 | 删除行 | 说明 |
| --- | --- | --- | ---: | ---: | --- |
| 生产代码 | `MicroCleaningVision/demo/web_bridge.py` | 修改 | 27 | 15 | 拆分双开关、` _build_z_limits` 过滤、`_request_home_z` 仅按下限位放行 |
| 生产代码 | `MicroCleaningVision/tools/kiosk/kiosk.json` | 修改 | 1 | 1 | 移除 `z_limits_fitted`，新增 `z_upper_limit_fitted` 与 `z_lower_limit_fitted` 默认 `false` |
| 生产代码 | `MicroCleaningVision/webui/pages.js` | 修改 | 13 | 5 | 按 `z_limits.up` / `z_limits.down` 键存在性分别渲染指示条目 |
| 生产代码 | `MicroCleaningVision/webui/styles.css` | 修改 | 1 | 1 | `.jog-console-z-limits` 改为 `auto-fit` 适配单/双条目 |
| 测试 | `MicroCleaningVision/test/test_web_bridge.py` | 修改 | 176 | 30 | 覆盖双关对照、单上/单下/全开、`home_z` 零串口拒绝与 XY+Z 点动不变性 |
| 测试 | `MicroCleaningVision/test/test_web_kiosk_config.py` | 修改 | 49 | 17 | 覆盖双开关默认 false、独立生效、非布尔 fail-closed、旧 `z_limits_fitted` 忽略 |
| 测试 | `MicroCleaningVision/webui/qa/test-real-jog-console.mjs` | 修改 | 49 | 7 | 覆盖全关隐藏、单上/单下独立呈现与高亮、双开各自高亮 |
| 文档/证据 | `DELIVERY-limits-dual-switch.md` | **新增** | 104 | 0 | 本交付说明 |
| 文档/证据 | `DELIVERY-limits-dual-switch.testlog.txt` | **新增** | 140 | 0 | 5 组测试完整原始输出留档 |

### 分类汇总

| 类别 | 文件数（修改 / 新增） | 增加行 | 删除行 | 新文件逐个点名 |
| --- | --- | ---: | ---: | --- |
| 生产代码 | 4（4 / 0） | 42 | 22 | 无 |
| 测试 | 3（3 / 0） | 274 | 54 | 无 |
| 文档/证据 | 2（0 / 2） | 244 | 0 | `DELIVERY-limits-dual-switch.md`、`DELIVERY-limits-dual-switch.testlog.txt` |
| **合计** | **9（7 / 2）** | **560** | **76** | `DELIVERY-limits-dual-switch.md`、`DELIVERY-limits-dual-switch.testlog.txt` |

---

## 三、测试数字与日志留档

完整原始输出保存于：[DELIVERY-limits-dual-switch.testlog.txt](DELIVERY-limits-dual-switch.testlog.txt)。

| 测试组 | 命令 | 基线（`0b8936d`） | 完成（本单） | 新增失败 | 日志节次 |
| --- | --- | --- | --- | ---: | --- |
| 串口子集 | `python -m pytest test/control_system/serial/ -q` | 76 passed (38 subtests) | **76 passed** (38 subtests) | 0 | `[1/5]` |
| Kiosk 配置子集 | `python -m pytest test/test_web_kiosk_config.py -q` | 8 passed | **8 passed** (19 subtests) | 0 | `[2/5]` |
| 桥 + 控制子集 | `python -m pytest test/test_web_bridge.py test/control_system/ -q` | 453 passed (232 subtests) | **457 passed** (232 subtests) | 0 | `[3/5]` |
| Python 全量 | `python -m pytest test/ -q --basetemp=<temp>` (`PYTEST_ADDOPTS=-rs`) | 基线失败仅 `JogPageTk` 2 项 | **954 passed, 2 failed, 2 skipped** (412 subtests) | **0** | `[4/5]` |
| 浏览器 E2E | `node --test webui/qa/test-real-jog-console.mjs` (`MCV_QA_BROWSER=chrome.exe`) | 4 passed, 0 failed | **5 passed, 0 failed** | 0 | `[5/5]` |

注：Python 全量中的 2 项失败与基线完全一致，均位于 `test/test_jog_panel.py`：`JogPageTkTests.test_connect_only_page_disabled`、`JogPageTkTests.test_mock_page_arms_and_jogs_to_320`；2 项跳过为无可用 Tcl/Tk 显示环境所致（`test/test_coverage_panel.py:320`、`test/test_station_workbench.py:28`）。全量测试因本机 `%TEMP%\pytest-of-ASUS\pytest-current` 既有旧符号链接权限报错，采用独立 `--basetemp` 执行以输出完整汇总，测试内容与用例集未作任何删减。

---

## 四、验收标准逐项对照

1. **串口子集 76 全过**：**做到** — 实测 `76 passed, 38 subtests passed`，证据见 [DELIVERY-limits-dual-switch.testlog.txt](DELIVERY-limits-dual-switch.testlog.txt) 第 `[1/5]` 节。
2. **桥+控制子集 ≥453 全过且新增用例全过**：**做到** — 由 `453 passed` 增至 `457 passed, 232 subtests passed`，`RealBridgeTests` 与 `ZLimitsReserveMockTests` 全部通过，证据见 [DELIVERY-limits-dual-switch.testlog.txt](DELIVERY-limits-dual-switch.testlog.txt) 第 `[3/5]` 节。
3. **全量回归新增失败 0（基线失败集 = `JogPageTk` 两用例）**：**做到** — `954 passed, 2 failed, 2 skipped`，失败集严格等于 `JogPageTkTests.test_connect_only_page_disabled` 与 `JogPageTkTests.test_mock_page_arms_and_jogs_to_320`，证据见 [DELIVERY-limits-dual-switch.testlog.txt](DELIVERY-limits-dual-switch.testlog.txt) 第 `[4/5]` 节。
4. **两开关全关行为对照（与 `0b8936d` 一致）**：**做到** — 状态字段对比：以 `DEFAULT_CONFIG`（双开关默认 `false`）启动 `Bridge` 实测 `snapshot()` 不含 `"z_limits"` 键且 `serial.writes == []`；`/api/state` 与点动链对比：`test_both_false_omits_z_limits_rejects_home_z_and_keeps_jog_chain_unchanged` 与 `test_real_both_z_limits_false_rejects_home_z_with_zero_serial_traffic` 覆盖状态省略、Z 轴点动、XY 点动与 `home_z` 拒绝；页面呈现对比：`test-real-jog-console.mjs` 第 3 项断言 `.jog-console-z-limits` 数量为 `0`。
5. **`home_z` 拒绝证据（被拒、错误码 `Z_HOME_NOT_ENABLED`、串口写入为空）**：**做到** — 双关与**仅上限位为 true**两种情形均有单测同时断言三点：抛出 `IntentError`、`.code == "Z_HOME_NOT_ENABLED"`、`serial.writes == []`（或调用前后的 `raw.writes` / `open_serial.call_count` 零增量），证据见 [test_web_bridge.py](MicroCleaningVision/test/test_web_bridge.py) 中 `test_real_upper_only_z_limit_polls_up_only_and_rejects_home_z`、`test_upper_only_shows_up_only_and_rejects_home_z_with_zero_serial_writes`、`test_real_both_z_limits_false_rejects_home_z_with_zero_serial_traffic` 及 `test_both_false_omits_z_limits_rejects_home_z_and_keeps_jog_chain_unchanged`。
6. **浏览器 E2E 不低于 4/4**：**做到** — 实测 `5/5` 全过，覆盖全关隐藏、单上限位独立呈现与高亮、单下限位独立呈现与高亮、双开关全开各自独立高亮，证据见 [DELIVERY-limits-dual-switch.testlog.txt](DELIVERY-limits-dual-switch.testlog.txt) 第 `[5/5]` 节及 [test-real-jog-console.mjs](MicroCleaningVision/webui/qa/test-real-jog-console.mjs)。

---

## 五、禁区核查与停点/未决

- **禁区核查**：`git diff --name-only 0b8936d` 仅含上述生产代码与测试文件；固件（`MicroCleaningVision/firmware/`）、串口协议与会话层、相机模块均逐字节未动；未连真串口、未部署微型电脑、未推送远端。
- **停点与未决**：无。
