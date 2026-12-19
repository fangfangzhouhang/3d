# ARCHITECTURE｜整个系统怎么工作

## 2026-12-19 · 正式显影与数据采集分开

tools/kiosk/launcher.py 启动原 demo/web_bridge.py，webui/app.js 仍以设备桥状态和事件为依据，停更后撤销界面可动状态。手动粗调沿用原 manual-control，照明通过同一队列合并请求。work-guidance.js 的能力、图上范围和复检对照不发运动指令。demo/recheck_preview.py 只从登记并核验过的本轮账本读取图像。CaptureStore 保存本机原件和可撤销的选择，SelectionQueue 在后台发布冻结组、核对真实收据。共享目录等待与控制桥的运动锁分开。

[双端进度](../../../context/INTEGRATION.md) · [触屏接入和复验](../../../acceptance/capture-live-1219/TOUCH.md)

## 2026-12-16 · 稳健对焦与触屏排版

Kiosk 从 web_bridge 选择 robust，autofocus_robust.py 在共用执行器内搜峰，focus_observation.py 记录原图采样时间和高度。维护标定与样品起点复用判定，结果各自隔离。实时曲线用精简数据，最终记录保留完整采样和复拍依据。 [本轮交付与证据](../../../acceptance/focus-layout-1215/DELIVERY.md)

## 2026-12-15 · 标定与扫描集成

触屏由 webui/calibration-workflow.js 管理标定页，桥串行调度 demo/calibration_wizard.py 采集与 demo/xy_profile.py 版本切换。demo/focus_run.py 把人工同意限定在当前规划内的同步点动。相机所有者线程提供缓存预览，取证另取全分辨率新帧。独立 HTTP 退出由 demo/kiosk_exit.py 处理，受管退出由 tools/kiosk/launcher.py 核验本实例。见[集成交付](../../../acceptance/loop-1215/DELIVERY.md)。

## 2026-12-15 · 自动对焦整次授权（上一版）

桥为每次尝试创建 FocusRun，绑定已有武装会话代次和位置参考。同步点动期间才传入授权，客户端不能提交常开许可。每段仍经原执行器。BUSY 中停止、撤防或超时通过当前连接发 STOP。对焦段不会自动续期。

## 2026-12-14 · 手动点动距离

页面在发出点动时保留比例和方向，沿原请求标识关联桥回执。切档只刷新预估，旧回执不能覆盖新动作。确认和完成日志保留微米级精度，未改变固件指令。

## 2026-12-14 · Z 轴、供电与前置对焦集成候选

桥将空闲轮询与执行器自己的在途读数区分。非本次动作的 Z 忙信号使参考作废，等待 Z 确认期间采到上限位则拒绝旧确认。

PC3 经板端采样进入安全状态机，READZ 和启动标识经串口层到桥。空闲由桥轮询，发令和动作期间由当前串口持有者复查。失效撤权、废弃坐标。三轴手动页共用这一状态，全屏不提供运动入口。

## 2026-12-13 · 触摸屏体验复核入口

六步触摸体验复核材料位于 [`acceptance/ux-1213/index.html`](../../../acceptance/ux-1213/index.html)，首页突出 V5 已验候选，首测与旧候选放在历史存档。候选 `f173f416…` 已通过边缘目标显示、触控微调、模拟点动回位及报告保存的浏览器 Mock 流程，155 项逐项匹配。另有一处 800 屏缩放键布局复验进行中。结果不能作为运动链路、相机或泵的实机证据。主页长按 MCV 标识 4 秒进入维护，XY 自动标定有独立图文入口；真实批次与设备编号须先备好，合成样例只可演练。

## 2026-12-12 · 六步工作流的控制和证据

`integration/kiosk-six-step@e8dd9c5` 的 `webui/six-step.js` 提供流程和维护页，`demo/web_bridge.py` 处理工作流意图，`demo/kiosk_evidence.py` 处理重建、量测版本、复检和人工决定。名义图用于标点，复查图另存。第五步根据同一参考会话内的已核准目标核对回位，沿用原控制链。未接泵，算法不给动作许可。前后图与判定入本机 SQLite，报告写入 `workflow-runs/<run_id>/`。外部同步状态与本机保存分列。[流程与边界](../../../DELIVERY.md)

## 2026-12-01：固件入口分离

F103 的 pump/motion/common 作为同一子树移到 `firmware/STM32F103C8T6/`。F407 RC2 的 Core/Drivers/USER 独立，板级为 M144Z-M4、USART3 DMA。共享校准输入与实物记录独立于固件编译目录。主机模块的业务和授权逻辑保持，仅校准路径同步。[双平台导航](../../firmware/README.md)

