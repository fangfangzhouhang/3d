# Tk 工作台退役前盘点报告

> **性质**：纯只读盘点报告（零业务代码改动、未运行工作台、未连接设备、未推送）。  
> **盘点基线**：分支 `feat/tk-inventory` @ `12ad654`（`12ad654 merge: touch-knob V1 into stack tip (limits dual-switch + knob component)`），工作树 `D:\大创\wt-tk-inventory`。  
> **依据口径**：桌面施工单 `brief-tk-inventory-20261125.md` 与本次交付边界约定（唯一交付文件为仓库根目录 `INVENTORY.md`）。

---

## 一、Tk 入口清单

### 1.1 主工作台入口（`demo.closed_loop_station`）

- **入口模块**：`MicroCleaningVision/demo/closed_loop_station.py`（`main()`，L263–405）
- **可拉起 Tk 界面的 CLI 参数分支**：
  1. `--workbench`（联合 `--mock`）：`closed_loop_station.py:341-344` 进入 `WorkbenchRuntime(...).run()`。运维已隔离的桌面启动脚本「工作台-Mock.bat」即执行：
     ```powershell
     python -m demo.closed_loop_station --mock --workbench --algorithm hsv --mock-scenario workbench-residual
     ```
  2. `--real`：`closed_loop_station.py:300, 341-344` 默认启用五页 Tk 工作台（`WorkbenchRuntime(...).run()`）。（注：L349–351 中的 `if args.real: from demo.station_window import StationPanel` 位于 L341 `if args.real or ...` 之后，已为不可达旧分支。）
  3. `--connect-only`：`closed_loop_station.py:302-320` 校验显式串口与相机序号后进入 `WorkbenchRuntime(..., coverage_enabled=False).run()`。
  4. `--open-run <dir>`：`closed_loop_station.py:299, 341-344` 查看已有实验目录并打开保存弹窗，同样进入 `WorkbenchRuntime(...).run()`。
- **Tk 主窗口构建路径**：
  `demo.closed_loop_station.main()` (`closed_loop_station.py:318-320, 341-344`)
  → `demo.workbench_runtime.WorkbenchRuntime.run()` (`workbench_runtime.py:819-843`)
  → `demo.station_window.WorkbenchWindow(self)` (`station_window.py:264-402`)
  → 构建 `tk.Tk()` 根窗口 + 顶部导航 + `CoverPage` / `DetectionPage` / `ReviewPage` / `MonitorPage` / `ResultsPage` (`workbench_views.py`) + 可选子弹窗 `WorkbenchCoverageHub` → `StandaloneCoveragePanel` (`workbench_coverage.py:140-197`, `coverage_panel.py`) 与 `DataSaveDialog` (`workbench_views.py:812-959`)
  → `panel.root.mainloop()` (`workbench_runtime.py:840`)。
- **注（同文件非 Tk 分支）**：不带 `--workbench`、且非 `--real` / `--connect-only` / `--open-run` 的 `python -m demo.closed_loop_station --mock`（`closed_loop_station.py:345-404`）走无头终端 CLI（`CleaningLoop` + `MockFrames` + `MockF103Serial`），不导入 `tkinter` 也不创建任何 Tk 窗口。

### 1.2 仓库内其余可拉起 Tk 界面的入口点

| 入口 | 构建路径 | 所属工具 | 说明 |
|---|---|---|---|
| `python -m demo.coverage_panel` | `coverage_panel.main()` (`coverage_panel.py:550-595`) → `StandaloneCoveragePanel` (`tk.Tk()`) | P4 独立覆盖预览面板 | 不含 `--export-only` 时启动 Tk 窗口；含 `--export-only` 时无头导出 |
| `python -m demo.stepper_jog` / `python MicroCleaningVision/scripts/keyboard_stepper.py` | `scripts/keyboard_stepper.py:9-12` → `stepper_jog.main()` (`stepper_jog.py:439-450`) → `JogWindow(root, controller)` (`tk.Tk()`) | 独立 WASD 键盘维护点动工具 | 非五页工作台组件，但同属 Tk GUI |
| `demo.station_window.StationPanel` | `StationPanel()` (`station_window.py:13-257`) | 旧单窗 Tk 确认界面 | 仅 `closed_loop_station.py:350`（不可达分支）与 `test_live_station.py:492` 仍有引用 |

> 注：经全局检索，仓库内除已隔离的桌面外部「工作台-Mock.bat」外，**不存在** `.bat` / `.ps1` 脚本拉起 `closed_loop_station` 或 `WorkbenchWindow`；仓库现有 `scripts/open_microscope.bat` 与 `scripts/start_armed_camera.ps1` 拉起的是 `demo.demo_pipeline --live`（OpenCV `cv2.imshow` 窗口，非 Tk）；`tools/kiosk/install_kiosk_task.ps1` 与 `tools/kiosk/launcher.py` 拉起的是 Web Kiosk（`demo.web_bridge` + Edge）。

---

## 二、Tk 专属模块清单（代码文件）

### 2.1 五页 Tk 工作台专属生产模块（无 Web / 无头业务消费）

