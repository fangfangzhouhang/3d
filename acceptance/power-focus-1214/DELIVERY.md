# 微觅智造 · Z 轴下行、供电感知与前置对焦集成交付

**交付结论为离线专项通过。现场备份、接线、烧录、部署和实物保护均未执行。** 2026-12-14，交付分支 `integration/kiosk-six-step-power-focus-20261214`。请以包含本页和清单的提交为准。直接父版 `c0b90fb8` 已完成供电、限位与起点对焦集成，本次接续增加逐笔距离。比较基线 `fee6c5640b15300e0282ed507fa43ebb9b9d968a` 仅交付三轴手动、全屏和对焦前置，不能单独用于这次现场核验。

[逐项证据与隐患 6–9、13](CLAIMS.md) · [独立审核](audit/independent/REVIEW.md) · [现场备份、一次烧录、验收及回滚](FIELD.md) · [逐文件行数](changes.json) · [Git 内容 SHA-256](SHA256SUMS) · [机读结果](result.json)

## 给操作人员

选择步长后看左侧「单次预估」。默认比例下，100 步是 X 或 Y 约 312.5 μm、Z 约 100 μm。若机器另配了有效 XY 比例，显示会随之更新。比例配置异常时以「XY 配置无效」提示，旧确认框会说明使用了名义值。

完成后右侧按该笔回执显示方向、完成步数和折算距离。比如预选 Z+ 6400 步，上界只余 790 步，[小屏](screens/manual/800x480-distance-clipped.png)和[大屏](screens/manual/1920x1080-distance-clipped.png)显示上次走了 790 步，约 790 μm。切换档位只改预估。此前几笔可在「更多 → 点动回执」查看。折算依据是完成步数和发出时的比例，无法发现打滑或丢步。XY 名义值还要现场标定。

- 只有电源可信、参考有效、上限位明确未触发、下行余量与本次步数都满足要求，才可能下行。电源接通不等于已武装。供电中断后即使马上恢复，也要核实位置、重新归零、重新武装。Z 下限位没有安装，软件限位默认关闭，参数未现场核准前保持关闭。
- 上一次运动尚未结束时，界面会拒绝抢先归零和武装。确认期间若采到 Z 上限位触发，原确认作废。单次武装点动保留弹窗。手动持续武装时，按方向键可能直接运动，不另弹逐笔确认，沿用已交付版语义。普通流程动作和发令瞬间复查仍保留。详见 [六种授权路径](audit/independent/round2/out/confirm_paths.json)。
- 新会话从扫描起点对焦开始，固定 Z 扫描、人工标点、微调、模拟喷洗复检、保存报告。跳过对焦只记录当前 Z 和跳过原因。泵未接，复检是流程验证。真实对焦精度、喷洗效果和固化结构保护需要实物证据。
- [800×480 手动页](screens/manual/800x480-soft-ready.png) · [1920×1080 手动页](screens/manual/1920x1080-soft-ready.png) · [全屏](screens/fullscreen/800x480-offline-chart-fixture.png) · [模拟报告](screens/focus-first/06-html.png)。图中实机字样来自拦截输入，未采集真实设备数据。

## 唯一配套版本

用本提交的完整桥、控制模块、Web 界面和 [F407 固件包](firmware/F407-PC3-Z-c137d492.zip)。仅包内 `keil-power/MicroCleaningVision_F407_Stage332A.hex` 是本次镜像。AXF 仅供核验。禁止替换同名旧镜像。兼容字符串 FW=3.3.3 不足以辨别版本，还要比对镜像、启动标识和 [POWER、LOSS 与受限下行协议](../../MicroCleaningVision/firmware/protocol/F407/PC3_Z_20261214.md)。

| 对象 | SHA-256 |
| --- | --- |
| HEX，89,082 字节 | `c137d492a60bf147c1c752dae813fed95491759315eb9826b2cd4a754cad5d8c` |
| ZIP | `a778f2bbf7ced7eeaa20d267ca8e241c513742338a52e575c9bd9b7db1fdd542` |
| 798 份应用、测试和夹具的 Git 内容索引 | `e69a1c04c206a20a270c3d777a487fa4736781c8e9d1897c78b8a295a313376b` |
| 综合复跑与距离二审共用的 299 份工作树文件清单 | `071f5f88392ae83875bdec062026b8dd0a7891afe8f87218871d98b8a8139db2` |

应用摘要对 [输入字典](logs/inputs.json) 按键排序、无额外空格、ASCII 转义的 JSON 取 SHA-256。两组输入范围不同。工作树与 Git 内容有 454 份仅换行不同，[逐份记录](logs/source-comparison.json)。原始编译输入 136 份和主机输入 312 份均与本机工作树逐字节一致。Git 校验允许这两组输入存在 LF/CRLF 转换，镜像和原始证据按字节核对。

## 终版验收