Web UI → 本机 Web Bridge → F407 Host Adapter → USART3 是新上位机的接入目标。当前主分支可复现 Web Mock，Real 点动仍使用旧串口实现。下方 F103 部署图对应 11 月 28 日的记录。[现行技术入口](../../README.md)
## 2026-12-01：实时画面照明和照片归档（本地分支）

照明由 `demo/light_controller.py` 保存独立 UART 会话和缓存状态，首次检查时握手。灯光意图在桥锁外执行，位移台串口和 STOP 仍走原路径。实时页只从桥状态判断可用性，UI 将拖动合并到最近一期亮度。照片继续取已发布的预览 PNG，先经独立存图锁写本机。归档 worker 另行完成本机与目标目录对账，启动或断线恢复后补齐。见 [本地交付](../../../LIGHT-CAPTURE-DELIVERY.md)。

## 2026-11-30：主界面工具页接线

Web 壳常驻五步导航、状态和 STOP，并记住工具页的来源。手动页和独立测页复用 `KnobControls` 与 `TouchKnobElement`，桥是武装和位置的唯一来源。实时画面、手动页和工作页消费同一状态帧。拍照经现有意图入口、预览状态和 PNG 写入器完成。

## 2026-11-30：旋钮授权、行程和回执（本地分支）

桥将独立旋钮来源带到当前控制器。控制器以有效会话放行该笔确认并使用原执行器。Z 使用当前账本裁剪目标。旋钮页按请求标识处理桥回执，并用账本边界吞格以减少无效意图。 见 [DELIVERY.md](../../../DELIVERY.md)。

## 2026-11-28 晚：旋钮会话的控制责任（本分支）

`JogController` 持有当前 sink 的武装模式与空闲计时，`ControllerJogSink` 透传；所有既有 disarm/stop/归零清理同时清掉会话。桥在 state 和意图入口做惰性校验，成功点动保留 session；原确认、行程检查、执行 worker、串口 transmit 武装门沿原链运行，不新增常驻超时线程或定时器。adjust/treatment 流程已有的解除点继续生效。

独立测试页显式选 session 或 once；删除自动补 arm 链。组件负责忙时单笔合并与失败笔恢复，页面在发送失败时暂停待发，显式取消防止迟到失败复活旧输入。会话忙转闲直接刷新待发笔，不靠页面补武装。具体输入输出与验证见根目录 [DELIVERY.md](../../../DELIVERY.md)。

> ⚠️ 口径注记（2026-11-07）：本文件描述的是代码与接口现状，其中 `contamination` / 污染 / 清洗等词是现有代码的字段名与流程名，属事实记录；课题的任务定义已于 2026-11-07 更正为微纳 3D 打印聚焦显影（见 PROJECT.md 文首更正与 DECISIONS 的 D-017），不要把本文件的代码词汇当作任务目标。

## 2026-11-28：现行架构总览（本次翻新节，旧节冲突处以本节为准）

下方各节是 Tk 工作台时代的历史架构记录，保留原文；现行架构以本节为准。

### 分层与数据/控制流

```
触摸屏浏览器（kiosk 全屏）
  webui/：pages.js 页面 + app.js + components（点动控制台组件、虚拟旋钮组件、相机帧显示）
        │ HTTP（本机）
demo/web_bridge.py 本地桥（Python 标准库 http.server + pyserial，不用 Web 框架）
  - real / mock 双模式；real 模式独占串口会话（Stage2SerialLink）
  - 点动走 JogIntent 意图层：UI 只发意图，桥侧校验武装/限位/软限位后才落串口
  - 相机帧通道：MVSDK 取流 → 降采样 JPEG 帧推送（约 5fps、长边 ≤1024px）
        │ 串口 115200 8N1（MCV1 协议，见 INTERFACES）
STM32F103 现役固件（firmware/STM32F103C8T6/common，Stage2）
  XY 双轴 + Z 轴（PULSEZ/READZ）+ 泵/阀，stop_all 急停链（PB12）
        │
闭环站无头链（保留）：demo/closed_loop_station.py
  抓图 → 识别 → 受限动作 → 喷洗 → 后图复检的命令行闭环编排，与 Web 栈共用后端
```

