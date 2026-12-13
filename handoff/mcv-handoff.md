# 微纳 3D 打印聚焦显影设备｜本地 Agent 完整交接

**2026-12-13 · 内部交接 · 负责人 ark**  
[仓库 fangfangzhouhang/3d](https://github.com/fangfangzhouhang/3d)　项目目录 `MicroCleaningVision/`　[复审快照 bf03149](https://github.com/fangfangzhouhang/3d/tree/bf0314997fce91aa4f3be7c62d55d0f1b697d31d)

> **状态为暂缓验收。** 六步离线流程已经走到报告保存与逐团账本。独立审核仍能让受损结构被判合格、拼接错位被接受、对焦锁到副峰。项目没有合入 main，未获接机、部署或合并授权。负责人侧第二份亲验报告仍待收到。先把同版本的结果对照好，再由 ark 裁决。

## 给本地主对话的第一条消息

把 `mcv-handoff.zip` 单独解压到仓外空目录，向主对话提供实际目录和下列文字。若只有本文件，请先让它能访问指定 Git 快照中的四件套及工单。包内 `context/STATUS.md` 补记了交付推送结果，仓内封版原文仍记录文档提交前的 `94d2d1f`。其余四份与封版原文相同。文中概述、历史批准和旧工单均不替代本轮确认。

```text
你接管大创项目 fangfangzhouhang/3d 的本地主对话，只指挥、收结论。本次仅恢复上下文，各项材料在仓库外单独解压的交接包中。先依次完整读包内 context/GOAL.md、context/STATUS.md、context/DECISIONS.md、context/HANDOFF.md，再读 STATUS 指向的施工单。不可用根目录旧 HANDOFF.md 代替。资料缺失请写明缺口。
读完请用不超过十行复述当前进度、分支与版本、下一步、阻塞、距 GOAL 的差距，区分交接日快照和现场实查。然后停下等我（ark）确认。新会话、压缩后或记忆模糊时都照做。确认前不派工、不核对 Git、不执行脚本、不写仓。
确认后按当次授权，读根目录及 MicroCleaningVision/ 的 AGENTS.md、collab/协作模式.md，由隔离窗口完整读六份长期记忆和两份日志，核对版本与证据，再按需查 ops/本地接管与离线复验.md。集成封版 integration/kiosk-six-step@bf03149 仅供复审，四支保留，第 1 步暂缓验收，未合 main，未验实机，负责人亲验报告待收到。若另派盲审，须隔离新对话，禁发本包和既有结论。不得用交接包覆盖本地仓。旧施工单不自动重开，本次未授权修复、提交、推送、合并、清理、扫描串口或连接实机。
```

**新会话读完五份就停。** 固定 Git 入口依次为 [目标](https://github.com/fangfangzhouhang/3d/blob/bf0314997fce91aa4f3be7c62d55d0f1b697d31d/context/GOAL.md)、[封版状态](https://github.com/fangfangzhouhang/3d/blob/bf0314997fce91aa4f3be7c62d55d0f1b697d31d/context/STATUS.md)、[决策](https://github.com/fangfangzhouhang/3d/blob/bf0314997fce91aa4f3be7c62d55d0f1b697d31d/context/DECISIONS.md)、[接手规程](https://github.com/fangfangzhouhang/3d/blob/bf0314997fce91aa4f3be7c62d55d0f1b697d31d/context/HANDOFF.md)、[施工单](https://github.com/fangfangzhouhang/3d/blob/bf0314997fce91aa4f3be7c62d55d0f1b697d31d/context/大创-施工单-四模块修复与触摸屏六步整合-20261212.md)。只读恢复时明确哪些是交接日已知、哪些是现场已查、哪些暂时无法复核。等 ark 确认后再按授权安排工作。

## 给 ark 的交接摘要

这套软件用于打印件后处理。欠显会留下未固化材料，过显会损伤固化结构，两者都算失败。优先核对落点精度，再看剂量和复检。旧代码的“污染”“清洗”沿用早期代理实验名称。正式流程保留人工标点与微调。2027 年 3 月的分级演示仍需要实物证据。

[交付记录](https://github.com/fangfangzhouhang/3d/blob/bf0314997fce91aa4f3be7c62d55d0f1b697d31d/DELIVERY.md)开头对应本次版本，后段与根目录 `HANDOFF.md` 保存早期原文。四支从 `main@b748f3d` 独立开发，在指定反例修复后逐支合入 `integration/kiosk-six-step`。ark 随后追加独立盲审，审核者回到四个冻结提交另造反例。现存集成分支只供复审。**不得从“已经集成”推断“算法准入”。**

| 接手判断 | 已有证据 | 未决问题与处理边界 |
|---|---|---|
| 1C 复检先查 | 原亮度、断条、同图换号例及 120 团测试通过 | 闭环切开、断条并丢失小岛仍过金标准。局部提亮还有误报。不能据此自动判实物合格或补喷 |
| 1B 拼接暂缓 | 原周期例、压力和全尺寸离线复算通过 | 局部噪声下 408/412/420 px 均可错收 360 px。重扫两次检查点均写失败时可能恢复旧图。对齐图仅供复查 |
| 1D 对焦暂缓 | 原 72 例、压力及指定篡改测试有记录 | 双峰可错 45 µm，删除目标字段再换号可保存。不能把副峰末帧复核当作找对主峰的证据 |
| 1A 标定仅认可指定例 | 普通测微尺及随机纹理样例均优于 0.5% 要求 | 超搜索范围的周期纹理会给出反向候选。跨轴去重范围待裁决。维护确认只用于量测，不改真实定位 |
| 1E 与六步可离线复审 | 排除重启单修，Mock 走到报告，异常出口与 17 张截图有据 | 失败或需复核可人工跳过、强制继续并留痕。保存成功不能替代复检通过。未证实真实回位、实际去除和结构保护 |

**核对资料。** [盲审报告原件](https://github.com/fangfangzhouhang/3d/blob/bf0314997fce91aa4f3be7c62d55d0f1b697d31d/acceptance/blind-audit/INDEPENDENT_AUDIT.md)和[两份报告对照](https://github.com/fangfangzhouhang/3d/blob/bf0314997fce91aa4f3be7c62d55d0f1b697d31d/acceptance/report-comparison.md)分开保存。对照时保留原文，列版本、输入、预期、观测、判断、证据和差异。第二份未收到时保持待收到。作者自测与七阶段离线复跑不算第二份。只有 ark 能决定分歧、修复范围、最终合并与实物操作。

**版本与证据。** 2026-12-13 05:40 UTC，交接端六个分支与 GitHub 一致。集成封版 `bf0314997fce91aa4f3be7c62d55d0f1b697d31d` 已推送，代码复验节点为 `e8dd9c52c13851333e00eedfccde445079810c29`。当时 Python 1159 主测试和 412 子测试，保留基线 974/974，HTTP 4+7，Web 49/49，合成专项 102+6。见[复验记录](https://github.com/fangfangzhouhang/3d/blob/bf0314997fce91aa4f3be7c62d55d0f1b697d31d/acceptance/verification-e8dd9c5.md)及[截图索引](https://github.com/fangfangzhouhang/3d/blob/bf0314997fce91aa4f3be7c62d55d0f1b697d31d/acceptance/six-step/README.md)。数据只涉及合成、Mock 和协议替身。交接时未重跑设备或算法验收。六个完整 SHA 在后文“版本快照”。

**现场边界。** 桥为 Python 标准库与 pyserial，触摸屏为 Web kiosk，STM32F407 为当前目标。微型电脑为 Win10、i3-5005U、4 GB、无 GPU。单目相机 3088×2064，已有光学尺度 0.2854 µm/像素、放大约 8.41 倍、景深约 6 µm。XY 名义 320 步/mm 仍待实标。Z 1000 脉冲/mm，绝对软限位 0–20000 脉冲。所有尺度来自配置或标定记录。历史环光亮度不均和拼图撕裂需实图复核。未授权时仅准使用获准的离线替身，禁止扫描串口、连接设备、改动安全链或由模型、自然语言发起运动和喷射。G0 未验收，G1 重连疑点只读上报。

**类别来源。** 以已固化结构为保护锚点。类别为 0 已固化、1 未固化、2 基底、255 不可判，覆盖优先级为忽略、已固化、未固化、基底，未覆盖填 255。GOAL 提到的 [classes_v2.json](https://github.com/fangfangzhouhang/3d/blob/6772a3cd48b31ed95cac6f76b4fb50c51daea03b/MicroCleaningVision/experiments/cured_uncured/configs/classes_v2.json) 来自独立 `exp/cured-uncured-framework@6772a3cd48b31ed95cac6f76b4fb50c51daea03b`，SHA-256 为 `d349471401c083c1ba0f1fd7c261437a77a645ddac87dd6900ee96fa3f25e06d`。该文件未入本次 main 或集成树，未随包分发。禁止作为生产定位输入。真实采集组仍为零，模型为接口桩，B2 入库由 ark 负责。

**本地保护。** 游戏本在线状态和可写性待现场核实。保留 `D:/mcv-z-build` 占用 main 的旧工作树、未提交固件、`kiosk.local.json` 与 `data/`。云端备份引用不会随普通克隆同步。包中没有 Git 历史、生产源码树和部署目录，不能覆盖本地仓。历史配置、命令与联系人都不代表本次有权使用或外发。

## 使用这份长文

以下五章整合了包内的协作、资料索引、验收、页面和离线复验指南。可按标题检索。需执行时先满足确认与范围授权。本文只供正式接手人员，禁止发给盲审窗口。

| 章 | 查找内容 | 主包内独立页 |
|---|---|---|
| 1 | 角色分工、确认、写回、停机与清理 | `collab/协作模式.md` |
| 2 | 项目记忆、进度、版本与历史资料 | `index/上下文及进度索引.md` |
| 3 | 哪些用例未过、如何对照和复现 | `audit/验收阻塞与下一轮工作.md` |
| 4 | 六步界面、桥、坐标、账本和归档 | `ui/六步工作流与接口地图.md` |
| 5 | Git 检出、环境、只读校验与离线复验 | `ops/本地接管与离线复验.md` |

外部 `mcv-downloads.sha256` 覆盖六份独立附件。主包根目录 `HANDOFF-SHA256SUMS.txt` 校验解压内容，排除清单自身。`index/frozen-bf03149.tsv` 对应 166 个 Git 原件，只有 Git 的 `context/STATUS.md` 映射到 `archive/bf03149/context/STATUS.md`，包顶层同名文件是交接日快照。`acceptance/six-step.sha256` 和四支 SHA 清单需要完整 Git 对象。校验附件工具及实际代码不内嵌于本文。

`archive/` 下的旧 STATUS 保留原始相对链接。请从对应 Git 提交的 `context/` 目录解析，直接在归档目录点击可能失效。可在线查看[封版 STATUS 原文](https://github.com/fangfangzhouhang/3d/blob/bf0314997fce91aa4f3be7c62d55d0f1b697d31d/context/STATUS.md)。

另行授权新盲审时，仅将单独的 `mcv-blind-input.zip` 交给无上下文的新对话。该包的四件套为用户最初提供的版本，含当时已知的开工背景，另有原工单和四支定位。没有当前交接结论、作者记录或独立审核报告。没有代码副本，需依照指定 SHA 隔离取证。已看过本文件的窗口不能接任盲审。

---

## 1　本地主窗口协作模式

**只给接管工作的正式主窗口。禁止转发给盲审窗口。** 本次交接只恢复状态。旧施工单、历史批准、既有分支、推送记录和本文件都不授权开启下一轮施工。

### 一、先恢复，再等 ark 确认

1. 新会话、压缩后、换人接手或对过程记忆模糊时，立即暂停手头动作。按顺序完整读 `context/` 下的 `GOAL.md`、`STATUS.md`、`DECISIONS.md`、`HANDOFF.md`，再读 STATUS 指向的当前施工单，读完就复述并等确认。首次交接可用包内同路径资料。本轮施工单为《大创-施工单-四模块修复与触摸屏六步整合-20261212.md》。
2. 用不超过十行向 ark 复述进度、分支与版本、下一步、阻塞、距 GOAL 的差距。标明哪些来自交接快照、哪些已现场核验。**复述后停下等待 ark 明确确认。** 确认前不派工、不跑脚本和测试、不写仓。文件缺失、相互矛盾或无法读到指定版本时说明缺口，别用记忆补齐。
3. 交接包应放在本地仓库以外的独立目录。包内 `context/STATUS.md` 是 2026-12-13 的交接日快照。Git 封版原件在 `archive/bf03149/context/STATUS.md`。所有原件与快照只读。可据此恢复封版背景，不整包覆盖、不替换当前配置、数据、代码或未提交工作。记忆与文件冲突以文件为准，文件与版本、实物证据不一致要查证并记录。
4. 恢复确认仅表示上下文对齐。按 ark 当次授权划定下一步。收到新代码范围先报瓶颈、证据、方案、文件与归属、输入输出、接口影响、验证方法和未知项，经批准再实施。同一任务内已经批准的范围不重复索取批准。

### 二、接管时的版本与下一步

GitHub 仓库为 `fangfangzhouhang/3d`，主体为 `MicroCleaningVision/`。下表是**交接快照**。本地执行窗口在获准核对后，分别记下远端实际 HEAD、本地检出、备份、未提交内容及差异。远端不可达写「未核验」，不把本地旧 main 当作远端。版本前进时保留差异，不覆盖、不变基、不重置。

| 对象 | 封存版本 | 含义 |
|---|---|---|
| main | `b748f3d` | 原开发基线，未合本轮成果 |
| integration/kiosk-six-step | `bf0314997fce91aa4f3be7c62d55d0f1b697d31d` | 含交接和证据的封版。仓内原版 STATUS 中的 `94d2d1f` 是交付文档前节点，`e8dd9c5` 是离线复验代码节点 |
| feat/recheck-ledger | `be42d93` | 复检和逐团账本，优先复核 |
| feat/stitch-alignment | `5c727a2` | 扫描拼接 |
| feat/autofocus-scoring | `37b45ce` | 自动对焦 |
| feat/xy-auto-calibration | `6f62ae0` | 双轴标定候选 |

四支已合入集成分支供复审，**第 1 步仍暂缓验收**。六步在离线条件下已走通。待负责人侧独立亲验报告到位，按用例交叉核对，由 ark 裁决。未授权重新盲审、修复、合并或现场试验。最终目标是去除未固化材料并保护已固化结构。报告保存只证明流程完成，尚缺算法反例处置、实机标定与定位、真实材料和结构保护验证。

### 三、谁负责什么

| 角色 | 行动边界 |
|---|---|
| ark | 派活、裁决分歧、修改 GOAL。验收真值和尺度、方向取舍、经费、开关机、实机、最终合并和对外交付由 ark 决定 |
| Muse | 拟施工单、定验收、独立拉回复跑复算及亲验。列选项、提建议或写工单均不自动派工 |
| 主对话 | 只指挥。根据 ark 已批准的任务划分窗口、文件边界和交接点，收结论及证据路径。盘点、搜索、审查、反例、执行与写回交隔离窗口 |
| 执行窗口 | 一窗口一任务。可独立开发的工作各用独立分支和工作树，文件集不重叠。共享 `demo/web_bridge.py`、`webui/` 及公共记忆按单分支串行交接，同一时段只有一个写入者 |
| 审核窗口 | 全新独立对话，只查不改。验证脚本、日志和报告单独落文件，不向被审分支写入 |

执行者自行按文件引用取证，不要求 ark 粘贴代码或长日志。按项目入口说明实际使用的技能，无匹配如实说明。每完成工单一步报一次检查点，只有阻塞提前打断。细节放文件，主对话只收变化、结论、阻塞及证据路径。未提供隔离条件时说明限制，不用作者自审冒充独立复核。

### 四、正式执行窗口的开工与写回

恢复确认后，先读根目录 `AGENTS.md` 和 `MicroCleaningVision/AGENTS.md`。正式窗口在改代码、固件、架构或制定改进计划前，按项目 AGENTS 完整读 `MicroCleaningVision/说明文档/项目记忆/` 下六份文件。不得只读摘要。

1. `PROJECT.md` 核对目标、现状、职责与未知事实。
2. `ARCHITECTURE.md` 核对入口、模块、数据与控制流。
3. `INTERFACES.md` 核对字段、单位、消费者与版本。
4. `DECISIONS.md` 核对设计取舍和未批准提议。此文件与仓根 `context/DECISIONS.md` 分开维护。
5. `EXPERIMENTS.md` 核对原始材料、实验条件、证据等级与局限。
6. `ROADMAP.md` 核对瓶颈、依赖和阶段出口。

再读 `说明文档/进度记录/提交与拉取日志.md`、`实时进度记录.md`，核对当前 Git、最近相关提交、源码与原始材料。涉运行入口加读 `说明文档/总流程说明/团队总流程与输入输出.md`，涉串口、机械参数或固件加读 `说明文档/硬件组/串口协议与参数.md`。历史快照只说明当时情况。

- **先审核后实施。** 有授权的修复先锁定输入和预期，留首次失败记录，再修复、定向复测、全量回归，核对基线 974 个主测试身份。不得删测试、放宽断言、掩盖失败。修复与新功能分开提交。共享接口变更写明消费者、迁移、单位、接口版本与失败测试，至少两人评审。
- **状态由指定整合窗口写回。** 每个检查点及会话结束前就地更新 `context/STATUS.md` 的现状，过期条目移到文末「历史」或留给 Git。新决策仅追加到 `context/DECISIONS.md`，写日期、决策人、替代关系。仅 ark 能改 GOAL，变更后注明日期和内容，下一检查点重读。发现冲突立即停下。
- **长期记忆同步。** 同次检查六份记忆、相关说明与 `project_state.yaml`，只改受影响部分。已发生事件写实时进度记录顶部，发生提交、拉取或合并再更新提交与拉取日志。保留失败、版本、日期、原始证据与未证明项。只读窗口把待写回项交整合窗口，禁止自行改仓。
- **交付。** 获准后仅提交、推送到指定成果分支，不推 main。DELIVERY 附主张与证据对照、复现命令、首次失败与复测、截图、未尽事项、生产代码／测试／文档分类增删量及改动文件 SHA-256 清单。对外材料不出现 AI 署名。不泄露凭据，不凭历史约定自行外发。

### 五、新盲审必须隔离输入

仅在 ark 派发新盲审时启用。现有交接和既有报告只供主窗口及获准的对照窗口使用。

1. 新开无历史、无作者上下文的对话，单独准备只读目录。只给施工单、隔离后的 `context/`、四支指定冻结提交的代码与测试。正式主窗口的整套恢复资料不进入盲审。
2. 按本次冻结版本复查时，仅发 `mcv-blind-input.zip`，包内四件套和施工单为用户最初输入，分支由 `branches.tsv` 定位。获准审核更新版本时另核 SHA，不沿用旧定位。当前 STATUS、决策历史和分支文档含有作者过程或既有结论。由派发方在仓外整理副本，保留目标、原验收标准、版本和红线，隔离作者自述、实现经过、旧报告、解题提示及其链接。不要改原件。禁发完整接管包、这份规程、开场消息、集成版、作者 HANDOFF／DELIVERY、聊天和复验日志。若已泄露，标记该次非盲，报告 ark 后另建隔离窗口。
3. 审核者按原判据另造反例，区分指定样例、同判据新例和扩展风险。只审不修，报告记录提交、输入或种子、参数、预期、观测、结论、复现方法、证据和局限。封存原件与摘要，随 DELIVERY 交付。
4. 负责人侧独立亲验。待双方报告各自固定后，由对照窗口按 `acceptance/report-comparison.md` 逐项对齐版本、输入、阈值、结果和证据行号。不同条件分列，单方覆盖记「未对照」，缺报告记「待收到」，不可代填。作者自测只作背景。保留两份原文，另写对照结果，分歧及是否放行由 ark 记名、注明日期和依据裁决。

### 六、停机、安全与清理

- 活断言矛盾无解、定向测试修两轮仍不过、反复重试同一失败、单步长时间无进展、基线或备份不符、目标冲突、触及红线时立即停下。写明卡点、最后安全状态、尝试与证据，交指定窗口更新 STATUS 并等 ark 裁决。只读接管阶段仅报告，不为写回而破例改仓。
- 不改凭据、`motion_gate`、急停链、ARM 语义或固件。G0 物理急停未验收，G1 重连 BOOT 疑点只读上报。禁止主动扫描串口。未经当次授权严禁开关机、接实机、部署或驱动设备。模型与自然语言不得直驱运动或喷射。仅允许获准范围内的合成、Mock、协议替身验证，分清离线、真实像素、硬件与研究结论。
- 对齐图只复查。尺度来自配置或标定记录，合成候选不得写入真实定位。标定版本绑定硬件并须人工确认，现有确认仅用于量测。未接泵须明示，复检只建议，跳过或强制继续须留痕、存报告与账本。缺信号如实说明，给出只读接线建议。桥保持 Python 标准库与 pyserial。
- 保护已有未提交改动、配置、数据和验收原件。只有本次自建、用完且在授权范围内的临时对象可清理。先列完整绝对路径或分支全名，逐项核实归属、内容、验收与合并状态，禁止模式批删、清单外删除。归属不明保留上报。只有在任务完成、通过验收且正式合并后，才清理本任务自建工作树和已合并分支。仅合入集成分支时全部保留。

### 七、可直接复制的短模板

**检查点消息**

```text
本步与结论｜[步骤] [完成／暂缓／阻塞]
版本与证据｜[分支@SHA] [相对路径] [验证范围]
对照 GOAL｜[本步推进或未推进的内容]，仍缺[差距]
下一步与阻塞｜[获准范围内的下一步] [待 ark 裁决项]
```

**STATUS 当前状态，原位替换**

```text
更新日期｜[日期]　当前施工单｜[路径]
进度与版本｜[阶段] [分支@HEAD] [核验范围]
证据与边界｜[路径] [未证明项]
阻塞与下一步｜[卡点／最后安全状态] [负责人] [下一步]
```

**DECISIONS 单条追加**

```text
- [日期] [决策人] 决定 [内容]。依据 [证据]。适用范围 [范围]。替代 [旧条目或无]。目标变更 [内容或无]。
```

---

## 2　本地交接 · 上下文及进度索引

**截至 2026-12-13 05:40 UTC，六步流程已在 Mock 中走通，第 1 步算法验收仍暂缓。** 本地接手以 `integration/kiosk-six-step` 为复审版本。四模块已合入该分支供复验，尚未合入 `main`。未获实机授权，未接泵。下一项是同版本亲验和逐例对照，分歧、后续修复范围与合并由 ark 裁决。

本页的仓内路径从 [fangfangzhouhang/3d](https://github.com/fangfangzhouhang/3d) 根目录起算。`index/tracked-paths.txt` 为 UTF-8 文本，每行一个已核验的仓内文件。前 16 项按恢复和接手顺序排列。共 166 项，含 64 份上下文及历史资料、完整的 102 项 `acceptance/` 证据。包中 `context/STATUS.md` 为交接日快照，Git 原件位于 `archive/bf03149/context/STATUS.md`。其余原件沿用仓库相对路径，逐项对照见 `index/frozen-bf03149.tsv`。运行和看源码请使用对应 Git 检出。历史资料含团队内部信息，只供项目交接。

### 一、第一次打开时在哪里停

先依次完整阅读下面五份文件。新会话、上下文压缩后或过程记忆模糊时都须主动重做。

| 顺序 | 文件 | 读完应明确 |
|---|---|---|
| 1 | `context/GOAL.md` | 去除未固化材料且保护已固化结构。欠显和过显均失败。只允许 ark 修改目标 |
| 2 | `context/STATUS.md` | 当前分支、未决问题、实机边界、下一步和待裁决事项 |
| 3 | `context/DECISIONS.md` | 按日期和决策人追溯口径，注意后续补充及明确的取代关系 |
| 4 | `context/HANDOFF.md` | 协作、确认、盲审、交付与清理规则。根目录同名文件保存的是历史交接 |
| 5 | `context/大创-施工单-四模块修复与触摸屏六步整合-20261212.md` | 三步范围、原反例、测试身份、证据要求和红线。开工时的 HEAD 表仅供回溯 |

**到这里先停。** 向 ark 用不超过十行复述进度、分支、下一步和阻塞，说明距 GOAL 还差什么，等本次确认后继续。此处可直接引用下表交接快照，区分本地尚未复核的内容。云端曾获确认不等于本地新会话已确认。

### 二、确认后的必读及核对顺序

先读根目录 `AGENTS.md` 及 `MicroCleaningVision/AGENTS.md`。再依次完整阅读 `MicroCleaningVision/说明文档/项目记忆/` 下的六份文件。以下用途表仅供定位。

| 顺序 | 文件 | 主要用途 |
|---|---|---|
| 1 | `PROJECT.md` | 任务定义、责任、现状、未知事实、证据等级 |
| 2 | `ARCHITECTURE.md` | 六步、桥、控制边界、数据及证据流 |
| 3 | `INTERFACES.md` | 坐标空间、单位、字段、版本、报告与接口债务 |
| 4 | `DECISIONS.md` | 工程选择和取舍。与 `context/DECISIONS.md` 中负责人和施工决策互补 |
| 5 | `EXPERIMENTS.md` | 对应版本的实验条件、证据位置及局限 |
| 6 | `ROADMAP.md` | 当前瓶颈、优先级、现场前置条件和后续阶段 |

随后依次读 `MicroCleaningVision/说明文档/进度记录/提交与拉取日志.md`、`MicroCleaningVision/说明文档/进度记录/实时进度记录.md`，核对 `MicroCleaningVision/project_state.yaml` 的 `six_step_20261212` 节。再查工作树状态、分支、提交与远端实际引用。不要沿用旧目录里的 main，保留已有未提交修改。项目记忆与日志重点看 2026-12-12 顶部条目，日期较早的条目须按原版本理解。

#### 版本快照

下列六个本地分支与当时 GitHub 的 `git ls-remote --heads` 结果逐一相同。集成检出干净，四个冻结提交均为集成祖先。后续若有变动，先记录新旧 SHA 和差异。基线或备份不符时停止并报告，禁止自行覆盖、变基或合并。

| 分支 | 完整 HEAD |
|---|---|
| `integration/kiosk-six-step` | `bf0314997fce91aa4f3be7c62d55d0f1b697d31d` |
| `main` | `b748f3d7f489eb739fb0a40815ee22520bbdc078` |
| `feat/recheck-ledger` | `be42d93bc0092b46b3756342c49123017b3c045d` |
| `feat/stitch-alignment` | `5c727a2e663defbf8da6af3676afccbecd512dee` |
| `feat/autofocus-scoring` | `37b45ced63760d892e7ed4148706457ab6e8cea4` |
| `feat/xy-auto-calibration` | `6f62ae0ad4c66ac05023a06b6778f3c54707e627` |

`e8dd9c52c13851333e00eedfccde445079810c29` 是末轮复验代码，至 `bf03149` 项目 Python、JavaScript、运行配置 JSON 和样式未变。`94d2d1f` 是 仓内原版 STATUS 所注明的交付文档前节点。`bf03149` 已封存交付资料。云端的本地备份引用和工作树路径不会随常规克隆同步。

### 三、复审时如何找到原始证据

按 `DELIVERY.md` 最新节定位，结合 `COORDINATES.md`、`acceptance/blind-audit/INDEPENDENT_AUDIT.md` 与 `acceptance/report-comparison.md`。最初交付的反例已修复并在四支自测，之后逐支合入集成分支。负责人在合入后追加了新对话盲审，盲审又发现下列问题。负责人侧第二份亲验报告仍待收到，不能把作者测试当作第二份报告。

| 复审顺序 | 风险与核对重点 | 专项说明 |
|---|---|---|
| 1C 复检优先 | 闭环被切开，或切断结构并丢失另一小岛，仍判通过。留意局部提亮和跨轮去重边界 | `RECHECK-LEDGER.md` |
| 1B 拼接 | 加局部噪声后 408/412/420 px 仍可错收为 360 px。另核首个检查点都写不下时的重启结果 | `STITCH-ALIGNMENT.md` |
| 1D 对焦 | 双峰起点 394 µm 时仍可能错选 370 µm 副峰，目标字段删除后换号可绕过绑定 | `AUTOFOCUS-SCORING.md` |
| 1A 标定 | 指定样例达标。超出搜索范围的周期纹理可反向，跨轴图像去重范围待定 | `XY-CALIBRATION.md` |

- 先区分三套证据。基线 `b748f3d` 为 974 主测试和 396 子测试。四次合入的结果见 `acceptance/regression-checkpoints.md`。末轮离线七阶段结果见 `acceptance/verification-e8dd9c5.md` 与同名 JSON，Python 1159+412，基线身份保留 974/974，HTTP 4+7，既有 Web 49/49。专项有重叠，不相加。
- 离线环境与预检见 `acceptance/README-six-step.md` 和 `acceptance/verify-six-step.py`。用干净检出、仓外临时目录及独立 Mock 进程，Windows 命令仅是示例。独立反例另按 `acceptance/blind-audit/REPRODUCE.md` 复核。既有全量复跑不覆盖这些反例。
- `acceptance/six-step/README.md` 索引 17 张随仓截图及异常出口，`visual-review.md` 在同目录，含修正前后复看。独立重跑另有 17 个散列，其中 7 个相同。用 `acceptance/six-step.sha256` 校验随仓文件，清单只排除自身。逐文件规模见 `acceptance/six-step-change.tsv`。盲审原件清单为 `acceptance/blind-audit/SHA256SUMS`，按该目录核验。四支各自的清单需在各自冻结提交校验。
- 若另派新一轮盲审，仅交施工单、指定 context 和分支，隔离本索引、作者过程及既有结论。各报告保留原件，按输入、版本、真值、观察结果和证据逐项对照，分歧交 ark。

### 四、操作入口、缺口与历史边界

**以下仅定位仓内材料，不授予设备操作权限。** `MicroCleaningVision/` 为项目根。涉及运行先读该目录下 `说明文档/总流程说明/团队总流程与输入输出.md`。新界面看 `webui/index.html`、`webui/app.js`、`webui/six-step.js`，桥在 `demo/web_bridge.py`，复检证据及归档入口为 `demo/kiosk_evidence.py`、`demo/workflow_archive.py`，六步浏览器验收为 `webui/qa/six-step.mjs`。从工作台进入“MOCK 全流程”才覆盖新六步，旧脚本演示无法替代。Tk 已退役，`webui/README.md` 的一期说明和旧总流程不代表现版功能。

- 涉及串口、固件或机械参数，先读项目内 `说明文档/硬件组/串口协议与参数.md` 并核对相应源码。该手册主要记录旧 F103。当前新上位机查 `firmware/README.md` 和 `firmware/protocol/F407/Host_Integration_Contract_v1.0.0-rc2.md`。旧 Gate 账本仅代表当时记录。G0 物理急停未验收，根目录 `audit-report.md` 的 G1 重连身份疑点只读上报。
- GOAL 引用的类别文件在本次 `main` 与集成树中均缺失。已核实独立分支 `exp/cured-uncured-framework` 的 GitHub HEAD 与本地远端跟踪对象均为 `6772a3cd48b31ed95cac6f76b4fb50c51daea03b`。[原件位置](https://github.com/fangfangzhouhang/3d/blob/6772a3cd48b31ed95cac6f76b4fb50c51daea03b/MicroCleaningVision/experiments/cured_uncured/configs/classes_v2.json) 为 `MicroCleaningVision/experiments/cured_uncured/configs/classes_v2.json`，SHA-256 为 `d349471401c083c1ba0f1fd7c261437a77a645ddac87dd6900ee96fa3f25e06d`。该提交未合入本次集成，文件不在本页集成清单内。禁止把独立定义视作模型已部署或未经授权移入。
- 根目录 `HANDOFF.md` 保留四支首次交接，`DELIVERY.md` 后段保留旧盘点和历史。旧版对长刻线的要求、未接触屏描述、F103 端口与过往测试计数均须对应原始日期和版本。历史 UI 与实物差距见 `DELIVERY-tk-retirement.md`、`DELIVERY-f407-scan-suite.md` 及项目内 `说明文档/总流程说明/一条启动命令的实物联调差距.md`。

### 五、精简 STATUS 后仍需交接的事项

在含历史的 Git 检出中，`git show 58a03e3:context/STATUS.md` 可查最早入仓的开工记录，`git show 49f690f:context/STATUS.md` 可查精简前的完整检查点。用当前 STATUS 更新进度，不要拿旧版覆盖。

| 来源 | 交接要点 |
|---|---|
| 旧 STATUS「第一轮独立验收结论」「进行中任务」 | 原始四支和最初反例在施工单第 0、1 节。排除目标重启缺陷已在集成基线单修于 `1f7b715`。旧组织方式“待决定”已被 `context/DECISIONS.md` 的 12 月 12 日补充取代 |
| 旧 STATUS「待办/阻塞」及现版「下一步与待裁决」 | 游戏本开机后补放施工单桌面副本。ARM 感知接线需另约。测微尺采购未定，先按现有设备试。B2 入库由 ark 负责且未开工。首个真实采集组未拍，识别模型仍为接口桩 |
| 同上及项目记忆 PROJECT | 顾老师待确认未固化定义、合格与过显判据、金标准件、实际树脂与 PGMEA 参数以及乙醇和 PGMEA 工艺链冲突。未获定版前不得补写真值 |
| 旧 STATUS「高频细节」与现版设备边界 | COM23 对应 F407，COM21 对应灯板。固件 v3.3.3、USART3 PC10/PC11、TF 卡槽空为交接记录，未在本轮实测。重启默认 Mock，真实会话单独运行。桥端口 8765，健康检查 `GET /api/health`。保留现场 `kiosk.local.json` 和 `data/`，不传凭据 |
| 同上及根 AGENTS | 游戏本 `D:/mcv-z-build` 曾占用本地 main 并有未提交固件改动，勿清理或覆盖。授权成果推分支或留异机副本。旧云端临时清理见 `acceptance/six-step/cleanup-complete.md`，未验收、未正式合并的工作树与分支仍须保留 |

接手后的检查点就地更新 STATUS，决策附日期和决策人追加。公共记忆按变化同步，项目状态、实时进度和提交日志分别记录可验证事实。**当前离 GOAL 的主要差距仍是四支反例、负责人亲验与裁决，以及经授权的实机标定、真实材料和结构保护验证。**

---

## 3　验收阻塞与下一轮工作

2026-12-13 · 本地接手用 · 依据仓内已存报告、原始观测、脚本与源码整理。本次交接只读核对，未重跑、未修改项目，未新增任何实施、发布或硬件授权。本文供协调者和接手实施者查阅，含反例答案，请勿发给下一轮盲审窗口。

**施工单第 1 步仍为 HOLD。** 保护结构切断仍能判通过，拼接会把错位报成成功，对焦可能选错峰且保存时可换号。XY 指定例达标，另有反向候选风险。六步已在 Mock 走到报告和账本，可离线复审。不能据此合入 main、接机或宣称显影效果。负责人侧亲验报告尚缺，第一件事是按冻结提交对照证据。

### 1. 先分清版本

新会话、压缩后或进度不确定时，按根目录 AGENTS.md 依次读仓内 context/GOAL.md、STATUS.md、DECISIONS.md、HANDOFF.md 和 STATUS 指向的施工单。十行内复述进度、版本、下一步和阻塞，等 ark 确认。再依 MicroCleaningVision/AGENTS.md 读长期记忆和进度记录，核对实际 Git、备份和未提交内容。本文的版本来自交接时本地快照，远程当前 HEAD 须另核，前进则记录差异，不覆盖、不变基。

| 对象 | 交接时的事实 |
|---|---|
| 基线 | main@b748f3d7f489eb739fb0a40815ee22520bbdc078，974 主测试 + 396 子测试 |
| 集成 | integration/kiosk-six-step@bf0314997fce91aa4f3be7c62d55d0f1b697d31d。仓内原版 STATUS 的 94d2d1f 明指交付文档提交前 |
| 六步复验 | e8dd9c52c13851333e00eedfccde445079810c29。后续文档交付与被测提交分列 |
| 1E 与坐标 | 1f7b715 单修排除后重启，见 MicroCleaningVision/test/test_review_restart.py。f1430f9 记录 COORDINATES.md。1E 不在四支盲审范围 |

| 分支 | 原交接 → 盲审冻结提交 | 分支主测试 + 子测试 | 合入集成分支 |
|---|---|---:|---|
| feat/stitch-alignment | bd15867 → 5c727a2e663defbf8da6af3676afccbecd512dee | 1013 + 396 | 6511d43 |
| feat/autofocus-scoring | f4ec9a5 → 37b45ced63760d892e7ed4148706457ab6e8cea4 | 1034 + 396 | 2999339 |
| feat/recheck-ledger | c7a9f51 → be42d93bc0092b46b3756342c49123017b3c045d | 995 + 406 | a382d6b |
| feat/xy-auto-calibration | aec12cf → 6f62ae0ad4c66ac05023a06b6778f3c54707e627 | 1000 + 402 | 49b0d86 |

**时序决定证据范围。** 原施工单的指定样例修复后，四支已按表中顺序逐段合入集成分支，随后 ark 追加全新对话盲审。没有合入 main。盲审在四个冻结提交上另造反例，全部保留 974 个基线身份，仍发现禁止的错误成功。按 DELIVERY.md 前部，四个算法文件与 e8dd9c5 内容一致，桥、账本和报告另有改动。算法风险仍应防范，分支重启观测不能直接当作集成版重测。DELIVERY 后部有旧历史，早期「未接页面」「必需长线」不能代表本版。

### 2. 反例与源码入口

下文算法、测试和页面路径相对 MicroCleaningVision/，独立脚本相对 acceptance/blind-audit/，原始结果在其 evidence/ 下。先看 INDEPENDENT_AUDIT.md 和仓内 acceptance/report-comparison.md。**同一施工判据的新输入仍计入验收**，另列的扩展边界保留给 ark 定范围。

#### 1C 复检与账本 · 最高优先，② 未过

- 独立脚本 `recheck-ledger.py`，结果 `recheck-ledger-independent.txt`。112×96 已配准灰度图，保护结构 216，通常基底 125，材料 720 像素中 660 个灰度 62、60 个灰度 31。完好且面积由 720 降至 60 时为 91.667%。无减少时整图 +8/+12 得 0%，+20 转人工。孤立直条切断 3×4 被拒，同一任务换编号复用后图被拒，120/120 及重开复算通过。
- **阻塞**　`cut_ring` 切开闭环上沿 3×4，孔数 1→0，IoU 0.98707。`cut_island` 断条 2×4 同时丢失 3×3 小岛，连通域总数仍为 2，IoU 0.95291。两例均出现 `gold_passed=true` 且整团 `pass`。施工口径要求逐团去除率 ≥90% 且通过金标准。即使面积达标，结构损伤也必须不通过金标准。
- **扩展**　基底 80，仅对 38×33 材料及近邻区 +8/+12/+20，未减少却都报 91.667% 并通过。换任务号后同图可再入账，跨任务去重范围待定。
- 检查 `microcleaning/vision/recheck.py` 的 `_preserves_structure`（137 行，仅比较四连通域总数）、`_correct_light`、`_cluster` 和同目录 `recheck_ledger.py` 的 `record_round/read_ledger`。建议分别验证每个保护对象的断裂、消失及孔洞变化，保留完好阳性和光照对照。真实损伤容差、金标准和材料分割阈值待定。

#### 1B 拼接 · ① 未过，③ 有持久化边界

- `seam_noise.py` → `stitch-alignment-noise.txt`。种子 263，两帧 480×304，计划 360、重叠 120、半径 32 px。周期 48/52/60，真位移 408/412/420。模式 seam 在每帧列 [0,30)、[90,120)、[360,390)、[450,480) 加独立高斯噪声 σ=16，三例均以 0.9999 分接受 360，合计 42 组错收 3 组。应拒绝或解对。核对 `alignment_succeeded` 和图块坐标，明确失败后显示名义 360 是允许的回退。无噪声 6/6 拒绝、非周期 2/2 成功，原压力 40/40、全尺寸邻边 4/4。
- `demo/stitch_alignment.py` 的 `_overlap_repeat/_local_support/_match/rebuild` 采用不同取样区，中心 56 px 匹配仍高，首尾自检已被噪声压低。**扩展**　`stitch-alignment.py` 中每周期副轴偏移 7 px，横纵 6 例错收主轴 360、副轴 −7，见 `stitch-alignment-independent.txt`。
- `restart.py` → `stitch-alignment-restart.txt`。首次检查点已落盘，单独全景写失败，重开保留错误、无旧图。**扩展**　`first_and_second_checkpoint` 两次写均失败后重开恢复旧图且无错误，所有格无图则保留 missing 但提示丢失。应在集成桥 `demo/web_bridge.py:_save_scan_checkpoint` 分开复查写入时点，不能用单次故障通过覆盖双故障。

#### 1D 对焦 · ① 未过，② 目标绑定有缺口

- `autofocus-scoring.py` → `autofocus-scoring-independent.txt`。种子 6218，330–455 µm 间隔 1 µm 全扫证实最高分在 415。振幅模型 `amplitude_sigma_2.55` 主峰 415、幅度 89、σ=2.55，副峰 370、幅度 84、σ=5.5。粗步 6，起点 390–395，394 时主峰夹在 412/418 间，两种评分均以 focused 选 370，错 45 µm。振幅模型错 2/12。双区域模型按**评分**峰宽 σ=1.6 和 1.5 各错一次，共 2/36。要求主峰正确或低置信拒绝。末帧复核同一副峰不能证明找对主峰。
- 单删复核、只换目标参数及组合均拒写。**阻塞**　`removed_target_rebound` 从已绑定 T17 的报告删除 `target_id`，再传入 T18，竟可保存。**扩展**　报告和参数一起换号、改末帧分数至 10¹²、删第一个粗扫样本亦可写。离线 `save_focus` 与桥端报告核验要分别验证。
- 查 `demo/autofocus.py` 的 `_peak/_refine/run_focus`（316 行起）及 `_validate_focus_curve/save_focus`（435 行起）。保留原 72/72、最大误差 0.75 µm，压力 500/520 输出、20 拒绝。新测试同时看错峰、拒绝和有效输出，避免一律拒绝掩盖退化。

#### 1A XY · 指定例达标，扩展风险未决

- `xy-auto-calibration.py` → `xy-auto-calibration-independent.txt`。100 µm 无长标尺 X/Y 为 319.98931/319.94143，随机纹理 319.92288/319.92218 步/mm，误差均 <0.025%，满足 <0.5%。纯纹理依赖配置光学尺度。隔条变淡至 4% 拒绝，同轴重图拒绝。光学 ±8%、名义步数 ±25% 为工程初值。
- **扩展**　`periodic_texture_alias` 用 1020×182 纹理、周期 659 px、相邻 32 脉冲，真位移 −350.385 px 超过 340 px 搜索半宽。两轴均报正向约 363.285 步/mm，误差 13.53%，CV <0.000001。另有跨轴共用中心图 12 帧仅 11 个唯一摘要仍接受。查 `microcleaning/vision/xy_calibration.py:_texture_readings/_axis/calibrate`，建议先核对搜索范围和方向可辨性。跨轴去重由 ark 定范围。

### 3. 本地怎样分开复核

从可信离线 Linux 的交付 Git 根目录开始，需有基线、四个冻结提交及所测集成对象。单纯源码压缩包缺 Git 对象时不能按原法复跑。按 `acceptance/blind-audit/REPRODUCE.md` 和 `acceptance/README-six-step.md` 配置独立环境，使用可写、上级均无 .git 的仓外临时目录。历史环境 Python 3.12.14、pytest 9.2、pyserial 3.5、NumPy 2.3.5、OpenCV headless 4.14。只用脚本自带替身，禁止串口枚举和真实打开。核验失败先停下查明，保留首次日志，不覆盖证据。

**A. 冻结版算法和 Mock 重启。** 以下按顺序执行，前两条只核验原件。如只想看历史判定，可单独用 `python -B acceptance/blind-audit/grade.py acceptance/blind-audit/evidence --gate`，这只重算汇总。

```bash
sha256sum -c acceptance/six-step.sha256
( cd acceptance/blind-audit && sha256sum -c SHA256SUMS )
export AUDIT_TMP="$(mktemp -d /var/tmp/mcv-audit-XXXXXXXX)"
OUT="$AUDIT_TMP/run"
python -B acceptance/blind-audit/check.py --workspace "$PWD" --mode probes --out "$OUT"
python -B acceptance/blind-audit/check.py --workspace "$PWD" --mode restart --out "$OUT"
python -B acceptance/blind-audit/grade.py "$OUT" --gate
```

冻结版预期最后一条命令返回 **HOLD，退出 1**。1B 周期错收 3、1C 断裂误过 2、1D 错峰 4、删字段重绑 1。若有脚本异常或缺文件，先记环境失败。汇总只覆盖部分边界，逐行查看原始输出。即使阻塞计数清零也只返回 review_required。完整四支身份与压力回归按 REPRODUCE.md 的 all 模式另存一轮，核查每支 `*-identity.json` 中 missing 为空。浏览器包装器仅适合隔离环境。**check.py 固定四个 SHA，用新分支名重跑仍测旧版**。修复后应单独固定新 SHA，另存适配脚本、输入、差异和结果，保留盲审原件。

**B. 六步集成。** 在干净交付检出执行，独占 Mock，允许本机回环。历史 Node 24.22.3、Playwright JS 1.62.1、Chromium Headless Shell 151。按 README 配置 MCV_QA_BROWSER，需要时设 MCV_PLAYWRIGHT_PATH。以下测当前检出，精确复核历史版时两条均加 `--repo` 指向 e8dd9c5 独立干净检出，记录实际被测 SHA。

```bash
python acceptance/verify-six-step.py --check
python acceptance/verify-six-step.py --output-parent /var/tmp
```

预检不跑测试。完整结果看新目录 summary.json 的 mode=mock、status=passed 及退出码 0。对照 `acceptance/verification-e8dd9c5.md` 和同名 JSON。七阶段历史值为 Python 1159+412（含六步新增 38，基线身份 974/974）、HTTP 4+7、合成 102+6、拼接 40/40、全尺寸邻边 4/4、Web 49/49、六步浏览器 35 格模拟扫描及 17 张图。专项有重叠。浏览器结果逐页对照 `acceptance/six-step/README.md`，历史复跑仅 7/17 与随仓图字节一致，时间与运行号会变。不能只按 PNG 哈希认定 UI 通过。此命令不含 A 的新反例。

### 4. 复查六步时追到原始记录

桥入口 `demo/web_bridge.py:_six_action/_request_visit/_visit/_write_workflow_report`，同位和归档核验 `demo/kiosk_evidence.py:inspect_frames/verify_report_records`，页面 `webui/six-step.js`，浏览器 `webui/qa/six-step.mjs`。桥级回归在 test/ 下的 test_kiosk_six.py、test_kiosk_evidence.py、test_kiosk_integrity.py、test_kiosk_interruption.py。下列数据路径相对运行数据根目录。

1. **扫描、人工标点**　核对 `scans/<run_id>/scan_manifest.json` 与原图。标点只用名义图，按 COORDINATES.md 追踪坐标、方向和版本。workflow.align 的 `analysis/<run_id>/` 对齐图只复查，始终 for_positioning=false。改轮廓后旧回执只能作历史。
2. **对焦、微调**　workflow.adaptive 须显式启用。冻结策略 25 µm 粗步有漏窄峰风险。查 focus/ 尝试记录、曲线、末帧和目标绑定。低置信可重试或提前保存。每团微调终点绑定同参考会话和本次对焦。Z 1000 脉冲/mm，软限位 0–20000 脉冲。
3. **未接泵 · 模拟喷射**　正式目标要求真实受控走位，现有证据仅 Mock 回执。workflow.visit 只接收目标编号，核对当前 Z、参考系与微调终点，零位移不算回位。无泵命令。两帧及同位金标准 `recheck-input/<attempt_id>/gold.png`、`reference.json` 要核对访次、XYZ、参考系、采集设置、配准、人员、摘要和固定 ROI。缺证转人工，去除率未知须留空。跨轮沿用首轮前图。参见 `acceptance/six-step/NO-SPRAY-CONTROL.md`。
4. **报告**　workflow.decide 登记建议、跳过或强制继续，保留原判定。workflow.finish 核对 `workflow-runs/<run_id>/` 下 report.json、report.html、sha256.json。以报告 ledger_id 作为 run_id 调 `read_ledger(path, run_id)` 读本机 recheck.db 复算。强制继续、低置信、故障和重启均须能如实归档，缺图缺账不得补造，不得串到旧演示。重启不恢复武装或待执行动作。
5. **维护标定在六步外**　calibration.measure 读取导入批次。人工确认仅对经核实的 bench 候选，核验硬件、版本、旧值与摘要，留操作者和 UTC 到 calibration/measurement-history.json。禁止拿合成候选生效。定位沿用配置，XY 320 步/mm 仍属名义值，不能自动写入或平均双轴，光学尺度 0.2854 µm/px 取自配置。

### 5. 下一轮建议与裁决边界

1. **先补亲验对照。** Muse 独立拉回，核验提交、测试身份、反例、六步及逐页截图，保留第二份报告原件。现有 `acceptance/report-comparison.md` 有 12 行指定及同判据观测、7 行扩展，均待收到、未对照、待裁决。每行记双方 SHA、输入或种子、参数、预期、实测、判断、原件路径与行号。不同输入、阈值或提交另起行，只有一方覆盖时仍为未对照。作者报告和六步复跑不能顶替亲验。盲审版本见 `acceptance/blind-audit/evidence/commits.jsonl`，汇总见同目录 findings.json，原件 54 项按 SHA256SUMS 保留。
2. **由 ark 定范围再派活。** 建议先 1C，再 1B、1D、1A 扩展。先补可失败的等价回归，再单独修复，保留失败与复跑，检查阳性对照和拒绝率，不删旧测试、不放宽断言。独立模块分工作树，桥和前端只有一个写窗口。新一轮独立审核仅给施工单、context 和四支分支，另造新例，只审不改。修复版与旧版分开对照，合入顺序和是否合并等 ark 裁决。
3. **执行边界。** 本轮仅合成、Mock、协议替身。不连接实机、不扫串口、不部署。G0 物理急停未验收，audit-report.md 的 G1 重连 BOOT 身份风险只读上报。不改 motion_gate、急停、ARM 语义或固件，不由模型或自然语言驱动设备，桥保持标准库 + pyserial。真实标定、走位精度、焦栈、撕裂、样品分割、金标准、液体工艺及目标机性能均待单独确认和授权。报告保存不能证明实物显影成功。
4. **保全证据。** 每个检查点和结束前由指定窗口更新 STATUS 当前状态，决策附日期与决策人追加 DECISIONS。遇红线、基线或备份不符、断言矛盾无解、定向修两轮不过或反复失败无进展，写回阻塞并停下报 ark。与 GOAL 冲突须记入 DELIVERY 并待裁决。未验收或未正式合并的分支与工作树全部保留。

---

## 4　六步工作流与接口地图

供本地维护者排查页面、桥接状态及运行记录。核对日期 2026-12-13。交付分支 `integration/kiosk-six-step`，文档检出 `bf03149`，离线复验代码 `e8dd9c5`。下文的源码路径相对 `MicroCleaningVision/`，`context/`、`acceptance/`、`COORDINATES.md` 与 `DELIVERY.md` 在仓库根目录。

**当前结论为暂缓验收。** 扫描至报告在 Mock 走通，四模块另有独立反例。尚未合入 main，未部署，未接实机或泵。项目目标是去除打印件自身未固化材料并保护已固化结构。流程完成、复检判定、人工决定、外部同步要分别核对。没有证据表明设备已物理到位、已去除材料或结构完好。

### 先找到正确的工作区

| 入口 | 维护时查什么 |
|---|---|
| `tools/kiosk/launcher.py` | Windows 监督程序管理 Edge 和本地 Mock 桥。默认运行目录为 `output/kiosk/`，传给桥的输出根为其下的 `mock/`。 |
| `demo/web_bridge.py` | `main` 创建回环 HTTP 服务，默认端口 8765，默认模式 Mock。单独启动桥时默认输出根为 `output/web_kiosk/`。实际以传入 `Bridge(output_root)` 的路径为准，下文记作 `R/`。先确认输出根，避免将不同会话的文件混在一起。 |
| `webui/index.html` → `app.js` → `pages.js` | `mcv-shell` 管理路由和状态。封面进入 `#work`。在 Mock 选择「MOCK 全流程」才显示正式扫描工作区。该按钮切换前端视图，尚未创建一次扫描。 |
| `webui/loop.js` → `six-step.js` | `usesWorkflowWorkspace` 判定是否使用扫描工作区。`Work.render` 对有 `workflow.visits` 数组且有全图或 `history_only` 的记录渲染六步页。微调期间先渲染 `adjust.js`。审核、报告在工作区内切换，地址栏不必换页。旧数据和中断后的部分扫描另有回退视图。 |

**区分旧脚本。** 在 Mock 中，无参数的 `detect` 或 `rescan` 进入旧合成场景。指定范围的扫描才进入 `_request_scan`，产生 `mock_scan` 全图和本轮目录。另有旧 `workflow.simulate` 回归路径，使用合成轮次。六步意图进入 `_six_action` 后会设置 `workflow.formal`，此时、已有访次或人工决定时以及真实模式均拒绝旧模拟入口。正式复检查 `visits` 和 `decisions`，旧的 `rounds` 可能为空。

### 从界面追到桥

- `app.js` 首次读 `GET /api/state`，通过 `GET /api/events` 的服务器推送事件更新。健康检查为 `GET /api/health`。同一 `session` 内按 `revision` 忽略过期快照。桥重启后重新读取状态，断联时界面提示操作暂停。
- `POST /api/intents` 由 `Bridge.submit` 分派。协议 `mcv-web-v1`，字段有 `request_id`、`intent`、`args`。相同编号与相同内容可返回重复受理，编号相同而内容改变会拒绝。异步任务收到受理后，还要观察 `busy`、`confirmation`、`error` 及对应结果。下列意图名只用于检索源码。
- **页面、阶段、完成状态分开读。** `phase` 描述桥的活动，如 `live → scanning → review`。扫描后通常停在 `review`，由 `workflow.page` 选择 1–5。第 6 页由 `workflow.stage` 的 `reporting / report_failed / done` 决定。微调中显示第 4 页，扫描中显示第 1 页。以 `six-step.js:stepOf` 为准，旧字段 `step` 不能当作六步页码。
- `Bridge.snapshot` 根据 `_workflow_blocked` 给出 `workflow.ready` 和 `blocked_reason`。它们表示能否进入复检。回位前另有逐团校验。首个有效扫描产物出现后，六步页可提前结束并保存已有记录。无有效产物时要处理扫描故障，不能凭空生成扫描报告。

### 六步逐页定位

#### 1　扫描全图与复查

**界面**　`pages.js:Work.render`、`workControlsHTML` 和 `loop.js` 的扫描范围、预检与进度组件。预检列出 3×3、5×5 mm 范围和行程提示。扫描成功后直接到第 2 页，可从「扫描与对照」回到第 1 页。

**桥与文件**　`detect / rescan` → `_request_scan` → `_scan` → `demo/xy_scan.py`。检查参考点、会话授权、真实相机新帧、方向和尺度配置，有行程框时逐格预检。XY 蛇形扫描以 `workflow.run_id` 关联 `scan.artifact_id` 和 `panorama.artifact_id`。查 `R/scans/<run_id>/` 的 `scan_manifest.json`、`tiles/*.gray`、`panorama.png`、`panorama_preview.png`。核对帧数、缺格、未覆盖像素、原点与轴向，看到拼图仍可能存在缺口。

**复查和退出**　`workflow.align` 经 `demo/kiosk_evidence.py:align` 调用 `demo/stitch_alignment.py:rebuild`。派生结果在 `R/analysis/<run_id>/` 的 `alignment.json`、`review.png`、`preview.png`。复用时检查原清单摘要、复查标记和预览文件。页面显示接受邻边比例及拒绝原因，失败回退名义图。对齐图始终 `for_positioning=false`，标点和定位只用名义图。写盘失败时看 `scan.status`、`failure_message` 和 `error`，左栏与预览均应显示「扫描失败」。检查存储、重新建立参考后才可再扫。不要沿用旧图。

#### 2　人工标点及审核

**界面与桥**　`webui/annotation.js` 负责画形状，`app.js` 管理草稿与保存。`target.annotate` 进入 `_annotate_target`，桥验证几何、计算中心和面积。新目标由桥分配 `T1` 等编号。预览触点要映射到名义全图像素，左上为原点，向右、向下为正。中心 `gx / gy` 的单位为 mm。详见 `COORDINATES.md`。

**状态与退出**　取消编辑丢弃草稿。保存后回到审核列表，`target.select` 切换当前团，`target.review` 更新 `included` 并立即保存会话。排除后记录仍在。修改已对焦目标的轮廓或中心会清除现用焦点，旧访次保留为历史。可以返回扫描、选中已纳入目标继续，或提前保存。

#### 3　逐团 Z 对焦

**界面与桥**　`loop.js:targetFocusHTML` 显示前提，`six-step.js:curve` 绘制清晰度、采样阶段、峰位与相对置信度。`workflow.adaptive` 切换自适应与固定策略。`target.focus` 只接受当前已纳入的团号。查 `_focus_requirements`、`_request_target_focus`、`_focus_target`、`demo/workflow_focus.py` 和 `demo/autofocus.py`。

**证据与退出**　桥用原扫描冻结的原点、方向、偏移和尺度计算目标 XY，并核对参考系、相机、Z 下限位配置、可用 Z 窗口和会话授权。过程由 `positioning` 到 `focusing`。每次尝试对应 `R/focus/<attempt_id>.json`，记录团号、XY 脉冲、采样、光照和成像参数等。成功时设置 `Z_focus`，单位 µm。焦点结果保存失败会撤销本次成功状态。低置信可重试、换目标、返回标点或提前保存。末帧复核也不能排除错峰。

#### 4　人工微调

`webui/adjust.js` 与桥的 `_adjust_enter`、`_adjust_action`、`_adjust_finish` 分别管理进入、确认和退出。无需修正时净偏移为零可直接退出，结果为 `exit_zero_delta`。有偏移时进入确认，可返回、提交或按界面流程撤销。每次结束写入 `adjustment_history` 及目标的 `manual_adjustments`，含 `focus_attempt`、基准位置、偏移、终点和结果。

第 5 步要求每个已纳入目标都有焦点和本次尝试的微调记录。实际回位还要求最后一条结果为 `committed` 或 `exit_zero_delta`。撤销、参考失效或重新对焦后应重新核对。多团逐一返回第 3 页处理。不能继续时先退出微调，再保存已完成部分。

#### 5　模拟喷洗复检

**未接泵 · 模拟喷射。** `workflow.visit` 只收团号。桥的 `_request_visit` 从最后一次微调取目标，检查会话、参考系、对焦编号、微调基准、当前 Z、有效范围和行程预算。真实模式必须有 XY 行程框。零距离不记作回位。缺少前提时可返回微调、跳过或结束。强制继续只记录选择，不放宽运动条件。

`_visit` 在原有确认链下分段处理 XY。开始前保存访次，收到到位回执后先保存 `arrived`，再取两帧。回执只证明控制器记录。采像中断可留下到位记录而没有复检摘要，归档时应显示需复核、未知与缺项。

- `demo/kiosk_evidence.py:inspect_frames` 关联 `R/recheck-input/<attempt_id>/gold.png` 和 `reference.json`。元数据含 `sha256`、`attempt_id`、`destination`、`settings`、`registered`、`operator`、`roi_xywh`。最后一项是固定区域的左上角与宽高。配准须独立核实。无金标准或证据不可比时不能认定去除或结构合格。
- `microcleaning/vision/recheck.py` 给出 `review`、`respray_then_recheck` 或 `pass`。去除率 `removal_rate` 存比例，显示为百分数，未知为 `null`。判通过要求去除率至少 90%、金标准结构合格且无阻断理由。当前暗残余与亮结构模型存在误判，结果仅供人工复核。
- `microcleaning/vision/recheck_ledger.py` 将可记录的轮次、图像及摘要写到 `R/recheck.db`。用报告访次的 `ledger_id` 查账本，`visit_id` 对应 `capture_id`。同一账本保留首轮前图，冻结 XYZ 终点、参考系、尝试编号和成像设置。后图重复会拒绝入账。`read_ledger` 只读核对摘要链并从像素复算。
- `workflow.decide` 将登记补喷、跳过、强制继续分别记作 `respray / skip / force`，独立于算法判定。查 `workflow.decisions` 中的时间、团号、尝试号和访次号。登记补喷不会驱动设备。提前结束时，对未通过且尚无相应跳过或强制决定的纳入目标，`finish_decisions` 追加 `skip` 和 `early_finish=true`。

#### 6　保存报告

`workflow.finish` 经 `_workflow_action` 进入 `reporting`。`_workflow_report_payload` 汇总扫描、目标、当前及历史访次、人工决定。`_write_workflow_report` 会核验扫描文件、对焦记录与复检账本。账本丢失或元数据不符时，保留回执、决定和原始摘要，触屏与报告同步降为需复核。原图缺失或被替换时可保存带警告的无图报告。

| 应核对的值 | 含义 |
|---|---|
| `workflow.stage` | `done` 表示本机报告已生成。`report_failed` 时先查存储和错误提示，可重试生成。 |
| `report.json` 的 `status` | `completed / incomplete / stopped` 描述流程及证据完整性。还须看 `warnings`、`scan.status`、`recheck.visits`、`recheck.current_visit_ids` 与 `recheck.decisions`。人工强制继续不会将复检改判通过。 |
| `workflow.report.status` | `pending / synced / failed` 描述共享盘同步。未配置共享目标时本机副本可处于待同步。外部同步失败与本机落盘失败分开处理。 |

`demo/workflow_archive.py:WorkflowArchive.create` 在暂存目录写 `report.json`、`report.html`、可用的原扫描成员和 `sha256.json`，核对后发布为 `R/workflow-runs/<报告编号>/`。通常报告编号等于运行编号。已损坏的旧包保留，恢复重试可使用新的 `recovery_id`。按界面报告链接或本机报告编号查找。备份还要保留原扫描、对齐结果、焦点、金标准、SQLite 账本、标定历史及会话文件。单独复制 HTML 无法复算。

### 重启与维护入口

**重启先看模式。** Mock 的 `R/session_state.json` 保存目标、审核、扫描、工作流和历史。中断或失败扫描优先显示失败并清掉旧全图，编号不一致时拒绝复用。真实模式从 `R/real_scan_notice.json` 读取故障或历史，`history_only` 只供查阅及保存已有记录。重启不恢复运动授权、待确认操作或可继续回位的参考会话。已有报告经 `verified_report` 核对本地清单后才恢复链接，并回读已核验的访次与决定。若首个检查点和失败记录均无法落盘，重开后的显示仍有风险，应对照文件时间、编号和清单排查。

**XY 标定在维护区。** 由维护菜单进入 `six-step.js:calibration`，可关闭返回。桥 `_calibration_action` 检查维护授权有效期。`calibration.measure` 消费已导入的 `R/calibration/inbox/`，其中有 `hardware.txt`、`batch.json` 和相对路径引用的图像。批次字段为 `x`、`y`、`ruler_id`、`pitch_um`、`source` 及可选 `method`。每轴 2–16 遍，每遍 3–32 张，每张关联步数与文件名。页面不自动驱动采集。

`scripts/xy_auto_calibration.py:measure_file` 调用 `microcleaning/vision/xy_calibration.py`。配准估位移，普通刻尺用周期估间距，纯纹理沿用光学配置。查两轴各自的步/mm、µm/像素、重复性及拒绝原因。量测通过后在 `R/calibration/` 保存 `<version>.xy-candidate.json` 与 `latest.json`。后者是候选摘要。人工确认 `calibration.approve` 复查版本、操作者、硬件标识、来源 `bench`、文件摘要和预览时的旧值。合成结果禁止批准。确认记录追加到 `measurement-history.json`，含新旧值、UTC 和摘要。其范围为 `measurement_only`，定位仍使用原配置和扫描清单。

### 离线证据与未决风险

| 查验目的 | 仓内入口 |
|---|---|
| 逐页图审 | `acceptance/six-step/README.md` 索引 17 张 1280×800 截图。失败与重开看 `01-scan-failed*.png`，低置信看 `03-low-confidence.png`，决定及恢复看 `05-review.png`、`06-force.png`、`06-restored.png`，提前结束看 `06-skip.png`。 |
| 浏览器与桥 | `webui/qa/six-step.mjs` 使用 64×43 px 合成感光面、35 格扫描，协议替身代答模拟运动确认。实测标记两团后排除一团、自适应对焦、零偏移退出、单团非零回位、需复核后记录三次人工决定、保存及重开。另测低置信、写盘失败和合成标尺正反例。对齐截图展示重叠不足回退。 |
| 反例与恢复 | `test/test_kiosk_six.py`、`test/test_kiosk_evidence.py`、`test/test_kiosk_integrity.py`、`test/test_kiosk_interruption.py`。另查 `test/test_review_restart.py`、`test/test_workflow_archive.py` 和仓根 `acceptance/six-step/NO-SPRAY-CONTROL.md`。 |
| 复验记录 | `acceptance/README-six-step.md`、`acceptance/verification-e8dd9c5.md`、同名 JSON、`acceptance/six-step.sha256`。既有独立离线复验为 Python 1159 主测试和 412 子测试，覆盖 974 个基线身份，Web 49/49，另有六步浏览器专项。专项有重叠，不累加。本次交接只核对源码与已存证据，未重新运行。 |
| 独立审核 | `acceptance/blind-audit/INDEPENDENT_AUDIT.md`、`acceptance/report-comparison.md` 和 `DELIVERY.md`。冻结分支仍可把断环判为结构完好、把周期位移错收到 360 px、选中副峰或在超窗纹理下给出反向 XY 候选。盲审与集成复验的样例范围不同。负责人亲验与裁决待完成。 |

**尚缺现场证据。** 电源、硬件使能、物理急停、XYZ 实位和限位实时状态、流量及落点、样品面照度均不能由软件标记推定。缺信号时保留未知、拒绝缺前提的动作，允许记录未决结果。只读采样建议见 `DELIVERY.md` 的「缺信号与只读接线建议」。G0 物理急停待验，G1 重连身份风险见 `audit-report.md`。仍需独立核实真实尺度、行程和回位精度、显微图与焦栈、配准和金标准、材料去除与结构保护、目标机内存与触控。任何实机核验均需另行授权。

---

## 5　本地接管与离线复验

2026-12-13 · 面向接手游戏本仓库的本地 agent

**当前结论为 HOLD。** 既有六步离线回归通过，新增盲审反例尚未解决。先保护原工作树、核实冻结版本、独立复验。负责人侧报告待对照，主线合并由 ark 裁决。禁止在本轮连接硬件、扫描串口、启动实机桥、烧录或部署。G0 物理急停未验收，G1 重连身份风险只读上报。保留 motion_gate、急停、ARM、固件、实机定位配置和设备锁原样。

### 一、先辨认资料和版本

- 包结构及包顶层活页见交接包入口 `00-先读我.md`。`ops/` 下的校验工具和本说明属于交接附件。下文其余证据路径均相对 Git 冻结快照 `bf03149` 的**仓库根目录**。不要把解压目录当成能运行项目的 Git 仓库。
- 新会话、压缩恢复或记忆模糊时，按顺序读 `context/GOAL.md`、`STATUS.md`、`DECISIONS.md`、`HANDOFF.md` 和 `context/大创-施工单-四模块修复与触摸屏六步整合-20261212.md`。十行以内复述进度、版本、下一步、阻塞，等 ark 确认。确认后依根目录和 `MicroCleaningVision/AGENTS.md` 阅读六份项目记忆与进度记录，再核查 Git 和原证据。主会话指挥，隔离窗口执行。桥和前端只许同一分支串行写。
- 先读 `DELIVERY.md` 顶部当前结论、`COORDINATES.md`、`acceptance/report-comparison.md`。历史段落只说明当时情况。复跑原件不等于独立盲审。另开盲审窗口时只给施工单、context 和四支，不能预送结论或过程记录。
- 下面的命令只用于已获准的接管和离线复验。凭据变化、基线或备份不符、工作区有改动、安全红线、原断言冲突、定向修两轮仍失败或持续无进展时停下。保留首败，写明卡点供负责人裁决。不要让用户粘贴大段日志，不把口令、私钥、个人路径或运行数据收入交付件。

| 用途 | Git 名称 | 冻结提交 | 建议新目录 |
|---|---|---|---|
| 基线 | main | b748f3d7f489eb739fb0a40815ee22520bbdc078 | base |
| 复检 | feat/recheck-ledger | be42d93bc0092b46b3756342c49123017b3c045d | recheck-ledger |
| 拼接 | feat/stitch-alignment | 5c727a2e663defbf8da6af3676afccbecd512dee | stitch-alignment |
| 对焦 | feat/autofocus-scoring | 37b45ced63760d892e7ed4148706457ab6e8cea4 | autofocus-scoring |
| XY | feat/xy-auto-calibration | 6f62ae0ad4c66ac05023a06b6778f3c54707e627 | xy-auto-calibration |
| 当时独立跑过的代码 | 集成历史点 | e8dd9c52c13851333e00eedfccde445079810c29 | code |
| 含验收工具、截图及盲审材料 | integration/kiosk-six-step | bf0314997fce91aa4f3be7c62d55d0f1b697d31d | review |

`bf03149` 相对 `e8dd9c5` 在项目内只更新了项目状态和说明文档，完整项目树散列会不同。仓内 STATUS 提及的 `94d2d1f` 是交付文档前的记录。云端开工备份分支不保证在本地存在，勿把新建的同名引用当作原备份。四支开工提交分别是复检 `c7a9f51`、拼接 `bd15867`、对焦 `f4ec9a5`、XY `aec12cf`。工具已固定完整提交号和祖先关系。

### 二、Windows 10 初查

在新开的普通 PowerShell 窗口执行。按实际位置修改短路径，保留空格路径的引号。示例中的 `D:\mcv-handoff` 是解压后的包根，`D:\mr13` 须为不存在的全新仓外目录。先通过独立可信来源核对交接包，再调用其中工具。该工具使用 Python 3.10 以上标准库和现有 Git。包校验不依赖 Git。若没有 Python 启动器，把 `$Py` 改成已存在的 Python 可执行文件绝对路径。

```powershell
$ErrorActionPreference = 'Stop'
$Pkg = 'D:\mcv-handoff'
$Base = 'D:\mr13'
$Py = py -3.12 -I -B -c "import sys; print(sys.executable)"
if ($LASTEXITCODE -ne 0) { throw 'Python unavailable' }
$Tool = Join-Path $Pkg 'ops\verify-handoff.py'
function Invoke-HandoffCheck {
    & $Py -I -B $Tool @args
    if ($LASTEXITCODE -ne 0) { throw 'Handoff check failed' }
}
function Invoke-HandoffGit {
    & git --no-optional-locks -c core.fsmonitor=false @args
    if ($LASTEXITCODE -ne 0) { throw 'Git check failed' }
}
Invoke-HandoffCheck --package $Pkg
Invoke-HandoffGit --version
if (Test-Path -LiteralPath $Base) { throw 'Choose a new empty destination' }
$Store = Join-Path $Base 'objects'
$W = Join-Path $Base 'review'
$Tip = 'bf0314997fce91aa4f3be7c62d55d0f1b697d31d'
$Code = 'e8dd9c52c13851333e00eedfccde445079810c29'
```

`--package` 在解压目录核对 `HANDOFF-SHA256SUMS.txt`。每行是 SHA-256、两个空格和区分大小写的相对路径。排除清单自身。多文件、缺文件、字节不符、重复路径、越界路径、链接或重解析点均停止。文件数量见 `00-先读我.md`。该检查检验包内一致性，来源真实性仍要独立确认。

#### 路径 A · 已有游戏本仓库且已具备冻结对象

`D:\mcv-z-build` 是记录中占用本地 main 且有未提交固件改动的旧工作树。**不在该路径操作。** 另选已知干净的完整仓库根作来源。先列出旧工作树位置，保护固件、`kiosk.local.json`、`data/`、`output/`、图像、账本和本机秘密。不要切分支、拉取合并、重置、暂存、清理、改换行、改认证或删除旧分支。不要向旧仓写入任何文件。

```powershell
$Old = 'D:\path-to-existing-clean-repo'
Invoke-HandoffGit -C $Old worktree list --porcelain
Invoke-HandoffGit -C $Old rev-parse --show-toplevel
Invoke-HandoffGit -C $Old rev-parse HEAD
$dirty = @(Invoke-HandoffGit -C $Old status --porcelain=v1 --untracked-files=normal)
if ($dirty.Count) { throw 'Local changes. Preserve and stop.' }
Invoke-HandoffCheck --repo $Old --objects-only --check-origin
```

核对显示的根目录和当前 HEAD 是否符合该来源的预期。工具只查本地保存的六个 origin 引用，未询问 GitHub；`--objects-only` 不认证来源工作区。若本地引用过期、对象缺失或有不明修改，停止这条路径并记录差异。不得用另一种方式擅自覆盖或变基。已确认继续按冻结版复查且需另取远端时，选路径 B。

下段仅在路径 A 初查无误后执行。它创建全新对象仓，将六个已核对引用从旧仓只读取出。所有新引用及后续 worktree 元数据均位于 `$Base` 内。旧仓无需增加分支、提交或工作树。

```powershell
$Names = @('main','integration/kiosk-six-step','feat/recheck-ledger',
           'feat/stitch-alignment','feat/autofocus-scoring','feat/xy-auto-calibration')
$Specs = @($Names | ForEach-Object {
    $ref = 'refs/remotes/origin/' + $_
    '{0}:{0}' -f $ref
})
New-Item -ItemType Directory -Path $Base | Out-Null
Invoke-HandoffGit init --quiet $Store
Invoke-HandoffGit -C $Store fetch --no-tags --no-recurse-submodules $Old @Specs
```

#### 路径 B · 全新克隆

与 A 二选一。仅在已有 GitHub 读取权限、允许联网取代码时执行。使用现有凭据，遇到登录或凭据异常停下。普通完整克隆只在新目录写入；不浅克隆、不递归获取子模块。完成后无需联网。若远端 main 或其他分支已前移，记录实际 SHA 和差异，停止并交 ark 裁决。

```powershell
New-Item -ItemType Directory -Path $Base | Out-Null
Invoke-HandoffGit clone --no-checkout --no-tags --no-recurse-submodules https://github.com/fangfangzhouhang/3d.git $Store
```

#### 两条路径汇合 · 冻结检出

```powershell
Invoke-HandoffCheck --repo $Store --objects-only --check-origin
function New-HandoffTree([string]$Folder, [string]$Commit, [string]$Label) {
    if (Test-Path -LiteralPath $Folder) { throw 'Destination exists' }
    Invoke-HandoffGit -c core.autocrlf=false -c core.eol=lf -C $Store worktree add --detach $Folder $Commit
    Invoke-HandoffCheck --repo $Folder --checkout $Label --check-origin
}
New-HandoffTree $W $Tip 'integration/kiosk-six-step'
```

`--check-origin` 读取本地远端跟踪引用。路径 A 反映取出时的本地记录，路径 B 反映克隆时的远端快照。核对 `OK checkout` 和退出码 0。默认检查 `bf03149`、暂存区、未跟踪文件和 1302 个普通跟踪文件的原始 Git 字节，忽略项及 `personal_agent` 子模块内容不在范围。工具也核对下列清单和路径集合。

| 清单 | 被检提交及覆盖 |
|---|---|
| `acceptance/six-step.sha256` | 集成版与基线相差 168 路径，167 个文件逐项核对，排除清单自身 |
| `acceptance/six-step-change.tsv` | 核对 168 条路径与记录合计 +25900 / −140，含 17 张二进制截图 |
| `acceptance/blind-audit/SHA256SUMS` | 独立目录内 54 项，排除清单自身 |
| `acceptance/<模块>.sha256` | 各自修复提交中 XY 15、拼接 14、复检 13、对焦 13 项，各排除清单自身 |

**不要在集成工作树将四份分支清单套用到当前文件。** 工具直接从各提交读取 Git blob。Windows 工作副本如因 CRLF 不同而报错，停用该副本，不改原文件或全局配置。查明转换来源后用新的隔离目录和上述单条命令的 LF 设置重新检出，仍按字节核对。

如只复验六步及盲审，无需再建四支工作树。需逐支只读查看时，以下各目录均与 `review` 并列。建议一次只选要核对的那一行。不要在同一目录来回切换或直接修改冻结快照。

```powershell
New-HandoffTree "$Base\recheck-ledger" 'be42d93bc0092b46b3756342c49123017b3c045d' 'feat/recheck-ledger'
New-HandoffTree "$Base\stitch-alignment" '5c727a2e663defbf8da6af3676afccbecd512dee' 'feat/stitch-alignment'
New-HandoffTree "$Base\autofocus-scoring" '37b45ced63760d892e7ed4148706457ab6e8cea4' 'feat/autofocus-scoring'
New-HandoffTree "$Base\xy-auto-calibration" '6f62ae0ad4c66ac05023a06b6778f3c54707e627' 'feat/xy-auto-calibration'
```

### 三、正式七阶段离线复验

以 `acceptance/README-six-step.md`、`verification-e8dd9c5.json` 和 `verify-six-step.py` 为准。云端为 Python 3.12.14、pytest 9.2.0、pyserial 3.5、NumPy 2.3.5、opencv-python-headless 4.14.0.94、Pillow 13.0.0、matplotlib 3.10.8、Node 24.22.3、Playwright JS 1.62.1 和配套 Chromium Headless Shell 151。原科学报告依赖约束 Pillow <13，勿混用两套环境、勿混装两种 OpenCV、勿自动下载安装或修改用户环境。

下例使用已准备好的专用 Python 和 Node 环境，换成实际路径。每行设置只影响本次新开的 PowerShell 及子进程。检查 Playwright 包及浏览器配套版本，输出目录必须位于任何 Git 仓库以外，父级不得含 `.git`。同一时刻只跑一份验收，勿处理或绕过设备锁。

```powershell
$TestPy = 'D:\mcv-qa\venv\Scripts\python.exe'
$env:MCV_PLAYWRIGHT_PATH = 'D:\mcv-qa\node_modules\playwright'
$env:MCV_QA_BROWSER = 'D:\mcv-qa\chrome-headless-shell-win64\chrome-headless-shell.exe'
$env:MCV_IMAGE_BROWSER = $env:MCV_QA_BROWSER
$Out = Join-Path $Base 'results'
New-Item -ItemType Directory -Path $Out | Out-Null
$Runner = Join-Path $W 'acceptance\verify-six-step.py'
$Source = $W
& $TestPy -I -B $Runner --repo $Source --output-parent $Out --check
if ($LASTEXITCODE -ne 0) { throw 'Preflight failed' }
& $TestPy -I -B $Runner --repo $Source --output-parent $Out
if ($LASTEXITCODE -ne 0) { throw 'Review first_failure and stage logs' }
Invoke-HandoffCheck --repo $W --check-origin
```

要严格重跑历史提交，在预检前执行 `New-HandoffTree "$Base\code" $Code 'e8dd9c5'` 及 `$Source = "$Base\code"`。继续用 `$W` 内的验收器，历史点尚未随仓提供验收器。先确保 `$Source` 指向本轮目标。

- `--check` 仅预检。正式命令使用独立临时副本、空串口枚举、拦截真实打开、Mock 与协议替身，允许测试自身的 127.0.0.1 临时服务。历史 Web 改图只影响副本。不要单独运行真实桥、原始串口脚本或手改四张历史图。
- 每次打印独立 Evidence 目录。核对退出码 0、`summary.json` 中的提交号、`mode=mock`、`status=passed` 和七阶段结果，另核 `screens/` 的 17 张截图。失败看 `first_failure` 及对应日志，首败也要保留。截图含时间和运行标识，字节可不同，随仓图用总清单校验。
- 对照历史值逐项复算。全量 1159 主测试 + 412 子测试、974/974 基线身份，HTTP 4+7、合成专项 102+6、拼接 40/40 与全尺寸、Web 49/49、六步浏览器走通。复检合成 120/120，对焦主例 72/72、压力 500 输出和 20 拒绝。专项与全量重叠。脚本主测试门槛为第四次集成时的 1121，不能用退出码代替核对 1159。少项或新增失败均记录并停下。
- 均属离线软件证据。未验证实机定位、显影去除率、保护结构或真实执行。对齐图仅复查、合成候选不可生效、复检不直接补喷、未接泵。

### 四、单独复跑盲审原件

七阶段不包含盲审反例。Windows 可先从仓外标准库读取冻结证据，命令只作汇总，不运行设备或算法。

```powershell
$Audit = Join-Path $W 'acceptance\blind-audit'
& $Py -I -B "$Audit\grade.py" "$Audit\evidence"
if ($LASTEXITCODE -ne 0) { throw 'Evidence unreadable' }
```

完整复现按 `acceptance/blind-audit/REPRODUCE.md`，使用与现有 Git 检出兼容的隔离 Linux 环境和专用解释器。原件采用 Linux 浏览器包装器。示例显式选择可信、已装且能离线导出本地 SVG 的浏览器，保留浏览器原有沙箱；不改原件权限，不在 Windows 直接运行 shell 包装器。若使用 WSL，先确认 Linux Git 能在指定目录读取相同提交。不要跨系统复用不可解析的 worktree 指针。

```bash
set -eu
W=/absolute/path/to/review
PY=/absolute/path/to/venv/bin/python
export AUDIT_TMP=/var/tmp
export MCV_IMAGE_BROWSER=/absolute/path/to/chrome-headless-shell
unset PYTHONOPTIMIZE PYTEST_ADDOPTS PYTHONPATH MCV_DATA_DIR MICROCLEANING_DATA_ROOT
export PYTHONDONTWRITEBYTECODE=1
cd "$W/acceptance/blind-audit"
sha256sum -c SHA256SUMS
OUT="$(mktemp -d "$AUDIT_TMP/mcv-blind-XXXXXXXX")"
"$PY" -B provenance.py --workspace "$W" > "$OUT/commits.jsonl"
"$PY" -B check.py --workspace "$W" --mode all --out "$OUT"
rc=0
"$PY" -B grade.py "$OUT" --gate > "$OUT/grade.json" || rc=$?
cat "$OUT/grade.json"
printf 'gate=%s evidence=%s\n' "$rc" "$OUT"
```

`check.py` 按固定 SHA 用本地 Git 归档四支和基线，检查串口及相机隔离替身。使用同一全历史仓库即可。只有在完整运行成功、汇总 JSON 可读且显示 HOLD 时，`--gate` 的退出码 1 才符合原记录。普通异常、缺依赖、缺日志均单独排查。原记录必测项含闭环等保护结构被切开后错放 2 例、周期拼接错收 3 例、对焦副峰 4 例、删目标字段再换号 1 例。另有 XY 方向等扩展观察。按 `acceptance/report-comparison.md` 对照双方结果，分歧交 ark。

接管工具的 Linux 快速自测见同目录 `SELFTEST.txt`。本指南编写时未重新克隆、建工作树或跑完整测试，未在 Windows 实跑。交付日志与截图仅留脱敏证据，未验收或未正式合并的分支和工作树保留。不得自动清理原有资产。
