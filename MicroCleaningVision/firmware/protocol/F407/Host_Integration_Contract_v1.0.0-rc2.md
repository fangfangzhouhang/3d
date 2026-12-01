# 上位机接口约定 v1 · MCV-F407 v1.0.0-rc2

本页由 RC2 发布 ZIP 的 `Docs/Host_Integration_Contract_v1.md` 迁入。链接按入库路径调整，报文定义以同版固件为准。

固件版本字段仍为 `FW=3.3.3`。日常通信使用外部隔离型 USB-TTL 的 COM 口，经 USART3 PC10/PC11，115200、8N1、无流控。模块目标侧 TXD 接 MCU RX（PC11、JP2-42），RXD 接 MCU TX（PC10、JP2-43），目标侧 GND 接 MCU GND。模块 VCC 输出不可给开发板供电，目标侧 VIO 按模块手册和受控 3.3 V 接线。板载两个 USB-C、模块 DTR/RTS 均不接。发送 ASCII，单行最多 63 个字节，行尾用 CR、LF 或 CRLF。固件回复以 CRLF 结束。命令区分大小写。[隔离接口及卡座约束](../../STM32F407ZGT6/Docs/Stage333A_Isolated_UART_Interface.md)

## 命令和回复

下表省略行末 CRLF。`b` 为 0/1，`n` 为十进制，`hh` 为八位大写十六进制。

| 请求 | 成功回复与行为 |
|---|---|
| `HELLO` | `STEP_OK v0.3`，仅协议探测 |
| `MCV1\|PING` | `MCV1\|PONG`，仅链路探测 |
| `MCV1\|INFO` | `MCV1\|INFO\|FW=3.3.3\|BOOT=<id>\|CAPS=XYZ,ARM1,DISARM,FLUID_OFF`。正常 ID 由 32 个大写十六进制字符组成。生成中为 `PENDING`，失败为 `UNAVAILABLE`。主机仅在取得有效 ID 后开放 ARM |
| `MCV1\|STATUS` | `MCV1\|STATUS\|ESTOP=UNKNOWN\|PUMP=<p>\|SAFETY=<s>\|FAULTS=hh\|VALVE=<v>\|FLUID=<f>\|LAST=hh`。详见下节 |
| `ARM` | `ARMED`。仅允许一个有效运动事务，从接受起 30 秒内启动。重复 ARM 不续期 |
| `DISARM` | `DISARMED`。幂等，立即撤销许可并停止轴，如有流体任务请求正常关断。已锁存故障时返回 `ERR: FAULT`，故障继续保留。该回复只描述软件授权 |
| `CLEAR` | `CLEARED` 或 `ERR: CLEAR_REJECTED`。仅在原因已解除、轴停稳且安全处理已完成后清除锁存，回到 DISARMED |
| `MOVEXY Nx FWD Ny REV` | `STEP2_START X=Nx FWD Y=Ny REV`，两方向均可独立取 FWD/REV，轴计数各为 0–20000。零步轴跳过并保留计数。双零空动作保留原回复、不消耗授权 |
| `PULSE N [FWD或REV]` | `STEP_START N=n 方向`，X 轴，1–20000 步，默认 FWD |
| `MOVE N` | `STEP_MOVE N=n`，X 正向，1–20000 步 |
| `PULSEZ N [UP或DOWN]` | `STEPZ_START N=n 方向`，1–20000 步，默认 UP。PB10 下限位未安装，DOWN 返回 `ERR: Z_LIMIT` |
| `TO_NEEDLE` / `TO_SCOPE` | `STEP2_START X=0 FWD Y=7680 FWD` 或 `STEP2_START X=0 FWD Y=7680 REV`，名义相对移动 |
| `READ` | `STEP_SENT=n BUSY=b`，X 轴最近事务的完整脉冲计数及忙碌位 |
| `READXY` | `STEP2 X=n BX=b Y=n BY=b`，X/Y 分别返回最近事务的完整脉冲计数及忙碌位 |
| `READZ` | `Z UP=b DOWN=b SENT=n BUSY=b`，上下限取原始电平。DOWN 数值不代表有下限传感器 |
| `SPEED Hz` | `SPEED=nHz OK`，无符号合法值限幅至 10–20000，单位脉冲/秒 |
| `STOP` | `STEP_STOPPED`，撤销授权并停三轴、请求泵阀停机。存在已启用的联动关断时可延迟到完成。失败为 `ERR: FAULT` |
| `MCV1\|STOP` | 先 `MCV1\|ACK\|STOP`，再 `MCV1\|DONE\|STOP`。停机失败可回 `MCV1\|ERR\|STOP\|INTERNAL`。未启用泵阀时，DONE 表示软件停轴处理完毕 |
| `MCV1\|PUMP\|id\|ms` | 本发布版合法请求回 `MCV1\|ERR\|id\|NOT_ENABLED`。ID 限 1–32 个字母、数字、连字符或下划线，时间 100–2000 ms |
| `PUMP ON` / `PUMP OFF` | 当前均回 `ERR: NOT_ENABLED` |
| `MCV1\|TXSTAT` | `MCV1\|TXSTAT\|REJECTED=n\|NORMAL_FULL=n\|CRITICAL_FULL=n\|DROPPED=n`，启动以来的应用发送拥塞计数 |
| `MCV1\|DIAG` | `MCV1\|DIAG\|RXF=n\|RXO=n\|RXS=n\|TXF=n`，启动以来的 RX 硬件故障、RX 溢出、RX 启动失败和 TX 传输故障计数 |