| 文件路径 | 核心内容 | 被谁引用（判断依据） |
|---|---|---|
| `MicroCleaningVision/demo/station_window.py` | `StationPanel`（旧单窗 Tk）、`WorkbenchWindow`（五页 Tk 主窗口）、`import tkinter` / `ttk` / `filedialog` | 生产：`demo/workbench_runtime.py:820`、`demo/closed_loop_station.py:350`（不可达分支）；测试：`test_archive_lifecycle.py`、`test_data_retention.py`、`test_device_connection.py`、`test_jog_panel.py`、`test_live_station.py`、`test_station_workbench.py`、`test_workbench_archive.py`、`test_workbench_coverage_tk.py`。Web 端无任何引用。 |
| `MicroCleaningVision/demo/workbench_views.py` | `CoverPage`, `DetectionPage`, `ReviewPage`, `MonitorPage`, `ResultsPage`, `DataSaveDialog`, `ImageCanvas`, `PixelTransform`, `motion_chinese`, `roi_explanation`, `retention_advice`；顶层 `import tkinter` | 生产：`demo/station_window.py:269-270, 766, 781, 941, 961`、`demo/workbench_runtime.py:675`；测试：`test_data_retention.py`、`test_station_workbench.py`、`test_workbench_archive.py`。Web 端无任何引用。 |
| `MicroCleaningVision/demo/workbench_runtime.py` | `WorkbenchRuntime`、`CameraBroker`、`_CameraPanelBridge`、`_TaskEvents`、`task_files`、`task_key`；`run()` 直接启动 `WorkbenchWindow` 与 `mainloop()` | 生产：`demo/closed_loop_station.py:318, 342`、`demo/device_connection.py:121`、`demo/station_window.py:596, 608, 633, 830, 931`、`demo/workbench_coverage.py:176`；测试：`test/integration/test_workbench_flow.py`、`test_archive_lifecycle.py`、`test_data_retention.py`、`test_device_connection.py`、`test_workbench_archive.py`。Web 端无任何引用。 |
| `MicroCleaningVision/demo/workbench_coverage.py` | `WorkbenchCoverageSource`、`freeze_source`、`WorkbenchCoverageHub`（`Toplevel` 弹出覆盖面板） | 生产：`demo/station_window.py:305`、`demo/workbench_runtime.py:653`；测试：`test_coverage_evidence.py`、`test_workbench_coverage_flow.py`、`test_workbench_archive.py`、`test_workbench_coverage.py`、`test_workbench_coverage_tk.py`。Web 端无任何引用。 |
| `MicroCleaningVision/demo/coverage_panel.py` | P4 覆盖预览 Tk 面板 `StandaloneCoveragePanel`（顶层 `import tkinter`）及独立 CLI（含 `--export-only`） | 生产：`demo/workbench_coverage.py:150`；测试：`test_coverage_panel.py`、`test_coverage_session.py`（测 `--export-only` CLI）。Web 端无任何引用。 |
| `MicroCleaningVision/demo/device_connection.py` | `--connect-only` 只读连接分支：`QueryOnlyConnection` 与 `run_connection_task`（直接导入 `demo.workbench_runtime.CameraBroker` 并向 `runtime.bus` 发事件） | 生产：`demo/workbench_runtime.py:303`；测试：`test_device_connection.py`。`demo/web_bridge.py:1748-1749` 明确拒绝 `--connect-only`。 |
| `MicroCleaningVision/demo/run_archive_worker.py` | 子进程实验数据归档包装 `export_and_verify`（调用 `RunArchiveExporter` + `verify_archive` + 写 `selection_records`） | 生产：`demo/workbench_runtime.py:540`（`subprocess.Popen([sys.executable, "-m", "demo.run_archive_worker", ...])`）；测试：`test/archive_worker_scenarios.py:10`。Web 端不用它（Web 端使用 `demo/run_package.py`）。 |

### 2.2 其他独立 Tk GUI 模块（非五页工作台，但属 Tk 界面）

| 文件路径 | 核心内容 | 被谁引用（判断依据） |
|---|---|---|
| `MicroCleaningVision/demo/stepper_jog.py` | 独立 WASD 键盘维护点动 Tk 窗口 `JogWindow`（L325/L441 `import tkinter`）与 `JogController` / `JogDevice` | 生产：`MicroCleaningVision/scripts/keyboard_stepper.py:9`；测试：`test/test_stepper_jog.py`。Web 端无任何引用。 |
| `MicroCleaningVision/scripts/keyboard_stepper.py` | `demo.stepper_jog.main` 的薄启动脚本 | 仅独立维护命令行入口；无其他生产或测试引用。 |

### 2.3 需特别甄别的边界模块（不可误判为纯 Tk）

| 文件路径 | 表面关联 | 实际归属与不可直接整文件删除的理由 |
|---|---|---|
| `MicroCleaningVision/demo/closed_loop_station.py` | 包含 `--workbench` / `--open-run` / `--connect-only` / `WorkbenchRuntime` / `StationPanel` | **混合入口**：不带 `--workbench` 的 `--mock` CLI 模式、以及 `StageOverlay`、`confirm_cycle`、`confirm_pair`、`report_motion` 仍被 `test_closed_loop_station.py` 与 `test_cleaning_loop.py` 使用（不涉及 Tk）。退役工作台时只应移除 `--workbench`/`--open-run`/`--connect-only`/Tk 分支或经负责人确认是否一并下线 CLI。 |
| `MicroCleaningVision/demo/jog_panel.py` | 文件名及注释提及 Tk 主线程确认桥 | **Web Kiosk 共用后端（禁区）**：文件顶部明确 `本模块不 import tkinter`；当前 `WorkbenchWindow` 已无 `"jog"` 页，反而是 `demo/web_bridge.py` 大量依赖其 `JogConfirmBridge`、`ControllerJogSink`、`JogIntent`、`ZJogIntent`、`Z_STEPS_PER_MM`、`plan_display_lines`。**绝对不可删除**。 |
| `MicroCleaningVision/microcleaning/control_system/orchestration/workbench_events.py` | 文件名带 `workbench`、`WorkbenchEvent` | **核心编排共用模块（禁区）**：无 Tk 依赖；被 `microcleaning/control_system/orchestration/cleaning_loop.py:19`（`OperationCancelled`）直接导入，并被 `test_workbench_events.py`、`test_recheck_choice_broker.py`、`test_interactive_rewash.py` 测试。**不可直接删除**。 |
| `MicroCleaningVision/demo/coverage_session.py` | 被 `coverage_panel.py` 与 `workbench_coverage.py` 导入 | **无头覆盖计算引擎**：注释明确 `no Tk, camera, serial, workbench or execution dependencies`。当前 Web 端尚未接入覆盖规划，但该模块无任何 Tk/工作台依赖；是否随 P4/P6 界面下线或保留为离线计算接口，取决于后续范围决策。 |

---

## 三、Tk 专属测试清单

### 3.1 纯测 Tk 工作台 / Tk 面板 / Tk 专属模块的文件

> 用例数经由 Python `ast` 对 `MicroCleaningVision/test/` 下测试类 `test_*` 方法静态统计；当前基线全量结果引用自仓库留档 `DELIVERY-limits-dual-switch.md` / `DELIVERY-limits-dual-switch.testlog.txt`（`954 passed, 2 failed, 2 skipped`）。

