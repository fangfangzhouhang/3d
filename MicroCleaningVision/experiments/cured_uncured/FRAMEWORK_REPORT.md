# MicroCleaningVision 算法框架 v1 交付报告（固化结构锚定 + 未固化目标圈定）

日期：2026-11-28。工作树：`D:\大创\wt-cured-uncured`。分支：`exp/cured-uncured-framework`（基线提交：`4486845906db0e17f6336e55fa66422c4cb3fc8a`）。

> 本单只搭建框架与规范，**不做正式模型训练，不下载权重，不接实机**。所有演示数据均标注 `SYNTHETIC`，**演示指标仅证明框架连通，不代表任何模型效果**。

---

## 1. 交付内容对照（第 4.1 条逐项核对）

| 序号 | 任务项 | 产物路径 | 实际状态 |
|---|---|---|---|
| 1 | 规范与配置 | `configs/classes_v2.json`、`README.md`、`docs/label_spec_v2.md`、`docs/dataset_spec_v2.md` | 已完成；唯一配置确立 `ignore_uncertain(255, prio=4) > cured_structure(0, prio=3) > uncured_target(1, prio=2) > substrate(2, prio=1)` |
| 2 | 数据集骨架与模板 | `dataset_template/{raw,annotations,golden,design,splits}/.gitkeep`、`manifest_v2.csv`、`dataset_template/README.md` | 已完成；含 `EXAMPLE` 前缀填写示例 |
| 3 | 数据审计工具 | `audit.py` + `tests/test_framework.py` | 已完成；输出 JSON + Markdown，含跨切分泄漏、字段缺失、尺寸不符、假真值标记 4 类负样本单测（均定位到具体文件与行号） |
| 4 | 旧种子集口径转换报告 | `convert_seed.py` | 已完成；只读 `probe_annotation/dataset/seed_v0/`，不改原数据、不写假真值，实测数字逐项对齐 |
| 5 | 新评测指标 | `metrics_v2.py` | 已完成；复用主线 `mask_evaluation.evaluate_masks`，新增实例级 P/R、质心误差（µm）、误喷风险面积、过喷面积及「无样本」保护 |
| 6 | 模板差分基准 | `template_diff.py` | 已完成真实现；归一化 → 相位相关平移配准（纯 NumPy FFT）→ 有效重叠区差分 → 阈值 → 连通域实例清单 |
| 7 | 离线试跑入口 | `run_offline.py` | 已完成；一键跑通合成数据生成 → 审计 → 模板差分 → 指标评测 → 喷洗过滤，输出至 `runs/demo/`（已 gitignore） |
| 8 | 交付报告 | `FRAMEWORK_REPORT.md` | 本文件 |

---

## 2. 运行命令参考

工作目录：`D:\大创\wt-cured-uncured`（单元测试需在 `MicroCleaningVision/experiments/cured_uncured` 下执行）；Python 解释器复用 `D:\大创\3d\MicroCleaningVision\experiments\probe_annotation\.venv\Scripts\python.exe`。

```powershell
# 1. 运行全部单元测试
Set-Location D:\大创\wt-cured-uncured\MicroCleaningVision\experiments\cured_uncured
& 'D:\大创\3d\MicroCleaningVision\experiments\probe_annotation\.venv\Scripts\python.exe' -X utf8 -B -m unittest discover -s tests -v

# 2. 旧种子集口径转换报告（只读 seed_v0）
Set-Location D:\大创\wt-cured-uncured
& 'D:\大创\3d\MicroCleaningVision\experiments\probe_annotation\.venv\Scripts\python.exe' -X utf8 -B MicroCleaningVision/experiments/cured_uncured/convert_seed.py MicroCleaningVision/experiments/probe_annotation/dataset/seed_v0 MicroCleaningVision/experiments/cured_uncured/runs/seed_report

# 3. 数据集审计（示例：审计演示数据集）
& 'D:\大创\3d\MicroCleaningVision\experiments\probe_annotation\.venv\Scripts\python.exe' -X utf8 -B MicroCleaningVision/experiments/cured_uncured/audit.py <dataset_dir> <output_dir>

# 4. 离线端到端合成演示
& 'D:\大创\3d\MicroCleaningVision\experiments\probe_annotation\.venv\Scripts\python.exe' -X utf8 -B MicroCleaningVision/experiments/cured_uncured/run_offline.py MicroCleaningVision/experiments/cured_uncured/runs/demo
```

