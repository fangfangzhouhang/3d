# 微觅数据审核工作台 · 2026-12-16

## 恢复入口

- 用户已确认预标注方案并追加独立工作台、手机/电脑审核、游戏本执行、旧图统一到 Drive、审批后入云端数据集。本次不训练、不控制设备、不动桥或固件、不合 main。只合入 exp/llm-preannotate。
- 远端 main 基线 b748f3d7f489eb739fb0a40815ee22520bbdc078。现场交接来自 integration/kiosk-focus-layout-20261215 的 5952fa7，完整旧状态见同提交 context/STATUS.md。对焦、界面仅有离线证据，未新增现场验收。GOAL 与历史决策不改写。
- 四树 mcv-review-{integration,ui,data,pipeline}-1216/3d。子分支 feat/mcv-review-{ui,data,pipeline}-1216。集成者独占服务、接口、文档和合并。其他三树按 web、store、pipeline 隔离。
- 先读 context/GOAL.md、STATUS.md、DECISIONS.md、HANDOFF.md 及 review/PROCESS.md。按 git rev-parse HEAD 和远端分支回读确认当前版本，禁止根据旧检出补丢失内容。

## P3 已可试用

启动 MicroCleaningVision/experiments/llm_preannotate/start-review.cmd。游戏本本机端口 8768，手机在同一 Tailscale 专网用工作台的一次性配对码连接，勿在仓内记录地址及口令。已有服务勿重复开。数据根为 Drive 大创数据库/cured_uncured_v1，catalog.json 指向当前版本。禁止清理未审草稿、旧件或现场工作树。
- 117 张入库，62 树脂、24 塑料隔离、31 历史触屏待确认材质。12 张本地样本草稿、41 掩码，未人工审批，未训练。云端已核对。逐项计时与测试见 review/PROCESS.md 及 acceptance/review-1216/。
- 尚待负责人实际看图和人工抽查、独立手机及新采集组验证。多模态 API 调用需真实图外发及费用许可。以后优化前保留本轮 12 张基线，按同图比较，不要把机器计时当人工效率。
