# B1 上位机数据采集模式交付

任务单为桌面《大创-线B任务-拍存链贯通-20261202.md》，SHA-256 为 `3b55930a549992569b6e7364db9875ed79d6b50f870bb18b58aeb00fc574ba29`。本地分支 `feat/dataset-capture-mode` 从远端 `main` 的 `48519df3db4d80581a9513f11646e0e6257d4dda` 建立。验收版本位于 `D:/ShareCache/孙佳俊/wt-dataset-capture-mode` 的本地工作树改动，HEAD 仍为基线提交。

## 操作与桥动作

实时画面页点「数据采集」。填写零件编号、设计编号、样本批次和树脂批次，点「开组」。选照片角色后点击「拍数据图」。界面显示刚拍的角色、清晰度分数和「合格」或「偏糊，照片已保存，可重拍」。采集过程中可在「补充登记」填写选填值，关组时随组登记一起保存。关组后可在面板内查看待归档组数。

动作沿用 `mcv-web-v1` 的 `/api/intents` 请求及 `request_id` 约定。状态从 `/api/state` 和 `/api/events` 获取。

| 动作 | `args` | 行为 |
| --- | --- | --- |
| `dataset.open` | 必填 `part_id`、`design_id`、`batch_id`、`resin_batch`。选填 `operator`、`calibration_id`、`scale_um_per_px`、`device`、`notes` | 生成 `grp-<YYYYMMDD>-<part_id>-<数字序号>`，建立本机组目录和登记文件。桥同时开放一组。零件编号限 1–48 个字母、数字、下划线、连字符或点，首位不能是点。认可正数的成像尺度。 |
| `dataset.capture` | `group_id`、`role` | 保存当前实时预览原 PNG 和同名 JSON，返回保存路径、图像来源及 `last_photo`。允许同一角色重拍，原片各自保留。 |
| `dataset.close` | `group_id`，可提交五个选填字段 | 写定组登记，关闭本机组并排队归档。省略的选填字段沿用开组值，显式空值清空该项。 |

四个角色为 `pre_develop`（显影前）、`golden_clean`（干净参考）、`post_spray`（喷射后）、`recheck`（复检）。`state.dataset.group` 为当前组登记或 `null`，`last_photo` 含 `file`、`role`、`focus_score`、`qualified`。`focus_threshold` 为采用的阈值。`archive_enabled`、`archive_ready`、`archive_pending` 记录数据组的归档状态，其中待归档按已关组的组数计算。桥重启后恢复尚未关闭的组和登记，清晰度提示从重启后的下一张照片更新。

## 配置与文件格式

在桥现有本机配置 `tools/kiosk/kiosk.local.json` 增补 `"dataset_focus_threshold": 20.0` 即可显式设置阈值。**20.0 是暂定值**，需要现场基于同光照、同倍率的清晰和失焦样片复核。有效范围为大于等于零的有限数，缺省或无效时取 20.0。桥对存下的同一预览帧按灰度 `CV_64F` 拉普拉斯方差计算并保留一位小数，分数低于阈值时正常落盘。

本机沿用 `capture_dir`，缺省 `<root>/camera-captures`。开组时如果配置目录无法写入，使用缺省目录并记日志。一个组的所有文件留在开组选择的本机路径。归档沿用 `archive_dir`，用与本机不同的目录，按既有桥运行身份预建并授权访问。旧有 `camera.capture` 仍使用原来的平铺 PNG 路径和计数。

```text
<本机或归档根>/dataset_inbox/<group_id>/
    group.json
    <photo>.png
    <photo>.json
```

