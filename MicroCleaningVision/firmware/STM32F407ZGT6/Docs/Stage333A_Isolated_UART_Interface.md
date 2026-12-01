# Stage 3.3.3A · 隔离 UART 接口与资源审计

## 正式运行口

使用 3.3 V TTL 隔离模块，应用配置 USART3，115200、8N1、无硬件流控。模块型号和实物测试待定。

| 寻线方向 | M144Z-M4 V1.0 |
|---|---|
| 目标侧模块 TXD → MCU RX | PC11 / USART3_RX / AF7，JP2-42 |
| 目标侧模块 RXD ← MCU TX | PC10 / USART3_TX / AF7，JP2-43 |
| 目标侧模块 GND ↔ 板 GND | JP2-2 或已确认同网的目标侧 GND |
| 目标侧模块 VIO（仅数据手册要求时） | 由目标板受控 3.3 V 提供，仅接确认的 VIO 输入。模块标为 VCC 的输出不接板电源 |

PC10 与 PC11 的判定使用引脚名和排针编号。若另一版转接板或线束丝印为 U1TX/U1RX，仍按 MCU 引脚审计，应用实例为 USART3。USB 侧 GND、VBUS 不跨到目标侧。JP3 的 PA9/PA10 和板载 CH340 路径不承担应用串口，两只板载 Type-C 均拔除。

## TF 卡及其他复用

| 资源 | 核对结果 |
|---|---|
| PC10（芯片 111） | JP2-43，TF J1-1 DATA2，R17 47 kΩ 上拉到 VCC3.3 |
| PC11（芯片 112） | JP2-42，TF J1-2 CD/DATA3，R18 47 kΩ 上拉到 VCC3.3，同时为 JP4-12 DCMI_D4 |
| RC1 路由与条件 | RC1/本版均未启用 SDIO 或 DCMI。现场 TF 卡插入情况和 JP4 外设未确认。冻结 USART3 的装配条件为 TF 卡座为空、JP4 共享支路不接相机或其他驱动。同一条件适用于 UART ROM Bootloader |
| 空卡座与上拉 | 空座时主要是电阻与走线的负载。每个 47 kΩ 上拉在拉低时约 70 µA，图纸层面未发现主动驱动冲突。插卡或外设可能争用、改变空闲电平或从另一电源反灌，需断电排除后验证 |
| 备选 | 若现场必须用 TF/相机或实测存在无法消除的争用，先停止本接线部署，再评估 USART2 PA2/PA3（JP1-8/9）做应用、USART1 PA9/PA10 或 SWD 做更新。F407 的这组 USART2 引脚不在 AN2606 ROM 支持清单中 |

板厂文件 `ATK-DNM144Z-M4_STM32F407.pdf`（V1.0 CORE_DEFG、DEVICE）和 `M144Z-M4_IO.xlsx` 的 PC10/PC11 行已交叉核对。[正点原子板卡资料](https://www.openedv.com/docs/build/html/boards/xiaoxitongban/M144Z/M144Z-M4%20STM32F407.html) · [ST AN2606](https://www.st.com/resource/en/application_note/an2606-.pdf)

## DMA 和中断

| 路径 | DMA / IRQ | 模式和优先级 |
|---|---|---|
| USART3 RX | DMA1 Stream1 Channel4，DMA1_Stream1_IRQn | Circular，外设到内存，byte，DMA High，IRQ 抢占 2 |
| USART3 TX | DMA1 Stream3 Channel4，DMA1_Stream3_IRQn | Normal，内存到外设，byte，DMA Medium，IRQ 抢占 3 |
| USART3 | USART3_IRQn | 抢占 2；RX 的原始错误采样在 HAL 处理之前 |
| TIM3/TIM4/TIM5 | 既有定时器 IRQ | 抢占 1，未分配 DMA，优先于串口；APB1 时钟保持 42 MHz，定时器为 84 MHz |

RC1 的 DMA2 Stream2/7 和 USART1 运行时中断释放。DMA1 两条 Stream 在 RC1 空闲。生成代码用 HAL 将所选 RX/TX DMA 句柄链接到 USART3。UART Port 只提供一个活动句柄，RX、TX、ErrorCallback 过滤其他句柄。保留发送队列、停止优先、进出环形接收和诊断计数。未来切换须同时调整 CubeMX 物理配置、IRQ 和 Port 绑定。[ST RM0090 DMA1 请求映射](https://www.st.com/resource/en/reference_manual/rm0090-stm32f407-advanced-armbased-32bit-mcus-stmicroelectronics.pdf)

## 模块选型和验收

- 数据手册须确认 USB 侧与 TTL 侧之间有真实电气隔离，分别标明 USB VBUS、USB GND、目标侧 GND、目标侧 VIO、任何模块供电输出和信号方向。仅使用 3.3 V TTL 逻辑，勿连接 RS-232 电平。
- 优先采用目标侧由受控 VIO 供电或由目标掉电明确关闭的器件。要求目标侧掉电时 TX 输出高阻或明确的 Ioff/partial power-down 保证，并检查 RX、控制脚和辅助供电引脚的注入路径。自带隔离电源供电的模块也需证明目标关电后其 TX 不会继续向 MCU 灌电。
- USB VBUS、USB GND 不接目标电源或目标 GND。接线后检查屏蔽、机壳接地和其他电缆没有绕过所设计的信号隔离边界。
- 实测目标掉电时 PC10/PC11、VCC3.3 和 5 V 电压及漏电。验证上电、掉电瞬间的空闲电平、USART3 通信和 ROM 握手。USB-TTL 主机侧保持 PC 供电时，COM 口可能一直存在。该行为不证明目标仍有电。