- **Tk 已删除**：原 Tk 工作台模块与测试已从代码树移除（清单见根目录 INVENTORY.md）；共用后端（demo/jog_panel.py 的意图层、microcleaning/control_system/orchestration/workbench_events.py、demo/web_bridge.py）保留并被 Web 栈复用——注意 workbench_events.py 的真实路径在 control_system/orchestration 下，不在 demo/。
- **串口安全语义**：stage2_link.py 现行版本保留同连接即时 STOP、排队回复过滤（bounded-read queued-reply filtering）、写锁串行化与锁外帧日志；这是安全地板，任何合并/重构不得削弱（裁决记录见根目录 DELIVERY-transplant.md）。
- **成像链**：MindVision MV-SUA630M（USB3 Vision，MVSDK/GenICam）+ 笼式光路 + 管镜（等效约 168mm）+ L Plan 10X 物镜 + 环形 LED 落射照明；标定尺度 0.2854 µm/像素（2026-11-24 定版）。相机帧经桥推送上屏；识别在主机侧按灰度处理（黑白相机，无 HSV 路线）。
- **算法链（分支状态）**：experiments/cured_uncured/（分支 exp/cured-uncured-framework，未合 main）——标签规范 v2（固化/未固化/基底与不可判）、数据接收质检、基准评测、项目数据库（14 表 + manifest_v2 导入导出 + 逐团账本空表）。
- **部署拓扑**：微型电脑（触摸屏一体机）跑 kiosk + 桥（real 模式，COM25 连 F103）；游戏本为开发/构建机（Keil 构建固件、离线算法试跑）；GitHub main 为唯一代码真相源。
- **未来主控**：F407 核心板台架移植中（D-021），协议契约不变，切换时整机一次性换控；ESP32/树莓派不进运动与急停链。
- **一体机结构**：左箱体分前后两仓——前仓电气、后仓水路，触摸屏安装一并考虑；水电分离，过仓界的只能是线不能是管（流体接头不进电气仓），受控穿越点为电磁阀/气泵电源线、排风风机线、压力传感器信号线。

## 2026-11-01：合入main已有归档支路

本轮解决单一测试冲突，main已有demo/run_archive_worker.py、data_learning/run_archive.py及工作台归档/用户确认数据保留分支原样进入456；工作台可调用文件归档子进程做快照、哈希/校验与发布，独立选择回执与原始源树分开。来源是上游main，而非本轮重写。原WASD独立窗口、查询连接分支、资源互斥与固件均保留；本轮手工修改只用于统一测试等待语义。架构合并验证为软件集成，不升级硬件证据。

## 2026-11-01：点动输入与日志故障收口

Tk层仅将无Ctrl/Alt/系统修饰的WASD交给控制器，Shift/CapsLock兼容；空格STOP保持可用。_emit日志通道异常不再逃出worker清理路径，而是请求STOP并保留UI错误，之后禁止重新启用；_write在TX_PENDING后再次核对取消，完整write后才发TX事件。唯一设备所有者、请求冻结、位置失效/互斥与原执行入口保持。既有覆盖UI无需业务改动，其测试补齐子按钮映射等待。

## 2026-10-31后续：WASD显式启用方式修订

用户覆盖原主机急停验收前置要求后，真实窗口移除不实硬件核验框、显示未验收事实，按钮直接以operator_authorized=True启用。显式--enable在Tk启动空闲回调中仅请求一次open/握手，不生成运动，STOP后不自动消费启动授权。JogController统一_emit向UI与stdout JSON行发布状态和TX/RX；单设备线程、ResourceLease、发送前位置失效和短步/STOP不变。当前未因授权改变而更新任何硬件验收结论。

## 2026-10-31：独立键盘维护窗口

scripts/keyboard_stepper.py → demo.stepper_jog：Tk仅接收当前窗口键盘，JogController以固定不可变单步请求交给唯一设备线程；STOP事件优先，不积压移动队列。默认模拟不打开COM/不改正式账本。真实分支复用原编码/解析、ResourceLease和mark_unknown，首次发令前作废正式参考，成功也不恢复可信。失焦/取消/异常停止并锁定，人工重新启用后重新握手。没有改相机预览、工作台仅连接白名单、原执行链或固件。当前仅模拟/替身验证，[详情](../软件组/WASD维护点动.md)。

## 2026-10-30：真实设备只连接支路

用户批准新增 --connect-only，closed_loop_station 在原完整 Real/Mock 分支之前校验独立能力：指定 COM/相机，拒绝运动/泵武装、归零、位置账本覆盖及运动几何配置。WorkbenchRuntime 冻结 connection_only，并将任务分流到 demo/device_connection.run_connection_task；不构造 CleaningLoop、HardwareExecutor、Stage2SerialLink 或 STM32SerialController。

