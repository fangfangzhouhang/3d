# STM32F103C8T6 · 原平台固件

此平台的源码、工程与测试供历史复现。当前新上位机只面向 [F407 RC2](../STM32F407ZGT6/README.md)。

Keil MDK 与 STM32F1 标准外设库。联合入口为 [common/main.c](common/main.c)，工程 [stage2-stepmotor.uvprojx](common/keil/stage2-stepmotor.uvprojx) 同时编译运动、泵、板级安全与 MCV1。历史 Stage 1 使用 [f103-stage1.uvprojx](common/keil/f103-stage1.uvprojx)，源码和测试位于 `common/compat/stage1/`。两套构建各有自己的入口。

~~~text
STM32F103C8T6/
├── pump/        PB0 泵输出与单元测试
├── motion/      XYZ 脉冲计数、方向、限位及配置
└── common/
    ├── board/  safety/  serial/
    ├── keil/   两个工程、调试配置和历史编译日志
    ├── tests/  scripts/
    └── compat/stage1/   历史入口与独立离线测试
~~~

| 信号 | 联合入口现行源码 |
|---|---|
| USART2 | PA2 TX、PA3 RX，115200、8N1，STEP v0.3 / MCV1 |
| X、Y、Z | X PA6/PA7 TIM3，Y PA0/PA1 TIM2，Z PB13/PB14 TIM4 |
| 泵 | PB0 低有效。旧 `PUMP ON` 通过状态机以 300 ms 单次输出结束 |
| 安全输入 | PB12 上拉用于联合入口的急停状态，PB3 为 ARM 相关输入。历史 Stage 1 的 PB2 接线假设按该兼容工程阅读 |

完整接口见 [F103 串口协议与参数](../../说明文档/硬件组/串口协议与参数.md)。脉冲计数是软件计数。实际接线、版本和运行授权沿用项目实物关卡。

## 复现

在 `MicroCleaningVision` 下，给编译脚本指定本机 Keil、F1 Device Pack 和 CMSIS 路径。脚本使用临时工程，保留原 Keil 文件内的供应商历史路径。

~~~powershell
& .\firmware\STM32F103C8T6\common\scripts\run-host-tests.ps1 -ZigPath <zig.exe> -PythonPath <python.exe>
node .\firmware\STM32F103C8T6\common\compat\stage1\tests\test_repository_layout.mjs
~~~

[构建参数与历史工程](common/README.md) · [F103 与 F407 差异](../protocol/README.md)
