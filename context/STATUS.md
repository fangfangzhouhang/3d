# 微觅数据审核工作台 · 2026-12-16

## 恢复入口

- 用户已确认预标注方案并追加独立工作台、手机/电脑审核、游戏本执行、旧图统一到 Drive、审批后入云端数据集。本次不训练、不控制设备、不动桥或固件、不合 main。只合入 exp/llm-preannotate。
- 远端 main 基线 b748f3d7f489eb739fb0a40815ee22520bbdc078。现场交接来自 integration/kiosk-focus-layout-20261215 的 5952fa7，完整旧状态见同提交 context/STATUS.md。对焦、界面仅有离线证据，未新增现场验收。GOAL 与历史决策不改写。
- 四树 mcv-review-{integration,ui,data,pipeline}-1216/3d。子分支 feat/mcv-review-{ui,data,pipeline}-1216。集成者独占服务、接口、文档和合并。其他三树按 web、store、pipeline 隔离。
- 先读 context/GOAL.md、STATUS.md、DECISIONS.md、HANDOFF.md 及 review/PROCESS.md。按 git rev-parse HEAD 和远端分支回读确认当前版本，禁止根据旧检出补丢失内容。

## P2 集成验收中

已导入 117 张并核实本地哈希，三条子树已集成，独立审查发现的并发与索引风险已修。详见 review/PROCESS.md。正在确认 Drive 远端、实图计时、配对和使用体验。未启动训练、人工放行或外部模型。
