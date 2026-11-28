# 数据集模板

此目录提供数据集目录结构模板和 manifest_v2.csv 填写示例。

## 目录结构

```
dataset/
├── raw/              # 原始灰度图像
├── annotations/      # 标注数据（实例 JSON + 掩码 PNG）
│   ├── <stem>/
│   │   ├── instances.json
│   │   └── masks/
│   │       ├── 0001_cured_structure.png
│   │       └── 0020_uncured_target.png
├── golden/           # 金标准参考图（待老师提供）
├── design/           # 设计图纸/版图（待老师提供）
├── splits/           # 切分文件（可选，manifest_v2.csv 中已有 split 列）
└── manifest_v2.csv   # 数据清单
```

## manifest_v2.csv

- 表头及字段含义见 `docs/dataset_spec_v2.md`
- 示例行以 `EXAMPLE` 前缀标注，**不是真实数据**
- `scale_um_per_px` 不许硬编码为固定值

## 注意事项

- 同一零件的图不许跨 train/val/test
- 同一批次的图不许跨 train/val/test
- 未被标注实例覆盖的像素一律为 ignore_uncertain（255），不自动填基底