| 文件 | 字段和口径 |
| --- | --- |
| `group.json` | `group_id`、`part_id`、`design_id`、`batch_id`、`resin_batch`、`operator`、`created_at`、`calibration_id`、`scale_um_per_px`、`device`、`notes`。空白选填值以 `null` 落盘。时间为带时区偏移的 ISO 时间。 |
| 照片 sidecar | `file`、`role`、`captured_at`、`stage_x`、`stage_y`、`stage_z`、`focus_score`、`exposure_us`、`gain`、`light_percent`、`source`。坐标沿用桥的运动账本换算为 mm，位置未知或运动中时记 `null`。曝光和增益读相机已应用的设定字段，无数据时为 `null`。灯光百分比取主机最后发送成功的设定，真实灯尚无发送记录时为 `null`。来源 `camera` 表示真实预览帧，`mock` 表示合成帧或相机不可用时的替代帧。 |

拍照和侧车写盘使用独立采集锁，STOP、点动与状态快照使用各自既有路径。关组是本机写入的截止点，归档线程在同一归档根下暂存整组文件，再通过目录重命名一次发布到 `dataset_inbox/`。断线或累积队列时保留本机原件，重连或桥重启后重试。共享目录已有同名组时核对成员名和 SHA-256，遇到不同内容保留本机组并保持待归档。成功归档代表游戏本配置目录收到文件，远端云盘到账由现场复核。

## 文件与分步检查点

| 步骤 | 文件 | 可核对的产物 |
| --- | --- | --- |
| 开组与关组 | `demo/dataset_capture.py`、`demo/web_bridge.py` | 组登记、桥状态和关闭动作。 |
| 拍照及归档 | `demo/capture_store.py`、`demo/mv_camera.py` | 四种角色的原图与 sidecar、从应用设定和运动账本取值、组文件 SHA-256。 |
| 实时画面 | `webui/dataset-capture-panel.js`、`webui/live-view.js`、`webui/styles.css` | 登记页与已拍指示截图、窄屏控件尺寸。 |
| 锁、时序与回归 | `demo/test_dataset_capture.py`、`webui/qa/test-dataset-capture.mjs`、`webui/docs/test-components-delta5.mjs` | 慢写盘并发、四角色闭环、异常回退、断线重启、同名与哈希核对。现有滚动区域断言覆盖新增的采集面板。 |

## 自动化证据

| 核验项 | 远端 `main` 基线 | B1 终版 |
| --- | --- | --- |
| Python 全量 | 905 项、396 个子测试通过 | 913 项、396 个子测试通过，0 失败、0 跳过 |
| JavaScript 全量 | 27 套、131 项通过 | 28 套、132 项通过，0 失败、0 跳过 |
| 既有触摸布局审计 | 11 个注册页、66 个页面或状态与分辨率组合、285 个候选元素、0 违规 | 同样覆盖 11 个注册页、66 个组合和 285 个候选元素，0 违规 |
| B1 展开面板 | — | 1024×600 和 1280×720 两种横屏，6 个控件边界检查通过 |

Python 和 JavaScript 比较按用例或套件身份执行，旧用例和覆盖范围均保留。终版用例计数取纳入新面板滚动规则后的完整复跑。基线 Delta9 触摸入口一度达到超时上限，单独复跑通过，首轮 TAP 随原始证据保留。终版首轮的静态触摸检查发现新面板未注册为滚动区域，加入既有手势规则和断言后复跑通过。

| 输出 | 证据链接 |
| --- | --- |
| 逐项对照 | [回归对照 JSON](../../output/qa/dataset-capture-20261202/regression-comparison.json) |
| Python 全量日志 | [基线](../../output/qa/dataset-capture-20261202/baseline/python.log) · [终版](../../output/qa/dataset-capture-20261202/final/python.log) · [终版 JUnit](../../output/qa/dataset-capture-20261202/final/python.xml) |
| JavaScript 全量 | [终版 A 组](../../output/qa/dataset-capture-20261202/final/a-runner.log) · [终版 B 组](../../output/qa/dataset-capture-20261202/final/b-runner.log) · [终版 C 组](../../output/qa/dataset-capture-20261202/final/c-runner.log)。`baseline/` 和 `final/` 中逐套 `*.tap.log` 为完整输出。 |
| 触摸布局 | [基线审计](../../output/qa/dataset-capture-20261202/baseline/touch-scroll-audit-delta12.json) · [终版审计](../../output/qa/dataset-capture-20261202/final/touch-scroll-audit-delta12.json) |
| 完整性 | [回归文件 SHA-256](../../output/qa/dataset-capture-20261202/regression-files.sha256) · [验收工作树文件 SHA-256](../../output/qa/dataset-capture-20261202/implementation-files.sha256) |