---

## 3. 测试结果（完整输出）

> 说明：验收标准第 6.1 条命令为 `python -m pytest tests -q`。经实查，探针线解释器 `probe_annotation/.venv` 未安装 `pytest`；遵循「零新增第三方依赖、不许自行 `pip install`」约束，未擅自安装 `pytest`，改用 Python 标准库 `unittest` 完整运行 `tests/test_framework.py`（全部用例同时兼容 `pytest` 语法），**32 项测试全部通过（0 失败、0 错误、0 跳过）**。

```text
PS D:\大创\wt-cured-uncured\MicroCleaningVision\experiments\cured_uncured> & 'D:\大创\3d\MicroCleaningVision\experiments\probe_annotation\.venv\Scripts\python.exe' -X utf8 -B -m unittest discover -s tests -v
test_clean_passes (test_framework.TestAuditCleanDataset.test_clean_passes)
Well-formed dataset with no errors passes audit. ... ok
test_batch_id_leakage_detected (test_framework.TestAuditCrossSplitLeakage.test_batch_id_leakage_detected)
Same batch_id in both train and val → audit must flag leakage. ... ok
test_part_id_leakage_detected (test_framework.TestAuditCrossSplitLeakage.test_part_id_leakage_detected)
Same part_id in both train and test → audit must flag leakage. ... ok
test_dimension_mismatch (test_framework.TestAuditDimensionMismatch.test_dimension_mismatch)
Manifest says 640x480 but actual image is 320x240. ... ok
test_false_ground_truth (test_framework.TestAuditFalseGroundTruth.test_false_ground_truth)
Unverified data marked as allowed ground truth → must be caught. ... ok
test_missing_part_id (test_framework.TestAuditFieldMissing.test_missing_part_id)
Row with empty part_id → audit must flag field missing. ... ok
test_empty_mask (test_framework.TestConnectedComponents.test_empty_mask) ... ok
test_two_separate_blobs (test_framework.TestConnectedComponents.test_two_separate_blobs) ... ok
test_label_mapping (test_framework.TestConvertSeed.test_label_mapping) ... ok
test_seed_report_numbers (test_framework.TestConvertSeed.test_seed_report_numbers)
Run conversion on actual seed_v0 and verify pinned numbers. ... ok
test_single_pixel_dilate (test_framework.TestDilate.test_single_pixel_dilate) ... ok
test_synthetic_evaluation (test_framework.TestEvaluateV2Integration.test_synthetic_evaluation)
Run full evaluation on synthetic data. ... ok
test_centroid_matching (test_framework.TestInstanceMetrics.test_centroid_matching)
Instance matched by centroid proximity even with low IoU. ... ok
test_no_instances (test_framework.TestInstanceMetrics.test_no_instances) ... ok
test_one_missed_instance (test_framework.TestInstanceMetrics.test_one_missed_instance)
Pred misses one of two GT instances. ... ok
test_two_instances_perfect_match (test_framework.TestInstanceMetrics.test_two_instances_perfect_match)
Two separate blobs in GT and pred at same locations. ... ok
test_ignore_pixels_excluded (test_framework.TestPixelMetrics.test_ignore_pixels_excluded)
Pixels marked ignore should not affect metrics. ... ok
test_no_overlap (test_framework.TestPixelMetrics.test_no_overlap) ... ok
test_no_samples (test_framework.TestPixelMetrics.test_no_samples) ... ok
test_no_samples_with_false_positives_still_reports_no_samples (test_framework.TestPixelMetrics.test_no_samples_with_false_positives_still_reports_no_samples) ... ok
test_partial_overlap_iou (test_framework.TestPixelMetrics.test_partial_overlap_iou) ... ok
test_perfect_match (test_framework.TestPixelMetrics.test_perfect_match) ... ok
test_no_overlap_no_risk (test_framework.TestSafetyMetrics.test_no_overlap_no_risk)
Predicted uncured does not touch cured structure. ... ok
test_over_spray_on_substrate (test_framework.TestSafetyMetrics.test_over_spray_on_substrate)
Predicted uncured on clean substrate → over-spray. ... ok
test_overlap_detected (test_framework.TestSafetyMetrics.test_overlap_detected)
Predicted uncured overlaps with dilated cured → mis-spray. ... ok
test_candidate_in_protection_excluded (test_framework.TestSprayCandidates.test_candidate_in_protection_excluded)
Candidate near structure should be excluded. ... ok
test_candidate_outside_protection (test_framework.TestSprayCandidates.test_candidate_outside_protection)
Candidate far from structure should not be excluded. ... ok
test_apply_shift_roundtrip (test_framework.TestTemplateDiff.test_apply_shift_roundtrip)
Shift and unshift should recover most of the image. ... ok
test_identical_images_no_candidates (test_framework.TestTemplateDiff.test_identical_images_no_candidates)
Two identical images should produce no candidates. ... ok
test_phase_correlation_no_shift (test_framework.TestTemplateDiff.test_phase_correlation_no_shift)
Identical images should report zero shift. ... ok
test_shifted_array_with_two_blobs_detected (test_framework.TestTemplateDiff.test_shifted_array_with_two_blobs_detected)
Patterned array shifted by (2, 3) with two added blobs → registration + recovery. ... ok
test_two_blobs_detected (test_framework.TestTemplateDiff.test_two_blobs_detected)
Add two distinct blobs to a uniform clean image; both should be found. ... ok

----------------------------------------------------------------------
Ran 32 tests in 0.381s

OK
```

