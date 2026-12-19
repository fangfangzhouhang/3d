# 微觅数据审核工作台 · 2026-12-16

## 2026-12-19 · 本地分割在途

- 继续 `exp/llm-preannotate`，起点 `739f6612371afca09b316fa0c44db36e17b489a3`，不合 main。现场对焦版为另一分支的 5952fa7，ark 已确认部署至微型电脑，非本次现场验收。
- 负责人已批准 V1 首版、V1.1 取消前四项截断、V2 多尺度候选、V2.1 多种 SAM 提示的同图比较。先核对大面积疑似未固化区及误圈结构。金标准参考未接，外部模型关闭，禁止训练或触碰设备链。
- Google Drive 大创数据库/cured_uncured_v1 为唯一工作库。开工时 117 张，其中首批 12 张树脂有机器首版，共 41 个掩码。第 1 张另有人工草稿 r2。只读原件和历史，不调用工作台保存或更新索引，实验只在 reports 下的新目录。原图、标注、索引共 214 文件，事后逐字节核对。
- 本次第一检查点只去除本地候选四项截断，其他过滤与 SAM 选择不动。待运行同图四版并出比较页，尚无人工真值结论。

## 12 月 16 日试用记录

- 用户已确认预标注方案并追加独立工作台、手机/电脑审核、游戏本执行、旧图统一到 Drive、审批后入云端数据集。本次不训练、不控制设备、不动桥或固件、不合 main。只合入 exp/llm-preannotate。
- 远端 main 基线 b748f3d7f489eb739fb0a40815ee22520bbdc078。现场交接来自 integration/kiosk-focus-layout-20261215 的 5952fa7，完整旧状态见同提交 context/STATUS.md。对焦、界面仅有离线证据，未新增现场验收。GOAL 与历史决策不改写。
- 四树 mcv-review-{integration,ui,data,pipeline}-1216/3d。子分支 feat/mcv-review-{ui,data,pipeline}-1216。集成者独占服务、接口、文档和合并。其他三树按 web、store、pipeline 隔离。
- 先读 context/GOAL.md、STATUS.md、DECISIONS.md、HANDOFF.md 及 review/PROCESS.md。按 git rev-parse HEAD 和远端分支回读确认当前版本，禁止根据旧检出补丢失内容。

## P6 · 工作台新版待负责人试用

- 原始计时基线 ac3d2fb。先开 [工作台说明](../MicroCleaningVision/experiments/llm_preannotate/README.md) 中的 start-review.cmd，端口 8768。服务在运行就直接打开。其他终端用「连接手机」配对，必须在同一 Tailscale 专网，禁止多机同时写库。
- 共享 MCV-Captures 原已映射到 Drive 大创数据库。新组读 dataset_inbox，统一库 cured_uncured_v1 以 catalog.json 为准。117 张已核对，树脂 62、塑料隔离 24、触屏待认材质 31。C 盘原件保留，原件和未审草稿均勿清理。
- 「树脂 / 待审核」共 12 张，暗区候选 + SAM 2.1，41 个掩码，人工通过 0。首张 20.922 秒，余下中位 0.969 秒，整批 31.402 秒，不含人工和云同步。首图优先核对沟槽边缘。保留该批原始版本以便同图比较。
- [验收与复验](../acceptance/review-1216/DELIVERY.md) · [过程 P0–P6](review/PROCESS.md) · [旧现场状态](https://github.com/fangfangzhouhang/3d/blob/5952fa76a82c6f4b57af5668f66851782b508e64/context/STATUS.md)。先人工审 12 张、验独立手机和一组新采集。外部多模态 API 尚未调用，外发和费用需另获许可。
- 界面版本 4ee9f43。新版入口为「样本库」筛选并点图，候选局部图定位，按住 M 对照原图，「修订」改类或画图，信息图标查详情，右上切换主题。已做独立审美复核与桌面、移动视口测试。现场设备、服务端、真实审核状态未改。
