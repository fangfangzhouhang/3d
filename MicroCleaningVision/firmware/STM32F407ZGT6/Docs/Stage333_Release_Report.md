# Stage 3.3.3 · MCV-F407 v1.0.0-rc1 发布验收

2026-11-30 · `feat/f407-stage3-3-3` · 原工作区提交 `ece848c11cf08a3a500d665fdd84421a1be21ef4`。代码基础为 Stage 3.3.2A.1 Final 校验过的交付包，增量工程放在独立目录。项目入口文件保留基线的 CubeMX/Keil 名称。未提交、推送或合并，历史工程及上位机代码保留。

## 验证记录

| 验证层 | 结果 |
|---|---|
| 主机协议与泵阀 | 36 组通过。覆盖 INFO 的正常、PENDING、RNG 错误和超时，BOOT 模型变更，ARM 超时、XY/Z 单次授权、STOP/DISARM、DMA 故障撤权、STATUS/DIAG、背压、重复 ID 与泵阀关断诊断 |
| 主机运动与 Safety | 29 项通过。覆盖完整脉冲计数、XY 同步启动、双向组互锁、Z 限位、停止和清除挂起标志、初始化失败、CLEAR、明确重新 ARM |
| 主机 UART | 27 项通过。覆盖 DMA 错误恢复、溢出、连续输入与回执、排队和发送优先级 |
| F103 对端 | 54 步回包逐字节一致，8 项已知差异；另外用两个独立固件进程验证冷启动模型的身份变化、运动停止与流体任务不续跑 |
| CubeMX / Keil | CubeMX 6.3.0 连续两次生成，68 个 `.ioc` / Core / USER 文件逐字节一致。Keil 保留 38 个 Core/USER 头文件条目及全部源文件引用。ARMCC 5.06 update 7 build 960 完整构建，0 Error / 0 Warning |
| 实际开发板 | 未烧录，RNG 实测、波形、USB/ST-Link 回灌及枚举验收待完成 |
| 实际负载 | 未接泵阀、未操作接触器。整机断能和防再启动、阀安装后的压力风险与等待参数待验 |
| 上位机 | 接口文档及位置账本处理向量已交付。真实 Python、Web Bridge 和 Web UI 的重连后位置 UNKNOWN、授权撤销和禁止重放由负责人联合验收 |

## 兼容性

HELLO、STEP v0.3 的 READ、MOVE、START 与 STOP 报文格式保持，既有 MCV1 PING、PUMP、STOP 和 TXSTAT 帧语义沿用。STATUS 原字段及顺序保留，附加 VALVE、FLUID、LAST，SAFETY 可为 EXECUTING。INFO、DIAG 和 DISARM 是新增入口。上位机须按键读取 STATUS，未知附加字段可忽略。授权从此前持续有效改为一次动作，成功启动后不能再靠同一 ARM 提交第二事务。

F103 对照差异为 STATUS 的状态真实性、MCV1 PUMP 禁用、未授权 PULSE、旧 PUMP ON/OFF 禁用、TXSTAT、Z→XY 组互锁，以及动作结束后需重新 ARM。新增 INFO、DIAG、DISARM 使用 F407 专项向量。[完整接口与示例](../../protocol/F407/Host_Integration_Contract_v1.0.0-rc2.md)

## 尚未解决的硬件事项

- USB1 与 USB2 的共享 VBUS、防回灌及 CH340C 掉电重新枚举待完成。实板在 USB 仍连接时能否掉电不能用串口状态判定。[USB 审计](Stage333_USB_CH340_Power_Audit.md)
- ST-Link 型号和线序、VTref 方向、SWD 回灌、接触器 DC 分断能力、辅助触点、两只接触器接线关系和 LA38 触点属性待核。[ST-Link、接触器审计](Stage333_STLink_Contactor_Audit.md)
- D4184 两路输入电流、端子、复位默认偏置、泵及阀负载、残压等待及故障关阀策略待验。生产 `MCV_FLUID_COMMISSIONED=0`。[MOS 与液路预验收](Stage3_3_2A_1_Hardware_Precheck.md)
- 真板 PUL 上电波形、最高频率同时两轴时的 ISR 占用、Z 限位实测、断电重启后的位置人工确认、RNG 冷启动实测均待验。

## 原始日志

- [第一次 CubeMX 生成](logs/Stage333_CubeMX_1.log) · [第二次 CubeMX 生成](logs/Stage333_CubeMX_2.log)
- [Keil 全量编译](logs/Stage333_Keil.log)
- [协议、授权与泵阀](logs/Stage333_Protocol.log) · [运动与 Safety](logs/Stage333_Motion.log) · [UART](logs/Stage333_UART.log)
- [F103 对照与冷启动模拟](logs/Stage333_F103_Compare.log)
