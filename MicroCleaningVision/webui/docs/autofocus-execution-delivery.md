# 自动对焦执行程序交付

工作树 `D:/ShareCache/孙佳俊/wt-dataset-capture-mode`，分支 `feat/dataset-capture-mode`。施工基线为本地与 GitHub 同名分支共同的尖端 **`a21b90e9da4db8f564a0d01ffccce7ecf43b71ab`**，该提交已包含 B1 调光和对焦扫描组补充单。开工前工作树干净。验收版本保存在这棵工作树的本地改动中。桌面施工单 SHA-256 为 `9bd101228abff8a0caa3f9c97f2eee8cbfb05d0876fcfcde1184063fa65153a4`。

## 使用入口

工艺组内展开「自动对焦」，沿用原有照片角色选择。用既有手动控制建立参考位置，粗定位到能覆盖搜索窗的 Z，持续武装后回到实时画面执行。程序逐个申请运动，已有确认框继续控制每段是否执行。STOP 使用原入口。单批结束后可在进度中读到逐视野结果，在本机报告里查到完整曲线。

桥入口为 `POST /api/intents` 的 `dataset.autofocus`，沿用 `mcv-web-v1`、唯一 `request_id` 与页面令牌。用当前已开的工艺 `group_id` 和四角色之一的 `role`，再选择以下一种坐标输入。XY 为参考点账本上的**绝对整数脉冲**，便于沿用原点动接口。

```json
{
  "group_id": "<当前工艺组>",
  "role": "pre_develop",
  "targets": [
    {"id": "field-1", "x_pulses": 0, "y_pulses": 0},
    {"id": "field-2", "x_pulses": 32, "y_pulses": 0}
  ]
}
```

列表尊重给定次序。网格以 `grid: {"x_pulses":[0,32],"y_pulses":[0,32]}` 替代 `targets`，逐行交替 X 方向。提交返回 `batch_id`，`state.dataset.autofocus` 提供运行状态、总数、处理数、完成数和视野摘要。

## S1 · 配置与运动边界

默认值在 `demo/autofocus_defaults.json`。**以下参数待对焦栈与现场标定。** 桥从现有 `kiosk.local.json` 的 `autofocus` 节读取覆盖值，离线命令 `--config` 接收该节的对象文件。自动对焦通过 B1 已有 `dataset_focus_stack.z_pulses_per_mm` 读取真实轴换算，缺少有效值时拒绝实机请求。`mock_z_pulses_per_mm` 专供替身。

| 参数 | 默认值 |
| --- | --- |
| `search_half_window_um`、`coarse_step_um`、`fine_step_um` | ±100 µm、25 µm、5 µm |
| `fine_half_window_um`、`settle_seconds` | 粗峰两侧各 25 µm、每次取样前 0.15 s |
| `score_method`、`roi_px` | `laplacian_variance`，默认全图。可用 `[x, y, width, height]` 像素矩形。 |
| `approach_direction`、`takeup_um` | `up`，复位到采样段或终点的同侧，最后沿同方向逼近，预留 5 µm。 |
| `min_coarse_prominence`、`min_fine_prominence`、`peak_band_fraction` | 粗峰和精峰的相对显著性下限 0.15 / 0.03，高分区阈值为峰值的 0.97。 |
| `max_move_um`、`max_travel_um`、`max_samples_per_phase` | 单段 100 µm、单视野累计 600 µm、每个搜索阶段至多 201 点。 |
| `readback_tolerance_um`、`frame_timeout_seconds` | 回读比对容差 0.001 µm、刷新帧等候 2.0 s。回读容差用于软件数值一致性，硬件定位误差须实测。 |
| `replay_max_sample_offset_um` | 离线匹配录制平面的最大差值为 2.5 µm，且受当前精搜步长的一半约束。 |
| `max_views`、`max_xy_step_pulses`、`max_xy_travel_pulses` | 每批 32 个视野、XY 单步 320 脉冲、整批路径 3200 脉冲。 |
| `mock_peak_offset_um`、`mock_blur_scale_um` | 合成峰位为相对起点 +15 µm，模糊尺度 18 µm。 |

执行器在取到运动量化值后、提交运动前检查搜索窗、单步和预计累计行程。桥还核对既有固件硬上限、Z 软行程、运动回执和参考账本。漂移、未确认、越限和无法读到新帧会中止并留原因。XY 和 Z 都从原 `jog` 意图入口发出，现有确认及运动安全链随之执行。

## S2–S3 · 离线回放和单视野搜索

`demo/autofocus.py` 定义帧源协议、回放和搜索。`ReplayFrameSource` 读取 B1 对焦栈目录中的 PNG 与 sidecar，按 `stage_z` 匹配录制平面，直接根据 PNG 像素重新评分。实际脉冲网格与查询点略有偏差时，限差内选用已录到的平面，曲线记录该平面的实际 Z。没有候选平面或超出录制覆盖时报告失败。B1 默认扫描栈是 ±50 µm，回放这类栈时用 `--config` 把搜索窗及取样间距设到录制范围和网格内。

```powershell
python -m demo.autofocus '<对焦栈目录>' --output '<报告路径>.json'
```

| 合成回放 | 埋峰 | 执行器结果 | 粗搜 / 精搜 |
| --- | ---: | --- | --- |
| 尖峰 | 415 µm | 415 µm，误差 0 µm | 9 / 11 点 |
| 宽峰 | 415 µm | 415 µm，误差 0 µm | 9 / 11 点 |
| 平坦 | — | `low_confidence`，`z_focus_um=null` | 9 / 0 点 |

