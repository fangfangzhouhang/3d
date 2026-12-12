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
