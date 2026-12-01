# 设备输出

Stage 3.3.2A.1 由 CubeMX 将 PB0 水泵、PB6 电磁阀初始化为推挽低电平。`SwitchedOutput` 复用板级有效电平并核对输出锁存，`Devices` 管理生命周期，正常动作经过 `FluidController`。

交付配置 `MCV_FLUID_COMMISSIONED=0`。启动请求返回未启用，Safety 调用的 `Devices_AllSafe()` 同样不报告泵阀已执行物理关闭。气泵、风机、蜂鸣器、压力预留引脚保持模拟高阻。

模块行为见 [联动说明](../../Docs/Stage3_3_2A_Fluid.md)，上电与关断验收条件见 [硬件预验收](../../Docs/Stage3_3_2A_1_Hardware_Precheck.md)。
