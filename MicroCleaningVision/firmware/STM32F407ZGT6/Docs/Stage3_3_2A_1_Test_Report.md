# Stage 3.3.2A.1 · 离线测试报告

2026-11-28 · `feat/f407-fluid-control` · 在原 Stage 3.3.2A 工程内增量修改。

| 范围 | 结果 |
|---|---|
| PB0 与 PB6 启动 | 主机直接编译 CubeMX 生成的 `gpio.c`。将两个输入态引脚的模拟 ODR 预置为高，验证各自在启用推挽前均已清零。同时校验 PB7、PA1、PB1、PA4、PB12 模拟高阻 |
| 独立开关 | 在主机高有效夹具中，`Pump_Start/Stop` 只写 PB0，`Valve_Open/Close` 只写 PB6。验证另一输出为高时仍不受影响及重复开关的行为 |
| 启动保护 | 未初始化启动或开阀被拒绝且无写入。GPIO 模式不匹配拒绝启动，保持已预置低电平和原 GPIO 模式。模拟关断写入丢失时报告初始化故障且禁止启动，另一输出仍独立初始化 |
| Safety 与联动 | 故障请求先写 PB0 低、后写 PB6 低。覆盖停泵失败保留阀命令、关阀失败记录故障，以及 CLEAR 和再次 ARM 均无自动动作。保留普通 STOP 和异步协议回执测试 |
| 生产配置 | 生成 GPIO 后两路保持低。泵阀禁用，合法命令仍返回 `NOT_ENABLED`，无开关写入或成功回执 |
| 回归统计 | 协议与泵阀 28 组、运动与 Safety 29 项、UART 27 项全部通过。F103 对照 52 步逐字节一致，7 项既有差异符合预期 |
| CubeMX 和 Keil | CubeMX 6.3.0 原位重新生成成功，`.ioc` 功能差异限定在 PB0/PB6。再次生成后，`.ioc`、`Core`、`USER` 与 `Tests` 共 79 个文件逐字节一致。Keil ARMCC 5.06u7 完整重编译 **0 Error / 0 Warning** |

模拟启用使用 D4184 双高有效配置，准备和残压等待测试值为 10 ms 与 15 ms。主机测试能验证寄存器、调用顺序和协议行为。真实电平、启动毛刺、模块隔离、温升、液路残压及防再启动均待实物验收。本轮未烧录、未接泵阀、未操作接触器或打开真实串口。[硬件预验收清单](Stage3_3_2A_1_Hardware_Precheck.md)

## 文件清单

- `MicroCleaningVision_F407_Stage332A.ioc`、生成的 `Core/Src/gpio.c`、`Core/Inc/main.h`、`MDK-ARM/MicroCleaningVision_F407_Stage332A.uvprojx`。更新 GPIO 并复核 Keil 文件引用与 HSE 定义。
- `USER/bsp/board_pins.h`、`board_config.h`，`USER/devices/switched_output.c/.h`、`devices.c`、`pump/pump_config.h`、`valve/valve_config.h`。统一板级有效电平，保留独立驱动及生产禁用。
- `Tests/motion/mock/stm32f4xx_hal.h`、`Tests/motion/test_motion.c`、`Tests/protocol/test_protocol.c`、`run-host-tests.ps1`。用生成代码做启动顺序测试，保留既有回归。
- 根目录和设备模块的 `README.md`、`Docs/Stage3_Pin_Mapping.md`、`Docs/Stage3_3_2A_Hardware.md`、`Docs/Stage3_3_2A_Fluid.md`、本报告与当前硬件决策记录。

## 日志

- [CubeMX 生成](logs/Stage3_3_2A_1_CubeMX.log)
- [Keil 完整编译](logs/Keil_Stage3_3_2A_1.log)
- [协议与泵阀回归](logs/Stage3_3_2A_1_Protocol_Fluid.log)
- [F103 回包对照](logs/Stage3_3_2A_1_F103_Compare.log)
- [运动与 Safety 回归](logs/Stage3_3_2A_1_Motion.log)
- [UART 回归](logs/Stage3_3_2A_1_UART.log)
