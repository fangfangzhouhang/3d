# MicroCleaningVision F407 · Stage 3.3.3A · v1.0.0-rc2

**MCV-F407 v1.0.0-rc2** 是 M144Z-M4 / STM32F407ZGT6 的软件候选版。工具链为 STM32CubeMX 6.3.0、STM32F4 HAL V1.26.2、Keil MDK 与 ARMCC 5.06u7。固件采用裸机主循环、DMA 和中断。

- CubeMX 入口为 [MicroCleaningVision_F407_Stage332A.ioc](MicroCleaningVision_F407_Stage332A.ioc)。Keil 入口为 [MicroCleaningVision_F407_Stage332A.uvprojx](MDK-ARM/MicroCleaningVision_F407_Stage332A.uvprojx)。
- USART3 115200 8N1，DMA1 Stream1/3，HSE 8 MHz、TIM3/4/5 及运动互锁沿用 RC1。板载 CH340 不参与应用会话。
- 泵只支持开关。压力传感器未安装。物理急停与 24 V DC 线圈直流接触器独立于 MCU，LA38 人工复位按钮未接入 STM32。
- Boot ID 区分会话。软件 ARM 默认 30 秒内消费一次运动，完成后撤权。生产 `MCV_FLUID_COMMISSIONED=0`，PB0 泵和 PB6 阀仅验证软件行为。
- 目标板采用接触器下游 24 V→5 V DC/DC 方案。ST-Link/SWD 与 USART3 ROM Bootloader 可供实板验收。USB-TTL 与 DC/DC 尚未采购，本版尚未烧录，完全断电、防回灌及真实负载均待验。

~~~text
STM32F407ZGT6/
├── MicroCleaningVision_F407_Stage332A.ioc
├── Core/       CubeMX 生成的初始化、时钟、DMA、中断
├── Drivers/    STM32F4 HAL、CMSIS
├── USER/       App、Motion、Safety、Pump/Valve、FluidController、协议、UART
├── MDK-ARM/    Keil 工程、启动文件和调试配置
├── Docs/       引脚、电气审核、阶段报告、文本日志
└── Tests/      可执行的配置检查和主机模拟
~~~

## 构建和离线回归

在 Keil 打开上述工程，使用 STM32F407 对应 Device Pack 和 ARMCC 5.06u7，执行 Rebuild。需重新生成时从 .ioc 使用 STM32CubeMX 6.3.0，保持 USER 区和 MDK 工程文件组。项目路径保留已验证的工程文件名。

从本目录运行，主机测试使用 GCC、PowerShell 和 Python 标准库。

~~~powershell
python Tests/uart/check-generated-config.py
& ./Tests/uart/run-host-tests.ps1
& ./Tests/motion/run-host-tests.ps1
& ./Tests/protocol/run-host-tests.ps1
& ./Tests/protocol/run-f103-comparison.ps1 -F103Firmware ../STM32F103C8T6
~~~

- [受控 24 V→5 V 供电](Docs/Stage333A_Power_Architecture.md) · [隔离 UART、引脚复用与 DMA](Docs/Stage333A_Isolated_UART_Interface.md)
- [SWD 与 UART ROM 双下载](Docs/Stage333A_Firmware_Update_Methods.md)
- [RC1 固件、Boot ID、Safety 与 ARM](Docs/Stage333_Architecture.md)
- [上位机接口约定和测试向量](../protocol/F407/Host_Integration_Contract_v1.0.0-rc2.md)
- [完整引脚表](Docs/Stage3_Pin_Mapping.md) · [泵阀 API](Docs/Stage3_3_2A_Fluid.md)
- [RC2 测试报告与硬件待验收清单](Docs/Stage333A_Release_Report.md)
- [正式入库复测、迁移和校验记录](Docs/Repository_Reorganization_Report.md)