| 测试文件路径 | 测试类与用例数 | 覆盖对象与说明 |
|---|---|---|
| `MicroCleaningVision/test/test_station_workbench.py` | `PixelMappingTests`(1) + `TkWorkbenchTests`(1) + `TkWorkbenchAdversarialTests`(6) = **8 项** | 测 `WorkbenchWindow` 五页主循环、页面切换、`PixelTransform`、`MonitorPage` 喷头投影与 ROI 对比图。注：无可用 Tk 显示环境时 `TkWorkbenchTests` 触发 `skipTest`（占基线 2 skip 之一）。 |
| `MicroCleaningVision/test/test_workbench_coverage_tk.py` | `WorkbenchCoverageTkTests` = **3 项** | 测五页 Tk 工作台 + `WorkbenchCoverageHub` + `StandaloneCoveragePanel` 联调与导航守卫。 |
| `MicroCleaningVision/test/test_archive_lifecycle.py` | `ArchiveLifecycleTests` = **3 项** | 测真实 Tk `WorkbenchWindow` 关闭与 `run_archive_worker` / `archive_worker_scenarios.py` 子进程有界退出。 |
| `MicroCleaningVision/test/test_data_retention.py` | `RetentionTests` = **16 项** | 测 `WorkbenchRuntime` 数据保留策略、`DataSaveDialog`、`retention_advice`、`--open-run` 与 `WorkbenchWindow` 事件隔离。 |
| `MicroCleaningVision/test/test_workbench_archive.py` | `ArchiveRuntimeTests`(20) + `ArchivePageTests`(4) = **24 项** | 测 `WorkbenchRuntime` 后台归档锁/子进程、`ResultsPage` / `WorkbenchWindow` 归档状态更新与旧事件隔离。 |
| `MicroCleaningVision/test/test_device_connection.py` | `TestQueryConnection`(7) + `ConnectionRuntimeTests`(5) + `ConnectionCLITests`(3) = **15 项** | 测 `--connect-only`（`demo.device_connection` + `WorkbenchRuntime` + `WorkbenchWindow`）。 |
| `MicroCleaningVision/test/test_coverage_panel.py` | `CoveragePanelTests` = **7 项** | 测独立 Tk 面板 `StandaloneCoveragePanel`（无 Tk 显示环境时 `make_panel` 触发 `skipTest`，占基线 2 skip 之一）。 |
| `MicroCleaningVision/test/test_workbench_coverage.py` | `WorkbenchCoverageTests` = **5 项** | 测 `WorkbenchCoverageHub` 与 `freeze_source`（无 Tk 弹窗，但直接测 Tk 工作台覆盖适配器）。 |
| `MicroCleaningVision/test/integration/test_workbench_coverage_flow.py` | `WorkbenchCoverageFlowTests` = **3 项** | 测 `WorkbenchRuntime` 发布覆盖输入与 `freeze_source` / `export_bound_preview`。 |
| `MicroCleaningVision/test/integration/test_workbench_flow.py` | `WorkbenchFlowTests` = **7 项** | 提供 `make_runtime` 辅助函数并测 `WorkbenchRuntime` 启动失败清理及 `CleaningLoop` 审定流。（注意：`run_reviewed` 辅助函数还被 `test_quality_report.py`、`test_workbench_events.py`、`test_workbench_archive.py` 导入；`make_runtime` 被多个测试导入。） |
| `MicroCleaningVision/test/archive_worker_scenarios.py` | **辅助夹具脚本（0 用例）** | 专供 `test_archive_lifecycle.py` 与 `test_workbench_archive.py` 模拟 `run_archive_worker` 子进程故障屏障。 |
| `MicroCleaningVision/test/test_stepper_jog.py` | `ControllerTests`(10) + `DeviceTests`(12) + `TkTests`(5) = **27 项** | 独立 WASD Tk 窗口 `demo.stepper_jog`（`JogController` / `JogDevice` / `JogWindow`）全套测试（非五页工作台）。 |

### 3.2 混合测试文件（含 Tk 用例，也含非 Tk/共用逻辑用例，删除前须拆分）

| 测试文件路径 | 用例分布 | Tk 相关部分与基线失败定位 |
|---|---|---|
| `MicroCleaningVision/test/test_jog_panel.py` | 共 **14 项**：`JogModeTests`(5) + `JogConfirmBridgeTests`(4) + `BuildControllerTests`(3) + **`JogPageTkTests`(2)** | 前 3 个类（12 项）测试 `demo.jog_panel` 无头逻辑（Web 桥共用）；**`JogPageTkTests` 2 项为 Tk 工作台专属用例，且为当前基线全部 2 项失败**：<br>1. `JogPageTkTests.test_mock_page_arms_and_jogs_to_320`（`test_jog_panel.py:199-227`，在 L205 断言 `'jog' in window.views` 失败）；<br>2. `JogPageTkTests.test_connect_only_page_disabled`（`test_jog_panel.py:229-244`，在 L238 `window.views["jog"]` 报 `KeyError: 'jog'`）。 |
| `MicroCleaningVision/test/test_live_station.py` | 共 **17 项**：`ClosedLoopPreviewTests`(4) + `LiveStationTests`(11) + `OneWindowTests`(2) | `OneWindowTests.test_confirmation_and_first_labels_share_one_window`（`test_live_station.py:484-515`）导入 `demo.station_window.StationPanel` 并创建 Tk 窗口；其余 16 项测 `CameraPreview` / `live_station`（OpenCV 预览，非 Tk）。 |
| `MicroCleaningVision/test/test_coverage_session.py` | 共 **8 项**：`CoverageSessionTests`(8) | 其中 2 项（`test_cli_has_no_implicit_diameter`、`test_headless_cli_export_and_replay_preserve_exact_plan`，L128–139）调用 `demo.coverage_panel.main()` 的 CLI（`--export-only`）；其余 6 项测无头 `coverage_session`。 |
| `MicroCleaningVision/test/control_system/reporting/test_coverage_evidence.py` | 共 **8 项** | 从 `test_workbench_coverage` 借用了夹具 `source_fixture`（L8），核心测试 `coverage_evidence` 与 `quality_report`。 |
| `MicroCleaningVision/test/control_system/orchestration/test_cleaning_loop.py` | 共 **36 项** | 其中 2 项（L443–500：`test_stage_overlay_...`、`test_prompt_text_...`）从 `demo.closed_loop_station` 导入 `StageOverlay` / `confirm_cycle`（非 Tk 部分）。 |
| `MicroCleaningVision/test/integration/test_closed_loop_station.py` | 共 **8 项** | 测 `demo.closed_loop_station.main(["--mock", ...])` 无头 CLI（不加 `--workbench`，不启动 Tk）。 |

