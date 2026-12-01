# MicroCleaningVision 技术入口

[项目首页](../README.md) · [固件索引](firmware/README.md) · [项目长期记忆](说明文档/项目记忆/PROJECT.md)

项目面向微纳 3D 打印后的聚焦显影。系统以图像、感兴趣区域（ROI）和显影目标为输入，规划受限动作，记录处理前后图像并产出复检证据。合格结构的尺寸、通畅和损伤判据仍待工艺确认。代码中的旧命名和代理试片结果按原实验解释。

## 模块与开发入口

| 模块 | 入口 | 当前职责 |
| --- | --- | --- |
| 图像与数据 | [data_learning](microcleaning/data_learning/) | 采集、图像质量检查、数据清单、标注与实验归档 |
| 显微视觉 | [vision](microcleaning/vision/) | 区域分割、目标定位、前后图像配对与局部复检 |
| 规划与控制 | [control_system](microcleaning/control_system/) · [共享数据契约](microcleaning/contracts.py) | 路径与覆盖模拟、动作请求、安全判断、执行回执和证据。几何覆盖率只表示模拟覆盖范围 |
| Web UI | [webui](webui/) · [应用入口](webui/app.js) | 本机浏览器界面，发送人工操作意图，显示状态、审核、点动与报告 |
| Python 上位机 | [Web Bridge](demo/web_bridge.py) · [串口实现](microcleaning/control_system/serial/) | 本机 HTTP、事件推送、动作校验与串口适配。Mock 使用替身串口，主分支的 Real 点动仍是旧实现 |
| 无头闭环 | [closed_loop_station](demo/closed_loop_station.py) | 用 Mock 复现抓图、审核、受限动作与复检，保存结构化记录 |
| 固件 | [F407 RC2](firmware/STM32F407ZGT6/) · [F103 历史工程](firmware/STM32F103C8T6/) | F407 是当前唯一上位机开发目标。F103 工程、兼容代码与测试供历史复现 |

主分支的 Web 页面通过 `/api/intents` 等本机接口提交意图。Bridge 管理会话与确认，再交给控制层；页面只消费接收的状态和结果。覆盖规划与显微复检可离线开发，真实执行需逐项经过设备授权及验收。

## F407 接入与验收

- **设备接口**。RC2 使用 USART3 PC10/PC11、115200 8N1 和 DMA。接入以 [F407 RC2 契约](firmware/protocol/F407/Host_Integration_Contract_v1.0.0-rc2.md) 为准，包含身份、重连、Boot ID、ARM/DISARM、XYZ、STOP、状态与诊断。主机须丢弃旧动作与授权，重新核对未知位置。F407 Adapter 尚未合入，F103 串口代码留作历史复现，后续不新增 F103 Adapter 或维护其上位机功能。
- **设备端**。固件实现独立 XYZ、XY 同启、组间互锁和故障锁存。Z 仅安装上限位，RC2 阻止无下限位保护的下行。X/Y 软件账本记录已发送脉冲。KLP01-E-KB1 泵及常闭阀的控制逻辑已离线测试，交付配置 `MCV_FLUID_COMMISSIONED=0`。
- **验收边界**。RC2 完成离线测试与 Keil 重编译。隔离 USB-TTL、受控 5 V 供电、接触器断电与防反灌、实板 UART、双下载、真实 XYZ 和流体输出仍待 Stage 3.4 实物验证。独立物理急停不经 MCU。F407 串口状态的 `ESTOP=UNKNOWN` 表示未接辅助反馈。[RC2 报告及硬件待验清单](firmware/STM32F407ZGT6/Docs/Stage333A_Release_Report.md) · [实物联调记录](firmware/commissioning/Gate0-8_实物联调进度记录.md)
- **工艺与视觉**。显微相机有效真机出图和实物显影闭环仍待验证。现有 Mock 报告使用合成场景。材料、显影液和最终工艺合格标准以指导老师确认及后续证据为准。[实验记忆](说明文档/项目记忆/EXPERIMENTS.md) · [路线图](说明文档/项目记忆/ROADMAP.md)

## 开发环境与离线验证

Windows PowerShell 从仓库根目录执行。Web 前端为浏览器原生 ES Modules 与 Custom Elements；Mock 不需要安装前端构建工具。Python 依赖按测试范围安装。

~~~powershell
cd MicroCleaningVision
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements/perception-opencv.txt
.\.venv\Scripts\python.exe -m demo.web_bridge --mock
~~~

浏览器打开 [本机工作台](http://127.0.0.1:8765/)。Mock 使用合成帧和替身串口，工作台状态与日志写入 `output/web_kiosk/`。在另一终端可运行无头模拟与专项测试：

~~~powershell
.\.venv\Scripts\python.exe -m demo.closed_loop_station --mock
.\.venv\Scripts\python.exe -m pip install -r requirements/control-serial.txt
.\.venv\Scripts\python.exe -m unittest discover -s test -p 'test_web_bridge.py' -v
.\.venv\Scripts\python.exe -m unittest discover -s test -p 'test_firmware_repository_layout.py' -v
node --test webui/qa/test-touch-knob.mjs
~~~

覆盖分析的可选绘图依赖见 [coverage-analysis.txt](requirements/coverage-analysis.txt)。更多入口见 [Python 测试](test/) 和 [Web QA](webui/qa/)。F407 使用 STM32CubeMX 6.3.0、STM32F4 HAL、Keil MDK、ARMCC 5.06u7 及裸机主循环、DMA、中断，不使用 FreeRTOS。[构建与离线回归](firmware/STM32F407ZGT6/README.md#构建和离线回归)

## 贡献与历史

从远端 `main` 开分支。视觉、数据、控制、固件与上位机分别按代码所有权协作。PR 写明接口、测试环境和实物证据等级，执行类实物验收须当次授权。[贡献规则](AGENTS.md) · [团队分工](说明文档/总流程说明/团队分工与文件所有权.md) · [状态事实来源](说明文档/进度记录/主页状态来源_2026-12-01.md)

[固件发展历史](firmware/DEVELOPMENT_HISTORY.md) · [实时进度记录](说明文档/进度记录/实时进度记录.md) · [2026-11-28 技术 README 快照及其中保留的 2026-10 历史记录](https://github.com/fangfangzhouhang/3d/blob/96a77ccea107875bc470e200a59b41fe73d55f08/MicroCleaningVision/README.md)