从 `MicroCleaningVision/` 运行 `python -m pytest test/ demo/test_dataset_capture.py -q --tb=short`。基线只收集 `test/`，终版另含 `demo/` 下的 8 项 B1 专项。

- [浏览器流程及控件尺寸](../../output/qa/dataset-capture-20261202/mock-browser/dataset-capture.json)记录四角色和 9 个文件 SHA-256。预览和表单在 1024×600 与 1280×720 均并排显示，无横向溢出。两种分辨率的角色、拍照和关组控件高度均为 44、64、56 px。浏览器无页面错误。
- [开组截图](../../output/qa/dataset-capture-20261202/mock-browser/dataset-registration-1024x600.png)和[采集截图](../../output/qa/dataset-capture-20261202/mock-browser/dataset-four-roles-1024x600.png)来自无头 Edge。Mock 预览四张均为同一合成场景，分数均为 162.2。Python 专项使用高阈值触发偏糊提示，检查每张照片仍保存。
- [断线重启归档的文件哈希](../../output/qa/dataset-capture-20261202/mock-archive/file-hashes.json)记录关组后、共享路径仍不可达时重启桥，再恢复目标目录。游戏本共享以本机目录替代，9 个文件的本机和归档副本 SHA-256 全部一致。

复跑环境使用 Python 3.12.4、Node.js 24.15.0、本机 Edge 和已有 Playwright。下列命令在当前工作树任意目录运行，用隔离快照避免浏览器旧套件的运行产物进入源码。去掉 `-Final` 可复跑固定基线。

```powershell
$root = (git rev-parse --show-toplevel).Trim()
$runner = Join-Path $root 'MicroCleaningVision/output/qa/dataset-capture-20261202/replay/replay-b1-regression.ps1'
$run = Join-Path ([IO.Path]::GetTempPath()) ('mcv-b1-replay-' + [Guid]::NewGuid().ToString('N'))
pwsh -NoProfile -File $runner -Repository $root -RunDirectory $run -Final
```

## 现场验收

1. 部署负责人核对此工作树、软件版本与配置。由桥运行身份核对本机根与游戏本共享可读写和可改名，保留原部署配置以备回退。部署、真实设备动作和 GitHub 推送分别取得授权。
2. 在现有运动、灯板与 STOP 关卡下启动实时相机。打开采集面板，用现场批准的样本登记开组，补齐实际操作员、标定编号、尺度和设备。各角色拍一张与其角色相符的真实照片，打开侧车确认 `source=camera`。在照明和相机条件明确时核对曝光、增益、已发送灯光百分比；坐标仅与桥账本和现场操作记录比对。
3. 拍清晰和有意失焦的对照片，核对分数与两态提示。偏糊片应留下自身文件，重拍得到新文件。用得到的现场照片决定阈值是否需复标，把采用配置与相机条件记入验收记录。
4. 在测试组拍摄期间暂时中断共享，完成四个角色并关组。记录本机 `group.json`、四对原图与 sidecar、待归档组数。共享仍断开时重启桥，核对本机原件和待归档组数。恢复共享后确认整组出现、待归档归零，并核对同名文件 SHA-256。
5. 核对游戏本路径下的原件和侧车。若还要求验证云盘同步，在云盘客户端或远端目录独立确认同组文件。现场有偏差时留存运行版本、时间、预期与实际、状态截图、桥日志以及本地和共享文件哈希，再将真实测试组交给 B2 负责人。

本轮证据来自 Mock 桥、软件替身和离线浏览器。真实相机、物理照明、现场运动、真实共享写入、远端同步和 B2 入库等待对应负责人验收。
