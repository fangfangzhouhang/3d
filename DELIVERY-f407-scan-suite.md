# F407 授权握手与 XY 扫描全图施工记录

2026-12-03 | 第一部分 · F407 授权握手

## 基线与现场

- 原单为桌面《大创-实机运动与扫描全图合并施工单-20261203.md》。文件 SHA-256 为 `5bd63a4a7748782e2981482c04c43c456a39ca81964534b390cbd5eb098b6f58`。
- 从 `D:\大创\3d` 的 `origin` fetch 后，`origin/main` 实际为 `f8251df7589cb075e3144b3bb68f1d98cce51f14`，与原单一致。
- 从该提交建立唯一施工分支 `feat/f407-arm-scan-suite`，工作树为 `D:\ShareCache\孙佳俊\wt-f407-arm-scan-suite`。原检出是含未跟踪实验文件的 `exp/finetune-pipeline`，因此使用独立工作树。
- 本轮使用串口替身和软件测试。无设备操作、烧录、部署或合并。
- 本轮补读桌面主单 v2 与《大创-实机全流程增补单-20261203.md》。v2 主单 SHA-256 为 `29a58abe37ab65bc0fc2b58dec0baf2f89b4c488dd6ffc105b618080c99f52fc`，增补单 SHA-256 为 `28b2f2891e2a87c58b66b3813e594f909cd5120c23c14eaeef1620cace2af2d1`，后者与附件一致。
- v2 在点动和扫描之间增加实机微调。增补单将目标处理位自动对焦和运行归档列为第四、第五部分，并要求已有第一部分提交后的点动耐久补强单列提交。喷洗和复检使用模拟证据，逐格扫描期间的对焦钩子仍默认关闭。

## 第一部分 · 协议定案

