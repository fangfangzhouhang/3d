# 施工单逐项核验与剩余风险

本次对照 [Z 轴及供电施工单](../../context/大创-施工单-Z轴下行放行与软件限位-20261214.md) 和 [后续裁决](../../context/DECISIONS.md)。以下全部为离线结论。模拟输入中的步数、画面、接线状态只能用于复核程序行为。固件输出脉冲数与机械位移必须分开记录。

| 项目 | 实现和实际使用结果 | 证据或限制 |
| --- | --- | --- |
| 1 受限下行 | 未装下限位时旧式裸下行仍拒绝。带起点、下界和单次上限的请求还要经过板端剩余上行步数检查。上限位在运动中触发会停轴并锁存。 | [运动控制](../../MicroCleaningVision/firmware/STM32F407ZGT6/USER/motion/motion.c) · [固件主机复跑](logs/host-replay.log) · [独立反例](audit/independent/REVIEW.md) |
| 2 软件保护 | 仅位置已知、空闲、参考有效、上限位明确未触发时放行。请求必须同时满足 N ≤ 当前位置 − 下界和 N ≤ 单次上限，越界整笔拒绝。 | [下行判断](../../MicroCleaningVision/demo/z_soft_limit.py) · [边界测试](../../MicroCleaningVision/test/test_z_soft_limit.py) · [逐项结果](logs/python/python.xml) |
| 3 对焦 | 扫描起点先检查搜索半窗和最大单次步幅。余量不足或无可用电源时给出原因。低置信可人工跳过，保留原判定和当前 Z。扫描期间固定高度。 | [供电及扫描测试](../../MicroCleaningVision/test/test_motor_supply_integration.py) · [正常对焦](screens/focus-first/focus-force.json) · [跳过](screens/focus-first/focus-skip.json) |
| 4 界面 | 手动页一屏三轴，电源、Z 上下限位各显示一次。无电、未知、保护待机和保护中有不同状态。余量不足时可见原因。 | [双尺寸记录](screens/manual/summary.json) · [全屏记录](screens/fullscreen/summary.json) |
| 5 配置 | 下限位保持未装，软件保护独立开关默认关闭，上下限位安装情况按现场配置核实。没有有效参数不会凭空放行。物理寻零与复检回位不随软件下行开放。 | [模板](../../MicroCleaningVision/tools/kiosk/kiosk.json) · [协议](../../MicroCleaningVision/firmware/protocol/F407/PC3_Z_20261214.md) |
| 6 位置失同步 | 实机桥启动不继承坐标。失电、启动标识变化、通信不明或读到不属于当前任务的在途 Z 运动后，废弃参考、撤权。忙时拒绝归零和武装，确认归零后再次核实。停稳后还需人工核实并重新归零、武装。 | [桥](../../MicroCleaningVision/demo/web_bridge.py) · [初版反例](audit/independent/out/recovery.json) · [复验](audit/independent/round2/out/recovery.json)。手推、丢步和惯性可能没有电气信号，软件不能自动发现，怀疑偏移须停用旧参考。 |
| 7 零点不合理 | 人工确认的最低安全参考记 0，向上为正。当前位置低于配置下界就显示差额且余量按 0，余量过小拒绝本笔或对焦。 | [边界及余量](../../MicroCleaningVision/demo/z_soft_limit.py)。软件不能由数字判断人工选点是否会碰撞。机械净空、下界和单次安全步数留给现场测定，禁止沿用测试值。 |
| 8 在途故障 | 触限立即按板端保护处理。即使步数恰好发满，执行器仍查锁存状态和启动标识。断连时尝试停止，废弃位置，旧读数不得将未知刷回未触发。等待 Z 确认期间读到上限位触发，旧确认失效。 | [执行器](../../MicroCleaningVision/microcleaning/control_system/orchestration/hardware_executor.py) · [断线](audit/recheck/races.json) · [末脉冲](audit/recheck/upper.json)。静默断线或进程退出可能使已发段继续到终止条件，拔线不等于急停。 |
| 9 备份及回滚 | 先确认板型、备份应用和该板原镜像并独立复读。正常升级只使用指定 HEX 一次。校验、现场核验或保护不符合时停止并按原板备份回滚。 | [交接与记录表](FIELD.md) · [固件原始记录](firmware/FW-REPLAY.md)。全部现场项未执行。 |
| 10 板端电源 | PC3 只读，低电平有效。缺电禁止武装和动作，失电撤权，运动中停轴。READZ 增加 POWER 和 LOSS。 | [板端安全状态机](../../MicroCleaningVision/firmware/STM32F407ZGT6/USER/safety/safety.c) · [通信解析](../../MicroCleaningVision/microcleaning/control_system/serial/stage2_protocol.py) |
| 11 桥端电源 | 空闲及等待运动确认时轮询，执行时由串口持有者复核。电源恢复后比较启动标识和失电计数，禁止沿用旧确认、旧位置和授权。旧板缺字段时拒绝。 | [串口链路](../../MicroCleaningVision/microcleaning/control_system/serial/stage2_link.py) · [替身测试](../../MicroCleaningVision/test/test_motor_supply_integration.py) |
| 12 顶栏 | 电机电源以中文区分已接通、未接通、未知，控制区保留单份 Z 限位状态，去掉 X/Y 占位。 | [无电](screens/manual/800x480-power-off.png) · [信号未知](screens/manual/1920x1080-power-unknown.png) |
| 13 断线和抖动 | 感知线开路按无电处理。采到高电平立即撤权，需连续稳定低电平至少 100 ms 才报有电，期间抖动重新计时，恢复不自动武装。 | [主机日志](logs/host-replay.log) · [独立固件记录](audit/independent/round2/out/host.jsonl)。持续短接至低电平可能误报，完全落在采样空隙的脉冲可能漏检。软件显示不能代替现场验电与独立急停。 |

