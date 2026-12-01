# Stage 3.3.1 命令分发

本页保留 Stage 3.3.1 原架构。当前动作准入、停止优先和背压计数见 [Stage 3.3.1.1 集成说明](Stage3_3_1_1_Integration.md)。

```mermaid
flowchart LR
    U["板载 CH340 / USART1"] --> D["DMA 循环 RX / IDLE"]
    D --> R["前台整理完整行"]
    R --> P["CommandParser：命令和参数检查"]
    P --> X["CommandDispatch：软件授权、忙碌与限位"]
    X --> M["Motion / Safety / Devices 安全接口"]
    X --> W["ProtocolCompat：回复格式"]
    W --> T["DMA 非阻塞 TX 队列"]
    T --> U
```

USART1 DMA 中断仍使用旧模块，ISR 处理原有标志和位置更新。正式 Keil 目标编译 `MCV_PROTOCOL_ENABLE=1`、`MCV_UART_BENCH_ENABLE=0`。前台 App 接入 UartRx/UartTx 接口。UART 源码、CubeMX 引脚、定时器和运动脉冲核心保留。

TX 正常时按顺序入队。普通队列满时保存一个待回复，暂拒执行后续普通请求。STOP、MCV1 STOP 和超长行对应的停止操作会继续执行，必要时用原有优先队列提交回复。此时停止回复可能越过普通回复。持续过载时，未接受请求可能没有回包，不能把超时当作动作已执行。MCV1 STOP 的 ACK 和 DONE 放在同一个 DMA 帧，避免两条在队列中分离。

## 修改文件

| 路径 | 内容 |
|---|---|
| `USER/protocol/command_parser.c/.h` | 独立语法、范围和方向验证 |
| `USER/protocol/command_dispatch.c/.h` | 协议分发、动作授权、步进及设备接口 |
| `USER/protocol/protocol_compat.c/.h`、`protocol_types.h` | 类型、错误映射、CRLF 回复和新 STATUS |
| `USER/app/app.c` | 前台 DMA 运行入口、排队及 LED 心跳 |
| `USER/motion/motion.c` | 移除无效动作参数触发全局锁存 |
| `USER/safety/safety.c/.h` | 增加 STOP 撤销软件授权接口 |
| `MDK-ARM/*.uvprojx` | 协议源文件与生产宏 |
| `Tests/protocol/`、`Tests/motion/` | 正式命令回归、F103 逐字节对照和普通参数拒绝预期 |
| `Docs/Stage3_3_1_*`、`README.md` | 协议对照、分发架构、测试结果及待办 |