负样本定位说明（均已在 `audit.py` 输出 JSON/Markdown 中定位到具体文件/行号）：
- 跨切分泄漏：`cross_split_leaks[*].manifest_file` 与 `occurrences[*].{line, filename, split}`（单测断言 `part_id=LEAK_PART` 定位到行 `[2, 3]`、`['img1.png', 'img2.png']`）。
- 字段缺失：`field_missing[*].{line, filename, field}`（单测断言定位到行 `2`、`img1.png`、`part_id`）。
- 尺寸不符：`dimension_mismatches[*].{line, filename, manifest, actual}`（单测断言定位到行 `2`、`img1.png`）。
- 假真值标记：`false_ground_truth[*].{line, filename, detail}`（单测断言定位到行 `2`、`img1.png`）。

---

## 4. 旧种子集转换核对（只读 `seed_v0`）

运行 `convert_seed.py` 实测输出（未修改任何原文件，未生成冒充真值的新标签）：

```text
Conversion report written to MicroCleaningVision\experiments\cured_uncured\runs\seed_report\seed_conversion_report.json and MicroCleaningVision\experiments\cured_uncured\runs\seed_report\seed_conversion_report.md

Verification checks (ALL PASS):
  ✓ total_instances == 21
  ✓ structure == 8
  ✓ residue == 2
  ✓ ignore == 11
  ✓ img1 structure == 5
  ✓ img1 ignore == 6
  ✓ img1 total == 11
  ✓ img2 structure == 3
  ✓ img2 residue == 2
  ✓ img2 ignore == 5
  ✓ img2 total == 10
  ✓ img2 composite uncured_target == 851
```

注：`realpart_img2` 两个残留候选实例（ID 20: `556 px`、ID 21: `326 px`）实例面积之和为 `882 px`，按优先级（`ignore_uncertain` 覆盖重叠的 31 px）合成后像素面积为 **`851 px`**，与第 4.1.4 条钉死数字及 `finetune_pipeline` 基线实测逐项一致。

---

## 5. 离线合成演示实跑结果

> **重要声明：以下指标全部来自程序生成的 `SYNTHETIC` 合成演示数据，仅证明框架端到端连通，不代表任何模型效果。**

运行 `run_offline.py MicroCleaningVision/experiments/cured_uncured/runs/demo`，在 `runs/demo/` 下生成：`audit_report.json/.md`、`template_diff_report.json`、`metrics_v2.json`、`spray_candidates.json`、`demo_summary.json`、`gt_overlay.png`、`pred_overlay.png`、`template_diff_overlay.png`。