## 继承的手动控制与对焦要求

手动页保留 XY 十字键和 Z 上下键，主要控件为黑白灰，停止为红色，低频说明折叠。全屏仅保留亮度、拍照、退出。双击与单击、拍照文件、返回状态和两种尺寸见 [浏览器逐项结果](logs/browser/browser.tap) 与 [手动版交付](../manual-focus-1214/DELIVERY.md)。真实手指误触、相机出图、运动方向和物理精度仍需现场验证。

普通单次点动仍走人工确认。既有持续武装下手动方向键沿用连续点动通道，操作者逐笔按键，沿用原有免逐笔弹窗行为。执行前仍复查授权。停止、退出流程和闲置撤权后，旧确认不能恢复运动。未接泵的模拟复检可以留痕继续到报告，不能由此评定显影效果。新会话走 [起点先对焦](logs/flow/focus-first.log)，[旧会话兼容](logs/flow/legacy.log) 保持旧顺序。

## 追加验收 · 手动每次移动多远

| 操作 | 应看到什么 | 证据 |
| --- | --- | --- |
| 逐档选择 1、10、100、1000、6400 步 | XY 和 Z 依当前比例分别估算，切档不发送运动。XY 配置异常时提示无效，Z 仍单独换算。 | [各档结果](screens/manual/summary.json) · [异常比例](screens/manual/800x480-invalid-scale.png) |
| 请求 Z+ 6400 步，离线上界只容纳 790 步 | 档位仍显示 6.4 mm。收到匹配的回执后，上次动作显示 790 步约 790 μm。改选 1 步也不会改写回执。 | [小屏](screens/manual/800x480-distance-clipped.png) · [大屏](screens/manual/1920x1080-distance-clipped.png) · [替身报文检查](../../MicroCleaningVision/webui/qa/test-real-jog-console.mjs) |
| 1 步、3 步、确认取消、断电、回执乱序 | 不将微小距离舍入为零，不把失败写成完成。失去有效参考后清除上次提示。 | [精度与异常](audit/distance/round2/out/verdict.json) · [异步检查](audit/distance/round2/out/races.json) · [比例配置回归](logs/precision/precision.log) |

真实位移还受机械传动、失步等影响，须独立测量。历史独审与追加版复跑分开存放。当前 299 份生产输入的[综合复跑](audit/current/verdict.json)和[距离专项](audit/distance/REVIEW.md)共用相同摘要。
