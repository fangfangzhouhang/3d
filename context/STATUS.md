# STATUS — 2026-12-14 手动控制与前置对焦

**这份记录属于手动控制子分支。只做离线验收，没有连接硬件、部署、烧录或合并 main。**

## 当前任务与来源

- [施工单](大创-施工单-手动控制改版与对焦前置-20261214.md) 与[设计原图](../acceptance/manual-focus-1214/reference.png)。基线 `f1751901c8a606ad055c72b252f159440be9a532`，分支 `integration/kiosk-six-step-manual-focus-20261214`。实际交付提交以该分支 HEAD 和 [校验清单](../acceptance/manual-focus-1214/SHA256SUMS) 为准。
- 根据 ark 12 月 14 日新单，新建六步流程先在扫描起点自动对焦，再扫描、标点、微调、模拟喷洗复检和保存报告。旧会话继续按原编号。GOAL 保持负责人原文，本分支顺序以本次明确指令为准。
- 手动控制一屏内使用三轴键。手动页、实时画面和工作台真实相机画面可双击全屏，退出不重置流程。全屏只提供亮度、拍照、退出。证据和复现命令见 [DELIVERY](../acceptance/manual-focus-1214/DELIVERY.md)。

## 交给 Muse 的边界

- 本单没有新固件。独立的 `integration/kiosk-six-step-z-soft-limit-20261214` 工作树仍有未提交的 Z 轴软件限位及 PC3 电源感知工作，详见该工作树 STATUS。不得用本单替代其固件交付，也不得使用旧 HEX。两单均改到桥及页面，集成时逐项复核，不整文件互相覆盖。
- 按施工单现场仅上限位 PB11 实测，Z 下限位和 XY 限位未装。本基线未提供有效下行放行信号，自动对焦会被拦下。可人工确认跳过，报告不写假焦点。自动复检走位仍要求下限位。现场接线、急停、焦点质量、调光、实际步数和真机闭环均未在本轮验收。
- 下一步由 Muse 独立复跑，核对另一单版本、备份和现场许可后再安排编译、烧录和部署。正式合并由 ark 裁决。四模块反例和外部归档仍未闭环。仍缺实物标定、显影质量与结构保护验证。

## 历史索引

- 触摸屏基线 `8e8cb0de`、六步会话授权 `226c9095`、全屏页 `f1751901` 已在集成分支，证据见 [授权](../acceptance/workflow-arm-final-1213/README.md) 与 [盲审](../acceptance/blind-audit/INDEPENDENT_AUDIT.md)。
- 完整旧状态用 `git show f1751901:context/STATUS.md` 回看。继续遵循 [HANDOFF](HANDOFF.md) 的恢复流程、[DECISIONS](DECISIONS.md) 中的裁决及证据保留规则。
