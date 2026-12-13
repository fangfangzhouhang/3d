# 聚焦显影设备 · 触摸屏六步流程与四模块修复

**2026-12-13 · 交付分支 `integration/kiosk-six-step` · 本轮起点 `5bcc9ced`**

六步流程已在离线模拟中走通。操作者在流程里武装一次，进入微调和复检时会保留授权。点停止、退出流程或连续 10 分钟无操作后解除。需要逐笔确认的操作仍保留 20 秒弹窗。授权解除后，旧弹窗不能再批准走位。

**第一段已推送并回读。** 提交 `8e8cb0de8d23b04ffa045a551d9466f7c73cf4ea` 整理了触摸屏交互与测试，保留授权修复前的基线。见[提交与拉取日志](MicroCleaningVision/说明文档/进度记录/提交与拉取日志.md)。

**第二段为本次授权修复和验收归档。** 截至本记录，暂存区的 12 份相关代码和测试文件、155 份应用输入已分别逐字节核对，全部一致。生产代码 8 份，增加 287 行、删除 54 行。测试 4 份，增加 493 行、删除 39 行。统计不含文档和验收材料。[第一段逐文件清单](acceptance/integration-1213/stage-1.md)和[第二段逐文件对照](acceptance/integration-1213/stage-2-code.json)可直接核查。

| 核对对象 | 结果与证据 |
| --- | --- |
| 提交前重新检出 `05bc5d66…` | [同版离线测试](acceptance/integration-1213/README.md)通过 117 个主测试、61 个子测试和两组浏览器验证。 |
| 末版应用 `05bc5d66…` | [末版检查、两组浏览器验证与补丁](acceptance/workflow-arm-final-1213/README.md)通过。相比独审版只在 `webui/styles.css` 增加两行，让遮罩下的武装状态保持可读。见[800 × 480 改前](acceptance/arm-visibility-1213/pair-fte7UO/before-800x480/03-pending.png)、[改后](acceptance/arm-visibility-1213/pair-fte7UO/after-800x480/03-pending.png)和[双尺寸记录](acceptance/arm-visibility-1213/pair-fte7UO/summary.json)。 |
| 独审版 `12a31c05…` | [离线复跑](acceptance/workflow-arm-replay-1213/README.md)和[独立六步审核](acceptance/independent-confirm-1213/VERDICT.md)针对这一版。授权解除后，迟到的确认被拒绝，模拟写入次数保持为零。独审同时发现弹窗压暗武装标签。该独审结论只覆盖修正样式前的版本。 |
| 早期失败版 `a9df646a…` | [原始时间线](acceptance/ux-1213/main-compare-draft/index.html)记录了当时的错误。提示已中止，模拟位置却从 X 184 变成 152。该次试验随即停止。 |

表中短编号为应用输入的 SHA-256 前缀。完整摘要、补丁与历史边界见[实时进度](MicroCleaningVision/说明文档/进度记录/实时进度记录.md)和[当前状态](context/STATUS.md)。本次未接实机、未连接泵、未做真人现场验收，也未合入 `main`。旧算法反例仍待裁决。

## 如何核对归档文件

文件哈希按 Windows 检出的原始字节计算。请在现有仓库的 PowerShell 中执行以下命令，使用一个尚不存在的同级目录独立检出，避免编辑器改写换行。

```powershell
git clone -c core.autocrlf=true --branch integration/kiosk-six-step (git remote get-url origin) ../kiosk-six-step-check
```

仓库的 `.gitattributes` 让本次授权修复涉及的 3 个脚本保留 LF。请在新检出中逐项比对[独审清单](acceptance/independent-confirm-1213/SHA256SUMS.txt)和[可见性清单](acceptance/arm-visibility-1213/SHA256SUMS.txt)。每份清单内的路径以清单所在目录为起点。独审归档两处个人路径的处理及原始校验值见[脱敏记录](acceptance/independent-confirm-1213/REDACTION.md)。

## 2026-12-12 · 原四模块验收与流程检查点

以下记录对应当时从 `main@b748f3d` 建立的集成分支。其中“第 1 步”指原施工单的算法验收，和本次两段提交的编号无关。

**第 1 步暂缓验收。六步离线流程仅供复审。** 四支已按原施工单给定反例修复、推送，并依次合入集成分支。合入后，负责人追加全新对话盲审要求。独立审核按下表四个冻结提交重新构造反例，复现结构破坏误判、拼接错收与对焦错峰。XY 指定样例达标，另有周期纹理方向风险。保留四支及集成工作树，未合入 main。

[盲审报告原件](acceptance/blind-audit/INDEPENDENT_AUDIT.md) · [两份报告对照](acceptance/report-comparison.md) · [审核规则](context/HANDOFF.md)。独立审核者另造反例，只审不改。负责人侧亲验报告待收到，分歧与合并由 ark 裁决。作者的测试记录仅作背景，不能代替任一方报告。

本轮只在合成图像、Mock 和协议替身上验证软件。人工标点和微调属于正式步骤。**未接泵 · 模拟喷射**。第五步需要受控回位，复检只给建议。逐团去除率须达 90%，且通过金标准结构对照才能判通过。报告中的流程完成只说明步骤状态。保存报告不会把「需复核」「建议补喷」或缺证改为通过。未连接实机、未扫描串口、未部署、未推 main。没有现场走位精度、实际去除率或结构保护结论。

**对照 [GOAL](context/GOAL.md)**　扫描到保存报告已在 Mock 走通。测量可信度、走位精度与实物显影效果仍待验证。算法反例未解决、负责人未完成亲验与裁决前，不能据本次交付批准实机接入或主线合并。

**六步流程末轮检查点**　代码 `e8dd9c52c13851333e00eedfccde445079810c29`。独立检出使用一键脚本通过 7 个离线阶段。Python 1159 主测试 + 412 子测试，基线身份保留 974/974。数据集 HTTP 4+7，合成专项 102+6，拼接压力 40/40，全尺寸邻边 4/4，Web 49/49，六步及异常专项完成。专项与全量有重叠，不相加。见 [复验报告](acceptance/verification-e8dd9c5.md) 和 [机器可读结果](acceptance/verification-e8dd9c5.json)。仓内 17 张图取自界面修正工作树。独立复跑的 17 张图另存散列，同名图有 7 张字节一致、10 张不同。时间、运行标识和取图时机可能变化。请用总清单核对随仓截图。

先读 [当前状态](context/STATUS.md)、[坐标与单位契约](COORDINATES.md) 和 [检查点摘要](acceptance/six-step/checkpoint.txt)。本节之后保留接入前页面盘点、缺信号与只读接线建议、分支修复和旧交付原文。旧文中「需唯一长线」「未接页面」等描述只适用于当时版本。四份分支 `.sha256` 请分别在对应提交核对，集成版使用「变更规模」下的总清单。

## 施工单第 1、2 步 · 冻结版本与集成分支回归

先在集成基线上用 `1f7b715` 单独修复目标排除丢失，`f1430f9` 记录单位契约，再逐支合入。下表 Python 计数为主测试 + 子测试。各分支和四次合入均单独核对基线 974 个 JUnit 主测试身份，数据集 HTTP 均为 4 + 7。Web 测试用原有 49 项，分支与合入时的结果不替代第 3 步界面验收。

|分支（feat/）|交接 → 冻结提交|分支 Python|合入提交|合入 Python|Web 分支与合入（各 49 项）|
|---|---|---:|---|---:|---:|
|stitch-alignment|`bd15867` → `5c727a2`|1013 + 396|`6511d43`|1014 + 396|49/49 · 49/49|
|autofocus-scoring|`f4ec9a5` → `37b45ce`|1034 + 396|`2999339`|1074 + 396|49/49 · 49/49|
|recheck-ledger|`c7a9f51` → `be42d93`|995 + 406|`a382d6b`|1095 + 406|49/49 · 49/49|
|xy-auto-calibration|`aec12cf` → `6f62ae0`|1000 + 402|`49b0d86`|1121 + 412|49/49 · 49/49|

分支测试在修复工作树执行，日志中启动时的 HEAD 可能早于其后封存的修复提交。拼接、对焦、复检追加反例后重跑 Python 和 HTTP，Web 沿用同版桥及页面结果。四个合入节点的 Web 均另用相应提交的隔离副本串行复测。

拼接合入无冲突。其后三次分别处理 HANDOFF 与 DELIVERY 冲突并保留历史，复检合入另处理 `demo/web_bridge.py` 恢复段冲突。正常会话重建帧和步骤，中断或失败重扫优先清掉旧全图并保留错误。XY 的确认文字、拍照字段，对焦的写盘失败处理及拼接的覆盖报告均按段保留。没有整文件替换共享桥。

## 作者测试主张与证据

源码、测试和页面相对 `MicroCleaningVision/`。1A 至 1D 记录施工单原反例的等价样例及冻结前已纳入回归的补充样例。这些结果只适用于所列输入，不能据此否定独立扩展反例或推断设备成功率。

