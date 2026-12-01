# Stage 3.3.1.1 · 设备状态、运动组与 TX 背压

## 运动组互锁

串口所有启动命令在 CommandDispatch 共用一次组级预检。XY 组包含 X 和 Y，Z 为独立组。两组均空闲且软件授权通过时，才受理新的动作。X 或 Y 任一轴忙即视作 XY 忙，Z 忙时同理。两组均空闲时 MOVEXY 仍可一次启动 X/Y。

| 当前状态 | 请求启动 XY | 请求启动 Z |
|---|---|---|
| XY 正运行（含 X-only、Y-only） | `ERR: BUSY` | `ERR: BUSY` |
| Z 正运行 | `ERR: BUSY` | `ERR: BUSY` |
| 两组空闲且已授权 | 按原参数和方向规则 | 按原限位规则，未安装下限位时拒绝 DOWN |

互锁覆盖 PULSE、MOVE、MOVEXY、TO_NEEDLE、TO_SCOPE、PULSEZ。拒绝不改变当前动作和计数。STOP 与 MCV1 STOP 都停止全部轴并撤销软件授权。此规则取代 F103 的 XY 隐式停 Z 行为，仅用于 F407 的串口分发。Motion 和 StepperAxis 的脉冲与底层能力保持原样。

## 协议和硬件状态

| 项目 | Stage 3.3.1 | Stage 3.3.1.1 |
|---|---|---|
| `PUMP ON` | `ERR: NOT_ENABLED` | 同前 |
| `PUMP OFF` | `PUMP_OFF` | `ERR: NOT_ENABLED`。设备接口明确返回 `DEVICES_OUTPUT_NOT_ENABLED` |
| 合法的 MCV1 PUMP | `MCV1\|ERR\|id\|NOT_ENABLED` | 同前 |
| MCV1 STATUS | `PUMP=0` | `PUMP=NOT_ENABLED`。只表示驱动未启用，MOS 输出实际电气状态尚未验收 |
| ESTOP 字段 | `ESTOP=UNKNOWN` | 同前。无安全继电器辅助状态反馈。UNKNOWN 不构成安全就绪 |
| 组冲突 | XY 请求可在 Z 忙时通过 | 跨组两方向返回 `ERR: BUSY` |
| TX 压力 | 可在普通队列满时先执行一条再暂存回包 | 先检查普通队列容量。压力拒绝可返回 `ERR: TX_BUSY` 或对应 MCV1 ERR |
| TX 统计 | 无独立串口查询 | 可用 `MCV1\|TXSTAT` 读取四项计数 |

完整 STATUS 示例为 `MCV1|STATUS|ESTOP=UNKNOWN|PUMP=NOT_ENABLED|SAFETY=DISARMED|FAULTS=00000000`。上位机需解析 ESTOP 和 PUMP 的文字值，保留 SAFETY 状态和 FAULTS 十六进制位。根据 TX_BUSY 区分通信压力和轴忙。STOP 的 ACK/DONE 仍表示软件停机完成，不能作为泵实际断电证据。

PC3 配置为上拉、按下读低，`BoardIO_IsArmPressed()` 可读取。该输入尚未接入应用逻辑。UART ARM 独立且需要显式命令，PC3 电平变化不会授权或撤销授权。硬件急停独立于 MCU，PB12 为模拟高阻预留，整机硬件安全验收尚未完成。

## TX 背压统计

App 在前台检查普通 TX 容量。拒绝的普通行不调用 CommandDispatch。普通队列有空位且没有待发送的停止回复时，才接纳下一条请求。队列所有者只在前台更新，因此检查与提交之间没有其他生产者抢占槽位。

普通通道可保留一条待发回复，优先保留最早的压力拒绝。后续没有空间的拒绝累加计数。STOP、MCV1 STOP 与超长行的停止操作始终执行，回复走原有关键队列。关键队列满时保留最早的一条停止回复，后续超出容量的回复计入丢弃，停止动作仍执行。关键回复可能先于已排队的普通回复。两路已保留回复各自重试，互不覆盖。

`MCV1|TXSTAT|REJECTED=5|NORMAL_FULL=4|CRITICAL_FULL=2|DROPPED=3` 是压力测试示例，计数从 App 初始化起累计，按 32 位无符号数回绕。

| 字段 | 含义 |
|---|---|
| REJECTED | App 因压力拒绝的完整普通命令数量，包含因待发 STOP 回复而拒绝的行 |
| NORMAL_FULL | 处理请求或普通回复时观察到的普通队列满次数 |
| CRITICAL_FULL | 提交关键回复时观察到的关键队列满次数 |
| DROPPED | 最终未保留的回复或拒绝通知数量 |

无可用普通容量时 TXSTAT 也按普通请求背压处理，恢复后可查询。内部周期重试不重复计数。原 UART TX 的队列实现、DMA 停止及重试逻辑保持原样，只补充了只读容量查询。持续饱和时个别拒绝可能不回包，落在计数中。

## 修改文件

| 路径 | 改动 |
|---|---|
| `USER/devices/devices.c/.h` | 设备关断明确返回执行结果 |
| `USER/safety/safety.c` | 安全停机调用明确忽略未启用执行器的返回值 |
| `USER/protocol/command_dispatch.c` | 集中运动组的互锁和 PUMP OFF 结果判断 |
| `USER/protocol/protocol_compat.c` | STATUS 报告 PUMP=NOT_ENABLED |
| `USER/protocol/protocol_types.h`、`command_parser.c` | TXSTAT 查询识别 |
| `USER/app/app.c` | 普通动作容量检查、STOP 关键回复、暂存和统计 |
| `USER/uart/uart_tx.c/.h` | 只读容量查询 |
| `Tests/protocol/`、`Tests/motion/test_motion.c`、`Tests/uart/test_uart.c` | 双向互锁、状态、队列压力、F103 对照和原回归增强 |
| `Docs/`、`README.md`、`USER/devices/README.md` | 本轮协议和测试记录 |
