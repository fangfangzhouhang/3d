# Stage 3.3.1 串口协议与兼容性

本页包含 Stage 3.3.1.1 的线上格式修正。运动互锁、TX_BUSY 与 TXSTAT 的细节见 [当前集成说明](Stage3_3_1_1_Integration.md)。

2026-11-28。F103 基线来自本地仓库 `907f918` 的 `firmware/common/main.c`、`serial/mcv1_protocol.c`、`safety/control_core.c` 和 `firmware/motion/stepmotor.c`。使用原 F103 离线对端实际执行命令并对照响应。所有回复以 CRLF 结束。表里的 `N` 为完整脉冲数，`Hz` 为脉冲每秒。

## STEP v0.3

| 命令 | F407 回复和行为 |
|---|---|
| `HELLO` | `STEP_OK v0.3` |
| `MOVEXY Nx FWD或REV Ny FWD或REV` | `STEP2_START X=Nx 方向 Y=Ny 方向`。同时启动参与轴。零步轴跳过并保留计数，两轴均零时接受为空动作 |
| `READXY` | `STEP2 X=n BX=b Y=n BY=b`。完整脉冲数及忙碌位 |
| `PULSE N [FWD或REV]` / `MOVE N` | `STEP_START N=n 方向` / `STEP_MOVE N=n`。默认 FWD，沿用 X/Y 忙碌互斥 |
| `READ` | `STEP_SENT=n BUSY=b`。X 轴已完成计数 |
| `SPEED Hz` | `SPEED=nHz OK`。合法无符号整数按旧协议限幅到 10～20000；单位不变 |
| `PULSEZ N [UP或DOWN]` | `STEPZ_START N=n 方向`。默认 UP，沿用三轴忙碌检查。下限位未装，DOWN 返回 `ERR: Z_LIMIT` |
| `READZ` | `Z UP=u DOWN=d SENT=n BUSY=b`。UP/DOWN 是原始输入位，DOWN 电平不表示装了传感器 |
| `STOP` | `STEP_STOPPED`。停三轴和设备接口，撤销软件授权，保留既有锁存 |
| `ARM` | `ARMED`，或 `ERR: ARM_REJECTED`。故障锁存时 `ERR: FAULT` |
| `CLEAR` | `CLEARED`，或 `ERR: CLEAR_REJECTED`。将本次显式 CLEAR 用作故障确认请求，前提仍须原因解除、轴停止及安全动作完成 |
| `TO_NEEDLE` / `TO_SCOPE` | `STEP2_START X=0 FWD Y=7680 FWD` / `STEP2_START X=0 FWD Y=7680 REV`。名义相对步数，不建立机械零点 |
| `PUMP ON` / `PUMP OFF` | 均返回 `ERR: NOT_ENABLED`。设备关断接口尚无实际输出 |

`STEP_START`、`STEP2_START` 和 `STEPZ_START` 表示请求已接收。到达目标由相应 READ 查询判断。首尾空格、分隔符、错误参量及超长行以 F103 规则为基线，底层 DMA 接收仍拒绝非法控制字节。超长行整行丢弃并执行软件 STOP，回 `ERR: LINE_TOO_LONG`。

## MCV1 与差异

| 项目 | F103 | F407 |
|---|---|---|
| PING | PONG | `MCV1\|PONG` |
| STATUS | `ESTOP=0/1` 来自旧软件急停锁存 | `MCV1\|STATUS\|ESTOP=UNKNOWN\|PUMP=NOT_ENABLED\|SAFETY=DISARMED\|FAULTS=00000000` 为上电示例。状态可为 UNINITIALIZED、DISARMED、AUTHORIZED、FAULT_LATCHED。FAULTS 为软件锁存位的八位十六进制表示 |
| PUMP | 正常可 ACK 并在结果完成后 DONE | `MCV1\|PUMP\|id\|ms` 仍检查 1～32 字符的字母、数字、下划线及连字符 ID，以及 100～2000 ms。非法请求保留 BAD_FORMAT/BAD_DURATION。合法请求返回 `MCV1\|ERR\|id\|NOT_ENABLED` |
| STOP | ACK STOP、DONE STOP | `MCV1\|ACK\|STOP` 与 `MCV1\|DONE\|STOP` 两行。设备有实际泵任务时才可能存在旧版额外终止回报，当前泵未启用 |
| 软件 ARM / CLEAR | 默认 ARM 直接授权旧泵状态，特殊构建可由 PB3 按键完成。CLEAR 针对旧急停状态 | F407 的 PC3 为上拉低有效，保留读取用途。当前串口 ARM 显式授权运动，PC3 不自动授权。CLEAR 后回到未授权状态 |
| 未授权运动 | F103 的 STEP 运动不要求泵 ARM | F407 返回 `ERR: ARM_REQUIRED`。真实软件故障锁存时返回原 `ERR: FAULT` |
| 跨轴行为 | PULSE/MOVEXY/偏移内部隐式停 Z | F407 的 XY 和 Z 组互斥，交叉启动返回 `ERR: BUSY` |
| 停泵兼容命令 | PUMP OFF 退出原泵授权状态并回 PUMP_OFF | F407 返回 `ERR: NOT_ENABLED`，运动授权独立 |
| 启动提示 | F103 打印文本横幅 | F407 只发协议回复 |
 
解析区分未知命令、参数无效、超限、忙碌、授权拒绝、方向限位、限位缺失和初始化/硬件故障。线上的旧错误文本以命令上下文保留。坏参数、超限和忙碌均不锁存全局故障。真实的对应方向限位和初始化失败仍执行原安全锁存。

## 独立急停与上位机待办

**硬件急停独立于 MCU，尚未完成整机硬件安全验收。** PB12 仍为模拟高阻预留。若后续读取状态，确认继电器型号和独立辅助触点，设计隔离与电平适配，重新审计专用 GPIO。反馈用途为显示、附加许可和诊断，危险能源切断由独立回路执行。

旧上位机对 STATUS 只接受 ESTOP=0/1 和 PUMP=0/1，须适配 ESTOP=UNKNOWN、PUMP=NOT_ENABLED、SAFETY 和 FAULTS。未知的实际急停状态不能被用于放行，泵禁用回执也不能作为动作完成。当前工程没有烧录或连机测试。
