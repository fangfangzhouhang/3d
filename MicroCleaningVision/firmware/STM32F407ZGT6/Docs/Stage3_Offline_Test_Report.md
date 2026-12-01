# Stage 3.1 离线验收报告

当前安全集成结果见 [Stage 3.2 离线验收](Stage3_2_Safety_Test_Report.md)。下文保留 Stage 3.1 基线验证。

2026-11-27 · M144Z-M4 · STM32F407ZGT6 · `feat/f407-stage3-motion`

| 阶段 | 文件和验证结果 |
|---|---|
| 1 · 独立工程 | 复制已验证的 `MicroCleaningVision_F407` 源工程，新增 `MicroCleaningVision_F407_Stage3`。原目录 189 个文件的 SHA-256 与复制前逐一相同，包含已存在的编译文件 |
| 2 · CubeMX | `.ioc`、`Core/`、`Drivers/` 和 `MDK-ARM/`。生成 TIM3/4/5、冻结 v2 引脚、开漏运动输出、限位/急停/ARM 输入，余下设备脚模拟高阻。USART1 与 DMA2 配置保持 Stage 2 |
| 3 · BSP | `USER/bsp` 集中电平、引脚和限位相关的 GPIO 访问。原阶段 UART 7 个文件与 Stage 3 副本逐字节相同 |
| 4 · 单轴驱动 | `USER/motion/stepper_axis.*` 提供两相脉冲、完整计数、停止和改速。通过主机寄存器替身覆盖 ARR 两端和开始、结束边界 |
| 5 · 运动层 | `USER/motion/motion.*` 管理三轴和 XY 同时启动，方向限位只约束 Z。编码器 API 处于未配置状态。`USER/app` 保留 USART1 的 HELLO 台架入口，接入 HAL 定时器回调 |
| 6 · 回归与构建 | 运动专项 20 项通过，UART 回归 27 项通过。CubeMX 重新生成保留 22 个 USER 文件、入口钩子和 Keil 引用。Keil ARMCC 5.06u7 完整重编译 0 错误、0 警告 |

## 复现

在工程根目录运行 PowerShell。主机测试依赖可执行的 GCC，在本机用 MinGW GCC 14.2.0。

```powershell
.\Tests\motion\run-host-tests.ps1 -Gcc 'C:/mingw64/bin/gcc.exe'
.\Tests\uart\run-host-tests.ps1 -Compiler 'C:/mingw64/bin/gcc.exe'
```

- [运动主机测试完整日志](logs/Stage3_1_Motion_Host.log)
- [UART 主机回归完整日志](logs/Stage3_1_UART_Host.log)
- [CubeMX 再生成日志](logs/Stage3_1_CubeMX_Regenerate.log)
- [Keil 完整编译日志](logs/Keil_Stage3_1.log)

CubeMX 6.3.0 使用 STM32CubeF4 V1.26.2。Keil 目标启用了 C99、`HSE_VALUE=8000000U`、`MCV_UART_BENCH_ENABLE=1`，关闭进入调试时自动下载。链接得到 Code 12164 B、RO 740 B、RW 92 B、ZI 12204 B。链接映射确认 HAL 的周期回调、三轴分发和单轴更新处理来自 USER 模块。Keil 编译了全部八个 USER 源文件。台架目标当前未调用的运动发令 API 由链接器裁掉，主机测试直接覆盖这些 API。

运动用例包含上电空闲、禁止覆盖、两相计数、到数停表、边界改速、XY 预检和短轴先停、STOP 清挂起、单轴零步跳过、Z 双方向限位、超限参数、20 kHz 的 25 tick 启动间隔、急停采样、编码器未配置和初始化错误。替身逐事件测试三个轴各 20000 个脉冲，无法测量实物时间、抖动或失步。

本阶段未烧录、未打开真实串口、未启动执行器。F103 与 Stage 2 工程原文件保留。本地分支未提交、未推送，也未合并 main。剩余事项见 [电气待验项](Stage3_Hardware_Pending.md) 和 [定时器分配](Stage3_Timer_Allocation.md)。
