# 交付报告：项目数据库建库（设计 v1 SQLite + manifest 双向导入导出）

日期：2026-11-28。工作树：`D:\大创\wt-cured-uncured`。分支：`exp/cured-uncured-framework`。

## 1. 提交信息

- **基线提交**：`38bd3dadd7eb58bb49a6955039fb3070727ae5df`（`feat(cured_uncured): add v2 framework for cured structure anchoring and uncured target localization`）
- **完成提交**：本分支 `exp/cured-uncured-framework` 上的单个提交（单提交内容在哈希生成前冻结，无法在文件内自引用自身 SHA-1；最终提交哈希见 `git log -1` 与最后一条汇报消息）
- **文件范围**：全部新增文件均位于 `MicroCleaningVision/experiments/cured_uncured/db/`，原有框架文件（`audit.py`、`metrics_v2.py`、`template_diff.py`、`tests/test_framework.py` 等）及 `probe_annotation/`、`finetune_pipeline/` 改动为 **0**

## 2. 改动量与新增文件清单

全部分支新增文件共 **9** 个，删除 **0** 行（`0` 个旧文件被修改）：

- **生产代码（5 个文件）**：
  - `MicroCleaningVision/experiments/cured_uncured/db/__init__.py`（包导出）
  - `MicroCleaningVision/experiments/cured_uncured/db/schema.py`（`DEFAULT_DB_PATH`、`DEFAULT_CALIBRATION`、14 张表 DDL、枚举 `CHECK`、标定单现行索引与不可篡改触发器、`rechecks` 只追加触发器、`init_db`/`add_calibration`/`get_current_calibration`）
  - `MicroCleaningVision/experiments/cured_uncured/db/manifest_io.py`（`manifest_v2.csv` 22 字段校验、幂等导入 `calibrations`/`designs`/`parts`/`sample_groups`/`images`、逐行报错 `ManifestImportError`、双向导出 `export_manifest`）
  - `MicroCleaningVision/experiments/cured_uncured/db/queries.py`（`check_sample_group_completeness` 与 `list_parts_and_group_counts_by_batch`）
  - `MicroCleaningVision/experiments/cured_uncured/db/cli.py`（标准库 `argparse` 命令行入口）
- **测试与测试日志（3 个文件）**：
  - `MicroCleaningVision/experiments/cured_uncured/db/tests/__init__.py`
  - `MicroCleaningVision/experiments/cured_uncured/db/tests/test_db.py`（9 项单元测试）
  - `MicroCleaningVision/experiments/cured_uncured/db/DELIVERY-db.testlog.txt`（基线 32 项 + 新增 9 项 + 联合 41 项完整测试输出）
- **交付文档（1 个文件）**：
  - `MicroCleaningVision/experiments/cured_uncured/db/DELIVERY-db.md`（本报告）

精确增删行数（以 `git diff --stat 38bd3da` 与 `git show --stat` 为准）：生产代码 5 个文件、测试及日志 3 个文件、文档 1 个文件，合计 **9 个新增文件，0 个删除**。

## 3. 测试结果

- **测试数字**：基线 **32** → 完成 **41**，新增失败 **0**（0 errors, 0 skipped）
- **测试环境**：`D:\大创\3d\MicroCleaningVision\experiments\probe_annotation\.venv\Scripts\python.exe`（Python 3.12.4，标准库 `unittest`；未安装 `pytest`，零新增第三方依赖）
- **完整输出日志**：[`DELIVERY-db.testlog.txt`](DELIVERY-db.testlog.txt)（含基线 `tests/` 32 项、新增 `db/tests/` 9 项、联合发现 `.` 41 项全部通过记录）

## 4. 验收标准逐项对照