STEP 错误格式为 `ERR: <code>`。码包括 `BAD_CMD`、`BAD_MOVEXY`、`BAD_MOVE`、`BAD_PULSE`、`BAD_PULSEZ`、`BAD_SPEED`、`N=0`、`N>20000`、`Z_LIMIT`、`BUSY`、`ARM_REQUIRED`、`ARM_REJECTED`、`BOOT_UNAVAILABLE`、`CLEAR_REJECTED`、`NOT_ENABLED`、`FAULT`、`STOPPED`、`LINE_TOO_LONG`、`TX_BUSY`。超长行触发软件停止。一般解析错误和忙碌拒绝不锁存全局故障。

MCV1 错误格式为 `MCV1|ERR|<id或SYSTEM>|<code>`。包含 `BAD_FORMAT`、`BAD_DURATION`、`NOT_ENABLED`、`BUSY`、`ARM_REQUIRED`、`TX_BUSY`、`STOPPED`、`INTERNAL`。非 MCV1 结构的命令按 STEP 语义处理。STOP 和 DISARM 获得关键发送通道。极端拥塞仍可能丢回复，主机超时后查询状态，禁止自动重放非幂等动作。

## 状态与动作边界

- ESTOP 恒为 UNKNOWN，硬件急停无 MCU 反馈。PUMP 为 NOT_ENABLED、UNKNOWN、OFF、ON 或 FAULT。VALVE 为 NOT_ENABLED、UNKNOWN、CLOSED、OPEN 或 FAULT。启用夹具的 ON/OFF、OPEN/CLOSED 表示输出命令和锁存回读。压力无测量值。
- SAFETY 为 UNINITIALIZED、DISARMED、AUTHORIZED、EXECUTING 或 FAULT_LATCHED。FLUID 为 IDLE、PREPARE、RUNNING、STOPPING 或 FAULT。FAULTS 是当前锁存位，LAST 为本次启动最近一次报告的掩码，CLEAR 后 LAST 仍保留。
- FAULTS/LAST 位 0–9 依次为 Z 上限、Z 下限、驱动报警、运动异常、传感器异常、通信异常、非法动作、输入配置、运动初始化、流体故障。UART 本地接收或 DMA 故障会撤销授权，恢复后仍需 CLEAR 和显式 ARM。隔离器主机侧可持续枚举，即使目标已断电。UART 空闲、COM 存在或缺失均不足以判断板卡供电。
- START 类回报只确认运动事务已经启动。用 READ 查询忙碌及完整脉冲计数。无额外运动 DONE。执行期间不能 ARM 或启动另一事务。最后一个参与轴结束后自动 DISARM，XY 只消耗一个许可。未消费许可过期后须显式 ARM。
- 交付 `MCV_FLUID_COMMISSIONED=0`。模拟启用时 MCV1 泵 ACK 表示已受理，DONE 表示软件启动后已停泵并关阀。活跃的同一 ID 可重发 ACK，保留的最近八个已完成 ID 可重发 DONE，均不重执行，取消或故障回 ERR；这个暂存范围仅在本次 MCU 启动有效。状态和回执都不能证明物理流量、压力、阀位或接触器状态。