连接线程复用 COM ResourceLease 与 F103SerialSession，QueryOnlyConnection 只允许四项完整单行查询；相机仍由既有 CameraBroker 独占。Tk 主线程通过 connection_device / connection_capture 更新画面、状态和日志；后台和界面同时拒绝执行。串口保持到取消或关闭，关闭只释放传输、不发送 STOP/CLEAR/ARM，不建立位置零点。

保存独立 connection_* 目录及原图/Mask/识别叠加，不伪装为清洗 summary/Episode 或正式位置账本。原完整 Real 仍有运动/标定与人工授权要求，旧 Mock 路径保持。操作见 [工作台手册](../软件组/可视化工作台操作手册.md)。

## 当前交接：2026-10-13，三图显示支路

StandaloneCoveragePanel从同一CoverageDataset读取原RGB/完整Mask，独立绘制并按数据身份/画布尺寸缓存两张输入图；初始化、重算、无模型与缩放均不依赖current_plan。中央继续用原render_coverage。参数移至可滚动右侧，高级项可展开，底部播放/导出优先保留空间。

图层/强度只重绘，临时原图查看用于显示和导出快照，不覆盖普通偏好。Hub关闭重开保存普通Options，原worker/代次/源身份及五页事件路由保持。三图位于既有预览弹窗，未重排五页。[实现与验证](../软件组/覆盖预览三图同屏与导航验收_2026-10-13.md)。

## 当前交接：2026-10-13，P6 模拟预览接入工作台

新增demo/workbench_coverage：审核首次原图/该S完整Mask、人工矩形，以及CleaningLoop最大残片筛选前/复检的mask & measurement_domain→不可变Source/绑定→既有P1–P4→固定输入Toplevel→审核叠加/监控入口。设备线程只复制发布观察，参数和模拟Plan不进入执行器；on_coverage_input默认关闭且异常隔离。

Tk主线程持每目标initial/latest两份输入，整个工作台共用一个有界LatestCoverageWorker，跨弹窗generation单调且检查源/窗口身份。图层/播放只渲染；改变输入/直径/策略重算。关闭重开保留有效待提交参数，高DPI面板适配工作台尺度；无第二个mainloop或grab。

用户点击→后台完整P3导出/重放→独立binding最后发布。reporting/coverage_evidence有限资源哈希读档，不在动作/Tk/报告读档线程重做规划；可选问题与原质量证据隔离，旧报告兼容。清洗Loop仍选择最大残片作旧单点执行，预览保留全残留。[文件/线程与入口](../软件组/智能覆盖规划_P6.md)。

## 当前交接：2026-10-12，覆盖规划 P5

离线分析支路：`P3 CoverageArchive（完整原图/Mask/核/约束） → AnalysisSpec → coverage_analysis.analyze_coverage → CoverageAnalysis/Runs → coverage_analysis_report → input归档 + CSV/NPZ/科学PNG + 最后发布的JSON → 校验并完整重算`。纯分析无文件/UI/硬件依赖；报告使用Matplotlib Agg，不导入pyplot/Tk/串口/工作台。两个模块及测试归C，demo消费者与事件通信未改。

P2公共 `prepare_coverage_domain` 提供完整几何可行域、候选网格交集和可选保守核；P2与P5基线共用误差外扩/禁喷规则，避免复制两套私有安全定义。仅做该入口提取，15份冻结旧Plan、旧P3归档及212份受保护文件保持一致。

三个方法每run共享完整输入/核/约束/目标/起点/预算；中心按连通块，扫描复用旧点列但仅离线驻点模拟。提案保留审计、非法点不挪位；fixed严格保留原点（不可算也保留坐标），违规不排名；replan在新条件下调用原算法。基于nominal/conservative目标的差异是条件几何优化，非清除率或物理可靠性。耗时不进入稳定ID；文件资源限制和NPY预检先于解压分配。P6仍需工作台完整Mask适配与身份绑定。[字段/限制](../软件组/智能覆盖规划_P5.md)。

## 当前交接：2026-10-12，覆盖规划 P3/P4

离线支路增加：`CoverageDataset/Request → LatestCoverageWorker → 原P1/P2 CoveragePlan → coverage_visualization → StandaloneCoveragePanel`；导出支路 `coverage_archive → PNG + 原图 + 完整Mask/核/约束NPZ + JSON → 校验后原算法重算`。两份新 planning 模块归 C，两份独立 demo 模块归集成人；本轮没有改既有工作台或它的事件/执行器。