> 注：`MicroCleaningVision/test/test_manual_jog.py:349-365`（`test_import_and_constructor_work_when_gui_imports_are_blocked`）反向验证 `demo.manual_jog` 不得导入 `tkinter`，本身不依赖 Tk。

---

## 四、共用后端清单（退役禁区）

以下模块被 **Web Kiosk / `demo.web_bridge` / CLI** 与 **Tk 工作台** 同时使用（或构成 Web 桥核心运动/安全/协议/硬件链），**不在退役范围，删除 Tk 时绝对禁止修改或删除**：

| 模块路径 | Tk 侧引用点 | Web Kiosk / CLI 侧引用点 |
|---|---|---|
| `MicroCleaningVision/demo/web_bridge.py` | 无（Web 专属桥） | Web Kiosk 主服务（`Bridge` / `Server` / `Handler`），`tools/kiosk/launcher.py`、`webui/qa/*`、`test_web_bridge.py`、`test_web_kiosk_config.py`、`test_mv_camera.py` |
| `MicroCleaningVision/demo/jog_panel.py` | 原为工作台点动无头层设计（当前 `WorkbenchWindow` 已无 `jog` 页） | **`web_bridge.py:120, 152, 226, 566, 620, 742, 896, 935, 1337, 1491`** 导入 `JogConfirmBridge`, `ControllerJogSink`, `JogIntent`, `ZJogIntent`, `Z_STEPS_PER_MM`, `plan_display_lines`；`webui/docs/test_jog_axes_delta91.py` |
| `MicroCleaningVision/demo/manual_jog.py` | 仅经 `jog_panel` 同属点动架构 | **`web_bridge.py:121, 621`**（`JogController`）、`demo/jog_panel.py:30`；`test_manual_jog.py`、`test_manual_jog_z.py`、`test_jog_stop.py` |
| `MicroCleaningVision/demo/closed_loop_fixture.py` | `workbench_runtime.py:20`、`closed_loop_station.py:21` | **`web_bridge.py:122, 1454`**（`MockF103Serial`, `MockFrames`）、`jog_panel.py:363`、`webui/qa/test-real-jog-console.mjs`、`webui/qa/test-touch-knob-bridge.mjs`、`test_web_bridge.py`、多份核心测试 |
| `MicroCleaningVision/demo/image_ops.py` | `closed_loop_station.py:22`、`device_connection.py:85` | **`web_bridge.py:123`**（`FrozenSegmenter`）、`camera_preview.py:380`、`reporting.py:17`、`single_frame.py:29`、`live_station.py:82, 192`、`demo_pipeline.py:12` |
| `MicroCleaningVision/demo/motion_mode.py` | 经 `manual_jog` / `single_frame` 间接共用 | `manual_jog.py`（`_stage2_move`）、`cli.py:14`、`single_frame.py:30`、`demo_pipeline.py:21`、`test_position_lifecycle.py` |
| `MicroCleaningVision/demo/reporting.py` | 间接受 `manual_jog` / `motion_mode` 使用 | `manual_jog.py:20`、CLI/单帧流程 |
| `MicroCleaningVision/demo/mv_camera.py` | 无 | `web_bridge.py:768`（`MindVisionFrames`）、`test_mv_camera.py` |
| `MicroCleaningVision/demo/run_package.py` | 无 | `web_bridge.py:25`（`DatasetError`, `RunPackageStore`）、`webui/qa/test_dataset_status_delta12.py` |
| `MicroCleaningVision/demo/camera_preview.py` | `workbench_runtime.py:19`（`CameraPreview`）、`closed_loop_station.py:20` | `live_station.py:20`（OpenCV 实时窗口）、`test_cleaning_loop.py:460`、`test_live_station.py` |
| `MicroCleaningVision/microcleaning/control_system/planning/stage2_position.py` | `workbench_runtime.py:24`、`closed_loop_station.py:28` | `web_bridge.py:124, 166, 942, 960, 1383`、`manual_jog.py:22`、`jog_panel.py:32`、`stepper_jog.py:17`、`cleaning_loop.py:24` |
| `MicroCleaningVision/microcleaning/control_system/planning/stage2_axes.py` | `workbench_views.py:35`、`closed_loop_station.py:30` | `web_bridge.py:897`（`MAX_PULSE_STEPS`）、`jog_panel.py:31`、`manual_jog.py:23` |
| `MicroCleaningVision/microcleaning/control_system/serial/stage2_protocol.py` | `workbench_views.py:45` | `web_bridge.py:458, 973`（`encode_hello`, `encode_read_z`, `parse_stage2_reply`, `Stage2ProtocolError`）、`stepper_jog.py:20`、`manual_jog.py:29`、`stage2_link.py` |
| `MicroCleaningVision/microcleaning/control_system/serial/serial_port.py` | 经 `f103_session` / `stage2_link` 间接使用 | `web_bridge.py:110, 153, 512`（`available_ports_message`, `open_serial_port`） |
| `MicroCleaningVision/microcleaning/control_system/serial/resource_lease.py` | `workbench_runtime.py:28`、`device_connection.py:16` | `web_bridge.py:511`、`manual_jog.py:27`、`stepper_jog.py:19` |
| `MicroCleaningVision/microcleaning/control_system/serial/f103_session.py` | `workbench_runtime.py:25`、`device_connection.py:15`、`closed_loop_station.py:33` | 经 `manual_jog` → `motion_mode._stage2_move` → `Stage2SerialLink` / `F103SerialSession`、`hardware_executor`、`cleaning_loop` 共用 |
| `MicroCleaningVision/microcleaning/control_system/serial/stage2_link.py` | `workbench_runtime.py:26`、`closed_loop_station.py:34` | `manual_jog.py:28`、`motion_mode.py`、`hardware_executor.py` |
| `MicroCleaningVision/microcleaning/control_system/serial/stm32_serial.py`、`stm32_protocol.py` | `workbench_runtime.py:27`、`closed_loop_station.py:35` | `hardware_executor.py`、`pump_mode.py`、`single_frame.py` |
| `MicroCleaningVision/microcleaning/control_system/safety/*`（`motion_gate.py`, `fixed_rule.py`, `governor.py`, `maintenance.py`） | `closed_loop_station.py:31-32` | `manual_jog.py`、`motion_mode.py`、`cleaning_loop.py`、`hardware_executor.py` |
| `MicroCleaningVision/microcleaning/control_system/orchestration/*`（含 `cleaning_loop.py`, `hardware_executor.py`, `result_evidence.py`, `target_adapter.py`, `task_model.py`, `workbench_events.py`） | `workbench_runtime.py:21-23`、`device_connection.py:14` | `closed_loop_station.py`（无头 CLI）、`test_cleaning_loop.py`、`test_workbench_events.py`、`test_recheck_choice_broker.py`、`reporting/evidence_reader.py` |
| `MicroCleaningVision/microcleaning/control_system/reporting/*`（`quality_report.py`, `evidence_reader.py`, `coverage_evidence.py`） | `workbench_runtime.py:29`、`workbench_views.py:10`、`station_window.py:674, 796, 809`、`workbench_coverage.py:13` | `cleaning_loop.py`、`data_learning/run_archive.py:25`、报告/数据档案核心库 |
| `MicroCleaningVision/microcleaning/data_learning/*`（含 `run_archive.py`, `image_quality.py`, `usb_camera.py` 等） | `run_archive_worker.py:22`、`device_connection.py:86` | `cleaning_loop.py`、`camera_preview.py`、`live_station.py`、独立 CLI `python -m microcleaning.data_learning.run_archive` |
| `MicroCleaningVision/microcleaning/vision/*`、`contracts.py`、`ports.py` | 经 `FrozenSegmenter` / `CleaningLoop` 使用 | `web_bridge.py`（`FrozenSegmenter`）、所有视觉/规划/闭环模块 |
| `MicroCleaningVision/tools/kiosk/*`、`MicroCleaningVision/webui/*` | 无 | Web Kiosk 启动器、配置加载与全套 Web 前端（含 `webui/shape_bridge.py`） |

