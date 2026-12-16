# 微觅数据审核工作台 · 2026-12-16

## 恢复入口

- 用户已确认预标注方案并追加独立工作台、手机/电脑审核、游戏本执行、旧图统一到 Drive、审批后入云端数据集。本次不训练、不控制设备、不动桥或固件、不合 main。只合入 exp/llm-preannotate。
- 远端 main 基线 b748f3d7f489eb739fb0a40815ee22520bbdc078。现场交接来自 integration/kiosk-focus-layout-20261215 的 5952fa7，完整旧状态见同提交 context/STATUS.md。对焦、界面仅有离线证据，未新增现场验收。GOAL 与历史决策不改写。
- 四树 mcv-review-{integration,ui,data,pipeline}-1216/3d。子分支 feat/mcv-review-{ui,data,pipeline}-1216。集成者独占服务、接口、文档和合并。其他三树按 web、store、pipeline 隔离。
- 先读 context/GOAL.md、STATUS.md、DECISIONS.md、HANDOFF.md 及 review/PROCESS.md。按 git rev-parse HEAD 和远端分支回读确认当前版本，禁止根据旧检出补丢失内容。

## P4 · 等待看图

- 试用代码与验收入口见 15590fb。先开 [工作台说明](../MicroCleaningVision/experiments/llm_preannotate/README.md) 中的 start-review.cmd，端口 8768。服务在运行就直接打开。其他终端用「连接手机」配对，必须在同一 Tailscale 专网，禁止多机同时写库。
- 共享 MCV-Captures 原已映射到 Drive 大创数据库。新组读 dataset_inbox，统一库 cured_uncured_v1 以 catalog.json 为准。117 张已核对，树脂 62、塑料隔离 24、触屏待认材质 31。C 盘原件保留，原件和未审草稿均勿清理。
- 「树脂 / 待审核」共 12 张，暗区候选 + SAM 2.1，41 个掩码，人工通过 0。首张 20.922 秒，余下中位 0.969 秒，整批 31.402 秒，不含人工和云同步。首图优先核对沟槽边缘。保留该批原始版本以便同图比较。
- [验收与复验](../acceptance/review-1216/DELIVERY.md) · [过程 P0–P4](review/PROCESS.md) · [旧现场状态](https://github.com/fangfangzhouhang/3d/blob/5952fa76a82c6f4b57af5668f66851782b508e64/context/STATUS.md)。先人工审 12 张、验独立手机和一组新采集。外部多模态 API 尚未调用，外发和费用需另获许可。

## P5 · 视觉改版进行中

原版与验收基线 ac3d2fb。独立审美初审见 [过程记录](review/PROCESS.md)。本轮只改审核工作台前端，待同图复审。