|施工项|检查结果与边界|复核入口|
|---|---|---|
|1A 普通尺、纹理、隔条变淡|无长线 100 µm 尺和纯纹理的步数误差均低于 0.5%。隔条变淡、周期歧义和不可保存的超限结果均有拒绝测试。纹理法沿用光学配置|[XY 记录](acceptance/xy-auto-calibration-repair.txt) · `test/vision/test_xy_registration.py`|
|1B 拼接与重扫|作者的 408、412、420 px 周期样例被拒绝。回退仍显示名义图。跨种子 40/40、全尺寸 4/4 邻边。成功写入首个检查点后，指定失败和中断样例重启不复用旧图|[拼接记录](acceptance/stitch-alignment-repair.txt) · `test/test_stitch_alignment.py`、`test/test_scan_coverage.py`|
|1C 复检与防重|材料未变时整体提亮 8、12 仍为 0%，提亮 20 转人工。孤立直条断带不通过，重复后图换编号拒绝。原 120 团及多轮复算保留|[复检记录](acceptance/recheck-ledger-repair.txt) · `test/vision/test_recheck_drift.py`、`test/vision/test_recheck_ledger.py`|
|1D 双峰与保存|100 例相位扫描中 48 例正确、52 例拒绝、0 例误选。冻结前追加 12 个相位也未误选。原 72/72，压力 500/520 输出焦点。缺复核、目标冲突不保存|[对焦记录](acceptance/autofocus-scoring-repair.txt) · `test/test_focus_competition.py`、`test/test_autofocus_scoring.py`|
|1E 审核持久化|排除目标后立即重启仍排除，未恢复武装或确认|[回归用例](MicroCleaningVision/test/test_review_restart.py)|
|2 分步集成|四节点 Python、HTTP 和 Web 计数、失败与复跑记录见上表及摘要|[检查点摘要](acceptance/six-step/checkpoint.txt) · [回归与日志指纹](acceptance/regression-checkpoints.md)|
|3.1–3.2 六步及复检出口|桥级用例检查原图摘要不变、末帧复核、微调、非零回位回执、无泵命令、登记建议及强制继续、SQLite 复算、报告哈希和重开。低置信可跳过并保存|[六步桥测试](MicroCleaningVision/test/test_kiosk_six.py) · `test_scan_to_force_continue_seals_history`、`test_low_confidence_can_skip_and_report`|
|3.1–3.2 异常与维护|Mock 中断、账本离线或访次不符保留回执并转人工。维护拒绝硬件不符、候选变更、未核对旧值及合成候选生效|[中断](MicroCleaningVision/test/test_kiosk_interruption.py) · [维护及同位约束](MicroCleaningVision/test/test_kiosk_evidence.py) · [报告完整性](MicroCleaningVision/test/test_kiosk_integrity.py) · [不喷洗对照](acceptance/six-step/NO-SPRAY-CONTROL.md)|
|3.3 触摸屏验收|本地浏览器完成 35 格模拟扫描、标点排除、对焦曲线、微调、离位再回位、需复核后人工决定、报告校验与重开。另测低置信、写盘失败重启和维护页|[浏览器脚本](MicroCleaningVision/webui/qa/six-step.mjs) · [17 张截图与复看结论](acceptance/six-step/README.md)|
|3.4 缺信号|外部电源、物理使能、实际位置、流量、样品面照度均未实测。接线建议只读，未实施|见下方「缺信号与只读接线建议」及 `webui/pages.js`、`webui/six-step.js`。仅静查真实模式提示，未在设备核信号|

## 第 1 步 · 独立复核与未决问题

[独立审核汇总](acceptance/blind-audit/evidence/findings.json) 的结论为 HOLD。四支原有测试在盲审中也都通过，独立反例另行统计。以下列出判断依据和复审优先级，逐例证据、复现方法与待裁决范围见 [两份报告对照](acceptance/report-comparison.md)。

|施工项|独立审核结论|保留限制|
|---|---|---|
|1C 复检，最高优先|指定整体提亮、孤立直条断裂和同任务换号复用样例符合要求。切开闭环，或同时断条和丢失小岛，两例仍判金标准及整团通过。结构切断判据未过|低对比度局部提亮三档另有误报 91.667%。结果只供人工核对，禁止触发设备|
|1B 拼接|无噪声轴向样例均拒绝。局部噪声 σ=16 时 408、412、420 px 全被接受为 360，违反原防错要求|本版对齐图仅供复查，禁止定位。首个会话检查点和失败记录都写不出时，分支重启可恢复旧图|
|1D 对焦|主峰 415、副峰 370 µm，起点 394 µm 时仍可错选副峰。两个模型共 48 个相位样本，4 次错峰。删除已绑定的目标字段后换号仍能保存|当前分数与末帧复核不能证明焦平面正确。桥端报告核验不能替代离线保存接口的目标绑定|
|1A XY|普通尺、随机纹理、隔条变淡指定例达标。周期 659 px、真位移 −350.385 px 超出 340 px 搜索半宽时给出反向候选，步数误差 13.53%|仅作扩展边界记录。量测不能自动更新定位配置，仍须独立行程核验|

逐文件比对冻结提交与 `e8dd9c5`，`xy_calibration.py`、`stitch_alignment.py`、`recheck.py` 和 `autofocus.py` 内容未变。集成另改桥、账本与报告，不能把盲审在分支上的状态恢复观测当作集成树的独立重测。

盲审和亲验分别保留原件，按用例、版本与输入逐项对照。既有报告中的原反例、作者追加回归和盲审新构造的样例分开记录。只收到一方结论时保留未对照状态。算法准入尚无裁决，人工继续保存的报告保留原判定。

## 第 3 步 · 操作者路径与数据去向

测试从工作台打开「MOCK 全流程」，与旧脚本演示隔离。浏览器夹具缩小模拟感光面并代答运动确认。回位记录仅来自协议替身，未验证物理运动。逐页操作、异常出口及证据见 [六步图审](acceptance/six-step/README.md)。

1. **扫描全图**　选择扫描入口，核对尺度、范围和参考位置。扫描保存 `scans/<run_id>/scan_manifest.json` 与灰度图块。「重建对照」在 `analysis/<run_id>/` 单独生成复查图，显示邻边成功率与整图结论。失败可看原图或重新扫描。复查图始终 `for_positioning=false`。
2. **人工标点**　在名义全图上圈出未固化区域，避开固化结构。保存形状并选中纳入目标。对齐画布不接受定位输入。改动轮廓后需重新对焦。旧回执保留为历史。
3. **Z 对焦**　选中目标后进入对焦，显式开启自适应可查看搜索参数、分阶段曲线、峰位与相对置信度。低置信可调整采像条件后重试、返回标点或提前保存。结果按尝试号写入 `focus/`。未显式开启自适应时保留原冻结策略，25 µm 粗步可能漏检窄峰。分数只说明本轮采样，不能证明未采到的位置无峰。
4. **人工微调**　每个纳入目标都要检查。无需修正时直接退出微调。有效终点与本次对焦和参考会话绑定，旧微调不替代新一轮检查。
5. **模拟喷洗复检**　操作者选团，若正位于微调终点，须先用手动点动离开，再确认回位。桥只接受目标编号，复核同一参考会话、当前 Z 与微调终点、可用行程、相机、限位和授权，再按原链逐段确认 XY。零距离不算回位。无泵命令。到位后取两帧，缺证转人工。登记补喷建议不会启动设备。跳过、强制继续及提前结束均保留决定，原判定独立保存。
6. **报告**　选择保存，核对本机 `workflow-runs/<run_id>/report.json`、`report.html` 和 `sha256.json`。共享同步状态与本机落盘分开。未完成、停止、失败要看分项记录。采像或入账异常不能伪造已入账轮次。报告保存失败应检查存储后重试。

**维护区标定**　维护解锁后使用已导入的 `calibration/inbox/batch.json`、原图及 `hardware.txt`，不从页面自动驱动标定。测 X 时刻线竖放，测 Y 时横放，每轴至少两遍，每遍至少三帧。确认前核对轴别、旧值、新值与重复性。量测意图为 `calibration.measure`，人工确认意图为 `calibration.approve`。仅接受标记为 bench、硬件标识一致且摘要和待替换旧值均未变的候选。来源标记不能代替对采集过程的人工核验。人工确认以版本号、操作者、UTC、旧值、新值与摘要写入 `calibration/measurement-history.json`，只更新量测记录。定位继续读当前配置，不平均双轴、不自动改写。防倍频闸门的 8% 光学偏差和 25% 名义步数偏差依据见 [XY 说明](XY-CALIBRATION.md)，两项均为工程初值。

**追溯与恢复**　`workflow.visit` 保存走位尝试，`workflow.decide` 单独记决定，`workflow.finish` 写报告。金标准需按尝试号提供 `recheck-input/<attempt_id>/gold.png` 与 `reference.json`，元数据记录 `attempt_id`、`destination`、`settings`、`sha256`、`registered`、`operator` 和固定区域 `roi_xywh`。配准需要人工独立核实。同一账本的后续轮次沿用首轮前图。已入账图像用 `microcleaning.vision.recheck_ledger.read_ledger` 传入本机 `recheck.db` 路径与报告的 `ledger_id` 复算。SQLite 库、标定记录和对齐图分开保存，备份时需连同原图与报告留存。Mock 从 `session_state.json` 回读，真实模式重开仅展示已存诊断或历史，不延续位置、授权或待发动作。

## 故障留痕与复现

- 冻结前追加样例发现高噪声周期错收、双肩漏峰和局部反光误过，均先复现再加回归。对焦分支首次并发全套有 7 项失败，原断言隔离重跑通过。合入拼接的 Web 首轮 48/49，等待「武装（持续）」按钮超时，四个合入节点随后按提交串行各 49/49。时序问题的根因未确认。
- 六步桥测试初始两项均因未知意图失败。首次接入后漏传 `xy_target_steps`，强制继续路径失败。补传对焦回执字段后同两项通过。`5ef5f9d` 补齐同位与报告校验。之后模拟采像前中断、账本离线及五种访次异常，先得到 2 项及 5 项失败，`b36f0ce` 修复后连同另外两例定向 9 项通过。
- 界面初调曾出现按钮重名、等待超时、提前保存缺字段和模拟图像通道不符。独占 Mock 后串行验证。`b4f9d03` 走通后复看发现失败页状态矛盾、底部停止按钮被裁切。补断言先失败，`e8dd9c5` 统一状态并调整布局，复跑后两张失败页均明确显示扫描失败，按钮完整可见。见 [界面及桥故障摘录](acceptance/six-step/kiosk-checkpoints.txt)、[静查与后续处理](acceptance/six-step/README.md)。

在已安装依赖的干净 Git 检出根目录运行。脚本将受版本控制的文件复制到隔离目录，在仓外保留本次日志、截图和 summary.json。

环境及配置见 [复现说明](acceptance/README-six-step.md)。先用 `--check` 核对依赖、串口替身及 974 个测试身份清单，再执行不带参数的一键复跑。集成复跑不含新增盲审反例。若要复核四支评判，另按 [盲审复核入口](acceptance/report-comparison.md) 运行。