主线程独占Tk/PhotoImage/after，后台一份运行、一份可替换待处理、一份最新响应；调参立即清空旧结果并以generation双重检查，160ms防抖。运行中算法完成后丢弃过期结果，不宣称强制中断。导出抓取同一份不可变快照，异步编码不会拿后来参数替换先前图片。关闭取消全部Tk回调，后台不操作已销毁窗口。

图层/窗口变化只重绘；播放用精确核计算驻点前缀并集，完整Plan不变。部分播放保守率未知，完整计划复用P2结果。归档保存完整数据而非仅哈希，恢复显式非圆核也不替换成圆。所有输出不可执行且无硬件依赖。[接口与图示](../软件组/智能覆盖规划_P3_P4.md)。P6工作台完整目标适配尚未实施。

## 当前交接：2026-10-11，覆盖规划 P1/P2

新增 C 所有的离线支路：`coverage_model.FootprintProfile + PixelScale → build_kernel → FootprintKernel`；调用者冻结完整二值目标为 `coverage_planner.CoverageInput`，结合 `CoveragePolicy/Constraints → plan_coverage → CoveragePlan`；`coverage_metrics.evaluate_coverage` 输出只读预计覆盖、遗漏、重叠与可选保守覆盖 Mask。

此支路不导入 orchestration/serial/demo，不生成 ActionRequest，不修改旧规划类型或执行链；不改变 planning 包的旧导出。所有 CoveragePlan 固定 `executable=False`。圆盘直径改变只重建核/候选/规划/指标，输入与消费者结构不变。图像范围只是默认模拟域，未宣称物理边界。JSON 只提供结构和 Mask 哈希，完整归档/渲染在 P3。

本次未修改 `demo/`、Tk 事件协议及工作台 Mask 适配；后续由集成人在筛选前冻结完整原尺寸目标，避免只收到最大残片。当前旧执行选择和现有五页流程保留。接口和坐标约定见 [P1/P2 交接](../软件组/智能覆盖规划_P1_P2.md)。基线为 `fzh-branch@769abab6` 加本轮未提交模块。

## 当前交接：2026-10-10

新增主机链：`WorkbenchWindow`的复检四选项→`ConfirmationBroker.ask_choice`→`CleaningLoop._interactive_recheck`；rewash回新前帧/位置验算/新规划，retake仅新后帧，next保留结果并切目标，pause停止留档。物理动作继续使用布尔授权，不接受复洗字符串当True。

视觉层新增`roi_verification`固定ROI、背景位置/质量门、面积与重合图；`FrozenRoiSegmenter`冻结首次参数和排邻居测量域。位置层`begin_motion`→串口分段脉冲估计→`record_completed`；未完成重启未知。正式工作台/维护`ResourceLease`按COM与账本互斥，维护先作废参考。

记录`cycle_NNN.rechecks[]`保存每次后图/决定/验算，`stage_events.jsonl`保存全部阶段；UI只取轻量快照和最新实时帧。报告按数字读取所有轮次、验证全部ROI/图片哈希，末块认可+无档案问题才提供打印。长期无限复洗仍受磁盘/内存等有限资源约束，没有虚构无限存储能力。[本轮详细验收](../软件组/工作台复洗与位置管理验收_2026-10-10.md)。

> 以下保留此前有日期的说明和实验快照。与本节冲突的工作台、复洗、复检、位置和报告规则已被本节替代；历史数字不代表当前验收。

2026-10-09 当前新增链：`closed_loop_station` → 五页 `WorkbenchWindow/workbench_views` → `workbench_runtime`（主线程只收事件，相机线程独占VideoCapture，设备线程独占串口）→ `TaskModel` 全名单/审核/不可变锁定 → 原 `CleaningLoop/HardwareExecutor/serial` → 原 Episode + 补充 task_manifest/review_log → `result_evidence` → reporting。锁定只选已确认目标；不修改共享八对象，UI答复不是硬件命令。实际 MOVE 跳监控、结束跳结果；原记录自动保存、导出由用户选择。旧 StationPanel 和不加 workbench 的 Mock 保留，以下旧快照只代表当时版本。

核对日期：2026-10-05；基线 main `341224f`（PR #24 后），`feat/single-entry-cleaning-v1` worktree 的主机代码/说明改动尚未提交。固件未在此轮修改或重建，真实设备未操作。 目标见 [PROJECT](PROJECT.md)，接口见 [INTERFACES](INTERFACES.md)。

## 1. 目标系统与当前实现