---

## 五、Tk 独有功能清单（交负责人裁决去留）

> 下表严格对照 Tk 工作台代码与 `demo/web_bridge.py` + `MicroCleaningVision/webui/*` 现状列出差异；本单仅客观记录现状，**不做任何去留裁决**。

| 序号 | 功能名称 | Tk 侧所在文件与位置 | Web Kiosk 侧现状 |
|---|---|---|---|
| 1 | **HTML / CSV / 打印（另存 PDF）报告导出**（生成版本化 `reports/report_*/index.html`、`task.csv`、`targets.csv`、`attempts.csv`、`coverage_previews.csv`、`report_manifest.json`，并在 `report_ready` 时 `#print` 触发浏览器打印） | `demo/workbench_views.py` (`ResultsPage`, L636–645, 692–702)<br>`demo/station_window.py` (`WorkbenchWindow.export`, L913–919)<br>`demo/workbench_runtime.py` (`WorkbenchRuntime.report`, L760–781)<br>底层：`microcleaning/control_system/reporting/quality_report.py` (`export_report`) | **无对应**：Web 端 `web_bridge.py:1214` 仅写内部 `report_<hex>.json` 并入 `RunPackageStore` 数据包；`webui/pages.js` 的 `Report` 页只做页内展示与「上传到云」，无 HTML/CSV 导出，也无打印/另存 PDF。 |
| 2 | **实验数据正式保留 / SHA256 归档弹窗与暂存策略**（`--archive-policy selected` 暂存于 `待决定暂存/`；`DataSaveDialog` 选择本机或共享目录、填写用途/理由/人工勾选、`retention_advice` 价值建议、「暂不保留」`defer_retention`、调用 `run_archive_worker` 执行 `RunArchiveExporter` + `verify_archive` + 写 `selection_records`） | `demo/workbench_views.py` (`retention_advice`, L792–810; `DataSaveDialog`, L812–959)<br>`demo/workbench_runtime.py` (`_schedule_archive`, `save_archive`, `defer_retention`, `_execute_archive`, L439–615)<br>`demo/run_archive_worker.py` (`export_and_verify`)<br>`demo/station_window.py` (`show_data_save`, L930–942) | **无对应（机制不同）**：Web 端使用 `demo/run_package.py` (`RunPackageStore`) 与 `webui/dataset-upload.js` 的「上传到云」（打包 ZIP 后等待外部拉取 `/api/dataset/*`），无 `RunArchiveExporter` 逐文件归档、无本机/共享目录自选弹窗、无用途/理由填写与价值建议、无「暂不保留」。 |
| 3 | **结果页目标质量人工复核与撤销审计日志**（在结果页对单个目标选择「待质量复核 / 人工确认已洗净 / 人工确认有残留 / 撤销人工结论」+ 必填复核依据，追加写入 `review_log.jsonl` 而不篡改原算法结论） | `demo/workbench_views.py` (`ResultsPage`, L603–609)<br>`demo/station_window.py` (`quality_review`, L903–911)<br>`demo/workbench_runtime.py` (`quality_review`, L783–791)<br>底层：`evidence_reader.record_quality_review` | **无对应**：Web 端 `web_bridge.py` 与 `webui/` 未接入 `record_quality_review` / `review_log.jsonl`。 |
| 4 | **打开历史任务目录与本地资源管理器跳转**（封面/结果页「打开历史任务」目录选择器、`--open-run <dir>` 启动直开、结果页「原始证据目录」`os.startfile`、保存弹窗「打开暂存文件夹 / 打开正式副本」） | `demo/station_window.py` (`choose_history`, L920–928; `open_data_location`, L944–953; `open_evidence`, L955–958)<br>`demo/workbench_runtime.py` (`load_results`, L750–758; `run` `--open-run`, L825–838)<br>`demo/closed_loop_station.py:299` | **无对应**：Kiosk 浏览器沙箱内无桌面目录选择器与 `os.startfile` 打开文件夹；`web_bridge.py:295` 虽有内部 `load_report()` 方法，但 HTTP `Handler` 未暴露读取历史目录的端点或 UI 入口。 |
| 5 | **结果页按「清洗轮次 / 复检轮次」切换及真实图像对比（全图 / 分割 Mask / ROI 放大图 / 弹窗放大）** | `demo/workbench_views.py` (`ResultsPage`, L613–636, 704–747)<br>`demo/station_window.py` (`result_images`, L893–901; `zoom_result` / `_comparison_popup`, L960–992)<br>`demo/workbench_runtime.py` (`comparison_images`, L793–817) | **部分概念类似，图像载体无对应**：Web 端 `Report` 页可看多轮汇总表并在 `treatment` 页查看单目标历史表，但仅展示合成 SVG 裁切（`targetCropSVG`）与单张 SVG 复检全图，无真实相机/分割 Mask/ROI 裁剪图切换与双图弹窗放大。 |
| 6 | **智能覆盖预览与多驻点离线仿真面板**（三图同屏：原图 + 完整 Mask + 预计覆盖；虚拟直径与目标/驻点上限/步长调整；9 图层开关与透明度；逐驻点播放；绑定任务帧并导出 `coverage_previews/` 至任务报告） | `demo/workbench_coverage.py` (`WorkbenchCoverageHub`, `freeze_source`)<br>`demo/coverage_panel.py` (`StandaloneCoveragePanel`)<br>`demo/workbench_views.py` (`ReviewPage`, L302–307; `MonitorPage`, L409–416)<br>`demo/station_window.py:471-503` | **无对应**：Web 端仅在 `slide-align.js:46-47` 使用固定常数 `SPRAY_COVERAGE_RADIUS_MM = 1.2` 画单圆示意，未接入 `coverage_planner` / `coverage_session` / `coverage_visualization` / `coverage_archive` / `coverage_evidence`。 |
| 7 | **完整真实闭环执行流（`CleaningLoop` + 5 种分割算法 + 真实 USB 相机抓图 + 同会话喷水 + 实时 ROI 验算）**（含 `FrozenSegmenter` `local/hsv/otsu/exg/exr`、`CameraPreview`/`CameraBroker`、人工拖拽矩形补框、逐步移动/对位/短喷/回程/后图/配准比对弹窗确认、四选一复检决策 `rewash/next/retake/pause`、`MonitorPage` 喷头中心步数投影小图与前/后/三色叠加对比） | `demo/workbench_runtime.py` (`_run_task`, `review`, `confirm`, `compare`, `recheck_decision`, L301–418, 617–748)<br>`demo/workbench_views.py` (`DetectionPage`, `ReviewPage`, `MonitorPage`)<br>`demo/station_window.py` (`_event`, L632–854) | **无对应**：Web 端目前仅在 `Jog` 页接通了真实串口 XY/Z 点动与 `MindVisionFrames` 预览；`web_bridge.py:1435-1440` 明确拒绝 Real 模式下的 `clean` / `recheck.*` / `target.*` / `adjust.*`，Web 的扫描/审核/清洗/复检/点喷目前仍全部是桥端合成脚本（`MOCK_AREA_BEFORE/AFTER`、SVG 全景）。 |
| 8 | **`--connect-only` 真实设备仅连接、只读查询与单帧采图模式**（发送 `HELLO`/`READXY`/`MCV1|PING`/`MCV1|STATUS` 四项只读查询 + 实时预览采图存档 `connection_*/capture_*.json`，禁用一切运动与喷水） | `demo/device_connection.py` (`QueryOnlyConnection`, `run_connection_task`)<br>`demo/closed_loop_station.py:302-320`<br>`demo/station_window.py:392-399, 635-650` | **无对应**：`demo/web_bridge.py:1748-1749` 明确报错拒绝 `--connect-only`。 |
| 9 | **独立 WASD 键盘维护点动窗口**（与旧单窗 `StationPanel`） | `demo/stepper_jog.py` (`JogWindow`) + `scripts/keyboard_stepper.py`<br>`demo/station_window.py` (`StationPanel`, L13–257) | **无对应**：Web 端为触屏点动控制台（`Jog`）与滑动微调（`SlideAlign`），无独立 WASD 键盘 Tk 窗口与 `StationPanel`。 |

