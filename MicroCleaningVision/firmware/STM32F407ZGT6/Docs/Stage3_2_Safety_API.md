# Stage 3.2 最终修正 · 安全架构与状态机

本页的硬件继电器标注是历史假设。当前硬件为独立急停和直流接触器，见 [Stage 3.3.2A 硬件说明](Stage3_3_2A_Hardware.md)。

本页记录 Stage 3.2 的软件接口基线。最新串口 ARM、CLEAR 和 STOP 的分发见 [Stage 3.3.1 正式协议](Stage3_3_1_Protocol.md)。

**硬件急停独立于 MCU，尚未完成整机硬件安全验收。**

## 安全架构图

```mermaid
flowchart TD
  subgraph Hardware["独立硬件急停"]
    E["物理双 NC 自锁急停按钮"] --> R["安全继电器"]
    R --> O["独立安全输出回路"]
    O --> H["危险执行能源切断"]
  end
  subgraph Firmware["STM32 软件动作保护"]
    Z["Z 原始限位与软件模块故障"] --> S["软件故障锁存"]
    S --> M["禁止新的运动"]
    S --> T["停止活动运动"]
    S --> D["Devices_AllSafe"]
    PB["PB12 · GPIO_RESERVED"]
  end
```

PB12 保持模拟高阻预留。安全继电器复位由独立硬件处理，人工复位按钮尚未安装。若未来读取辅助反馈，使用独立辅助触点、隔离和电平适配，并重新分配专用 GPIO。反馈只可用于显示、附加许可和诊断。

## 软件状态机

```mermaid
stateDiagram-v2
    state "未初始化" as Boot
    state "未授权" as Disarmed
    state "运动已授权" as Authorized
    state "故障锁存" as Fault
    [*] --> Boot
    Boot --> Disarmed: 初始化通过
    Boot --> Fault: 初始化失败或已有软件故障
    Disarmed --> Authorized: 显式软件 ARM
    Disarmed --> Fault: 报告软件故障
    Authorized --> Fault: 报告软件故障
    Fault --> Fault: 原因解除或确认
    Fault --> Disarmed: 原因解除并确认后执行软件 CLEAR
```

固件上电默认未授权。锁存后，各轴定时器在原有回调门控处停止，各轴尚未生成的新脉冲保持禁止。主循环停全部轴并调用 `Devices_AllSafe()`。CLEAR 仅修改 MCU 的软件锁存和状态，随后必须显式 ARM，再提交新动作。旧目标、计数和设备动作不会由 CLEAR 或 ARM 恢复。

| C 接口 | 行为 |
|---|---|
| `Safety_Init(motion_ready)` | 检查 Z 输入和运动初始化。启动配置错误需要修正并重启 |
| `Safety_ReportFault(bits)` | 报告运行时故障并撤销许可。前台及运动定时器可调用。更高优先级的故障来源应转发给前台 |
| `Safety_ResolveFault(bits)` | 已验证异常解除的模块标记持续性故障结束。保留锁存，限位按原始输入判断 |
| `Safety_GetStatus()` | 查询状态、锁存位、仍活跃故障、确认和待停机状态 |
| `Safety_ConfirmFaults()` | 原因解除、全部轴的软件状态为空闲且安全动作完成后确认当前故障。新的报告使确认失效 |
| `Safety_CheckClear()` / `Safety_ClearFaults()` | 查询阻止原因或执行软件清除。成功后进入 `SAFETY_DISARMED` |
| `Safety_AuthorizeMotion()` | 从未授权态显式授权。未绑定 PC3 或 UART |
| `Devices_AllSafe()` | 软件关断接口。当前无设备驱动，预留设备输出保持模拟高阻 |

已接入的故障来源包括对应方向的 Z 限位、非法轴运动请求、输入配置与运动初始化失败。驱动器、运动模块、传感器和通信故障位及报告/恢复接口已实现，后续由各模块提供故障事件和恢复证据。本轮未新增报警 GPIO、通信超时策略或协议命令。

PB11 上限位已安装，PB10 下限位未安装。Z 启动和逐脉冲检查走原始输入。限位在低相位触发时，原脉冲按已有逻辑完成，随后停轴并锁存对应方向故障。方向限位仍有效时，不能清除该故障。下限位未安装时拒绝 Z 下行。20 ms 去抖只用于诊断。
