# 逐团显影复检与账本

分支 `feat/recheck-ledger`，基线 `b748f3d`，2026-12-12。证据限离线合成图。旧 Web 工作页仍然展示 Mock 脚本，新测量走 Python 接口或离线命令。没有接入相机、控制器或补喷执行器，输出的补喷名单只供人工核对。

## 一键复现

在仓库根目录执行下列命令。新算法、账本及其合成专项只用 Python 标准库，测试在临时目录建库并读取。

```sh
cd MicroCleaningVision && python -B -m unittest discover -s test/vision -p test_recheck_ledger.py -v
```

12 项通过。图像为 120 × 40 灰度，两个独立固定区域分别有 1000 像素材料、亮色保护结构及 110–149 的背景梯度，逐像素叠加 ±7 的均匀整数噪声。后图把残留分为左右碎片，按区域内全部像素计数。独立金标准合成图只含基底和保护结构。与生成器指定的剩余像素数比较，误差单位为百分点。

| 验收 | 结果 |
| --- | --- |
| 主样本 | 10 个后图随机种子 × 12 个残余量，共 120 团，去除率 0.1% 至 99.9% |
| 去除率 | 平均绝对误差 2.84 × 10⁻¹⁵，最大 1.42 × 10⁻¹⁴ 个百分点，面积计数全对 |
| 达标判定 | 120/120，包括 89.9%、90.0%、90.1% |
| 多轮回读 | 首轮 S01 89.2%、S02 90.0%，仅 S01 建议补喷。新后图 S01 累计 98.9%，S02 90.0%，无待补喷。关闭再打开后逐图复算一致 |
| 独立反例 | 亮结构缺失、局部错位、边界截断、无金标准、空前景和不可比均转人工。记录损坏、图像丢失、重复采集编号或越名单补喷均拒绝 |

**主样本的材料和背景灰度区间分离。** 这组精度只证明了固定分割模型下的计数和决策。两种边界情形另测，不计入上述 120 团。去除率真值为 0% 时输出 0 和补喷建议。真值为 100% 时后景分割全空，沿用项目的空前景无效规则，保留 after_px=0 和 empty_post，去除率留空并转人工。错误分割、失焦或目标移出也能产生空前景，不能据此放行。

## 用自己的图离线复算

进入 `MicroCleaningVision/`。将以下 JSON 保存为 `sample/job.json`，同目录提供已经对齐、同尺寸的二进制 PGM 灰度图（P5，最大值 255）。示例坐标对应上述合成图，实际区域要按原图修订。

```json
{
  "run_id": "run-1",
  "capture_id": "after-001",
  "evidence": "unverified",
  "before": "before.pgm",
  "after": "after.pgm",
  "gold": "gold.pgm",
  "targets": {"S01": [0, 0, 60, 40], "S02": [60, 0, 60, 40]},
  "comparable": false,
  "resprayed_ids": [],
  "policy": {"residual_max": 65, "structure_min": 180}
}
```

```sh
python -m microcleaning.vision.recheck_ledger record sample/job.json sample/ledger.sqlite3
python -m microcleaning.vision.recheck_ledger read sample/ledger.sqlite3 run-1
```

- 图像路径相对 JSON 文件。命令返回 UTF-8 JSON。无法解码或尺寸不符会停止，明确填写 `after: null` 或 `gold: null` 可以记录缺失事实，结果为 `review`。首次无金标准时，补齐后必须新建 run，避免改写历史证据。
- `targets` 来自已审核的团编号和矩形范围，取左上角为原点的 `[x, y, 宽, 高]`，单位像素，向右向下递增。每框只含一团并留出周边空白，保护结构需可见，框不可重叠。分割前不做自动配准，合并团、多个邻团同框或彼此遮挡应人工处理。
- 只有经外部确认同视场、对齐、焦点和成像条件可比后才传 `comparable=true`。示例默认关闭。金标准应来自独立合格件。接口不核验来源真伪。
- 首轮运行后按 `respray_ids` 核对待补喷编号。再次测量需要新后图、新 `capture_id`，并用 `resprayed_ids` 记录本轮前实际补喷的编号，只允许上一轮建议名单内的子集。仅重拍传空列表。所有团重新量测，持续对照最初前图，绝不把上轮残余当成新的 100%。无固定轮数上限。
- 编程入口为 `microcleaning.vision.recheck.recheck`、`microcleaning.vision.recheck_ledger.record_round` 和 `read_ledger`。适配已经解码的二维 uint8 数组时可直接传入，无需转磁盘格式。也支持等长 bytes 行或 Python 整数行。彩色图须在上游明确转换口径，禁止用有损缩放填补尺寸差异。

```python
from microcleaning.vision.recheck import RecheckPolicy, recheck
from microcleaning.vision.recheck_ledger import record_round, read_ledger

# pre、post、gold 是调用方已解码的二维灰度数组，aligned 是外部可比性结论
boxes = {"S01": (0, 0, 60, 40), "S02": (60, 0, 60, 40)}
policy = RecheckPolicy(residual_max=65)
results = recheck(pre, post, gold, boxes, policy=policy, comparable=aligned)
event = record_round("ledger.sqlite3", run_id="run-1", capture_id="after-001",
                     before=pre, after=post, gold=gold, targets=boxes,
                     policy=policy, comparable=aligned)
assert read_ledger("ledger.sqlite3", "run-1")[-1]["results"] == results
```

