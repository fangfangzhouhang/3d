# 固件协议入口

- **F407 RC2** 使用 [Host Integration Contract v1.0.0-rc2](F407/Host_Integration_Contract_v1.0.0-rc2.md)。由已校验 RC2 ZIP 的 Host Contract 移入本目录，保留命令语义并加入经源码与测试核对的示例。Python、Web 和桥接适配使用此处的唯一 F407 正式接口。
- **F103** 的 [既有串口协议与参数](../../说明文档/硬件组/串口协议与参数.md) 供历史复现。主分支的旧串口实现仍在，新增上位机开发统一按 F407 RC2 契约进行。

| 项目 | F103 联合固件 | F407 RC2 |
|---|---|---|
| 物理链路 | USART2 PA2/PA3 | USART3 PC10/PC11，外部隔离 USB-TTL，DMA1 RX/TX |
| 通用帧 | 115200、8N1，HELLO → STEP_OK v0.3，保留 STEP 的 READ/MOVE/START 基本格式和 MCV1 PING | 同样格式。一次握手不足以辨认平台 |
| ARM | 原有 ARM 与泵安全核心，兼容按钮配置 | 默认 30 s，一次有效运动消耗一次许可，末轴完成自动解除；支持 DISARM |
| STATUS | ESTOP、PUMP 为旧 0/1 格式 | ESTOP=UNKNOWN，PUMP/VALVE=NOT_ENABLED；另有 SAFETY、FAULTS、FLUID、LAST |
| 泵 | MCV1 PUMP 按范围启动定时操作，ACK 后依结果 DONE/ERR | 生产禁用，合法请求返回 NOT_ENABLED |
| 运动 | 原 X/Y/Z 实现及组切换行为 | XY 与 Z 互斥；未安装 Z 下限位，生产拒绝下行；普通被拒绝命令不消费授权 |
| 诊断与重启 | 旧状态和回复，无 F407 的启动会话标识 | INFO / Boot ID、TXSTAT、DIAG；重启使主机位置账本失效 |

两个平台的 STOP 回执只解释相应固件的软件处理。F407 接触器断能与 USB-TTL 目标侧掉电须在实物上验收。