目标数据流：

```text
真实前图 → Observation（图片与质量记录）
→ 污染 Mask/面积/中心 → StateEstimate（对世界的判断）
→ ActionRequest（动作申请）→ SafetyDecision（允许/拒绝/请人）
→ 确定性控制器 → ExecutionReceipt（设备回执）
→ 真实后图 → VerificationResult（效果判断）
→ STOP / RETRY / HUMAN → Episode（全过程档案）
```

旧单帧 Demo 保留以下三条运行链；新闭环入口另列在本节后半部分：

```text
图像分析链：文件 / USB → 质量 → local 等分割 → 测量 → 像素路径 → 保存
喷水主机链 MCV1：目标 + 固定喷头 → PUMP_IN_PLACE → 人工关卡 → MCV1 → 泵回执
运动链 Stage 2：像素路径 + 电机尺度 JSON + 人工零点
             → MotionRequest → 运动关卡 → 人确认/武装
             → HELLO/MOVEXY/READXY → 计数回执 + 位置账本
```

旧 stage2-move 使用 C 模块内的 MotionRequest，不走共享 ActionRequest/ExecutionReceipt。运动证据在 `stage2_intent.json`、`stage2_receipt.json`，Episode 中 `execution_receipt` 仍为空。完整合同化尚未实现，见 GAP-CTRL-02。

PR #24 最初的合成干跑入口是 `test/integration/test_closed_loop_dry_run.py`，不是 Demo：

```text
合成 Mask → TargetInstance 列表 → 测试里抄成 SequenceTarget
→ plan_sequence → F103SerialSession（先 MOVEXY，成功才 MCV1|PUMP）
→ verify_single_target → verify_area_change
```

`sequence_planner` 不导入 `TargetInstance`。Demo 的 `analyze` / `stage2-move` / `arm-pump` 仍各自独立。

### 新单入口闭环（本轮主机软件已接入）

```text
closed_loop_station CLI
→ CameraPreview/MockFrames：实物同一个窗口显示实时画面和第一次标注；空格只冻结新帧
→ FrozenSegmenter：锁定已有算法/参数/哈希 → B 提取和匹配工具
→ TargetLedger：第一次画面的 S 编号是本轮名单，按编号顺序逐块清洗；复检对不上也不漏下一块，之后不新开污渍
→ 同原图尺寸单目标 Mask → 原 plan_cleaning/path_preview/Stage2Dispatch
→ CycleGeometry：q_obs + d_target + 一次有符号偏移、整任务含回程预算
→ HardwareExecutor：去程、针头重合、短喷、回程各自在同一个窗口确认；重合确认前不发 PUMP
→ 同一 F103SerialSession：只读探测、足量 MOVEXY、确认后的 MCV1 默认 500 ms 短喷、再确认的 RETURN
→ 回原位后再确认 → 原观察位新后图 → 相同分割策略 → 原 verify_single_target
→ 同一个窗口显示复检数字后再确认，才结束这一块并抓下一块 / 有限新帧 RETRY 也要确认 / HUMAN / ERROR
```

V1 只执行 CENTER_POINT，RASTER_SCAN 交 HUMAN。新入口不更改共享 contracts/ports、固件或算法；运动仍在局部请求/回执侧文件中，Episode 存真实泵回执及前后观测。STATUS/READXY/DONE 都不能替代电气、绝对位置或清洗效果验收。

## 2. 实际目录及责任

