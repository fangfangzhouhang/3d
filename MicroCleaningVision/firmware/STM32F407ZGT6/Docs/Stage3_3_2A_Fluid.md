# Stage 3.3.2A.1 · 泵阀 API、FluidController 与协议

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> PREPARE: App与驱动已初始化、Safety授权、确认停泵、开阀
    PREPARE --> RUNNING: 核对泵阀输出、等待准备时长后开泵
    PREPARE --> STOPPING: 正常停机，先确认停泵
    RUNNING --> STOPPING: 到时或正常 STOP，先关泵
    STOPPING --> IDLE: 等待标定时段、确认泵仍为关断命令、关阀
    PREPARE --> FAULT: 软件故障或输出异常，立即请求停泵
    RUNNING --> FAULT: 软件故障或输出异常，立即请求停泵
    STOPPING --> FAULT: 软件故障、泵锁存异常或关阀失败
    FAULT --> IDLE: 故障原因已排除、关断读回正常、执行 CLEAR
```

正常串口业务经 FluidController，App 完成设备初始化后才能接收启动命令。Devices 统一初始化、汇总运行与停止结果。压力模块返回 `PRESSURE_NOT_INSTALLED` 且不写压力值。

## 泵阀和开关 API

| API | 行为 |
|---|---|
| `SwitchedOutput_Init` | 验证 CubeMX 已将单个引脚配置为推挽，写入关断电平并校验 ODR（输出锁存）。返回 `OK`、`BAD_CONFIG` 或 `READBACK_ERROR` |
| `SwitchedOutput_Set` | 初始化失败或未初始化时拒绝；启用时将 Safety 许可检查和写入放在同一短临界区。已经处于目标状态时返回 `ALREADY`，不重复写入。运行时失配后禁止再次开启，关断可重试 |
| `SwitchedOutput_GetState` | 返回 `UNKNOWN`、`OFF`、`ON`、`FAULT`。推挽模式或输出锁存和软件命令不一致时报告故障 |
| `Pump_Init / Pump_Start / Pump_Stop / Pump_GetStatus` | 只访问 PB0。状态为 `PUMP_UNKNOWN/OFF/ON/FAULT`。`Pump_GetCapability` 返回 `PUMP_CAP_ON_OFF`。速度控制枚举仅预留 |
| `Valve_Init / Valve_Open / Valve_Close / Valve_GetStatus` | 只访问 PB6。状态为 `VALVE_UNKNOWN/CLOSED/OPEN/FAULT`。阀为常闭型，失电关闭是硬件行为，软件状态来自 ODR |
| `Devices_AllSafe / Devices_GetStatus` | `AllSafe` 返回汇总结果。调用后读 `shutdown.pump` 和 `shutdown.valve` 获取每路结果，可区分关断成功、已关断、错误或策略保持。气泵、风机、蜂鸣器各为 `DEVICE_FEATURE_NOT_ENABLED` |

## 关断与恢复

`MCV_FLUID_COMMISSIONED=0` 是交付配置。正常软件停机从泵关断命令读回成功时开始等待，时间到后复核泵输出仍关断，再发出关阀命令。准备、运行和关断等待期间，主循环检查相应输出锁存。等待到期不代表已测得压力归零。

主机故障模型在停泵命令读回通过后立即关阀。若停泵失败，已处于闭阀命令状态的输出仍被独立校验并记录 `VALVE_ALREADY`。阀若仍开或状态无法确认，则保持当前阀命令，返回 `VALVE_BLOCKED` 并置 `valve_held_for_pump`。任何一路失败都使汇总关断失败。故障可用 STOP 重试关断，原因解除后仍需显式 CLEAR 和 ARM。二者均不恢复旧动作。现场策略及阀位、泵惯性、压力衰减仍待审核。[液路风险与验收条件](Stage3_3_2A_1_Hardware_Precheck.md)

## 兼容性

| 请求 | 交付配置 | 已启用的主机夹具语义 |
|---|---|---|
| `PUMP ON` | `ERR: NOT_ENABLED` | 先校验 ARM，按 F103 默认 300 ms 联动，软件开泵后回复 `PUMP_ON` |
| `PUMP OFF` | `ERR: NOT_ENABLED` | 先软件关泵，经残压等待、软件关阀后回复 `PUMP_OFF` |
| MCV1 PUMP | 原 ID、100～2000 ms 校验与禁用回执 | 软件授权后进入 PREPARE 即 ACK，软件关阀完成后 DONE。已完成的最近 8 个 ID 可重放 DONE，重复活跃 ID 可重放 ACK，不延时 |
| MCV1 STOP | 原 ACK、DONE 表示软件停轴，无泵驱动 | 立即撤销授权、停轴、关泵，先 ACK，经配置等待关阀后 DONE。被取消的流水返回 STOPPED，关断失败返回 INTERNAL |
| MCV1 STATUS | `ESTOP=UNKNOWN`、`PUMP=NOT_ENABLED` | PUMP 的 OFF/ON/FAULT/UNKNOWN 仅描述软件输出及读取状态，ESTOP 仍 UNKNOWN |
| CLEAR / ARM | 原软件状态命令 | CLEAR 只解除已经排除的流体故障与软件锁存；CLEAR、ARM 均不会启动泵或阀 |
 
有意差异是活动停机允许异步回复、拒绝自动授权及任何未经输出确认的成功回执。并发的重复旧 PUMP 命令可能收到 BUSY。没有新增 FLUID START/STOP/STATUS 线路，后续可独立评审，当前仍走既有命令。沿用原 UART RX/TX DMA、TX 背压和关键回复。

## 文件清单

- `USER/devices/pump/`、`USER/devices/valve/`、`switched_output.c/.h`。独立 MOS 驱动。
- `USER/devices/fluid/`、`devices.c/.h`、`pressure/`。联动、状态汇总和压力预留。
- `USER/app/`、`USER/protocol/`、`USER/safety/`。生命周期、异步回执和联动安全停机。
- `.ioc`、生成的 GPIO、Keil 工程与 `Tests/`。配置、模拟启用与原协议回归。
