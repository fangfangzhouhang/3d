# 相机上屏交付说明

2026-11-25。分支为 feat/camera-frames，worktree 为 D:\大创\wt-camera-frames，基线为 47613a5ba29475c8fa2fed9e2acd660afb47c55d。

## 交付内容

| 路径 | 变更 |
| --- | --- |
| MicroCleaningVision/demo/mv_camera.py | 新增生产文件。从已安装的 MindVision Basic SDK 读取 MV-SUA630M 的 MONO8 帧，后台采样并发布只读 BGR 快照。 |
| MicroCleaningVision/demo/web_bridge.py | Real 打开预览时惰性启动相机帧源，在桥锁外编码后发布到现有状态。SDK 或取流失败时切回 Mock 帧。 |
| MicroCleaningVision/test/test_mv_camera.py | 新增 14 项测试，含尺寸、节流、并发、配置、资源释放以及失败回退。 |
| MicroCleaningVision/test/test_web_bridge.py | 原有 Real 清洗拒绝用例固定模拟 SDK 缺失，保留原断言。 |
| DELIVERY-camera-frames.md | 本交付说明。 |
| test-log-camera-frames.txt | 假 SDK、无设备冒烟、两项专项及最终全量的原始输出。 |

| 类别 | 文件数 | 新增 | 删除 |
| --- | ---: | ---: | ---: |
| 生产 | 2 | 336 | 9 |
| 测试 | 2 | 417 | 0 |
| 文档与测试日志 | 2 | 501 | 0 |
| 合计 | 6 | 1254 | 9 |

## 帧与状态

Real 会话执行既有 camera.open 后，请求线程立即返回。一个后台线程持有 SDK 与缓冲区，以约 5 fps 保留最新帧，长边不超过 1024。第二个后台线程使用现有 NumPy/OpenCV 把 BGR 预览编码为灰度 PNG，发布到既有 frame 与 focus 字段。没有增加 Python 第三方依赖。

Real 预览使用既有 evidence 字段标记来源，真实帧是 camera，等待首帧或回退时是 mock。camera 字段仍是预览开关布尔值，mode 仍为 real。缺 SDK、设备缺失、打开失败、取流错误或连续 4 次超时时，旧相机帧会丢弃，桥发布 Mock 替代帧和来源日志。取流终止后，重启桥可重新尝试设备连接。关闭桥时，先走既有运动停止，再等待相机线程释放其资源。

Mock 模式沿用既有 MockFrames 及证据字段。Real 模式下既有合成扫描继续使用原合成全景，并在状态中标为 mock。网页保留原来写死的 Mock 文案，本单可通过 /api/state 的 evidence 和现有运行日志核实来源。运动路径对照见测试日志。

## SDK 与配置

需要 64 位 Windows Python 和已安装的完整 MindVision SDK。默认按 C:\MindVision、D:\MindVision 查找 Demo/Python/Basic/mvsdk.py。加载器使用安装目录下的 MVCAMSDK_X64.dll 及其 SDK 搜索目录。SDK 文件和 DLL 全部留在安装目录。仅在恰好找到一台匹配 MV-SUA630M 型号的设备时打开。

配置通过原有 --config 及同名 .local 覆盖文件读取。默认文件为 tools/kiosk/kiosk.json 和 tools/kiosk/kiosk.local.json。以下键可选。

~~~json
{
  "camera_sdk_dir": "D:\\MindVision",
  "camera_exposure_us": 20000,
  "camera_gain": null
}
~~~

省略 camera_sdk_dir 使用默认候选。省略 camera_exposure_us 使用 20000 微秒。camera_gain 为空时采用 SDK 报告的最低模拟增益，也可写有效的 SDK 整数档位。采集使用连续触发和手动曝光。配置值超出设备能力时，桥发布替代帧并记录原因。

## 验证

工作目录为 MicroCleaningVision。实际命令如下。

~~~powershell
$env:PYTHONIOENCODING='utf-8'
$env:PYTHONDONTWRITEBYTECODE='1'
$mcvEvidence = Join-Path (Get-Location).Path 'output/camera-frames-validation/evidence'
python -m pytest test/test_mv_camera.py -q
$env:PYTHONPATH = (Get-Location).Path
python (Join-Path $env:TEMP 'mcv-camera-frames-smoke.py')
Remove-Item -LiteralPath Env:PYTHONPATH
python -m pytest test/control_system/serial/ -q
python -m pytest test/test_web_bridge.py test/control_system/ -q
python -u (Join-Path $mcvEvidence 'full-shards.py')
# 每个定点复测有各自目录及命令，见 test-log-camera-frames.txt
python -m pytest test/ -q --tb=short --junitxml (Join-Path $mcvEvidence 'full-git.xml') -o faulthandler_timeout=90
~~~