---

## 六、04 页默认打开机制（定位说明）

### 6.1 Tk 工作台直接停在「04 结果与报告」页的代码路径

在 `WorkbenchWindow` 中，「04 结果报告」（页面主标题 `"04  结果与报告"`，定义于 `MicroCleaningVision/demo/workbench_views.py:569`）对应的页面键名为 `"results"`（`station_window.py:262, 340`）。启动后直接跳转到该页的机制位于以下调用链：

1. **入口触发（`--open-run`）**：
   - `MicroCleaningVision/demo/closed_loop_station.py:299` 定义参数 `--open-run <Path>`；第 341–344 行当 `args.open_run is not None` 时进入 `WorkbenchRuntime(...).run()`。
2. **窗口构造先落封面，随后后台读档**：
   - `WorkbenchRuntime.run()`（`MicroCleaningVision/demo/workbench_runtime.py:819-821`）构造 `WorkbenchWindow(self)`；窗口构造末尾 `station_window.py:307, 400` 初始化为 `"cover"` 并执行 `self.navigate("cover")`。
   - 紧接着 `workbench_runtime.py:825-828` 检查 `elif opened is not None:`：把窗口标题设为 `"MicroCleaningVision · 实验数据保存"`，并调用 **`self.load_results(opened)`**。
3. **默认 `auto_navigate=True` 触发切页**：
   - `WorkbenchRuntime.load_results(folder, *, auto_navigate=True)`（`workbench_runtime.py:750-758`）在后台线程 `mcv-evidence-reader` 中调用 `read_run(folder)`，随后向总线发射事件：
     `self._task_event("results", folder, snapshot=snapshot, auto_navigate=auto_navigate)`（`auto_navigate` 默认为 `True`）。
   - `WorkbenchWindow._pump()` 每 40 ms 轮询 `EventBus`（`station_window.py:862-885`），`_event()` 在处理 `kind == "results"` 时（`station_window.py:824-839`）：
     ```python
     if payload.get("auto_navigate", True) and not self.runtime.active:
         self.navigate("results")
     ```
     由于此时 `self.runtime.active` 为 `False` 且 `auto_navigate` 为 `True`，工作台立即调用 `self.navigate("results")` 切换到「04 结果与报告」页。
   - 同时，`workbench_runtime.py:829-838` 通过 `panel.root.after(100, show_saved_data)` 轮询等待 `panel.snapshot is not None`，然后自动调用 `panel.show_data_save()` 弹出 `DataSaveDialog`。

### 6.2 常规 `--mock --workbench` 启动与任务结束跳转对照