另用 2410 脉冲/mm 构造非整间距的录制栈，命中实际录到的 414.93776 µm，距埋峰约 0.06224 µm。上一轮 B1 的 Mock 扫描组也用 ±50 µm 配置回放，记录为 `coarse_flat_curve`，Z 留空。 [逐帧回放报告和合成栈](../../output/qa/autofocus-20261202/offline-replay) · [既有 B1 样本回放](../../output/qa/autofocus-20261202/offline-replay/legacy-b1-mock-report.json)

粗搜定位峰区，精搜在峰附近复测。判断使用各视野曲线的相对峰显著性，平坦或边缘峰不能作为停点。精搜选出的 Z 经同向逼近确认后，再取正式帧。`samples` 存阶段、每点 Z 和读图分数，`moves` 存运动请求与回读位置。报告的 `peak_score` 来自选用的对焦评分和 ROI，正式图 sidecar 的 `focus_score` 仍按原 B1 全图口径计算。

## S4 · 多视野、正式拍照与 STOP

`demo/autofocus_bridge.py` 将真实相机帧源接入同一个搜索器。到位后先调用 B1 自动调光，在该视野搜焦和正式拍摄期间保持成像设定。曝光失败跳过该视野，低置信只留下曲线。正式拍照复用 B1 的本机 PNG 与 sidecar 保存路径，工艺组按原规则关组归档。

逐视野记录写进 `<采集根>/dataset_reports/<group_id>/<batch_id>.json`，包含 `exposure`、`z_focus_um`、`peak_score`、`confidence`、`reason`、`photo` 及识别状态。成功找焦后还会先单独写 `<batch_id>-view-<序号>.json`，保留正式取图前确认过的曲线。中途 STOP 保留已完成的图和报告，未走到的视野标 `not_run`。桥退出后可以直接检查磁盘上的报告和照片。

终版 Mock 三视野依次得到 `focused`、`exposure_failed`、`focused`。两个正式图在 Z=515 µm 和 530 µm 保存，各有 20 个粗搜与精搜样点和 2 条假识别实例。STOP 专项的三个视野依次为 `focused`、`cancelled`、`not_run`，首图及空识别列表保留。 [三视野报告](../../output/qa/autofocus-20261202/mock-batch/three-view-report.json) · [STOP 报告](../../output/qa/autofocus-20261202/mock-batch/stop-report.json) · [正式图和识别 JSON](../../output/qa/autofocus-20261202/mock-batch)

## S5 · 识别接口

`demo/autofocus_recognition.py` 的 `Recognizer` 输入正式图 `Path` 与该图 sidecar。输出 JSON 数组每个实例使用算法分支 `exp/cured-uncured-framework@6772a3c` 的 `id`、`label`（`classes_v2`）、`mask`（相对识别文件的掩码引用）及 `confidence`。每张图对应一个本地 `<photo_stem>.recognition/recognition.json`，避免同批结果互相覆盖，保持原 B1 顶层入线文件格式。

默认空实现写 `[]`、报告 `not_connected`。测试假实现写入两个实例、报告 `connected`。接口异常记 `error`，已经保存的正式图和 sidecar 保留。当前交付范围为接口和空实现。

## S6 · 验收与现场边界

| 验收项 | 固定基线 | 终版 |
| --- | --- | --- |
| Python 全量 | 937 项、396 个子测试 | 970 项、396 个子测试通过，0 失败、0 跳过 |
| JavaScript 全量 | 29 套、133 项 | 30 套、134 项通过，0 失败、0 跳过 |
| 既有触摸布局 | 11 个注册页、66 个组合、285 个候选元素、0 违规 | 同覆盖，0 违规 |

既有 Python 用例身份与 JS 套件逐项核对无缺失。终版使用同一源码快照，兼容非整脉冲录制网格的修补前日志另有标记。 [逐项回归对照](../../output/qa/autofocus-20261202/regression-comparison.json) · [终版全量日志和浏览器证据](../../output/qa/autofocus-20261202/final) · [既有触摸布局报告](../../output/qa/autofocus-20261202/final/touch-scroll-audit-delta12.json) · [回归文件 SHA-256](../../output/qa/autofocus-20261202/regression-files.sha256) · [验收文件 SHA-256](../../output/qa/autofocus-20261202/implementation-files.sha256)

在工作树中运行下列命令复跑定版，去掉 `-Final` 可复跑固定基线。使用项目现有 Python 3.12、Node.js、Edge 与 Playwright，运行产物落到隔离临时目录。

```powershell
$root = (git rev-parse --show-toplevel).Trim()
$runner = Join-Path $root 'MicroCleaningVision/output/qa/autofocus-20261202/replay/replay-regression.ps1'
$run = Join-Path ([IO.Path]::GetTempPath()) ('mcv-autofocus-replay-' + [Guid]::NewGuid().ToString('N'))
pwsh -NoProfile -File $runner -Repository $root -RunDirectory $run -Final
```

本轮验收使用离线回放、Mock 运动与相机 SDK 替身。普通拍照、Z 意图构造、运动执行、启动和确认方法的 Python 语法树均与基线逐一相同。真实轴焦点、回差、参数有效性与现场归档等候负责人台架验收。改动范围仅为 `MicroCleaningVision/demo/` 和 `MicroCleaningVision/webui/`。部署、推送和真机运转均按施工单另行安排。