| 范围 | 47613a5 基线 | 本单 |
| --- | --- | --- |
| 串口 | 71 通过，18 子测试通过 | 71 通过，18 子测试通过 |
| Web 桥 + 控制系统 | 431 通过，207 子测试通过 | 431 通过，207 子测试通过 |
| 工作树全量，15 组 | 904 通过，2 失败，377 子测试通过 | 913 通过，6 失败，375 子测试通过，1 跳过 |
| 初次临时快照全量，单进程 | 904 通过，2 失败，377 子测试通过 | 480 秒超时，已超过 75%，无完整结果 |
| 同字节 Git 快照全量，单进程 | 904 通过，2 失败，377 子测试通过 | 917 通过，2 失败，377 子测试通过，1 跳过 |
| 工作树全量，原组加整组复跑 | 904 通过，2 失败，377 子测试通过 | 916 通过，2 失败，377 子测试通过，2 跳过 |
| 逐项对照单进程与工作树证据 | 904 通过，2 失败 | 918 有通过记录，2 项既有失败 |
| 假 SDK 相机专项 | 本单新增 | 14 通过 |

工作树先直接尝试了两轮单进程全量，均在无进展后停止。随后按 pytest 收集的 920 个唯一用例在工作树分 15 组执行，完成了全套，并保留了 4 项额外失败和 1 项跳过的原始输出。对这 5 项分别在基线快照和工作树定点复测。单进程复测使用从基线导出的临时目录，覆盖本单改动的 4 个代码和测试文件，并逐一校验 SHA-256。首次导出目录缺少 Git 元数据，且单进程在 480 秒后超时。该轮进度中，依赖仓库边界的归档测试出现失败。原基线纯导出目录的定点复测复现了同一归档失败。在临时目录初始化 Git 后，该用例定点复测通过，并以同样命令再跑一轮全量。单进程失败集合与基线一致，新增失败 0。唯一跳过的 Tk 工作台用例因运行时读取不到 winTheme.tcl 被跳过。同一个用例在工作树的工作台组通过。对照两个 JUnit 结果，920 项均有实际执行结果，918 项通过，余下 2 项均是旧失败。此对照合并了两轮实测记录。 工作树分组复跑聚合后，额外失败 0，覆盖面板有 2 项被 Tk 运行环境跳过。覆盖面板在最终单进程的所有用例均通过。

| 用例 | 既有基线 | 工作树分组 | 初次快照单进程 | 定点复测 | Git 快照单进程 | 工作树整组复跑聚合 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| RunArchiveTests.test_repository_destination_rejected | 通过 | 通过 | 失败标记 | 基线纯导出失败 / 加 Git 元数据后通过 | 通过 | 通过 |
| ArchiveLifecycleTests.test_infinite_archive_real_tk_close_and_application_exit_are_bounded | 通过 | 失败 | 未完成 | 通过 / 通过 | 通过 | 通过 |
| ArchiveLifecycleTests.test_real_tk_archive_success_failure_and_controls_remain_visible | 通过 | 失败 | 未完成 | 通过 / 通过 | 通过 | 通过 |
| CoveragePanelTests.test_complete_inputs_remain_visible_before_plan_and_through_invalid_parameter | 通过 | 通过 | 未完成 | — | 通过 | 跳过 |
| CoveragePanelTests.test_explicit_legacy_options_and_three_view_layout_at_minimum_size | 通过 | 跳过 | 未完成 | 通过 / 通过 | 通过 | 通过 |
| CoveragePanelTests.test_unknown_then_invalid_then_explicit_diameter_recovers | 通过 | 通过 | 未完成 | — | 通过 | 跳过 |
| RetentionTests.test_manual_shared_duplicate_and_conflicting_snapshot | 通过 | 失败 | 未完成 | 通过 / 通过 | 通过 | 通过 |
| RetentionTests.test_real_tk_confirm_runs_actual_archive_and_receives_verified_event | 通过 | 失败 | 未完成 | 通过 / 通过 | 通过 | 通过 |
| JogPageTkTests.test_connect_only_page_disabled | 失败 | 失败 | 未完成 | — | 失败 | 失败 |
| JogPageTkTests.test_mock_page_arms_and_jogs_to_320 | 失败 | 失败 | 未完成 | — | 失败 | 失败 |
| TkWorkbenchAdversarialTests.test_each_attempt_and_recheck_has_own_request_and_stale_image_is_rejected | 通过 | 通过 | 未完成 | — | 跳过 | 通过 |

游戏本实际加载 64 位厂商绑定，原生 SDK 枚举 0 台，错误码 -16 表示没有设备。桥的回环 HTTP 健康检查正常，打开预览后返回 Real 状态、Mock 来源和有效 PNG。原生 CameraInit 与 serial.Serial 的调用次数均为 0。冒烟脚本副本、全量分组脚本、基线 XML 和各次原始输出在忽略目录 MicroCleaningVision/output/camera-frames-validation/evidence/。

本单验证了软件替身和零设备路径。微型电脑上的真实相机出图与现场曝光效果由 Muse 验收。本地分支未推送。
