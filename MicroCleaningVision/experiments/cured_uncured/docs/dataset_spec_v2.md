# 数据集规范 v2：样本组结构与管理

日期：2026-11-28。适用于 `cured_uncured` 实验线。

## 1. 样本组结构

数据按**样本组**组织，不按散图。同一零件（`part_id`）的一组图包含：

- **显影前图**（`role=pre`）：未显影的原始图像
- **标准显影干净参考图**（`role=golden`）：经确认显影干净、结构完好的合格件图像
- **定点喷洗后复检图**（`role=post`）：喷洗处理后拍摄的复检图像
- **上下文图**（`role=context`）：同一零件的低倍或不同角度图像

同组图应尽量同区域可配准（`paired_id` 字段关联对应图）。

## 2. Manifest v2 字段说明

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `filename` | string | 是 | 图片文件名（basename，不含路径） |
| `part_id` | string | 是 | 零件编号；同一物理零件的所有图共享此 ID |
| `design_id` | string | 是 | 设计编号；同一设计批次的零件共享此 ID |
| `batch_id` | string | 是 | 批次编号；同一打印批次/拍摄批次的零件共享此 ID |
| `state` | enum | 是 | 显影状态：`pre`（未显影）/ `partial`（部分显影）/ `clean`（合格）/ `over`（过显） |
| `role` | enum | 是 | 图像角色：`pre` / `golden` / `post` / `context` |
| `width` | int | 是 | 图像宽度（像素） |
| `height` | int | 是 | 图像高度（像素） |
| `stage_x_mm` | float | 否 | 平台 X 坐标（mm） |
| `stage_y_mm` | float | 否 | 平台 Y 坐标（mm） |
| `z_focus` | float | 否 | 对焦 Z 位置 |
| `focus_score` | float | 否 | 清晰度评分（0–1）；低于阈值的区域应标 ignore_uncertain |
| `exposure_ms` | float | 否 | 曝光时间（ms） |
| `gain` | float | 否 | 增益 |
| `scale_um_per_px` | float | 是 | 像素尺度（µm/px）；**不许硬编码** |
| `split` | enum | 是 | 数据集切分：`train` / `val` / `test` |
| `split_role` | string | 否 | 切分备注 |
| `annotation_status` | enum | 是 | 标注状态：`none` / `draft` / `reviewed` / `final` |
| `human_verified` | bool | 是 | 是否经人工核验 |
| `test_ground_truth_allowed` | bool | 是 | 是否允许作为测试真值 |
| `paired_id` | string | 否 | 配对图片的 filename（用于前后对比） |
| `notes` | string | 否 | 备注 |

## 3. 状态四档定义

| 状态 | 含义 |
|---|---|
| `pre` | 未显影：光固化打印完成，未经任何显影处理 |
| `partial` | 部分显影：已做部分显影处理，仍有未固化材料残留 |
| `clean` | 合格：显影完成，结构完好，无可见未固化材料 |
| `over` | 过显：显影过度，结构可能受损 |

## 4. 切分与防泄漏规则

- **同一零件的图不许跨 train/val/test**：同 `part_id` 的所有图必须在同一切分。
- **同一批次的图不许跨 train/val/test**：同 `batch_id` 的所有图必须在同一切分。
- **同一设计的图可以跨切分**：不同 `design_id` 允许出现在不同切分。
- 审计工具会按 `part_id` 和 `batch_id` 检查泄漏。

## 5. 金标准组和设计图纸的登记方式

### 5.1 金标准组

- 存放在 `golden/` 目录下
- 金标准件是经确认显影干净、结构完好的**一组**同设计合格件（不是一件）
- 在 manifest 中 `role=golden`，`state=clean`
- **当前状态**：金标准组尚在向老师索取，框架已预留位置

### 5.2 设计图纸

- 存放在 `design/` 目录下
- 设计图纸/版图是几何层面的标准
- 文件命名：`<design_id>_layout.{png,svg,dxf}`
- **当前状态**：设计图纸尚在向老师索取，框架已预留位置

## 6. 试点规模预期

- 20–30 个独立零件
- 跨 ≥3 个批次
- 精细标注 80–150 张
- 成对图 ≥100 组
- 审计报告按批次/状态/类别统计数量和面积