| 所有者 | 目录 / 主要文件 | 实际职责 |
|---|---|---|
| A | `microcleaning/data_learning/usb_camera.py`、`replay_camera.py` | 真实抓帧或读文件，生成 Observation |
| A | `image_quality.py`、`inspect_images.py`、`metadata_builder.py`、`dataset_manifest.py`、`data_audit.py` | 质量、来源登记、哈希、重复/损坏检查 |
| A | `annotation_tools.py`、`mask_evaluation.py`、`eval_split.py` | 人工 JSON 转 Mask、对照评价、冻结划分 |
| A | `train_entry.py`、`review_round.py` | 当前 OpenCV 调参工作流；不是网络训练 |
| B | `microcleaning/vision/local_contrast_baseline.py`、`hsv_baseline.py`、`otsu_baseline.py`、`exg_baseline.py` | 基线分割；local 为 Demo 默认，ExG/ExR 为颜色对照 |
| B | `contamination.py`、`state_estimator.py`、`verification.py`、`target_instance.py`、`scale_measure.py` | 测量、状态、整图面积复检、单目标复检、离线尺度 |
| C | `control_system/planning/` | 小区域中心点、大区域往复扫描、分块访问；`sequence_planner.py` 只排下一块洗谁；坐标与脉冲预览 |
| C | `control_system/safety/` | 固定规则动作申请、泵治理器、运动关卡 |
| C | `control_system/serial/` | FakeSerial、MCV1 泵适配器、Stage 2 双轴协议与发送器；`f103_session.py` 让两者顺序共用一条串口 |
| C | `control_system/replay/` | Mock、软件回放、Episode 持久化 |
| 集成 | `demo/demo_pipeline.py` 兼容导出；cli/single_frame/image_ops/motion_mode/pump_mode/reporting/camera_preview | 原大文件机械拆分，旧单帧 API/命令保留 |
| 集成 / C | `demo/closed_loop_station.py`、`control_system/orchestration/`、`planning/stage2_geometry.py` | 薄入口 + CleaningLoop + HardwareExecutor + TargetLedger；接入已有视觉、规划、安全和串口 |
| H1 | `firmware/STM32F103C8T6/pump/` | 泵输出及测试 |
| H2 | `firmware/STM32F103C8T6/motion/` | XY脉冲、名义针头偏移及测试 |
| 公共 | `firmware/STM32F103C8T6/common/main.c`、`board/` | 唯一联合入口、读按钮、时钟/中断、输出 |
| 公共 | `firmware/STM32F103C8T6/common/safety/`、`serial/` | 复用原控制核心与MCV1，当前main实际调用 |
| 公共 | `firmware/STM32F103C8T6/common/keil/`、`compat/stage1/` | 两份可构建工程，旧入口兼容保留；不等于烧录 |

镜像测试在 `test/data_learning/`、`test/vision/`、`test/control_system/{planning,safety,serial,replay}/` 及 Demo 测试。不要恢复旧 control_system 扁平路径或已删除的 `legacy/`。

## 3. 入口决定权限

| 入口 / 模式 | 输入 | 输出 | 真实动作 |
|---|---|---|---|
| `main.py` | 内置合成数据 | Mock Episode | 无 |
| `demo.closed_loop_station --mock`（默认） | 合成原图/串口替身 | 多轮复检、执行回执、完整运行目录 | 无；Mock 独立位置账本 |
| `demo.closed_loop_station --real` | 人指定相机/COM/电机标定/工作坐标/偏移 | 同一个窗口抓图、确认、去程/重合后 500 ms 短喷/回程/后图 | 喷水要两个武装参数，并且重合确认之后才发 PUMP；第一次画面的标注是污渍名单 |
| Demo `analyze` / `camera-analyze` | 文件或 USB 图 | Mask、测量、路径、summary/Episode | 无；加 `--stage2-xy` 也只保存命令预览 |
| Demo `simulate` | 图像 + 模拟条件 | FakeSerial 回执与模拟后状态 | 无；后图变化由模拟产生 |
| Demo `ping-only` | 图像来源 + 人指定的泵协议端口 | PING/STATUS | 不发 PUMP/MOVEXY；探测须与匹配固件配套 |
| Demo `arm-pump` | 图像、固定喷头申请、人工确认 | ActionRequest、审批、泵回执 | controller=stm32 且确认/武装条件满足时可发 PUMP |
| Demo `stage2-move` | 图像、尺度 JSON、已知位置、人指定端口 | 运动申请、审批、意图和发送回执 | 人确认 + `--arm-stage2-xy` 后可发 MOVEXY |
| 旧 Demo `--live` 预览 | 指定 USB 视频设备 | 冻结帧分析、可视化 | 默认无；显式武装泵模式有受限短喷；不发 Stage 2 |

正常分析程序可立即跑，不需要硬件组先把泵装好：

```powershell
cd "D:\大创\3d\MicroCleaningVision"
.\.venv\Scripts\python.exe -m demo.demo_pipeline --input data\raw_images\public\public_001.jpg --mode analyze --stage2-xy --no-tuned-policy
```

这是离线命令，不代表现场实验已做。其它实际操作和硬件授权命令集中在[当前总流程](../总流程说明/团队总流程与输入输出.md)。

## 4. 坐标怎样流动