以下为指定基线的仓内源码和固件测试断言。部署板的串口观察来自施工单 §1.1，本轮未进行实机复测。F407 正式接入契约见 [Host Integration Contract RC2](MicroCleaningVision/firmware/protocol/F407/Host_Integration_Contract_v1.0.0-rc2.md#L13)。

| 施工单动作 | 基线核对结果 |
| --- | --- |
| `HELLO` | 两种板都可返回 `STEP_OK v0.3`，因此它只能确认线协议版本。 [F407 分发器第 299 行](MicroCleaningVision/firmware/STM32F407ZGT6/USER/protocol/command_dispatch.c#L299) · [F103 联合入口第 180 行](MicroCleaningVision/firmware/STM32F103C8T6/common/main.c#L180) |
| `ARM` | F407 正常返回 `ARMED`，故障与 Boot ID 不可用分别拒绝。有效授权供一个成功启动的运动事务使用，未使用的授权可过期。 [分发器第 316–324 行](MicroCleaningVision/firmware/STM32F407ZGT6/USER/protocol/command_dispatch.c#L316) · [安全状态机第 56–80 行](MicroCleaningVision/firmware/STM32F407ZGT6/USER/safety/safety.c#L56) |
| `ERR: ARM_REJECTED` | 现有许可和上一笔运动执行中都会产生同一个回复。仓内固件测试分别断言两个分支，主机不能仅凭此行证明存在可用授权。 [固件测试第 134–151 行](MicroCleaningVision/firmware/STM32F407ZGT6/Tests/protocol/test_protocol.c#L134) |
| 无授权 `MOVEXY` / `PULSEZ` | F407 在运动分发前检查许可，未授权路径映射为 `ERR: ARM_REQUIRED`。 [运动分发第 220 行](MicroCleaningVision/firmware/STM32F407ZGT6/USER/protocol/command_dispatch.c#L220) · [错误映射第 24 行](MicroCleaningVision/firmware/STM32F407ZGT6/USER/protocol/protocol_compat.c#L24) |
| `MOVEXY` / `READXY` | `STEP2_START` 与 `STEP2` 的字段兼容。两轴一起启动时共用一个许可。READXY 是本笔脉冲回读。 [分发器第 235–248 行](MicroCleaningVision/firmware/STM32F407ZGT6/USER/protocol/command_dispatch.c#L235) · [分发器第 278–285 行](MicroCleaningVision/firmware/STM32F407ZGT6/USER/protocol/command_dispatch.c#L278) |
| `PULSEZ UP` / `READZ` | `STEPZ_START` 以及 `Z UP=… DOWN=… SENT=… BUSY=…` 兼容现有解析。 [分发器第 251–273 行](MicroCleaningVision/firmware/STM32F407ZGT6/USER/protocol/command_dispatch.c#L251) |
| `PULSEZ DOWN` | 下限位不可用时返回 `ERR: Z_LIMIT`。固件测试在被拒绝的 DOWN 紧接着发 UP，期间没有第二次 ARM，UP 仍启动。因此被拒绝的一行可以保留先前的授权。现有主机的 Z_LIMIT 接口含义为 `firmware_rejected`。 [固件测试第 546–550 行](MicroCleaningVision/firmware/STM32F407ZGT6/Tests/protocol/test_protocol.c#L546) · [主机 Z 执行器第 587 行](MicroCleaningVision/microcleaning/control_system/orchestration/hardware_executor.py#L587) |
| `DISARM` / `STOP` | 不依赖新的 ARM。正常路径回复 `DISARMED` / `STEP_STOPPED`。故障路径可回复 `ERR: FAULT`。 [分发器第 173–197 行](MicroCleaningVision/firmware/STM32F407ZGT6/USER/protocol/command_dispatch.c#L173) |

### 触发停点③的证据

施工单 P1-S1 要求先发送裸 `ARM`，再从回包识别旧固件并兼容。F103 联合固件除了返回相同的 HELLO，还会识别 `ARM`，并把 `FW_CMD_ARM` 交给 `pump_controller.core`。泵状态机可直接进入 `FW_STATE_ARMED`，或在启用实体按钮时进入 `FW_STATE_ARM_PENDING`。这条命令本身不会开泵，但改变了后续泵命令的许可状态。在收到 `ARMED` 或 `ARM_PENDING` 之前，固件就可能已发生状态转换，按回包判断无法消除这一变化。仓内 F103 对照脚本也把 ARM 与后续运动分开验证，F103 运动不会像 F407 一样消费授权。 [F103 分发器第 283–290 行](MicroCleaningVision/firmware/STM32F103C8T6/common/main.c#L283) · [F103 安全状态机第 180–206 行](MicroCleaningVision/firmware/STM32F103C8T6/common/safety/control_core.c#L180) · [默认配置第 8 行](MicroCleaningVision/firmware/STM32F103C8T6/common/safety/fw_types.h#L8) · [F103 对照第 71–75 行](MicroCleaningVision/firmware/STM32F407ZGT6/Tests/protocol/check-f103-wire.py#L71)

原单对 `ARM_REJECTED` 的放行用例同样需要补条件。比如 F407 处于 `EXECUTING` 时，回复与已持有未消费许可完全相同。将所有这类回复作为成功，与硬拒绝时零运动字节的验收条件冲突。只在替身里把 `ARM_REJECTED` 保留给「已经持有授权」会漏掉仓内固件已经覆盖的反例。 [F407 安全状态机第 209–222 行](MicroCleaningVision/firmware/STM32F407ZGT6/USER/safety/safety.c#L209) · [F407 固件测试第 140–146 行](MicroCleaningVision/firmware/STM32F407ZGT6/Tests/protocol/test_protocol.c#L140)

### 负责人批准的 P1-S1 修订

1. 负责人批准先识别、后 ARM。每次连接通过 HELLO 后先查询 `MCV1|INFO`。校验 F407 3.3.3、有效 Boot ID 和生产版 `ARM1` 能力。仅在 INFO 明确不受支持且 `MCV1|STATUS` 匹配 F103 的旧格式时继续旧流程，F103 零 ARM。身份未知或回复异常在发运动前终止。Stage 2 仅额外放行上述两条精确的只读报文。 [RC2 契约第 15 行](MicroCleaningVision/firmware/protocol/F407/Host_Integration_Contract_v1.0.0-rc2.md#L15) · [Stage 2 串口层](MicroCleaningVision/microcleaning/control_system/serial/stage2_link.py#L194)
2. F407 已通过既有运动关卡且链路本地 armed 后，逐段发送一次 `ARM`。`ARMED` 直接继续。`ARM_REJECTED` 仅在同连接状态证明 `SAFETY=AUTHORIZED` 且没有锁存故障时继续。其他拒绝、状态或无效回包保持零运动字节。STOP 沿原写锁、同连接和有界读取执行，识别并排空在途 ARM 回复。 [只读状态格式第 47 行](MicroCleaningVision/firmware/STM32F407ZGT6/USER/protocol/protocol_compat.c#L47)

### 串口替身与桥接验收

P1-S2 至 P1-S5 采用 FakeF407，复用真实桥的点动入口、确认、运动关卡和执行器。协议和端到端专项共 10 项通过。测试保留每次序列以及 Z 下拒绝的回执。 [替身](MicroCleaningVision/test/fake_f407.py) · [验收用例](MicroCleaningVision/test/test_f407_arm.py)

| 动作 | 请求脉冲 | 账本增量 | 回执 |
| --- | ---: | ---: | --- |
| X 正向 | +32 | +32 | 成功 |
| X 反向 | −16 | −16 | 成功 |
| Y 正向 | +24 | +24 | 成功 |
| Y 反向 | −12 | −12 | 成功 |
| Z 向上 | +100 | +100 | 成功 |
| Z 向下 | −25 | 0 | `Z_LIMIT`，`firmware_rejected=true` |

累计账本为 X 16、Y 12、Z 100，完成序列为 5。多段 XY 每段各一次 ARM。重复 ARM 先查状态，执行中及其他拒绝返回零运动字节。既有 STOP 在 ARM 等待期间仍走原连接。

本部分校验每次连线的固件身份和有效 Boot ID。跨连接的固件重启追踪与位置重建属于 RC2 完整上位机适配。联机位移和物理停止由台架验证。

第一部分定版提交为 `319adae2ca377c0af5594aa66159609f6fcbc78c`。使用独占临时目录执行全量 Python，915 项、396 个子测试通过，进程退出码 0。该次回归只对应第一部分源码。原基线、Node 观察和具体命令见 [测试日志](DELIVERY-f407-scan-suite.testlog.txt)。

### 增补 · 持续武装 20+5 笔

补强提交 `e6a6de867b6b00ba6dbe1c63ec1ce92196b8a7ed`。软件替身经真实桥共 25 笔，每笔均核对固件 ARM、脉冲回执、位置账本和记录序号。首轮 20/20，含 4 笔 Z 向上，轮末 XYZ 为 0、0、100 步。解武装、确认人工归零及新参考点后，第二轮 5/5，轮末为 0、0、15 步。未武装和等待归零确认阶段均无串口写入。 [增补用例](MicroCleaningVision/test/test_f407_arm_supplement.py)

## 第二部分 · 人工微调现状定位

| 检查项 | v2 基线现状 |
| --- | --- |
| 微调入口 | 工作台位置卡发送 `adjust.enter`，对位和确认由 `adjust.js` 渲染。 [工作台入口](MicroCleaningVision/webui/pages.js#L19) · [微调控件](MicroCleaningVision/webui/adjust.js#L40) |
| Real 禁用来源 | `Bridge.submit` 在 real 模式统一拒绝 `adjust.*`，实际错误为 `REAL_JOG_ONLY`。Z 另有桥侧 `Z_INDEPENDENT_JOG_ONLY`，并固定走主账本点动接收端。 [桥模式检查](MicroCleaningVision/demo/web_bridge.py#L1629) · [Z 点动入口](MicroCleaningVision/demo/web_bridge.py#L965) |
| Mock 路线 | `_adjust_enter` 复制主账本进入临时账本，建立 `JogController` 并注入 Mock 串口。逐步用 `JogIntent` 移动，显式确认后发布已完成临时账本。 [进入和复制账本](MicroCleaningVision/demo/web_bridge.py#L683) · [确认提交](MicroCleaningVision/demo/web_bridge.py#L777) |
| 单位及上限 | XY 为 320 步/mm，Z 为标称 1000 步/mm。单次运动使用正整数脉冲，固件上限 20000 步。Z 账本范围 0–20000 步，普通请求整条拒绝越界。独立旋钮原规则在账本边界可裁至已有范围。 [意图定义](MicroCleaningVision/demo/jog_panel.py#L36) · [XY 检查](MicroCleaningVision/demo/manual_jog.py#L237) · [Z 检查](MicroCleaningVision/demo/manual_jog.py#L316) |
| STOP 与下行限位 | STOP 停活动接收端并使主账本和微调账本失效。F407 对实际下行是否允许仍由下限位安装和触发状态决定，固件的 `Z_LIMIT` 回执原样返回。 [STOP](MicroCleaningVision/demo/web_bridge.py#L1569) · [下限位检查](MicroCleaningVision/firmware/STM32F407ZGT6/USER/motion/motion.c#L130) |

Real 微调现沿用点动的桥意图、既有控制器、人工确认和 F407 执行器。工作台内提供 XYZ 六向点动，XY 按钮为 32 步，Z 为 10 步。微调期间展示临时 XYZ 账本和实际回执，确认修正后写主账本，并把脉冲、计划拒绝和目标编号一起记录。反向撤销被 `Z_LIMIT` 拒绝时，页面保留实际已确认的偏移，并提供显式提交。数据来源记为固件脉冲账本，独立物理位移未复测。

FakeF407 的 T1 微调通过 X、Y 正反与 Z 向上，确认后净位移为 `(32, 24, 80)`。Z 向下 25 步限位拒绝后坐标、参考点、账本序号均不变。另一个场景的 Z +45 步在反向受限后仍能提交。Mock 微调的 10 组页面状态 HTML 逐字节一致。喷洗、复检和结果生成的原处理方法 AST 与第一部分一致。 [实机替身验收](MicroCleaningVision/test/test_real_adjust.py) · [同页微调控件](MicroCleaningVision/webui/adjust.js)

## 第三部分 · 现状定位

在第一部分提交 `319adae2ca377c0af5594aa66159609f6fcbc78c` 上完成原主单的扫描与数据采集只读核对。v2 将这部分改为 P3-S0，保留缺少 B1 开组面板即触发停点④的条件。

| 入口 | 指定基线上的实际行为 |
| --- | --- |
| 主流程扫描 | `detect` 和 `rescan` 走 `_launch(_detect)`。先清空旧全图并进入 `scanning`，再登记写死的 T1–T5，生成 SVG 示意图并转入 `review`。基线 real 与 Mock 都走这条脚本。 [动作入口第 1723 行](MicroCleaningVision/demo/web_bridge.py#L1723) · [扫描状态第 1181 行](MicroCleaningVision/demo/web_bridge.py#L1181) · [合成图与审核第 1200 行](MicroCleaningVision/demo/web_bridge.py#L1200) |
| 单张拍照存证 | 实时相机页的 `camera.capture` 取已发布预览，生成 `camera-时间-随机值.png` 或 `mock-时间-随机值.png`，后台按照片文件名复制。 [拍照按钮第 40 行](MicroCleaningVision/webui/live-view.js#L40) · [保存第 1465 行](MicroCleaningVision/demo/web_bridge.py#L1465) · [后台归档第 151 行](MicroCleaningVision/demo/capture_store.py#L151) |
| 结果页上传 | 完成处理后用 `RunPackageStore.create(report, sources)` 生成结果包，上传组件绑定该报告的 `run_id`。基线此处没有开组输入、组照片或关组发布。 [结果打包第 1316 行](MicroCleaningVision/demo/web_bridge.py#L1316) · [结果页第 100 行](MicroCleaningVision/webui/pages.js#L100) · [上传控件第 24 行](MicroCleaningVision/webui/dataset-upload.js#L24) |
| 既有人工补标 | 前端现有圆、矩形、椭圆、多边形、自由描边和改点。三角形可用三个顶点表达，正方形归在矩形工具。桥在 `review` 调用 `annotation_fields`，按 `range_mm` 与图像原始像素宽高转换质心和面积。 [形状工具第 6 行](MicroCleaningVision/webui/annotation.js#L6) · [桥入口第 1115 行](MicroCleaningVision/demo/web_bridge.py#L1115) · [中心与面积换算第 125 行](MicroCleaningVision/webui/shape_bridge.py#L125) |

### 停点④

对 `f8251df` 的 Git 树执行 `git cat-file -e`，确认 `MicroCleaningVision/demo/dataset_capture.py` 和 `MicroCleaningVision/webui/dataset-capture-panel.js` 均不存在。基线桥也没有 `dataset.open`、`dataset.capture` 和 `dataset.close`。现有单张拍照和报告上传是不同入口，不能用作施工单 C 项的开组面板。

原 B1 提交 `68e1e3200434e598d80eb3892a7b8cc5baefde1d` 包含上述两文件。面板第 57 行有开组提交按钮，第 71 行发送 `dataset.open`，该提交的 `demo/web_bridge.py` 第 1663 行接入开组、拍照和关组。既有 B1 工作树仍为 `feat/dataset-capture-mode@a281dc417c1b0f3e485e2b5ce0e9672ce237d926`。

负责人已明确批准从原 B1 移植采集链，并复用 `a281dc4` 的冻结对焦执行器。两者分别进入第三、第四部分，沿用主单 v2 的基线与分支。

### 扫描与采集实现

真实扫描的首格中心取当前已确认参考位置。按蛇形逐格计算绝对脉冲目标，候选位移仍由现有 JogIntent、人工确认、ARM 和脉冲回执链执行。扫描工作台同屏显示武装、相机、灯光和进度。默认轴号映射采用 X 向右、Y 向上与图像 Y 向下的约定，可通过 `scan.x_direction`、`scan.y_direction` 校核换向。预览流最长边仍为 1024，真实逐格采拍使用 SDK 所属线程刷新的原分辨率帧。完整全图、原格文件和 manifest 保存在 `scans/<扫描编号>/`。浏览器读取缩小的同源全图，补标按原图像素尺寸换算。

| 软件替身验收 | 观测 |
| --- | --- |
| 3×3 mm 蛇形 | 5 列×7 行，35 格。12,964×11,973 px，五个合成标记最大质心误差 0.000 px。 |
| 5×5 mm 蛇形 | 8 列×11 行，88 格。20,377×18,576 px，合成拼接 25.19 秒，Python 进程峰值工作集 82.12 MiB。 |
| 缺格与停止 | 缺格无覆盖的像素透明，邻格已观察覆盖按原像素融合。STOP 保留已拍全图和各格缺失原因。 |
| 审核 | 真拼图路径以空清单进入审核，同一形状编辑器补入多边形和矩形。两者的位置误差均在 0.05 mm 阈值内，纳入及排除通过。 |

Mock 普通界面保留脚本工作例和旧无参数意图。显式范围的 Mock 扫描使用同一蛇形执行器和合成大地，接上相同的形状审核。real 路径无 T1–T5 预置，原默认识别器返回空表。 [拼接算法](MicroCleaningVision/demo/xy_scan.py) · [模拟扫描清单样例](MicroCleaningVision/webui/docs/scan-manifest.mock.example.json) · [扫描与审核验收](MicroCleaningVision/test/test_scan_workflow.py)

B1 仍按本机采集、关组后整组发布。类别必选，值为「已固化的标准件」或「未固化」，游戏本端组目录下分别使用 `cured_standard` 和 `uncured`。样本原分类落进组清单。零件、设备、设置编号均可省略。三个编号都省略时照片 `mock-<时间>-<标识>.png`、同名侧车和 `group.json` 沿用原字节命名。有值时按字段顺序前缀，例如 `part-P1__device-D2__setup-S3__group.json`。历史目录保持原平铺结构。三种开组组合、往返完整 SHA、历史组和共享恢复用本机临时目录验收。 [采集命名与分类](MicroCleaningVision/demo/dataset_capture.py) · [归档测试](MicroCleaningVision/test/test_capture_categories.py)

## 第四部分 · 目标位自动对焦

`f8251df` 仅有焦距标定组件 `microcleaning/data_learning/focus_calibration.py`。主流程需要的 `demo/autofocus.py`、`demo/autofocus_bridge.py` 和 `demo/autofocus_defaults.json` 位于队友分支的 `a281dc417c1b0f3e485e2b5ce0e9672ce237d926`。原接口为 `run_focus(FrameSource, FocusConfig, cancelled=...)`，使用按绝对 Z 位置移动与取灰度帧的适配器，结果记录选定焦面及成功或失败原因。

已知配置下，下限位缺失会令现役 F407 拒绝 `PULSEZ DOWN`。默认对焦窗口从当前 Z 两侧取样，并含同向逼近的重新定位。因此软件替身上的双向焦栈通过不能证明此配置上的真实对焦可以完成。真实配置触发拒绝时必须保持错误状态，后续由台架确认实际双向条件。

负责人批准后，定版评分程序和默认配置逐字节移植。桥按原图坐标把纳入目标换算成台面脉冲，沿原点动链确认 XY 到位后才取 Z 焦栈。灯光和曝光用操作者当前设定，焦栈中途发现改动即记录失败。每个目标有独立尝试状态、停止原因、采样和焦面记录。焦面字段 `Z_focus` 单位为 µm，来自受控 Z 脉冲账本，未完成时为空。当前相机与 Z 搜索窗的准备状态由同一工作台展示。

原算法回放 21 项通过。目标级 Mock 桥验收先确认 XY 到达 `(252, -225)` 步，再沿既有 Z 路径选焦，最终账本与 `Z_focus` 一致。Real 桥替身在 XY 到位后对第一次 Z 下行返回 `Z_LIMIT`，目标仍在审核台，Z 账本保持 300 步，焦面为空。独立适配器合成焦栈从 400 µm 选到 415 µm。这是软件样本结果。 [冻结算法](MicroCleaningVision/demo/autofocus.py) · [桥接适配](MicroCleaningVision/demo/workflow_focus.py) · [目标位验收](MicroCleaningVision/test/test_workflow_focus.py)

工作台保留扫描全图、审核、对焦准备项、粗调及微调入口。人工改图导致目标中心移动时，原焦面失效。在审核中相机断开可以从当前工作台发起重新取流，全图与标注保留。

第四部分定版提交为 `e3adff3`。22 项前端契约断言与 6 项 Edge 交互检查通过，1024×600 和 1280×720 均未出现横向溢出。Edge 注入的是 Real 形状的桥状态，用于验证同页交互。 [验收日志](DELIVERY-f407-scan-suite.testlog.txt)

## 第五部分 · 一次运行的报告和归档

P5-S0 核对发现，旧 Mock 流程在 `recheck.finish` 中用 `RunPackageStore` 生成 ZIP，由结果页独立操作上传。B1 照片和组采集使用 `CaptureStore`，把本机文件复制到 `kiosk.local.json` 的 `archive_dir` 指向的共享，失败时后台重试。新报告沿用 B1 的文件系统共享和校验方式。报告目标根目录独立配置，避免把报告放入 B1 的照片分类。 [旧上传](MicroCleaningVision/demo/run_package.py) · [B1 共享发布](MicroCleaningVision/demo/capture_store.py) · [运行归档](MicroCleaningVision/demo/workflow_archive.py)

### 操作顺序

Real 入口为项目目录下的 `python -m demo.web_bridge --real --config tools/kiosk/kiosk.json`，使用部署机本地 `serial_port` 和相机、灯控配置。现有自启 launcher 默认运行 Mock。Mock 工作台可通过「MOCK 全流程」选用 3×3 mm 或 5×5 mm 扫描来演练七步。实机部署配置和上电检查由现场负责人安排。

1. 在工作台确认相机实时帧，人工调整照明，人工建立参考点。选择 3×3 mm 或 5×5 mm，按现有持续武装和逐段确认完成扫描。
2. 在同页全图上画出待清洗点，按实际需要纳入或排除。图像放大和缩小不改变标注使用的原图坐标。
3. 选中一个已纳入目标。核对相机、Z 窗和武装状态，点击「移到目标并对焦」。等 XY 到位及 Z 采样完成后查看 `Z_focus`。需要时先用同页点动粗调 Z。
4. 在同页进入该目标的 XY/Z 微调，确认需要的偏移。无需修正时退出微调即可留下检查记录。切换到其他待处理目标后，依次完成其对焦和微调检查。
5. 确认「模拟喷洗 + 复检」。两个动作都显示 `MOCK`。复检在扫描原坐标上标记模拟判定，原始拼图保持为报告的扫描证据。
6. 模拟复检结束自动生成 HTML 与 JSON。设备条件不足、中途停止，也可在扫描产物保存后选「结束并生成报告」。报告注明未完成的环节。生成失败会保留运行结束状态和错误，并可重试。
7. 在同页打开本机 HTML 或 JSON，并核对游戏本归档状态。只有共享副本整夹哈希核验通过后才显示已同步。

### 保存与部署配置

| 项目 | 行为 |
| --- | --- |
| 本地运行目录 | `--output-root` 下的 `workflow-runs/<运行编号>/`，Web Kiosk 默认为 `MicroCleaningVision/output/web_kiosk/workflow-runs/`。运行编号与扫描编号相同。 |
| 每份报告 | `report.html` 供操作员阅读，`report.json` 记录形状、坐标、面积、纳入状态、焦面及焦栈、微调、模拟喷洗和复检。原生 `panorama.png`、同源预览、`scan_manifest.json` 及清单引用的原格随包保存。`sha256.json` 提供载荷哈希。 |
| 游戏本目录 | 游戏本上的正式目标为 `D:\ArkData\大创\实测数据\<运行编号>\`。由 Muse 先准备共享和目录。微型电脑的 `MicroCleaningVision/tools/kiosk/kiosk.local.json` 用 `run_archive_dir` 填写映射到该目录的 SMB UNC 绝对路径。已有 `archive_dir` 继续接收 B1 照片。 |
| 状态回读 | 工作台显示本地链接及已同步、待同步或同步失败。桥运行时也可通过 `127.0.0.1` 上 `/workflow-runs/<运行编号>/status.json` 回读。`workflow-runs/.sync/` 保留同步错误记录，重启后按本机报告重新建立队列。 |
| 共享恢复 | 先复制到游戏本同级暂存目录并核对 SHA-256，再原子发布整夹。对于已存在的同名目录，先核对其文件名和哈希。不可达时待同步，可达后自动补送。内容冲突会显示失败并保留原件。 |

Real 模式直接运行在游戏本时，可使用默认本机 D 盘路径。在微型电脑上按上表配置共享地址。Mock 演练只读取独立的 `mock_run_archive_dir`，未配置时保留本机报告，避免演练文件进入正式实测数据。真实设备连接、共享实际写入和物理位移在部署台架验收。安装并核验 Z 下限位后才将本机 `z_lower_limit_fitted` 设置为 `true`；当前无下限位的记录触发 `FOCUS_Z_LOWER_LIMIT`，固件实际拒绝下行仍保留 `Z_LIMIT`。

### 七步贯通验收

软件替身使用 35 格扫描创建全图，人工建立两处标注并仅纳入 T1。T1 的模拟焦栈选到 315 µm，确认提交 X+32 步微调。喷洗与复检走模拟分支，位置账本未发生后续移动。报告保存原全图和清单，游戏本替身目录中的 41 个文件逐一核对 SHA-256，与本机一致。原扫描 PNG 哈希全过程一致。

另用 5 个归档测试覆盖已可达时的整夹校验、离线和重启后补送、同名冲突留痕、并发重复提交和源文件路径边界。注入报告写入异常时，页面能结束运行，重试沿用扫描编号，对焦、喷洗和复检的缺失如实保留。 [七步端到端用例](MicroCleaningVision/test/test_workflow_end_to_end.py) · [归档专项用例](MicroCleaningVision/test/test_workflow_archive.py)

## 定版回归

| 范围 | 结果 |
| --- | --- |
| 全量 Python | 968 主用例、396 子测试通过，0 失败、0 错误、0 跳过。分组用例合计与单进程完整收集数量一致。 |
| 浏览器回归 | 九套共 46 项，全部通过。与指定基线的用例名称逐项一致。 |
| 布局 | 覆盖 11 条注册路由和 66 个布局组合，285 个候选元素，0 违规。 |
| 七步验收 | 验收包含 35 格扫描、两处标注、单个目标对焦和微调、模拟处理、双份报告和归档。41 个文件的 SHA-256 一致。 |

定版通用浏览器用例用本机 Chrome 回归。另以 Edge 检查了 1024×600 与 1280×720 的工作台，其中本机报告和游戏本归档状态均可在首屏查看。用例细目、首次卡住的旧浏览器进程、重复跑法和原始文件 SHA-256 见 [测试日志](DELIVERY-f407-scan-suite.testlog.txt)。

## 改动统计与完整性

工程量以指定基线 `f8251df` 至本次提交的 Git 索引为准。

| 类别 | 文件数 | 新增行 | 删除行 |
| --- | ---: | ---: | ---: |
| 生产代码 | 22 | +3582 | −118 |
| 测试 | 22 | +2376 | −41 |
| 文档与样例 | 4 | +1738 | −0 |

### 新增文件

- `DELIVERY-f407-scan-suite.md`
- `DELIVERY-f407-scan-suite.sha256`
- `DELIVERY-f407-scan-suite.testlog.txt`
- `MicroCleaningVision/demo/autofocus.py`
- `MicroCleaningVision/demo/autofocus_defaults.json`
- `MicroCleaningVision/demo/dataset_capture.py`
- `MicroCleaningVision/demo/workflow_archive.py`
- `MicroCleaningVision/demo/workflow_focus.py`
- `MicroCleaningVision/demo/xy_scan.py`
- `MicroCleaningVision/test/fake_f407.py`
- `MicroCleaningVision/test/test_autofocus_frozen.py`
- `MicroCleaningVision/test/test_capture_categories.py`
- `MicroCleaningVision/test/test_f407_arm.py`
- `MicroCleaningVision/test/test_f407_arm_supplement.py`
- `MicroCleaningVision/test/test_real_adjust.py`
- `MicroCleaningVision/test/test_scan_workflow.py`
- `MicroCleaningVision/test/test_workflow_archive.py`
- `MicroCleaningVision/test/test_workflow_end_to_end.py`
- `MicroCleaningVision/test/test_workflow_focus.py`
- `MicroCleaningVision/test/test_xy_scan.py`
- `MicroCleaningVision/webui/dataset-capture-panel.js`
- `MicroCleaningVision/webui/docs/scan-manifest.mock.example.json`

### Git 原始统计

`git diff --stat f8251df` 的定版输出。

```text
 DELIVERY-f407-scan-suite.md                        |  261 +++++
 DELIVERY-f407-scan-suite.sha256                    |   47 +
 DELIVERY-f407-scan-suite.testlog.txt               |  235 ++++
 MicroCleaningVision/demo/autofocus.py              |  424 +++++++
 MicroCleaningVision/demo/autofocus_defaults.json   |   26 +
 MicroCleaningVision/demo/capture_store.py          |  286 ++++-
 MicroCleaningVision/demo/closed_loop_fixture.py    |    4 +-
 MicroCleaningVision/demo/dataset_capture.py        |  100 ++
 MicroCleaningVision/demo/mv_camera.py              |  199 +++-
 MicroCleaningVision/demo/web_bridge.py             |  814 ++++++++++++-
 MicroCleaningVision/demo/workflow_archive.py       |  406 +++++++
 MicroCleaningVision/demo/workflow_focus.py         |  142 +++
 MicroCleaningVision/demo/xy_scan.py                |  443 ++++++++
 .../orchestration/hardware_executor.py             |    2 +
 .../control_system/serial/stage2_link.py           |   68 +-
 .../control_system/serial/stage2_protocol.py       |   50 +-
 .../control_system/serial/test_f103_session.py     |   11 +-
 .../test/control_system/serial/test_stage2_link.py |    6 +-
 MicroCleaningVision/test/fake_f407.py              |  144 +++
 .../test/integration/test_closed_loop_dry_run.py   |    4 +-
 MicroCleaningVision/test/test_autofocus_frozen.py  |  212 ++++
 .../test/test_capture_categories.py                |  196 ++++
 MicroCleaningVision/test/test_demo_pipeline.py     |    8 +-
 MicroCleaningVision/test/test_f407_arm.py          |  297 +++++
 .../test/test_f407_arm_supplement.py               |  154 +++
 MicroCleaningVision/test/test_jog_stop.py          |   13 +-
 MicroCleaningVision/test/test_manual_jog.py        |    4 +-
 MicroCleaningVision/test/test_manual_jog_z.py      |   19 +-
 MicroCleaningVision/test/test_real_adjust.py       |  284 +++++
 MicroCleaningVision/test/test_scan_workflow.py     |  175 +++
 MicroCleaningVision/test/test_web_bridge.py        |   18 +-
 .../test/test_web_bridge_knob_fix.py               |    6 +-
 MicroCleaningVision/test/test_workflow_archive.py  |  191 ++++
 .../test/test_workflow_end_to_end.py               |  267 +++++
 MicroCleaningVision/test/test_workflow_focus.py    |  153 +++
 MicroCleaningVision/test/test_xy_scan.py           |  214 ++++
 MicroCleaningVision/webui/adjust.js                |  101 +-
 MicroCleaningVision/webui/annotation.js            |    3 +-
 MicroCleaningVision/webui/app.js                   |   35 +-
 MicroCleaningVision/webui/camera-view.js           |   17 +-
 MicroCleaningVision/webui/dataset-capture-panel.js |  166 +++
 .../webui/docs/scan-manifest.mock.example.json     | 1195 ++++++++++++++++++++
 MicroCleaningVision/webui/live-view.js             |   25 +
 MicroCleaningVision/webui/loop.js                  |  221 +++-
 MicroCleaningVision/webui/pages.js                 |   98 +-
 .../webui/qa/test-real-jog-console.mjs             |   22 +-
 .../webui/qa/test-touch-knob-bridge.mjs            |   19 +-
 MicroCleaningVision/webui/styles.css               |   70 +-
 48 files changed, 7696 insertions(+), 159 deletions(-)
```

[交付文件 SHA-256 清单](DELIVERY-f407-scan-suite.sha256) 对应提交中的 blob 字节。清单自身的完整性由 Git 提交核对。
