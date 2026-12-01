# 微觅智造——微纳3D打印聚焦显影技术开拓者

**MicroCleaningVision** 研究微纳 3D 打印后的聚焦显影与精密后处理。项目目标是用显微图像识别待显影区域，控制喷头与平台进行定点处理，并通过前后图像复检，让打印件按设计结构准确显现。

[技术入口](MicroCleaningVision/README.md) · [固件索引](MicroCleaningVision/firmware/README.md) · [F407 上位机接口](MicroCleaningVision/firmware/protocol/F407/Host_Integration_Contract_v1.0.0-rc2.md)

## 研究目标

显影要去除打印件自身未固化或未显影的材料，并保护已经固化的微细结构。**欠显**会留下残余材料或堵塞沟槽和通道。**过显**可能使细结构溶蚀、溶胀或变形。项目按识别、覆盖规划、受控供液、显微复检四步组织技术路线，工艺剂量需结合显影液浓度、作用时间和流量确定。

打印工艺与材料、显影液、未显影材料判定方法，以及通畅性和尺寸容差等合格标准仍待指导老师确认。旧代码里的 “清洗” 和 “污染” 沿用代理实验命名，相关结果只对应当时的试片和流程。[工艺决策与实验记录](MicroCleaningVision/说明文档/项目记忆/DECISIONS.md#d-017任务本义是显影污染清洗只是代理实验口径方向已定工艺细节待指导老师确认2026-11-07)

## 系统架构

实线表示仓库已有的主机模块或 RC2 固件内部关系。虚线表示 F407 主机接入和实际设备反馈仍待集成验证。

~~~mermaid
flowchart TB
    IMG["显微图像和标注"] --> VISION["Python 视觉：区域识别与目标定位"]
    VISION --> PLAN["覆盖规划与动作意图"]
    VISION --> REVIEW["前后图像、复检和记录"]
    UI["Web kiosk：审核、点动与状态"] <-->|本机 HTTP| BRIDGE["Python Web Bridge"]
    PLAN --> MOCK["离线流程与 Mock 设备"]
    BRIDGE --> MOCK
    BRIDGE -.-> ADAPTER["F407 Host Adapter：主分支待接入"]
    ADAPTER -.-> UART["外置隔离 USB-TTL / USART3"]
    UART -.-> MCU["STM32F407ZGT6 · RC2"]
    MCU --> MOTION["Motion：XYZ"]
    MCU --> SAFETY["Safety：ARM、STOP 与故障锁存"]
    MCU --> FLUID["FluidController：泵阀时序"]
    MOTION -.-> IMG
    FLUID -.-> IMG
    ESTOP["物理急停和接触器"] --> POWER["独立硬件断能"]
~~~

## 当前状态

**F407 是新上位机唯一开发目标。** RC2 源码已进入主分支并完成离线测试和 Keil 编译。F103 源码、工程、兼容代码和测试作为历史参考保留。主分支仍留有 F103 Host 实现和 Mock 夹具，F103 上位机功能已退出新增和维护范围。

| 模块 | 当前版本或入口 | 软件状态 | 硬件状态 |
| --- | --- | --- | --- |
| F407 固件 | MCV-F407 v1.0.0-rc2 | 已交付，离线回归和 Keil 完整编译通过 | Stage 3.4 整机验收待完成 |
| F407 UART | USART3，PC10/PC11，115200 8N1 | DMA 收发和异常路径离线通过 | RC2 实板收发、双下载待验 |
| Motion | TIM3/TIM4/TIM5 | XYZ 独立驱动、XY 联动和组间互锁已实现 | 真实 XYZ 负载待验 |
| Safety | RC2 | 一次性 ARM、DISARM、STOP、Boot ID 和故障锁存已实现 | 独立急停和断能链待整机验收 |
| Pump / Valve | RC2，生产禁用 | 独立 MOS 开关及 FluidController 通过离线测试 | 真实泵阀、供液、关断待验 |
| Python Host | Web Bridge、串口模块 | Mock 和旧实现已入库，F407 Adapter 尚未合入 | F407 主机联调待验 |
| Web UI | Web kiosk | 点动意图、状态、目标审核、模拟流程和报告 | 网页真实控制 F407 待接入和验收 |
| USB-TTL | 外置隔离模块 | 目标侧 3.3 V、断电高阻要求已记录 | 采购、隔离和掉电防反灌待确认 |
| DC/DC | 接触器下游 24 V→5 V | 开发板供电方案已记录 | 采购、输出和负载余量待确认 |
| 接触器 | 独立硬件断能方案 | 软件启动默认撤权 | 实测掉电、恢复上电、防再启动待验 |
| 显微视觉 | 主机识别、分割和复检模块 | 可用图像样例及离线流程验证 | 最新记录的真机出图与显影质量待验 |
| 自动显影流程 | Mock / 无头闭环 / 覆盖规划 | 合成场景可运行，覆盖规划用于模拟 | 真实显影闭环与工艺验收待完成 |

[RC2 验收报告](MicroCleaningVision/firmware/STM32F407ZGT6/Docs/Stage333A_Release_Report.md) · [实物联调记录](MicroCleaningVision/firmware/commissioning/Gate0-8_实物联调进度记录.md) · [固件迁移测试](MicroCleaningVision/firmware/STM32F407ZGT6/Docs/Repository_Reorganization_Report.md)

## F407 设备控制与上位机

- **运动**。X/Y 采用 57 步进电机与 DM542，Z 驱动方案为 HBS57，实际装机配置随负载验收核对。X/Y 无编码器，位置采用脉冲账本。Z 上限位已装，下限位未装，RC2 拒绝下行请求。运动须显式 ARM，一次授权只允许一个有效运动事务。STOP 停止动作并撤销授权，Boot ID 用于识别控制器重启。
- **流体**。KLP01-E-KB1 液体泵为 24 V、8 W，仅 ON/OFF。PB0 控制水泵 MOS，PB6 控制常闭电磁阀 MOS。FluidController 管理开阀、启泵和关断顺序。PA4 预留压力 ADC，当前未装压力传感器或气泵，水泵电源 PWM 调速不在此版本范围。生产配置为 `MCV_FLUID_COMMISSIONED=0`。
- **上位机**。浏览器通过本机 Web Bridge 发送操作意图。F407 接入需实现故障诊断、Boot ID 重连、XYZ 和 ARM/DISARM 会话，再联调泵阀、自动显影任务与显微复检。设备重启后旧授权与未完成动作应作废，位置需人工核对。[F407 接入契约](MicroCleaningVision/firmware/protocol/F407/Host_Integration_Contract_v1.0.0-rc2.md)

物理急停由独立硬件回路执行。RC2 串口的 `ESTOP=UNKNOWN` 表示 MCU 未取得急停反馈。台架和实际负载测试须取得当次人工授权并留下各自的验收记录。

## 从哪里开始

| 要做什么 | 入口 |
| --- | --- |
| 浏览项目和维护规则 | [项目目录](MicroCleaningVision/) · [技术 README](MicroCleaningVision/README.md) · [协作规则](MicroCleaningVision/AGENTS.md) |
| 开发固件或查发布历史 | [固件索引](MicroCleaningVision/firmware/) · [F407](MicroCleaningVision/firmware/STM32F407ZGT6/) · [历史 F103](MicroCleaningVision/firmware/STM32F103C8T6/) · [固件发展历史](MicroCleaningVision/firmware/DEVELOPMENT_HISTORY.md) |
| 开发上位机 | [Python 上位机入口](MicroCleaningVision/demo/) · [Web UI](MicroCleaningVision/webui/) · [Web Bridge](MicroCleaningVision/demo/web_bridge.py) · [F407 串口契约](MicroCleaningVision/firmware/protocol/F407/Host_Integration_Contract_v1.0.0-rc2.md) |
| 查研究背景与实物状态 | [项目长期记忆](MicroCleaningVision/说明文档/项目记忆/PROJECT.md) · [实物联调](MicroCleaningVision/firmware/commissioning/) · [实时进度](MicroCleaningVision/说明文档/进度记录/实时进度记录.md) |
| 复现测试 | [软件测试目录](MicroCleaningVision/test/) · [RC2 离线测试与硬件清单](MicroCleaningVision/firmware/STM32F407ZGT6/Docs/Stage333A_Release_Report.md) |

### 本地运行 Mock

上位机用 Python 和浏览器。F407 使用 M144Z-M4、STM32CubeMX 6.3.0、STM32F4 HAL、Keil MDK 与 ARMCC 5.06u7，以裸机主循环配合 DMA 和中断运行。

从仓库根目录在 PowerShell 执行。Mock 使用 NumPy、OpenCV、合成图像和替身串口。

~~~powershell
cd MicroCleaningVision
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements/perception-opencv.txt
.\.venv\Scripts\python.exe -m demo.web_bridge --mock
~~~

打开 [本机工作台](http://127.0.0.1:8765/)。更多离线测试命令、固件工具链与贡献入口见 [项目技术 README](MicroCleaningVision/README.md)。以远端 `main` 为基线开分支，提交时注明证据、影响接口和待验收项。

[2026-11-28 首页快照及原有记录](https://github.com/fangfangzhouhang/3d/blob/96a77ccea107875bc470e200a59b41fe73d55f08/README.md)
