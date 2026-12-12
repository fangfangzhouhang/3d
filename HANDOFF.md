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