| 验收项 | 状态 | 证据位置 |
|---|---|---|
| 1. 按设计文档 DDL 用标准库 `sqlite3` 建全部 14 张表（含枚举 `CHECK`、标定不改旧行、复检只追加、零新增依赖） | **做到** | `db/schema.py`（`SCHEMA_SQL` 含全部 14 张表及 `trg_calibrations_*`/`trg_rechecks_*` 触发器）；`db/tests/test_db.py::TestSchemaAndConstraints`（`DELIVERY-db.testlog.txt` L162–L165） |
| 2. `manifest_v2.csv` 幂等导入 `calibrations`/`parts`/`sample_groups`/`images`，校验不过逐行报行号+原因，不静默丢弃 | **做到** | `db/manifest_io.py::import_manifest`、`ManifestRowError`、`ManifestImportError`；`db/tests/test_db.py::TestManifestImportExport`（`DELIVERY-db.testlog.txt` L156–L158） |
| 3. 反向导出 `manifest_v2.csv`；模板文件与合成样例往返一致（导入→导出逐字段相等） | **做到** | `db/manifest_io.py::export_manifest`；`db/tests/test_db.py::test_template_manifest_roundtrip_and_idempotency`、`test_idempotent_import_and_roundtrip_synthetic`（`DELIVERY-db.testlog.txt` L157–L158） |
| 4. 两个典型查询做成可调用函数并有测试：（a）样本组完整性检查；（b）按批次列零件及其样本组数量 | **做到** | `db/queries.py::check_sample_group_completeness`、`list_parts_and_group_counts_by_batch`；`db/tests/test_db.py::TestQueries::test_sample_group_completeness_and_batch_counts`（`DELIVERY-db.testlog.txt` L161） |
| 5. `spray_runs`/`spray_records`/`rechecks`/`motion_ledger` 只建空表不灌数据；不改框架已有文件 | **做到** | `db/tests/test_db.py::test_all_14_tables_exist_and_process_tables_empty`；`git diff --stat 38bd3da` 为空（0 个已有文件修改） |
| 6. 数据库路径做成参数（默认 `D:\ArkData\mcv-datasets\cured_uncured_v1\mcv.db`）；测试全用临时文件，不在真实目录建库 | **做到** | `db/schema.py::DEFAULT_DB_PATH`；`test_default_db_path_constant`；所有测试均使用 `tempfile.TemporaryDirectory()`，实测 `Test-Path 'D:\ArkData\mcv-datasets\cured_uncured_v1\mcv.db'` 为 `False` |
| 7. 原有 32 项 `unittest` 全过不回归；使用 `unittest`（不 `pip install`） | **做到** | `DELIVERY-db.testlog.txt` L1–L60（32 项全过）、L172–L335（41 项全过） |

## 5. 设计文档 §7 未定问题的参数化处理清单

严格不替负责人拍板，所有涉及未定项的取值均做成可配置参数并使用设计文档暂定值，或保持可空/空表结构：

1. **§7.1 库文件位置与写者**：`db_path` 在 `init_db`、`connect_db`、`import_manifest`、`export_manifest`、`queries.py` 与 `cli.py --db` 中全部参数化，默认取提示词指定暂定路径 `DEFAULT_DB_PATH = Path(r"D:\ArkData\mcv-datasets\cured_uncured_v1\mcv.db")`；`wal` 参数化（默认 `True`）。
2. **§7.2 `position_type` 值域**：`instances.position_type` 按 DDL 保留为无 `CHECK` 约束的可空 `TEXT`，未硬编码候选枚举。
3. **§7.3 `spray_priority` 口径**：`instances.spray_priority` 保留为可空 `INTEGER`，未写死打分范围或自动公式。
4. **§7.4 流量档位定义**：`spray_records.flow_gear` 仅按 DDL 建空表，无硬编码档位映射。
5. **§7.5 `state` 四档英文枚举**：DDL `CHECK` 严格沿用设计文档暂定值 `('undeveloped', 'partial', 'qualified', 'overdeveloped')`；`import_manifest` 与 `export_manifest` 将 `state_map` 做成参数（默认使用 `dataset_spec_v2` 口径 `pre/partial/clean/over` ↔ DDL 暂定值双向映射，传入 `state_map=None` 可直接使用 DDL 枚举往返）。
6. **§7.6 `manifest` 的 `z_focus` 单位**：`import_manifest` 与 `export_manifest` 将 `z_focus_unit` 做成参数（默认 `'mm'`，写入 `images.z_focus_mm` 并按当前标定换算 `z_focus_steps`；亦支持 `'steps'` 写入 `z_focus_steps` 并换算 `z_focus_mm`）。
7. **§7.7–7.9 复检/对照/运动关联**：`rechecks` 与 `motion_ledger` 仅建空表，保留 `sample_group_id` 可空外键与 `golden_pass` 字段，未硬编码判据或时间窗关联规则。
8. **§7.10 未标注散图与塑料批**：导入器仅处理显式传入的 `manifest_v2.csv`，不自动扫描散图目录。
9. **§7.11 删除与作废口径**：`calibrations` 与 `rechecks` 强制只追加不删除/不改旧行，未擅自添加 `is_void` 字段。
10. **附加参数化（导入校验）**：`import_manifest` 将 `raw_subdir`（默认 `'raw'`）、`verify_image_files`（默认 `True`，严格校验磁盘文件尺寸；对仅有元数据行的模板文件往返测试可传 `False`）、`compute_sha256`（默认 `False`）均做成显式参数；`init_db` 将 `init_default_calibration` 与 `default_calibration` 做成参数。

## 6. 停点与未决

无（无阻断停点；需说明一点非阻断差异：设计文档 §5 列出的 5 条典型查询偏喷洗/复检过程数据，而本单任务提示词第 4 条具体指定了「样本组完整性检查」与「按批次列零件及其样本组数量」两条查询，故按提示词第 4 条在 `queries.py` 实现并完成测试，后续需 §5.1–§5.5 时可直接同模块追加）。
