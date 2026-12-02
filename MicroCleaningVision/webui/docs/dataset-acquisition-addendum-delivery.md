# B1 补充单交付 · 自动调光、亮度统计与对焦扫描组

任务来源为桌面《大创-B1补充单-自动调光与对焦扫描组-20261202.md》，SHA-256 为 `5085fc42d63c10146267f49f7a9e6283243e4e0b4fc725a3d8a8e4551015b49d`。开工时现有工作树 `D:/ShareCache/孙佳俊/wt-dataset-capture-mode` 干净，本地分支 `feat/dataset-capture-mode` 和 GitHub 同名分支均为 `68e1e3200434e598d80eb3892a7b8cc5baefde1d`。验收版本保存在这个工作树的本地改动中。

## S1 · 合同增补

| 位置 | 增补 | 兼容口径 |
| --- | --- | --- |
| `group.json` | `group_type` 可为 `process` 或 `focus_stack` | 旧组缺字段时恢复为 `process`。原登记字段保留原含义。 |
| 每张数据集照片的 sidecar | `mean_gray`、`p95_gray`、`saturation_ratio` | 对同一张保存的 8 位灰度 PNG 计算，饱和比例为灰度正好等于 255 的像素数除以总像素数。 |
| `role` | `focus_stack` 使用 `focus_frame` | 工艺组沿用 `pre_develop`、`golden_clean`、`post_spray`、`recheck` 四种角色。原 `camera.capture` 继续使用单张存证通道。 |

`focus_score` 沿用灰度 Laplacian 方差，`stage_z` 继续用 mm。扫描组由脉冲账本与配置换算实际取样位置。配置步长先换算为最邻近的整数脉冲，再沿同一整数步长生成全组位置。对非整数脉冲对应的标定值，sidecar 记录量化后的坐标。工艺组如果在曝光准备期间台面移动，坐标按原合同的未知值 `null` 处理。

## S2 · 自动调光

工艺组每次按角色拍摄时先准备曝光。若当前帧合格，沿用当前成像值。否则依次尝试灯光百分比、曝光时间和模拟增益，在下一张合格帧才保存 PNG 与 sidecar。相机参数由 SDK 所属线程写入和读回，调灯后从相机取刷新后的帧；每条调节记录包含请求值和应用读回。Mock 使用独立的亮度响应模型，来源继续标 `mock`。

判据和步长都在 `demo/dataset_acquisition_defaults.json`，现场可在现有 `kiosk.local.json` 中以同名配置节覆盖单个键。**以下亮度和调节参数是占位值，待真实数据标定。**

| 配置节 `dataset_auto_exposure` | 占位值 |
| --- | --- |
| `p95_min` / `p95_max` | 115 / 220，含边界 |
| `saturation_ratio_max` | 严格小于 0.01 |
| `contrast_min` | `p95 - p5` 严格大于 6 |
| `max_frames` | 5 帧，上限为 5 |
| 灯光 | 区间 0–100%，每次 50 个百分点。尚无已发送档位时，初始设定候补为 50%。 |
| 曝光时间 | 占位区间 5000–40000 µs，步进 20000 µs，以当前相机实际范围求交集。 |
| 模拟增益 | 占位区间 0–64，步进 8，单位为 SDK 设置值，以当前相机实际范围求交集。 |
| `fresh_frame_timeout_seconds` / `mock_gray_per_percent` | 新帧等待 2 秒。Mock 亮度模型为每百分点 2 个灰度级。 |

在 `state.dataset.exposure` 和本机 `dataset_reports/<group_id>/*.exposure.json` 可核对每帧的灯光、曝光、增益、均值、p5、p95、饱和比例、决策和动作。设置到边界仍不合格、达到帧数上限、相机取样失败或设备写入失败时返回 `exposure_failed`。工艺组的本次照片不会落盘，界面会提示。扫描组在调光完成之前不会执行 Z 移动。

## S3 · 对焦扫描组

在实时画面页打开「数据采集」，选择「对焦扫描组」并开组。在既有手动控制中确认参考点、把当前位置移动到能覆盖扫描窗口的位置，并选择持续武装。回到实时画面点击「开始扫描」。该按钮调用 `dataset.scan`，参数为当前 `group_id`。

扫描首先调光，然后锁住灯光、曝光时间和增益，界面显示锁定的设置和已拍张数。每一点走既有 Z 点动 `jog` 意图与确认流程，核对运动账本的实际 Z 和固定 XY，然后停稳并拍摄。在真机模式下，每个点使用相机刷新后的真实帧，光学设定变化或相机断开会中止扫描。保存的 `focus_frame` 可逐项比对 Z 坐标、清晰度和亮度统计。

| 配置节 `dataset_focus_stack` | 默认与验收口径 |
| --- | --- |
| `step_um`、`half_range_um` | 5 µm、50 µm。请求窗口为中心两侧各 50 µm，共 21 张。 |
| `settle_seconds`、`fresh_frame_timeout_seconds` | 停稳 0.15 秒，新鲜相机帧等候 2 秒，均待现场校验。 |
| `max_frames` | 扫描组配置上限 201 张。 |
| `z_pulses_per_mm` | 默认 `null`。现场取得实测换算后填入现有本机配置。没有有效值时桥拒绝真实扫描。 |
| `mock_z_pulses_per_mm`、`mock_exposure_us`、`mock_gain` | 1000 脉冲/mm、20000 µs、0，仅用于 Mock 证据。 |