```sh
sha256sum -c acceptance/six-step.sha256
python acceptance/verify-six-step.py --check
python acceptance/verify-six-step.py
```

**临时数据与保留范围**　两批已获授权的临时数据清理结果见 [清理记录](acceptance/six-step/cleanup-complete.md) 及 [逐根复核](acceptance/six-step/pytest-after.tsv)。仅处理已结束的仓外测试数据。四支、集成工作树与验收证据均保留，待负责人验收及正式合并。

## 变更规模

相对 `b748f3d7f489eb739fb0a40815ee22520bbdc078`，按最终文件路径计一次。总清单中的路径均相对仓库根目录。项目实现和运行配置计生产代码，测试目录、Web QA 与验收执行脚本计测试，说明、记忆、日志、截图及清单计文档与证据。二进制截图计文件数，不折算文本行。[逐文件统计](acceptance/six-step-change.tsv) 与 [SHA-256 总清单](acceptance/six-step.sha256) 自身均计入变更。总清单只排除自身。

<!-- six-step-counts:begin -->
|类别|文件|增加行|删除行|其中二进制文件|
|---|---:|---:|---:|---:|
|生产代码|23|2737|138|0|
|测试|32|3939|0|0|
|文档与证据|113|19224|2|17|
|合计|168|25900|140|17|
<!-- six-step-counts:end -->

## 范围与后续验证

保留 Python 标准库 HTTP 桥和 pyserial，图像处理沿用已有视觉依赖。本单未调整 motion_gate、急停链、ARM 语义或固件。自然语言和模型不进入控制链。G0 物理急停待验收。**[G1](audit-report.md) 仍为只读风险**，F407 重连时 BOOT 身份变更、旧账本失效与授权重建须由控制负责人对照 RC2 核查。软件回执和替身无法证明物理到位、停机或供液。

现场须另行授权。先核对接线、有效行程和安全状态，再用实尺及独立行程复核双轴，用真实拼图验证周期纹理和撕裂，用真实焦栈整定相位与回差。当前暗残余、亮保护结构是试验模型。实际液体工艺、分割阈值、金标准和保护结构容差待确认。还须在目标微型电脑上测全尺寸重建的内存、耗时与触控可读性。Muse 负责拉回后独立复跑和逐页验收。分歧及 main 合并由 ark 裁决。

---

## 接入前盘点（以 b748f3d 和四支源码为准）

|原页面或接口|原跳转、落盘与出口|保留与待补|
|---|---|---|
|home、维护菜单、gallery|封面开始到 work，长按标题 4 秒 + PIN，维护解锁 120 秒，可关闭、回桌面、调缩放，组件库内部可达|保留 PIN，新增维护量测，禁止日常页面直接生效|
|work、detect、jog、slide-align|工作台打开相机，归零、持续武装、扫描预检，经确认逐格走位，实时画面和手动台可往返。扫描写 scans/编号，报告归档用封存成员。旧 Mock 无参数 detect 为脚本，选择 MOCK 全流程才用扫描器|保留 3/5 mm、停止和手动出口。工作台原脚本五步、扫描工作区七段，需将后者统一为六步|
|review、annotation、treatment、monitor|实机或显式 Mock 扫描结束到 work 内的全图，标点编辑回审核，点目标、排除，保存形状与会话。原处理台和监控占位属于脚本|保留原图标点与排除。原对焦卡在滚动栏，要求选中、Z 窗口、相机与持续武装，低置信无独立页面，拼图无对照|
|目标对焦、人工微调|旧策略对焦写 focus/尝试号.json。微调副账本可撤销、无偏移退出或提交，按焦点尝试号绑定。重做对焦会使旧检查失效|复用控制器、限位、逐段确认和微调确认，补参数、曲线、回退与目标绑定|
|模拟处理、复检、report|旧 workflow.simulate 用脚本生成模拟结果，直接写报告，未逐团走位或保存人工决定。workflow.finish 可提前结束，报告失败可重试，本机 workflow-runs/编号 的 JSON、HTML、清单和异步归档独立|将设备路径与脚本隔离，缺图或缺金标准保留未知，复检不拦报告，报告保留每轮证据与人工决定|
|重开与异常|Mock session_state.json 原子写回，真实会话不恢复控制权。重扫初始、失败检查点与排除即时落盘已修。停止后须复位。缺相机或位置、限位、武装时原入口拒绝|需保存真实历史供只读查看，中断不得续动，失败有重新开始或结束出口|

### 缺信号与只读接线建议

|缺口|影响|只读采样方案（未经实物核线）|
|---|---|---|
|动力电源有电、外部 ARM 使能、急停回路物理状态|扫描、对焦、微调、模拟走位。软件武装、停止或串口在线不能证明动力有效|电气人员核对电压与隔离，分别由电源监视继电器、使能辅助触点、独立安全继电器诊断辅助触点接隔离数字输入，采集器只上报状态和时间。不得并接控制输出或改急停链|
|XYZ 实际位置、限位实时电平|脉冲回执只表示控制器记录，不能证明没丢步。下限位安装配置不等于开关实时状态|另接光栅尺或编码器到独立只读计数器，限位用独立辅助触点或隔离诊断输出，不在原保护链串接|
|泵、阀、流量和落点|模拟走位无液体，不能声称去除或剂量|接泵另立任务。用只读流量计、压力传感器和落点相机接独立采集端，须有时间戳与标定|
|样品面照度、真实金标准、图像配准质量|灯板百分比不等于照度，复检不可比需人工|照度计走隔离采集，金标准与配准属数据缺口，须同光路采像、独立审核，不以接线或阈值猜测|

G1 的 F407 重连 BOOT 身份疑点维持只读上报。未改固件、motion_gate、急停或 ARM 语义，未连接硬件。GOAL 和施工单核心红线无冲突。早期交接中暂缓集成已由本施工单限定为功能分支修复后串行集成，不含 main 合并授权。


## 扩展独立复验 · 592a691b5cc4beeb3f1b13a21d0162bd3365551c

test_noisy_seam_alias_against_nonrepeating_control。在噪声 σ10 下 408/412/420 首次错误接受，改为根据匹配质量比较重叠自相似度，三例拒绝，非周期对照通过。

1013 passed, 1 warning, 396 subtests passed in 90.75s (0:01:30)，保留基线 974/974，HTTP 4+7。Web 49/49 在同一桥和页面版本上执行，扩展修改仅涉及离线算法和测试。红绿记录见 acceptance/stitch-alignment-repair.txt。

# 2026-12-12　施工单第 1 步 · stitch-alignment

功能提交 1423d1b800c3e9ae071dfa862188a212207d8f2b，原分支起点 bd15867547934185597c263a408d430be3b76fca。独立离线测试，无实机、无部署。

test_stitch_alignment.py 的 test_seam_only_alias_outside_search_cannot_claim_nominal_offset 覆盖水平和垂直 408、412、420 px，周期别名拒绝，仍 for_positioning=false。test_scan_coverage.py 的 test_failed_rescan_reopens_as_failure_without_previous_panorama 等验证重开只报失败、不恢复武装。压力 40/40、全尺寸 4/4，首接缝灰度误差 16.59→2.88。自检范围受重叠带宽度约束，首次检查点无法写入时会提前中止。

1013 passed, 1 warning, 396 subtests passed in 90.75s (0:01:30)。基线 JUnit 主测试身份 974/974 保留。HTTP 4+7，Web 49/49。见 acceptance/stitch-alignment-repair.txt 和 stitch-alignment.sha256。按 HANDOFF 的环境运行 python -m pytest test -q、python -m pytest -q webui/qa/test_dataset_status_delta12.py、node --test --test-concurrency=1 webui/qa/test-*.mjs，新增反例由 test 自动收集。串口打开禁用，枚举为空列表替身，仓外临时目录。清单相对 b748f3d，排除自身。


## 扩展独立复验 · 6eba85d623907a7725671bcd503ffc330cf3562d

test_two_adjacent_shoulder_samples_can_hide_main_plane。独立增加副峰幅度或缩窄主峰均曾误焦。谷后连续两点回升至少三成也作竞争峰处理，新增 12 相位无误选，原 100 例仍为 48 正确、52 拒绝。

1034 passed, 1 warning, 396 subtests passed in 81.55s (0:01:21)，保留基线 974/974，HTTP 4+7。Web 49/49 在同一桥和页面版本上执行，扩展修改仅涉及离线算法和测试。红绿记录见 acceptance/autofocus-scoring-repair.txt。

# 2026-12-12　施工单第 1 步 · autofocus-scoring

功能提交 9b231b2435a23cfee0f8fca030d4a0b95ae29846，原分支起点 f4ec9a57fcc817be01e538d8e14356205f755547。独立离线测试，无实机、无部署。

test_focus_competition.py 的 test_coarse_sampling_phase_cannot_select_wide_secondary_peak 覆盖两种评分、两个方向共 100 例，48 正确、52 低置信、0 错选。test_save_rejects_inconsistent_final_evidence 和 test_bound_target_must_match_first_save 拒绝缺末帧和目标冲突。72/72、压力 500/520，最大误差 0.75 µm。半峰值反弹阈值为离线初值，真实焦栈待验证。

1032 passed, 1 warning, 396 subtests passed in 91.54s (0:01:31)。基线 JUnit 主测试身份 974/974 保留。HTTP 4+7，Web 49/49。并发首轮出现 7 项位置未知或等待超时，原断言单核重跑通过，原因未定。见 acceptance/autofocus-scoring-repair.txt 和 autofocus-scoring.sha256。按 HANDOFF 的环境运行 python -m pytest test -q、python -m pytest -q webui/qa/test_dataset_status_delta12.py、node --test --test-concurrency=1 webui/qa/test-*.mjs，新增反例由 test 自动收集。串口打开禁用，枚举为空列表替身，仓外临时目录。清单相对 b748f3d，排除自身。


## 扩展独立复验 · e7546dc33d92be7e50571ed2f7fd05858d0dbdd0

