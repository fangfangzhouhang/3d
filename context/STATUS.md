# STATUS — 当前状态 · 2026-12-13

## 进行中任务

[四模块修复与触摸屏六步整合施工单](大创-施工单-四模块修复与触摸屏六步整合-20261212.md) · GitHub `fangfangzhouhang/3d`

**第 1 步暂缓验收。** 四支已推送并依次合入集成分支供复验。第 1 步新对话盲审是在第 2 步合入后追加，发现下列新反例。未合 main，未接实机或泵，分支与工作树全部保留。

| 分支 | 开工基线 → 复审快照 | 核验结果与剩余风险 |
|---|---|---|
| `main` | `b748f3d`（PR #48） | Python 基线 974 主测试、396 子测试 |
| `feat/recheck-ledger` | `c7a9f51` → `be42d93` | 最高优先。切开闭环仍判保护结构合格 |
| `feat/stitch-alignment` | `bd15867` → `5c727a2` | 局部噪声下 408/412/420 px 均被接受为 360 px |
| `feat/autofocus-scoring` | `f4ec9a5` → `37b45ce` | 双峰可选 370 µm 副峰，删目标字段再换号仍可保存 |
| `feat/xy-auto-calibration` | `aec12cf` → `6f62ae0` | 指定标准例达标。超出搜索范围的周期纹理可给出反向候选 |
| `integration/kiosk-six-step` | `b748f3d` → `bf03149`（六步封版） | 代码 `e8dd9c5`，仅供复审。[一键复验](../acceptance/verification-e8dd9c5.md)七个离线阶段通过 |

四支各自保留 974 个基线主测试身份。集成代码 Python 1159+412、HTTP 4+7、Web 49/49。Mock 已走完扫描、标点、对焦、微调、模拟复检、保存报告与账本。[17 张截图](../acceptance/six-step/README.md)覆盖写盘失败重开、低置信提前保存、强制继续后恢复及维护标定。原测试通过不能消除盲审反例。

## 下一步与待裁决

- [交接资料](../handoff/mcv-readme.md)基于 [bf03149](https://github.com/fangfangzhouhang/3d/tree/bf0314997fce91aa4f3be7c62d55d0f1b697d31d)。发布版本以 `git rev-parse HEAD` 与 GitHub 集成分支核对为准。待验收方在 `handoff/` 运行 `sha256sum -c mcv-downloads.sha256` 并核对包内清单。仅将 `blind/mcv-blind-input.zip` 交给新盲审窗口。六步原清单见封版提交，当前 `acceptance/six-step.sha256` 只同步本页摘要，算法验收仍暂缓。
- Muse 拉回集成分支亲验反例、测试身份和逐页截图。负责人侧第二份报告待收到，须与[盲审原件](../acceptance/blind-audit/INDEPENDENT_AUDIT.md)按[用例清单](../acceptance/report-comparison.md)逐项对照。分歧、处理范围及合并由 ark 裁决。交付约定见 [HANDOFF](HANDOFF.md)。
- 对照 GOAL，六步离线流程和留痕已推进。距实物显影闭环还缺反例处置和独立验收，以及获授权后的实机标定、定位、真实材料和结构保护验证。
- 顾老师待确认未固化定义、合格与过显判据、金标准件、实际树脂及 PGMEA 参数、乙醇与 PGMEA 工艺链冲突。
- ARM 上电感知接线原 12 月 12 日安排已取消，待 ark 状态稳定后重约。测微尺先按已有设备试，采购待定，供后续独立复核。
- B2 入库流水线由 ark 自行负责，施工单已交付，未开工。真实采集组仍为零，识别模型仅有接口桩。游戏本不可达，开机后补放施工单桌面副本。

## 设备边界与高频约束

- 仅合成、Mock 和协议替身。未经授权不连接硬件、不扫描串口。G0 物理急停未验收，[G1 重连 BOOT 身份风险](../audit-report.md)只读上报。不改 motion_gate、急停、ARM 语义或固件。
- 光学尺度 0.2854 µm/像素，XY 名义 320 步/mm 待实标，Z 1000 脉冲/mm 已定版，软限位 0–20000 脉冲。标定候选不自动生效，对齐图仅复查，补喷只建议。
- COM23 对应 F407，COM21 对应灯板。固件 v3.3.3，USART3 PC10/PC11，TF 卡槽须空。微型电脑重启默认 Mock，real 独立会话，开机默认 real 待真链稳定后再议。
- 桥端口 8765，健康检查 `GET /api/health`。部署保留 `kiosk.local.json` 与 `data/`。游戏本本地 main 被有未提交固件改动的旧工作树 `D:/mcv-z-build` 占用，建分支以 `origin/main` 为准。
- 按授权完成[临时数据清理](../acceptance/six-step/cleanup-complete.md)，验收证据随仓。仅处理本任务自建且已核实归属的对象，先逐项核对完整路径和分支名，禁止模式删除。四支及集成工作树保留至验收并正式合并后。

## 历史

旧检查点见 `git show 49f690f:context/STATUS.md`。本地 `backup/20261212-*` 保留开工基线。排除目标重启修复 `1f7b715`、坐标契约 `f1430f9`、四次合入 `6511d43`、`2999339`、`a382d6b`、`49b0d86` 的回归与冲突记录见 [DELIVERY](../DELIVERY.md)。
