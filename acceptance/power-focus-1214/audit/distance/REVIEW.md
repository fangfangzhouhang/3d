# 手动点动距离独立复验

2026-12-14，分支 `integration/kiosk-six-step-power-focus-20261214`，基线 `c0b90fb8a2e2baf2714b9239193e4908ef293e6c`，审核对象为两次取样时未提交的工作区，包含暂存文件。未修改被审工作树，未使用作者的验收测试。

**首轮不通过。二版通过本次手动页距离专项。** 操作者能区分所选档位的预估值和上次已完成的开环步数折算值。这里的“实际”只到完成回执中的脉冲计数为止。未接入位置传感器，不能据此确认机械实际位移。显示的 XY 和 Z 都是按各自尺度折算，XY 名义值仍需独立实测标定。

| 轮次 | 299 份输入的清单 SHA-256 | 浏览器主检查 | 回执时序及最大档补充 | 弹窗及日志换算 |
| --- | --- | --- | --- | --- |
| [首轮](out/verdict.json) | [51fc6a82a9c743f3a9b68f1c1ff30d394db66e1af658fc7d56f9fb34eec0c43f](out/production.json) | [34/36](out/distance-ui.json) | [8/8](out/races.json) | [2/6](out/distance-bridge.json) |
| [二版](round2/out/verdict.json) | [071f5f88392ae83875bdec062026b8dd0a7891afe8f87218871d98b8a8139db2](round2/out/production.json) | [36/36](round2/out/distance-ui.json) | [8/8](round2/out/races.json) | [6/6](round2/out/distance-bridge.json) |

两版快照的差异为 demo/jog_panel.py、demo/web_bridge.py、demo/xy_scale.py、webui/manual-control.css 和 webui/manual-control.js。程序输入清单还含两轮一致的 webui/knob-controls.js。快照按原始字节计算。检出工具如调整换行，哈希会变化。

## 发现与复验

- XY 设为 512 步/mm，1 步为 1.953125 μm。首轮确认框和完成日志舍入成 0.00 mm。Z 的 1 步及削边后的 3 步也在完成日志中误显示为零。二版 1 步 XY 提示与回执均为 1.95313 μm，Z 确认分别是 0.001 和 0.003 mm，完成日志为 1 和 3 μm。三组各核弹窗及完成日志，统一转成 μm 与独立除法结果比较，相对容差 0.00001，绝对容差 0.000000001 μm，仅约束显示精度。
- 令 XY 配置为 0，桥实际回退为 320 并附 xy_scale_warning。首轮两种尺寸仍把 10 步写成约 31.25 μm，未说明回退。二版手动页明确提示 XY 配置无效，Z 换算正常。已有确认框说明按名义值折算，日志记距离未知。见 [首轮小屏](out/fallback-800.png)、[二版小屏](round2/out/fallback-800.png)、[二版大屏](round2/out/fallback-1920.png)。
- 从模拟 Z=19,997 请求向上 10 步，只剩 3 步。桥返回 clipped、actual_steps=3，界面预估仍为 10 μm，上次完成值显示削边 3 步约 3 μm。再次到边时只显示未执行。见 [小屏](round2/out/clipped-800.png)、[大屏](round2/out/clipped-1920.png)。截图将桥的削边回执注入独立 UI 场景，其他状态采用合成值，例如余量 113 步，不能拿截图反推台面或整套现场参数。
- 512 步/mm 时逐一选择 1、10、100、1000、6400 步。对应 XY 为 1.95313、19.5313、195.313 μm、1.95313、12.5 mm，Z 为 1、10、100 μm、1、6.4 mm。另核名义 320 步/mm 时 6400 步 XY 为 20 mm。变更档位后保留上一笔回执。发送后将 XY 改为 400，当前预估改为 2.5 μm，上一笔仍按发送时 512 折算。
- 模拟无关请求、伪完整回执、拒绝、迟到 HTTP 失败、重复回执和新会话收到旧回执。未发现将失败写成完成、用当次所选步数冒充削边后步数、把旧会话回执带入新会话的现象。等待回执时不提前报完成。异步反例独立记录在 races.json，单独检查脚本退出码，未与主检查重复相加。
- 800×480、1920×1080 范围内，所测档位及回执的按钮与距离文本均在屏内且未交叠。以 DOM 几何与实图核实。初版大屏字形曾超出行盒 2 个 CSS 像素，overflow 为 visible，未发生裁切。脚本区分可见字形与实际被裁切的溢出。失电六键禁用并清除上笔提示，上限位触发时两个 Z 方向禁用，余量 113 时不得选 1000 或 6400 步向下执行。没有修改或重新验收底层固件。

## 离线复跑

在可写的本目录执行，参数指向待核对的 MicroCleaningVision 源目录。每次新建独立子目录，已有目录不会覆盖。

```powershell
.\replay.ps1 -Project 'D:\目标检出\MicroCleaningVision'
```

用 PowerShell 7、Python 3.12.4、项目 NumPy 和 OpenCV 等依赖、Node 24.15.0、Playwright 1.62.1 及 Chrome 158。可用 PLAYWRIGHT_MODULE、BROWSER_EXE 指定本地安装位置。脚本已针对二版串行执行。入口见 [replay.ps1](replay.ps1)，导入前的设备和网络拦截来自本审核者自己的 [bridge_probe.py](bridge_probe.py)，仅导入辅助函数，不执行其中的其他测试。桥实验见 [bridge_distance.py](bridge_distance.py)，主检查与追加时序见 [distance.cjs](distance.cjs)、[races.cjs](races.cjs)，一致性判据见 [verdict.py](verdict.py)。

桥试验全程使用 Mock 代码路径和模拟回执，不打开或枚举真实串口、相机或照明。浏览器离线拦截资源、状态、动作，运行生产页面并重放桥的实际模拟回执，更换为浏览器当次请求编号。截图中“实机”为合成状态。独立试验只核对手动页单轴点动、显示和相关禁用条件，未测组合走位、自动扫描、实物位移、触控手感、现场部署或烧录。
