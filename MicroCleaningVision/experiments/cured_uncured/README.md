# MicroCleaningVision 算法框架 v1（固化结构锚定 + 未固化目标圈定）

> 本目录只搭建框架与规范，不做正式模型训练，不接实机。所有演示数据均标注 `SYNTHETIC`，不代表模型效果。

## 1. 新任务定义与口径升级（2026-11-28）

- **任务本义**：微纳 3D 打印后处理显影的显微视觉识别。光固化树脂在光照区固化为设计结构，未固化树脂应被显影液定点喷洗溶解并拍照复检。
- **新旧口径对比**：
  - 旧口径（v1，已作废）：把待洗材料当「残留」直接分割；在单类外观差异极弱且未固化像素极少时脆弱。
  - 新口径（v2，本框架）：**先锚定已固化结构（`cured_structure`）作为受保护锚点，再将偏离区圈定为可喷洗未固化目标（`uncured_target`）**，失焦/反光/过渡带/薄疑似区一律标为不可判（`ignore_uncertain`）。
- **类别编号与合成优先级**（唯一配置 [`configs/classes_v2.json`](configs/classes_v2.json)）：
  - `cured_structure` = 0（优先级 3）
  - `uncured_target` = 1（优先级 2）
  - `substrate` = 2（优先级 1）
  - `ignore_uncertain` = 255（优先级 4）
  - 重叠合成优先级：`ignore_uncertain > cured_structure > uncured_target > substrate`（安全优先：宁可判结构也不能判成可喷目标）；未覆盖像素一律记 `255`，绝不自动填基底。
- **成像假设**：黑白工业相机（MindVision MV-SUA630M，仅灰度特征）；像素尺度 `scale_um_per_px` 必须从 manifest 读取，严禁写死在代码中。

## 2. 目录结构

```text
cured_uncured/
├── configs/
│   └── classes_v2.json          # 唯一类别编号、颜色与合成优先级配置
├── docs/
│   ├── label_spec_v2.md         # 标注规范 v2（四类判定、实例字段、双人仲裁）
│   └── dataset_spec_v2.md       # 数据集规范 v2（样本组、manifest v2、防泄漏、金标准/图纸预留）
├── dataset_template/            # 空数据集骨架 + manifest_v2.csv 模板与 EXAMPLE 示例
│   ├── raw/
│   ├── annotations/
│   ├── golden/
│   ├── design/
│   ├── splits/
│   ├── manifest_v2.csv
│   └── README.md
├── tests/
│   └── test_framework.py        # 单元测试（审计埋错/指标/模板差分/喷洗过滤/种子转换）
├── audit.py                     # 数据集审计（JSON + Markdown 报告）
├── convert_seed.py              # 旧种子集 seed_v0 口径转换报告（只读，不生成假真值）
├── metrics_v2.py                # 复用主线 mask_evaluation + 实例匹配/质心误差/误喷过喷指标
├── template_diff.py             # 模板差分基准（归一化 → 相位相关配准 → 差分 → 阈值 → 连通域）
├── baselines.py                 # 三条基准路线统一接口（template_diff 实装，patchcore/dino TODO）
├── spray_candidates.py          # 喷洗候选后处理纯函数接口（安全边距膨胀剔除；剂量公式 TODO）
├── run_offline.py               # 离线合成演示一键入口（输出至 runs/demo/，已 gitignore）
├── README.md
└── FRAMEWORK_REPORT.md          # 交付验收报告
```

## 3. 运行命令

所有命令均在仓库工作树下使用探针线 Python 解释器（`probe_annotation/.venv`，零新增第三方依赖）：

### 3.1 运行单元测试

```powershell
Set-Location D:\大创\wt-cured-uncured\MicroCleaningVision\experiments
& 'D:\大创\3d\MicroCleaningVision\experiments\probe_annotation\.venv\Scripts\python.exe' -X utf8 -B -m unittest discover -s cured_uncured/tests -v
```

### 3.2 数据集审计

```powershell
& 'D:\大创\3d\MicroCleaningVision\experiments\probe_annotation\.venv\Scripts\python.exe' -X utf8 -B MicroCleaningVision/experiments/cured_uncured/audit.py <dataset_dir> <output_dir>
```

### 3.3 旧种子集口径转换报告（只读 seed_v0）

```powershell
& 'D:\大创\3d\MicroCleaningVision\experiments\probe_annotation\.venv\Scripts\python.exe' -X utf8 -B MicroCleaningVision/experiments/cured_uncured/convert_seed.py MicroCleaningVision/experiments/probe_annotation/dataset/seed_v0 MicroCleaningVision/experiments/cured_uncured/runs/seed_report
```

### 3.4 离线端到端合成演示

```powershell
& 'D:\大创\3d\MicroCleaningVision\experiments\probe_annotation\.venv\Scripts\python.exe' -X utf8 -B MicroCleaningVision/experiments/cured_uncured/run_offline.py MicroCleaningVision/experiments/cured_uncured/runs/demo
```

产物输出至 `MicroCleaningVision/experiments/cured_uncured/runs/demo/`（包含 `audit_report.json/.md`、`template_diff_report.json`、`metrics_v2.json`、`spray_candidates.json`、`demo_summary.json` 及叠加图）。

## 4. 后续部署路径说明（本单不做）

本单不进行 ONNX 导出与微型电脑上机部署。后续路径规划如下：

1. **游戏本离线验证**：待新口径标注集、金标准合格件组与设计版图到位后，在游戏本 GPU 上完成分割/异常基线模型训练与 `metrics_v2` 离线验收。
2. **模型导出与量化评估**：将选定骨干与后处理固化为静态输入规格，导出 ONNX 并在离线验证集上核对数值一致性与推理延迟。
3. **微型电脑部署评估**：在确认算子集、推理运行时、显存/功耗与延迟预算后，再行开展嵌入式端部署与实机闭环联调。
