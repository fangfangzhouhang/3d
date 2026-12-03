# F407 授权握手与 XY 扫描全图施工记录

2026-12-03 | 第一部分 · F407 授权握手

## 基线与现场

- 原单为桌面《大创-实机运动与扫描全图合并施工单-20261203.md》。文件 SHA-256 为 `5bd63a4a7748782e2981482c04c43c456a39ca81964534b390cbd5eb098b6f58`。
- 从 `D:\大创\3d` 的 `origin` fetch 后，`origin/main` 实际为 `f8251df7589cb075e3144b3bb68f1d98cce51f14`，与原单一致。
- 从该提交建立唯一施工分支 `feat/f407-arm-scan-suite`，工作树为 `D:\ShareCache\孙佳俊\wt-f407-arm-scan-suite`。原检出是含未跟踪实验文件的 `exp/finetune-pipeline`，因此使用独立工作树。
- 本轮使用串口替身和软件测试。无设备操作、烧录、部署或合并。

## 第一部分 · 协议定案

以下为指定基线的仓内源码和固件测试断言。部署板的串口观察来自施工单 §1.1，本轮未进行实机复测。F407 正式接入契约见 [Host Integration Contract RC2](MicroCleaningVision/firmware/protocol/F407/Host_Integration_Contract_v1.0.0-rc2.md#L13)。

| 施工单动作 | 基线核对结果 |
| --- | --- |
| `HELLO` | 两种板都可返回 `STEP_OK v0.3`，因此它只能确认线协议版本。 [F407 分发器第 299 行](MicroCleaningVision/firmware/STM32F407ZGT6/USER/protocol/command_dispatch.c#L299) · [F103 联合入口第 180 行](MicroCleaningVision/firmware/STM32F103C8T6/common/main.c#L180) |
| `ARM` | F407 正常返回 `ARMED`，故障与 Boot ID 不可用分别拒绝。有效授权供一个成功启动的运动事务使用，未使用的授权可过期。 [分发器第 316–324 行](MicroCleaningVision/firmware/STM32F407ZGT6/USER/protocol/command_dispatch.c#L316) · [安全状态机第 56–80 行](MicroCleaningVision/firmware/STM32F407ZGT6/USER/safety/safety.c#L56) |
| `ERR: ARM_REJECTED` | 现有许可和上一笔运动执行中都会产生同一个回复。仓内固件测试分别断言两个分支，主机不能仅凭此行证明存在可用授权。 [固件测试第 134–151 行](MicroCleaningVision/firmware/STM32F407ZGT6/Tests/protocol/test_protocol.c#L134) |
| 无授权 `MOVEXY` / `PULSEZ` | F407 在运动分发前检查许可，未授权路径映射为 `ERR: ARM_REQUIRED`。 [运动分发第 220 行](MicroCleaningVision/firmware/STM32F407ZGT6/USER/protocol/command_dispatch.c#L220) · [错误映射第 24 行](MicroCleaningVision/firmware/STM32F407ZGT6/USER/protocol/protocol_compat.c#L24) |
| `MOVEXY` / `READXY` | `STEP2_START` 与 `STEP2` 的字段兼容。两轴一起启动时共用一个许可。READXY 是本笔脉冲回读。 [分发器第 235–248 行](MicroCleaningVision/firmware/STM32F407ZGT6/USER/protocol/command_dispatch.c#L235) · [分发器第 278–285 行](MicroCleaningVision/firmware/STM32F407ZGT6/USER/protocol/command_dispatch.c#L278) |
| `PULSEZ UP` / `READZ` | `STEPZ_START` 以及 `Z UP=… DOWN=… SENT=… BUSY=…` 兼容现有解析。 [分发器第 251–273 行](MicroCleaningVision/firmware/STM32F407ZGT6/USER/protocol/command_dispatch.c#L251) |
| `PULSEZ DOWN` | 下限位不可用时返回 `ERR: Z_LIMIT`。固件测试在被拒绝的 DOWN 紧接着发 UP，期间没有第二次 ARM，UP 仍启动。因此被拒绝的一行可以保留先前的授权。现有主机的 Z_LIMIT 接口含义为 `firmware_rejected`。 [固件测试第 546–550 行](MicroCleaningVision/firmware/STM32F407ZGT6/Tests/protocol/test_protocol.c#L546) · [主机 Z 执行器第 587 行](MicroCleaningVision/microcleaning/control_system/orchestration/hardware_executor.py#L587) |
| `DISARM` / `STOP` | 不依赖新的 ARM。正常路径回复 `DISARMED` / `STEP_STOPPED`。故障路径可回复 `ERR: FAULT`。 [分发器第 173–197 行](MicroCleaningVision/firmware/STM32F407ZGT6/USER/protocol/command_dispatch.c#L173) |

### 触发停点③的证据

施工单 P1-S1 要求先发送裸 `ARM`，再从回包识别旧固件并兼容。F103 联合固件除了返回相同的 HELLO，还会识别 `ARM`，并把 `FW_CMD_ARM` 交给 `pump_controller.core`。泵状态机可直接进入 `FW_STATE_ARMED`，或在启用实体按钮时进入 `FW_STATE_ARM_PENDING`。这条命令本身不会开泵，但改变了后续泵命令的许可状态。在收到 `ARMED` 或 `ARM_PENDING` 之前，固件就可能已发生状态转换，按回包判断无法消除这一变化。仓内 F103 对照脚本也把 ARM 与后续运动分开验证，F103 运动不会像 F407 一样消费授权。 [F103 分发器第 283–290 行](MicroCleaningVision/firmware/STM32F103C8T6/common/main.c#L283) · [F103 安全状态机第 180–206 行](MicroCleaningVision/firmware/STM32F103C8T6/common/safety/control_core.c#L180) · [默认配置第 8 行](MicroCleaningVision/firmware/STM32F103C8T6/common/safety/fw_types.h#L8) · [F103 对照第 71–75 行](MicroCleaningVision/firmware/STM32F407ZGT6/Tests/protocol/check-f103-wire.py#L71)

原单对 `ARM_REJECTED` 的放行用例同样需要补条件。比如 F407 处于 `EXECUTING` 时，回复与已持有未消费许可完全相同。将所有这类回复作为成功，与硬拒绝时零运动字节的验收条件冲突。只在替身里把 `ARM_REJECTED` 保留给「已经持有授权」会漏掉仓内固件已经覆盖的反例。 [F407 安全状态机第 209–222 行](MicroCleaningVision/firmware/STM32F407ZGT6/USER/safety/safety.c#L209) · [F407 固件测试第 140–146 行](MicroCleaningVision/firmware/STM32F407ZGT6/Tests/protocol/test_protocol.c#L140)

### 负责人批准的 P1-S1 修订

1. 负责人批准先识别、后 ARM。每次连接通过 HELLO 后先查询 `MCV1|INFO`。校验 F407 3.3.3、有效 Boot ID 和生产版 `ARM1` 能力。仅在 INFO 明确不受支持且 `MCV1|STATUS` 匹配 F103 的旧格式时继续旧流程，F103 零 ARM。身份未知或回复异常在发运动前终止。Stage 2 仅额外放行上述两条精确的只读报文。 [RC2 契约第 15 行](MicroCleaningVision/firmware/protocol/F407/Host_Integration_Contract_v1.0.0-rc2.md#L15) · [Stage 2 串口层](MicroCleaningVision/microcleaning/control_system/serial/stage2_link.py#L194)
2. F407 已通过既有运动关卡且链路本地 armed 后，逐段发送一次 `ARM`。`ARMED` 直接继续。`ARM_REJECTED` 仅在同连接状态证明 `SAFETY=AUTHORIZED` 且没有锁存故障时继续。其他拒绝、状态或无效回包保持零运动字节。STOP 沿原写锁、同连接和有界读取执行，识别并排空在途 ARM 回复。 [只读状态格式第 47 行](MicroCleaningVision/firmware/STM32F407ZGT6/USER/protocol/protocol_compat.c#L47)

### 串口替身与桥接验收

P1-S2 至 P1-S5 采用 FakeF407，复用真实桥的点动入口、确认、运动关卡和执行器。协议和端到端专项共 10 项通过。测试保留每次序列以及 Z 下拒绝的回执。 [替身](MicroCleaningVision/test/fake_f407.py) · [验收用例](MicroCleaningVision/test/test_f407_arm.py)

| 动作 | 请求脉冲 | 账本增量 | 回执 |
| --- | ---: | ---: | --- |
| X 正向 | +32 | +32 | 成功 |
| X 反向 | −16 | −16 | 成功 |
| Y 正向 | +24 | +24 | 成功 |
| Y 反向 | −12 | −12 | 成功 |
| Z 向上 | +100 | +100 | 成功 |
| Z 向下 | −25 | 0 | `Z_LIMIT`，`firmware_rejected=true` |

累计账本为 X 16、Y 12、Z 100，完成序列为 5。多段 XY 每段各一次 ARM。重复 ARM 先查状态，执行中及其他拒绝返回零运动字节。既有 STOP 在 ARM 等待期间仍走原连接。

本部分校验每次连线的固件身份和有效 Boot ID。跨连接的固件重启追踪与位置重建属于 RC2 完整上位机适配。联机位移和物理停止由台架验证。

原软件基线和回归命令见 [测试日志](DELIVERY-f407-scan-suite.testlog.txt)。
