# 桥接入 Z 轴点动交付说明

2026-11-25。工作树是 `D:\大创\wt-bridge-z-jog`，本地分支是 `feat/bridge-z-jog`。候选自 `feat/real-jog-console` 的 `47613a5ba29475c8fa2fed9e2acd660afb47c55d` 切出。按第 9 节变基至相机交付 `303098703a4d8568b7a6c042dca82f50ba98b12a`，此 SHA 是最终父提交。三方应用无冲突，并核对 `demo/web_bridge.py` 与 `test/test_web_bridge.py` 在相机父提交之上的增删内容逐行等同原 Z 差异。现役固件命令契约已与另一份只读本地检出的 `907f918` 核对。Z 改动保留在工作树。

## 文件与范围

| 类别 | 文件 | 增加行 | 删除行 | 改动 |
| --- | --- | ---: | ---: | --- |
| 生产代码 | `MicroCleaningVision/demo/closed_loop_fixture.py` | 36 | 1 | 扩展 F103 替身的 Z 协议、限位回包与短计数开关。 |
| 生产代码 | `MicroCleaningVision/demo/jog_panel.py` | 53 | 17 | 加入独立 Z 意图、标称换算、位置读数和确认文案。 |
| 生产代码 | `MicroCleaningVision/demo/manual_jog.py` | 110 | 12 | 复用一次性武装、确认与资源租约，预演 Z 目标并归档。 |
| 生产代码 | `MicroCleaningVision/demo/web_bridge.py` | 75 | 12 | 接入 Z 请求、共用取消代际、行程前置拒绝、快照和旧 Mock 档案兼容。 |
| 生产代码 | `MicroCleaningVision/microcleaning/control_system/orchestration/hardware_executor.py` | 170 | 3 | 复用 Stage 2 连接和同连接 STOP，核对启动回包与 READZ，完成后入账。 |
| 生产代码 | `MicroCleaningVision/microcleaning/control_system/planning/stage2_position.py` | 86 | 29 | 保存 Z 脉冲账本，扩展归零、在途、完成和未开始回滚。 |
| 生产代码 | `MicroCleaningVision/microcleaning/control_system/serial/stage2_protocol.py` | 41 | 1 | 按现役协议编码 PULSEZ、READZ，解析启动与当前段计数。 |
| 生产代码 | `MicroCleaningVision/webui/pages.js` | 50 | 5 | 在 #jog 增加 Z 区、独立档位与上下界提示，复用自动武装和原确认。 |
| 生产代码 | `MicroCleaningVision/webui/styles.css` | 7 | 1 | 增加点动台 Z 区样式与窄屏布局。 |
| 测试 | `MicroCleaningVision/test/control_system/planning/test_stage2_position.py` | 80 | 0 | 覆盖旧账本、未知状态及 Z/XY 账本生命周期。 |
| 测试 | `MicroCleaningVision/test/control_system/serial/test_stage2_protocol.py` | 57 | 0 | 覆盖 Z 命令、非法参数、启动和 READZ 回包。 |
| 测试 | `MicroCleaningVision/test/test_jog_panel.py` | 10 | 0 | 核对 Z 读数和确认文案使用独立换算。 |
| 测试 | `MicroCleaningVision/test/test_manual_jog_z.py` | 230 | 0 | 覆盖完整回执、未武装、范围、短计数、固件拒绝及取消。 |
| 测试 | `MicroCleaningVision/test/test_web_bridge.py` | 180 | 0 | 覆盖 mock 和 real 替身、旧档、在途 STOP、限位回执和微调隔离。 |
| 测试 | `MicroCleaningVision/webui/qa/test-real-jog-console.mjs` | 76 | 0 | 增加浏览器 Z 操作回归，保留两个 XY 回归。 |
| 文档 | `DELIVERY-bridge-z-jog.md` | 75 | 0 | 本交付说明。 |

### 改动量

| 类别 | 文件数 | 增加行 | 删除行 |
| --- | ---: | ---: | ---: |
| 生产代码 | 9 | 628 | 81 |
| 测试 | 6 | 633 | 0 |
| 文档 | 1 | 75 | 0 |
| 合计 | 16 | 1336 | 81 |

## Z 意图与账本

`POST /api/intents` 使用同一个 `mcv-web-v1` 的 `jog` 动作。Z 载荷严格接受 `direction` 和 `steps` 两个键，方向为 `UP` 或 `DOWN`。XY 继续使用原来的 `{dx, dy, steps, axis_steps?}`。两个载荷的区分只发生在独立点动入口，因此共享一次性武装、工作线程互斥、人工确认和 STOP 代际。处理台和微调拒绝 Z 点动。

```json
{"protocol":"mcv-web-v1","request_id":"z-example-01","intent":"jog","args":{"direction":"UP","steps":10}}
```

