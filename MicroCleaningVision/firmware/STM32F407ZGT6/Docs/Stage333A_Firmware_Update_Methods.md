# Stage 3.3.3A · SWD 与 UART ROM 固件更新

两种方式均使用同一 Keil 工程输出。应用 Flash 入口仍为 `0x08000000`，没有新增 Flash 偏移、分区或自制 Bootloader。以下为交付的操作说明，尚未执行实板下载。更新台架应保持执行负载断开，并先确认板卡只有一条受控 5 V 电源路径。

## A · ST-Link / SWD

1. 按实际型号确认探针的目标电压参考输入、SWDIO、SWCLK、GND 和 NRST 线。M144Z-M4 JP6-2 为 PA13 SWDIO，JP6-3 为 PA14 SWCLK，JP6-4 为 GND，JP6-1 是板卡的 VCC3.3。若需硬件复位，NRST 取 JP1-3（RESET），JP6 无独立复位脚。
2. 按探针资料把目标电压参考输入接 JP6-1。任何调试器 3.3 V 或 5 V **电源输出**均不接到板上。用板卡受控电源启动目标，保持 BOOT0 正常低电平。
3. 在 STM32CubeProgrammer 选择 ST-LINK/SWD，核对器件、目标电压和 Flash。必要时对已接 NRST 的台架选 Connect under reset。选 Keil 生成的 HEX，编程后校验；若使用 BIN，确认地址为 `0x08000000`。退出并拔掉探针，再验正常启动。
4. 日常运行不接探针。若未来必须长期接入，须另行验证断电时参考线、SWDIO/SWCLK、NRST 无反向供电。

[ST-LINK/V2 UM1075](https://www.st.com/resource/en/user_manual/dm00026748-st-link-v2-in-circuit-debugger-for-stm8-and-stm32-stmicroelectronics.pdf) · [STM32CubeProgrammer UM2237](https://www.st.com/resource/en/user_manual/dm00403500-stm32cubeprogrammer-software-description-stmicroelectronics.pdf)

## B · USART3 系统 ROM Bootloader

AN2606 的 STM32F40xxx/41xxx 章节列出 PC10 TX 和 PC11 RX，V3.x 和 V9.x 均有相应配置。实际上板的 ROM 版本与链路可用性仍需在下载工具中读取。PB10/PB11 目前是限位接口，不作为下载口。

1. 保留隔离型 USB-TTL 的目标侧 3.3 V 交叉接线。目标侧 TXD → JP2-42（PC11），目标侧 RXD ← JP2-43（PC10），目标侧 GND → 板 GND。TF 卡拔除，JP4 共享信号保持空闲，两只板载 USB-C 拔除。关闭上位机对该 COM 口的占用。
2. 系统 ROM 启动需要复位采样时 BOOT0=1、BOOT1=0。V1.0 的 KEY0 按键把 BOOT0 通过按键网络拉高，同时连 PE4；R12 与 R13 分别将 BOOT0 与 PB2/BOOT1 默认下拉。保持 KEY0 按下，按下并释放板上 RESET，再放开 KEY0。确认 PB2 没被触屏等外设拉高。板载 CH340 的自动下载线路与手动进入方式并存，实际复位电平待测。
3. STM32CubeProgrammer 选 UART 和隔离器 COM，设置 8 数据位、偶校验、1 停止位、无流控，常用初始设置 115200。隔离模块不接 DTR/RTS 到板卡。连接时工具发送 `0x7F`，ROM 自动检测波特率并在成功时回复 `0x79`。这与应用 115200 8N1 的 HELLO/MCV1 为两个独立入口。
4. 连接后核对 MCU 和 ROM 版本，选择应用 HEX，写入并校验。若使用 BIN，地址为 `0x08000000`。握手失败时先查 BOOT0/BOOT1、线序、目标供电、卡座/相机占用与隔离器 8E1 支持。
5. 下载结束后关闭工具，确保 KEY0 释放并复位回 Flash 应用。上位机改回 115200 8N1，先做 HELLO/INFO/STATUS，确认新的 Boot ID 和 DISARMED 状态。位置及待执行动作遵循会话重置规则。

[ST AN2606](https://www.st.com/resource/en/application_note/an2606-.pdf) · [ST AN3155](https://www.st.com/resource/en/application_note/an3155-usart-protocol-used-in-the-stm32-bootloader-stmicroelectronics.pdf) · [STM32CubeProgrammer UM2237](https://www.st.com/resource/en/user_manual/dm00403500-stm32cubeprogrammer-software-description-stmicroelectronics.pdf)
