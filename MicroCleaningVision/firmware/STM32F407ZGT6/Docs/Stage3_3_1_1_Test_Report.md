# Stage 3.3.1.1 · 离线测试报告

2026-11-28 · `feat/f407-stage3-motion`

| 检查 | 结果 |
|---|---|
| 运动互锁 | 覆盖 X-only、Y-only、XY、Z 的交叉启动顺序，两方向和同组忙均拒绝。旧动作和目标计数不被替换 |
| 状态与 PC3 | 真实设备模块返回未启用。PUMP OFF 无成功回执。STATUS 报告 ESTOP=UNKNOWN、PUMP=NOT_ENABLED。PC3 拉低和释放均不改变软件授权 |
| TX 压力 | 普通队列满连第一条动作也拒绝。两队列均满时，STOP 仍停轴和撤销授权。保留最早的拒绝和停止回执，验证无覆盖及各项统计值 |
| 协议测试 | 15 组通过。F103 原分发器对照 52 个步骤逐字节一致，7 类有意差异逐项核对 |
| 运动与安全 | 29 项通过 |
| UART | 27 项通过，原队列用例额外覆盖空、满、恢复及无效通道的容量查询 |
| Keil | ARMCC 5.06u7 完整重编译 0 错误、0 警告 |

- [协议与压力回归](logs/Stage3_3_1_1_Protocol_Host.log)
- [F103 字节对照](logs/Stage3_3_1_1_F103_Compare.log)
- [运动与安全回归](logs/Stage3_3_1_1_Motion_Host.log)
- [UART 回归](logs/Stage3_3_1_1_UART_Host.log)
- [Keil 完整日志](logs/Keil_Stage3_3_1_1.log)

真实 PHY、执行器电气状态和整机安全待验。本轮未烧录、未连接执行器、未操作硬件安全继电器、未推送或合并。独立硬件急停保留原接线。