1. B 输出 `(x_px,y_px)`：x 是列、y 是行，原点通常在图像左上，y 向下。
2. 清洗几何规则输出 `image_px` 路线。点落在 Mask 内，不等于连接点的整段实际运动都覆盖污染。
3. 一般路径预览用 `assumed_work_mm`；默认 `0.01 mm/px` 只是占位。
4. Stage 2 加载电机位移 JSON，用画面中心或 `nozzle_px` 作起点；尺度由步数/图像位移推算，真实毫米仍依赖假定导程。
5. Stage 2 配置按 1600 步/圈和 5 mm/圈得到 320 步/mm；一般预览还有自己的通用默认值，不能混用它的 400 步/mm 文本去验收 Stage 2。
6. 位置账本记相对人工零点的脉冲。断电、丢步、滑移会使它失真；`--stage2-set-zero` 只重记数字，设备不会自动回零。

尺度、轴方向、原点、旋转、喷头偏移是不同问题。一个 mm/px 数字不能同时证明它们。

## 5. 运动执行与错误传播

Demo 先规划，缺标定、标定带警告或位置未知时拒发。主机不再按整份名单的步数合计拦住，也不再按人工零点两侧的步数边界拦住。去程和回程不相加。一条 MOVEXY 仍不能超过固件报文的 20000 步。全部满足仍先给 HUMAN；人在场输入 YES 后才获得短时一次性 ALLOW，发送器核对内容摘要与武装状态再打开 COM。

协议先确认 `STEP_OK v0.3`，按段发送 MOVEXY，轮询 READXY，两轴都停且每个非零轴已发计数等于申请才发下一段。两轴频率相同、步数不同，较短轴先停；**没有按比例插补斜线**。对角路线的图上预览和真实轨迹可能不同，应实测。

发送中途异常会尝试 STOP，并记录已完成、在途指令和回复；位置账本变为未知。STOP 回复也只是协议证据，不代表独立物理断电或位置反馈。

## 6. 明确的架构缺口

| 缺口 | 具体事实 | 下一步位置 |
|---|---|---|
| GAP-CTRL-01 | `scripts/center_object.py` 默认 COM5，直接 serial 写 MOVEXY；标定脚本也直接发运动。二者不经过 Demo motion_gate | ROADMAP：先说明调试入口，再由 C/硬件组提统一关卡方案 |
| GAP-CTRL-02 | Stage 2 运动是局部合同和侧文件；共享 Episode 不能独立容纳完整运动回执 | INTERFACES：合同债务；变更需提案，不能塞成喷射 ActionRequest |
| GAP-VERIFY-01 | 面积复检依赖调用者给 `images_comparable`；没有真实配准验收和自动损伤检测 | B 用真实前后图验证可比性 |
| GAP-INTEGRATION-01 | 新入口已接持续会话、单一偏移、回原观察位、后图与多目标；实物装配/烧录/坐标/效果未验收 | H1/H2 实测接线/偏移，A/B 可比图，C 一轮现场证据；不宣称 E3 |
| GAP-DATA-01 | 旧样本来源未知，正式同条件 U500 数据及现场证据未完整共享 | A 建采集批次与证据包 |

本系统当前是确定性软件流程，不是多 Agent 自动控制机器人。研发 Agent 可审计、实现和评审；本次没有增加 Agent Graph 运行代码，也没有授予物理执行权。

## 7. 此前固件连接及其边界（历史离线阶段）

~~~text
common/main.c
├─ service_safety → 读 PB2/PB3/毫秒 → MCV1 + 原 safety/control_core
│                  → apply_safe_outputs → pump_on/off
│                  → E_STOP / FAULT 时 sm_stop
├─ MOVEXY → motion/sm_start_xy → TIM2/TIM3 实际中断转发
├─ TO_NEEDLE / TO_SCOPE → sm_start_scope_offset → 同一 sm_start_xy
└─ STOP / MCV1 STOP → 两轴停止 + 关泵 + 对应回执
~~~

PUMP ON 固定 300 ms，重复不延期；MCV1有限时ACK/DONE。PB2 改为常闭接地/上拉假设，断线高锁存停止；实物未核对，未插触点会阻止动作。PB3 释放 JTAG 保留 SWD，默认 ARM 按钮非强制。

名义TO偏移继承24mm/7680Y脉冲，不是标定或回零；PC正式Stage2发送器仍不调用它，且现有1600步预算不能直接容纳。新入口已采用单一有符号标定接口；实测值仍缺，不让主机与固件各加一次。

五组当前C、七组旧兼容、工程路径和两套Keil编译证明代码能连接。主机旧独立脚本授权/尝试耗尽/补关等债务仍保留，A/B/C 源码未在该固件整理阶段修改；本次主机集成的新增/修改见上文。详见 [本次验收](../硬件组/结构整理与验收记录_2026-10-05.md)。
