# Stage 3.3.2A.1 · 最终离线测试报告

2026-11-30 · `feat/f407-stage3-3-2a1` · 基础提交 `ece848c11cf08a3a500d665fdd84421a1be21ef4`。工作区原有未提交修改保留。独立目录从此前 A.1 交付包建立，并相对原始 3.3.2A 归档核对。当前目录中的 11 月 28 日报告与日志是历史证据。

| 验收项 | 主机模拟结果 |
|---|---|
| PB0、PB6 初始低电平 | 直接编译 CubeMX 生成的 `gpio.c`。将两个模拟 ODR 预置为高，验证各自在推挽模式启用前已经清零。保留 PB7、PA1、PB1、PA4、PB12 模拟高阻 |
| 设备独立和重复关断 | `Pump_Start/Stop` 只访问 PB0，`Valve_Open/Close` 只访问 PB6。测试另一输出已经为高的情况。重复关断返回已关断，GPIO 无额外写入 |
| 输出驱动保护 | 未初始化和模式不匹配均拒绝写入。初始化读回失败禁止启动。权限、配置、初始化及命令与 ODR 失配可分别诊断 |
| Safety 与关断汇总 | 软件故障先请求 PB0 关断，再按模拟策略处理 PB6。停泵失败时，已关断的阀独立记录已关断。阀仍开时记录策略保持。关阀失败时分别记录泵已关断、阀输出失败。失败均无完整停机成功回执 |
| 联动时序 | 先开阀、等准备时间、再开泵。正常 STOP 与运行超时均先停泵、等残压时间、再关阀。覆盖超时计时回绕和等待期间异常，CLEAR、再次 ARM 均无自动输出 |
| 交付配置与回归 | 启动泵阀继续返回 `NOT_ENABLED`。全关断状态对泵、阀、气泵、风机和蜂鸣器逐项标记。协议及泵阀 31 组、运动与 Safety 29 项、UART 27 项全部通过。F103 对照 52 步逐字节一致，7 项既有差异符合预期 |
| 工具链 | CubeMX 6.3.0 连续两次生成，`.ioc`、`gpio.c`、`main.h` 逐字节一致。Keil ARMCC 5.06u7 全量重编译 **0 Error / 0 Warning**，HSE 定义为 8 MHz |

主机用高有效模拟夹具，10 ms 与 15 ms 仅为准备和残压的调度测试值。物理极性、毛刺、复位期间默认偏置、端子、真实负载安全关断和故障液路策略待实物验收。未烧录、未连接泵阀、未打开真实串口、未操作接触器。[硬件待验清单](Stage3_3_2A_1_Hardware_Precheck.md)

## 改动范围

- `.ioc`、生成的 `gpio.c` 与 `main.h`、Keil 工程和 `board_pins.h`、`board_config.h`。相对原始 3.3.2A，CubeMX 配置差异仅为 PB0、PB6。
- `SwitchedOutput`、Pump、Valve、Devices 与 FluidController。共用输出诊断、独立关断回执与联动顺序检查。
- 协议主机测试和硬件预验收、引脚与 API 文档。

## 本轮原始日志

- [CubeMX 第一次生成](logs/Stage3_3_2A_1_Final_CubeMX_1.log)
- [CubeMX 第二次生成](logs/Stage3_3_2A_1_Final_CubeMX_2.log)
- [Keil 完整编译](logs/Keil_Stage3_3_2A_1_Final.log)
- [协议与泵阀](logs/Stage3_3_2A_1_Final_Protocol_Fluid.log)
- [F103 字节对照](logs/Stage3_3_2A_1_Final_F103.log)
- [运动和 Safety](logs/Stage3_3_2A_1_Final_Motion.log)
- [UART](logs/Stage3_3_2A_1_Final_UART.log)
