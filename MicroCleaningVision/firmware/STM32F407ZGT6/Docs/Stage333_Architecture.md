# 固件架构、Safety 与一次性 ARM

串口物理链路在本页保留 RC1 的背景。RC2 的连接和资源以 [隔离 UART 接口](Stage333A_Isolated_UART_Interface.md) 为准。授权和 Boot ID 逻辑沿用本页。

```mermaid
flowchart LR
  H[上位机] <-->|USART1 DMA| U[RX/TX 及故障计数]
  U --> A[App 主循环]
  R[硬件 RNG] --> A
  A --> P[协议解析与分发]
  P --> S[Safety 与一次性授权]
  P --> M[Motion]
  P --> F[FluidController]
  S --> M
  S --> D[Devices AllSafe]
  D --> F
  F --> G[独立 PB0 泵和 PB6 阀]
  M --> T[TIM3 X、TIM4 Y、TIM5 Z]
  L[PB11 上限、PB10 下限未装] --> T
```

## 启动与隔离

早期调用 CubeMX GPIO 初始化，在配置主 PLL 前先将 PB0/PB6 锁存为低、运动输出保持开漏释放。生成的外设初始化段会再次写同样的 GPIO 默认值。启动阶段未开启运动定时器。随后检查生成的时钟、USART/DMA、定时器初始化，再依次初始化 Motion、Safety、UART 与 Devices。初始化错误禁止 ARM。UART RX 启动错误会锁存通信故障，自动收包重试仅恢复通信，后续动作仍须 CLEAR 与 ARM。压力传感器未安装。生产泵阀仍为 NOT_ENABLED。

Flash、备份寄存器与保留 RAM 中没有授权、动作或位置续跑记录。接触器重新吸合前后的电气要求由独立回路与板级验收决定。软限位保护路径保持原始输入检查。停止清除计时器使能、更新标志及挂起 IRQ，已开始的限位脉冲按原设计收尾。正常 STOP 可能截短当前脉冲，计数不等同实物位移。

TIM3/4/5 同为抢占优先级 1，USART1 和 RX DMA 为 2，TX DMA 为 3，SysTick 为 15。DMA IRQ 仅转发事件，解析和联动在主循环。运动组互斥，正常最多同时两轴。沿用每轴最高 20 kHz 脉冲和双相位中断，两轴上限约 80,000 次更新事件/秒。这是配置推导，真实 ISR 占用、脉宽和抖动仍待台架测量。

## Safety 与 ARM 生命周期

```mermaid
stateDiagram-v2
  [*] --> UNINITIALIZED
  UNINITIALIZED --> DISARMED: 启动检查通过
  UNINITIALIZED --> FAULT_LATCHED: 关键初始化错误
  DISARMED --> AUTHORIZED: 显式 ARM 且启动身份就绪
  AUTHORIZED --> DISARMED: 30 s 超时、STOP 或 DISARM
  AUTHORIZED --> EXECUTING: 启动通过校验，在临界区消费一次许可
  EXECUTING --> DISARMED: 最后一个参与轴完成、STOP 或 DISARM
  DISARMED --> FAULT_LATCHED: 新软件故障
  AUTHORIZED --> FAULT_LATCHED: 新软件故障
  EXECUTING --> FAULT_LATCHED: 新软件故障
  FAULT_LATCHED --> DISARMED: 原因解除且完成确认与 CLEAR
```

`SAFETY_ARM_TIMEOUT_MS` 默认 30,000。超时针对尚未消费的许可，执行中的正常事务按脉冲目标结束。非法参数和忙碌拒绝不消耗许可。双零 XY 兼容空动作仍要求授权，但不启动或消耗。重复 ARM 返回拒绝，不能刷新现有许可。故障状态优先于开始新动作。STOP、DISARM 不必等待普通应答队列。PC3、PB12 和 LA38 均不参与软件 ARM。软件 CLEAR 和 ARM 不影响硬件急停。

## Boot ID

App 按启动取四个 STM32F407 RNG 32 位样本，在启动后的主循环非阻塞读取，使用既有 48 MHz PLLQ 时钟。每次服务最多读一个字，完成即关闭 RNG。RNG 时钟或种子异常、20 ms 无法完成等情况返回 `UNAVAILABLE` 并拒绝串口 ARM。取样期间为 `PENDING`。使用 128 位随机标识区分会话，未使用 UID、固定值、持久计数或时钟降级代替。随机标识的极低概率碰撞仍存在，USB 重连时主机应无条件丢弃旧授权和待发动作。真机 RNG、冷启动分布和主机接管待实物验收。[ST STM32 F4 RNG 应用说明](https://www.st.com/content/st_com/en/technical-documents/an4230-introduction-to-random-number-generation-validation-using-the-nist-statistical-test-suite-for-stm32-mcus-and-mpus-stmicroelectronics.html) · [上位机接口约定](../../protocol/F407/Host_Integration_Contract_v1.0.0-rc2.md)
