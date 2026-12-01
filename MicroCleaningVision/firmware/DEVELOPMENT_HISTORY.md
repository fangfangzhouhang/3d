# MicroCleaningVision 固件发展历史

F103 目录包含原平台、兼容工程和历史编译日志。F407 目录包含 RC2 树及之前阶段的交付报告。下面的日期取自相关报告和提交，证据按软件、构建和实物分别记录。

| 平台 / 阶段 | 目标与所作决定 | 软件、构建与实物证据 |
|---|---|---|
| F103 · Stage 1 | 固定喷头泵定时、按钮联锁、MCV1；保留旧板级入口与兼容测试 | [Stage 1 兼容工程](STM32F103C8T6/common/compat/stage1/README.md) 与 [Keil 工程](STM32F103C8T6/common/keil/f103-stage1.uvprojx)。该历史接线按旧工程核对 |
| F103 · Stage 2 联合工程 | 将 H1 泵、H2 双轴运动、已有安全和 MCV1 合编。沿用 USART2、STEP 和旧泵命令，补联合 STOP、故障和主机对照 | [2026-10-05 结构验收](../说明文档/硬件组/结构整理与验收记录_2026-10-05.md) 报告离线与两套 Keil 构建；阶段验收与现场测量分开 |
| F103 · Z 轴与主机联动 | 增加 Z 配置、READZ/PULSEZ，现行源保留 PB12 急停约定。Web kiosk 仍用 F103 平台 | [PR #39](https://github.com/fangfangzhouhang/3d/pull/39) · [现场记录](commissioning/Gate0-8_实物联调进度记录.md) · [现行项目记忆](../说明文档/项目记忆/PROJECT.md)。场地接线与实机证据以原记录为准 |
| F407 · 迁移准备与 Stage 3.1 | 建立 M144Z-M4 的 CubeMX / Keil 工程，延续 Stage 2 非阻塞 UART，接入 BSP、XYZ 和 TIM3/4/5，冻结引脚、开漏脉冲与方向 | [2026-11-27 离线报告](STM32F407ZGT6/Docs/Stage3_Offline_Test_Report.md)。轴时序及负载运行仍待实物验证 |
| F407 · Stage 3.2 | 软件故障锁存、独立硬件急停边界、PB12 预留，Z 上限位快速停轴及缺失下限位保护 | [2026-11-28 Safety 验收](STM32F407ZGT6/Docs/Stage3_2_Safety_Test_Report.md)。主机验证和编译记录齐全，无整机硬件安全验收 |
| F407 · Stage 3.3.1 / 3.3.1.1 | STEP / MCV1 分发接入 Motion/Safety；集中组互锁。空闲/未启用状态如实报告，STOP 优先，普通动作受 TX 背压 | [协议和动作报告](STM32F407ZGT6/Docs/Stage3_3_1_Test_Report.md) · [互锁与背压报告](STM32F407ZGT6/Docs/Stage3_3_1_1_Test_Report.md)，均为 2026-11-28 离线记录 |
| F407 · Stage 3.3.2A | 独立 PB0/PB6、Pump/Valve 与 FluidController。KLP01-E-KB1 仅 ON/OFF，按开阀、开泵、关泵、延时关阀顺序组织。压力仅预留 | [2026-11-28 泵阀离线报告](STM32F407ZGT6/Docs/Stage3_3_2A_Test_Report.md)。关断失败路径模拟通过，生产仍禁用 |
| F407 · Stage 3.3.2A.1 | D4184 高有效配置、初始低电平推挽、共用输出校验、故障关断逐项报告 | [2026-11-28 预验收](STM32F407ZGT6/Docs/Stage3_3_2A_1_Test_Report.md) · [2026-11-30 最终离线报告](STM32F407ZGT6/Docs/Stage3_3_2A_1_Final_Test_Report.md)。MOS 端子、掉电偏置、热和液路保持待验 |
| F407 · Stage 3.3.3 / RC1 | RNG Boot ID，一次性 ARM、DISARM、通信故障撤权，保留 STEP 回包；审计板载 CH340 回灌与接触器电源边界 | [2026-11-30 RC1 报告](STM32F407ZGT6/Docs/Stage333_Release_Report.md)。主机回归与 ARMCC 构建通过；未做接触器掉电测试 |
| F407 · Stage 3.3.3A / RC2 | 将运行通信迁到 USART3 PC10/PC11，隔离 USB-TTL、受控 24 V→5 V 供电方案和双下载接口，沿用 RC1 状态机与协议 | [2026-12-01 RC2 报告](STM32F407ZGT6/Docs/Stage333A_Release_Report.md) · [RC2 上位机契约](protocol/F407/Host_Integration_Contract_v1.0.0-rc2.md)。主机测试和 Keil 构建通过；物料、回灌、双下载、真实负载及主机联合验收待完成，尚未完成 Stage 3.4 |

本次目录重组的 [复测与迁移记录](STM32F407ZGT6/Docs/Repository_Reorganization_Report.md) 单独列出新目录下的验证结果。F407 的发布是源码候选交付。
