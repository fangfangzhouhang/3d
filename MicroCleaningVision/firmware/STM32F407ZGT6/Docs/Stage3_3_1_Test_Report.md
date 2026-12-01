# Stage 3.3.1 协议离线验收

2026-11-28 · `feat/f407-stage3-motion`

| 验收 | 结果 |
|---|---|
| 正式协议 | 12 组通过。覆盖必需 STEP 和 MCV1 命令、ARM/CLEAR、非法参数、超长行、多行批处理、故障停止和重新授权、泵禁用及 TX 背压 |
| F103 字节对照 | 构建原 F103 协议对端。53 个同序步骤逐字节一致，其中 3 个是无回包的模拟时钟步进。另核对 4 项有意不同的回包 |
| 原安全与运动 | 29 项通过。无效轴、方向和范围返回普通错误，真实方向限位和初始化失败仍锁存 |
| 原 UART | 27 项通过。验证 CR/LF/CRLF、分段、连续输入、DMA 回绕、IDLE、溢出、故障恢复和优先回复 |
| Keil | ARMCC 5.06u7 全量重编译 0 错误、0 警告。15 个用户 C 文件纳入目标 |

主机协议测试运行正式 App、Motion 和 Safety，用模拟行回调和模拟 TX 核对动作与回复。UART 原回归独立运行 DMA 和行整理替身，硬件时序和真实串口尚待验。F103 对端用原分发器、协议核心和寄存器替身，未连接旧板。

## 复现

在 F407 工程根目录执行：

```powershell
.\Tests\protocol\run-host-tests.ps1
.\Tests\protocol\run-f103-comparison.ps1 -F103Firmware <F103 的 firmware 目录>
.\Tests\motion\run-host-tests.ps1
.\Tests\uart\run-host-tests.ps1
```

默认需要 GCC 和 Python。F103 对照脚本只读取原源码，并在临时构建目录生成测试对端。

- [协议回归](logs/Stage3_3_1_Protocol_Host.log)
- [F103 逐字回复对照](logs/Stage3_3_1_F103_Compare.log)
- [运动与安全回归](logs/Stage3_3_1_Motion_Host.log)
- [UART 回归](logs/Stage3_3_1_UART_Host.log)
- [Keil 完整编译](logs/Keil_Stage3_3_1.log)

## 待完成

- 旧上位机须识别 `ESTOP=UNKNOWN` 和软件状态字段。目前未改上位机代码。
- 安全继电器的独立辅助反馈型号、隔离和专用 GPIO 均待确认。PB12 保持模拟高阻。
- 真实 UART、波形和最高速并发仍需后续许可与实测。泵和其余 MOS 输出保持禁用。

本阶段未烧录、未连接执行器，也未操作硬件急停。Stage 2、F103、原 UART 源码及运动脉冲核心保持不变。未提交、推送或合并。**硬件急停独立于 MCU，尚未完成整机硬件安全验收。**