## 双判据、质量门与实机待验

1. 对同一编号内前后灰度不高于 `residual_max` 的像素计数。去除率为 `(初始面积 − 后面积) / 初始面积`，允许负值。90% 达标线按整数交叉相乘比较，显示舍入不参与判定。
2. 对每团内灰度不低于 `structure_min` 的亮色保护结构，与金标准做交并比（交集像素数除以并集像素数）。前图、后图分别要求至少 `min_structure_iou=0.95`。金标准需有至少 `min_structure_pixels=8` 个亮结构像素且无暗残余。保护结构缺失可能反映过显或错位，即使去除率高也列为人工复核。
3. 在原图和金标准共同的背景像素上，取前、后图相对金标准的较大灰度绝对偏差再平均，要求不超过 `max_background_mae=15`。前后暗区交集除以两者较小面积需达到 `min_residual_overlap=0.95`。空前景、暗区触边、不可信对照均不自动放行。质量门通过时，双达标给 `pass`，只有去除率不足给 `respray_then_recheck`，其余给 `review`。补喷无动作权限。
4. 实机前先核定未显影材料和已固化结构的真实对比方向、反光/液滴干扰和金标准件来源。用配对标注图分开调参和留出验收，分别量化分割面积偏差、错位容限、过显漏判和错误建议补喷率。亮暗假设不成立时应更换分割与保护结构量测模型，不得沿用合成阈值。当前没有验证沟槽通畅、设计尺寸容差、实机去除率或工艺安全性。

## SQLite 数据契约

- `images(sha256, pgm)` 按规范化 P5 图像字节的 SHA-256 去重，包含宽高和原始灰度像素。与原始文件的注释、元数据无关。
- `rounds(run_id, seq, capture_id, payload, sha256)` 以 run 和从 1 开始的轮序号为主键，同一 run 内 capture_id 唯一。写入使用单个 SQLite 事务。冻结初图、金标准、所有区域、配置和证据类型。只允许 `synthetic` 或 `unverified`，始终保留 `physical_effect_verified=false`。
- `payload` 是 UTF-8 规范 JSON（字段排序且无额外空格），包含 `schema=recheck-v1`、UTC 时间、证据摘要、参数、上一轮摘要、已补喷编号和下一轮建议编号。`results` 每团一条，保存区域、前后像素数、去除率小数、两项判据、前后结构交并比、背景误差、残余重合度、建议和原因码。
- 读回时核验连续序号、前一轮链接、记录摘要及所有关联图像，再逐图复算。新增轮次前也核验已有记录及图像。哈希只用于发现损坏，不能证明硬件身份、操作真实发生或抵抗整个库被重写。需独立保留归档末轮摘要，才能外部核对尾部截断。整图落库和复算成本随数据量增长，真图上需测空间与时间。

## 迭代记录

| 阶段 | 结果与调整 |
| --- | --- |
| 地基 R1–R3 | 基线增加恢复与非法面积测试，pytest 报 10 个失败项（含子测）。复检重开丢帧、步骤丢失、空全景变对象，回放对无效面积给满分。提交 `83d0740` 修复这些路径，共享有符号面积换算。旧回放默认 0.80 保持独立。 |
| 定向回归 | 沙盒内 109 通过、15 失败，涉及回环监听和 Chromium 截图。解除测试进程的沙盒限制后 118 通过、6 个截图失败。改用 Playwright 的 Chromium Headless Shell，原断言不变，124 通过、31 子测试通过。 |
| 功能首版 `ef6e553` | 8 项合成测试通过，主样本正确 120/120，最大误差 1.42 × 10⁻¹⁴ 个百分点。 |
| 反例与复测 `2d85c58` | 两个后景像素仅一个重合，原先误给 99.5% 达标。删除历史后图仍能续写第二轮。新增重合度门和写前证据检查，9 项通过。 |
| 文件输入与复测 `711aae5` | 首版拒收 NumPy uint8。加入二维缓冲区及 P5 命令行，实跑 NumPy 两团分别建议补喷和达标。12 项通过，包括截断图拒收和独立进程重读。主样本指标保持。 |
| 低对比度压力测试 | 前景 65±7、后景 68±7，默认分割上限 65 时两团均转人工。仅在此合成样例设置 80，恢复 89.2% 与 90.0% 的正确结果，未改变默认值。 |

定向回归命令在 `MicroCleaningVision/` 下运行，需要仓库原有测试依赖。Linux 上设置 `MCV_IMAGE_BROWSER` 指向可用于 file:// 本地截图的 Chromium Headless Shell。

```sh
python -m pytest -q test/test_recheck_recovery.py test/test_web_bridge.py test/vision/test_vision.py test/vision/test_target_verification.py webui/docs/test_bridge_delta8.py
```
