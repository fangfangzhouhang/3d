# 微觅数据审核工作台 · 2026-12-19

## 12 月 19 日 · 本地四版对照已交付，等人工判断

- `exp/llm-preannotate` 从 `739f661` 继续。开工提交 `3b57771`，完工版本为本条记录所在提交。见[证据与复验命令](../acceptance/local-1219/DELIVERY.md)和[逐图数字](../acceptance/local-1219/measurements.csv)。未合 main。现场对焦版 5952fa7 已部署微型电脑，依据为 ark 确认，本次未碰现场。
- 只读 Google Drive 大创数据库/cured_uncured_v1。交付目录为 `reports/local-comparison-20261219-154532-141113/`。打开 index.html 或 overview.png 看十二张同图五列，detail_07_10.png 看横沟下方。此前的两次试跑为调试记录。117 张库图中 12 张草稿、105 张未处理，214 个源文件开工至收工核对无异，首图人工草稿 r2 与历史机器版本均保留。
- SAM 2.1 Tiny 真图结果。按 V1 原机器、V1.1 去前四限制、V2 多尺度、V2.1 多提示的顺序，掩码数 41 / 88 / 123 / 113，末版另 8 个仅框。07–10 横沟下观察窗前两版全 0，V2.1 覆盖 2364 / 2748 / 2582 / 2449 像素。03–06 右上角改为仅框，11–12 筋条处需警惕误报。候选均非真值。
- 工作台测试 46 项、浏览器合成 4 宽、117 份核验通过。独立检查重建 48 张叠加图、核对 60 张内嵌图、637 项清单和 14 项合成复核。对比页已在本机实看。工作台新选择仅开放给无版本的树脂图，原运行进程未重启。
- 未接外部模型、金标准结构、训练、设备流程。下一步由熟悉实物的人审核轮廓、边缘和遗漏，用另一组新工件计时。未验新采集组、独立手机和云同步，未得出准确率或节省工时结论。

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
