# Stage 3.3.3A 引脚映射

依据 M144Z-M4 原理图 `ATK-DNM144Z-M4_STM32F407.pdf` 的 CORE_ABC、CORE_DEFG 和 DEVICE 图页，对照 `M144Z-M4_IO.xlsx` 的引出信号。JP1/JP2 针号以原理图连接器绘号为准，含首行电源和地。下表采用冻结的 v2 逻辑分配。

| 用途 | MCU / 芯片脚 | 排针或板载网络 | 配置与占用 |
|---|---|---|---|
| X PUL | PA6 / 42 | JP2-33、JP4-16 | 开漏，空闲释放。共用 DCMI_PCLK |
| X DIR | PA7 / 43 | JP1-14 | 开漏，FWD 拉低、REV 释放 |
| Y PUL | PC4 / 44 | JP1-13 | 开漏，空闲释放 |
| Y DIR | PC5 / 45 | JP1-16 | 开漏，FWD 释放、REV 拉低 |
| Z PUL | PB13 / 74 | JP1-23 | 开漏，空闲释放 |
| Z DIR | PB15 / 76 | JP1-49、JP5-11 | 开漏，UP 释放、DOWN 拉低。JP5 同网 LCD_BL |
| Z 上限位 | PB11 / 70 | JP2-29 | 已安装。输入下拉，高电平触发，接线待核 |
| Z 下限位 | PB10 / 69 | JP2-28 | 未安装。输入下拉，保留高电平触发定义 |
| GPIO_RESERVED | PB12 / 73 | JP1-24 | 模拟高阻，无上下拉，预留 |
| ARM 预留 | PC3 / 29 | JP1-7 | 输入上拉，按下读低。软件授权不使用此脚 |
| 水泵 MOS | PB0 / 46 | JP1-15、JP5-1 | 推挽，初始化后低电平。JP5 同网 T_SCK |
| 电磁阀 MOS | PB6 / 136 | JP2-32、JP4-13 | 推挽，初始化后低电平。JP4 同网 DCMI_D5 |
| 气泵 | PB7 / 137 | JP2-19、JP4-3 | 模拟高阻，共用 DCMI_VSYNC |
| 风机 | PA1 / 35 | JP1-5 | 模拟高阻，编码器引脚另行规划 |
| 蜂鸣器 | PB1 / 47 | JP1-18、JP5-3 | 模拟高阻，JP5 触屏 T_PEN |
| 压力 ADC | PA4 / 40 | JP1-12、JP4-5 | 模拟高阻，共用 DCMI_HREF |
| LED0 | PF9 / 21 | 板载红色 LED0 | 低有效，保留 Stage 2 心跳 |
| USART3 TX | PC10 / 111 | JP2-43 | AF7，TF J1-1 / SDIO_D2，R17 47 kΩ 上拉 |
| USART3 RX | PC11 / 112 | JP2-42、JP4-12 | AF7，TF J1-2 / SDIO_D3，R18 47 kΩ 上拉。JP4 同网 DCMI_D4 |
| USART1 TX | PA9 / 101 | JP3-3 ↔ JP3-4 | 板载 CH340C RXD，应用不启用此 USART |
| USART1 RX | PA10 / 102 | JP3-1 ↔ JP3-2 | 板载 CH340C TXD，应用不启用此 USART |
| 受控 5 V 输入 | VCC5 | JP2-1、回流 JP2-2 | 24 V→5 V DC/DC 输出，两只板载 USB-C 拔除 |
| SWD | PA13 / 105、PA14 / 109 | JP6-2、JP6-3 | SWDIO、SWDCLK。JP6-1 直通 VCC3.3，JP6-4 为 GND |
| 独立 USB OTG | PA11 / 103、PA12 / 104 | USB2 D−/D+ | 数据与 USB1 独立，VBUS 均接 USB_5V |
| LSE | PC14 / 8、PC15 / 9 | 板载 32.768 kHz 晶振 | 保留，不用作普通 GPIO |
| HSE | PH0 / 23、PH1 / 24 | 板载 8 MHz 晶振 | 保留 Stage 2 配置 |

使用冻结的运动引脚时，JP4 摄像头和 JP5 LCD 的复用线路应保持隔离。开漏的逻辑高表示释放。现场报告 PUL+/DIR+ 接 3.3 V，电流与波形仍待量测。见 [Stage 3.2 硬件差异与待核项](Stage3_2_Safety_Hardware.md)。

泵阀模式与复用见 [泵阀硬件说明](Stage3_3_2A_1_Hardware_Precheck.md)。供电与串口边界见 [受控供电](Stage333A_Power_Architecture.md) 和 [隔离 UART](Stage333A_Isolated_UART_Interface.md)。
