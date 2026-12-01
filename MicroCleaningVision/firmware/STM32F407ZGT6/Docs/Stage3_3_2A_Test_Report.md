# Stage 3.3.2A · 离线验收

2026-11-28 · `feat/f407-fluid-control`。本轮测试没有连接泵阀、烧录、打开真实串口或操作接触器及急停。

| 验收范围 | 结果 |
|---|---|
| 交付配置 | 原协议回归 15 组通过。PUMP ON/OFF 与合法 MCV1 PUMP 返回 NOT_ENABLED，GPIO 释放态下无设备写入 |
| 模拟启用与初始化失败 | 9 组通过。覆盖未初始化拒绝、两路 GPIO 独立、低/高有效、重复请求、开阀等待、定时停泵、残压等待、正常 STOP 异步 DONE、故障、停泵/关阀失败、CLEAR/ARM 无自动启动、安全的输出模式切换 |
| 压力预留 | 无传感器返回 PRESSURE_NOT_INSTALLED，调用方的压力值保持原样 |
| F103 原分发器 | 交付配置逐字节 52 个步骤匹配，7 类已有差异继续验证 |
| 原有回归 | 运动与安全 29 项、UART 27 项通过 |
| CubeMX / Keil | 已用 CubeMX 6.3.0 原位再生成独立工程并核对用户文件及引用。ARMCC 5.06u7 完整重编译 0 错误、0 警告 |

测试配置用 10 ms 和 15 ms 模拟准备及残压，不用于实物。模拟输出校验使用 ODR，故障注入可阻断指定 GPIO 写入并检查另一输出。软件命令和回读值不代表实际灌电流、泵转动、出液、压力或阀位置。现场验收、防再启动、LA38 触点和接触器待核项见 [硬件清单](Stage3_3_2A_Hardware.md)。

- [协议与模拟泵阀完整日志](logs/Stage3_3_2A_Protocol_Fluid.log)
- [F103 回包对照](logs/Stage3_3_2A_F103_Compare.log)
- [运动与安全回归](logs/Stage3_3_2A_Motion.log)
- [UART 回归](logs/Stage3_3_2A_UART.log)
- [CubeMX 再生成日志](logs/Stage3_3_2A_CubeMX.log)
- [Keil 完整日志](logs/Keil_Stage3_3_2A.log)

独立分支下保留 Stage 2、Stage 3.3.1.1 和 F103 源文件。Stage 3.1、3.2 原交付包保留。未提交、推送或合并。