| 范围 | 结论 | 原始记录 |
| --- | --- | --- |
| Python 定向 25 个模块 | 405 主项、116 子项，失败、错误、跳过均为 0。JUnit 汇总 521 包括子项。 | [日志](logs/python/python.log) · [XML](logs/python/python.xml) · [用例变化](logs/python/run.json) |
| 点动确认与比例配置 | 另 2 个 Python 模块 18 项通过。 | [日志](logs/precision/precision.log) · [XML](logs/precision/precision.xml) |
| 七套 Node 测试 | 48/48，含子测试和组件检查。双尺寸、断电、恢复、余量、全屏、控制、导航与停止。 | [TAP](logs/browser/browser.tap) · [运行记录](logs/browser/run.json) |
| 新旧两条浏览器流程 | 均到报告保存与恢复，覆盖低置信跳过、模拟写盘失败提示。 | [新](logs/flow/focus-first.log) · [旧](logs/flow/legacy.log) · [运行记录](logs/flow/run.json) |
| 固件 | 保留本轮已重编的 Keil 0 错误、0 警告产物，31,652 个加载字节一致。恢复后重跑 16 个主机场景、UART 配置和协议对照。 | [编译](firmware/keil-power/build.log) · [镜像](firmware/keil-power/image-check.json) · [复跑](logs/host-replay.log) |
| 原审核反例复验 | 断线及并发 7/7，末脉冲 3/3，原有前后证据单独保留。 | [断线复跑](audit/recheck/races.json) · [末脉冲复跑](audit/recheck/upper.json) |
| 距离追加前的综合独审 | 首轮拒绝，修复后专项通过。固件模型 87、桥 37、界面 18、补充 9。独立复跑结论一致。 | [报告](audit/independent/REVIEW.md) · [结论](audit/independent/round2/out/verdict.json) · [独立复跑](audit/independent/proof/out/verdict.json) |
| 当前版综合复跑 | 原独审脚本复跑，固件模型 87、桥 37、界面 18、补充 9 通过。 | [新版输入](audit/current/production.json) · [结论](audit/current/verdict.json) |
| 点动距离独审 | 双尺寸 36/36、回执时序等 8/8、弹窗与完成日志 6/6。 | [独立报告](audit/distance/REVIEW.md) · [二版结论](audit/distance/round2/out/verdict.json) · [异步](audit/distance/round2/out/races.json) |

各组分别计数，有覆盖重叠。以上没有计入 Muse 拉回亲验、真人触摸或整机验收。四模块算法盲审仍暂缓准入。没有将固件主机模型和 Python 协议替身表述成物理串口联调。

## 历史与纠错

1. 暂停前的 392+116 是修复旧回执和末脉冲之前的结果。其后两组 Python 和一组浏览器被叫停，不作通过或失败结论。原审查未找到正式总报告，保存 [原断线失败](audit/previous/evidence/before-races.json) 和 [末脉冲失败](audit/previous/evidence/before-upper.json)。原审查者的 626 项索引在恢复时有两份上下文不同，不能作为终版清单。
2. 恢复后首版 pytest [397+116](logs/history/py01/python.log)，统计工具错误地把 JUnit 含子项的总数当成主项数并退出。原 392 项中 391 项身份原样保留，另一个末脉冲用例展开为六个组合。纠正统计后另加六个新反例。独审发现未停稳便可归零，模拟相差 44 步，还发现短暂触限后旧确认仍有效。[首轮输入差异](logs/history/prior-candidate.patch) 仅供追溯，方向为终版到首轮，禁止应用到现场。
3. 修复后首次浏览器整组 [47/48](logs/history/web02/browser.tap)。旋钮替身进程在约 62 ms 内未返回启动地址，未进入该项页面断言，根因未确认。保留失败，等其他测试退出后用同一输入和原断言独立重跑七套，该版通过记录保存在 c0b90fb8。
4. 距离初版的[浏览器结果](logs/history/distance-web01/browser.tap)为 46/48。1920×1080 文字比行盒高 2 像素，父项与子项同时记失败。修复行高和内边距后沿用原断言。独审另发现微小距离在旧弹窗或日志中写成零、XY 配置异常未提示，见[原始反例](audit/distance/out/verdict.json)。增加两项 Python 精度测试，按同一份新输入索引分别跑完表内各组。固件没有随界面变动，主机日志来自 c0b90fb8 对同一固件源码的完整复跑。

## 复跑和变更范围

在包含父提交的完整检出中，使用 PowerShell 7、Git、Python 3.12.4 及项目依赖（含 pytest、pyserial、OpenCV、NumPy）、Node 24.15、Playwright 1.62.1、Edge / Chrome 与 WSL Ubuntu GCC 15.2。离线工具不安装依赖。可用 MCV_PLAYWRIGHT_PATH、MCV_QA_BROWSER、MCV_IMAGE_BROWSER 指定本机路径。只核对文件可使用第二条命令，无需运行应用。

```powershell
& ./acceptance/power-focus-1214/replay.ps1
& ./acceptance/power-focus-1214/replay.ps1 -VerifyOnly
```

第一条逐组串行执行，启动前拦截串口打开与枚举，新建临时目录并打印位置。包含应用、原反例及固件主机模拟。独立审核分别使用 [综合入口](audit/independent/replay.ps1) 和 [距离入口](audit/distance/replay.ps1)，复制整个独审目录至独立可写位置后按报告运行。Keil 重编另见 [固件复验](firmware/FW-REPLAY.md)，不在默认复跑中，也不替代本次镜像。

相对 fee6c564，生产 35 个文件 +1030/−185，产品测试 24 个 +1984/−195。文档含上下文、协议、说明和验收报告。验收工具、原始证据和 Git 规则另计，二进制仅计文件数。完整统计见 [changes.json](changes.json)，可用 `python -B acceptance/power-focus-1214/inventory.py` 重算。SHA256SUMS 覆盖除自身以外的本次全部变更，按提交中的 Git 内容计算。
