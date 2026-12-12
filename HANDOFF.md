# 集成交接

先读 context/ 四件套和当前施工单。以下按分支保留首次独立交接快照，修复与集成以 DELIVERY 和 context/STATUS.md 为准。

## stitch-alignment

# 续接 · feat/stitch-alignment

2026-12-12。基线 b748f3d（PR #48）。已提交并推送 WIP 检查点，地基修复在首个提交，功能与后续修正独立。提交顺序 e9ecc5f → 0ba183f → 1d7e6e9 → f6f4961。算法与专项验证已完成，存档后终验通过，Python 1000 + 396（主测试 + 子测试），Web 49/49。先读本文件、根目录及项目 AGENTS.md，再读 [审核](audit-report.md)、[STITCH-ALIGNMENT.md](STITCH-ALIGNMENT.md) 和 [最新汇总](DELIVERY.md)。以汇总中的终验结果为准。

修空洞报告与失败卡在扫描态。demo.stitch_alignment 从清单和灰度图块离线重建，邻边相关、局部复核、全局平移、暗角和亮度校正、羽化。失败整图回退名义坐标并报告。

## 离线复现

在此分支根目录执行。Python 3.12，视觉用 NumPy、OpenCV 和 Pillow，回归用 pytest、pyserial，复检专项仅需标准库。

```sh
cd MicroCleaningVision
python -B -m pytest -q -s test/test_scan_coverage.py test/test_stitch_alignment.py
PYTHONPATH=. OPENBLAS_NUM_THREADS=1 python test/stitch_stress.py
PYTHONPATH=. python test/stitch_fullsize.py
```

26 项通过，跨种子 40/40。整数和亚像素各 12/12 边，最大边误差分别 0、0.6647 px，接缝 MAE 20.59→6.51、20.46→6.77。全尺寸首接缝 16.59→2.88。 证据仅合成像素、Mock 或协议替身。已另跑 python -m pytest -q webui/qa/test_dataset_status_delta12.py，4 项及 7 子测试通过。

## 续接步骤与卡点

检查 git status 和 HEAD，再执行上方命令。完整回归请在隔离临时克隆运行 python -m pytest -q test 和 node --test --test-concurrency=1 webui/qa/test-*.mjs。用仓外临时目录和支持本地归档的 Playwright Headless Shell，详见审核 T1–T3。以当前分支为单位留证，demo/web_bridge.py 为共享文件，禁止强行合并。

缺真图与相机方向实证。用留出的 scan_manifest.json 及 tiles/ 跑 python -m demo.stitch_alignment 清单 新目录，按纹理统计 success_rate、alignment_succeeded 和 fallback_reason。未核验逆映射前禁止用重建图定位。

不得连接真实设备、覆盖实机标定、修改 motion_gate、急停或 ARM。不要合并或推 main。

## 关键文件

- `MicroCleaningVision/demo/stitch_alignment.py`
- `MicroCleaningVision/demo/web_bridge.py`
- `MicroCleaningVision/demo/xy_scan.py`
- `MicroCleaningVision/test/stitch_fullsize.py`
- `MicroCleaningVision/test/stitch_stress.py`
- `MicroCleaningVision/test/stitch_synthetic.py`
- `MicroCleaningVision/test/test_scan_coverage.py`
- `MicroCleaningVision/test/test_stitch_alignment.py`
- `STITCH-ALIGNMENT.md`

## autofocus-scoring

# 续接 · feat/autofocus-scoring

2026-12-12。基线 b748f3d（PR #48）。已提交并推送 WIP 检查点，地基修复在首个提交，功能与后续修正独立。提交顺序 5e13829 → 348e105 → 4c224b1 → 0ff7f7d。算法与专项验证已完成，存档后终验通过，Python 1021 + 396（主测试 + 子测试），Web 49/49。先读本文件、根目录及项目 AGENTS.md，再读 [审核](audit-report.md)、[AUTOFOCUS-SCORING.md](AUTOFOCUS-SCORING.md) 和 [最新汇总](DELIVERY.md)。以汇总中的终验结果为准。

