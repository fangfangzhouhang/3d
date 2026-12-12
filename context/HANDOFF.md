# HANDOFF — 接手说明（新 agent / 压缩恢复后按此顺序读）

## 阅读顺序

1. GOAL.md — 最终目标、定版口径、红线（稳定层）
2. STATUS.md — 当前进度、分支状态、待办、高频细节（活文件）
3. DECISIONS.md — 决策日志（只追加）
4. 当前施工单（STATUS.md「进行中任务」指向的文件）

## 工作规矩

- 开工前先读 context/ 四件套；与施工单冲突时，GOAL 红线优先，冲突点报告负责人不擅自裁决。
- 每个检查点更新 STATUS.md（进度、分支 HEAD、阻塞、下一步）；新决策追加 DECISIONS.md（注明日期与决策人）。
- 会话结束前把本会话关键进展写回 STATUS.md——对话会被压缩，文件不会。
- 交付格式：成果推分支不推 main；DELIVERY.md 附主张-证据对照表；SHA-256 清单覆盖改动文件；一键复现命令齐全。推不上 GitHub 时整包 zip 发 ffzh0625@gmail.com。
- 验收四层：作者自测 → 独立审核（构造新反例、不修代码）→ Muse 拉回产物独立复跑亲验 → ark 裁决合并。
- 组织方式：独立任务多工作树并行（一 agent 一任务一工作树一分支、文件集不重叠）；共享状态（桥/前端）单分支串行，禁多子 agent 同写。

## 验收命令参考

- 测试计数：cd MicroCleaningVision && python -m pytest test --collect-only -q（main 基线 974）
- 全量回归：python -m pytest test -q（缺 Kiosk 浏览器环境时 5 个 SVG 导出测试失败属环境问题，须逐项说明）
