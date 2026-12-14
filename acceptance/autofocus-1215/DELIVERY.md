# 自动对焦整次授权交付 · 2026-12-15

[施工单](../../context/大创-施工单-自动对焦整次授权-20261215.md) · [独立复核](AUDIT.md) · [逐段样例](examples.json) · [Python 结果](python.json) · [界面验收](ui/README.md) · [SHA-256](SHA256SUMS)

从 `integration/kiosk-six-step-power-focus-20261214` 的 `4d4da3623d7668d1587b06564af96a61ea4d3b57` 建立 `feat/autofocus-run-authorization-20261215`。本次只交付上位机及其离线验证材料。没有更改固件、枚举设备、打开真实端口、烧录、部署或合并。待 Muse 拉回同一提交审阅差异并复跑，再由 ark 决定微型电脑部署。

## 实际使用

武装后发起自动对焦。首段运动前会显示本次范围、起始高度和搜索窗口。确认一次后，从定位到粗扫、精扫和回焦不再重复询问。拒绝、超时或停止后不能拿旧对话框继续。确认窗超时仍为 20 秒，原会话闲置上限仍为普通 15 秒、工作流 600 秒，自动走段不续期。成功只结束这次同意，不主动撤销尚有效的流程武装。再次对焦仍要确认，其他动作继续遵守各自的规则。

1. 先看阶段和当前段数。定位拆成多段时按实际非零移动计。下一阶段范围由刚测出的峰位决定，因此分母为当前阶段的计划段数，阶段切换时重新计数。25 段只是这组样例，不能写成所有样品的固定总数。
2. 高度按已完成运动的脉冲账本换算。曲线横轴为高度，纵轴为清晰度。采样时显示峰值样本，返回时显示算法选定的位置，回位校验通过才显示最佳焦点。宽峰示例中最高分在 395 µm，选定位置为 400 µm。
3. 可在等待、运动中和采样间隙停止。状态流断开时仍允许发停止请求，请求失败会明确提示未确认并允许重试。网络全断时无法保证请求送达。界面状态和串口模拟都不能证明机构已经停稳。
4. 失败时按页面提示核实位置和授权，必要时重新归零武装后重试。跳过是人工选择，报告保留未取得焦点的事实。六步顺序仍为起点对焦、扫描、标点、微调、模拟喷洗复检、保存报告。

## 主张与证据

| 核验点 | 可复查的观察 | 证据 |
| --- | --- | --- |
| 整次仅问一次 | 合成图从 300 µm 开始，25 段、20 个样本，回到 315 µm。仅首段有人工确认。每段查 ARM，前后均查 READZ | [授权反例](../../MicroCleaningVision/test/test_focus_run_authorization.py) 的 single_consent 与 [原始记录节选](examples.json) |
| 停止、撤防、闲置 | 假板 BUSY 回读尚未放行，同一连接已收到 STOP。放行后没有下一段。确认前或取帧中撤销也不能继续 | 同文件的 stop_before、inflight_port、capture_gap 和 legacy_target |
| 执行瞬间仍受保护 | 第二次 ARM 后掉电计数改变、重启、上限位、授权过期均只完成首段。确认后收紧软件上限也不下发越界动作。第五次 ARM 触限保留 4 段完成、1 段未完成、3 样本，无有效焦点 | 同文件的 guard_changes、soft_cap、fifth_arm 及 [独立反例](AUDIT.md) |
| 不跨次复用 | 第二次请求使用新编号，旧编号被拒绝，拒绝新请求不会增加脉冲。固定高度定位、扫描、普通点动没有接收对焦授权的接口 | [会话范围](../../MicroCleaningVision/demo/focus_run.py) 与 [桥](../../MicroCleaningVision/demo/web_bridge.py) |
| 进度与故障出口 | 包含双向规划、自适应精扫、回焦拆段和宽峰。两种屏幕各留确认、进行、故障、停止截图，含断流后首次停止失败再重试 | [进度测试](../../MicroCleaningVision/test/test_focus_progress.py) · [双尺寸交互](ui/browser.json) · [小屏](ui/800x480-progress.png) · [大屏](ui/1920x1080-progress.png) |
| 旧入口兼容 | 本机 Mock 桥的起点与目标点两种六步流程分别跑正常、低置信两轮，浏览器每轮批准对焦一次。夹具代答普通运动，不能用于证明其他动作无需确认 | [浏览器检查点](ui/results.json) |

供电参考失效时，对焦文件以 `MOTOR_POWER_REFERENCE_LOST` 为主因，另存底层 `motion_reason`。某些保护性停止底层也返回 `OPERATOR_STOPPED`。要区分断电与重启，可查失败段回执的 `error.detail`，节选里保留了两种代码。

## 结果与复跑

