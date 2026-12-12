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