独立点动台的人工归零要求确认 Z 已在最低点。旧账本无 `z_steps` 时保留有效 XY，Z 保持未知。读数由 `position.z_steps` 与 `position.z_mm` 返回，未知时两者为 `null`，标称换算为 1000 脉冲/mm。页面提供 10μm、100μm、1mm、5mm 四档，在边界禁用对应方向。

桥端在确认前检查目标脉冲是否落在闭区间 [0, 20000]。越界返回 `Z_RANGE`，整条拒绝并消耗已武装的一次许可。未武装返回 `JOG_NOT_ARMED`，Z 参考未知返回 `POSITION_UNKNOWN`，单条步数超固件上限返回 `JOG_STEPS_OVER_FIRMWARE_CAP`。控制器取得资源租约后重新核对位置与目标。确认后先把账本落为 MOVING，再用 `PULSEZ` 以及 `READZ` 读取本段计数。只有 `BUSY=0` 且 `SENT` 等于请求步数才会记账，上行加 `SENT`，下行减 `SENT`。`UP` 和 `DOWN` 按原命令词发送。每次发令走独立点动的 `stage2_intent.json` 和 `stage2_receipt.json`，READZ 限位位保存在原始回包中。

固件明确回 `ERR: Z_LIMIT` 时撤销未开始的在途记录。短计数、操作者 STOP、可观察到的急停或不确定发送使共享参考失效，要求再次人工归零。固件的 `READZ` 没有急停锁存位，发生于最后一个脉冲之后且未返回错误的急停无法由单条 READZ 判定。

## 回归与证据

本单新增 28 项 Python 测试及 1 项浏览器测试。变基继承相机单 14 项 Python 测试。以下命令均在变基后从工作树的 `MicroCleaningVision/` 逐条运行。执行环境为 Python 3.12.4、Node v24.15.0。全量 Python 通过 `PYTEST_ADDOPTS=-rs` 输出跳过原因。Playwright 通过仓库支持的 `MCV_QA_BROWSER` 选用本机无头 Chrome。Python 既有 SVG 归档导出通过 `MCV_IMAGE_BROWSER` 使用隔离输出的 Chrome 启动器。两项覆盖均只作用于测试进程。实机模式的软件测试对 `serial.Serial` 使用替身。

| 命令 | 施工单基线 | 本次实测 |
| --- | --- | --- |
| `python -m pytest test/control_system/serial/ -q` | 71 通过，18 子测试通过 | 76 通过，38 子测试通过 |
| `python -m pytest test/test_web_bridge.py test/control_system/ -q` | 431 通过，207 子测试通过 | 449 通过，232 子测试通过 |
| `python -m pytest test/ -q` | 904 通过，2 失败，377 子测试通过 | 945 通过，2 项基线失败，1 跳过，402 子测试通过 |
| `node --test webui/qa/test-real-jog-console.mjs` | 2 通过 | 3 通过，0 失败 |

全量收集 948 项，新增失败为 0。失败集合与施工单一致。

- `JogPageTkTests.test_connect_only_page_disabled` 出现 `KeyError: 'jog'`。
- `JogPageTkTests.test_mock_page_arms_and_jogs_to_320` 断言窗口的视图列表中存在 `jog` 时失败。

`test/test_device_connection.py` 的 `test_actual_tk_navigation_and_execution_controls_are_disabled` 因 Tk 初始化报告无法读取 `panedwindow.tcl` 而跳过。跳过项单独计数。相机父提交的交付记录同样列出上述两个失败项。

直接启动 Edge 和 Chrome 时，既有归档用例 `BridgeTests.test_recheck_adjustment_returns_to_same_decision_and_report_keeps_correction` 出现 SVG 截图子进程超时。采用隔离输出的启动器后，该用例单独复跑通过 1 项和 4 个子测试，以上表格为使用该启动器重新执行的结果。浏览器预跑中的测试弹窗退场竞争通过具名选择器和退场等待修正。

变基后日志与本地启动器位于 `MicroCleaningVision/output/bridge-z-jog-qa/post-rebase/`，变基前的整组结果保留在同级 `final/`，首轮浏览器诊断也保存在证据目录。浏览器截图位于 `MicroCleaningVision/output/real-jog-console-qa/`。表格中的行数只统计交付文件。

## 实物验收与交付边界

本轮以替身串口完成软件验证，真实串口访问和设备指令发送均为 0。固件、串口会话文件、MCV1、相机帧路径和其他 Web 页面通过差异核查。当前候选没有本地提交、推送、合并或部署。

实物验收由发单方执行。依次核对现役固件的 READZ，人工对位且确认 Z 已在最低点后归零，用 10μm 档核对方向，用 5mm 档测导程，验证软限位拒绝，最后复核 STOP 截断后未完成运动是否保持未记账。Z 的毫米读数当前采用标称导程。
