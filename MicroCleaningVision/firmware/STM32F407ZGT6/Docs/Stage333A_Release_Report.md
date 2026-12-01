# Stage 3.3.3A · MCV-F407 v1.0.0-rc2 验收报告

2026-12-01 · `feat/f407-stage3-3-3a-uart-power` · 基础提交 `ece848c11cf08a3a500d665fdd84421a1be21ef4`。与 RC1 ZIP 对照的 220 个本地工程文件逐字节一致，RC1 的 Git 差异单独归档。现有未提交内容保留。RC2 在独立目录交付，CubeMX、Keil 入口沿用已验证的工程文件名。

## 图纸与资源审计结论

PC10/PC11 可分别从 JP2-43/42 接入 USART3，两脚分别共用 TF DATA2/DATA3。PC11 同时连 JP4-12。首选方案的部署条件为 TF 卡座为空、JP4 不接共享线路外设。RC1 没有 SDIO 或 DCMI 配置，DMA1 Stream1/3 空闲。AN2606 列出 PC10/PC11 的 ROM USART3 入口，实际板卡握手和编程待验。受控 5 V 采用 JP2-1 与 JP2-2，两个板载 USB-C 不接。[引脚与 DMA 证据](Stage333A_Isolated_UART_Interface.md) · [供电架构](Stage333A_Power_Architecture.md)

## 离线结果

| 层级 | 验证结果 |
|---|---|
| 生成配置检查 | 3 项通过。PC10/PC11 AF7，USART3 115200、8N1、无流控。DMA1 Stream1/3 Channel4，RX Circular / TX Normal。中断绑定唯一，RX 错误/环位置钩子先于 HAL 清标志 |
| UART 主机模拟 | 29 项通过。新增 USART3 单句柄绑定和其他 UART 回调隔离。保留连续接收、长度边界、环覆盖、RX/TX DMA 错误、忙碌、重试和优先级测试 |
| 协议与泵阀主机模拟 | 36 组通过，覆盖 INFO、STATUS、DIAG、Boot ID、ARM/DISARM、STOP、背压与泵阀禁用。RC1 的业务协议源码逐字节一致，线上 `FW=3.3.3` 保持 |
| 运动与 Safety 主机模拟 | 29 项通过。Motion、Safety、Devices、FluidController 与 App 源码逐字节一致 |
| F103 对端 | 54 步回复逐字节一致、8 项既有差异；冷启动模型仍丢弃旧动作与授权 |
| CubeMX 与 Keil | CubeMX 6.3.0 连续两次生成，源码与 .ioc 共 70 个文件稳定，USER 保留。Keil ARMCC 5.06 update 7 build 960 全量重编译 **0 Error / 0 Warning**。UART Port C/H 及项目所有 Core/USER C/H 在工程中 |
| 实板 | 未烧录、未接真实 COM/负载。本表中的配置检查、模拟与编译结果仅是离线证据 |

改动集中在 `.ioc`、生成的 USART/DMA/IRQ 与启动调用、MDK-ARM 工程、USER/uart、UART 测试及接口与验收文档。RC1 阶段报告保留为历史。无新增 Flash 分区，泵阀仍为 `MCV_FLUID_COMMISSIONED=0`。

## 硬件验收清单

目前均为待验。前九项先在无执行负载台架进行，真实执行机构相关的断能和防再启动另行审核。

| 编号 | 记录内容 |
|---|---|
| 1 | 测 DC/DC 输入、5 V 输出、启动浪涌、稳态电流、压降和温升。按外围实际负载核算余量与支路保护 |
| 2 | 确认 JP2-1/2 的网络及极性，测 VCC5 和 VCC3.3 的稳态与上升波形 |
| 3 | PC、隔离器主机侧持续供电时，测接触器断开后 VCC5/VCC3.3 和 DC/DC 输出的衰减、残压及漏电 |
| 4 | 核对 USB-TTL 型号、隔离屏障、3.3 V VIO 方向和掉电高阻/Ioff，测目标关闭时的泄漏 |
| 5 | 在主机持续发送和串口空闲两种条件下测 PC10/PC11，确认没有 UART、VBUS、接地、SWD 或外设反向供电 |
| 6 | 目标上电后测试隔离 UART 115200 8N1、双向电平、重复收发和短时断电后的恢复 |
| 7 | 确认 TF 卡座为空且 JP4 无共享信号外设，核对 47 kΩ 上拉、波形及 ROM 握手是否受影响 |
| 8 | 按 KEY0/BOOT0 进入系统 ROM，用 USART3 8E1 见到握手，读取 ROM 版本，再写入并校验应用 Flash |
| 9 | 用目标自供电、正确 VTref 的 ST-Link 下载并校验。移除探针，验证恢复日常运行连接 |
| 10 | 接触器重新吸合后验证新 Boot ID、默认 DISARMED、无自动运动或供液，主机按会话规则清理。使用真实负载的断能及防再启动单独验收 |

[硬件供电边界](Stage333A_Power_Architecture.md) · [双下载步骤](Stage333A_Firmware_Update_Methods.md) · [RC2 上位机契约](../../protocol/F407/Host_Integration_Contract_v1.0.0-rc2.md)

## 原始日志

- [生成配置检查](logs/Stage333A_Config.log) · [CubeMX 第一次](logs/Stage333A_CubeMX_1.log) · [CubeMX 第二次](logs/Stage333A_CubeMX_2.log) · [Keil 全量编译](logs/Stage333A_Keil.log)
- [UART](logs/Stage333A_UART.log) · [协议与泵阀](logs/Stage333A_Protocol.log) · [运动与 Safety](logs/Stage333A_Motion.log) · [F103 对照](logs/Stage333A_F103.log)
