# 微觅数据审核工作台 · 2026-12-16

## 恢复入口

- 用户已确认预标注方案并追加独立工作台、手机/电脑审核、游戏本执行、旧图统一到 Drive、审批后入云端数据集。本次不训练、不控制设备、不动桥或固件、不合 main。只合入 exp/llm-preannotate。
- 远端 main 基线 b748f3d7f489eb739fb0a40815ee22520bbdc078。现场交接来自 integration/kiosk-focus-layout-20261215 的 5952fa7，完整旧状态见同提交 context/STATUS.md。对焦、界面仅有离线证据，未新增现场验收。GOAL 与历史决策不改写。
- 四树 mcv-review-{integration,ui,data,pipeline}-1216/3d。子分支 feat/mcv-review-{ui,data,pipeline}-1216。集成者独占服务、接口、文档和合并。其他三树按 web、store、pipeline 隔离。
- 先读 context/GOAL.md、STATUS.md、DECISIONS.md、HANDOFF.md 及 review/PROCESS.md。按 git rev-parse HEAD 和远端分支回读确认当前版本，禁止根据旧检出补丢失内容。
## P0 已完成

四树已开，三个实现模块并行中，服务和审核由集成树负责。待实际导入、推理、桌面与手机布局回归、同步验证和独立验收。