修裸搜索绝对边界和记录失败假成功。比较 Tenengrad、拉普拉斯方差，新增可选带宽自适应粗细搜索、末帧核验及 save_focus。窗口越界拒绝，位置限 [0,20000]。

## 离线复现

在此分支根目录执行。Python 3.12，视觉用 NumPy、OpenCV 和 Pillow，回归用 pytest、pyserial，复检专项仅需标准库。

```sh
cd MicroCleaningVision
python -B -m pytest -q -s test/test_autofocus_scoring.py test/test_focus_guardrails.py test/test_autofocus_frozen.py test/test_workflow_focus.py --tb=short
```

70 项通过，无噪两法均 8/8 递减。72 个主例最大误差 0.75 µm，48–53 次虚拟移动。压力 500/520 给出焦点，20 例低突出度拒绝。全量 Python 1021 项、396 子测试通过。 证据仅合成像素、Mock 或协议替身。已另跑 python -m pytest -q webui/qa/test_dataset_status_delta12.py，4 项及 7 子测试通过。

## 续接步骤与卡点

检查 git status 和 HEAD，再执行上方命令。完整回归请在隔离临时克隆运行 python -m pytest -q test 和 node --test --test-concurrency=1 webui/qa/test-*.mjs。用仓外临时目录和支持本地归档的 Playwright Headless Shell，详见审核 T1–T3。以当前分支为单位留证，demo/web_bridge.py 为共享文件，禁止强行合并。

未有真实焦栈。先在回放中显式使用 search_mode=adaptive，按说明整定窗口、步长和突出度。桥仍默认冻结档，25 µm 粗步在双峰例漏峰。卡片只在特定扫描链路出现，实机页和硬件未验。

不得连接真实设备、覆盖实机标定、修改 motion_gate、急停或 ARM。不要合并或推 main。

## 关键文件

- `AUTOFOCUS-SCORING.md`
- `MicroCleaningVision/demo/autofocus.py`
- `MicroCleaningVision/demo/autofocus_adaptive.json`
- `MicroCleaningVision/demo/autofocus_defaults.json`
- `MicroCleaningVision/demo/web_bridge.py`
- `MicroCleaningVision/test/test_autofocus_scoring.py`
- `MicroCleaningVision/test/test_focus_guardrails.py`

## recheck-ledger

# 续接 · feat/recheck-ledger

2026-12-12。基线 b748f3d（PR #48）。已提交并推送 WIP 检查点，地基修复在首个提交，功能与后续修正独立。提交顺序 83d0740 → ef6e553 → 2d85c58 → 711aae5 → 005ae73。算法与专项验证已完成，存档后终验通过，Python 990 + 403（主测试 + 子测试），Web 49/49。先读本文件、根目录及项目 AGENTS.md，再读 [审核](audit-report.md)、[RECHECK-LEDGER.md](RECHECK-LEDGER.md) 和 [最新汇总](DELIVERY.md)。以汇总中的终验结果为准。

修 Mock 重启恢复与非法面积误判。固定逐团框、可配置分割、90% 和金标准结构对照、按 ID 建议补喷再复检。离线 PGM CLI 与 SQLite 逐轮存图、摘要和复算。

## 离线复现

在此分支根目录执行。Python 3.12，视觉用 NumPy、OpenCV 和 Pillow，回归用 pytest、pyserial，复检专项仅需标准库。

```sh
cd MicroCleaningVision
python -B -m unittest discover -s test/vision -p test_recheck_ledger.py -v
```

12 项通过，120/120 团判定正确，最大绝对误差 1.42e-14 个百分点。S01 89.2%→98.9%，S02 90%，重开复算一致。 证据仅合成像素、Mock 或协议替身。已另跑 python -m pytest -q webui/qa/test_dataset_status_delta12.py，4 项及 7 子测试通过。

## 续接步骤与卡点