- 28 个相关 Python 模块，521 主项、85 子项通过，失败、错误、跳过均为 0。16 项授权与中断测试、4 项进度测试已含在内。独立复跑和供电补测不重复计数。未做仓库无关全量测试。
- 浏览器 Node 共 17 个通过条目（13 主项与 4 子项），另有 2 条六步流程通过。UI 模拟、Mock 桥、假板分别验不同层。未验证实物焦点、停止延迟、实际移动或真人触屏。
- 开发期间修正了记录编号格式、失败原因被二次检查覆盖、状态流断开不能停止、宽峰回焦标识以及保护性停止的记录归因。并行初测有模拟锁竞争，另复现 Windows OpenCV 对中文临时目录写图失败。隔离锁后有 519 主项通过、两处 cv2.imwrite 失败。最终用独立的模拟锁目录和英文临时目录复跑，保留进程内互斥与原断言。中间失败轮不计通过。

在该提交的干净检出中执行。需要 Git、项目 Python 测试依赖（本轮 Python 3.12.4、pytest 9.2.0）、Node、Playwright 和 Chromium 系浏览器，版本与配置见 [UI 复跑说明](ui/README.md)。Windows 请使用可写的英文临时目录。下列命令从仓库根目录运行。

```powershell
python -B acceptance/autofocus-1215/replay.py
```

默认校验后运行 28 个 Python 模块、双尺寸对焦交互和两条六步流程。其余手动、导航和限位 UI 回归按上述 UI 说明单独执行。可选 `--verify-only` 仅校验 Git，`--core` 仅校验并跑 20 项核心用例，`--python-only` 和 `--browser-only` 分层复跑。临时目录打印在终端，含重新生成的机读结果。脚本复用仓内 [串口禁用钩子](../power-focus-1214/sitecustomize.py)，不需要连接设备。摘要按相对基线的 Git 存储字节计算，覆盖除清单自身以外的全部变化，避免 Windows 换行转换影响校验。

## 改动文件与计数

按 `git diff --numstat` 统计，相对上述基线。生产 11 文件 **+446 / −56**，应用测试 9 文件 **+593 / −9**。另有验收复跑脚本 1 文件 +134 / −0，单列以便复算。文档、状态、机读结果、清单与截图均未计入生产或应用测试。下表路径相对 `MicroCleaningVision/`。

| 类别 | 文件 | 新增 | 删除 |
| --- | --- | ---: | ---: |
| 生产 | [demo/autofocus.py](../../MicroCleaningVision/demo/autofocus.py) | 33 | 9 |
| 生产 | [demo/focus_run.py](../../MicroCleaningVision/demo/focus_run.py) | 84 | 0 |
| 生产 | [demo/jog_panel.py](../../MicroCleaningVision/demo/jog_panel.py) | 3 | 1 |
| 生产 | [demo/manual_jog.py](../../MicroCleaningVision/demo/manual_jog.py) | 26 | 3 |
| 生产 | [demo/motion_mode.py](../../MicroCleaningVision/demo/motion_mode.py) | 6 | 0 |
| 生产 | [demo/web_bridge.py](../../MicroCleaningVision/demo/web_bridge.py) | 153 | 26 |
| 测试 | [test/test_focus_progress.py](../../MicroCleaningVision/test/test_focus_progress.py) | 49 | 0 |
| 测试 | [test/test_focus_run_authorization.py](../../MicroCleaningVision/test/test_focus_run_authorization.py) | 335 | 0 |
| 测试 | [test/test_motor_supply_integration.py](../../MicroCleaningVision/test/test_motor_supply_integration.py) | 1 | 1 |
| 测试 | [test/test_scan_origin_focus.py](../../MicroCleaningVision/test/test_scan_origin_focus.py) | 1 | 1 |
| 测试 | [test/test_workflow_end_to_end.py](../../MicroCleaningVision/test/test_workflow_end_to_end.py) | 2 | 1 |
| 测试 | [test/test_workflow_focus.py](../../MicroCleaningVision/test/test_workflow_focus.py) | 2 | 2 |
| 测试 | [test/test_z_soft_limit.py](../../MicroCleaningVision/test/test_z_soft_limit.py) | 1 | 1 |
| 生产 | [webui/app.js](../../MicroCleaningVision/webui/app.js) | 46 | 9 |
| 生产 | [webui/components.js](../../MicroCleaningVision/webui/components.js) | 12 | 1 |
| 生产 | [webui/pages.js](../../MicroCleaningVision/webui/pages.js) | 15 | 4 |
| 测试 | [webui/qa/six-step.mjs](../../MicroCleaningVision/webui/qa/six-step.mjs) | 23 | 3 |
| 测试 | [webui/qa/test-autofocus-run.mjs](../../MicroCleaningVision/webui/qa/test-autofocus-run.mjs) | 179 | 0 |
| 生产 | [webui/six-step.js](../../MicroCleaningVision/webui/six-step.js) | 46 | 3 |
| 生产 | [webui/styles.css](../../MicroCleaningVision/webui/styles.css) | 22 | 0 |

其余为本目录的审核、结果、复跑和摘要，`context/` 的施工单、状态和决策，以及项目状态、六份长期记忆、进度和总流程说明。所有路径见 [SHA256SUMS](SHA256SUMS)。