## 上位机会话

1. 重连时清除旧接收尾部、待发动作、授权和未完成 ID 状态。先 HELLO，再 INFO、STATUS。BOOT=PENDING 可短暂重读，UNAVAILABLE 或格式无效须禁止动作。若连接重建而 Boot ID 未变，仍须显式 DISARM 后再让操作者申请新授权。
2. Boot ID 变化、首次接入或身份不可用时，把位置账本设为 UNKNOWN，禁止续跑运动和供液。保持位置未知直到人工核对 XYZ，Z 的机械自锁不替代核对。再由操作者明确 ARM，确认参数并提交一次动作。旧位置计数只用于同一已核对会话内跟踪。
3. USB 掉线或目标持续无应答时，立即撤销主机侧授权、丢弃待执行事务，保留审计记录。目标重新上线可沿用同一仍存在的隔离器 COM，也可重新发现 COM。两种情况都要重走握手，禁止自动补发旧动作。主机口状态仅用于会话管理。
4. 端口未重开时也定期用 INFO 检测 MCU 复位。每次人机确认动作转发前，检查该会话的 Boot ID 和授权仍有效。下载维护退出后恢复应用串口 8N1，按重连规则处理。

## 测试向量

| 输入或事件 | 必须观察到 |
|---|---|
| 冷启动后 `HELLO`、`MCV1\|INFO`、`MCV1\|STATUS` | STEP v0.3，有效 BOOT 或明确 PENDING/UNAVAILABLE，未武装，泵阀 NOT_ENABLED |
| `ARM` → `MOVEXY 1 FWD 2 REV` → `READXY` → 两轴完成后 `PULSE 1` | ARMED，STEP2_START，计数逐轴更新，最后返回 ARM_REQUIRED |
| `ARM` 后等待至少 30 秒 → `PULSEZ 1 UP` | ARM_REQUIRED |
| `ARM` → `PULSEZ 1 DOWN` | Z_LIMIT，没产生下行脉冲 |
| `ARM` → `PULSE 2` → `DISARM` | DISARMED，无剩余运动，下一次启动需 ARM |
| `MCV1\|PUMP\|job-01\|100` 两次 | 两次均 NOT_ENABLED，无 ACK/DONE |
| 上次 BOOT A、重连得 BOOT B | 主机位置 UNKNOWN，清除 ARM 与动作队列，等待人工核对 |

固件侧报文向量随 `Tests/protocol` 交付。主机侧位置和重连行为供上位机负责人实施并验收，本轮不修改上位机实现。

## 报文示例

以下用箭头区分发送和收到的内容。BOOT 示例是主机测试夹具中的 32 个十六进制字符，实际值每次启动生成。

~~~text
→ HELLO
← STEP_OK v0.3
→ MCV1|INFO
← MCV1|INFO|FW=3.3.3|BOOT=10203040102030411020304210203043|CAPS=XYZ,ARM1,DISARM,FLUID_OFF
→ MCV1|STATUS
← MCV1|STATUS|ESTOP=UNKNOWN|PUMP=NOT_ENABLED|SAFETY=DISARMED|FAULTS=00000000|VALVE=NOT_ENABLED|FLUID=IDLE|LAST=00000000
→ ARM
← ARMED
→ MOVEXY 1 FWD 2 REV
← STEP2_START X=1 FWD Y=2 REV
→ MOVEXY 1 FWD 2 REV
← ERR: BUSY
~~~

两轴都完成后，同一 ARM 已消费。以下示例从该状态继续。

~~~text
→ PULSE 1
← ERR: ARM_REQUIRED
→ ARM
← ARMED
→ PULSEZ 1 DOWN
← ERR: Z_LIMIT
→ DISARM
← DISARMED
→ MCV1|PUMP|job-01|100
← MCV1|ERR|job-01|NOT_ENABLED
→ MCV1|PUMP|job-01|99
← MCV1|ERR|job-01|BAD_DURATION
→ MCV1|STOP
← MCV1|ACK|STOP
← MCV1|DONE|STOP
~~~