运动起止点必须在既有 Z 行程内，任一移动受同一固件单条步数上限约束。扫描结束时保留在最后一个取样点。STOP、确认被拒或断开后可以结束未完成组，已拍文件保存在本机 `dataset_aborted/<group_id>/`。完成组的 `focus-scan.json` 诊断记录在本机 `dataset_reports/<group_id>/`，通过文件数量复核后沿用关组整目录发布。归档样例结构如下。

```text
<归档根>/dataset_inbox/<focus_stack group_id>/
  group.json
  <首张>.png
  <首张>.json
  ...
  <第 21 张>.png
  <第 21 张>.json
```

## S4 · 自查与回归

| 核验项 | 固定基线 | 本轮终版 |
| --- | --- | --- |
| Python 全量 | 913 项、396 个子测试通过 | 937 项、396 个子测试通过，0 失败、0 跳过 |
| JavaScript 全量 | 28 套、132 项通过 | 29 套、133 项通过，0 失败、0 跳过 |
| 既有触摸布局审计 | 11 个注册页、66 个组合、285 个候选元素、0 违规 | 同覆盖，0 违规 |
| 桥核心路径核对 | `_capture_preview`、`_request_z_jog`、`_jog`、`_launch` | 四个函数的 Python 语法树逐一相同。扫描从既有意图进入这些路径。 |

回归覆盖 S1 工艺四角色、普通存证和旧组恢复，S2 合成暗帧、削顶过曝帧和正常帧，S3 Mock 逐点确认、整组发布、STOP 只留本机、真实 Z 换算缺失拒绝与非默认换算。工艺 Mock 暗帧实测两帧合格，平均灰度由 40 升至 140。Mock 成组样本 21 张的 Z 为 0.050–0.150 mm，间隔 0.005 mm，应用设置在组内恒定。第二次 Z 确认时收到 STOP 的用例保留首张，归档为空。

- [基线 Python 原始日志](../../output/qa/dataset-acquisition-addendum-20261202/baseline/python.log) · [终版 Python 原始日志](../../output/qa/dataset-acquisition-addendum-20261202/final/python.log) · [Python JUnit](../../output/qa/dataset-acquisition-addendum-20261202/final/python.xml)
- [逐用例回归对照](../../output/qa/dataset-acquisition-addendum-20261202/regression-comparison.json) · [终版逐套 JS TAP 和布局报告](../../output/qa/dataset-acquisition-addendum-20261202/final) · [回归 SHA-256](../../output/qa/dataset-acquisition-addendum-20261202/regression-files.sha256) · [验收工作树文件 SHA-256](../../output/qa/dataset-acquisition-addendum-20261202/implementation-files.sha256)
- [两帧调光成功报告](../../output/qa/dataset-acquisition-addendum-20261202/mock-exposure/dark-to-qualified.json)和[五帧曝光失败报告](../../output/qa/dataset-acquisition-addendum-20261202/mock-exposure/exposure-failed.json)来自最终 Python 回归。
- [Mock 扫描完整入线样例](../../output/qa/dataset-acquisition-addendum-20261202/mock-focus-stack/archive/dataset_inbox/grp-20261202-focus-browser-25210775557133131546672317626475428621)包含 `group.json`、21 张 PNG 和 21 份 sidecar。[43 个文件同名哈希对照](../../output/qa/dataset-acquisition-addendum-20261202/mock-focus-stack/group-file-hashes.json) · [浏览器与运动确认记录](../../output/qa/dataset-acquisition-addendum-20261202/mock-focus-stack/dataset-focus-stack.json) · [完成态截图](../../output/qa/dataset-acquisition-addendum-20261202/mock-focus-stack/focus-stack-completed-1024x600.png)

使用项目现有 Python 3.12、Node.js、Edge 与 Playwright。在工作树中通过以下命令复跑定版，去掉 `-Final` 可复跑固定基线。回归使用隔离的临时源码快照。

```powershell
$root = (git rev-parse --show-toplevel).Trim()
$runner = Join-Path $root 'MicroCleaningVision/output/qa/dataset-acquisition-addendum-20261202/replay/replay-regression.ps1'
$run = Join-Path ([IO.Path]::GetTempPath()) ('mcv-b1-addendum-replay-' + [Guid]::NewGuid().ToString('N'))
pwsh -NoProfile -File $runner -Repository $root -RunDirectory $run -Final
```

跟踪文件改动仅在 `MicroCleaningVision/demo/` 和 `MicroCleaningVision/webui/`。真实照明效果、相机取样、实测 Z 位移、停稳时间和现场共享仍由负责人验收。现场先核对相机新帧与实际灯光，再在有实测换算和行程余量的情况下按既有确认逐点完成一组，用 sidecar 和台面记录核对每点 Z。部署与 GitHub 推送遵循补充单的本地验收边界。
