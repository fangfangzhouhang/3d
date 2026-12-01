# Stage 3.1 运动 API

本页记录底层 Motion C 接口。当前串口命令行为见 [Stage 3.3.1 正式协议](Stage3_3_1_Protocol.md)。

## 调用入口

CubeMX 的 `main.c` 在 GPIO、USART1、DMA 和 TIM3/4/5 初始化后调用 `App_Init()`，在裸机循环调用 `App_Service()`。后者沿用 Stage 2 的 UART DMA 和 LED 心跳。编译目标保留 `HELLO` 台架测试入口。运动模块通过 C API 调用，当前串口应用没有连接运动指令。

| 接口 | 参数与结果 |
|---|---|
| `Motion_Init()` | 外设初始化完成后调用一次。返回 `MOTION_OK` 或 `MOTION_HARDWARE_ERROR`。重复查询返回原初始化结果 |
| `Motion_StartAxis(axis, pulses, direction)` | 单轴 1～20000 个脉冲。X/Y 只接受 FWD/REV，Z 只接受 UP/DOWN |
| `Motion_StartXY(x_pulses, x_direction, y_pulses, y_direction)` | 统一检查两个参与轴，再设置方向并连续启动两个计数器。单轴 0 跳过并保留原状态，两轴同时为 0 返回参数错误 |
| `Motion_SetSpeed(hz)` | 三轴共享 10～20000 pulses/s，默认 500。参与轴各自到达完整脉冲边界后切换 |
| `Motion_StopAxis(axis)` 和 `Motion_StopAll()` | 停表、关更新中断、清 UIF 和 NVIC 挂起，释放 PUL。已停止的轴保持最近结果 |
| `Motion_IsBusy(axis)` | 查询单轴运行状态 |
| `Motion_GetStatus(axis, &status)` | 返回一致快照，含目标数、已完成脉冲数、方向、频率设置、ARR、相位和停止原因 |
| `Motion_GetLimits()` | 安全模块初始化后独立读取两路原始限位输入。通过 `SafetyInputs_GetZLimitStatus()` 查询是否安装 |
| `BoardIO_IsArmPressed()` | 读取 PC3 原始电平。软件 ARM 通过独立 C 接口执行，当前未绑定 PC3 |
| `Encoder_GetCount(axis, &count)`、`Encoder_Reset(axis)` | 暂不可用，返回 false。读取失败时保留调用方变量 |

前台发起运动、改速、停止和查询。运动层以短临界区保护状态交接，恢复调用前的 PRIMASK。TIM3、TIM4、TIM5 的 HAL 周期回调将事件送入单轴状态机。同一轴忙时拒绝新动作。X、Y、Z 可以独立运行，XY 联动只涉及非零步数的参与轴。

启动结果含 `MOTION_OK`、`MOTION_BUSY`、`MOTION_INVALID_ARGUMENT`、`MOTION_LIMIT_TRIGGERED`、`MOTION_NOT_INITIALIZED`、`MOTION_HARDWARE_ERROR`、`MOTION_SAFETY_BLOCKED` 和 `MOTION_LIMIT_UNAVAILABLE`。运动入口受软件授权和故障锁存约束。缺少对应限位时拒绝该 Z 方向。软件保护停轴记录 `MOTION_STOP_SAFETY_FAULT`，触发限位的本轴记录 `MOTION_STOP_LIMIT`。[安全架构与状态机](Stage3_2_Safety_API.md)

## 脉冲边界

启动前设好 DIR，第一下更新才拉低 PUL。下一下更新释放 PUL 并累加完整脉冲数。Z 启动前及每次下降沿前只检查运动方向对应的限位。限位在低相位到来时，该脉冲正常结束后停止。命令 STOP 和软件故障停轴可释放尚未结束的低相位，软件不把被截短的脉冲记为完整脉冲。驱动器可能已识别该脉冲的有效边沿，需把位置按未确认处理。

改速请求在前台计算 ARR，运行中的轴在最近一个完整脉冲结束且仍需继续时重置计数和预分频相位，再按新间隔运行。连发的改速请求以最新值为准。单轴边界可能早于另外两轴。状态中的 Hz 是请求值，实际名义速率可由 ARR 换算。

Z 保留 5000 pulses/rev、5000 µm 导程、50000 µm 标称行程和 1000 pulses/mm。历史方向反转值 `SM_Z_DIR_INVERT=1` 对应 UP 时 DIR 释放，DOWN 时 DIR 拉低。限位按逻辑方向独立判断。