检查 git status 和 HEAD，再执行上方命令。完整回归请在隔离临时克隆运行 python -m pytest -q test 和 node --test --test-concurrency=1 webui/qa/test-*.mjs。用仓外临时目录和支持本地归档的 Playwright Headless Shell，详见审核 T1–T3。以当前分支为单位留证，demo/web_bridge.py 为共享文件，禁止强行合并。

未有真实金标准与喷洗配对图。先按同一视野配准，验证暗残余、亮保护结构假设与阈值，再做留出检验。空后景、金标准冲突或不可比转人工。补喷仅为建议，Web 脚本未改成实测。

不得连接真实设备、覆盖实机标定、修改 motion_gate、急停或 ARM。不要合并或推 main。

## 关键文件

- `MicroCleaningVision/demo/web_bridge.py`
- `MicroCleaningVision/microcleaning/vision/recheck.py`
- `MicroCleaningVision/microcleaning/vision/recheck_ledger.py`
- `MicroCleaningVision/microcleaning/vision/verification.py`
- `MicroCleaningVision/test/test_recheck_recovery.py`
- `MicroCleaningVision/test/vision/test_recheck_ledger.py`
- `RECHECK-LEDGER.md`

## xy-auto-calibration

# 续接 · feat/xy-auto-calibration

2026-12-12。基线 b748f3d（PR #48）。已提交并推送 WIP 检查点，地基修复在首个提交，功能与后续修正独立。提交顺序 fa54019 → b846729 → 3fbf4b7 → 9c9d798 → dc84616。算法与专项验证已完成，存档后终验通过，Python 989 + 402（主测试 + 子测试），Web 49/49。先读本文件、根目录及项目 AGENTS.md，再读 [审核](audit-report.md)、[XY-CALIBRATION.md](XY-CALIBRATION.md) 和 [最新汇总](DELIVERY.md)。以汇总中的终验结果为准。

修配置合并、确认文案、半步舍入与冲突时照片 XY 未知。离线自动识别同一长刻线，重复序列解两轴格距与位移，JSON 原子保存、校验、复算并提供 compare_on_bench。

## 离线复现

在此分支根目录执行。Python 3.12，视觉用 NumPy、OpenCV 和 Pillow，回归用 pytest、pyserial，复检专项仅需标准库。

```sh
cd MicroCleaningVision
python -B -m unittest discover -s test/vision -p test_xy_calibration.py -v
```

9 项通过，4 组合成轴最大相对误差 µm/px 0.00321%、步/mm 0.04454%。全量 Python 989 项、402 子测试通过。 证据仅合成像素、Mock 或协议替身。已另跑 python -m pytest -q webui/qa/test_dataset_status_delta12.py，4 项及 7 子测试通过。

## 续接步骤与卡点

检查 git status 和 HEAD，再执行上方命令。完整回归请在隔离临时克隆运行 python -m pytest -q test 和 node --test --test-concurrency=1 webui/qa/test-*.mjs。用仓外临时目录和支持本地归档的 Playwright Headless Shell，详见审核 T1–T3。以当前分支为单位留证，demo/web_bridge.py 为共享文件，禁止强行合并。

未有实测轴行程。普通周期刻度有整格歧义，须同一唯一长刻线全程可见。用独立留出尺距及实走距离复核两个轴，解决桥端单标量与双轴差异。候选绝不自动用于定位。

不得连接真实设备、覆盖实机标定、修改 motion_gate、急停或 ARM。不要合并或推 main。

## 关键文件

- `MicroCleaningVision/demo/jog_panel.py`
- `MicroCleaningVision/demo/web_bridge.py`
- `MicroCleaningVision/demo/xy_scale.py`
- `MicroCleaningVision/microcleaning/vision/xy_calibration.py`
- `MicroCleaningVision/scripts/xy_auto_calibration.py`
- `MicroCleaningVision/test/test_xy_scale_config.py`
- `MicroCleaningVision/test/vision/test_xy_calibration.py`
- `MicroCleaningVision/tools/kiosk/config.py`
- `XY-CALIBRATION.md`