- **不带 `--open-run` 启动时**（如桌面「工作台-Mock.bat」命令 `python -m demo.closed_loop_station --mock --workbench --algorithm hsv --mock-scenario workbench-residual`）：
  - `WorkbenchRuntime.run()` 既不是 `connection_only` 也没有 `open_run`，因此不会调用 `load_results()`，窗口启动后停在 `station_window.py:400` 设置的 **`"cover"`（封面页）**，且 `_refresh_nav()`（`station_window.py:432-443`）因 `self.snapshot is None` 将 `"results"` 按钮置为禁用（`navigate("results")` 第 416 行也会直接 return）。
- **任务运行结束后自动跳 04 页**：
  - 在 `WorkbenchRuntime._run_task()` 的 `finally` 块（`workbench_runtime.py:400-417`），任务收尾后在后台读取 `snapshot = read_run(folder)`，先置 `self._active = False` 并发射 `idle`，再发射 `results` 事件（`auto_navigate=bool(snapshot.get("report_ready"))`）。若任务满足 `report_ready == True`，`station_window.py:835-836` 自动跳转到 `"results"`（04 页）；此外，人工点击「打开历史任务」（`station_window.py:920-928` `choose_history()`）也会调用 `load_results(folder)`（默认 `auto_navigate=True`）直接进入 04 页。
- **附：Web Kiosk 侧的同类状态恢复跳报告机制（供现场对照）**：
  - Web 端 `demo/web_bridge.py:145-150, 211-235` 在 Mock 模式启动时会自动读取输出目录下的 `session_state.json`（`mcv-web-session-v2`）恢复上次保存的 `phase` 和 `report`；`MicroCleaningVision/webui/app.js:58` 经 `webui/loop.js:29-36` 的 `loopRoute()` 判断：若 `state?.phase === 'done' && state.report`，则自动将路由切到 `'report'`（「结果报告」页）。

---

## 七、仓库内引用残留点清单

> 下表列出仓库内提到 Tk 工作台（`closed_loop_station --workbench` / `WorkbenchWindow` / `StationPanel` / `WorkbenchRuntime` / `coverage_panel` / `stepper_jog`）的文档、配置与历史日志位置。

### 7.1 代码入口与脚本/配置

- `MicroCleaningVision/demo/closed_loop_station.py:5, 299-300, 318-320, 341-344, 349-351`（CLI 参数 `--workbench` / `--open-run` / `--connect-only` 及 `WorkbenchRuntime` / `StationPanel` 调用）
- `MicroCleaningVision/demo/cli.py:148`（错误提示仍引导 `python -m demo.closed_loop_station --real`）
- `MicroCleaningVision/scripts/keyboard_stepper.py:9`（导入 `demo.stepper_jog.main`）
- `MicroCleaningVision/project_state.yaml:13, 127-166, 272-331, 414, 478-496, 576, 593, 616-619`（记录 `workbench_runtime`、`workbench_views`、`closed_loop_entry`、`workbench_manual`、`p6_workbench_integration`、`workbench_connection_only_20261030` 等字段）

### 7.2 根目录文档与交付说明

- `AGENTS.md:7`（提及 `2026-10-10 本轮已批准工作台复洗...`）
- `DELIVERY-bridge-z-jog.md:62-63`（记录基线失败 `JogPageTkTests` 两项）
- `DELIVERY-camera-frames.md:84-91`（记录 `CoveragePanelTests`、`JogPageTkTests`、`TkWorkbenchAdversarialTests`）
- `DELIVERY-limits-dual-switch.md:83, 86, 94` 及 `DELIVERY-limits-dual-switch.testlog.txt:50-118`（记录基线失败 `JogPageTk` 2 项与 Tk skip 2 项）
- `DELIVERY-real-jog-console.md:59-60`（记录 `JogPageTkTests` 基线失败）
- `DELIVERY-touch-knob.md:40`（记录 `JogPageTkTests` 基线失败）
- `test-log-camera-frames.txt`、`test-log-final.txt`（全量测试日志中的 Tk 用例与 `JogPageTk` 记录）

### 7.3 `MicroCleaningVision/` 文档与说明材料

- `MicroCleaningVision/AGENTS.md:36`（描述 `demo.closed_loop_station` 窗口确认流程）
- `MicroCleaningVision/README.md:3, 15-28, 45-55, 66-88, 106-122`（含 `--mock --workbench` 启动命令、`coverage_panel` 命令与五页工作台交接说明）
- `MicroCleaningVision/说明文档/软件组/可视化工作台操作手册.md`（全篇：五页工作台 v3、`--connect-only`、覆盖预览三图同屏、--mock --workbench 手册）
- `MicroCleaningVision/说明文档/软件组/工作台复洗与位置管理验收_2026-10-10.md`（Tk 工作台 v3 验收记录）
- `MicroCleaningVision/说明文档/软件组/覆盖预览三图同屏与导航验收_2026-10-13.md:11-14`（`coverage_panel` 与五页工作台验收）
- `MicroCleaningVision/说明文档/软件组/智能覆盖规划_P3_P4.md:20-21, 38, 107-144`、`智能覆盖规划_P5.md:110, 175`、`智能覆盖规划_P6.md:23-32, 51-57, 92`、`智能覆盖规划_P6_续接记录.md`（P3/P4/P6 Tk 面板与五页工作台集成说明）
- `MicroCleaningVision/说明文档/软件组/WASD维护点动.md:51`（`stepper_jog` / `keyboard_stepper` 说明）
- `MicroCleaningVision/说明文档/硬件组/现场可测入口.md:5, 19, 26-28, 40, 46`、`串口协议与参数.md:91`、`MicroCleaningVision/说明文档/硬件组/README.md:42`、`MicroCleaningVision/firmware/Gate0-8_实物联调进度记录.md:153`
- `MicroCleaningVision/说明文档/总流程说明/团队总流程与输入输出.md:11, 13, 47, 67`、`一条启动命令的实物联调差距.md:17`
- `MicroCleaningVision/说明文档/进度记录/实时进度记录.md`、`提交与拉取日志.md`、`单入口闭环续做记录.md`
- `MicroCleaningVision/说明文档/项目记忆/PROJECT.md`、`ARCHITECTURE.md`、`INTERFACES.md`、`DECISIONS.md`、`EXPERIMENTS.md`、`ROADMAP.md`
- `MicroCleaningVision/webui/docs/` 下历史增量对比与测试日志（如 `baseline-inventory-delta*.json`、`test-comparison-delta*.json`、`baseline-tests*.log` 等记录有 `workbench_events` / Tk 基线清单，属历史产物留档）