test_local_brightening_near_residual_is_inconclusive。独立局部反光样例前次误报 93.75%。若从暗变亮的像素仍显著暗于金标准，且足以改变合格结论，转人工，不报去除率。

995 passed, 1 warning, 406 subtests passed in 84.48s (0:01:24)，保留基线 974/974，HTTP 4+7。Web 49/49 在同一桥和页面版本上执行，扩展修改仅涉及离线算法和测试。红绿记录见 acceptance/recheck-ledger-repair.txt。

# 2026-12-12　施工单第 1 步 · recheck-ledger

功能提交 69d0e5ca6b12ec2094ef7cbff61b687754eafcef，原分支起点 c7a9f51ff5af592e26c9528a47d7cd2f703443c4。独立离线测试，无实机、无部署。

test/vision/test_recheck_drift.py 的 test_global_brightening_cannot_remove_material 在 +8、+12 下保持 0%，+20 转人工。test_thin_cut_blocks_high_iou_pass 拒绝交并比 23/24 的断带。test_reusing_nonadjacent_after_is_atomic 拒绝换号复用图像。原 120/120 与多轮账本复算保持。仅校正共同背景的整体中位偏移，局部反光和真实形态还需验证。

994 passed, 1 warning, 406 subtests passed in 80.23s (0:01:20)。基线 JUnit 主测试身份 974/974 保留。HTTP 4+7，Web 49/49。见 acceptance/recheck-ledger-repair.txt 和 recheck-ledger.sha256。按 HANDOFF 的环境运行 python -m pytest test -q、python -m pytest -q webui/qa/test_dataset_status_delta12.py、node --test --test-concurrency=1 webui/qa/test-*.mjs，新增反例由 test 自动收集。串口打开禁用，枚举为空列表替身，仓外临时目录。清单相对 b748f3d，排除自身。


# 2026-12-12　施工单第 1 步 · xy-auto-calibration

功能提交 ee66078580bdc1c58df995aebd1e535129f6a526，原分支起点 aec12cf30178a90ae0ccb962f475722fbed38dca。独立离线测试，无实机、无部署。

test/vision/test_xy_registration.py 的 test_unindexed_registration 覆盖无长线普通尺和纯纹理，步数相对误差分别低于 0.016% 与 0.048%。test_faint_alternate_ticks_rejected 拒绝隔条变淡。test_indexed_stress_result_cannot_be_saved 防止高步数研究结果成为候选。详见 XY-CALIBRATION.md。纹理模式用配置光学尺度，不声称测得光学尺度。

1000 passed, 1 warning, 402 subtests passed in 94.27s (0:01:34)。基线 JUnit 主测试身份 974/974 保留。HTTP 4+7，Web 49/49。见 acceptance/xy-auto-calibration-repair.txt 和 xy-auto-calibration.sha256。按 HANDOFF 的环境运行 python -m pytest test -q、python -m pytest -q webui/qa/test_dataset_status_delta12.py、node --test --test-concurrency=1 webui/qa/test-*.mjs，新增反例由 test 自动收集。串口打开禁用，枚举为空列表替身，仓外临时目录。清单相对 b748f3d，排除自身。


---

# 显影设备离线算法验收 · 2026-12-12

四支均从 `b748f3d7f489eb739fb0a40815ee22520bbdc078` 独立分出。地基修复先提交，后续算法、加压修正、WIP 检查点和交接分开记录。已推送至 GitHub 的四个功能分支，未合并、未推 main。历史 DELIVERY 原文保留在本节之后。

每支根目录均有 [audit-report.md](audit-report.md)、[HANDOFF.md](HANDOFF.md) 和本文件。续接从 HANDOFF 开始。下表列出紧急存档提交，可通过 git log 查看后续汇总提交。专项文件位于对应分支根目录。

