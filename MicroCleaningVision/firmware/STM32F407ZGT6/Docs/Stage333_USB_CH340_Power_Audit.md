# USB 与 CH340C 供电审计

审计依据为工作区板厂图纸 `ATK-DNM144Z-M4_STM32F407.pdf`，ALIENTEK M144Z-M4 V1.0，2024-05-15。第 3 页为 DEVICE，第 4 页为 PCB 丝印图。图纸 SHA-256 为 `35c070c0c6f94132bb3e2e94f478d8a4a1ec5c5a6d39426224427b75aa4cd945`。实板版本、PCB 铜箔、外部 DC/DC 接线及供电切换波形待核。下列网络来自图纸。

| 核对项 | 图纸结论或待验条件 |
|---|---|
| VBUS | USB_UART 的 USB1 和 USB_OTG 的 USB2 的 VBUS 都汇到 `USB_5V`。两口均可经 F1（1 A）到 `VCC5`，再经 V1（CJ A1117B-3V3）到 `VCC3.3`。图示链路没有方向隔离 |
| CH340C 电源 | U5 的 VCC（16）接 `VCC5`，pin 1 接板地。V3（4）经 C40 去耦到地。C37、C38 为 VCC5 去耦 |
| VBUS 检测 | U5 无独立的 VBUS 检测引脚，板图无独立检测支路。当前为随共享轨供电的接法。独立供电的连接、枚举和 USB 主机缺席时 D+ 行为需要实板验证 |
| USB 数据与上拉 | USB1 的 D+/D− 连 U5 的 UD+/UD−，USB2 是 MCU 的 PA12/PA11 另一数据口。WCH 资料描述集成 USB 上拉。图上没有由 VBUS 单独供电的外置上拉。CH340C 收发和总线上拉依赖芯片自身供电，不能推定断电时有反向隔离 |
| 外部 5 V 端口 | JP2-1、JP3-8/10 是 VCC5，JP5-6 也是该网。此时接外部 5 V 与 USB 同时供电会把电源通过 F1 耦合，有反灌小电脑或 DC/DC 的风险 |
| 数据侧反向供电 | 即使已隔离 VBUS，仍需核对 D 线保护及 U5 的 TXD/RXD（JP3 1↔2、3↔4）、DTR/RTS 至 Q1/Q2、RESET、BOOT0。若 CH340C 有余电，串口和自动下载网络可能向掉电 MCU 注入电流。反向情况同样需要测量 |
| GND | USB1、USB2 的 GND 和屏蔽脚在图上接板 GND。保留数据链路必要参考地，按实物接地和支路设计审核 |

依据 [WCH CH340 数据表](https://datasheet.lcsc.com/datasheet/pdf/e2f14e51aaa60c793f1f0cbc8a5d5faa.pdf?productCode=C84681)。

目标方案将 CH340C 与 MCU 一起接到接触器下游的受控 DC/DC。两只 USB 口的 VBUS 都需防止向 VCC5 供电，保留 USB1 数据和适当的信号参考地。自供电枚举若需要感知主机 VBUS，应采用经审查且不会给目标电源轨供电的检测或总线接口方案。在实板版本和网络得到验证前，保留现有电路，勿剪线或并联 5 V。CubeMX 无法实现此隔离。

## 只有硬件台架才能验收

先在断电状态核对 USB1/USB2 VBUS、F1 两端、JP2-1、JP3-8/10、U5 VCC、V1 输入/输出之间的网络。经批准后，以不接执行负载的台架分别记录仅 DC/DC、仅 USB1、仅 USB2、USB1 与改版受控供电组合的电压与电流。接触器断开时测 USB_5V、VCC5、VCC3.3、U5 VCC/V3、PA9/PA10 和 NRST，确认目标供电确已消失、USB 设备脱离枚举。重新合闸时记录电源上升、枚举、串口打开时的 DTR/RTS 和 Boot ID。串口无响应或设备从列表消失仅可作为佐证。本轮未实施隔离或台架测量。