---

## 八、后续退役执行单建议范围（供拆单参考，本单未做任何改动）

> 正式退役执行单须在 **负责人（ark）对第五节「Tk 独有功能清单」逐项裁决去留** 后下发；下方按“整体下线五页 Tk 工作台（含覆盖弹窗）”给出预期边界。

### 8.1 预计可直接删除的代码文件

1. **五页 Tk 工作台核心（5 个）**：
   - `MicroCleaningVision/demo/station_window.py`
   - `MicroCleaningVision/demo/workbench_views.py`
   - `MicroCleaningVision/demo/workbench_runtime.py`
   - `MicroCleaningVision/demo/device_connection.py`（注：仅在确认一并退役 `--connect-only` 时删除）
   - `MicroCleaningVision/demo/run_archive_worker.py`（注：仅在确认不迁移 `RunArchiveExporter` 工作流给其他调用方时删除）
2. **覆盖预览 Tk 面板（2 个，需裁决是否下线离线覆盖预览）**：
   - `MicroCleaningVision/demo/workbench_coverage.py`
   - `MicroCleaningVision/demo/coverage_panel.py`（若保留无头 `--export-only` 能力，则需先迁移走 `export-only` 入口再删 UI；`demo/coverage_session.py` 无 Tk 依赖，视 P1–P6 规划去留而定）
3. **独立 WASD 键盘 Tk 工具（2 个，需单独确认是否同批退役）**：
   - `MicroCleaningVision/demo/stepper_jog.py`
   - `MicroCleaningVision/scripts/keyboard_stepper.py`

### 8.2 预计可直接删除的测试文件

- `MicroCleaningVision/test/test_station_workbench.py`（8 项）
- `MicroCleaningVision/test/test_workbench_coverage_tk.py`（3 项）
- `MicroCleaningVision/test/test_archive_lifecycle.py`（3 项）
- `MicroCleaningVision/test/test_data_retention.py`（16 项）
- `MicroCleaningVision/test/test_workbench_archive.py`（24 项）
- `MicroCleaningVision/test/test_device_connection.py`（15 项，随 `device_connection.py`）
- `MicroCleaningVision/test/archive_worker_scenarios.py`（测试夹具）
- （若一并退役覆盖 Tk 面板）：`MicroCleaningVision/test/test_coverage_panel.py`（7 项）、`MicroCleaningVision/test/test_workbench_coverage.py`（5 项）、`MicroCleaningVision/test/integration/test_workbench_coverage_flow.py`（3 项）
- （若一并退役 `stepper_jog`）：`MicroCleaningVision/test/test_stepper_jog.py`（27 项）

### 8.3 预计需改动的引用点清单

1. **`MicroCleaningVision/demo/closed_loop_station.py`**：
   - 若保留无头 `--mock` CLI：移除 `--workbench`、`--open-run`、`--connect-only` 及 `WorkbenchRuntime` / `StationPanel` 分支，保留 `StageOverlay` / `confirm_cycle` / `confirm_pair` / 无头 `CleaningLoop` CLI。
   - 若连同 `closed_loop_station` CLI 一并下线，则需同步迁移 `test_cleaning_loop.py`（2 项）与 `test_closed_loop_station.py`（8 项）。
2. **`MicroCleaningVision/test/test_jog_panel.py`**：
   - 保留 `JogModeTests`（5 项）+ `JogConfirmBridgeTests`（4 项）+ `BuildControllerTests`（3 项）共 12 项共用无头测试；
   - **删除 `JogPageTkTests`（2 项，L187–244）**——这 2 项即为当前基线唯二失败的用例。
3. **`MicroCleaningVision/test/test_live_station.py`**：
   - 删除或替换依赖 `demo.station_window.StationPanel` 的 `OneWindowTests.test_confirmation_and_first_labels_share_one_window`（L484–515），保留其余 16 项。
4. **`MicroCleaningVision/test/integration/test_workbench_flow.py`**、**`test/control_system/reporting/test_quality_report.py`**、**`test/control_system/orchestration/test_workbench_events.py`**、**`test/control_system/reporting/test_coverage_evidence.py`**：
   - `test_quality_report.py:9`、`test_workbench_events.py:8` 从 `test_workbench_flow` 导入 `run_reviewed`（该函数本身不依赖 `WorkbenchRuntime`/Tk，只用 `CleaningLoop` + `HardwareExecutor`）；删除 `test_workbench_flow.py` 中的 `make_runtime` 与 `WorkbenchFlowTests` 或将 `run_reviewed` 迁出，避免引用断开。
   - `test_coverage_evidence.py:8` 从 `test_workbench_coverage` 导入 `source_fixture`；若删除 `test_workbench_coverage.py`，需将 `source_fixture` 迁出。
5. **`MicroCleaningVision/test/test_coverage_session.py`**：
   - 若删除 `coverage_panel.py`，需同步调整第 128–139 行（2 项调用 `coverage_panel.main` 的测试）及第 15、143 行的导入。
6. **文档与状态文件同步**：更新 `MicroCleaningVision/README.md`、`MicroCleaningVision/project_state.yaml`、`MicroCleaningVision/demo/cli.py:148` 及 `说明文档/` 中失效的 `--workbench` / Tk 工作台启动命令。

### 8.4 受影响测试与新基线失败集合预判

- **当前基线**（依据 `DELIVERY-limits-dual-switch.testlog.txt`）：`954 passed, 2 failed, 2 skipped`。
- **关键变化预判**：
  1. 清理 `test_jog_panel.py` 中已过时的 `JogPageTkTests`（2 项）后，当前基线仅有的 **2 项固有失败将清零**。
  2. 移除 `test_coverage_panel.py` 与 `test_station_workbench.py` 后，无 Tcl/Tk 显示环境导致的 **2 项固有跳过将清零**。
  3. 仅保留 Web Kiosk + 底层视觉/规划/安全/串口/报告/数据学习与无头 `jog_panel` 测试时，预计**新基线失败数 = 0、跳过数 = 0**；前提是在执行删除单时必须同步迁移或拆分上节 8.3 列出的跨文件测试夹具引用（`run_reviewed`、`source_fixture`、`test_live_station.py::OneWindowTests`、`test_coverage_session.py` 中的 `coverage_panel` CLI 用例），否则这几处会因 `ImportError` 新增失败。