| 分支 | 地基 | 存档 | 专项与迭代记录 |
|---|---|---|---|
| feat/xy-auto-calibration | fa54019 | 9b6a32b | [XY-CALIBRATION.md](https://github.com/fangfangzhouhang/3d/blob/feat/xy-auto-calibration/XY-CALIBRATION.md) |
| feat/stitch-alignment | e9ecc5f | 446fb9c | [STITCH-ALIGNMENT.md](https://github.com/fangfangzhouhang/3d/blob/feat/stitch-alignment/STITCH-ALIGNMENT.md) |
| feat/recheck-ledger | 83d0740 | b7047fc | [RECHECK-LEDGER.md](https://github.com/fangfangzhouhang/3d/blob/feat/recheck-ledger/RECHECK-LEDGER.md) |
| feat/autofocus-scoring | 5e13829 | a578a57 | [AUTOFOCUS-SCORING.md](https://github.com/fangfangzhouhang/3d/blob/feat/autofocus-scoring/AUTOFOCUS-SCORING.md) |

## 本轮结果与限制

**所有数值仅代表合成或替身实验。** 未打开真实设备或连接相机，未改固件、运动关卡、急停、ARM，未部署或写入真实标定。桥未增加依赖。除 90% 达标线、Z 轴定版参数等已给约束外，测试门槛及算法参数均为本次工程初值。未承诺实机精度、成功率或工艺效果。

1. **XY** 保存并复算双轴候选，测微尺同一长刻线必须全程唯一可见。基线确认文本 640 步误显 2 mm、局部配置丢行程框、半步舍入差异均已修正。后续把配置冲突时的照片 XY 改为未知，保留已知 Z。合成 4 组轴、每组 2×5 帧，倾斜至 ±17°、噪声 σ 至 18、角落衰减 35%。光学尺度与步/mm 最大相对误差分别 0.00321%、0.04454%，刻序与运动最大 RMS 0.1359、0.0336 px，步/mm 重复性变异系数最高 0.06252%。纯周期歧义拒绝。compare_on_bench 仅供对照。
2. **拼接** 补扫描失败返回与空洞告警，读原始清单和 .gray 图块另出 review.png、preview.png 和 alignment.json。整数及亚像素两组各 12/12 邻边通过，最大边误差 0 和 0.6647 px，最大全图位置误差 0 和 0.8178 px。以独立真值和解码后重叠带计，平均绝对灰度误差分别 20.59→6.51、20.46→6.77。新增拒识后保留平均曝光，避免首帧偏置传播。3088×2064 合成四图首接缝 16.59→2.88，4/4 边通过，最大位置误差 0 px。跨种子 40/40。空白、歧义、局部错位等整图按步数回退，CLI 返回 2，坏清单直接报错。success_rate 为邻边通过率，整图另看 alignment_succeeded 与 fallback_reason。
3. **复检** 修复 Mock 重开丢帧和步骤、无效面积被判 100% 的旧逻辑。新接口按固定审核框量面积，原始面积作多轮分母，以精确计数判 ≥90%，另比对金标准亮结构。120 团判定 120/120，最大误差 1.42×10⁻¹⁴ 个百分点，含 89.9%、90.0%、90.1%。SQLite 重开逐图复算，S01 89.2%→98.9%，S02 保持 90%。缺图、前后不可比、后图前景全空或金标准冲突交人工。低对比样本展示阈值敏感性。补喷仅给名单，旧 Web 演示仍为脚本。
4. **对焦** 修复裸搜索越界请求、保存失败仍报成功。两法无噪各 8/8 相邻递减，加噪 σ12 时 Tenengrad 256/256，拉普拉斯方差 220/256。自适应主例 72/72，散焦图和模拟曲线最大误差 0.75、0.50 µm，48–53 次虚拟移动，44–48 帧。宽峰等压力试验 500/520 输出焦点，另 20 例突出度不足拒绝。完整窗口必须落在 [0,20000] 脉冲内。save_focus 只存离线候选。桥仍默认冻结 25/5 µm 档，双峰反例会错选 350 µm，自适应显式开启后选 412 µm（真峰 412.5）。

## 一键复现

各自在对应分支的 MicroCleaningVision 目录执行下列一行。测试环境 Python 3.12.14、pytest 9.2.0、NumPy 2.3.5、OpenCV headless 4.14.0、Pillow 13、pyserial 3.5。复检专项只依赖标准库。

```bash
# XY
python -B -m unittest discover -s test/vision -p test_xy_calibration.py -v
# 拼接
python -B -m pytest -q -s test/test_scan_coverage.py test/test_stitch_alignment.py
# 复检
python -B -m unittest discover -s test/vision -p test_recheck_ledger.py -v
# 对焦
python -B -m pytest -q -s test/test_autofocus_scoring.py test/test_focus_guardrails.py test/test_autofocus_frozen.py test/test_workflow_focus.py --tb=short
```

## 回归与证据

按各次回归实际检出的提交列示。已核对每个被测提交的 MicroCleaningVision Git 树与对应交付版本一致。JUnit 对比保留基线 974 个主测试身份（子测试另计）。Web 对比 49 个用例名称。基线首轮 Headless Shell 47/49，原样复跑两项 2/2，详见审核附记。

| 分支短名 | Python 提交 | 主测试 + 子测试通过 | Web 提交 | Web 通过 |
|---|---|---:|---|---:|
| main 基线 | b748f3d | 974 + 396 | b748f3d | 47/49，复跑 2/2 |
| xy-auto-calibration | dc84616 | 989 + 402 | dc84616 | 49/49 |
| stitch-alignment | 1d7e6e9 | 1000 + 396 | 7c4573f | 49/49 |
| recheck-ledger | b7047fc | 990 + 403 | 711aae5 | 49/49 |
| autofocus-scoring | 4c224b1 | 1021 + 396 | a578a57 | 49/49 |

按 PR #48 的套件范围，在临时 Git 克隆执行 python -m pytest test -q 及 node --test --test-concurrency=1 webui/qa/test-*.mjs，另跑 python -m pytest -q webui/qa/test_dataset_status_delta12.py（基线与各支均 4 项、7 子测试通过）。不包含 webui/docs 的历史快照脚本或嵌入式编译。pytest 宿主 anyio 插件有弃用提示。环境与首轮失败见审核 T1–T3，未修改旧测试或放宽断言。Node 24，Playwright 1.62，MCV_QA_BROWSER 和 MCV_IMAGE_BROWSER 指向配套 Chromium Headless Shell 151，MCV_QA_PYTHON 指向测试解释器，MCV_PLAYWRIGHT_PATH 指向 Node playwright 包目录，TMPDIR=/var/tmp。浏览器测试会刷新截图，请用隔离副本。

## 文件与改动量

相对 b748f3d 的 git diff --numstat。生产含配置，测试含生成器，文档含根目录说明、审核、交接、本汇总、测试摘要和校验表。四个分支分别累计，共享路径按各自版本计入。减行来自修复中的替换，未删除旧文件或已有测试。

| 分支短名 | 生产 | 测试 | 文档 |
|---|---:|---:|---:|
| xy-auto-calibration | 6 文件 +390/−12 | 2 文件 +293/−0 | 6 文件 +574/−0 |
| stitch-alignment | 3 文件 +420/−11 | 5 文件 +477/−0 | 6 文件 +554/−0 |
| recheck-ledger | 4 文件 +386/−7 | 2 文件 +304/−0 | 6 文件 +568/−0 |
| autofocus-scoring | 4 文件 +166/−33 | 2 文件 +298/−0 | 6 文件 +560/−0 |
| 累计 | 17 文件 +1362/−63 | 11 文件 +1372/−0 | 24 文件 +2256/−0 |

下列生产和测试路径相对 MicroCleaningVision/。

**xy-auto-calibration**

- 生产　`demo/jog_panel.py`、`demo/web_bridge.py`、`demo/xy_scale.py`、`microcleaning/vision/xy_calibration.py`、`scripts/xy_auto_calibration.py`、`tools/kiosk/config.py`
- 测试　`test/test_xy_scale_config.py`、`test/vision/test_xy_calibration.py`
- 专项记录　`XY-CALIBRATION.md`

**stitch-alignment**

- 生产　`demo/stitch_alignment.py`、`demo/web_bridge.py`、`demo/xy_scan.py`
- 测试　`test/stitch_fullsize.py`、`test/stitch_stress.py`、`test/stitch_synthetic.py`、`test/test_scan_coverage.py`、`test/test_stitch_alignment.py`
- 专项记录　`STITCH-ALIGNMENT.md`

**recheck-ledger**

- 生产　`demo/web_bridge.py`、`microcleaning/vision/recheck.py`、`microcleaning/vision/recheck_ledger.py`、`microcleaning/vision/verification.py`
- 测试　`test/test_recheck_recovery.py`、`test/vision/test_recheck_ledger.py`
- 专项记录　`RECHECK-LEDGER.md`

**autofocus-scoring**

- 生产　`demo/autofocus.py`、`demo/autofocus_adaptive.json`、`demo/autofocus_defaults.json`、`demo/web_bridge.py`
- 测试　`test/test_autofocus_scoring.py`、`test/test_focus_guardrails.py`
- 专项记录　`AUTOFOCUS-SCORING.md`

每支另有根目录 audit-report.md、HANDOFF.md、DELIVERY.md，以及 acceptance/ 下按分支短名命名的 .txt 合成与回归记录、.sha256 校验清单。清单按仓库 LF 字节覆盖本支全部变化文件，排除自身。在仓库根目录执行 `sha256sum -c acceptance/*.sha256`。

## 冲突点与实机待验

- 唯一共享生产文件为 demo/web_bridge.py。按基线行号，XY 在 173–225、700–703、2141–2163，拼接在 1477、1566、1807，复检在 285–320、378–389，对焦在 1704–1709。共享根文档中 HANDOFF 分支不同，audit-report 与 DELIVERY 一致。合入前分别核对确认文本、扫描失败与停止并发、会话恢复、保存失败和数据集契约。未尝试合并。
- **安全疑点 G1** 至今只读。F407 识别路径未见跨连接 BOOT 比较，现有替身不能证明重连作废旧位置。由控制负责人核对 RC2 重连契约、位置未知、独立硬件急停、两端限位，实机另需现场授权。软件回执不能证明物理停机。
- XY 需尺证书、独立两轴行程、相机外参、往返误差与留出复核。单标量入口不直接消费双轴候选，旧脚本仍有名义 320。拼接需真实图块的方向、暗角、周期纹理、边缘和整图成功率，局部校正未核验逆映射前不能替换定位图。
- 复检需真实前后图配准、人工掩码、金标准件和结构保护口径。现行亮暗阈值与结构交并比需重定。对焦需确认扫描后卡片触达、真实纹理焦栈、漂移、回差、稳定等待与用时。默认脚本不显示卡片。详见各专项记录。

---

## 以下为基线保留的历史交付

# 封面移除顶栏

2026-12-01。按 `D:\大创\ui-cover-fix-brief.md` 施工。工作树 `D:\大创\wt-ui-cover-fix`，分支 `feat/cover-no-nav`，基线 `feat/ui-merge-knob-camera` @ `de77a4593ba03d4ae02b44093e22bd94d7e1817c`。基线工作树干净，Python 与上一轮 S5 的 25 个 JavaScript 入口逐套对齐后才开始修改。

## 改动清单

- `MicroCleaningVision/webui/app.js` 在 `home` 不挂载顶栏，封面从视口顶部开始。返回封面时收起顶栏日志抽屉。离开封面后重新挂载原顶栏。桥状态刷新时保留封面 DOM，使长按目标在 4 秒内持续可用。
- `MicroCleaningVision/webui/pages.js` 与 `styles.css` 保留封面品牌、图片和「开始」。品牌标题接入原 4 秒长按与 PIN 流程。短按不解锁，点「开始」进入第 1 步扫描页面，不发送设备意图。
- `MicroCleaningVision/webui/qa/test-ui-merge-navigation.mjs` 验证封面顶栏节点数为零、品牌短按与长按、桥状态刷新后的长按连续性、日志抽屉收起和第 1 步入口。其余 10 页逐页验证原有顶栏、工具、停止入口和可见出口。徽标状态用例逐字节保留。原始导航回执含 11 页退出路径和封面测量值。

## 回归对照

| 检查 | 开工前 | 完工后 | 新增失败 / 跳过 |
| --- | ---: | ---: | ---: |
| Python 全量 | 872 + 390 子测试 | 872 + 390 子测试 | 0 / 0 |
| JS 组件与结构 | 94（10 套） | 94（10 套） | 0 / 0 |
| JS 浏览器 | 32（15 套） | 32（15 套） | 0 / 0 |
| 其中导航与徽标 | 2 | 2 | 0 / 0 |

每个 JS 入口的基线与完工数字均与上一轮 S5 一致。Python JUnit 测试身份逐项一致。定向导航先通过 2 项，补充日志抽屉断言和截图后随全量回归再次通过 2 项。所有浏览器证据来自本机 Mock 或替身环境。真实设备验收由现场接续。

## 原始证据

- [UI-COVER-FIX-EVIDENCE-20261201.zip](UI-COVER-FIX-EVIDENCE-20261201.zip) 内含基线和完工各 25 份 TAP 原文、两轮 Python 控制台输出与 JUnit、定向导航 TAP、浏览器原始 JSON、日志和图片、源码覆盖文件校验值及回放工具。`runs/cover-fix-comparison.json` 列出逐入口对照。`cover-no-header.png` 和 `cover-start-scan.png` 记录 1280×800 下的封面与第 1 步。工作树原始输出目录为 `MicroCleaningVision/output/qa/ui-cover-fix-20261201/`。
- [UI-COVER-FIX-FILES.sha256](UI-COVER-FIX-FILES.sha256) 记录本次全部源码、测试、文档与证据包的工作树字节 SHA-256，可用 Get-FileHash 对照。Git 入库按现有设置把文本换行规范为 LF。校验表自身的哈希可用 `Get-FileHash -Algorithm SHA256` 在本地单独计算。施工单 SHA-256 为 `f9c674d942eda1ae6f43a6665ec2f1ab2df84ae7a87f84a18d0112c1863759ce`。

## 复现

本机使用 Python 3.12.4、pytest 9.2.0、Node.js 24.15.0、Playwright 1.62.1 和 Edge 158.0.4370.45。基线在空白 `de77a45` 工作树执行，完工在修正工作树执行。两个工作树需要相同的 Python 环境。将证据 ZIP 解压到下述 `$bundle`，选择待测 `$root` 及 `$phase` 后运行。JS 回放会为每组创建快照，隔离旧测试的输出。沿用上次交付的 Windows 清理适配器，仅清理测试启动的 Mock 桥进程树。

```powershell
$root = 'D:\大创\wt-ui-cover-fix'
$bundle = Join-Path $env:TEMP 'mcv-cover-evidence'
$phase = 'final' # 在基线工作树填 baseline
$base = 'de77a4593ba03d4ae02b44093e22bd94d7e1817c'
$out = Join-Path $env:TEMP ('mcv-cover-replay-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path $out | Out-Null
Set-Location (Join-Path $root 'MicroCleaningVision')
$py = (Resolve-Path '.\.venv\Scripts\python.exe').Path
$env:PYTHONUTF8 = '1'
& $py -m pytest test/ -q --tb=short --basetemp (Join-Path $out "$phase-python-temp") --junitxml (Join-Path $out "$phase-python.xml") 2>&1 | Tee-Object (Join-Path $out "$phase-python.log")
if ($LASTEXITCODE) { throw "Python regression failed for $phase" }
$env:MCV_QA_PYTHON = $py
$env:MCV_PLAYWRIGHT_PATH = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\node\node_modules\playwright'
$ref = Get-Content -Raw -Encoding UTF8 (Join-Path $bundle 'reference\s5-comparison.json') | ConvertFrom-Json
$all = @($ref.final_js.path)
$groups = [ordered]@{
  a = @(0..11) + @(14,15)
  b = @(12,13,16,17,18,19)
  c = if ($phase -eq 'baseline') { @(20..24) } else { @(24) + @(20..23) }
}
foreach ($group in $groups.Keys) {
  $suites = @($groups[$group] | ForEach-Object { $all[$_] })
  & $py (Join-Path $bundle 'tools\mcv-ui-merge-run-js.py') --root $root --evidence $out --tag "$phase-$group" --baseline $base --adapter (Join-Path $bundle 'tools\gate5-owned-mock-cleanup.cjs') --process-helper (Join-Path $bundle 'tools\gate5-owned-bridge-process.py') @suites
  if ($LASTEXITCODE) { throw "JavaScript regression failed for $phase-$group" }
}
```

本次交付停在本地提交。推送与部署均未执行，由 Muse 接续验收。

---

# 主界面并入旋钮与相机

2026-11-30。施工单 `D:\大创\ui-merge-brief.md`。工作树 `D:\大创\wt-ui-merge2`，分支 `feat/ui-merge-knob-camera`。基线 `d7f397aeed9070ea9744db8a66453622d257ac48`，实现提交 `05c1f1ce7efe078494ed50bdca0f572f84cfb9c6`。旧参考树 `wt-ui-merge-main` 回读 `0033c6e`。本次只作本地软件交付，验收与部署由 Muse 接续。

## 操作结果

- 11 个注册页面共用常驻顶栏。Logo 点按回主页，长按 4 秒进入既有 PIN 维护。五步按钮只切页面，未到步骤显示置灰原因。封面主体唯一操作为「开始」。两个工具入口在顶栏常驻，返回时恢复来源页面、流程步和审核或复检模式。
- 手动控制页左侧使用工作页的相机状态和帧，右侧挂载原 `TouchKnobElement`，方向点动在折叠区。旋钮、方向键和读数共用桥的武装与位置。持续和一次性武装、人工归零、停止、超时和双限位各走既有契约。1024×600 横屏浏览器验证了相机区和旋钮盘可以同屏看到。
- 实时画面页使用工作页发布的预览帧，提供拍照、去手动和回扫描步。工具导航无设备意图。首次相机未开启时显示对应状态，由操作员在工作页显式打开相机。暂停预览时不把拼接全图当作实时帧。
- Python 只在 `demo/web_bridge.py` 增加一条现有 `/api/intents` 接线。拍照从桥已发布的预览取 PNG，复用 `demo.run_package.export_image`，存入运行输出的 `camera-captures/`。文件名和回执记录 `camera` 或 `mock`，写盘与运动状态锁分开。无帧拒绝存证。未引入第二套取帧、文件写入器、相机参数或新 URL 路由。

## 改动清单

- 生产 18 个。`MicroCleaningVision/demo/web_bridge.py` 及 `MicroCleaningVision/webui/` 下的 `adjust.js`、`annotation.js`、`app.js`、`camera-view.js`、`delta8.css`、`flow.js`、`index.html`、`knob-controls.js`、`knob-test.js`、`live-view.js`、`loop.js`、`manual-control.css`、`manual-control.js`、`pages.js`、`slide-align.js`、`styles.css`、`treatment.js`。
- 测试 7 个。新增 `qa/test-ui-merge-navigation.mjs`、`qa/test-ui-merge-live.mjs`。更新手动页原五例与现行组件或滚动断言，涉及 `qa/test-real-jog-console.mjs`、`qa/test-touch-scroll-delta12.mjs`、`docs/test-components-delta8.mjs`、`docs/test-touch-scroll-delta10.mjs`、`docs/test-touch-scroll-delta11.mjs`，保留各入口的测试数量。
- 文档与证据 11 个。包括本记录、受影响的项目记忆、进度与提交日志、机器快照、证据包和文件清单。完整路径见 [UI-MERGE-FILES.sha256](UI-MERGE-FILES.sha256)。

## S0 与 S5

| 类别 | S0 通过 | S5 通过 | 新增失败 / 跳过 |
| --- | ---: | ---: | ---: |
| Python 全量 | 872 + 390 子测试 | 872 + 390 子测试 | 0 / 0 |
| JS 组件与结构 | 94（10 入口） | 94（10 入口） | 0 / 0 |
| 浏览器（现行及兼容） | 29（13 入口） | 32（15 入口） | 0 / 0 |

Python JUnit 比对保留全部 872 个测试身份。浏览器新增 2 项导航和桥模式验证、1 项实时画面和拍照验证。手动页保留 5 个用例，替身串口确认持续武装后旋钮与方向按钮共用账本，Z 请求 5000 步实际发送 `PULSEZ 4990 UP`，请求标识与削边回执匹配。软件上验证一次性确认、取消零串口、同连接 STOP、双限位和计数边。一张 Mock 预览保存前后 PNG 字节一致。

| 入口 | S0 | S5 |
| --- | ---: | ---: |
| `webui/docs/test-components-delta5.mjs` | 5 | 5 |
| `webui/docs/test-components-delta6.mjs` | 20 | 20 |
| `webui/docs/test-components-delta7.mjs` | 10 | 10 |
| `webui/docs/test-components-delta8.mjs` | 13 | 13 |
| `webui/docs/test-bench-components-delta8.mjs` | 5 | 5 |
| `webui/docs/test-components-delta9.mjs` | 12 | 12 |
| `webui/docs/test-components-delta10-pages.mjs` | 9 | 9 |
| `webui/docs/test-components-delta10-routing.mjs` | 1 | 1 |
| `webui/qa/test-touch-knob.mjs` | 18 | 18 |
| `firmware/common/compat/stage1/tests/test_repository_layout.mjs` | 1 | 1 |
| `webui/docs/test-delta10.mjs` | 1 | 1 |
| `webui/docs/test-editor-delta7.mjs` | 1 | 1 |
| `webui/docs/test-slide-align-delta9.mjs` | 1 | 1 |
| `webui/docs/test-slide-align-delta91.mjs` | 1 | 1 |
| `webui/docs/test-touch-scroll-delta10.mjs` | 1 | 1 |
| `webui/docs/test-touch-scroll-delta11.mjs` | 1 | 1 |
| `webui/docs/test-touch-scroll-delta9.mjs` | 1 | 1 |
| `webui/docs/test-touch-scroll-delta91.mjs` | 1 | 1 |
| `webui/docs/test-treatment-delta8.mjs` | 1 | 1 |
| `webui/qa/test-dataset-upload-delta12.mjs` | 2 | 2 |
| `webui/qa/test-real-jog-console.mjs` | 5 | 5 |
| `webui/qa/test-touch-knob-bridge.mjs` | 12 | 12 |
| `webui/qa/test-touch-scroll-delta12.mjs` | 1 | 1 |
| `webui/qa/test-ui-merge-live.mjs` | 新增 | 1 |
| `webui/qa/test-ui-merge-navigation.mjs` | 新增 | 2 |

## S4 逐页说明

以 `d7f397a` 为改前。按同一状态同时可见的说明块计行，`<br>` 分行。每行按 Unicode 字符含空格和标点计数。标题、按钮、参数标签、设备状态、位置数字、来源标识、实时结果和弹窗单列核对。工作、审核、报告、处理台、滑动微调按页面所能进入的状态计最大值。置灰原因作为公共顶栏状态另外检查。

| 注册页 / 状态 | 改前最多说明行 | 改后最多说明行 | 本轮处理 |
| --- | ---: | ---: | --- |
| home | 4 | 2 | 去掉铺满封面的触发提示和并列装饰字，保留课题副标题与示意图说明 |
| work / 常规 | 9 | 4 | 去重复简介和固定设备模式，保留人工对位、脉冲账本、模拟扫描及归档说明 |
| work / 微调对位 | 5 | 5 | 缩短对位状态、归零异常、目标入口和一次性武装提示 |
| work / 微调确认 | 3 | 4 | 拆开继续与撤销说明，保留账本、反向回退和人工确认 |
| detect | 1 | 0 | 去掉建设中说明，使用相机实时状态 |
| review / 审核 | 4 | 2 | 缩短目标详情、补标和只读名单说明，去掉重复的动作引导 |
| review / 复检 | 3 | 3 | 缩短坐标复检与清洗率定义，保留 Mock 面积来源 |
| monitor | 1 | 1 | 缩短未开放说明 |
| report / 空态 | 1 | 1 | 缩短报告何时生成 |
| report / 有结果 | 6 | 4 | 删除与按钮及复检来源重复的说明，精简计算式与均值口径，保留纳入与排除事实 |
| jog | 3 | 2 | 保留人工计数零点、归零前确认 Z 位于最低点，使用桥实时位置与边界回执 |
| gallery | 2 | 2 | 缩短内部演示及滑动微调说明 |
| annotation | 6 | 5 | 合并拖顶点修改与边中点加点提示，保留长按顶点删除 |
| treatment | 3 | 3 | 缩短脉冲证据来源及进入微调的说明 |
| slide-align | 4 | 5 | 拆分移动确认和账本坐标说明，缩短范围后缀 |

复核本轮最接近长度上限的行。滑动微调的旧目标示意范围在两轴窗口后缀缩短后最多 30 字。微调异常态合并后的归零说明最多 28 字。报告计算式和均值分别成行。手动页的计数零点和归零文案分别为 `计数零点（人工）· 非物理限位` 和 `人工归零前，确认 Z 已在最低点。`。

额外安全核对：公共顶栏保留每个未达流程步的可见原因。手动页保留上、下限位各自的 fitted 与触发状态、到边未动、削边请求与实际步数、吞格记录。微调的归零、确认和撤销说明及现有操作边界保留。没有新建说明页，未转移说明文字。

## 原始证据及复现

- [原始证据 ZIP](UI-MERGE-EVIDENCE-20261130.zip) 包含 S0 至 S5 的原始 TAP、Python 输出与 JUnit、路由结果、串口替身记录、保存的 Mock 帧和浏览器截图。包内 `EVIDENCE.sha256` 用于逐文件复核。`runs/s5-comparison.json` 是逐套对照及保护路径结果。S5 定稿日志为 `runs/s5-released-{a,b,c}-*.tap.log`，导航夹具补跑见 `runs/s5-navigation-final-*.tap.log`。补跑只增加了等待处理台已挂载的条件，生产源码与其他最终回归字节一致。
- 先在 `MicroCleaningVision/` 使用项目 `.venv`。本机用 Python 3.12.4、Node 24.15.0、pytest 9.2.0 和本机 Edge，Playwright 通过 `MCV_PLAYWRIGHT_PATH` 指定。下面的 Python 命令在基线和实现提交各运行一次，分开输出目录。

```powershell
$out = 'output/qa/ui-merge-replay'
New-Item -ItemType Directory -Force -Path $out | Out-Null
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONIOENCODING = 'utf-8'
& .\.venv\Scripts\python.exe -m pytest test/ -q --tb=short --basetemp "$out/python-temp" --junitxml "$out/python.xml"
```

解压证据包后，由仓库根执行下列 PowerShell。`$bundle` 取解压目录，`$env:MCV_PLAYWRIGHT_PATH` 取可用的 Playwright 模块目录。隔离复制用于防止旧测试覆盖历史截图和汇总。`gate5-owned-*` 为仓库此前验收使用的仅替身子进程清理适配，不修改测试或产品运行源码。

```powershell
$root = (Get-Location).Path
$out = Join-Path $root 'MicroCleaningVision/output/qa/ui-merge-replay'
New-Item -ItemType Directory -Force -Path $out | Out-Null
$suites = @((Get-Content -LiteralPath "$bundle/runs/s5-comparison.json" -Raw | ConvertFrom-Json).final_js.path)
& "$root/MicroCleaningVision/.venv/Scripts/python.exe" "$bundle/tools/mcv-ui-merge-run-js.py" `
  --root $root --evidence $out --tag replay `
  --baseline d7f397aeed9070ea9744db8a66453622d257ac48 `
  --adapter "$bundle/tools/gate5-owned-mock-cleanup.cjs" `
  --process-helper "$bundle/tools/gate5-owned-bridge-process.py" @suites
```

复跑 S0 时在 `d7f397a` 干净检出中用上述脚本，入口取 `baseline_js.path`。文件清单记录 Git 存储字节和本机工作树字节的 SHA-256，便于在不同换行配置下复核。清单自身单独核验。

## 回归记录与边界

- S0 初轮 Windows `taskkill` 清理失败，已有适配恢复全部现行用例。旧 Delta 1、3、4 断言历史已退役页面状态，实测 15 个存量失败，与树移植记录一致。原始输出保留。
- 首轮旧脚本覆盖了四份本机历史汇总。已从同版运行目录恢复 Delta 10 交互和 Delta 12 滚动两份汇总。Delta 12 上传的两份旧正式 JSON 未找到同批可核验副本。旧正式 TAP 和图片仍可见，本轮生成的四份汇总另存于 `runs/s0-initial-external-results/`。
- S5 首轮抓到滚动规则重复、只读清单词缺失、手动页懒加载就绪时序，以及徽标夹具的 SSE 断线竞争。最终保留原断言所保护的行为，补回只读标识，等待手动页就绪，明确控制状态夹具。小屏目视发现旋钮盘需滚动才能看到，调整了右列小屏布局并加入实测断言。中间原始失败日志保留。
- 固件、串口发送层、维护本机配置、`knob-test.html`、`touch-knob.js` 与点动控制器差异为零。未推送、部署或连接真实设备，本机 Mock、摄像头替身和串口替身结果仅用于软件验收。

---

# 旋钮会话免逐笔确认、Z 削边与计数交付

2026-11-30。工作树 `D:\大创\wt-knob-fix`，分支 `feat/knob-fix-confirm-clip`。实现提交 `04e0a54db0aea00156fe3b4aea592a3970abd2a8`。

## 基线回读

施工单原基线 `df5f4eb1321a36874d2a6b1c95fb0ffb2bd5d972`。按用户确认更新为 `feat/knob-session-arm` 当时实际尖端 `5acb928ee9df3fb68514ce71a092495bbeb25e86`。该提交只核验既有交付证据，差异为根 `DELIVERY.md`、`project_state.yaml`、两份进度日志与 `EXPERIMENTS.md`，生产和测试源码均一致。新工作树在任何源码改动前回读该 SHA，且用下表数字确认基线。

## 生产与测试文件

- 生产 6 个。桥与控制器为 `MicroCleaningVision/demo/{web_bridge,manual_jog,jog_panel,motion_mode}.py`。组件与测试页为 `MicroCleaningVision/webui/{touch-knob,knob-test}.js`。
- 测试 4 个。新增 `MicroCleaningVision/test/test_web_bridge_knob_fix.py`，既有 `MicroCleaningVision/test/test_web_bridge.py` 只更新成功日志的毫米断言。前端用例更新在 `MicroCleaningVision/webui/qa/{test-touch-knob,test-touch-knob-bridge}.mjs`。老点动控制台测试源码逐字节一致。

## 执行口径

- 独立旋钮页发送的点动带 `args.source="knob"`。执行端同时核对活跃 session 和旋钮来源，才使用会话授权。每笔仍经过自身的行程、固件上限和链路门。开串口前的审计与桥日志区分会话授权和人工逐笔确认。
- 一次性武装、未武装、未标记的老点动和主界面沿用原确认或拒绝路径。源标记无法进入处理或微调路径。归零仍用原确认。执行前已过期的会话返回或记录 `JOG_NOT_ARMED`，不会开串口。
- Z 削边范围只覆盖独立旋钮的标记请求。老控制台既有 Z_RANGE 和行程行为继续保留。已知计数位置在界内，输入、串口配置和原请求单笔上限通过后，才允许将目标按 [0,20000] 钳位。大于固件单笔上限的原请求仍整条拒绝。

| Z 旋钮结果 | 判定 | 运动与会话 |
| --- | --- | --- |
| 完整执行 | 目标在计数行程内 | 发送原步数，成功回执后记账，会话保留 |
| 削边执行 | 目标越界且边界仍有余量 | 仅发送当前位置到边界的差值，并记请求及实际步数，会话保留 |
| 到边未动 | 钳位后的目标等于当前位置 | 0 步，无串口打开和运动账本增量，会话保留且不刷新 15 秒空闲时间 |

- 旋钮页按请求标识匹配桥回执。逐笔显示轴向、入笔格数、档位、步数和毫米。Z 每毫米 1000 步，XY 每毫米 320 步。超封顶格数按发笔批次累计，账本已知到边时吞掉的同向格数另记，反向照常。已进入队列的输入按落定时可用的计数位置复核。位置区仅用施工单要求的一句说明界定人工零点和计数行程。
- XY 的会话授权保留逐笔请求绑定、一次性令牌、发送门和原安全评估。授权审计写 `authorization: knob_session`，不把会话放行登记成逐笔人工确认。已持有确认的旧路径与同连接 STOP 保留原链路。

## 基线与完工

| 项目 | 5acb928 基线 | 完工 | 新增失败 |
| --- | --- | --- | --- |
| Python 全量 | 855 通过，390 子测试通过，98.68 秒 | 872 通过，390 子测试通过，89.93 秒 | 0 |
| JS 旋钮组件 | 14/14 | 18/18 | 0 |
| JS 旋钮桥端浏览器 | 10/10 | 12/12 | 0 |
| JS 旧点动控制台 | 5/5 | 5/5 | 0 |

JUnit 逐项比对确认原 855 个测试全部保留，新增 17 个旋钮测试。最终四组失败、错误和跳过均为 0。

从 `MicroCleaningVision/` 执行。两轮均使用独立 `--basetemp`，Python 与使用同一串口替身的浏览器组串行。浏览器脚本默认的临时 Playwright 路径在本机不存在，首次仅在模块加载阶段退出。使用脚本支持的 `MCV_PLAYWRIGHT_PATH` 指向本机预装的 Playwright 后补跑，源码保持原样。基线和完工的原始记录保存在本机忽略目录 `MicroCleaningVision/output/qa/knob-fix-20261130/`。

~~~powershell
$e = 'output/qa/knob-fix-20261130'
$run = 'baseline' # 完工取 final
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:MCV_PLAYWRIGHT_PATH = Join-Path $env:USERPROFILE '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'
python -m pytest test/ -q --tb=short --basetemp (Join-Path $e "$run-temp") --junitxml (Join-Path $e "$run-python.xml")
node --test webui/qa/test-touch-knob.mjs
node --test webui/qa/test-touch-knob-bridge.mjs
node --test webui/qa/test-real-jog-console.mjs
~~~

| 验收项 | 直接证据 |
| --- | --- |
| 活跃旋钮会话免确认，并保留一次性、未武装、老入口和超时通路 | `python -m pytest test/test_web_bridge_knob_fix.py -q`，17 通过。两轴覆盖提交后领取前过期，以及审计落盘后、开链前过期。 |
| Z 削边 1000 → 50、到边 0、原上限及其他拒绝仍生效 | 同一 Python 专项 17 通过。替身验证 Z 请求下行 1000 实发 50，零步不打开串口、不改运动账本、不中断有效会话也不延时。 |
| 组件吞格、反向、合并丢格与记录区 | `node --test webui/qa/test-touch-knob.mjs` 18/18，`node --test webui/qa/test-touch-knob-bridge.mjs` 12/12。 |
| 每笔统一记录、毫米、桥审计和人工零点说明 | Python 专项 17 通过，旋钮桥浏览器 12/12，老控制台 5/5。 |

测试先行原始结果为 `red-python.log`（15 失败、2 通过）和 `red-touch-knob.log`（4 失败、14 通过）。最终对照的本机证据哈希如下。

| 文件 | SHA-256 |
| --- | --- |
| `baseline-python.xml` | `dc1960237da6c628c3ce0a9193f0e70831a34c7fc0e51420d3158b9edb36025f` |
| `final-python.xml` | `17f813d4944436b622713304f539129c5ae821ddba3b6542bb25c2489a8c3869` |
| `final-touch-knob.log` | `710e7a5b922dd13096fdb3b541f4cdd5a35e81de05f0a05bf9265a4547b21573` |
| `final-knob-bridge.log` | `7e288c111db0d980abc503937cc9639732e54c408a17a3c10fa0d9a733727cf6` |
| `final-jog-console.log` | `0ffbeabd623b0a5b6ec21504921ded8bf0091efe49b3944763da56be923401af` |

## 未尽事项

软件验证使用 Mock 和串口替身。Muse 负责验收与部署，部署后由 ark 复测真实手感、计数行程与 STOP。提交保留在本地分支。

---

# 旋钮持续武装会话与合并封顶修复

2026-11-28。工作树为 `D:\大创\wt-knob-session`，分支为 `feat/knob-session-arm`，基线为 `0033c6e0b3c78dcceabb26f406b562ed69dfc71f`。实现提交为 `47add78bdfa40f8763e7d394d7f3f6670ea68466`，本文件随交付记录提交。

## 生产与测试文件

- `MicroCleaningVision/demo/manual_jog.py`、`demo/jog_panel.py`、`demo/web_bridge.py`。在当前活动控制器上保存武装模式和计时。Web `arm` 缺省或 `{}` 仍只授权一笔，精确 `{"mode":"session"}` 才进入会话。其他参数返回 `INVALID_ARGS`。XY/Z 逐笔沿用原人工确认。
- `MicroCleaningVision/webui/touch-knob.js`、`webui/knob-test.js`。旋钮页提供「武装（持续）」和「一次性武装」，显示桥返回的 `arm_mode` 与空闲秒数。删除自动补武装。待发显示和发送共享同一封顶公式。
- `MicroCleaningVision/test/test_web_bridge_arm_session.py`。注入时钟、使用 Mock F103，覆盖两轴连续点动、一次性武装、超时、失败和异常解除、未知位置、流程隔离、状态字段和停机。超时测试无需等待 15 秒。
- `MicroCleaningVision/webui/qa/test-touch-knob.mjs`、`webui/qa/test-touch-knob-bridge.mjs`。覆盖上限、恢复、状态窗口、连续武装、恢复中途换会话及重叠请求。
- 工作树根 `DELIVERY.md`、六份项目记忆、`MicroCleaningVision/project_state.yaml` 和两份进度日志同步本分支的软件结果。

## 会话与拒绝码

- 会话最后一次 arm 或 jog 启动后空闲 15 秒解除。state 和意图入口惰性检查，发送确认与运动继续走既有 worker。state 中 `arm_idle_remaining_s` 向下取整，非 session 为 `null`。超时后的 XY/Z 请求都返回 `JOG_NOT_ARMED`。一次性 XY 未武装仍走旧 worker 返回通路。
- 显式 disarm、STOP、reset、未知位置、失败及已有流程解除会终止会话并记录原因。忙时 disarm/reset 立即解除会话，既有 `BUSY` 仍表示本次流程命令被拒绝，不撤回已启动的点动。STOP 继续走原有同连接路径。
- XY 单笔固件上限拒绝码为 `JOG_STEPS_OVER_FIRMWARE_CAP`。下游单段关卡上限码是 `LEG_STEPS_OVER_CAP`。人工处理 D10 合成移动在参数入口用 `INVALID_MOVE` 拒绝超过 20000 步的轴。现行 XY 没有独立软行程拒绝码，`leaves_soft_limits` 只用于规划描述。Z 继续使用 `Z_RANGE`、`JOG_STEPS_OVER_FIRMWARE_CAP`。双限位和 `Z_HOME_NOT_ENABLED` 沿用原契约。

## 旋钮合并与恢复

每笔步数取「档位 × 格数」「档位 × 4」和轴绝对上限三者最小值。Z 上限 10000，XY 上限 6400。V1 测试 6.1.2 的 X 轴 320 档 5 格由 320 改为 1280。6.1.4 的快转升档 1600 档 3 格由 1600 改为 4800。浏览器原先验证自动补 arm 的流程改为连续会话直接刷新队列，另保留一次性武装覆盖。

页面收到发送失败时保留桥的错误码和消息，恢复原方向与格数。同方向叠加，反方向的待发优先。失败后暂停，避免网络结果不明时自行重发。保留 `declinedInFlight`，由 stop/reset/disarm、拒绝确认及桥会话更换阻止迟到失败恢复旧笔。桥会话更换清掉旧队列与暂停，重叠请求全部结束前保持 busy。

## 验证

默认在 `MicroCleaningVision/` 执行，浏览器测试中的 Real 路径使用串口替身。有效基线在源码改动前完成，输出与 JUnit 在本工作树忽略目录 `MicroCleaningVision/output/qa/knob-session-verified-20261128/`。

| 验证 | 未改源码基线 | 完工 | 新增失败 |
| --- | --- | --- | --- |
| Python 全量 | 831 通过，368 子测试通过 | 855 通过，390 子测试通过 | 0 |
| 旋钮组件 | 7 通过 | 14 通过 | 0 |
| 旋钮页与桥浏览器 | 2 通过 | 10 通过 | 0 |
| 老点动控制台浏览器（相关回归） | 5 通过 | 5 通过 | 0 |

实际命令使用同一套发现规则和隔离临时目录。基线与完工分别取 `baseline` 和 `final`：

~~~powershell
$e = 'output/qa/knob-session-verified-20261128'
$run = 'baseline'
New-Item -ItemType Directory -Force -Path $e | Out-Null
python -m pytest test/ -q --tb=short --basetemp (Join-Path $e "$run-temp") --junitxml (Join-Path $e "$run-python.xml")
node webui/qa/test-touch-knob.mjs
node webui/qa/test-touch-knob-bridge.mjs
node --test webui/qa/test-real-jog-console.mjs
~~~

同一未改树的另一轮全量曾报 `ZLimitsReserveMockTests.test_both_false_omits_z_limits_rejects_home_z_and_keeps_jog_chain_unchanged` 在归零后 arm 返回 `POSITION_UNKNOWN`（830 通过、1 失败）。该项在改码前单跑通过，也在本单独立基线通过。另两轮预跑分别遇到默认临时目录清理拒绝访问，以及 `--basetemp` 父目录缺失加串口替身资源竞争。原始异常日志保留，新增失败以独立全绿基线逐项对照。

测试先行记录见同一忽略目录的 `red-python.log`、`red-takeover-python.log`、`red-js-bridge-session.log`、`red-js-bridge-overlap.log`。最终 JUnit 对照保留了基线的 831 个测试，新增的 24 项均属会话测试。旋钮浏览器首轮为 9 通过、1 失败，原因是新增断言把旧 XY 的后台拒绝当成 HTTP 同步拒绝。保留第二格 XY 不发请求的断言，用 Z 请求验证同步错误码，完整复跑全部 10 项通过。首轮结果保存在 `final-js-bridge-initial.log`。

## 未尽事项

后续验收与部署由 Muse 负责。微型电脑上的真实旋钮手感、方向、连续调焦、超时与急停需要现场复验。固件、串口协议、transmit 武装门、限位逻辑、现行主页面及本机配置在本单范围外。本分支仅本地提交。

## 2026-11-29 续接验收

本次进入工作树时 HEAD 已为 `df5f4eb1321a36874d2a6b1c95fb0ffb2bd5d972`，包含实现 `47add78` 和上述交付记录。保留这两笔提交及原有 11 份未跟踪测试日志；没有回退、rebase 或重新改写实现。基线沿用并核验此前未改源码的原始日志，本次复跑不能冒称在 `0033c6e` 上重新运行的基线。

| 本次复跑（源码 df5f4eb） | 结果 | 对照基线的新增失败 |
| --- | --- | --- |
| `python -m pytest test/ -x -q --tb=short --basetemp output/qa/knob-session-audit-20261129/python-temp --junitxml output/qa/knob-session-audit-20261129/python.xml` | 855 通过、390 子测试通过；197.47 秒 | 0 |
| `node webui/qa/test-touch-knob.mjs` | 14 通过，0 失败 | 0 |
| `node webui/qa/test-touch-knob-bridge.mjs` | 10 通过，0 失败；67.00 秒 | 0 |

Python 与桥页本轮输出分别在 `MicroCleaningVision/output/qa/knob-session-audit-20261129/python.log`、`js-bridge.log`；组件测试本轮直接输出到终端，既有完工原始日志仍为上一证据目录的 `final-js-unit.log`。这些忽略目录中的原始文件只在本机，未推送。再次按 `classname::name` 对照 JUnit：831 个基线测试全部保留，缺失 0，新增 24；本轮失败、错误、跳过均为 0。未重复运行旧控制台的 5 项相关回归，上表之前的 5→5 属于 11-28 的实测结果。

证据路径补充：旧控制台基线日志实际在工作树根 `DELIVERY-knob-session.baseline-js-console.log`（5 通过），并非上一节的忽略目录。下表 SHA256 为本次直接读取文件所得；历史 `review-python.log/xml`、`review-timeout-routing.log` 是早期诊断，未被当作本次验收结果，也未删除。

| 原始文件 | SHA256 |
| --- | --- |
| `knob-session-verified-20261128/baseline-python.xml` | `36175f0dadcb48515f81a8ca65e7353819377a5e524c4a0cab2608ce04793fff` |
| `knob-session-verified-20261128/final-python.xml` | `c473e68b297ef4b9b679c0b3d6fa378da1d6402c4818debe7ad88b616643e95b` |
| `knob-session-audit-20261129/python.xml` | `f590ce29329188680fd52b41a7d8538c58f352b1cad9a2d09fb6a354a952782d` |
| 根目录 `DELIVERY-knob-session.baseline-js-console.log` | `79210ba76e63506f5d85d8e6213282e53c93f0a688fce9b9623fecdd3efbf1e6` |

前三项相对于 `MicroCleaningVision/output/qa/`。生产与测试源码本次无需补修，仅补本验收节、项目实验索引、机器快照和两份进度日志。相对 `0033c6e` 核对：固件、整个串口目录（含 `stage2_link.py`）、`pages.js` / `app.js` / `motion.js`、`tools/kiosk/kiosk.local.json` 均零差异；本次未操作其他工作树、推送或部署。