实跑输出数值（已从 `gt_overlay.png` 与 `pred_overlay.png` 复算核验一致 `RECOMPUTE_VERIFIED=True`）：
- **合成数据审计**：4 张 `SYNTHETIC` 图像（train 2 / val 2），`audit pass = true`（0 缺失、0 尺寸不符、0 跨切分泄漏、0 假真值）。
- **模板差分演示**：64×64 合成对比图检出 `2` 个候选团（各 `64 px` / `5.21300224 µm²`，`scale_um_per_px = 0.2854`）。
- **新指标汇总**（`safety_margin_px = 3`，`scale_um_per_px = 0.2854`，像素评价调用主线 `mask_evaluation.evaluate_masks`，SHA256 `f6caf8d38f58e86e590394aea355508dda851f60912ce83d0d4a5e122c2bebd2`）：
  - `cured_structure`：IoU = `0.9833`（intersection `1180` / union `1200`）、Dice = `0.9916`
  - `uncured_target`：IoU = `0.4348`（intersection `100` / union `230`）、Dice = `0.6061`
  - `substrate`：IoU = `0.9857`（intersection `7590` / union `7700`）、Dice = `0.9928`
  - 实例级（匹配条件：`IoU >= 0.25` 或质心距离 `<= 15 px`；本演示中唯一匹配项使用了 `iou>=0.25`）：GT `2` / Pred `2` / Matched `1`，Precision = `0.5`，Recall = `0.5`，中位质心误差 = `0.0 µm`
  - 误喷风险面积（与膨胀 3 px 后 GT 固化结构重叠）：`50 px`（`4.072658 µm²`）
  - 过喷面积（落在 GT 固化与未固化之外的基底区域）：`30 px`（`2.4435948 µm²`）
- **喷洗候选安全过滤**（`safety_margin_px = 5`）：总候选 `2` 团 → 可喷洗 `1` 团、保护区剔除 `1` 团（剔除面积 `50 px` / `4.072658 µm²`），剂量字段保持 `dosage: null`（TODO）。

---

## 6. 仅搭建框架（未做实）清单

按第 4.2 条要求，以下部分仅保留接口与 `TODO`，未填入假实现或假数字：
- `baselines.py`：`baseline_patchcore_anomaly`（抛出 `NotImplementedError`，等待金标准组到位）与 `baseline_dino_seg`（抛出 `NotImplementedError`，等待新口径标注数据到位）。
- `spray_candidates.py`：仅实现「膨胀固化结构并剔除保护区重叠」逻辑；喷洗剂量计算留 `dosage: null` 与 `TODO: 剂量公式未定版`。
- ONNX 导出与微型电脑上机部署：本单不做，仅在 `README.md` 第 4 节说明后续路径。

---

## 7. 未决问题与口径冲突清单

1. **新旧类别合成优先级冲突**：`configs/classes_v2.json` 按新口径设为 `ignore_uncertain(4) > cured_structure(3) > uncured_target(2) > substrate(1)`（安全优先），与旧管线 `finetune_pipeline/configs/classes.json` 的 `ignore(4) > residue(3) > structure(2) > substrate(1)` 有意相反；后续正式训练加载新数据时必须以 `classes_v2.json` 为准，不可沿用旧配置。
2. **缺失输入资源**：同设计**金标准合格件组**与**设计图纸/版图**尚在向老师索取，目前在 `dataset_template/golden/`、`dataset_template/design/` 预留目录与 manifest 字段。
3. **未标注塑料样件边界**：既有 86 张未标注图中包含 24 张塑料样件，用途未确认，严禁混入本数据集。
4. **喷洗剂量公式未定版**：`spray_candidates.py` 中 `dosage` 需后续结合工艺与流体标定实验确定。
5. **测试命令工具差异**：`probe_annotation/.venv` 未安装 `pytest`，当前通过标准库 `unittest` 执行全部测试；若 CI/验收需直接运行 `pytest`，需由负责人决定是否在 `.venv` 增装 MIT 许可的 `pytest`。

---

## 8. 依赖与许可声明

- **零新增第三方依赖**：全套代码仅依赖 `.venv` 既有库（Python `3.12.4`、`numpy 2.2.6`、`Pillow 11.2.1`、`torch 2.7.1+cu128` 及 Python 标准库），未执行任何 `pip install`。
- **许可证合规**：未引入任何 AGPL 协议库或权重（如 Ultralytics YOLO），未下载任何模型权重（包括 SAM 3 / DINOv3）。

---

## 9. 范围核查

在工作树根目录 `D:\大创\wt-cured-uncured` 执行：

```text
PS D:\大创\wt-cured-uncured> git status --porcelain
?? MicroCleaningVision/experiments/cured_uncured/

PS D:\大创\wt-cured-uncured> git diff --stat 4486845906db0e17f6336e55fa66422c4cb3fc8a
(无输出：baseline 已跟踪文件改动为 0)
```

改动全部位于 `MicroCleaningVision/experiments/cured_uncured/` 之内，目录之外已跟踪文件改动为 0，`runs/` 已被 `.gitignore` 排除。
