# Stage 3.3.3A · 受控 24 V → 5 V 供电

依据正点原子 M144Z-M4 STM32F407 小系统板资料及 V1.0 原理图（2024-05-15）。核对了原理图第 2 页 CORE_DEFG 的 JP2 和第 3 页 DEVICE 的 LDO/USB 电源。实板丝印版本、接线与通断尚待核对。[正点原子板卡资料入口](https://www.openedv.com/docs/build/html/boards/xiaoxitongban/M144Z/M144Z-M4%20STM32F407.html)

```mermaid
flowchart LR
  A[24 V DC 动力电源] --> K[独立硬件急停控制的直流接触器]
  K --> B[受控 24 V 支路保护]
  B --> C[DC/DC IN 24 V]
  C --> D[稳压 OUT 5 V]
  D --> F[JP2-1 VCC5 与 JP2-2 GND]
  F --> G[板载 V1 生成 VCC3.3]
  K --> M[驱动器、水泵与阀动力电源]
  H[独立供电的小电脑] --> U[USB-TTL 主机侧]
  U -. 隔离数据 .-> T[USB-TTL 目标侧]
  T <-->|3.3 V UART 与目标侧地| G
```

| 节点 | 本阶段接入与待核 |
|---|---|
| 接触器和 24 V | DC/DC 的 IN+ 取接触器下游的受控 24 V，IN− 按设备的下游 24 V 回路及 DC/DC 资料接回。接触器实际型号、额定分断能力和双接触器接线仍待核 |
| 支路保护 | 在受控 24 V 控制板支路设置适合直流的过流保护，并按导线、连接器、DC/DC 最大输入电流、浪涌、最小输入电压和可用短路电流核算。F1 位于板载 USB_5V 至 VCC5 之间，经 JP2 外供时不承担 DC/DC 支路保护 |
| 5 V 接入 | DC/DC OUT+ 接 **JP2-1（VCC5）**，OUT− 接 **JP2-2（GND）**。V1 CJ A1117B-3V3 由 VCC5 产生 MCU 用 3.3 V。接线前以原理图 pin 1 定位并做断电通断核对 |
| 电流与稳压 | 汇总板载 MCU、CH340C、指示灯、存储器、由板供电的 3.3 V 外围与隔离器目标侧。测启动峰值、最差工况稳态、线缆压降和温升，再按 DC/DC 降额曲线留余量。只给板卡供电的线不得承担泵阀或驱动器动力电流 |
| 参考地 | DC/DC OUT−、JP2-2、目标侧 UART GND 为本地信号参考。输入与输出的公共或隔离结构以实际 DC/DC 为准。主机侧 USB GND 保留在隔离屏障另一侧，按整机接地方案核对外部屏蔽与接地回路 |
| USB 电源边界 | USB_UART / USB_OTG 两口的 VBUS 同接 USB_5V，并通过 F1 接 VCC5。外供阶段两个板载 USB-C 均保持拔除。USB-TTL 的 VBUS、供电输出和 24 V 均不得接板卡电源，5 V 不得接 3.3 V 轨 |

合闸后由受控 DC/DC 建立 5 V、3.3 V 和目标侧接口供电。检查板卡以应用模式冷启动，UART 通信恢复后 STATUS 为 DISARMED，操作方按 Boot ID/位置账本流程重新确认。独立急停断开时，驱动器、泵阀和 DC/DC 应一起失去受控动力。小电脑与隔离器主机侧可持续工作。实板必须用测量确认残压衰减、各反灌路径及重新上电时序，即使 USB-TTL 的 COM 口还存在。

验收时分别测量 DC/DC 输入和输出、JP2 VCC5、JP1 或 JP6 的 VCC3.3，并覆盖目标串口保持连接、外部信号持续发送、断开及重新吸合。记录波形和残余电流，确认没有 USB、ST-Link 或外围维持供电。本轮未操作电源回路。[隔离接口](Stage333A_Isolated_UART_Interface.md) · [板上原 USB 供电审计](Stage333_USB_CH340_Power_Audit.md)
