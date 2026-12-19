# HANDOFF — 接手说明（新 agent / 压缩恢复后按此顺序读）

## 阅读顺序

1. GOAL.md — 最终目标、定版口径、红线（稳定层）
2. STATUS.md — 当前进度、分支状态、待办、高频细节（活文件）
3. DECISIONS.md — 决策日志（只追加）
4. HANDOFF.md — 本交接规则
5. STATUS.md 指向的现行施工单或负责人直接追加的任务与决策

## 工作规矩

- 开工前先读 context/ 四件套；与施工单冲突时，GOAL 红线优先，冲突点报告负责人不擅自裁决。
- 每个检查点更新 STATUS.md（进度、分支 HEAD、阻塞、下一步）；新决策追加 DECISIONS.md（注明日期与决策人）。
- 会话结束前把本会话关键进展写回 STATUS.md——对话会被压缩，文件不会。
- 交付格式：成果推分支不推 main；DELIVERY.md 附主张-证据对照表；SHA-256 清单覆盖改动文件；一键复现命令齐全。推不上 GitHub 时整包 zip 发 ffzh0625@gmail.com。
- 验收四层：作者自测 → 独立审核（构造新反例、不修代码）→ Muse 拉回产物独立复跑亲验 → ark 裁决合并。
- 组织方式：独立任务多工作树并行（一 agent 一任务一工作树一分支、文件集不重叠）；共享状态（桥/前端）单分支串行，禁多子 agent 同写。

## 验收入口

从 STATUS.md 进入本轮 DELIVERY.md，按该提交的清单和复跑命令验收。历史测试数量与环境故障不作为新版本的通过依据。分支、现场包和设备身份分开核对。

## 2026-12-12 起长期执行的协作补充

ark 确认本补充与施工单同等效力。主对话只负责指挥和接收结论，实际工作由隔离窗口完成，细节保存在文件中。

1. 负责人只需提供施工单和 context 引用。各窗口自行到仓库查阅相关局部，不要求负责人粘贴大段代码或日志。
2. 对话只报状态变化、检查点结论和阻塞。日志、截图、清单等证据随仓交付，不把整段测试输出贴回对话。
3. 每完成施工单一步汇报一次。中间不作闲聊式进度汇报，仅遇阻塞提前打断。
4. 盘点、搜索、审查、构造反例等只读探索交给子 agent，主会话只收结论。涉及共享状态的 web_bridge 和 webui 只在同一分支串行写入，同一时段仅一个窗口有写入权。
5. 以仓内 context/ 四件套保存工作状态。检查点更新 STATUS.md，新决策附日期和决策人追加到 DECISIONS.md，会话结束前写回进度。压缩或新会话后，依次读 GOAL.md、STATUS.md、DECISIONS.md、本 HANDOFF.md，再读当前施工单。先用不超过十行复述进度、版本、下一步和阻塞，经 ark 确认后才继续。

## 第一步独立复核（2026-12-12，长期执行）

ark 确认与施工单同等效力。第 1 步四支修复完成后，必须新开一个对话审核。新对话只给施工单、context/ 和四支分支，不提供作者的过程记录与自述。审核者按施工单的验收标准另造反例，不能只复跑作者测试。只审核，不修代码，报告落文件并随 DELIVERY 交付。负责人同时独立亲验。两份报告须对照合并，分歧项由负责人裁决。

## 2026-12-12 补充执行入口

按[根目录 AGENTS.md](../AGENTS.md)执行。上文阅读清单的施工单排在本 HANDOFF.md 之后。对过程记忆模糊时，主动按同一顺序重读并复述，等 ark 确认。记忆与文件不符时以文件为准。每次汇报用一句话对照 GOAL 说明是否推进及剩余差距。仅 ark 能修改 GOAL，变更后在下一检查点重读。触发根目录停机条件或发现当前工作与新目标冲突，立即停下，写回卡点并等待裁决。

## 2026-12-12 精简与收尾

检查点和会话结束时更新 STATUS.md 的现状，保留有效边界、阻塞及待办，过期内容仅在文末「历史」索引或交给 Git 留存。按[仓库精简与证据保留](../AGENTS.md)清理本任务自建的临时产物，证据随仓。工作树和分支须在任务完成、验收并正式合并后再清理。先列完整路径和分支名逐项核实，归属不明的保留并报告 ark。

## 2026-12-19 · 双端共同入口

按前述顺序阅读，随后进入 [INTEGRATION.md](INTEGRATION.md)。工作台与触屏共用 GOAL、STATUS、DECISIONS、HANDOFF、INTEGRATION。更新由协调者一次编写、同步两端、比对文件内容。分工验收文档只保存模块证据。不可把不同分支的产品树相互覆盖，也不要把已推送、已部署、实物验收三种状态混为一谈。

- [触屏接入前的状态](https://github.com/fangfangzhouhang/3d/blob/c78b65f4eacc63b62773cca20b4236d21ab62be3/context/STATUS.md) · [原型与说明](https://github.com/fangfangzhouhang/3d/blob/c78b65f4eacc63b62773cca20b4236d21ab62be3/acceptance/kiosk-capture-1219/DELIVERY.md)
- [工作台接入前的状态](https://github.com/fangfangzhouhang/3d/blob/c5a481d2986c5451722a55ae1abab0d3800e9cbe/context/STATUS.md) · [早期联调](https://github.com/fangfangzhouhang/3d/blob/c5a481d2986c5451722a55ae1abab0d3800e9cbe/acceptance/capture-1219/DELIVERY.md) · [审核及训练包](https://github.com/fangfangzhouhang/3d/blob/c5a481d2986c5451722a55ae1abab0d3800e9cbe/acceptance/workflow-1219/DELIVERY.md)

### 12 月 19 日 · 正式软件交接

到 [双端共同进度](STATUS.md) 取版本，按 [部署单](MUSE-DEPLOY.md) 区分两台机器。临时目录和原型证据不能写成现场结果。现在两分支共用四件套、INTEGRATION、MUSE-DEPLOY。今后每次双端交付由一名协调者更新共同文本，分支各自仅保留模块实现和证据。工作台仓库的 `acceptance/capture-live-1219/verify_pair.py` 可在本次交付版本核对六份记录、正式运行代码及变更清单。新工作从共同状态续接，保留本次版本供复核。
