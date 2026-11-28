# DELIVERY-tk-retirement：旧 Tk 桌面工作台退役执行报告

- **分支**：`feat/tk-retirement`（基于 `feat/tk-inventory @ ce2124f`）
- **工作树**：`D:\大创\wt-tk-inventory`
- **盘点依据**：`INVENTORY.md` 第八节及退役执行单 A/B/C 范围约束

---

## 一、实际删除文件清单（共 20 个）

### A. 生产代码（9 个）

1. `MicroCleaningVision/demo/station_window.py`
2. `MicroCleaningVision/demo/workbench_views.py`
3. `MicroCleaningVision/demo/workbench_runtime.py`
4. `MicroCleaningVision/demo/workbench_coverage.py`
5. `MicroCleaningVision/demo/coverage_panel.py`
6. `MicroCleaningVision/demo/device_connection.py`
7. `MicroCleaningVision/demo/run_archive_worker.py`
8. `MicroCleaningVision/demo/stepper_jog.py`
9. `MicroCleaningVision/scripts/keyboard_stepper.py`

> 说明：`MicroCleaningVision/demo/coverage_session.py` 为无头计算模块，已按要求保留未动；`coverage_panel.py` 及其 `--export-only` 入口已随 Tk 退役一并移除。

### B. 测试与夹具文件（11 个）

1. `MicroCleaningVision/test/test_station_workbench.py`
2. `MicroCleaningVision/test/test_workbench_coverage_tk.py`
3. `MicroCleaningVision/test/test_archive_lifecycle.py`
4. `MicroCleaningVision/test/test_data_retention.py`
5. `MicroCleaningVision/test/test_workbench_archive.py`
6. `MicroCleaningVision/test/test_device_connection.py`
7. `MicroCleaningVision/test/test_coverage_panel.py`
8. `MicroCleaningVision/test/test_workbench_coverage.py`
9. `MicroCleaningVision/test/integration/test_workbench_coverage_flow.py`
10. `MicroCleaningVision/test/test_stepper_jog.py`
11. `MicroCleaningVision/test/archive_worker_scenarios.py`

---

## 二、拆改文件逐个说明（共 10 个）

1. `MicroCleaningVision/demo/closed_loop_station.py`
   - 移除 `--workbench`、`--open-run`、`--connect-only` 参数及 `args.connect_only`、`WorkbenchRuntime`、`StationPanel` 的 Tk 分支；更新模块文档字符串与 `--real` 帮助说明。
   - 完整保留无头 `--mock` CLI、`StageOverlay`、`confirm_cycle`、`confirm_pair`、`report_motion` 及非 Tk 实物闭环参数校验逻辑。
2. `MicroCleaningVision/test/test_jog_panel.py`
   - 仅删除 `JogPageTkTests` 类（2 项原 Tk 失败用例）；原样保留 `JogModeTests`、`JogConfirmBridgeTests`、`BuildControllerTests` 共 12 项非 Tk 测试。
3. `MicroCleaningVision/test/test_live_station.py`
   - 仅删除 `OneWindowTests` 中依赖 `StationPanel` 的 `test_confirmation_and_first_labels_share_one_window`（1 项）；其余 16 项原样保留。
4. `MicroCleaningVision/test/integration/test_workbench_flow.py`
   - 不整删文件；移除对 `demo.workbench_runtime.WorkbenchRuntime` 的导入、`make_runtime` 辅助函数与 `WorkbenchFlowTests` 类，保留说明 `run_reviewed` 迁出位置的文档注释。
5. `MicroCleaningVision/test/control_system/orchestration/test_workbench_events.py`
   - 接收从 `test/integration/test_workbench_flow.py` 迁出的 `run_reviewed` 辅助函数（不依赖 `WorkbenchRuntime`），并补充对应测试所需无头编排/模拟串口导入。
6. `MicroCleaningVision/test/control_system/reporting/test_quality_report.py`
   - 将 `run_reviewed` 导入路径由 `integration.test_workbench_flow` 更新为 `control_system.orchestration.test_workbench_events`。
7. `MicroCleaningVision/test/control_system/reporting/test_coverage_evidence.py`
   - 移除对已删除 `test_workbench_coverage.source_fixture` 的依赖，在本文件内自包含重建 `source_fixture`（与 `_BoundSource` 数据类），直接构造 `CoverageInput` 与 `CoverageDataset`，不依赖 `demo.workbench_coverage`。
8. `MicroCleaningVision/test/test_coverage_session.py`
   - 删除调用 `coverage_panel.main` 的 2 项 CLI 测试（`test_cli_has_no_implicit_diameter`、`test_headless_cli_export_and_replay_preserve_exact_plan`）及 `coverage_panel` / `contextlib` / `io` / `load_coverage_preview` 导入；在 `test_new_modules_have_no_hardware_or_workbench_dependencies` 中移除 `coverage_panel` 检查项；其余测 `coverage_session` 的 6 项测试保留。
9. `MicroCleaningVision/demo/cli.py`
   - 更新 `--live` 与步进参数冲突时的错误提示，去除指向 `python -m demo.closed_loop_station --real` 的旧引导，改为指向 Web Kiosk 或 `--mode stage2-move`。
10. `MicroCleaningVision/README.md`
    - 清理现行启动段落中过时的 `--mock --workbench` 与 `demo.coverage_panel` 命令，补充旧 Tk 桌面工作台已退役、交互入口迁至 Web Kiosk、无头闭环保留 `python -m demo.closed_loop_station --mock` 的说明；`说明文档/` 与原有 `DELIVERY-*.md` 历史记录均未修改。

---

## 三、共享测试辅助迁移位置确认

- `run_reviewed`：从 `MicroCleaningVision/test/integration/test_workbench_flow.py` 迁至 `MicroCleaningVision/test/control_system/orchestration/test_workbench_events.py`（函数名 `run_reviewed`，无 `WorkbenchRuntime` 依赖）；`test_quality_report.py` 与 `test_workbench_events.py` 均从新位置使用。
- `source_fixture`：从 `MicroCleaningVision/test/test_workbench_coverage.py` 迁至 `MicroCleaningVision/test/control_system/reporting/test_coverage_evidence.py` 内定义（配合 `_BoundSource`，直接基于 `CoverageInput` 与 `CoverageDataset` 构造绑定输入，不依赖已删除的 `demo/workbench_coverage.py`）。

---

## 四、全量测试与禁区核对

- **执行目录**：`D:\大创\wt-tk-inventory\MicroCleaningVision`
- **测试命令**：
  ```powershell
  $env:PYTEST_ADDOPTS = "-rs"
  python -m pytest test/ -q --basetemp="$env:TEMP\mcv-tk-retire-pytest"
  ```
- **测试结果**：**831 passed, 0 failed, 0 skipped**（`368 subtests passed in 202.07s (0:03:22)`），退出码 `0`。
- **完整输出文件**：[DELIVERY-tk-retirement.testlog.txt](DELIVERY-tk-retirement.testlog.txt)（随本交付提交进分支，共 2 个新增交付文件）。
- **禁区核对**：`demo/web_bridge.py`、`demo/jog_panel.py`、`demo/manual_jog.py`、`demo/closed_loop_fixture.py`、`demo/image_ops.py`、`demo/motion_mode.py`、`demo/reporting.py`、`demo/mv_camera.py`、`demo/run_package.py`、`demo/camera_preview.py`、`demo/coverage_session.py`、`microcleaning/`、`webui/`、`tools/kiosk/`、`说明文档/` 及既有 `DELIVERY-*.md` 均未改动（0 字节变化）。
